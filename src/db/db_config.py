"""Configuração da conexão com o banco de dados SQLite via SQLAlchemy (ORM)."""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DB_URL = "sqlite:///compressor_data.db"

# Engine: responsável pela comunicação com o SQLite
engine = create_engine(
    DB_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)


# WAL permite que a interface leia o histórico ao mesmo tempo em que o sistema grava dados
@event.listens_for(engine, "connect")
def _set_sqlite_wal(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


class Base(DeclarativeBase):
    pass


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)