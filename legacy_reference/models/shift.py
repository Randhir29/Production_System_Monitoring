from datetime import time
from typing import TYPE_CHECKING

from db.base import Base
from sqlalchemy import Boolean, ForeignKey, Integer, String, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.carousel import Carousel
    from models.shift_break import ShiftBreak

class Shift(Base):
    __tablename__ = "shift"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    carousel_id: Mapped[int] = mapped_column(
        ForeignKey("carousel.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    start_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    end_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    carousel: Mapped["Carousel"] = relationship(
        "Carousel",
        back_populates="shifts",
    )

    breaks: Mapped[list["ShiftBreak"]] = relationship(
        "ShiftBreak",
        back_populates="shift",
        cascade="all, delete-orphan",
    )