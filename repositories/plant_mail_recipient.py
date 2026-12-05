from models.plant_mail_recipient import PlantMailRecipient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class PlantMailRecipientRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(
        self,
        recipient_id: int,
    ) -> PlantMailRecipient | None:
        stmt = select(PlantMailRecipient).where(
            PlantMailRecipient.id == recipient_id
        )

        return await self.db.scalar(stmt)

    async def get_by_plant_id(
        self,
        plant_id: int,
    ) -> list[PlantMailRecipient]:
        stmt = (
            select(PlantMailRecipient)
            .where(
                PlantMailRecipient.plant_id == plant_id,
                PlantMailRecipient.is_active.is_(True),
            )
            .order_by(
                PlantMailRecipient.id,
            )
        )

        result = await self.db.scalars(stmt)

        return list(result.all())

    async def get_by_plant_and_email(
        self,
        plant_id: int,
        email: str,
    ) -> PlantMailRecipient | None:
        stmt = select(PlantMailRecipient).where(
            PlantMailRecipient.plant_id == plant_id,
            PlantMailRecipient.email == email,
        )

        return await self.db.scalar(stmt)

    def add(
        self,
        recipient: PlantMailRecipient,
    ) -> PlantMailRecipient:
        self.db.add(recipient)

        return recipient

    async def delete(
        self,
        recipient: PlantMailRecipient,
    ) -> None:
        await self.db.delete(recipient)