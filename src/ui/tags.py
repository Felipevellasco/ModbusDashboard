"""Grandezas exibidas pela interface (bancada do compressor / pneumática).

A chave de cada item é o nome da tag na planilha "Tabelas CLP 2026.xlsx"
sem o prefixo "co." (ex.: co.pressao -> "pressao").

A interface NÃO lê Modbus: ela recebe os valores JÁ ESCALADOS (divididos
pelo "Div" da planilha) através de KivyUI.update(). A conversão de endereço,
tipo (4X / FP), escala e ordem de palavras é responsabilidade da camada de
equipamento (EquipmentService).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TagInfo:
    label: str          # nome curto mostrado ao operador
    desc: str           # descrição
    unit: str
    decimals: int = 1
    lo: float | None = None   # limite inferior de alarme (opcional)
    hi: float | None = None   # limite superior de alarme (opcional)


# Faixa da escala do indicador de pressão (kgf/cm²). Confirmar com o professor.
P_SCALE_MIN = 0.0
P_SCALE_MAX = 10.0

# Alarme de pressão muito alta (segurança; independe do Pmáx da histerese). Confirmar.
P_ALARM_HI = 9.0

# Pedir confirmação ("Tem certeza?") antes de comandos. False = comando direto, um clique.
CONFIRM_COMMANDS = False

# Faixas de ajuste do acionamento.
# Rampas: a planilha do CLP diz "10s a 60s" (co.ats48_acc / co.ats48_dcc).
# Frequência: planilha "0 a 60Hz", mas o inversor tem frequência mínima de operação (~10 Hz).
RAMP_MIN_S, RAMP_MAX_S = 10, 60
FREQ_MIN_HZ, FREQ_MAX_HZ = 10.0, 60.0

# Limites padrão da histerese (o operador altera na tela de Operação)
P_MIN_DEFAULT = 5.0
P_MAX_DEFAULT = 7.0

# Itens com DEFEITO na bancada.
# Enunciado (pág. 13, "Equipamentos indisponíveis"): "Itens com defeito, como válvulas
# proporcionais, não devem aparecer na interface."
# UNAVAILABLE: somem da interface e não recebem comando.
#     xv1   -> válvula XV-1 (o ramo dela some do sinóptico)
#     fv01  -> válvula proporcional eletropneumática (SMC VEF)
#     fit02 -> mede a vazão do ramo da XV-1 (FE-02); sem a XV-1 não tem utilidade
# OUT_OF_SERVICE: alternativa — aparecem em cinza tracejado com "FORA DE OPERAÇÃO"
#   e um aviso ao clicar, sem enviar comando. Vazio por padrão.
# Se algum item voltar a funcionar, é só tirar o nome daqui.
UNAVAILABLE = {"xv1", "fv01", "fit02"}
OUT_OF_SERVICE: set[str] = set()

TAGS: dict[str, TagInfo] = {
    # --- Processo (variáveis prioritárias da tela principal original) ---
    "pressao": TagInfo("PIT-01", "Pressão no reservatório TQ-01", "kgf/cm²", 2),
    "fit02": TagInfo("FIT-02", "Vazão no ramo da XV-1", "Nm³/min", 2),
    "fit03": TagInfo("FIT-03", "Vazão no ramo das XV-2 a XV-6", "Nm³/min", 2),
    "fv01": TagInfo("FV-01", "Abertura da válvula proporcional", "%", 1),
    "encoder": TagInfo("Veloc.", "Rotação do motor", "RPM", 0),
    "torque": TagInfo("Torque", "Torque no eixo", "N·m", 1),
    # --- Temperaturas do motor ---
    "temp_r": TagInfo("T enr. R", "Temperatura enrolamento R", "°C", 1, hi=100),
    "temp_s": TagInfo("T enr. S", "Temperatura enrolamento S", "°C", 1, hi=100),
    "temp_t": TagInfo("T enr. T", "Temperatura enrolamento T", "°C", 1, hi=100),
    "temp_carc": TagInfo("T carcaça", "Temperatura da carcaça", "°C", 1, hi=80),
    # --- Rede elétrica ---
    "tensao_rs": TagInfo("V RS", "Tensão de linha R-S", "V", 1),
    "tensao_st": TagInfo("V ST", "Tensão de linha S-T", "V", 1),
    "tensao_tr": TagInfo("V TR", "Tensão de linha T-R", "V", 1),
    "corrente_r": TagInfo("I R", "Corrente fase R", "A", 1),
    "corrente_s": TagInfo("I S", "Corrente fase S", "A", 1),
    "corrente_t": TagInfo("I T", "Corrente fase T", "A", 1),
    "corrente_n": TagInfo("I N", "Corrente de neutro", "A", 1),
    "corrente_media": TagInfo("I méd.", "Corrente média", "A", 1),
    "frequencia": TagInfo("Freq.", "Frequência da rede", "Hz", 2),
    "ativa_total": TagInfo("P total", "Potência ativa total", "W", 0),
    "reativa_total": TagInfo("Q total", "Potência reativa total", "VAr", 0),
    "aparente_total": TagInfo("S total", "Potência aparente total", "VA", 0),
    "fp_total": TagInfo("FP", "Fator de potência total", "", 3),
    "thd_corrente_r": TagInfo("THD I R", "THD de corrente fase R", "%", 1),
    "thd_tensao_rs": TagInfo("THD V RS", "THD de tensão R-S", "%", 1),
    "demanda_atual": TagInfo("Demanda", "Demanda atual", "W", 1),
    "energia_ativa": TagInfo("E ativa", "Energia ativa", "kWh", 0),
    # --- Acionamento ---
    "atv31_velocidade": TagInfo("Freq. inv.", "Referência do inversor", "Hz", 1),
    "ats48_acc": TagInfo("Rampa acel.", "Rampa de aceleração", "s", 0),
    "ats48_dcc": TagInfo("Rampa desac.", "Rampa de desaceleração", "s", 0),
}

# Tags booleanas / de estado esperadas em update() (não são grandezas):
#   xv1..xv6       -> True = ABERTA, False = FECHADA (já com a polaridade corrigida
#                     pela camada de equipamento; a planilha tem as duas versões!)
#   status_ats48, status_atv31, status_tesys -> 1 = partida ligada
#   indica_driver  -> 1 Soft-start, 2 Inversor, 3 Direta
#   pressostato    -> 1 = pressão alta
# Valores vindos da Application (não Modbus):
#   auto_state     -> "DISABLED" | "OFF" | "ON" | "FAULT"
#   partidas       -> nº de partidas no ensaio
#   p_min, p_max   -> limites da histerese em uso
#   t_min_restante -> s restantes do tempo mínimo (opcional)

DRIVERS = {1: "SOFT-START", 2: "INVERSOR", 3: "DIRETA"}

# Motor acoplado ao compressor (co.tipo_motor, 4X 708): 0 = nenhum, 1 = Verde, 2 = Azul.
# (Na aba Ventilador da planilha: Verde = alto rendimento, Azul = convencional.)
MOTORS = {1: "VERDE", 2: "AZUL"}

# Grupos de variáveis para tendência/histórico (mesma unidade no mesmo gráfico)
_TREND_GROUPS_ALL: dict[str, list[str]] = {
    "Pressão (PIT-01)": ["pressao"],
    "Vazões": ["fit02", "fit03"],
    "Rotação do motor": ["encoder"],
    "Torque": ["torque"],
    "Correntes": ["corrente_r", "corrente_s", "corrente_t"],
    "Temperaturas do motor": ["temp_r", "temp_s", "temp_t", "temp_carc"],
    "Potência ativa": ["ativa_total"],
}
# Grupos de variáveis para tendência (mesma unidade no mesmo gráfico), sem itens com defeito
TREND_GROUPS: dict[str, list[str]] = {}
for _nome, _tags in _TREND_GROUPS_ALL.items():
    _ok = [t_ for t_ in _tags if t_ not in UNAVAILABLE]
    if _ok:
        if _nome == "Vazões":
            _nome = "Vazão (" + " / ".join(TAGS[t_].label for t_ in _ok) + ")"
        TREND_GROUPS[_nome] = _ok

# Variáveis gravadas pelo histórico (consultáveis na tela Histórico)
HISTORY_VARS = [t_ for t_ in ("pressao", "fit02", "fit03", "encoder", "torque", "corrente_media",
                              "ativa_total", "temp_r", "temp_s", "temp_t", "temp_carc")
                if t_ not in UNAVAILABLE]
