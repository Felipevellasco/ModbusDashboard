"""Script de teste para validar a camada de persistência (SQLite + SQLAlchemy)."""

import sys
from datetime import datetime, timedelta
from pathlib import Path

# Garante que a pasta raiz do projeto esteja no sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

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
    assert m1.id is not None and m2.id is not None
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
    op3 = db.save_operation(
        category=EventCategory.SYSTEM_LOG,
        message="Inicialização do serviço de persistência",
    )
    assert op1.id is not None and op2.id is not None and op3.id is not None
    print(f"[OK] Operações salvas: {op1}, {op2}, {op3}")

    # 3. Testa consultas (get_states, limit, get_operations, query_history)
    estados = db.get_states(
        start=agora - timedelta(minutes=1),
        end=agora + timedelta(minutes=1),
    )
    assert len(estados) >= 2
    print(f"[OK] get_states retornou {len(estados)} registro(s).")

    estado_limitado = db.get_states(limit=1)
    assert len(estado_limitado) == 1
    print("[OK] get_states com limit=1 validado.")

    falhas = db.get_operations(category="FAULT")
    assert len(falhas) >= 1
    assert all(op.category == EventCategory.FAULT for op in falhas)
    print(f"[OK] get_operations(FAULT) retornou {len(falhas)} registro(s).")

    historico_pressao = db.query_history(
        tag="pressao",
        start=agora - timedelta(minutes=1),
        end=agora + timedelta(minutes=1),
    )
    assert len(historico_pressao) >= 2
    print(f"[OK] query_history('pressao'): {historico_pressao}")

    # 4. Testa tratamento de erro para variável inexistente
    try:
        db.query_history(
            tag="variavel_inexistente",
            start=agora - timedelta(minutes=1),
            end=agora + timedelta(minutes=1),
        )
        raise AssertionError("Era esperado ValueError para tag inválida.")
    except ValueError:
        print("[OK] query_history rejeitou corretamente uma tag inválida (ValueError).")

    print("\nTodos os testes da camada de persistência passaram!")


if __name__ == "__main__":
    main()