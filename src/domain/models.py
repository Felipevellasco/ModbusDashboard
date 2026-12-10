from dataclasses import dataclass, field


@dataclass
class PlantSnapshot:
    # Processos da planta
    tank_pressure: float = 0.0
    high_pressure_alarm: bool = False
    flow_fit02: float = 0.0
    flow_fit03: float = 0.0
    motor_rpm: float = 0.0
    torque: float = 0.0

    # Sensores de temperatura
    temp_r: float = 0.0
    temp_s: float = 0.0
    temp_t: float = 0.0
    temp_chassis: float = 0.0

    # Consumo de energia
    v_rs: float = 0.0
    v_st: float = 0.0
    v_tr: float = 0.0
    freq_in: float = 0.0
    current_avg: float = 0.0
    power_active_total: int = 0
    demand_current: float = 0.0

    # Starter e válvulas
    selected_driver: int = 0
    soft_starter_on: bool = False
    inverter_on: bool = False
    direct_starter_on: bool = False
    valves: dict[str, bool] = field(
        default_factory=lambda: {f"xv{i}": False for i in range(1, 7)}
    )

    # Parâmetros de partida e inversor
    inverter_freq: float = 60.0
    ramp_acc: int = 10
    ramp_dcc: int = 10

    @property
    def compressor_on(self) -> bool:
        return self.soft_starter_on or self.inverter_on or self.direct_starter_on
