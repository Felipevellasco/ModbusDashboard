"""Simulador da bancada do compressor como servidor Modbus TCP (emula o CLP).

Mesmo esquema da aula de cliente/servidor: uma classe que cria o DataBank e o
ModbusServer do pyModbusTCP e um laço que atualiza a planta a cada passo.
O cliente (EquipmentService / ExModbusClient) conecta nele como se fosse o CLP:

    python -m src.simulador.simulador_compressor              # 127.0.0.1:5020
    python -m src.simulador.simulador_compressor --port 502   # outra porta

ou, de dentro de outro código:

    from src.simulador.simulador_compressor import SimuladorCompressor
    sim = SimuladorCompressor("127.0.0.1", 5020)
    sim.start()      # roda em segundo plano (thread)
    ...
    sim.stop()

Os endereços, tipos (4X = int16, FP = float32 em 2 registradores)
e escalas ("Div") seguem a aba "Compressor" da planilha Tabelas_CLP_2026.xlsx.
Floats com a palavra baixa primeiro e válvulas com bit 1 = aberta, como na bancada.
O valor guardado no registrador é o valor de engenharia multiplicado pelo Div
(ex.: 25,3 °C com Div 10 -> 253).

Modelo da planta (simplificado, mesmo do modo demo da interface):
    dp/dt = enchimento(rotação) - vazamento - consumo das válvulas abertas
"""
import argparse
import math
import random
import struct
import threading
import time

from pyModbusTCP.server import DataBank, ModbusServer

# --------------------------------------------------------------------------- #
# Mapa de registradores (aba "Compressor" da planilha)
# --------------------------------------------------------------------------- #
# Leituras (o simulador escreve)
TIPO_MOTOR = 708        # 4X  0 = desligado, 1 = verde, 2 = azul (também aceita escrita)
PRESSOSTATO = 710       # 4X  1 = pressão alta
VALVULAS = 712          # 4X  bits 0..5 = XV-1..XV-6  (ABERTA = 1, FECHADA = 0, como na bancada)
TEMP_R, TEMP_S, TEMP_T, TEMP_CARC = 700, 702, 704, 706   # FP, Div 10
PRESSAO = 714           # FP  kgf/cm²
FIT02 = 716             # FP  Nm³/min
FIT03 = 718             # FP  Nm³/min
THD_TENSAO_RS = 804     # 4X  Div 10
FREQUENCIA = 830        # 4X  Div 100
CORRENTE_R, CORRENTE_S, CORRENTE_T, CORRENTE_N = 840, 841, 842, 843   # 4X Div 10
CORRENTE_MEDIA = 845    # 4X  Div 10
TENSAO_RS, TENSAO_ST, TENSAO_TR = 847, 848, 849          # 4X Div 10
ATIVA_TOTAL = 855       # 4X  W
REATIVA_TOTAL = 859     # 4X  VAr
APARENTE_TOTAL = 863    # 4X  VA
FP_TOTAL = 871          # 4X  Div 1000
THD_CORRENTE_R = 874    # 4X  Div 10
ENCODER = 884           # FP  rotação do motor em Hz (rotações por segundo)
STATUS_ATS48, STATUS_ATV31, STATUS_TESYS = 886, 888, 890  # 4X 1 = ligada
DEMANDA_ATUAL = 1205    # 4X  Div 10
ENERGIA_ATIVA = 1210    # 4X  kWh
INDICA_DRIVER = 1216    # 4X  1 soft, 2 inversor, 3 direta
HABILITA = 1328         # 4X  bit 1: 0 = rodando, 1 = parado
TORQUE = 1420           # FP  N·m

# Comandos / ajustes (o cliente escreve)
CMD_ATV31 = 1312        # 4X  1 liga, 0 desliga, 2 reset (inversor)
ATV31_VELOCIDADE = 1313  # 4X  Div 10 (Hz)
CMD_ATS48 = 1316        # 4X  1 liga, 0 desliga, 2 reset (soft-start)
ATS48_ACC = 1317        # 4X  s
ATS48_DCC = 1318        # 4X  s
CMD_TESYS = 1319        # 4X  1 liga, 0 desliga, 2 reset (direta)
SEL_DRIVER = 1324       # 4X  1 soft, 2 inversor, 3 direta

