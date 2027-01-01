from typing import Annotated

from core.auth import AdminOrSuperAdmin, get_current_user
from db.dependencies import get_db
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.shift_break import (ShiftBreakCreate, ShiftBreakResponse,
                                 ShiftBreakUpdate)
from services.shift_break import ShiftBreakService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    tags=["Shift Breaks"],
    dependencies=[
                    Depends(AdminOrSuperAdmin),
                ],
)


def get_shift_break_service(
    db: AsyncSession = Depends(get_db),
) -> ShiftBreakService:
    return ShiftBreakService(db=db)


@router.post(
    "/shifts/{shift_id}/breaks",
    response_model=ShiftBreakResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_shift_break(
    shift_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    payload: ShiftBreakCreate,
    service: ShiftBreakService = Depends(
        get_shift_break_service,
    ),
) -> ShiftBreakResponse:

        shift_break = await service.create(
            actor=current_user,
            shift_id=shift_id,
            payload=payload,
        )

        return ShiftBreakResponse.model_validate(
            shift_break
        )

    
@router.get(
    "/shifts/{shift_id}/breaks",
    response_model=list[ShiftBreakResponse],
)
async def get_shift_breaks(
    shift_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: ShiftBreakService = Depends(
        get_shift_break_service,
    ),
) -> list[ShiftBreakResponse]:
    
        breaks = await service.get_by_shift_id(
            actor=current_user,
            shift_id=shift_id,
        )

        return [
            ShiftBreakResponse.model_validate(
                shift_break
            )
            for shift_break in breaks
        ]


@router.get(
    "/breaks/{break_id}",
    response_model=ShiftBreakResponse,
)
async def get_shift_break(
    break_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: ShiftBreakService = Depends(
        get_shift_break_service,
    ),
) -> ShiftBreakResponse:

        shift_break = await service.get_by_id(
            actor=current_user,
            break_id=break_id,
        )

        return ShiftBreakResponse.model_validate(
            shift_break
        )



@router.patch(
    "/breaks/{break_id}",
    response_model=ShiftBreakResponse,
)
async def update_shift_break(
    break_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    payload: ShiftBreakUpdate,
    service: ShiftBreakService = Depends(
        get_shift_break_service,
    ),
) -> ShiftBreakResponse:
    
        shift_break = await service.update(
            actor=current_user,
            break_id=break_id,
            payload=payload,
        )

        return ShiftBreakResponse.model_validate(
            shift_break
        )



@router.delete(
    "/breaks/{break_id}",
    response_model=ShiftBreakResponse,
)
async def deactivate_shift_break(
    break_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: ShiftBreakService = Depends(
        get_shift_break_service,
    ),
) -> ShiftBreakResponse:

        shift_break = await service.deactivate(
            actor=current_user,
            break_id=break_id,
        )

        return ShiftBreakResponse.model_validate(
            shift_break
        )