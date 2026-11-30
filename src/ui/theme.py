"""Paleta da IHM seguindo a ISA-101 (IHM de alto desempenho).

Base neutra em tons de cinza. Cor de destaque só para condições que exigem
atenção (alarme, aviso, comando pendente, dado desatualizado). Estado de
equipamento é indicado por preenchimento + TEXTO, nunca só pela cor.
"""

# Fundo e superfícies
BG = (0.78, 0.78, 0.78, 1)          # fundo das telas
PANEL = (0.85, 0.85, 0.85, 1)       # painéis
PANEL_DARK = (0.70, 0.70, 0.70, 1)  # cabeçalhos
BORDER = (0.45, 0.45, 0.45, 1)

# Processo
PIPE = (0.40, 0.40, 0.40, 1)
EQUIP_ON = (0.22, 0.22, 0.22, 1)    # equipamento ligado / válvula fechada: preenchido escuro
EQUIP_OFF = (0.95, 0.95, 0.95, 1)   # equipamento desligado / válvula aberta: preenchido claro
TEXT = (0.08, 0.08, 0.08, 1)
TEXT_SOFT = (0.30, 0.30, 0.30, 1)
TEXT_ON_DARK = (1, 1, 1, 1)

# Destaques (reservados)
ALARM = (0.85, 0.10, 0.10, 1)       # alarme / falha
WARN = (1.00, 0.72, 0.00, 1)        # aviso / comando aguardando retorno
STALE = (0.55, 0.40, 0.75, 1)       # dado desatualizado (qualidade ruim)
INFO = (0.15, 0.35, 0.65, 1)        # seleção / informação

# Séries dos gráficos (cores sóbrias, distinguíveis)
SERIES = [
    (0.10, 0.25, 0.55, 1),
    (0.55, 0.30, 0.05, 1),
    (0.20, 0.45, 0.20, 1),
    (0.45, 0.10, 0.45, 1),
]
LIMIT_LINE = (0.85, 0.10, 0.10, 1)
