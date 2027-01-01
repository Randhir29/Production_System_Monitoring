from models.plant import Plant
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class PlantRepository:

    # The repository operates on a SQLAlchemy Session.

    # get_db() --> SessionLocal() --> Session. 

    def __init__(self, db: AsyncSession) -> None:

        # When I create a PlantRepository, I must pass in a Session object.
        # The repository then stores that session (self.db) and uses it for queries.

        self.db = db


    # This is dependency injection because the Session is injected from outside, not created inside the class. It makes the class reusable and testable — you can pass in a real DB session, a mock session, or any compatible object.

    
    async def get_by_id(self, plant_id: int) -> Plant | None:

        # It’s a common convention in SQLAlchemy codebases to name query objects stmt (short for “statement”).

        stmt = select(Plant).where(Plant.id == plant_id)

        # It’s a shortcut when you expect only one row/one object.Cleaner than session.execute(stmt).scalars().first().Returns None if no row is found, which makes it easy to handle “not found” cases.

        # db.scalar(stmt) runs your query and returns either the ORM object (if you selected a model) or the single value (if you selected a column) — always just one scalar result, or None if nothing matches.

        # If you want stricter behavior (error if multiple rows), you’d use scalar_one() or scalar_one_or_none().

        return await self.db.scalar(stmt)

    async def get_by_location_id(self, location_id: str) -> Plant | None:
        stmt = select(Plant).where(
            Plant.location_id == location_id
        )

        return await self.db.scalar(stmt)

    async def get_all(self) -> list[Plant]:
        stmt = select(Plant).order_by(Plant.id)

        #scalars() unwraps the query result so you get just the ORM objects or column values, not row tuples.Works well with .first(), .one(), .all() to fetch results in different ways.

        result = await self.db.scalars(stmt)

        return  list(result.all())

    def add(self, plant: Plant) -> Plant:
        self.db.add(plant)

        return plant

    async def delete(self, plant: Plant) -> None:
       await self.db.delete(plant)