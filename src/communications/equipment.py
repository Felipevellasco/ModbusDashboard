from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum, IntEnum, auto
from typing import Any, Optional

from src.domain.models import PlantSnapshot
from src.communications.transport import ExModbusClient


class RegType(IntEnum):
    X4 = auto()  # = int16
    FP = auto()  # = float32


@dataclass(frozen=True)
class RegSpec:
    address: int
    tipo: RegType = RegType.X4
    bit: Optional[int] = None
    div: float = 1.0


class CompressorReg(Enum):
    # Parâmetros da planta
    HIGH_PRESSURE_ALARM = RegSpec(710, RegType.X4)
    XV1 = RegSpec(712, RegType.X4, bit=0)
    XV2 = RegSpec(712, RegType.X4, bit=1)
    XV3 = RegSpec(712, RegType.X4, bit=2)
    XV4 = RegSpec(712, RegType.X4, bit=3)
    XV5 = RegSpec(712, RegType.X4, bit=4)
    XV6 = RegSpec(712, RegType.X4, bit=5)

    TEMP_R = RegSpec(700, RegType.FP, div=10.0)
    TEMP_S = RegSpec(702, RegType.FP, div=10.0)
    TEMP_T = RegSpec(704, RegType.FP, div=10.0)
    TEMP_CHASSIS = RegSpec(706, RegType.FP, div=10.0)

    TANK_PRESSURE = RegSpec(714, RegType.FP)
    FLOW_FIT02 = RegSpec(716, RegType.FP)
    FLOW_FIT03 = RegSpec(718, RegType.FP)

    FREQ_IN = RegSpec(830, RegType.X4, div=100.0)
    CURRENT_AVG = RegSpec(845, RegType.X4, div=10.0)
    V_RS = RegSpec(847, RegType.X4, div=10.0)
    V_ST = RegSpec(848, RegType.X4, div=10.0)
    V_TR = RegSpec(849, RegType.X4, div=10.0)
    POWER_ACTIVE_TOTAL = RegSpec(855, RegType.X4)

    ENCODER_HZ = RegSpec(884, RegType.FP)
    STATUS_ATS48 = RegSpec(886, RegType.X4)
    STATUS_ATV31 = RegSpec(888, RegType.X4)
    STATUS_TESYS = RegSpec(890, RegType.X4)

    DEMAND_CURRENT = RegSpec(1205, RegType.X4, div=10.0)
    INDICA_DRIVER = RegSpec(1216, RegType.X4)
    TORQUE = RegSpec(1420, RegType.FP)

    # Comandos e setpoints
    ATV31_SPEED = RegSpec(1313, RegType.X4, div=10.0)
    ATS48_ACC = RegSpec(1317, RegType.X4)
    ATS48_DCC = RegSpec(1318, RegType.X4)

    CMD_ATV31 = RegSpec(1312, RegType.X4)  # 1=Liga, 0=Desliga, 2=Reset
    CMD_ATS48 = RegSpec(1316, RegType.X4)  # 1=Liga, 0=Desliga, 2=Reset
    CMD_TESYS = RegSpec(1319, RegType.X4)  # 1=Liga, 0=Desliga, 2=Reset

    SEL_DRIVER = RegSpec(1324, RegType.X4)  # 1=Soft, 2=Inversor, 3=Direta
    SP_PID = RegSpec(1302, RegType.FP)

    @property
    def address(self) -> int:
        return self.value.address

    @property
    def div(self) -> float:
        return self.value.div

    @property
    def bit(self) -> Optional[int]:
        return self.value.bit

    def scale(self, raw: int | float) -> float:
        return raw / self.div


