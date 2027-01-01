from pydantic import BaseModel, ConfigDict, EmailStr


class PlantMailRecipientCreate(BaseModel):
    email: EmailStr


class PlantMailRecipientUpdate(BaseModel):
    email: EmailStr | None = None

    is_active: bool | None = None


class PlantMailRecipientResponse(BaseModel):
    id: int
    plant_id: int
    email: EmailStr
    is_active: bool

    model_config = ConfigDict(
        from_attributes=True,
    )