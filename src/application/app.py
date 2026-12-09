import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum, auto
from typing import Callable, Optional

from src.communications.equipment import CompressorReg, EquipmentService
from src.db.models import EventCategory
from src.db.persistence import PersistenceService
from src.domain.models import PlantSnapshot


class AutoState(Enum):
    DISABLED = auto()
    OFF = auto()
    ON = auto()
    FAULT = auto()


@dataclass
class ConnectionState:
    status: str = "DESCONECTADO"  # DESCONECTADO | CONECTANDO | CONECTADO | FALHA
    env: str = "SIMULADOR"
    host: str = "127.0.0.1"
    port: int = 5020
    message: str = ""


@dataclass
class DashboardState:
    plant: PlantSnapshot = field(default_factory=PlantSnapshot)
    connection: ConnectionState = field(default_factory=ConnectionState)
    auto_state: AutoState = AutoState.DISABLED
    p_min: float = 5.0
    p_max: float = 7.0
    starts_count: int = 0
    t_min_remaining: float = 0.0
    events: list[tuple[str, str]] = field(default_factory=list)  # (nivel, texto)


VALVE_REG_MAP: dict[int, CompressorReg] = {
    1: CompressorReg.XV1,
    2: CompressorReg.XV2,
    3: CompressorReg.XV3,
    4: CompressorReg.XV4,
    5: CompressorReg.XV5,
    6: CompressorReg.XV6,
}

DRIVER_CMD_MAP: dict[int, CompressorReg] = {
    1: CompressorReg.CMD_ATS48,  # Soft-start
    2: CompressorReg.CMD_ATV31,  # Inversor
    3: CompressorReg.CMD_TESYS,  # Partida direta
}


