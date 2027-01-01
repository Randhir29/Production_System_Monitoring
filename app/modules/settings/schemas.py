from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    setting_key: str
    category: str
    value_type: str
    value: Any | None
    default_value: Any | None
    min_value: Decimal | None
    max_value: Decimal | None
    allowed_values: list[str] | None
    unit: str | None
    description: str
    editable_by_roles: list[str]
    updated_at: datetime


class SettingChange(BaseModel):
    key: str
    value: Any | None = None
    editable_by_roles: list[str] | None = None


class SettingsPatch(BaseModel):
    changes: list[SettingChange] = Field(min_length=1)


class HistoryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    value: Any | None
    valid_from: datetime
    valid_to: datetime | None
    changed_by: int | None
