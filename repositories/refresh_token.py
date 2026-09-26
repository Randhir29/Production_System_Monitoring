from datetime import UTC, datetime
from uuid import UUID

from models.refresh_token import RefreshToken
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession


class RefreshTokenRepository:

    def __init__(
        self,
        db: AsyncSession,
    ) -> None:
        self.db = db

    def add(
        self,
        refresh_token: RefreshToken,
    ) -> RefreshToken:
        self.db.add(refresh_token)

        return refresh_token

    async def get_by_id(
        self,
        token_id: UUID,
    ) -> RefreshToken | None:
        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.id == token_id,
            )
        )

        return result.scalar_one_or_none()

    async def get_by_token_hash(
        self,
        token_hash: str,
    ) -> RefreshToken | None:
        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.token_hash == token_hash,
            )
        )

        return result.scalar_one_or_none()

    async def get_active_by_token_hash(
        self,
        token_hash: str,
    ) -> RefreshToken | None:
        now = datetime.now(UTC)

        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.token_hash == token_hash,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
        )

        return result.scalar_one_or_none()

    async def get_by_family_id(
        self,
        family_id: UUID,
    ) -> list[RefreshToken]:
        result = await self.db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.family_id == family_id,
            )
            .order_by(
                RefreshToken.created_at,
            )
        )

        return list(result.scalars().all())

    async def get_active_by_family_id(
        self,
        family_id: UUID,
    ) -> list[RefreshToken]:
        now = datetime.now(UTC)

        result = await self.db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.family_id == family_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
            .order_by(
                RefreshToken.created_at,
            )
        )

        return list(result.scalars().all())

    async def revoke(
        self,
        refresh_token: RefreshToken,
    ) -> RefreshToken:

        if refresh_token.revoked_at is None:
            refresh_token.revoked_at = datetime.now(UTC)

        return refresh_token

    async def revoke_family(
        self,
        family_id: UUID,
    ) -> int:
        tokens = await self.get_active_by_family_id(
            family_id,
        )

        now = datetime.now(UTC)

        for token in tokens:
            token.revoked_at = now

        return len(tokens)

    async def revoke_all_for_user(
        self,
        user_id: int,
    ) -> None:
        """
        Revoke all active refresh tokens belonging to a user.

        Used when a password is reset so that existing
        authenticated sessions cannot continue using
        previously issued refresh tokens.
        """

        await self.db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(
                revoked_at=datetime.now(UTC),
            )
        )