CMD_POR_DRIVER = {1: CMD_ATS48, 2: CMD_ATV31, 3: CMD_TESYS}
STATUS_POR_DRIVER = {1: STATUS_ATS48, 2: STATUS_ATV31, 3: STATUS_TESYS}

# --------------------------------------------------------------------------- #
# Parâmetros do modelo
# --------------------------------------------------------------------------- #
RPM_NOMINAL = 1750.0
ENCHIMENTO = 0.16       # kgf/cm² por s com o motor na rotação nominal
VAZAMENTO = 0.002       # fração da pressão perdida por s (vazamentos)
CONSUMO_VALVULA = 0.12  # queda de pressão por (Nm³/min) consumido
PRESSOSTATO_ATUA = 8.5  # kgf/cm²
# Ordem das palavras dos floats (FP): o CLP da bancada manda a palavra BAIXA primeiro
# (o ExModbusClient do grupo lê assim desde o commit "corrige decodificação de float").
FLOAT_PALAVRA_BAIXA_PRIMEIRO = True
# Defeitos da bancada: a XV-1 não abre (o bit é aceito, mas ela continua fechada).
VALVULAS_COM_DEFEITO = {1}
# Qual ramo cada FIT mede. Na bancada o FE-02 fica no ramo da XV-1 (foto);
# a descrição da planilha diz o contrário. Troque aqui se o ensaio mostrar outra coisa.
FIT02_MEDE_RAMO_XV1 = True


