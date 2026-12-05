from models.shift import Shift
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class ShiftRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, shift_id: int) -> Shift | None:
        stmt = select(Shift).where(
            Shift.id == shift_id
        )

        return await self.db.scalar(stmt)

    async def get_by_carousel_id(self, carousel_id: int) -> list[Shift]:
        stmt = (
            select(Shift)
            .where(
                Shift.carousel_id == carousel_id,
                Shift.is_active.is_(True),
            )
            .order_by(
                Shift.display_order,
                Shift.id,
            )
        )

        result = await self.db.scalars(stmt)

        return list(result.all())

    def add(self, shift: Shift) -> Shift:
        self.db.add(shift)

        return shift

    async def delete(self, shift: Shift) -> None:
        await self.db.delete(shift)