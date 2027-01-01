from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Zone(Base):
    __tablename__ = "zones"

    zone_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    zone_name: Mapped[str] = mapped_column(String(80), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)


class Region(Base):
    __tablename__ = "regions"

    region_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    region_name: Mapped[str] = mapped_column(String(100), unique=True)
    zone_code: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Plant(Base):
    __tablename__ = "plants"

    sap_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    plant_name: Mapped[str] = mapped_column(String(120), unique=True)
    region_id: Mapped[int] = mapped_column(BigInteger)
    db_type: Mapped[str] = mapped_column(String(10))
    schema_variant: Mapped[str | None] = mapped_column(String(20))
    schema_variant_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    port: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    is_pilot: Mapped[bool] = mapped_column(Boolean, default=False)