class SimuladorCompressor:
    """Servidor Modbus TCP que emula o CLP da bancada do compressor."""

    def __init__(self, host="127.0.0.1", port=5020, passo_s=0.2, verbose=True):
        self._db = DataBank()
        self._server = ModbusServer(host=host, port=port, no_block=True, data_bank=self._db)
        self.host, self.port = host, port
        self.passo_s = passo_s
        self.verbose = verbose
        self._parar = threading.Event()
        self._thread = None

        # estado interno da planta
        self.p = 4.2            # pressão (kgf/cm²)
        self.rpm = 0.0
        self.temp = 30.0
        self.energia = 1520.0   # kWh
        self.rodando = False
        self.driver = 0

        self._inicializa_registradores()

    # ------------------------------------------------------------------ #
    # Acesso aos registradores
    # ------------------------------------------------------------------ #
    def set_float(self, address, value):
        hi, lo = struct.unpack(">HH", struct.pack(">f", float(value)))
        self._db.set_holding_registers(address, [lo, hi] if FLOAT_PALAVRA_BAIXA_PRIMEIRO else [hi, lo])

    def get_float(self, address):
        regs = self._db.get_holding_registers(address, 2)
        if regs and len(regs) == 2:
            hi, lo = (regs[1], regs[0]) if FLOAT_PALAVRA_BAIXA_PRIMEIRO else (regs[0], regs[1])
            return struct.unpack(">f", struct.pack(">HH", hi, lo))[0]
        return 0.0

    def set_int(self, address, value):
        v = int(round(value))
        self._db.set_holding_registers(address, [max(0, min(65535, v))])

    def get_int(self, address):
        regs = self._db.get_holding_registers(address, 1)
        return regs[0] if regs else 0

    def _inicializa_registradores(self):
        self.set_int(TIPO_MOTOR, 1)              # motor verde acoplado
        self.set_int(PRESSOSTATO, 0)
        self.set_int(VALVULAS, 0)                # todas FECHADAS (0 = fechada)
        self.set_int(SEL_DRIVER, 0)
        self.set_int(INDICA_DRIVER, 0)
        for reg in (CMD_ATS48, CMD_ATV31, CMD_TESYS):
            self.set_int(reg, 0)
        self.set_int(ATS48_ACC, 10)
        self.set_int(ATS48_DCC, 10)
        self.set_int(ATV31_VELOCIDADE, 600)      # 60,0 Hz (Div 10)
        self.set_int(HABILITA, 1 << 1)           # parado
        self._escreve_saidas(0.0)

    # ------------------------------------------------------------------ #
    # Modelo
    # ------------------------------------------------------------------ #
    def passo(self, dt):
        """Lê os comandos escritos pelo cliente, avança a planta e escreve as medições."""
        # partida selecionada (retorno imediato)
        sel = self.get_int(SEL_DRIVER)
        if sel in CMD_POR_DRIVER and not self.rodando:
            self.driver = sel
        self.set_int(INDICA_DRIVER, self.driver)

        # comando da partida selecionada: 1 liga, 0 desliga, 2 reset
        if self.driver in CMD_POR_DRIVER:
            cmd = self.get_int(CMD_POR_DRIVER[self.driver])
            if cmd == 2:                              # reset: para e volta o comando a 0
                self.rodando = False
                self.set_int(CMD_POR_DRIVER[self.driver], 0)
            else:
                self.rodando = cmd == 1
        else:
            self.rodando = False

        # válvulas: bit 1 = aberta (testado na bancada); as com defeito ficam sempre fechadas
        palavra = self.get_int(VALVULAS)
        forcada = palavra
        for n in VALVULAS_COM_DEFEITO:
            forcada &= ~(1 << (n - 1))
        if forcada != palavra:          # só reescreve se precisou forçar a válvula com defeito
            palavra = forcada
            self.set_int(VALVULAS, palavra)
        aberta = {n: bool((palavra >> (n - 1)) & 1) for n in range(1, 7)}

        # rotação com rampa (rampas do soft/inversor; partida direta é quase instantânea)
        freq = self.get_int(ATV31_VELOCIDADE) / 10.0 if self.driver == 2 else 60.0
        alvo = RPM_NOMINAL * freq / 60.0 if self.rodando else 0.0
        if self.driver == 3:
            rampa = RPM_NOMINAL / 0.5
        else:
            t = max(1, self.get_int(ATS48_ACC if self.rodando else ATS48_DCC))
            rampa = RPM_NOMINAL / t
        self.rpm += max(-rampa * dt, min(rampa * dt, alvo - self.rpm))

        # pressão
        q = {n: (0.05 * self.p if aberta[n] else 0.0) for n in aberta}
        enchimento = ENCHIMENTO * self.rpm / RPM_NOMINAL
        saida = VAZAMENTO * self.p + CONSUMO_VALVULA * sum(q.values())
        self.p = max(0.0, self.p + (enchimento - saida) * dt)

        # temperatura do motor sobe ligado e esfria parado
        self.temp += ((60.0 if self.rodando else 30.0) - self.temp) * 0.004 * dt

        self._escreve_saidas(dt, q)

    def _escreve_saidas(self, dt, q=None):
        q = q or {n: 0.0 for n in range(1, 7)}

        def ruido(x, s=0.01):
            return x * (1 + random.gauss(0, s))

        carga = self.rpm / RPM_NOMINAL
        i = 0.15 + 3.2 * carga * (0.6 + 0.06 * self.p)   # ~0,15 A parado
        p_ativa = 220 * math.sqrt(3) * i * 0.82
        self.energia += p_ativa * dt / 3.6e6

        ramo_xv1 = q[1]
        ramo_xv2_6 = sum(q[n] for n in range(2, 7))
        fit02, fit03 = (ramo_xv1, ramo_xv2_6) if FIT02_MEDE_RAMO_XV1 else (ramo_xv2_6, ramo_xv1)

        # FP (float32)
        self.set_float(PRESSAO, ruido(self.p, 0.004))
        self.set_float(FIT02, ruido(fit02, 0.02))
        self.set_float(FIT03, ruido(fit03, 0.02))
        self.set_float(ENCODER, ruido(self.rpm / 60.0, 0.003))          # Hz
        self.set_float(TORQUE, ruido(2.0 + 6.0 * carga * (0.5 + 0.08 * self.p), 0.02) if self.rpm > 1 else 0.1)
        self.set_float(TEMP_R, ruido(self.temp + 2.0) * 10)               # Div 10
        self.set_float(TEMP_S, ruido(self.temp + 1.5) * 10)
        self.set_float(TEMP_T, ruido(self.temp + 2.2) * 10)
        self.set_float(TEMP_CARC, ruido(self.temp - 4.0) * 10)

        # 4X (int16, valor x Div)
        self.set_int(PRESSOSTATO, 1 if self.p > PRESSOSTATO_ATUA else 0)
        self.set_int(FREQUENCIA, ruido(60.0, 0.0005) * 100)
        for reg in (CORRENTE_R, CORRENTE_S, CORRENTE_T):
            self.set_int(reg, ruido(i, 0.02) * 10)
        self.set_int(CORRENTE_N, ruido(0.12, 0.1) * 10)
        self.set_int(CORRENTE_MEDIA, ruido(i, 0.01) * 10)
        self.set_int(TENSAO_RS, ruido(220.4, 0.003) * 10)
        self.set_int(TENSAO_ST, ruido(219.1, 0.003) * 10)
        self.set_int(TENSAO_TR, ruido(221.0, 0.003) * 10)
        self.set_int(ATIVA_TOTAL, ruido(p_ativa, 0.02))
        self.set_int(REATIVA_TOTAL, ruido(p_ativa * 0.7, 0.02))
        self.set_int(APARENTE_TOTAL, ruido(p_ativa * 1.22, 0.02))
        self.set_int(FP_TOTAL, ruido(0.82, 0.005) * 1000)
        self.set_int(THD_CORRENTE_R, (4.5 if self.rodando else 0.0) * 10)
        self.set_int(THD_TENSAO_RS, ruido(2.1, 0.05) * 10)
        self.set_int(DEMANDA_ATUAL, ruido(p_ativa, 0.01) * 10)
        self.set_int(ENERGIA_ATIVA, self.energia)
        for drv, reg in STATUS_POR_DRIVER.items():
            self.set_int(reg, 1 if (self.rodando and self.driver == drv) else 0)
        self.set_int(HABILITA, 0 if self.rodando else (1 << 1))

    # ------------------------------------------------------------------ #
    # Execução
    # ------------------------------------------------------------------ #
    def run(self):
        """Inicia o servidor e roda o laço da planta (bloqueia até Ctrl+C ou stop())."""
        self._server.start()
        print(f"Simulador do compressor (emulador do CLP) em {self.host}:{self.port}")
        ultimo, ultimo_print = time.time(), 0.0
        try:
            while not self._parar.is_set():
                agora = time.time()
                self.passo(agora - ultimo)
                ultimo = agora
                if self.verbose and agora - ultimo_print >= 1.0:
                    ultimo_print = agora
                    palavra = self.get_int(VALVULAS)
                    abertas = [f"XV-{n}" for n in range(1, 7) if (palavra >> (n - 1)) & 1]
                    print(f"P={self.p:5.2f} kgf/cm² | partida={self.driver} "
                          f"{'LIGADO' if self.rodando else 'DESLIGADO'} | {self.rpm:6.0f} RPM | "
                          f"abertas: {', '.join(abertas) or 'nenhuma'}")
                self._parar.wait(self.passo_s)
        except KeyboardInterrupt:
            pass
        finally:
            self._server.stop()
            print("Simulador parado.")

    def start(self):
        """Roda em uma thread (útil para testes ou para subir junto com a interface)."""
        self._parar.clear()
        self._thread = threading.Thread(target=self.run, name="simulador-compressor", daemon=True)
        self._thread.start()

    def stop(self):
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=2.0)


def main():
    ap = argparse.ArgumentParser(description="Simulador Modbus TCP da bancada do compressor")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5020)
    ap.add_argument("--quiet", action="store_true", help="não imprime o estado a cada segundo")
    args = ap.parse_args()
    SimuladorCompressor(args.host, args.port, verbose=not args.quiet).run()


if __name__ == "__main__":
    main()
