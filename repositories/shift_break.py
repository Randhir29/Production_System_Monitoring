from models.shift_break import ShiftBreak
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class ShiftBreakRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, break_id: int) -> ShiftBreak | None:
        stmt = select(ShiftBreak).where(
            ShiftBreak.id == break_id
        )

        return await self.db.scalar(stmt)

    async def get_by_shift_id(self, shift_id: int) -> list[ShiftBreak]:
        stmt = (
            select(ShiftBreak)
            .where(
                ShiftBreak.shift_id == shift_id,
                ShiftBreak.is_active.is_(True),
            )
            .order_by(
                ShiftBreak.display_order,
                ShiftBreak.id,
            )
        )

        result = await self.db.scalars(stmt)

        return list(result.all())

    def add(self, shift_break: ShiftBreak) -> ShiftBreak:
        self.db.add(shift_break)

        return shift_break

    async def delete(self, shift_break: ShiftBreak) -> None:
        await self.db.delete(shift_break)