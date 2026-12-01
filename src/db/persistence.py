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

    def save_operation(
        self,
        category: EventCategory | str,
        message: str | None = None,
        register_id: int | None = None,
        new_value: str | None = None,
        timestamp: datetime | None = None,
    ) -> Operation:
        """Registra um evento ou falha sob demanda na tabela operations."""
        if isinstance(category, str):
            category = EventCategory(category)

        entry = Operation(
            timestamp=timestamp or datetime.now(),
            category=category,
            register_id=register_id,
            new_value=new_value,
            message=message,
        )

        with self._session_factory() as session:
            session.add(entry)
            session.commit()
            session.refresh(entry)
            return entry

    def get_states(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> list[Measurement]:
        """Retorna registros de medições filtrados por intervalo de tempo."""
        with self._session_factory() as session:
            query = session.query(Measurement)
            if start is not None:
                query = query.filter(Measurement.timestamp >= start)
            if end is not None:
                query = query.filter(Measurement.timestamp <= end)
            query = query.order_by(Measurement.timestamp.asc())
            if limit is not None:
                query = query.limit(limit)
            return query.all()

    def get_operations(
        self,
        category: EventCategory | str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
    ) -> list[Operation]:
        """Retorna eventos recentes, ordenados do mais novo para o mais antigo."""
        with self._session_factory() as session:
            query = session.query(Operation)
            if category is not None:
                if isinstance(category, str):
                    category = EventCategory(category)
                query = query.filter(Operation.category == category)
            if start is not None:
                query = query.filter(Operation.timestamp >= start)
            if end is not None:
                query = query.filter(Operation.timestamp <= end)
            query = query.order_by(Operation.timestamp.desc())
            if limit is not None:
                query = query.limit(limit)
            return query.all()

    def query_history(
        self,
        tag: str,
        start: datetime,
        end: datetime,
    ) -> list[tuple[datetime, float]]:
        """Consulta uma variável específica num intervalo para os gráficos da interface."""
        if not hasattr(Measurement, tag):
            raise ValueError(f"Variável desconhecida no banco de dados: {tag!r}")

        col = getattr(Measurement, tag)
        with self._session_factory() as session:
            rows = (
                session.query(Measurement.timestamp, col)
                .filter(Measurement.timestamp.between(start, end))
                .filter(col.isnot(None))
                .order_by(Measurement.timestamp.asc())
                .all()
            )
            return [(ts, float(val)) for ts, val in rows]