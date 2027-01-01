import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from core.config import settings
from core.exceptions import (BusinessRuleError, ConflictError,
                             EmailDeliveryError, NotFoundError)
from core.security import (create_access_token, generate_password_reset_token,
                           hash_password, hash_password_reset_token,
                           verify_password)
from models.password_reset_token import PasswordResetToken
from models.refresh_token import RefreshToken
from models.user import User
from repositories.password_reset_token import PasswordResetTokenRepository
from repositories.refresh_token import RefreshTokenRepository
from repositories.user import UserRepository
from schemas.auth import UserResponse  # type: ignore
from schemas.auth import (AuthResponse, ForgotPasswordRequest,  # type: ignore
                          LoginRequest, ResetPasswordRequest)
from services.email import EmailService
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class AuthService:

    def __init__(
        self,
        db: AsyncSession,
        email_service: EmailService | None = None,
    ) -> None:
        self.db = db
        self.user_repository = UserRepository(db)
        self.refresh_token_repository = RefreshTokenRepository(db)
        self.password_reset_token_repository = (
        PasswordResetTokenRepository(db)
        )
        self.email_service = (
            email_service
            or EmailService()
        )

    # ---------------------------------------------------------
    # User authentication
    # ---------------------------------------------------------

    async def authenticate(
        self,
        payload: LoginRequest,
    ) -> tuple[User, str, str]:

        user = await self.user_repository.get_by_username(
            payload.username
        )

        if user is None:
            raise BusinessRuleError(
                "Invalid username or password."
            )

        if not user.is_active:
            raise BusinessRuleError(
                "User account is inactive."
            )

        if not verify_password(
            payload.password,
            user.password_hash,
        ):
            raise BusinessRuleError(
                "Invalid username or password."
            )

        # -----------------------------------------------------
        # 2FA integration point
        # -----------------------------------------------------
        #
        # Later:
        #
        # if user.is_2fa_enabled:
        #     verify second factor here
        #
        # Do not issue tokens until 2FA succeeds.
        # -----------------------------------------------------

        access_token = create_access_token(
            user_id=user.id,
            role=user.role.value,
        )

        refresh_token = await self._create_refresh_token(
            user_id=user.id,
        )

        return (
            user,
            access_token,
            refresh_token,
        )

    # ---------------------------------------------------------
    # Refresh access token
    # ---------------------------------------------------------

    async def refresh(
        self,
        refresh_token: str,
    ) -> tuple[User, str, str]:

        token_hash = self._hash_refresh_token(
            refresh_token
        )

        stored_token = (
            await self.refresh_token_repository
            .get_by_token_hash(token_hash)
        )

        if stored_token is None:
            raise BusinessRuleError(
                "Invalid refresh token."
            )

        # -----------------------------------------------------
        # Replay detection
        # -----------------------------------------------------

        if stored_token.revoked_at is not None:

            # That means the token was already revoked.
            # A revoked refresh token was presented again.
            # This can indicate token theft/replay.
            # Revoke the complete token family.

            await self.refresh_token_repository.revoke_family(
                stored_token.family_id
            )

            await self.db.commit()

            raise BusinessRuleError(
                "Refresh token reuse detected."
            )

        # -----------------------------------------------------
        # Expiration
        # -----------------------------------------------------

        now = datetime.now(UTC)

        if stored_token.expires_at <= now:

            await self.db.rollback()

            raise BusinessRuleError(
                "Refresh token has expired."
            )

        # -----------------------------------------------------
        # Get user
        # -----------------------------------------------------

        user = await self.user_repository.get_by_id(
            stored_token.user_id
        )

        if user is None:
            raise NotFoundError(
                f"User with id '{stored_token.user_id}' "
                "was not found."
            )

        if not user.is_active:
            raise BusinessRuleError(
                "User account is inactive."
            )

        # -----------------------------------------------------
        # Create replacement refresh token
        # -----------------------------------------------------

        new_refresh_token, new_token_record = (
            self._build_refresh_token(
                user_id=user.id,
                family_id=stored_token.family_id,
            )
        )

        # -----------------------------------------------------
        # Rotate old token
        # -----------------------------------------------------

        stored_token.revoked_at = now

        stored_token.replaced_by_token_id = (
            new_token_record.id
        )

        self.refresh_token_repository.add(
            new_token_record
        )

        # -----------------------------------------------------
        # New access token
        # -----------------------------------------------------

        access_token = create_access_token(
            user_id=user.id,
            role=user.role.value,
        )

        try:
            await self.db.commit()

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to rotate refresh token."
            ) from None

        return (
            user,
            access_token,
            new_refresh_token,
        )

    # ---------------------------------------------------------
    # Logout
    # ---------------------------------------------------------

    async def logout(
        self,
        refresh_token: str,
    ) -> None:

        token_hash = self._hash_refresh_token(
            refresh_token
        )

        stored_token = (
            await self.refresh_token_repository
            .get_by_token_hash(token_hash)
        )

        if stored_token is None:
            # Logout should be effectively idempotent.
            return

        if stored_token.revoked_at is None:

            stored_token.revoked_at = (
                datetime.now(UTC)
            )

            await self.db.commit()

    
    # ---------------------------------------------------------
    # Forgot password
    # ---------------------------------------------------------

    async def forgot_password(
    self,
    email: str,
    ) -> None:
        """
        Initiate password recovery.

        The method intentionally behaves the same whether
        the user exists or not.

        Security properties:

        - Does not reveal whether an account exists.
        - Previous unused reset tokens are invalidated.
        - Reset token is committed before email delivery.
        - If email delivery fails, the newly-created token
        is invalidated.
        - Raw tokens are never logged.
        """

        # -----------------------------------------------------
        # Find user
        # -----------------------------------------------------

        user = await self.user_repository.get_by_email(
            email
        )

        # Do not reveal whether the account exists.
        if user is None:
            return

        if not user.is_active:
            return

        # -----------------------------------------------------
        # Generate reset token
        # -----------------------------------------------------

        raw_token = generate_password_reset_token()

        token_hash = hash_password_reset_token(
            raw_token
        )

        now = datetime.now(UTC)

        expires_at = (
            now
            + timedelta(
                minutes=(
                    settings
                    .password_reset_token_expire_minutes
                )
            )
        )

        token_record = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=expires_at,
        )

        # -----------------------------------------------------
        # Revoke old tokens and commit new token
        # -----------------------------------------------------

        try:
            await (
                self.password_reset_token_repository
                .revoke_unused_for_user(
                    user.id
                )
            )

            self.password_reset_token_repository.add(
                token_record
            )

            await self.db.commit()

            # Optional but useful if the DB generates fields
            # that are needed after commit.
            await self.db.refresh(
                token_record
            )

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to initiate password reset."
            ) from None

        # -----------------------------------------------------
        # Send reset email
        # -----------------------------------------------------

        try:

            await (
                self.email_service
                .send_password_reset_email(
                    recipient_email=user.email,
                    reset_token=raw_token,
                )
            )

        except EmailDeliveryError:

            # -------------------------------------------------
            # Email failed AFTER token was committed.
            #
            # Therefore the committed token must now be
            # invalidated.
            # -------------------------------------------------

            try:

                await (
                    self.password_reset_token_repository
                    .invalidate(
                        token_record
                    )
                )

                await self.db.commit()

            except IntegrityError:

                await self.db.rollback()

                # Do not expose this failure to the client.
                # Log operational details without the token.
                logger.exception(
                    "Failed to invalidate password reset token "
                    "after email delivery failure for user_id=%s",
                    user.id,
                )

            # -------------------------------------------------
            # Log without raw token or reset URL
            # -------------------------------------------------

            logger.warning(
                "Password reset email could not be delivered "
                "for user_id=%s",
                user.id,
            )

        # -------------------------------------------------
        # IMPORTANT
        #
        # Return normally so the API keeps the generic
        # anti-account-enumeration response.
        # -------------------------------------------------

        return
        
        

        # ---------------------------------------------------------
        # IMPORTANT
        # ---------------------------------------------------------
        #
        # raw_token will eventually be sent through the
        # configured email service.
        #
        # Do NOT return it through the API response.
        #
        # await email_service.send_password_reset(...)
        #

    # ---------------------------------------------------------
    # Reset password
    # ---------------------------------------------------------

    async def reset_password(
        self,
        payload: ResetPasswordRequest,
    ) -> None:
        """
        Reset a user's password using a valid password-reset token.

        The reset token is single-use and expires after the
        configured period.

        All existing refresh-token sessions are revoked after
        successful password reset.
        """
        
        token_hash = hash_password_reset_token(payload.token)

        token_record = (
            await self.password_reset_token_repository
            .get_by_token_hash(token_hash)
        )

        if token_record is None:
            raise BusinessRuleError(
                "Invalid or expired password reset token."
            )

        now = datetime.now(UTC)

        if token_record.used_at is not None:
            raise BusinessRuleError(
                "Invalid or expired password reset token."
            )

        if token_record.expires_at <= now:
            raise BusinessRuleError(
                "Invalid or expired password reset token."
            )

        user = await self.user_repository.get_by_id(
         token_record.user_id
        )

        if user is None:
            raise NotFoundError(
                "User account was not found."
         )

        if not user.is_active:
            raise BusinessRuleError(
                "User account is inactive."
            )

    # -----------------------------------------------------
    # Change password
    # -----------------------------------------------------

        user.password_hash = hash_password(
            payload.new_password
        )

    # -----------------------------------------------------
    # Make reset token single-use
    # -----------------------------------------------------

        token_record.used_at = now

    # -----------------------------------------------------
    # Revoke all existing refresh-token sessions
    # -----------------------------------------------------

        await self.refresh_token_repository.revoke_all_for_user(
            user.id
        )

        try:
            await self.db.commit()

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to reset password."
            ) from None

    # ---------------------------------------------------------
    # Create refresh token
    # ---------------------------------------------------------

    async def _create_refresh_token(
            self,
            user_id: int,
    ) -> str:
    
            raw_token, token_record = (
                self._build_refresh_token(
                    user_id=user_id,
                )
            )

            try:
                self.refresh_token_repository.add(
                    token_record
                )

                await self.db.commit()

            except IntegrityError:
                await self.db.rollback()

                raise ConflictError(
                    "Unable to create refresh token."
                ) from None

            return raw_token
    
    # ---------------------------------------------------------
    # Build refresh token record
    # ---------------------------------------------------------

    def _build_refresh_token(
        self,
        *,
        user_id: int,
        family_id: UUID | None = None,
    ) -> tuple[str, RefreshToken]:

        raw_token = secrets.token_urlsafe(64)

        token_hash = self._hash_refresh_token(
            raw_token
        )

        now = datetime.now(UTC)

        expires_at = (
            now
            + timedelta(
                days=30  # One thing I would change later with settings.refresh_token_expire_days
            )
        )

        token_record = RefreshToken(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            family_id=family_id or uuid4(),
            expires_at=expires_at,
        )

        return (
            raw_token,
            token_record,
        )
    
    # ---------------------------------------------------------
    # Hash refresh token
    # ---------------------------------------------------------

    @staticmethod
    def _hash_refresh_token(
        token: str,
    ) -> str:

        return hashlib.sha512(
            token.encode("utf-8")
        ).hexdigest()

    