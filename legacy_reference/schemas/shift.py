from datetime import time

from pydantic import BaseModel, ConfigDict, Field


class ShiftCreate(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=100,
    )

    start_time: time
    end_time: time


class ShiftUpdate(BaseModel):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    start_time: time | None = None
    end_time: time | None = None

    display_order: int | None = Field(
        default=None,
        ge=1,
    )

    is_active: bool | None = None


class ShiftResponse(BaseModel):
    id: int
    carousel_id: int
    name: str
    start_time: time
    end_time: time
    display_order: int
    is_active: bool

    model_config = ConfigDict(
        from_attributes=True,
    )