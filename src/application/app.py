import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from typing import Callable, Optional

from src.domain.models import PlantSnapshot
from src.communications.equipment import CompressorReg, EquipmentService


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

    def __init__(self, equipment: EquipmentService, persistence=None):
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
        """Transição explícita: FAULT -> DISABLED (conforme diagrama de estados)."""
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
        self._notify_ui(snapshot_copy)

    def select_driver(self, driver_code: int) -> None:
        self.equipment.write_tag(CompressorReg.SEL_DRIVER, int(driver_code))

    def start_compressor(self) -> None:
        with self._lock:
            if self._state.auto_state != AutoState.DISABLED:
                return
            self._command_compressor_locked(True)

    def stop_compressor(self) -> None:
        with self._lock:
            if self._state.auto_state != AutoState.DISABLED:
                return
            self._command_compressor_locked(False)

    def reset_driver(self) -> None:
        with self._lock:
            drv = self._state.plant.selected_driver
        reg = DRIVER_CMD_MAP.get(drv)
        if reg:
            self.equipment.write_tag(reg, 2)  # 2 = Reset

    def set_ramps(self, acc: int, dcc: int) -> None:
        self.equipment.write_tag(CompressorReg.ATS48_ACC, int(acc))
        self.equipment.write_tag(CompressorReg.ATS48_DCC, int(dcc))

    def set_inverter_freq(self, hz: float) -> None:
        self.equipment.write_tag(CompressorReg.ATV31_SPEED, float(hz))

    def set_valve(self, valve_num: int, open_valve: bool) -> None:
        reg = VALVE_REG_MAP.get(valve_num)
        if reg:
            # No CSV: Aberta = 0, Fechada = 1
            self.equipment.write_tag(reg, not open_valve)

    def reset_start_counter(self) -> None:
        with self._lock:
            self._state.starts_count = 0
            snapshot_copy = self._clone_and_drain_events_locked()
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
                self.persistence.saveState(persist_snap)
            except Exception:
                pass

        self._notify_ui(snapshot_copy)

    def _evaluate_fsm_locked(self, snap: PlantSnapshot) -> None:
        now = time.time()
        since = now - self._t_last_change

        # Condição de falha crítica (pressostato alto) -> FAULT a partir de qualquer estado
        if snap.high_pressure_alarm and self._state.auto_state != AutoState.FAULT:
            self._transition_locked(
                AutoState.FAULT, "Falha crítica: pressostato de alta atuado"
            )
            self._command_compressor_locked(False)
            self._state.t_min_remaining = 0.0
            return

        match self._state.auto_state:
            case AutoState.DISABLED:
                self._state.t_min_remaining = 0.0

            case AutoState.OFF:
                self._state.t_min_remaining = max(0.0, self.MIN_OFF_S - since)
                if snap.tank_pressure <= self._state.p_min and since >= self.MIN_OFF_S:
                    self._transition_locked(AutoState.ON, "Pressão <= Pmín")
                    self._command_compressor_locked(True)

            case AutoState.ON:
                self._state.t_min_remaining = max(0.0, self.MIN_ON_S - since)
                if snap.tank_pressure >= self._state.p_max and since >= self.MIN_ON_S:
                    self._transition_locked(AutoState.OFF, "Pressão >= Pmáx")
                    self._command_compressor_locked(False)

            case AutoState.FAULT:
                self._state.t_min_remaining = 0.0

    def _transition_locked(self, new_state: AutoState, reason: str) -> None:
        old_state = self._state.auto_state
        if old_state == new_state:
            return
        self._state.auto_state = new_state
        self._t_last_change = time.time()
        lvl = "alarme" if new_state == AutoState.FAULT else "info"
        self._log_event_locked(
            lvl, f"Estado: {old_state.name} -> {new_state.name} ({reason})"
        )

    def _command_compressor_locked(self, turn_on: bool) -> None:
        reg = DRIVER_CMD_MAP.get(self._state.plant.selected_driver)
        if reg is None:
            self._log_event_locked(
                "aviso", "Nenhum método de partida selecionado no CLP"
            )
            return
        self.equipment.write_tag(reg, 1 if turn_on else 0)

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
