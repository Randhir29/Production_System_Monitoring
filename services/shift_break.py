from datetime import time

from core.exceptions import (AuthorizationError, BusinessRuleError,
                             ConflictError, NotFoundError)
from models.shift_break import ShiftBreak
from models.user import User, UserRole
from repositories.shift import ShiftRepository
from repositories.shift_break import ShiftBreakRepository
from schemas.shift_break import ShiftBreakCreate, ShiftBreakUpdate
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class ShiftBreakService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ShiftBreakRepository(db)
        self.shift_repository = ShiftRepository(db)

    async def create(self,
                     *,
                    actor:User,
                    shift_id: int,
                    payload: ShiftBreakCreate,
    ) -> ShiftBreak:
        
        self._validate_management_access(actor=actor)
        
        shift = await self.shift_repository.get_by_id(shift_id)

        if shift is None:
            raise NotFoundError(
                f"Shift with id '{shift_id}' was not found."
            )

        if not shift.is_active:
            raise BusinessRuleError(
                f"Cannot create a break for inactive "
                f"shift '{shift_id}'."
            )

        self._validate_break_time(
            start_time=payload.start_time,
            end_time=payload.end_time,
        )

        self._validate_within_shift(
            shift_start=shift.start_time,
            shift_end=shift.end_time,
            break_start=payload.start_time,
            break_end=payload.end_time,
        )

        existing_breaks = await self.repository.get_by_shift_id(
            shift_id
        )

        self._validate_no_overlap(
            existing_breaks=existing_breaks,
            new_start=payload.start_time,
            new_end=payload.end_time,
        )

        shift_break = ShiftBreak(
            shift_id=shift_id,
            start_time=payload.start_time,
            end_time=payload.end_time,
        )

        try:
            self.repository.add(shift_break)

            await self.db.commit()
            await self.db.refresh(shift_break)

            return shift_break

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to create break because the "
                "break data violates a database constraint."
            ) from None

    async def get_by_id(self,
                        *,
                        actor:User,
                        break_id: int) -> ShiftBreak:
        
        self._validate_management_access(actor=actor)
        
        shift_break = await self.repository.get_by_id(break_id)

        if shift_break is None:
            raise NotFoundError(
                f"Break with id '{break_id}' was not found."
            )

        return shift_break

    async def get_by_shift_id(
        self,
        *,
        actor:User,
        shift_id: int,
    ) -> list[ShiftBreak]:
        
        self._validate_management_access(actor=actor)
        
        shift = await self.shift_repository.get_by_id(shift_id)

        if shift is None:
            raise NotFoundError(
                f"Shift with id '{shift_id}' was not found."
            )

        return await self.repository.get_by_shift_id(shift_id)

    async def update(
        self,
        *,
        actor:User,
        break_id: int,
        payload: ShiftBreakUpdate,
    ) -> ShiftBreak:
        
        self._validate_management_access(actor=actor)
        
        shift_break = await self.get_by_id(
            actor=actor,
            break_id=break_id)

        update_data = payload.model_dump(
            exclude_unset=True,
        )

        if "start_time" in update_data:
            start_time = update_data["start_time"]
        else:
            start_time = shift_break.start_time

        if "end_time" in update_data:
            end_time = update_data["end_time"]
        else:
            end_time = shift_break.end_time

        shift = await self.shift_repository.get_by_id(
            shift_break.shift_id
        )

        if shift is None:
            raise NotFoundError(
                f"Shift with id '{shift_break.shift_id}' "
                "was not found."
            )

        self._validate_break_time(
            start_time=start_time,
            end_time=end_time,
        )

        self._validate_within_shift(
            shift_start=shift.start_time,
            shift_end=shift.end_time,
            break_start=start_time,
            break_end=end_time,
        )

        existing_breaks = await self.repository.get_by_shift_id(
            shift_break.shift_id
        )

        self._validate_no_overlap(
            existing_breaks=existing_breaks,
            new_start=start_time,
            new_end=end_time,
            exclude_break_id=break_id,
        )

        for field, value in update_data.items():
            setattr(shift_break, field, value)

        try:
            await self.db.commit()
            await self.db.refresh(shift_break)

            return shift_break

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to update break because the "
                "break data violates a database constraint."
            ) from None

    async def deactivate(self, 
                         *,
                         actor:User,
                         break_id: int) -> ShiftBreak:
        shift_break = await self.get_by_id(
                                            actor=actor,
                                           break_id=break_id,)

        if not shift_break.is_active:
            return shift_break

        shift_break.is_active = False

        try:
            await self.db.commit()
            await self.db.refresh(shift_break)

            return shift_break

        except IntegrityError:
            await self.db.rollback()

            raise ConflictError(
                "Unable to deactivate break."
            ) from None

    @staticmethod
    def _validate_break_time(
        *,
        start_time: time,
        end_time: time,
    ) -> None:
        if start_time == end_time:
            raise BusinessRuleError(
                "Break start time and end time "
                "cannot be the same."
            )

    @staticmethod
    def _validate_within_shift(
        *,
        shift_start: time,
        shift_end: time,
        break_start: time,
        break_end: time,
    ) -> None:
        if shift_start < shift_end:
            if not (
                shift_start <= break_start
                and break_end <= shift_end
            ):
                raise BusinessRuleError(
                    "Break must be completely within "
                    "the shift timing."
                )

    @staticmethod
    def _validate_no_overlap(
        *,
        existing_breaks: list[ShiftBreak],
        new_start: time,
        new_end: time,
        exclude_break_id: int | None = None,
    ) -> None:
        for existing_break in existing_breaks:
            if ( # Ignore inactive breaks and ignore the break we’re editing.
                not existing_break.is_active
                or existing_break.id == exclude_break_id
            ):
                continue  # skip this break, move to next one

            if (
                new_start < existing_break.end_time
                and existing_break.start_time < new_end
            ):
                raise BusinessRuleError(
                    "Break timing overlaps with an "
                    "existing break."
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