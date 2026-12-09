import struct
from pyModbusTCP.client import ModbusClient


class ExModbusClient(ModbusClient):
    """Wrapper de PyModbusTCP com suporte a bit flip e leitura/escrita de valores float."""

    def read_float(
        self, address: int, big_endian: bool = False, input_reg: bool = False
    ) -> float | None:
        """Lê um registrador do tipo float."""
        regs = (
            self.read_input_registers(address, 2)
            if input_reg
            else self.read_holding_registers(address, 2)
        )
        if not regs or len(regs) < 2:
            return None

        fmt = ">f" if big_endian else "<f"
        raw_bytes = (
            struct.pack(">HH", regs[0], regs[1])
            if big_endian
            else struct.pack("<HH", regs[1], regs[0])
        )
        return struct.unpack(fmt, raw_bytes)[0]

    def write_float(self, address: int, value: float, big_endian: bool = True) -> bool:
        """Escreve um valor real em um registrador tipo float."""
        fmt = ">f" if big_endian else "<f"
        raw_bytes = struct.pack(fmt, float(value))
        if big_endian:
            reg_hi, reg_lo = struct.unpack(">HH", raw_bytes)
            regs = [reg_hi, reg_lo]
        else:
            reg_lo, reg_hi = struct.unpack("<HH", raw_bytes)
            regs = [reg_lo, reg_hi]

        return bool(self.write_multiple_registers(address, regs))

    def read_floats(
        self, address: int, count: int, big_endian: bool = True, input_reg: bool = False
    ) -> list[float] | None:
        """Lê múltiplos registradores tipo float."""
        reg_count = count * 2
        regs = (
            self.read_input_registers(address, reg_count)
            if input_reg
            else self.read_holding_registers(address, reg_count)
        )
        if not regs or len(regs) < reg_count:
            return None

        fmt = ">f" if big_endian else "<f"
        floats = []
        for i in range(0, reg_count, 2):
            raw_bytes = (
                struct.pack(">HH", regs[i], regs[i + 1])
                if big_endian
                else struct.pack("<HH", regs[i + 1], regs[i])
            )
            floats.append(struct.unpack(fmt, raw_bytes)[0])
        return floats

    def write_floats(
        self, address: int, values: list[float], big_endian: bool = True
    ) -> bool:
        """Escreve uma lista de valores reais em diversos registradores tipo float."""
        fmt = ">f" if big_endian else "<f"
        regs = []
        for val in values:
            raw_bytes = struct.pack(fmt, float(val))
            if big_endian:
                reg_hi, reg_lo = struct.unpack(">HH", raw_bytes)
                regs.extend([reg_hi, reg_lo])
            else:
                reg_lo, reg_hi = struct.unpack("<HH", raw_bytes)
                regs.extend([reg_lo, reg_hi])

        return bool(self.write_multiple_registers(address, regs))

    def read_bit(
        self, address: int, bit_index: int, input_reg: bool = False
    ) -> bool | None:
        """Lê um bit de um registrador holding."""
        if not 0 <= bit_index <= 15:
            raise ValueError("bit_index must be between 0 and 15")

        regs = (
            self.read_input_registers(address, 1)
            if input_reg
            else self.read_holding_registers(address, 1)
        )
        if not regs:
            return None

        return bool((regs[0] >> bit_index) & 1)

    def write_bit(self, address: int, bit_index: int, state: bool) -> bool:
        """Escreve um bit em um registrador holding."""
        if not 0 <= bit_index <= 15:
            raise ValueError("bit_index must be between 0 and 15")

        regs = self.read_holding_registers(address, 1)
        if not regs:
            return False

        new_val = (
            (regs[0] | (1 << bit_index)) if state else (regs[0] & ~(1 << bit_index))
        )
        return bool(self.write_single_register(address, new_val))

    def toggle_bit(self, address: int, bit_index: int) -> bool | None:
        """Bit flip para registradores tipo holding."""
        if not 0 <= bit_index <= 15:
            raise ValueError("bit_index must be between 0 and 15")

        regs = self.read_holding_registers(address, 1)
        if not regs:
            return None

        new_val = regs[0] ^ (1 << bit_index)
        if self.write_single_register(address, new_val):
            return bool((new_val >> bit_index) & 1)
        return None
