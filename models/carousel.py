from typing import TYPE_CHECKING

from db.base import Base
from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.plant import Plant
    from models.shift import Shift


class Carousel(Base):
    __tablename__ = "carousel"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    plant_id: Mapped[int] = mapped_column(
        ForeignKey("plant_database.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    heads: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    rated_production: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    min_production: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    max_production: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    skip_zero_performance_score: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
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

    plant: Mapped["Plant"] = relationship(
        "Plant",
        back_populates="carousels",
    )

    shifts: Mapped[list["Shift"]] = relationship(
        "Shift",
        back_populates="carousel", # parent
        cascade="all, delete-orphan", # cascade="all" → Any operation on the parent (like add, delete, merge, etc.) is automatically cascaded to the child objects.
        # delete-orphan → If a child object is no longer associated with its parent (becomes an “orphan”), SQLAlchemy will automatically delete it from the database.
    )