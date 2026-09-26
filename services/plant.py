from collections.abc import Callable

from core.exceptions import AuthorizationError, ConflictError, NotFoundError
from models.plant import Plant
from models.user import User, UserRole
from repositories.plant import PlantRepository
from schemas.plant import PlantCreate, PlantUpdate
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class PlantService:
    def __init__(
        self,
        db: AsyncSession,        
        encrypt_password: Callable[[str], str], # It is a type annotation in Python, specifically using the typing.Callable type.
        # [[str], str] → means:It takes one argument of type str (the plain password).It returns a str (the encrypted password).
        
    ) -> None:
        self.db = db
        self.repository = PlantRepository(db)
        self.encrypt_password = encrypt_password

    async def create(self, 
                     *,
                    actor: User,
                    payload: PlantCreate,) -> Plant:
        
        self._validate_management_access(
            actor=actor,
        )
        
        existing_plant = await self.repository.get_by_location_id(
            payload.location_id
        )

        if existing_plant is not None:
            raise ConflictError(
                f"Plant with location_id "
                f"'{payload.location_id}' already exists."
            )

        plant = Plant(
            location_id=payload.location_id,
            plant_name=payload.plant_name,
            host=payload.host,
            port=payload.port,
            username=payload.username,
            db_type=payload.db_type,
            db_name=payload.db_name,
            encrypted_password=self.encrypt_password(
                payload.password
            ),
            day_end_cutoff=payload.day_end_cutoff,
        )

        try:
            self.repository.add(plant)

            await self.db.commit()
            await self.db.refresh(plant)

            return plant

        # This block catches a database error raised when an operation violates a constraint (e.g., unique key, foreign key, not null).

        except IntegrityError:

            await self.db.rollback()

            # By writing from None, you hide the original IntegrityError details, leaving only your custom ValueError.This makes logs and error messages cleaner and audit‑friendly, without leaking internal DB details.

            raise ConflictError(
                "Plant creation failed. Please verify the input data."
            ) from None

    async def get_by_id(self, 
                        *,
                        actor: User,
                        plant_id: int,) -> Plant:
        
        self._validate_management_access(
            actor=actor,
        )
        plant = await self.repository.get_by_id(plant_id)

        if plant is None:
            raise NotFoundError(
                f"Plant with id '{plant_id}' was not found."
            )

        return plant

    async def get_all(self,*,actor: User,) -> list[Plant]:
        
        self._validate_management_access(
            actor=actor,
        )
        return await self.repository.get_all()

    async def update(
        self,
        *,
        actor: User,
        plant_id: int,
        payload: PlantUpdate,
    ) -> Plant:
        
        self._validate_management_access(
            actor=actor,
        )
        
        plant = await self.get_by_id(
            actor=actor,
             plant_id=plant_id,)

        #.model_dump() → method that turns the model into a plain Python dict.  

        #exclude_unset=True → means only include fields that were explicitly set by the user/request.Default values or untouched fields will be excluded.This is especially useful for partial updates (PATCH).

        update_data = payload.model_dump(
            exclude_unset=True
        )

        if "location_id" in update_data:
            existing_plant = await self.repository.get_by_location_id(
                update_data["location_id"]
            )

            if (
                existing_plant is not None
                and existing_plant.id != plant.id  # we have to update data at same Id at not at different Id
            ):
                raise ConflictError(
                    f"Plant with location_id "
                    f"'{update_data['location_id']}' "
                    f"already exists."
                )

        if "password" in update_data:
            update_data["encrypted_password"] = (
                self.encrypt_password(
                    update_data.pop("password")
                )
            )

        for field, value in update_data.items():
            setattr(plant, field, value)

        try:
            await self.db.commit()
            await self.db.refresh(plant)

            return plant

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to update plant because the "
                "plant data violates a database constraint."
            ) from None

    async def deactivate(self,
                         *,
                         actor: User,
                         plant_id: int) -> Plant:
        
        self._validate_management_access(
            actor=actor,
        )

        
        plant = await self.get_by_id(
            actor=actor,
            plant_id=plant_id,)

        if not plant.is_active:
            return plant

        plant.is_active = False

        try:
            await self.db.commit()
            await self.db.refresh(plant)

            return plant

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to deactivate plant."
            ) from None
            
    # =========================================================
    # Internal: Authorization
    # =========================================================

    @staticmethod
    def _validate_management_access(
        *,
        actor: User,
    ) -> None:
        """
        Validate whether the acting user can manage plants.

        Plant management is restricted to Admin and
        Super Admin users.
        """

        if actor.role in (
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        ):
            return

        raise AuthorizationError(
            "You do not have permission to manage plants."
        )