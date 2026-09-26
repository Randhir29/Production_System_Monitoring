from datetime import time
from typing import TYPE_CHECKING

from db.base import Base
from sqlalchemy import Boolean, ForeignKey, Integer, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.shift import Shift

class ShiftBreak(Base):
    __tablename__ = "shift_break"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    shift_id: Mapped[int] = mapped_column(
        ForeignKey("shift.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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

    shift: Mapped["Shift"] = relationship(
        "Shift",
        back_populates="breaks",
    )