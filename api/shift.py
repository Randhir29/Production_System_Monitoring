from typing import Annotated

from core.auth import AdminOrSuperAdmin, get_current_user
from db.dependencies import get_db
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.shift import ShiftCreate, ShiftResponse, ShiftUpdate
from services.shift import ShiftService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    tags=["Shifts"],
    dependencies=[
                Depends(AdminOrSuperAdmin),
                ],
)


def get_shift_service(
    db: AsyncSession = Depends(get_db),
) -> ShiftService:
    return ShiftService(db=db)


@router.post(
    "/carousels/{carousel_id}/shifts",
    response_model=ShiftResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_shift(
    carousel_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    payload: ShiftCreate,
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:

        shift = await service.create(
            actor=current_user,
            carousel_id=carousel_id,
            payload=payload,
        )

        return ShiftResponse.model_validate(shift)


@router.get(
    "/carousels/{carousel_id}/shifts",
    response_model=list[ShiftResponse],
)
async def get_shifts(
    carousel_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: ShiftService = Depends(get_shift_service),
) -> list[ShiftResponse]:
        
        shifts = await service.get_by_carousel_id(
            actor=current_user,
            carousel_id=carousel_id,
        )

        return [
            ShiftResponse.model_validate(shift)
            for shift in shifts
        ]



@router.get(
    "/shifts/{shift_id}",
    response_model=ShiftResponse,
)
async def get_shift(
    shift_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
        
        shift = await service.get_by_id(
            actor=current_user,
            shift_id=shift_id,
        )

        return ShiftResponse.model_validate(shift)



@router.patch(
    "/shifts/{shift_id}",
    response_model=ShiftResponse,
)
async def update_shift(
    shift_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    payload: ShiftUpdate,
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    
        shift = await service.update(
            actor=current_user,
            shift_id=shift_id,
            payload=payload,
        )

        return ShiftResponse.model_validate(shift)


@router.delete(
    "/shifts/{shift_id}",
    response_model=ShiftResponse,
)
async def deactivate_shift(
    shift_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:

        shift = await service.deactivate(
            actor=current_user,
            shift_id=shift_id,
        )

        return ShiftResponse.model_validate(shift)
