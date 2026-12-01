from datetime import datetime
from typing import Any

from .db_config import Base, SessionLocal, engine
from .models import EventCategory, Measurement, Operation


class PersistenceService:
    """Centraliza a escrita e a consulta no banco SQLite via ORM."""

    def __init__(self, session_factory=SessionLocal) -> None:
        self._session_factory = session_factory

    def init_db(self) -> None:
        """Cria todas as tabelas no banco de dados caso ainda não existam."""
        Base.metadata.create_all(bind=engine)

    def save_state(self, data: Measurement | dict[str, Any]) -> Measurement:
        """Salva uma leitura do estado da planta na tabela measurements."""
        if isinstance(data, Measurement):
            entry = data
        else:
            valid_cols = set(Measurement.__table__.columns.keys()) - {"id"}
            filtered = {k: v for k, v in data.items() if k in valid_cols}
            entry = Measurement(**filtered)

        with self._session_factory() as session:
            session.add(entry)
            session.commit()
            session.refresh(entry)
            return entry