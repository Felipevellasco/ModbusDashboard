"""Contrato entre a camada de apresentação (KivyUI) e a Application.

A interface só conversa com a Application através destes métodos. Quem
implementa a Application (camada de aplicação) precisa fornecer todos eles;
a FakeApplication em demo.py é uma implementação de referência.

Sentido Application -> UI (podem ser chamados de QUALQUER thread):
    ui.update(readings)                       # dict {tag: valor escalado} ou list[RegisterReading]
    ui.set_connection(state, env, host, port, message="")
        state: "CONECTADO" | "CONECTANDO" | "DESCONECTADO" | "FALHA"
        env:   "CLP" | "SIMULADOR"
    ui.log_event(texto, nivel="info")         # nivel: info | aviso | alarme
"""
from datetime import datetime
from typing import Callable, Protocol


class IApplication(Protocol):
    # ---- comunicação ----
    def connect(self, host: str, port: int, scan_s: float, env: str) -> None: ...
    def disconnect(self) -> None: ...

    # ---- compressor (comandos manuais) ----
    def select_driver(self, driver: int) -> None:
        """1 = Soft-start, 2 = Inversor, 3 = Direta (co.sel_driver)."""

    def start_compressor(self) -> None:
        """Liga pela partida selecionada (co.ats48 / co.atv31 / co.tesys = 1)."""

    def stop_compressor(self) -> None:
        """Desliga (= 0)."""

    def reset_driver(self) -> None:
        """Reset da partida selecionada (= 2)."""

    def set_ramps(self, acc_s: int, dcc_s: int) -> None:
        """co.ats48_acc / co.ats48_dcc (10 a 60 s)."""

    def set_inverter_freq(self, hz: float) -> None:
        """co.atv31_velocidade (0 a 60 Hz)."""

    # ---- válvulas ----
    def set_valve(self, n: int, aberta: bool) -> None:
        """n = 1..6. A Application converte para o bit/polaridade do CLP."""

    # ---- controle automático por faixa de pressão (histerese) ----
    def set_auto(self, enabled: bool) -> None: ...
    def set_pressure_limits(self, p_min: float, p_max: float) -> None: ...
    def reset_start_counter(self) -> None: ...

    # ---- histórico ----
    def query_history(self, tag: str, start: datetime, end: datetime,
                      callback: Callable[[list[tuple[datetime, float]], Exception | None], None]) -> None:
        """Consulta assíncrona (ORM). Chamar callback(pontos, erro) ao terminar."""
