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