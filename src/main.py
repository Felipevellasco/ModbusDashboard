from src.application.app import Application, DashboardState
from src.communications.equipment import EquipmentService
from src.communications.transport import ExModbusClient
from src.db.persistence import PersistenceService
from src.ui.app import KivyUI
from src.ui.state import Conexao, PlantState


def _to_ui_plant_state(state: DashboardState) -> PlantState:
    c = state.connection
    conn = Conexao(c.status, c.env, c.host, c.port, c.message)
    s = state.plant

    flat = {
        "auto_state": state.auto_state.name,
        "partidas": state.starts_count,
        "p_min": state.p_min,
        "p_max": state.p_max,
        "t_min_restante": state.t_min_remaining,
    }
    if c.status == "CONECTADO":
        flat.update(
            {
                "pressao": s.tank_pressure,
                "pressostato": s.high_pressure_alarm,
                "fit02": s.flow_fit02,
                "fit03": s.flow_fit03,
                "encoder": s.motor_rpm,
                "torque": s.torque,
                "temp_r": s.temp_r,
                "temp_s": s.temp_s,
                "temp_t": s.temp_t,
                "temp_carc": s.temp_chassis,
                "tensao_rs": s.v_rs,
                "tensao_st": s.v_st,
                "tensao_tr": s.v_tr,
                "corrente_media": s.current_avg,
                "frequencia": s.freq_in,
                "ativa_total": s.power_active_total,
                "demanda_atual": s.demand_current,
                "status_ats48": s.soft_starter_on,
                "status_atv31": s.inverter_on,
                "status_tesys": s.direct_starter_on,
                "indica_driver": s.selected_driver,
                **s.valves,
            }
        )

    return PlantState.from_flat(flat, conexao=conn, eventos=state.events)


def main() -> None:
    # Criação das instâncias de comunicação e gerenciamento da planta
    transport = ExModbusClient(timeout=2.0, auto_open=False)
    equipment = EquipmentService(transport)

    # Camada de persistência
    persistence = PersistenceService()
    persistence.init_db()

    # Camada de aplicação ("mediator") contendo o processamento dos dados e a conexão à GUI
    app_core = Application(equipment=equipment, persistence=persistence)

    # Interface da GUI e "ViewPort" que isola o mediator
    ui = KivyUI(app_core)
    app_core.on_state_changed = lambda state: ui.update(_to_ui_plant_state(state))

    ui.run()


if __name__ == "__main__":
    main()
