from core.exceptions import (AuthorizationError, BusinessRuleError,
                             ConflictError, NotFoundError)
from models.plant_mail_recipient import PlantMailRecipient
from models.user import User, UserRole
from repositories.plant import PlantRepository
from repositories.plant_mail_recipient import PlantMailRecipientRepository
from schemas.plant_mail_recipient import (PlantMailRecipientCreate,
                                          PlantMailRecipientUpdate)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class PlantMailRecipientService:
    def __init__(self, db:  AsyncSession) -> None:
        self.db = db
        self.repository = PlantMailRecipientRepository(db)
        self.plant_repository = PlantRepository(db)

    async def create(
        self,*,
        actor: User,
        plant_id: int,
        payload: PlantMailRecipientCreate,
    ) -> PlantMailRecipient:
        
        self._validate_management_access(
            actor=actor,
        )
        
        plant = await self.plant_repository.get_by_id(plant_id)

        if plant is None:
            raise NotFoundError(
                f"Plant with id '{plant_id}' was not found."
            )

        if not plant.is_active:
            raise BusinessRuleError(
                f"Cannot add a mail recipient to inactive "
                f"plant '{plant_id}'."
            )

        existing_recipient = (
            await self.repository.get_by_plant_and_email(
                plant_id=plant_id,
                email=str(payload.email),
            )
        )

        if existing_recipient is not None:
            raise ConflictError(
                f"Email '{payload.email}' is already configured "
                f"for plant '{plant_id}'."
            )

        recipient = PlantMailRecipient(
            plant_id=plant_id,
            email=str(payload.email),
        )

        try:
            self.repository.add(recipient)

            await self.db.commit()
            await self.db.refresh(recipient)

            return recipient

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to create mail recipient because "
                "the recipient data violates a database constraint."
            ) from None

    async def get_by_id(
        self, *,
        actor: User,
        recipient_id: int,
    ) -> PlantMailRecipient:
        
        self._validate_management_access(
            actor=actor,
        )
        recipient = await self.repository.get_by_id(recipient_id)

        if recipient is None:
            raise NotFoundError(
                f"Mail recipient with id "
                f"'{recipient_id}' was not found."
            )

        return recipient

    async def get_by_plant_id(
        self, *,
        actor: User,
        plant_id: int,
    ) -> list[PlantMailRecipient]:
        self._validate_management_access(
            actor=actor,
        )
        plant = await self.plant_repository.get_by_id(plant_id)

        if plant is None:
            raise NotFoundError(
                f"Plant with id '{plant_id}' was not found."
            )

        return await self.repository.get_by_plant_id(plant_id)

    async def update(
        self, 
        *,
        actor: User,
        recipient_id: int,
        payload: PlantMailRecipientUpdate,
    ) -> PlantMailRecipient:
        
        self._validate_management_access(
            actor=actor,
        )
        recipient = await self.get_by_id( actor=actor,
        recipient_id=recipient_id,)

        update_data = payload.model_dump(
            exclude_unset=True,
        )

        if "email" in update_data:
            email = str(update_data["email"])

            existing_recipient = (
                await self.repository.get_by_plant_and_email(
                    plant_id=recipient.plant_id,
                    email=email,
                )
            )

            if (
                existing_recipient is not None
                and existing_recipient.id != recipient.id
            ):
                raise ConflictError(
                    f"Email '{email}' is already configured "
                    f"for plant '{recipient.plant_id}'."
                )

            update_data["email"] = email

        for field, value in update_data.items():
            setattr(recipient, field, value)

        try:
            await self.db.commit()
            await self.db.refresh(recipient)

            return recipient

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to update mail recipient because "
                "the recipient data violates a database constraint."
            ) from None

    async def deactivate(
        self,*,
        actor: User,
        recipient_id: int,
    ) -> PlantMailRecipient:
        recipient = await self.get_by_id(actor=actor,
        recipient_id=recipient_id,)

        if not recipient.is_active:
            return recipient

        recipient.is_active = False

        try:
            await self.db.commit()
            await self.db.refresh(recipient)

            return recipient

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to deactivate mail recipient."
            ) from None

    #refresh() tells SQLAlchemy to reload the state of an ORM object from the database.

    # It discards any stale or cached values in memory and replaces them with the latest values from the DB.

    # This is especially useful right after a commit(), because:

    # The database may have generated new values (e.g., auto‑incremented id, timestamps, triggers).

    # You want your Python object (recipient here) to reflect those changes immediately.
    
    # =========================================================
    # Internal: Authorization
    # =========================================================

    @staticmethod
    def _validate_management_access(
        *,
        actor: User,
    ) -> None:
        """
        Validate whether the acting user can manage
        plant mail recipients.

        Plant mail recipient management is restricted
        to Admin and Super Admin users.
        """

        if actor.role in (
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        ):
            return

        raise AuthorizationError(
            "You do not have permission to manage "
            "plant mail recipients."
        )