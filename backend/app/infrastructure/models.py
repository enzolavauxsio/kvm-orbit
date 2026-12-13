"""Persistence owned by the infrastructure extension."""
from datetime import datetime
from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from ..database import Base
from ..models import utcnow


class InfrastructureRecord(Base):
    __tablename__ = "infrastructure_records"
    __table_args__ = {"extend_existing": True}
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
