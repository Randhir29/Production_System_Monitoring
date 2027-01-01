
from datetime import UTC, datetime

from models.password_reset_token import PasswordResetToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class PasswordResetTokenRepository:
    
    def __init__(
        self,
        db: AsyncSession,
    ) -> None:
        self.db = db

    def add(
        self,
        token: PasswordResetToken,
    ) -> None:
        self.db.add(token)

    async def get_by_token_hash(
        self,
        token_hash: str,
    ) -> PasswordResetToken | None:

        result = await self.db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == token_hash
            )
        )

        return result.scalar_one_or_none()

    async def revoke_unused_for_user(
        self,
        user_id: int,
    ) -> None:

        result = await self.db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
        )

        tokens = result.scalars().all()
        
        now = datetime.now(UTC)

        for token in tokens:
            token.used_at = now
            
    async def invalidate(
        self,
        token: PasswordResetToken,
    ) -> None:
        """
        Make a password reset token unusable.

        Used when email delivery fails after the token
        has already been committed to the database.
        """

        if token.used_at is None:
            token.used_at = datetime.now(UTC)