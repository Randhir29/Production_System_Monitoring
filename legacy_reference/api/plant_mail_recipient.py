from typing import Annotated

from core.auth import AdminOrSuperAdmin, get_current_user
from db.dependencies import get_db
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.plant_mail_recipient import (PlantMailRecipientCreate,
                                          PlantMailRecipientResponse,
                                          PlantMailRecipientUpdate)
from services.plant_mail_recipient import PlantMailRecipientService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    tags=["Plant Mail Recipients"],
    dependencies=[
                Depends(AdminOrSuperAdmin),
            ],
)


def get_plant_mail_recipient_service(
    db: AsyncSession = Depends(get_db),
) -> PlantMailRecipientService:
    return PlantMailRecipientService(db=db)


@router.post(
    "/plants/{plant_id}/mail-recipients",
    response_model=PlantMailRecipientResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_mail_recipient(
    plant_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    payload: PlantMailRecipientCreate,
    service: PlantMailRecipientService = Depends(
        get_plant_mail_recipient_service,
    ),
) -> PlantMailRecipientResponse:
    
        recipient = await service.create(
            actor=current_user,
            plant_id=plant_id,
            payload=payload,
        )

        return PlantMailRecipientResponse.model_validate(
            recipient
        )



@router.get(
    "/plants/{plant_id}/mail-recipients",
    response_model=list[PlantMailRecipientResponse],
)
async def get_mail_recipients(
    plant_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: PlantMailRecipientService = Depends(
        get_plant_mail_recipient_service,
    ),
) -> list[PlantMailRecipientResponse]:
    
        recipients = await service.get_by_plant_id(
            actor=current_user,
            plant_id=plant_id,
        )

        return [
            PlantMailRecipientResponse.model_validate(
                recipient
            )
            for recipient in recipients
        ]



@router.get(
    "/mail-recipients/{recipient_id}",
    response_model=PlantMailRecipientResponse,
)
async def get_mail_recipient(
    recipient_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: PlantMailRecipientService = Depends(
        get_plant_mail_recipient_service,
    ),
) -> PlantMailRecipientResponse:
    
        recipient = await service.get_by_id(
            actor=current_user,
            recipient_id=recipient_id,
        )

        return PlantMailRecipientResponse.model_validate(
            recipient
        )



@router.patch(
    "/mail-recipients/{recipient_id}",
    response_model=PlantMailRecipientResponse,
)
async def update_mail_recipient(
    recipient_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    payload: PlantMailRecipientUpdate,
    service: PlantMailRecipientService = Depends(
        get_plant_mail_recipient_service,
    ),
) -> PlantMailRecipientResponse:

        recipient = await service.update(
            actor=current_user,
            recipient_id=recipient_id,
            payload=payload,
        )

        return PlantMailRecipientResponse.model_validate(
            recipient
        )



@router.delete(
    "/mail-recipients/{recipient_id}",
    response_model=PlantMailRecipientResponse,
)
async def deactivate_mail_recipient(
    recipient_id: int,
    current_user: Annotated[User,Depends(get_current_user),],
    service: PlantMailRecipientService = Depends(
        get_plant_mail_recipient_service,
    ),
) -> PlantMailRecipientResponse:
    
        recipient = await service.deactivate(
            actor=current_user,
            recipient_id=recipient_id,
        )

        return PlantMailRecipientResponse.model_validate(
            recipient
        )