from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field


class PlantCreate(BaseModel):
    location_id: str = Field(
        min_length=1,
        max_length=50,
    )

# We use Field() to add constraints.

    plant_name: str = Field(
        min_length=1,
        max_length=150,
    )

    host: str = Field(
        min_length=1,
        max_length=255,
    )

    port: int = Field(  # this ensures the port value is always within the valid TCP/UDP port range (1–65535)
        ge=1,
        le=65535,
    )

    username: str = Field(
        min_length=1,
        max_length=100,
    )

    db_type: str = Field(
        min_length=1,
        max_length=30,
    )

    db_name: str = Field(
        min_length=1,
        max_length=150,
    )

    password: str = Field(
        min_length=1,
    )

    day_end_cutoff: time


class PlantUpdate(BaseModel):
    location_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=50,
    )

    plant_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=150,
    )

    host: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    port: int | None = Field(
        default=None,
        ge=1,
        le=65535,
    )

    username: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    db_type: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
    )

    db_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=150,
    )

    password: str | None = Field(
        default=None,
        min_length=1,
    )

    day_end_cutoff: time | None = None

    is_active: bool | None = None


class PlantResponse(BaseModel):
    id: int
    location_id: str
    plant_name: str
    host: str
    port: int
    username: str
    db_type: str
    db_name: str

    last_production_sync_at: datetime | None
    last_event_sync_at: datetime | None

    day_end_cutoff: time
    is_active: bool

    model_config = ConfigDict(
        from_attributes=True,
    )

    #1. Purpose of from_attributes=True. This setting tells Pydantic: “You can build this model directly from ORM objects (like SQLAlchemy rows), not just plain dictionaries.”Pydantic will read attributes from the SQLAlchemy object (plant.id, plant.plant_name, etc.) and convert them into a PlantResponse.Without from_attributes=True, Pydantic would expect a dict, not an ORM instance — and you’d get a validation error.

    #2. Why not needed in PlantCreate or PlantUpdate.PlantCreate and PlantUpdate are input schemas — they represent data coming from the client (request body), not from the database.FastAPI automatically parses JSON into Python dicts before validation.Therefore, these models are validated from dicts, not ORM objects.They don’t need to read attributes from SQLAlchemy instances, so from_attributes=True is unnecessary.