from datetime import time

from core.exceptions import (AuthorizationError, BusinessRuleError,
                             ConflictError, NotFoundError)
from models.shift import Shift
from models.user import User, UserRole
from repositories.carousel import CarouselRepository
from repositories.shift import ShiftRepository
from schemas.shift import ShiftCreate, ShiftUpdate
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class ShiftService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ShiftRepository(db)
        self.carousel_repository = CarouselRepository(db)

    async def create(
        self,
        *,
        actor:User,
        carousel_id: int,
        payload: ShiftCreate,
    ) -> Shift:
        
        self._validate_management_access(actor=actor,)
        
        carousel = await self.carousel_repository.get_by_id(
            carousel_id
        )

        if carousel is None:
            raise NotFoundError(
                f"Carousel with id '{carousel_id}' was not found."
            )

        if not carousel.is_active:
            raise BusinessRuleError(
                f"Cannot create a shift for inactive "
                f"carousel '{carousel_id}'."
            )

        self._validate_shift_time(
            start_time=payload.start_time,
            end_time=payload.end_time,
        )

        shift = Shift(
            carousel_id=carousel_id,
            name=payload.name,
            start_time=payload.start_time,
            end_time=payload.end_time,
        )

        try:
            self.repository.add(shift)

            await self.db.commit()
            await self.db.refresh(shift)

            return shift

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to create shift because the "
                "shift data violates a database constraint."
            ) from None

    async def get_by_id(self, *,
                        actor:User,
                        shift_id: int) -> Shift:
        
        self._validate_management_access(actor=actor,)
        
        shift = await self.repository.get_by_id(shift_id)

        if shift is None:
            raise NotFoundError(
                f"Shift with id '{shift_id}' was not found."
            )

        return shift

    async def get_by_carousel_id(
        self, * , 
        actor: User,
        carousel_id: int,
    ) -> list[Shift]:
        
        self._validate_management_access(actor=actor,)
        
        carousel = await self.carousel_repository.get_by_id(
            carousel_id
        )

        if carousel is None:
            raise NotFoundError(
                f"Carousel with id '{carousel_id}' was not found."
            )

        return await self.repository.get_by_carousel_id(
            carousel_id
        )

    async def update(
        self,*,
        actor:User,
        shift_id: int,
        payload: ShiftUpdate,
    ) -> Shift:
        self._validate_management_access(actor=actor,)
        shift = await self.get_by_id(
            actor=actor,
            shift_id=shift_id)

        update_data = payload.model_dump(
            exclude_unset=True,
        )

        start_time = update_data.get(
            "start_time",
            shift.start_time,
        )

        end_time = update_data.get(
            "end_time",
            shift.end_time,
        )

        self._validate_shift_time(
            start_time=start_time,
            end_time=end_time,
        )

        for field, value in update_data.items():
            setattr(shift, field, value)

        try:
            await self.db.commit()
            await self.db.refresh(shift)

            return shift

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to update shift because the "
                "shift data violates a database constraint."
            ) from None

    async def deactivate(self, 
                         *,
                         actor:User,
                         shift_id: int) -> Shift:
        shift = await self.get_by_id(
            actor=actor,
            shift_id=shift_id)

        if not shift.is_active:
            return shift

        shift.is_active = False

        try:
            await self.db.commit()
            await self.db.refresh(shift)

            return shift

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to deactivate shift."
            ) from None

    @staticmethod
    def _validate_shift_time(
        *,
        start_time: time,
        end_time: time,
    ) -> None:
        if start_time == end_time:
            raise BusinessRuleError(
                "Shift start time and end time "
                "cannot be the same."
            )
            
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