class Application:
    MIN_ON_S = 15.0
    MIN_OFF_S = 10.0

    def __init__(
        self,
        equipment: EquipmentService,
        persistence: Optional[PersistenceService] = None,
    ):
        self.equipment = equipment
        self.persistence = persistence

        self._state = DashboardState()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._poll_thread: Optional[threading.Thread] = None

        self.scan_s: float = 1.0
        self._t_last_change: float = 0.0
        self._last_compressor_on: bool = False

        # Callback injetado pelo adaptador de UI (desacoplado de Kivy)
        self.on_state_changed: Optional[Callable[[DashboardState], None]] = None

    def _record_operation(
        self,
        category: EventCategory,
        message: str,
        register_id: Optional[int] = None,
        new_value: Optional[str] = None,
    ) -> None:
        """Grava uma operação na tabela `operations` sem bloquear a thread da UI."""
        if not self.persistence:
            return

        def _write() -> None:
            if not self.persistence:
                return

            try:
                self.persistence.save_operation(
                    category=category,
                    message=message,
                    register_id=register_id,
                    new_value=new_value,
                )
            except Exception:
                pass

        if threading.current_thread() is self._poll_thread:
            _write()
        else:
            threading.Thread(target=_write, daemon=True).start()

    @staticmethod
    def _snapshot_to_db_dict(snap: PlantSnapshot) -> dict[str, object]:
        """Converte PlantSnapshot para os nomes de colunas da tabela `measurements`."""
        return {
            "pressao": snap.tank_pressure,
            "fit02": snap.flow_fit02,
            "fit03": snap.flow_fit03,
            "compressor_on": snap.compressor_on,
            "encoder": snap.motor_rpm,
            "torque": snap.torque,
            "temp_r": snap.temp_r,
            "temp_s": snap.temp_s,
            "temp_t": snap.temp_t,
            "temp_carc": snap.temp_chassis,
            "tensao_rs": snap.v_rs,
            "tensao_st": snap.v_st,
            "tensao_tr": snap.v_tr,
            "corrente_media": snap.current_avg,
            "frequencia": snap.freq_in,
            "ativa_total": float(snap.power_active_total),
            "demanda_atual": snap.demand_current,
        }

    def query_history(
        self,
        tag: str,
        start: datetime,
        end: datetime,
        callback: Callable[[list[tuple[datetime, float]], Optional[Exception]], None],
    ) -> None:
        """Consulta o histórico no SQLite em background para a tela de gráficos."""
        if not self.persistence:
            callback([], None)
            return

        def _work() -> None:
            try:
                pts = self.persistence.query_history(tag, start, end)
                callback(pts, None)
            except Exception as exc:
                callback([], exc)

        threading.Thread(target=_work, daemon=True).start()

    def connect(
        self, host: str, port: int, scan_s: float = 1.0, env: str = "SIMULADOR"
    ) -> None:
        self._stop_poll_loop()
        self.scan_s = max(0.2, float(scan_s))

        with self._lock:
            self._state.connection = ConnectionState("CONECTANDO", env, host, int(port))
            snapshot_copy = self._clone_and_drain_events_locked()
        self._notify_ui(snapshot_copy)

        def _on_connect_done(fut: Future[bool]) -> None:
            try:
                ok = fut.result()
                err_msg = "" if ok else "Falha ao abrir conexão TCP com o CLP"
            except Exception as exc:
                ok = False
                err_msg = str(exc)

            with self._lock:
                if not ok:
                    self._state.connection = ConnectionState(
                        "FALHA", env, host, int(port), err_msg
                    )
                    self._log_event_locked("alarme", f"Falha na conexão: {err_msg}")
                    snapshot_copy = self._clone_and_drain_events_locked()
                    should_start = False
                else:
                    self._state.connection = ConnectionState(
                        "CONECTADO", env, host, int(port)
                    )
                    self._log_event_locked("info", f"Conectado a {host}:{port}")
                    snapshot_copy = self._clone_and_drain_events_locked()
                    should_start = True

            if ok:
                self._record_operation(
                    EventCategory.SYSTEM_LOG,
                    f"Conectado ao CLP/Simulador ({env}) em {host}:{port}",
                    new_value="CONECTADO",
                )
            else:
                self._record_operation(
                    EventCategory.FAULT,
                    f"Falha ao conectar em {host}:{port}: {err_msg}",
                    new_value="FALHA",
                )

            self._notify_ui(snapshot_copy)
            if should_start:
                self._start_poll_loop()

        self.equipment.connect(host, int(port)).add_done_callback(_on_connect_done)

    def disconnect(self) -> None:
        self._stop_poll_loop()
        self.equipment.disconnect()
        with self._lock:
            c = self._state.connection
            self._state.connection = ConnectionState(
                "DESCONECTADO", c.env, c.host, c.port
            )
            if self._state.auto_state in (AutoState.OFF, AutoState.ON):
                self._transition_locked(
                    AutoState.DISABLED, "Desconectado pelo operador"
                )
            snapshot_copy = self._clone_and_drain_events_locked()

        self._record_operation(
            EventCategory.SYSTEM_LOG,
            "Desconectado pelo operador",
            new_value="DESCONECTADO",
        )
        self._notify_ui(snapshot_copy)

    def stop(self) -> None:
        self._stop_poll_loop()
        self.equipment.stop()

    def _start_poll_loop(self) -> None:
        self._stop_event.clear()
        self._poll_thread = threading.Thread(
            target=self._poll_loop, name="app-poll-loop", daemon=True
        )
        self._poll_thread.start()

    def _stop_poll_loop(self) -> None:
        self._stop_event.set()
        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=2.0)

    def set_auto(self, enabled: bool) -> None:
        with self._lock:
            if self._state.auto_state == AutoState.FAULT:
                self._log_event_locked(
                    "aviso", "Recupere a falha antes de ativar o automático"
                )
            elif not enabled:
                self._transition_locked(AutoState.DISABLED, "Histerese desativada")
                self._command_compressor_locked(False)
            elif self._state.auto_state == AutoState.DISABLED:
                initial = (
                    AutoState.ON if self._state.plant.compressor_on else AutoState.OFF
                )
                self._t_last_change = 0.0
                self._transition_locked(initial, "Histerese ativada")
            snapshot_copy = self._clone_and_drain_events_locked()
        self._notify_ui(snapshot_copy)

    def recover_fault(self) -> None:
        """Transição explícita: FAULT -> DISABLED."""
        with self._lock:
            if self._state.auto_state == AutoState.FAULT:
                self._transition_locked(
                    AutoState.DISABLED, "Falha reconhecida pelo operador"
                )
            snapshot_copy = self._clone_and_drain_events_locked()
        self._notify_ui(snapshot_copy)

    def set_pressure_limits(self, p_min: float, p_max: float) -> None:
        if p_min >= p_max:
            return
        with self._lock:
            self._state.p_min = float(p_min)
            self._state.p_max = float(p_max)
            snapshot_copy = self._clone_and_drain_events_locked()

        self._record_operation(
            EventCategory.SYSTEM_LOG,
            f"Faixa de histerese alterada para {p_min:.2f} – {p_max:.2f} bar",
            new_value=f"{p_min:.2f}..{p_max:.2f}",
        )
        self._notify_ui(snapshot_copy)

    def select_driver(self, driver_code: int) -> None:
        reg = CompressorReg.SEL_DRIVER
        self.equipment.write_tag(reg, int(driver_code))
        self._record_operation(
            EventCategory.SYSTEM_LOG,
            f"Método de partida selecionado: {driver_code}",
            register_id=reg.address,
            new_value=str(driver_code),
        )

    def start_compressor(self) -> None:
        with self._lock:
            if self._state.auto_state != AutoState.DISABLED:
                return
            self._command_compressor_locked(True, source="operador")

    def stop_compressor(self) -> None:
        with self._lock:
            if self._state.auto_state != AutoState.DISABLED:
                return
            self._command_compressor_locked(False, source="operador")

    def reset_driver(self) -> None:
        with self._lock:
            drv = self._state.plant.selected_driver
        reg = DRIVER_CMD_MAP.get(drv)
        if reg:
            self.equipment.write_tag(reg, 2)  # 2 = Reset
            self._record_operation(
                EventCategory.SYSTEM_LOG,
                f"Reset enviado ao acionamento ({reg.name})",
                register_id=reg.address,
                new_value="2",
            )

    def set_ramps(self, acc: int, dcc: int) -> None:
        self.equipment.write_tag(CompressorReg.ATS48_ACC, int(acc))
        self.equipment.write_tag(CompressorReg.ATS48_DCC, int(dcc))
        self._record_operation(
            EventCategory.SYSTEM_LOG,
            f"Rampas alteradas: acel={acc}s, desacel={dcc}s",
            register_id=CompressorReg.ATS48_ACC.address,
            new_value=f"ACC={acc},DCC={dcc}",
        )

    def set_inverter_freq(self, hz: float) -> None:
        reg = CompressorReg.ATV31_SPEED
        self.equipment.write_tag(reg, float(hz))
        self._record_operation(
            EventCategory.SYSTEM_LOG,
            f"Frequência do inversor ajustada para {hz:.1f} Hz",
            register_id=reg.address,
            new_value=f"{hz:.1f}",
        )

    def set_valve(self, valve_num: int, open_valve: bool) -> None:
        reg = VALVE_REG_MAP.get(valve_num)
        if reg:
            self.equipment.write_tag(reg, bool(open_valve))
            acao = "ABERTA" if open_valve else "FECHADA"
            self._record_operation(
                EventCategory.STATE_CHANGE,
                f"Válvula XV-{valve_num} comandada: {acao}",
                register_id=reg.address,
                new_value=acao,
            )

    def reset_start_counter(self) -> None:
        with self._lock:
            self._state.starts_count = 0
            snapshot_copy = self._clone_and_drain_events_locked()
        self._record_operation(
            EventCategory.SYSTEM_LOG,
            "Contador de partidas zerado pelo operador",
            new_value="0",
        )
        self._notify_ui(snapshot_copy)

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                snap = self.equipment.read_snapshot().result(timeout=3.0)
                self._on_snapshot_received(snap, None)
            except Exception as exc:
                self._on_snapshot_received(None, exc)

            self._stop_event.wait(self.scan_s)

    def _on_snapshot_received(
        self, snap: Optional[PlantSnapshot], err: Optional[Exception]
    ) -> None:
        with self._lock:
            if err is not None or snap is None:
                c = self._state.connection
                self._state.connection = ConnectionState(
                    "FALHA", c.env, c.host, c.port, str(err)
                )
                self._transition_locked(
                    AutoState.FAULT, f"Falha crítica de comunicação: {err}"
                )
                snapshot_copy = self._clone_and_drain_events_locked()
                persist_snap = None
            else:
                self._state.plant = snap
                self._update_start_counter_locked(snap)
                self._evaluate_fsm_locked(snap)
                snapshot_copy = self._clone_and_drain_events_locked()
                persist_snap = snap

        if self.persistence and persist_snap is not None:
            try:
                self.persistence.save_state(self._snapshot_to_db_dict(persist_snap))
            except Exception:
                pass

        self._notify_ui(snapshot_copy)

    def _evaluate_fsm_locked(self, snap: PlantSnapshot) -> None:
        now = time.time()
        since = now - self._t_last_change

        if snap.high_pressure_alarm and self._state.auto_state != AutoState.FAULT:
            self._transition_locked(
                AutoState.FAULT, "Falha crítica: pressostato de alta atuado"
            )
            self._command_compressor_locked(False, source="segurança")
            self._state.t_min_remaining = 0.0
            return

        match self._state.auto_state:
            case AutoState.DISABLED:
                self._state.t_min_remaining = 0.0

            case AutoState.OFF:
                self._state.t_min_remaining = max(0.0, self.MIN_OFF_S - since)
                if snap.tank_pressure <= self._state.p_min and since >= self.MIN_OFF_S:
                    self._transition_locked(AutoState.ON, "Pressão <= Pmín")
                    self._command_compressor_locked(True, source="automático")

            case AutoState.ON:
                self._state.t_min_remaining = max(0.0, self.MIN_ON_S - since)
                if snap.tank_pressure >= self._state.p_max and since >= self.MIN_ON_S:
                    self._transition_locked(AutoState.OFF, "Pressão >= Pmáx")
                    self._command_compressor_locked(False, source="automático")

            case AutoState.FAULT:
                self._state.t_min_remaining = 0.0

    def _transition_locked(self, new_state: AutoState, reason: str) -> None:
        old_state = self._state.auto_state
        if old_state == new_state:
            return
        self._state.auto_state = new_state
        self._t_last_change = time.time()

        lvl = "alarme" if new_state == AutoState.FAULT else "info"
        msg = f"Estado: {old_state.name} -> {new_state.name} ({reason})"
        self._log_event_locked(lvl, msg)

        db_cat = (
            EventCategory.FAULT
            if new_state == AutoState.FAULT
            else EventCategory.STATE_CHANGE
        )
        self._record_operation(
            db_cat,
            msg,
            new_value=f"{old_state.name} -> {new_state.name}",
        )

    def _command_compressor_locked(
        self, turn_on: bool, source: str = "automático"
    ) -> None:
        reg = DRIVER_CMD_MAP.get(self._state.plant.selected_driver)
        if reg is None:
            self._log_event_locked(
                "aviso", "Nenhum método de partida selecionado no CLP"
            )
            return
        val = 1 if turn_on else 0
        self.equipment.write_tag(reg, val)
        acao = "LIGAR" if turn_on else "DESLIGAR"
        self._record_operation(
            EventCategory.STATE_CHANGE,
            f"Compressor comandado para {acao} ({source})",
            register_id=reg.address,
            new_value=acao,
        )

    def _update_start_counter_locked(self, snap: PlantSnapshot) -> None:
        is_on = snap.compressor_on
        if is_on and not self._last_compressor_on:
            self._state.starts_count += 1
        self._last_compressor_on = is_on

    def _log_event_locked(self, level: str, text: str) -> None:
        self._state.events.append((level, text))

    def _clone_and_drain_events_locked(self) -> DashboardState:
        events_copy = list(self._state.events)
        self._state.events.clear()
        return replace(
            self._state,
            plant=replace(self._state.plant, valves=dict(self._state.plant.valves)),
            connection=replace(self._state.connection),
            events=events_copy,
        )

    def _notify_ui(self, state_copy: DashboardState) -> None:
        if self.on_state_changed:
            self.on_state_changed(state_copy)