class EquipmentService:
    """Thread-safe Modbus gateway backed by a single-worker ThreadPoolExecutor."""

    def __init__(self, transport: ExModbusClient):
        self._transport = transport
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="modbus-worker"
        )

    def stop(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._transport.close()

    def connect(self, host: str, port: int) -> Future[bool]:
        def _connect() -> bool:
            self._transport.close()
            self._transport.host = host
            self._transport.port = port
            return self._transport.open()

        return self._executor.submit(_connect)

    def disconnect(self) -> Future[None]:
        return self._executor.submit(self._transport.close)

    def read_tag(self, reg: CompressorReg) -> Future[Any]:
        return self._executor.submit(self._read_sync, reg)

    def write_tag(self, reg: CompressorReg, value: Any) -> Future[bool]:
        return self._executor.submit(self._write_sync, reg, value)

    def read_snapshot(self) -> Future[PlantSnapshot]:
        """Reads all telemetry in grouped block requests and returns a PlantSnapshot."""
        return self._executor.submit(self._read_snapshot_sync)

    def _read_sync(self, reg: CompressorReg) -> Any:
        spec = reg.value
        if spec.tipo == RegType.FP:
            raw = self._transport.read_float(reg.address)
            if raw is None:
                raise ConnectionError(
                    f"Falha na leitura de um float em {reg.name} ({reg.address})"
                )
            return reg.scale(raw)

        if reg.bit is not None:
            bit_val = self._transport.read_bit(reg.address, reg.bit)
            if bit_val is None:
                raise ConnectionError(
                    f"Falha na leitura de bit em {reg.name} ({reg.address}.{reg.bit})"
                )
            return bit_val

        regs = self._transport.read_holding_registers(reg.address, 1)
        if not regs:
            raise ConnectionError(
                f"Falha na leitura do registrador {reg.name} ({reg.address})"
            )
        return reg.scale(regs[0]) if reg.div != 1.0 else regs[0]

    def _write_sync(self, reg: CompressorReg, value: Any) -> bool:
        spec = reg.value
        if spec.tipo == RegType.FP:
            return self._transport.write_float(reg.address, float(value) * reg.div)
        if reg.bit is not None:
            return self._transport.write_bit(reg.address, reg.bit, bool(value))
        scaled = int(round(float(value) * reg.div))
        return bool(self._transport.write_single_register(reg.address, scaled))

    def _read_block(
        self, start: CompressorReg, end: CompressorReg
    ) -> dict[CompressorReg, float | int]:
        """Lê um bloco contínuo de registradores (X4 ou FP) entre start e end, aplicando div."""
        step = 2 if start.value.tipo == RegType.FP else 1
        count = ((end.address - start.address) // step) + 1

        raw_list = (
            self._transport.read_floats(start.address, count=count)
            if start.value.tipo == RegType.FP
            else self._transport.read_holding_registers(start.address, reg_nb=count)
        )
        if raw_list is None:
            raise ConnectionError(
                f"Falha na leitura em bloco de {start.name} ({start.address}) até {end.name} ({end.address})"
            )

        result: dict[CompressorReg, float | int] = {}
        for reg in CompressorReg:
            if (
                reg.value.tipo == start.value.tipo
                and start.address <= reg.address <= end.address
            ):
                idx = (reg.address - start.address) // step
                raw_val = raw_list[idx]
                result[reg] = reg.scale(raw_val) if reg.div != 1.0 else raw_val
        return result

    def _read_snapshot_sync(self) -> PlantSnapshot:
        temps = self._read_block(CompressorReg.TEMP_R, CompressorReg.TEMP_CHASSIS)
        status_blk = self._read_block(
            CompressorReg.HIGH_PRESSURE_ALARM, CompressorReg.XV1
        )
        proc_floats = self._read_block(
            CompressorReg.TANK_PRESSURE, CompressorReg.FLOW_FIT03
        )
        elec_blk = self._read_block(
            CompressorReg.CURRENT_AVG, CompressorReg.POWER_ACTIVE_TOTAL
        )
        starters = self._read_block(
            CompressorReg.STATUS_ATS48, CompressorReg.STATUS_TESYS
        )
        drive_cfg = self._read_block(CompressorReg.ATV31_SPEED, CompressorReg.ATS48_DCC)

        pressure = self._transport.read_float(CompressorReg.TANK_PRESSURE.address)
        pressure_little = self._transport.read_float(
            CompressorReg.TANK_PRESSURE.address, big_endian=False
        )
        print(f"Pressão: {pressure}, Little endian: {pressure_little}")

        valve_word = int(status_blk[CompressorReg.XV1])
        valve_regs = (
            CompressorReg.XV1,
            CompressorReg.XV2,
            CompressorReg.XV3,
            CompressorReg.XV4,
            CompressorReg.XV5,
            CompressorReg.XV6,
        )
        valves = {
            reg.name.lower(): bool((valve_word >> reg.bit) & 1)
            for reg in valve_regs
            if reg.bit is not None
        }

        return PlantSnapshot(
            # tank_pressure=pressure if pressure else -1.0,
            tank_pressure=float(proc_floats[CompressorReg.TANK_PRESSURE]),
            high_pressure_alarm=bool(status_blk[CompressorReg.HIGH_PRESSURE_ALARM]),
            flow_fit02=float(proc_floats[CompressorReg.FLOW_FIT02]),
            flow_fit03=float(proc_floats[CompressorReg.FLOW_FIT03]),
            motor_rpm=float(self._read_sync(CompressorReg.ENCODER_HZ)),
            torque=float(self._read_sync(CompressorReg.TORQUE)),
            temp_r=float(temps[CompressorReg.TEMP_R]),
            temp_s=float(temps[CompressorReg.TEMP_S]),
            temp_t=float(temps[CompressorReg.TEMP_T]),
            temp_chassis=float(temps[CompressorReg.TEMP_CHASSIS]),
            v_rs=float(elec_blk[CompressorReg.V_RS]),
            v_st=float(elec_blk[CompressorReg.V_ST]),
            v_tr=float(elec_blk[CompressorReg.V_TR]),
            freq_in=float(self._read_sync(CompressorReg.FREQ_IN)),
            current_avg=float(elec_blk[CompressorReg.CURRENT_AVG]),
            power_active_total=int(elec_blk[CompressorReg.POWER_ACTIVE_TOTAL]),
            demand_current=float(self._read_sync(CompressorReg.DEMAND_CURRENT)),
            selected_driver=int(self._read_sync(CompressorReg.INDICA_DRIVER)),
            soft_starter_on=bool(starters[CompressorReg.STATUS_ATS48]),
            inverter_on=bool(starters[CompressorReg.STATUS_ATV31]),
            direct_starter_on=bool(starters[CompressorReg.STATUS_TESYS]),
            valves=valves,
            inverter_freq=float(drive_cfg[CompressorReg.ATV31_SPEED]),
            ramp_acc=int(drive_cfg[CompressorReg.ATS48_ACC]),
            ramp_dcc=int(drive_cfg[CompressorReg.ATS48_DCC]),
        )
