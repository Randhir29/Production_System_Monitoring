from typing import Annotated

from core.auth import AdminOrSuperAdmin, get_current_user
from core.security import encrypt_password
from db.dependencies import get_db
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.plant import PlantCreate, PlantResponse, PlantUpdate
from services.plant import PlantService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/plants",
    tags=["Plants"],
    dependencies=[
            Depends(AdminOrSuperAdmin),
        ],
)


async def get_plant_service(
    db: AsyncSession = Depends(get_db),
) -> PlantService:
    return PlantService(
        db=db,
        encrypt_password=encrypt_password,
    )


@router.post(
    "",
    response_model=PlantResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_plant(
    payload: PlantCreate,
    current_user: Annotated[User,Depends(get_current_user),],
    service: PlantService = Depends(get_plant_service),
) -> PlantResponse:
        plant = await service.create(actor=current_user,payload=payload)

        return PlantResponse.model_validate(plant)



@router.get(
    "",
    response_model=list[PlantResponse],
)
async def get_plants(
    current_user: Annotated[User,Depends(get_current_user),],
    service: PlantService = Depends(get_plant_service),
) -> list[PlantResponse]:
    plants = await service.get_all(actor=current_user)

    return [
        PlantResponse.model_validate(plant)
        for plant in plants
    ]


@router.get(
    "/{plant_id}",
    response_model=PlantResponse,
)
async def get_plant(
    plant_id: int,
    current_user:Annotated[User,Depends(get_current_user),], 
    service: PlantService = Depends(get_plant_service),
) -> PlantResponse:
        
        plant = await service.get_by_id(actor=current_user,plant_id=plant_id)

        return PlantResponse.model_validate(plant)



@router.patch(
    "/{plant_id}",
    response_model=PlantResponse,
)
async def update_plant(
    plant_id: int,
    current_user:Annotated[User,Depends(get_current_user),], 
    payload: PlantUpdate,
    service: PlantService = Depends(get_plant_service),
) -> PlantResponse:
        
        plant = await service.update(
            actor=current_user,
            plant_id=plant_id,
            payload=payload,
        )

        return PlantResponse.model_validate(plant)



@router.delete(
    "/{plant_id}",
    response_model=PlantResponse,
)
async def deactivate_plant(
    plant_id: int,
    current_user:Annotated[User,Depends(get_current_user),], 
    service: PlantService = Depends(get_plant_service),
) -> PlantResponse:
        plant = await service.deactivate(actor=current_user,plant_id=plant_id)

        return PlantResponse.model_validate(plant)

    