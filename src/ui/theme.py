"""Paletas da IHM: CLARO (padrão) e ESCURO (inspirado no Bootswatch "Darkly").

O que a ISA-101 pede (e as duas paletas respeitam):
- fundo de baixa saturação, sem cores vivas no processo em condição normal;
- cor forte RESERVADA para anormalidade (alarme, aviso, dado ruim), sempre com
  texto/símbolo junto — nunca só a cor;
- uma filosofia de cores única e consistente em todas as telas;
- fundo escolhido conforme a ILUMINAÇÃO do ambiente: claro para sala iluminada,
  bancada e projetor; escuro para sala de controle com luz baixa.
O verde de destaque (ACCENT, "Success" do Darkly) é usado só na NAVEGAÇÃO e nas
seleções da interface (aba ativa, opção escolhida), nunca para estado de processo.

Uso: theme.apply("claro") ou theme.apply("escuro"). Os outros módulos leem
as cores como theme.BG, theme.TEXT... na hora de desenhar.
"""


def _hex(h, a=1.0):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


CLARO = dict(
    # fundo e superfícies
    BG=_hex("#c4c4c4"), PANEL=_hex("#d6d6d6"), SURFACE=_hex("#f2f2f2"),
    PANEL_DARK=_hex("#b4b4b4"), BORDER=_hex("#737373"), GRID=_hex("#d0d0d0"),
    BAND=_hex("#cdcdcd"),
    # texto
    TEXT=_hex("#141414"), TEXT_SOFT=_hex("#4a4a4a"),
    # processo
    PIPE=_hex("#666666"), LINE=_hex("#141414"),
    EQUIP_ON=_hex("#383838"),         # ligado / fechada: preenchido escuro
    EQUIP_OFF=_hex("#f2f2f2"),        # desligado / aberta: vazado
    SYMBOL_ON_FILL=_hex("#ffffff"),   # traço desenhado sobre o preenchido
    UNKNOWN=_hex("#a0a0a0"),
    # interface
    BTN=_hex("#a6a6a6"), BTN_PRESSED=_hex("#8c8c8c"), ACCENT=_hex("#00a37a"),
    TEXT_ON_ACCENT=_hex("#ffffff"), INPUT_BG=_hex("#ffffff"),
    # anormalidade
    ALARM=_hex("#c62828"), WARN=_hex("#b26a00"), STALE=_hex("#7b55b5"), INFO=_hex("#1f5fa8"),
    # gráficos
    SERIES=[_hex("#1f4e8c"), _hex("#8c4a0b"), _hex("#2e7d32"), _hex("#6a1b9a")],
    LIMIT_LINE=_hex("#555555"),
)

ESCURO = dict(
    BG=_hex("#222222"), PANEL=_hex("#2b2b2b"), SURFACE=_hex("#303030"),
    PANEL_DARK=_hex("#3a3a3a"), BORDER=_hex("#4a4a4a"), GRID=_hex("#3a3a3a"),
    BAND=_hex("#3d3d3d"),
    TEXT=_hex("#f0f0f0"), TEXT_SOFT=_hex("#adb5bd"),
    PIPE=_hex("#7a7a7a"), LINE=_hex("#dee2e6"),
    EQUIP_ON=_hex("#dee2e6"),         # ligado / fechada: preenchido claro
    EQUIP_OFF=_hex("#2b2b2b"),
    SYMBOL_ON_FILL=_hex("#222222"),
    UNKNOWN=_hex("#555555"),
    BTN=_hex("#444444"), BTN_PRESSED=_hex("#4a4a4a"), ACCENT=_hex("#00bc8c"),
    TEXT_ON_ACCENT=_hex("#ffffff"), INPUT_BG=_hex("#303030"),
    ALARM=_hex("#e74c3c"), WARN=_hex("#f39c12"), STALE=_hex("#b39ddb"), INFO=_hex("#3498db"),
    SERIES=[_hex("#5dade2"), _hex("#f7dc6f"), _hex("#48c9b0"), _hex("#eb984e")],
    LIMIT_LINE=_hex("#adb5bd"),
)

TEMAS = {"claro": CLARO, "escuro": ESCURO}
NOME = "claro"


def apply(nome: str) -> None:
    """Troca a paleta ativa (as variáveis deste módulo)."""
    global NOME
    NOME = nome
    globals().update(TEMAS[nome])


apply(NOME)   # padrão: claro
