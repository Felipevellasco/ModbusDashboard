from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, Integer
from .db_config import Base


class Measurement(Base):
    """Histórico de medições e estado da planta (gravado em 1/1 seg)."""

    __tablename__ = "measurements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.now, index=True, nullable=False)

    # Processo principal e estado do compressor
    pressao = Column(Float, nullable=True)
    fit02 = Column(Float, nullable=True)
    fit03 = Column(Float, nullable=True)
    compressor_on = Column(Boolean, nullable=True)

    # Motor e temperaturas
    encoder = Column(Float, nullable=True)
    torque = Column(Float, nullable=True)
    temp_r = Column(Float, nullable=True)
    temp_s = Column(Float, nullable=True)
    temp_t = Column(Float, nullable=True)
    temp_carc = Column(Float, nullable=True)

    def __repr__(self) -> str:
        return f"<Measurement(id={self.id}, timestamp={self.timestamp}, pressao={self.pressao})>"