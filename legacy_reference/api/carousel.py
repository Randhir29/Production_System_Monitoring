from typing import Annotated

from core.auth import AdminOrSuperAdmin, get_current_user
from db.dependencies import get_db
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.carousel import CarouselCreate, CarouselResponse, CarouselUpdate
from services.carousel import CarouselService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    tags=["Carousels"],
    dependencies=[
        Depends(AdminOrSuperAdmin),
    ],
)


def get_carousel_service(
    db: AsyncSession = Depends(get_db),
) -> CarouselService:
    return CarouselService(db=db)


# ============================================================
# Create
# ============================================================

@router.post(
    "/plants/{plant_id}/carousels",
    response_model=CarouselResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_carousel(
    plant_id: int,
    payload: CarouselCreate,
    current_user: Annotated[User,Depends(get_current_user),],
    service: CarouselService = Depends(
        get_carousel_service
    ),
) -> CarouselResponse:

    carousel = await service.create(
        actor=current_user,
        plant_id=plant_id,
        payload=payload,
    )

    return CarouselResponse.model_validate(
        carousel
    )


# ============================================================
# Get By Plant
# ============================================================

@router.get(
    "/plants/{plant_id}/carousels",
    response_model=list[CarouselResponse],
)
async def get_carousels(
    plant_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: CarouselService = Depends(
        get_carousel_service
    ),
) -> list[CarouselResponse]:

    carousels = await service.get_by_plant_id(
        plant_id=plant_id,
        actor=current_user,
    )

    return [
        CarouselResponse.model_validate(carousel)
        for carousel in carousels
    ]


# ============================================================
# Get By ID
# ============================================================

@router.get(
    "/carousels/{carousel_id}",
    response_model=CarouselResponse,
)
async def get_carousel(
    carousel_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: CarouselService = Depends(
        get_carousel_service
    ),
) -> CarouselResponse:

    carousel = await service.get_by_id(
        carousel_id=carousel_id,
        actor=current_user,
    )

    return CarouselResponse.model_validate(
        carousel
    )


# ============================================================
# Update
# ============================================================

@router.patch(
    "/carousels/{carousel_id}",
    response_model=CarouselResponse,
)
async def update_carousel(
    carousel_id: int,
    payload: CarouselUpdate,
    current_user: Annotated[User,Depends(get_current_user),],
    service: CarouselService = Depends(
        get_carousel_service
    ),
) -> CarouselResponse:

    carousel = await service.update(
        actor=current_user,
        carousel_id=carousel_id,
        payload=payload,
    )

    return CarouselResponse.model_validate(
        carousel
    )


# ============================================================
# Deactivate
# ============================================================

@router.delete(
    "/carousels/{carousel_id}",
    response_model=CarouselResponse,
)
async def deactivate_carousel(
    carousel_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: CarouselService = Depends(
        get_carousel_service
    ),
) -> CarouselResponse:

    carousel = await service.deactivate(
        actor=current_user,
        carousel_id=carousel_id,
    )

    return CarouselResponse.model_validate(
        carousel
    )