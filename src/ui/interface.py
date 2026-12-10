"""Contrato entre a camada de apresentação (KivyUI) e a Application.

A interface só conversa com a Application através destes métodos. Quem
implementa a Application (camada de aplicação) precisa fornecer todos eles;
a FakeApplication em demo.py é uma implementação de referência.

Sentido Application -> UI: UMA função só, pode ser chamada de QUALQUER thread:
    ui.update(PlantState(...))   # ver state.py

    O PlantState leva tudo que a tela mostra: conexão (estado/ambiente/IP),
    medições escaladas, válvulas, estado do acionamento, controle por histerese
    (auto_state, partidas, p_min, p_max) e os eventos novos.
    Crie um PlantState NOVO a cada scan (é imutável). Atalho:
        PlantState.from_flat({"pressao": 5.2, "fit02": 0.3, ...},
                             conexao=Conexao("CONECTADO", "SIMULADOR", "127.0.0.1", 5020))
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

    def select_motor(self, motor: int) -> None:
        """1 = motor Verde, 2 = motor Azul (co.tipo_motor)."""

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
    def recover_fault(self) -> None:
        """Reconhece a falha do automático (FAULT -> DISABLED)."""
    def set_pressure_limits(self, p_min: float, p_max: float) -> None: ...
    def reset_start_counter(self) -> None: ...

    # ---- histórico ----
    def query_history(self, tag: str, start: datetime, end: datetime,
                      callback: Callable[[list[tuple[datetime, float]], Exception | None], None]) -> None:
        """Consulta assíncrona (ORM). Chamar callback(pontos, erro) ao terminar."""
