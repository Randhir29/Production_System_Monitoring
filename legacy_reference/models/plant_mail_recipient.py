from typing import TYPE_CHECKING

from db.base import Base
from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.plant import Plant


class PlantMailRecipient(Base):
    __tablename__ = "plant_mail_recipient"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    plant_id: Mapped[int] = mapped_column(
        ForeignKey("plant_database.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    email: Mapped[str] = mapped_column(
        String(320),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    plant: Mapped["Plant"] = relationship(
        "Plant",
        back_populates="mail_recipients",
    )