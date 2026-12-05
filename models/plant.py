from datetime import datetime, time
from typing import TYPE_CHECKING

from db.base import Base
from sqlalchemy import Boolean, DateTime, Integer, String, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.carousel import Carousel
    from models.plant_mail_recipient import PlantMailRecipient


class Plant(Base):

    __tablename__= "plant_database"

    id: Mapped[int]= mapped_column(
        Integer,
        primary_key= True,
    )

    location_id: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
    )

    plant_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    host: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    port: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    username: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    db_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    db_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    encrypted_password: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    last_production_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_event_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    day_end_cutoff: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    carousels: Mapped[list["Carousel"]] = relationship(
        "Carousel", 
        back_populates ="plant",
    )

    mail_recipients: Mapped[list["PlantMailRecipient"]] = relationship(
        "PlantMailRecipient",
        back_populates="plant",
    )
