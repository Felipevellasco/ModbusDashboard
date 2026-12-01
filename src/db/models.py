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

    # Rede elétrica e energia
    tensao_rs = Column(Float, nullable=True)
    tensao_st = Column(Float, nullable=True)
    tensao_tr = Column(Float, nullable=True)
    corrente_r = Column(Float, nullable=True)
    corrente_s = Column(Float, nullable=True)
    corrente_t = Column(Float, nullable=True)
    corrente_media = Column(Float, nullable=True)
    frequencia = Column(Float, nullable=True)
    ativa_total = Column(Float, nullable=True)
    reativa_total = Column(Float, nullable=True)
    aparente_total = Column(Float, nullable=True)
    fp_total = Column(Float, nullable=True)
    demanda_atual = Column(Float, nullable=True)
    energia_ativa = Column(Float, nullable=True)

    def __repr__(self) -> str:
        return f"<Measurement(id={self.id}, timestamp={self.timestamp}, pressao={self.pressao})>"