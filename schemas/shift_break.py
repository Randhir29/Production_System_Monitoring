from datetime import time

from pydantic import BaseModel, ConfigDict, Field


class ShiftBreakCreate(BaseModel):
    start_time: time
    end_time: time


class ShiftBreakUpdate(BaseModel):
    start_time: time | None = None
    end_time: time | None = None

    display_order: int | None = Field(
        default=None,
        ge=1,
    )

    is_active: bool | None = None


class ShiftBreakResponse(BaseModel):
    id: int
    shift_id: int
    start_time: time
    end_time: time
    display_order: int
    is_active: bool

    model_config = ConfigDict(
        from_attributes=True,
    )