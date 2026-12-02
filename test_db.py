import sys
from datetime import datetime, timedelta
from pathlib import Path

# Garante que a pasta raiz do projeto esteja no sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db import EventCategory, PersistenceService


def main() -> None:
    db = PersistenceService()
    db.init_db()
    print("[OK] Banco e tabelas inicializados.")

    agora = datetime.now()

    # 1. Testa salvamento de medições (save_state)
    m1 = db.save_state(
        {
            "timestamp": agora - timedelta(seconds=2),
            "pressao": 6.2,
            "fit02": 12.5,
            "compressor_on": True,
            "temp_carc": 41.3,
            "corrente_media": 8.4,
            "campo_extra_ignorado": 999,  # Deve ser ignorado sem erro
        }
    )
    m2 = db.save_state(
        {
            "timestamp": agora - timedelta(seconds=1),
            "pressao": 6.5,
            "fit02": 13.0,
            "compressor_on": True,
            "temp_carc": 42.1,
            "corrente_media": 8.7,
        }
    )
    print(f"[OK] Medições salvas: {m1}, {m2}")

    # 2. Testa salvamento de eventos (save_operation)
    op1 = db.save_operation(
        category=EventCategory.STATE_CHANGE,
        register_id=100,
        new_value="ON",
        message="Compressor ligado pelo operador",
    )
    op2 = db.save_operation(
        category="FAULT",
        message="Simulação de falha de sobrepressão",
    )
    print(f"[OK] Operações salvas: {op1}, {op2}")

    # 3. Testa consultas (get_states, get_operations, query_history)
    estados = db.get_states(start=agora - timedelta(minutes=1), end=agora + timedelta(minutes=1))
    print(f"[OK] get_states retornou {len(estados)} registro(s).")

    falhas = db.get_operations(category="FAULT")
    print(f"[OK] get_operations(FAULT) retornou {len(falhas)} registro(s).")

    historico_pressao = db.query_history(
        tag="pressao",
        start=agora - timedelta(minutes=1),
        end=agora + timedelta(minutes=1),
    )
    print(f"[OK] query_history('pressao'): {historico_pressao}")


if __name__ == "__main__":
    main()