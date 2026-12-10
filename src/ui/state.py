"""Estado da planta enviado pela Application à interface em KivyUI.update().

Uma "fotografia" (snapshot) de TUDO que a interface mostra, organizada em
dataclasses menores por assunto, para não virar uma struct gigante:

    PlantState
    ├── conexao      -> estado da comunicação e ambiente (CLP / simulador)
    ├── processo     -> pressão, vazões, pressostato
    ├── motor        -> rotação, torque, temperaturas
    ├── rede         -> tensões, correntes, potências, energia
    ├── acionamento  -> partida selecionada, status das partidas, rampas, frequência
    ├── valvulas     -> XV-1 a XV-6 (True = ABERTA)
    ├── controle     -> histerese: estado, Pmín, Pmáx, partidas
    └── eventos      -> mensagens novas desde o último update

Os nomes dos campos são os nomes da planilha sem o "co." e os valores já
chegam ESCALADOS (divididos pelo "Div"). None = valor não disponível.

Por que frozen (imutável) e um objeto novo a cada scan?
Em Python um objeto passado para uma função NÃO é copiado: a função recebe
uma referência (como um ponteiro no C). Como a leitura Modbus roda numa thread
e a tela em outra, se a Application alterasse o MESMO objeto enquanto a tela
lê, a tela poderia mostrar metade dado novo, metade dado velho. Criando um
PlantState novo a cada leitura (barato: ~50 números por segundo), cada tela
recebe a referência de uma fotografia que nunca muda. Sem cópia e sem corrida.
"""
import time
from dataclasses import dataclass, field, fields

Num = float | None
Flag = bool | None


@dataclass(frozen=True, slots=True)
class Conexao:
    estado: str = "DESCONECTADO"   # CONECTADO | CONECTANDO | DESCONECTADO | FALHA
    ambiente: str = "SIMULADOR"    # CLP | SIMULADOR
    host: str = "127.0.0.1"
    porta: int = 5020
    mensagem: str = ""


@dataclass(frozen=True, slots=True)
class Processo:
    pressao: Num = None        # co.pressao  (kgf/cm²)
    fit02: Num = None          # co.fit02    (Nm³/min)
    fit03: Num = None          # co.fit03    (Nm³/min)
    fv01: Num = None           # co.fv01     (%) — só se a válvula estiver funcionando
    pressostato: Flag = None   # co.pressostato (True = pressão alta)


@dataclass(frozen=True, slots=True)
class Motor:
    encoder: Num = None        # rotação (RPM)
    torque: Num = None
    temp_r: Num = None
    temp_s: Num = None
    temp_t: Num = None
    temp_carc: Num = None


@dataclass(frozen=True, slots=True)
class Rede:
    tensao_rs: Num = None
    tensao_st: Num = None
    tensao_tr: Num = None
    corrente_r: Num = None
    corrente_s: Num = None
    corrente_t: Num = None
    corrente_n: Num = None
    corrente_media: Num = None
    frequencia: Num = None
    ativa_total: Num = None
    reativa_total: Num = None
    aparente_total: Num = None
    fp_total: Num = None
    thd_corrente_r: Num = None
    thd_tensao_rs: Num = None
    demanda_atual: Num = None
    energia_ativa: Num = None


@dataclass(frozen=True, slots=True)
class Acionamento:
    indica_driver: int | None = None   # 1 Soft-start, 2 Inversor, 3 Direta
    tipo_motor: int | None = None      # co.tipo_motor: 0 Desligado, 1 Verde, 2 Azul
    status_ats48: Flag = None          # True = partida soft ligada
    status_atv31: Flag = None          # True = partida inversor ligada
    status_tesys: Flag = None          # True = partida direta ligada
    atv31_velocidade: Num = None       # Hz
    ats48_acc: Num = None              # s
    ats48_dcc: Num = None              # s


@dataclass(frozen=True, slots=True)
class Valvulas:
    """True = ABERTA. A Application converte a polaridade do bit do CLP."""
    xv1: Flag = None
    xv2: Flag = None
    xv3: Flag = None
    xv4: Flag = None
    xv5: Flag = None
    xv6: Flag = None


@dataclass(frozen=True, slots=True)
class Controle:
    auto_state: str = "DISABLED"   # DISABLED | OFF | ON | FAULT (máquina de estados)
    partidas: int = 0              # partidas no ensaio
    p_min: float = 5.0
    p_max: float = 7.0
    t_min_restante: float = 0.0    # s até liberar a próxima partida/parada


@dataclass(frozen=True, slots=True)
class PlantState:
    conexao: Conexao = field(default_factory=Conexao)
    processo: Processo = field(default_factory=Processo)
    motor: Motor = field(default_factory=Motor)
    rede: Rede = field(default_factory=Rede)
    acionamento: Acionamento = field(default_factory=Acionamento)
    valvulas: Valvulas = field(default_factory=Valvulas)
    controle: Controle = field(default_factory=Controle)
    eventos: tuple[tuple[str, str], ...] = ()   # ((nivel, texto), ...) nivel: info | aviso | alarme
    timestamp: float = field(default_factory=time.time)

    # grupos lidos da planta (ficam "congelados" com "?" se a conexão cair)
    MEDICOES = ("processo", "motor", "rede", "acionamento", "valvulas")

    @classmethod
    def from_flat(cls, d: dict, conexao: Conexao | None = None, eventos=()) -> "PlantState":
        """Monta um PlantState a partir de {nome_da_tag: valor} (chaves desconhecidas são ignoradas).

        Útil para a Application: ela pode juntar as leituras num dict e chamar
        PlantState.from_flat(leituras, conexao=Conexao("CONECTADO", ...)).
        """
        grupos = {}
        for g, typ in (("processo", Processo), ("motor", Motor), ("rede", Rede),
                       ("acionamento", Acionamento), ("valvulas", Valvulas), ("controle", Controle)):
            kw = {f.name: d[f.name] for f in fields(typ) if f.name in d}
            grupos[g] = typ(**kw)
        return cls(conexao=conexao or Conexao(), eventos=tuple(eventos), **grupos)

    def flat(self, grupos=None) -> dict:
        """Achata os grupos num dicionário {nome_da_tag: valor} para a tela."""
        out = {}
        for g in grupos or (*self.MEDICOES, "controle"):
            sub = getattr(self, g)
            for f in fields(sub):
                out[f.name] = getattr(sub, f.name)
        return out
