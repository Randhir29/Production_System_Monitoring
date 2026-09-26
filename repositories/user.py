from models.user import User, UserRole
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


class UserRepository:

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def add(
        self,
        user: User,
    ) -> User:
        self.db.add(user)

        return user

    async def get_by_id(
        self,
        user_id: int,
    ) -> User | None:
        result = await self.db.execute(
            select(User).where(
                User.id == user_id,
            )
        )

        return result.scalar_one_or_none()

    async def get_by_username(
        self,
        username: str,
    ) -> User | None:
        result = await self.db.execute(
            select(User).where(
                User.username == username,
            )
        )

        return result.scalar_one_or_none()

    async def get_by_email(
        self,
        email: str,
    ) -> User | None:
        """
        Return a user by email address.

        Returns None when no matching user exists.
        """

        result = await self.db.execute(
            select(User).where(
                User.email == email
            )
        )

        return result.scalar_one_or_none()
    
    async def exists_by_email(
        self,
        email: str,
    ) -> bool:

        result = await self.db.execute(
            select(User.id).where(
                User.email == email,
            )
        )

        return result.scalar_one_or_none() is not None

    async def get_active_by_username(
        self,
        username: str,
    ) -> User | None:
        result = await self.db.execute(
            select(User).where(
                User.username == username,
                User.is_active.is_(True),
            )
        )

        return result.scalar_one_or_none()

    async def list_users(
        self,
        *,
        offset: int,
        limit: int,
    ) -> list[User]:

        result = await self.db.execute(
            select(User)
            .order_by(User.id)
            .offset(offset)
            .limit(limit)
        )

        return list(
            result.scalars().all()
        )

    async def count(
        self,
    ) -> int:

        result = await self.db.execute(
            select(
                func.count(User.id)
            )
        )

        return result.scalar_one()
    
    
    async def exists_by_username(
        self,
        username: str,
    ) -> bool:
        result = await self.db.execute(
            select(User.id).where(
                User.username == username,
            )
        )

        return result.scalar_one_or_none() is not None
    
    async def count_active_super_admins(
    self,
    ) -> int:

        result = await self.db.execute(
            select(
            func.count(User.id)
        ).where(
            User.role == UserRole.SUPER_ADMIN,
            User.is_active.is_(True),
        )
    )

        return result.scalar_one()