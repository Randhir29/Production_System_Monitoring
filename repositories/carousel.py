from models.carousel import Carousel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class CarouselRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, carousel_id: int) -> Carousel | None:
        stmt = select(Carousel).where(
            Carousel.id == carousel_id
        )

        return await self.db.scalar(stmt)

    async def get_by_plant_id(self, plant_id: int) -> list[Carousel]:
        stmt = (
            select(Carousel)
            .where(
                Carousel.plant_id == plant_id,
                Carousel.is_active.is_(True),
            )
            .order_by(Carousel.display_order, Carousel.id)
        )

        result = await self.db.scalars(stmt)
        return list(result.all())

    def add(self, carousel: Carousel) -> Carousel:
        self.db.add(carousel)

        return carousel

    async def delete(self, carousel: Carousel) -> None:
        await self.db.delete(carousel)