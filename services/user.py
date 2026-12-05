from core.exceptions import (AuthorizationError, BusinessRuleError,
                             ConflictError, NotFoundError)
from core.security import hash_password
from models.user import User, UserRole
from repositories.password_reset_token import PasswordResetTokenRepository
from repositories.refresh_token import RefreshTokenRepository
from repositories.user import UserRepository
from schemas.user import (CreateUserRequest, UpdateUserRequest,
                          UpdateUserRoleRequest, UpdateUserStatusRequest)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class UserService:
    """
    Handles administrative user-management operations.

    Authorization is enforced here in addition to API-level
    role dependencies so that business rules are not dependent
    solely on the HTTP layer.
    """

    def __init__(
        self,
        db: AsyncSession,
    ) -> None:
        self.db = db

        self.user_repository = UserRepository(db)

        self.refresh_token_repository = (
            RefreshTokenRepository(db)
        )

        self.password_reset_token_repository = (
            PasswordResetTokenRepository(db)
        )

    # =========================================================
    # Create User
    # =========================================================

    async def create_user(
        self,
        *,
        actor: User,
        payload: CreateUserRequest,
    ) -> User:
        """
        Create a user after validating that the acting user
        is authorized to assign the requested role.
        """

        self._validate_role_creation(
            actor=actor,
            requested_role=payload.role,
        )

        existing_user = (
            await self.user_repository.get_by_username(
                payload.username
            )
        )

        if existing_user is not None:
            raise ConflictError(
                f"Username '{payload.username}' "
                "is already registered."
            )

        existing_email = (
            await self.user_repository.get_by_email(
                payload.email
            )
        )

        if existing_email is not None:
            raise ConflictError(
                f"Email '{payload.email}' "
                "is already registered."
            )

        user = User(
            username=payload.username,
            email=payload.email,
            password_hash=hash_password(
                payload.password
            ),
            role=payload.role,
            is_active=True,
            is_2fa_enabled=False,
        )

        try:
            self.user_repository.add(user)

            await self.db.commit()

            await self.db.refresh(user)

            return user

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to create user because the "
                "username or email already exists."
            ) from None

    # =========================================================
    # Change User Role
    # =========================================================

    async def change_user_role(
        self,
        *,
        actor: User,
        user_id: int,
        payload: UpdateUserRoleRequest,
    ) -> User:
        """
        Change a user's role.

        Refresh-token sessions are revoked because existing
        authentication sessions may contain the old role.
        """

        target_user = (
            await self._get_user_or_raise(
                user_id
            )
        )

        # -----------------------------------------------------
        # Cannot change own role
        # -----------------------------------------------------

        if target_user.id == actor.id:
            raise BusinessRuleError(
                "You cannot change your own role."
            )

        # -----------------------------------------------------
        # Validate authorization
        # -----------------------------------------------------

        self._validate_role_change(
            actor=actor,
            target_user=target_user,
            requested_role=payload.role,
        )

        # -----------------------------------------------------
        # Protect last active Super Admin
        # -----------------------------------------------------

        if (
            target_user.role
            == UserRole.SUPER_ADMIN
            and payload.role
            != UserRole.SUPER_ADMIN
        ):
            await self._ensure_not_last_active_super_admin(
                target_user
            )

        # -----------------------------------------------------
        # Apply role change
        # -----------------------------------------------------

        target_user.role = payload.role

        # -----------------------------------------------------
        # Revoke active refresh-token sessions
        # -----------------------------------------------------

        await self.refresh_token_repository.revoke_all_for_user(
            target_user.id
        )

        try:
            await self.db.commit()

            await self.db.refresh(
                target_user
            )

            return target_user

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to update user role."
            ) from None

    # =========================================================
    # Activate / Deactivate User
    # =========================================================

    async def update_user_status(
        self,
        *,
        actor: User,
        user_id: int,
        payload: UpdateUserStatusRequest,
    ) -> User:
        """
        Activate or deactivate a user.

        Deactivation revokes all refresh-token sessions.
        """

        target_user = (
            await self._get_user_or_raise(
                user_id
            )
        )

        if target_user.id == actor.id:
            raise BusinessRuleError(
                "You cannot change your own account status."
            )

        self._validate_status_change(
            actor=actor,
            target_user=target_user,
        )

        # -----------------------------------------------------
        # Protect last active Super Admin
        # -----------------------------------------------------

        if (
            target_user.role
            == UserRole.SUPER_ADMIN
            and target_user.is_active
            and not payload.is_active
        ):
            await self._ensure_not_last_active_super_admin(
                target_user
            )

        target_user.is_active = payload.is_active

        # -----------------------------------------------------
        # Session invalidation
        # -----------------------------------------------------

        await self.refresh_token_repository.revoke_all_for_user(
            target_user.id
        )

        try:
            await self.db.commit()

            await self.db.refresh(
                target_user
            )

            return target_user

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to update user status."
            ) from None

    # =========================================================
    # Get User
    # =========================================================

    async def get_user(
        self,
        *,
        actor: User,
        user_id: int,
    ) -> User:
        """
        Get a user.

        The API route determines which roles can access this
        operation. Additional business-level restrictions can
        be added here later if required.
        """

        return await self._get_user_or_raise(
            user_id
        )

    # =========================================================
    # Update User
    # =========================================================

    async def update_user(
        self,
        *,
        actor: User,
        user_id: int,
        payload: UpdateUserRequest,
    ) -> User:
        """
        Update non-security-sensitive user attributes.

        Role and account status are handled through dedicated
        operations.
        """

        target_user = (
            await self._get_user_or_raise(
                user_id
            )
        )

        self._validate_user_update(
            actor=actor,
            target_user=target_user,
        )

        # -----------------------------------------------------
        # Username
        # -----------------------------------------------------

        if (
            payload.username is not None
            and payload.username != target_user.username
        ):
            existing_user = (
                await self.user_repository.get_by_username(
                    payload.username
                )
            )

            if (
                existing_user is not None
                and existing_user.id != target_user.id
            ):
                raise ConflictError(
                    f"Username '{payload.username}' "
                    "is already registered."
                )

            target_user.username = payload.username

        # -----------------------------------------------------
        # Email
        # -----------------------------------------------------

        if (
            payload.email is not None
            and payload.email != target_user.email
        ):
            existing_user = (
                await self.user_repository.get_by_email(
                    payload.email
                )
            )

            if (
                existing_user is not None
                and existing_user.id != target_user.id
            ):
                raise ConflictError(
                    f"Email '{payload.email}' "
                    "is already registered."
                )

            target_user.email = payload.email

            # Existing password reset tokens should no longer
            # remain usable after an email change.

            await (
                self.password_reset_token_repository
                .revoke_unused_for_user(
                    target_user.id
                )
            )

        try:
            await self.db.commit()

            await self.db.refresh(
                target_user
            )

            return target_user

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to update user."
            ) from None

    # =========================================================
    # List Users
    # =========================================================

    async def list_users(
        self,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[User], int]:
        """
        Return a paginated list of users.

        Authorization is enforced at the API layer.
        """

        users = await self.user_repository.list_users(
            offset=offset,
            limit=limit,
        )

        total = await self.user_repository.count()

        return (
            users,
            total,
        )

    # =========================================================
    # Internal: Get User
    # =========================================================

    async def _get_user_or_raise(
        self,
        user_id: int,
    ) -> User:

        user = await self.user_repository.get_by_id(
            user_id
        )

        if user is None:
            raise NotFoundError(
                f"User with id '{user_id}' was not found."
            )

        return user

    # =========================================================
    # Internal: Role Creation Authorization
    # =========================================================

    @staticmethod
    def _validate_role_creation(
        *,
        actor: User,
        requested_role: UserRole,
    ) -> None:
        """
        Validate whether actor can create the requested role.
        """

        # -----------------------------------------------------
        # Super Admin
        # -----------------------------------------------------

        if actor.role == UserRole.SUPER_ADMIN:

            # Super Admin can create Admin and Normal User.
            # Creation of another Super Admin is intentionally
            # blocked through the normal API.

            if requested_role in (
                UserRole.ADMIN,
                UserRole.NORMAL_USER,
            ):
                return

            raise AuthorizationError(
                "Super Admin accounts cannot be created "
                "through this API."
            )

        # -----------------------------------------------------
        # Admin
        # -----------------------------------------------------

        if actor.role == UserRole.ADMIN:

            if requested_role == UserRole.NORMAL_USER:
                return

            raise AuthorizationError(
                "Admin users can create only Normal Users."
            )

        # -----------------------------------------------------
        # Normal User
        # -----------------------------------------------------

        raise AuthorizationError(
            "You do not have permission to create users."
        )

    # =========================================================
    # Internal: Role Change Authorization
    # =========================================================

    @staticmethod
    def _validate_role_change(
        *,
        actor: User,
        target_user: User,
        requested_role: UserRole,
    ) -> None:
        """
        Validate role-change authority.

        Rules:

        SUPER_ADMIN:
            - Can modify ADMIN and NORMAL_USER.
            - Cannot modify another SUPER_ADMIN.
            - Cannot assign SUPER_ADMIN through this API.

        ADMIN:
            - Can modify only NORMAL_USER.
            - Cannot modify ADMIN or SUPER_ADMIN.
            - Cannot assign ADMIN or SUPER_ADMIN.

        NORMAL_USER:
            - Cannot modify any user's role.
        """

        # -----------------------------------------------------
        # SUPER ADMIN
        # -----------------------------------------------------

        if actor.role == UserRole.SUPER_ADMIN:

            # Super Admin cannot modify another Super Admin.
            if target_user.role == UserRole.SUPER_ADMIN:
                raise AuthorizationError(
                    "Super Admins cannot change the role of "
                    "another Super Admin."
                )

            # Promotion to Super Admin is not allowed through
            # the normal user-management API.
            if requested_role == UserRole.SUPER_ADMIN:
                raise AuthorizationError(
                    "Super Admin role cannot be assigned "
                    "through this API."
                )

            return

        # -----------------------------------------------------
        # ADMIN
        # -----------------------------------------------------

        if actor.role == UserRole.ADMIN:

            # Admin can modify only Normal Users.
            if target_user.role != UserRole.NORMAL_USER:
                raise AuthorizationError(
                    "Admins cannot change the role of "
                    "Admin or Super Admin users."
                )

            # Admin cannot promote a Normal User to Admin
            # or Super Admin.
            if requested_role in (
                UserRole.ADMIN,
                UserRole.SUPER_ADMIN,
            ):
                raise AuthorizationError(
                    "Admins cannot assign Admin or "
                    "Super Admin roles."
                )

            return

        # -----------------------------------------------------
        # NORMAL USER
        # -----------------------------------------------------

        raise AuthorizationError(
            "You do not have permission to change user roles."
        )

    # =========================================================
    # Internal: Status Change Authorization
    # =========================================================

    @staticmethod
    def _validate_status_change(
        *,
        actor: User,
        target_user: User,
    ) -> None:
        """
        Validate whether actor can activate/deactivate
        the target user.
        """

        # -----------------------------------------------------
        # Super Admin
        # -----------------------------------------------------

        if actor.role == UserRole.SUPER_ADMIN:
            return

        # -----------------------------------------------------
        # Admin
        # -----------------------------------------------------

        if actor.role == UserRole.ADMIN:

            if target_user.role == UserRole.NORMAL_USER:
                return

            raise AuthorizationError(
                "Admin users cannot modify administrative "
                "accounts."
            )

        # -----------------------------------------------------
        # Normal User
        # -----------------------------------------------------

        raise AuthorizationError(
            "You do not have permission to change "
            "user status."
        )

    # =========================================================
    # Internal: Last Super Admin Protection
    # =========================================================

    async def _ensure_not_last_active_super_admin(
        self,
        target_user: User,
    ) -> None:
        """
        Prevent removal or deactivation of the last active
        Super Admin account.
        """

        active_super_admin_count = (
            await self.user_repository
            .count_active_super_admins()
        )

        if active_super_admin_count <= 1:
            raise BusinessRuleError(
                "The last active Super Admin cannot be "
                "deactivated or demoted."
            )

    # =========================================================
    # Internal: User Update Authorization
    # =========================================================

    @staticmethod
    def _validate_user_update(
        *,
        actor: User,
        target_user: User,
    ) -> None:
        """
        Validate whether the acting user can modify the target
        user's normal profile attributes.
        """

        # -----------------------------------------------------
        # Super Admin
        # -----------------------------------------------------

        if actor.role == UserRole.SUPER_ADMIN:
            return

        # -----------------------------------------------------
        # Admin
        # -----------------------------------------------------

        if actor.role == UserRole.ADMIN:

            if target_user.role == UserRole.NORMAL_USER:
                return

            raise AuthorizationError(
                "Admin users cannot modify administrative "
                "accounts."
            )

        # -----------------------------------------------------
        # Normal User
        # -----------------------------------------------------

        raise AuthorizationError(
            "You do not have permission to update users."
        )