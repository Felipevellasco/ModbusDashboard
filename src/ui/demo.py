"""Modo demonstração da interface — roda SEM CLP, SEM simulador e SEM banco.

    python -m src.ui.demo

A FakeApplication implementa o mesmo contrato (interface.IApplication) que a
Application real vai implementar, com uma planta pneumática sintética:
pressão sobe com o compressor ligado e cai com as válvulas abertas.

Atalhos para testar condições anormais:
    F8  congela as leituras (simula perda de comunicação sem aviso -> "?" desatualizado)
    F9  liga/desliga o pressostato (pressão alta)
    F10 faz o compressor parar de responder aos comandos (falha de comando)
Conectar com ambiente "CLP" no modo demo resulta em FALHA (não há rede do laboratório).
"""
import math
import random
import threading
import time
from datetime import datetime

from kivy.core.window import Window

from .app import KivyUI
from .state import Conexao, PlantState
from .tags import P_MAX_DEFAULT, P_MIN_DEFAULT

MIN_ON_S = 15.0    # tempo mínimo ligado (demo)
MIN_OFF_S = 10.0   # tempo mínimo desligado (demo)


class FakeApplication:
    def __init__(self):
        self.ui = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self.scan_s = 1.0
        self.frozen = False
        self.motor_dead = False
        self.pressostato = False
        # planta
        self.p = 4.2
        self.rpm = 0.0
        self.temp = 32.0
        self.running = False
        self.motor_cmd = False
        self.motor_cmd_t = 0.0
        self.driver_sel = 0
        self.driver_fb = 0
        self.motor_sel = 0      # 1 verde, 2 azul
        self.acc, self.dcc, self.freq = 10, 10, 60.0
        self.valves = {n: False for n in range(1, 7)}
        self.valve_cmd = {}
        self.energy = 1520.0
        # automático
        self.auto = "DISABLED"
        self.p_min, self.p_max = P_MIN_DEFAULT, P_MAX_DEFAULT
        self.partidas = 0
        self.t_change = 0.0
        self.history = []  # (datetime, dict)
        self.conexao = Conexao()

    # ------------------------------------------------------------ conexão
    def connect(self, host, port, scan_s, env):
        self.scan_s = scan_s

        def work():
            time.sleep(1.0)
            if env == "CLP":
                self.conexao = Conexao("FALHA", env, host, port, "(timeout: CLP inacessível no modo demo)")
                self.ui.update(PlantState.from_flat(self._controle(), conexao=self.conexao))
                return
            self.conexao = Conexao("CONECTADO", env, host, port)
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        threading.Thread(target=work, daemon=True).start()

    def disconnect(self):
        self._stop.set()
        self.conexao = Conexao("DESCONECTADO", self.conexao.ambiente, self.conexao.host, self.conexao.porta)
        self.ui.update(PlantState.from_flat(self._controle(), conexao=self.conexao))

    def stop(self):
        self._stop.set()

    def _controle(self):
        return {"auto_state": self.auto, "partidas": self.partidas,
                "p_min": self.p_min, "p_max": self.p_max}

    # ------------------------------------------------------------ comandos
    def select_driver(self, d):
        self.driver_sel = d

    def select_motor(self, m):
        self.motor_sel = m

    def start_compressor(self):
        self._motor(True)

    def stop_compressor(self):
        self._motor(False)

    def _motor(self, on):
        with self._lock:
            self.motor_cmd, self.motor_cmd_t = on, time.time()

    def reset_driver(self):
        self.motor_dead = False

    def set_ramps(self, acc, dcc):
        self.acc, self.dcc = acc, dcc

    def set_inverter_freq(self, hz):
        self.freq = hz

    def set_valve(self, n, aberta):
        with self._lock:
            self.valve_cmd[n] = (aberta, time.time())

    def set_auto(self, enabled):
        with self._lock:
            if not enabled:
                self.auto = "DISABLED"
            else:
                # começa no estado que corresponde ao compressor AGORA: se já está ligado,
                # entra em ON (vai desligar no Pmáx); se desligado, entra em OFF.
                self.auto = "ON" if self.running else "OFF"
                self.t_change = 0.0   # não segura pelo tempo mínimo na entrada

    def recover_fault(self):
        with self._lock:
            if self.auto == "FAULT":
                self.auto = "DISABLED"

    def set_pressure_limits(self, pmin, pmax):
        self.p_min, self.p_max = pmin, pmax

    def reset_start_counter(self):
        self.partidas = 0

    def query_history(self, tag, start, end, callback):
        def work():
            time.sleep(0.3)  # simula a consulta ao banco
            pts = [(t, d[tag]) for t, d in list(self.history) if start <= t <= end and tag in d]
            callback(pts, None)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ planta
    def _loop(self):
        last = time.time()
        while not self._stop.is_set():
            now = time.time()
            dt, last = now - last, now
            with self._lock:
                d = self._step(now, dt)
            self.history.append((datetime.now(), d))
            if not self.frozen:
                # uma fotografia NOVA por scan (imutável): a tela nunca lê dado pela metade
                self.ui.update(PlantState.from_flat(d, conexao=self.conexao))
            self._stop.wait(self.scan_s)

    def _step(self, now, dt):
        # retorno da partida selecionada
        self.driver_fb = self.driver_sel
        # retorno das válvulas (0,6 s)
        for n, (want, t) in list(self.valve_cmd.items()):
            if now - t > 0.6:
                self.valves[n] = want
                del self.valve_cmd[n]
        # pressostato atuado com o automático ligado -> FAULT (desliga o compressor)
        if (self.pressostato or self.p > self.p_max + 1.5) and self.auto in ("OFF", "ON"):
            self.auto, self.motor_cmd, self.motor_cmd_t = "FAULT", False, now
        # automático por faixa de pressão (histerese + tempos mínimos)
        t_rest = 0.0
        if self.auto != "DISABLED":
            since = now - self.t_change
            if self.auto == "OFF" and self.p <= self.p_min:
                if since >= MIN_OFF_S:
                    self.motor_cmd, self.motor_cmd_t = True, now
                    self.auto, self.t_change = "ON", now
                    self.partidas += 1
                else:
                    t_rest = MIN_OFF_S - since
            elif self.auto == "ON" and self.p >= self.p_max:
                if since >= MIN_ON_S:
                    self.motor_cmd, self.motor_cmd_t = False, now
                    self.auto, self.t_change = "OFF", now
                else:
                    t_rest = MIN_ON_S - since
        # retorno do motor (1 s) — a menos que F10 tenha "quebrado" o acionamento
        if not self.motor_dead and self.motor_cmd != self.running and now - self.motor_cmd_t > 1.0:
            if self.motor_cmd and self.driver_fb and self.motor_sel:
                self.running = True
                if self.auto == "DISABLED":
                    self.partidas += 1
            elif not self.motor_cmd:
                self.running = False
            self.t_change = now if self.auto == "DISABLED" else self.t_change
        # dinâmica
        f = (self.freq if self.driver_fb == 2 else 60.0) / 60.0
        target = 1750 * f if self.running else 0.0
        ramp = 1750 / (self.acc if self.running else self.dcc)
        self.rpm += max(-ramp * dt, min(ramp * dt, target - self.rpm))
        q = {n: (0.05 * self.p if self.valves[n] else 0.0) for n in self.valves}
        fill = 0.16 * self.rpm / 1750
        out = 0.002 * self.p + sum(0.12 * v for v in q.values())
        self.p = max(0.0, self.p + (fill - out) * dt)
        self.temp += ((60 if self.running else 30) - self.temp) * 0.004 * dt
        load = self.rpm / 1750
        i = 0.15 + 3.2 * load * (0.6 + 0.06 * self.p)   # ~0,15 A parado (CLP, sensores)
        pw = 220 * math.sqrt(3) * i * 0.82
        self.energy += pw * dt / 3.6e6

        def n(x, s=0.01):
            return x * (1 + random.gauss(0, s))

        return {
            "pressao": round(n(self.p, 0.004), 3),
            "pressostato": bool(self.pressostato or self.p > self.p_max + 1.5),
            "fit02": round(n(q[1], 0.02), 3),
            "fit03": round(n(sum(q[k] for k in range(2, 7)), 0.02), 3),
            "encoder": round(n(self.rpm, 0.003), 0),
            "torque": round(n(2.0 + 6.0 * load * (0.5 + 0.08 * self.p), 0.02) if self.rpm > 1 else 0.1, 2),
            "temp_r": n(self.temp + 2), "temp_s": n(self.temp + 1.5), "temp_t": n(self.temp + 2.2),
            "temp_carc": n(self.temp - 4),
            "tensao_rs": n(220.4, 0.003), "tensao_st": n(219.1, 0.003), "tensao_tr": n(221.0, 0.003),
            "corrente_r": n(i, 0.02), "corrente_s": n(i, 0.02), "corrente_t": n(i, 0.02),
            "corrente_n": n(0.12, 0.1), "corrente_media": n(i, 0.01),
            "frequencia": n(60.0, 0.0005),
            "ativa_total": n(pw, 0.02), "reativa_total": n(pw * 0.7, 0.02),
            "aparente_total": n(pw * 1.22, 0.02), "fp_total": n(0.82, 0.005),
            "thd_corrente_r": n(4.5 if self.running else 0.0, 0.05), "thd_tensao_rs": n(2.1, 0.05),
            "demanda_atual": n(pw, 0.01), "energia_ativa": self.energy,
            "atv31_velocidade": self.freq, "ats48_acc": self.acc, "ats48_dcc": self.dcc,
            **{f"xv{k}": self.valves[k] for k in self.valves},
            "status_ats48": self.running and self.driver_fb == 1,
            "status_atv31": self.running and self.driver_fb == 2,
            "status_tesys": self.running and self.driver_fb == 3,
            "indica_driver": self.driver_fb,
            "tipo_motor": self.motor_sel,
            "auto_state": self.auto, "partidas": self.partidas,
            "p_min": self.p_min, "p_max": self.p_max, "t_min_restante": t_rest,
        }


def main():
    fake = FakeApplication()
    ui = KivyUI(fake)
    fake.ui = ui

    def on_key(_w, key, *_a):
        if key == 289:    # F8
            fake.frozen = not fake.frozen
            ui.log_event(f"[demo] leituras {'CONGELADAS' if fake.frozen else 'retomadas'}", "aviso")
        elif key == 290:  # F9
            fake.pressostato = not fake.pressostato
            ui.log_event(f"[demo] pressostato forçado {'ON' if fake.pressostato else 'OFF'}", "aviso")
        elif key == 291:  # F10
            fake.motor_dead = not fake.motor_dead
            ui.log_event(f"[demo] acionamento {'sem resposta' if fake.motor_dead else 'normal'}", "aviso")
    Window.bind(on_key_down=on_key)

    from kivy.clock import Clock
    Clock.schedule_once(lambda *_: ui.do_connect("127.0.0.1", "5020", "1"), 0.5)
    ui.run()


if __name__ == "__main__":
    main()
