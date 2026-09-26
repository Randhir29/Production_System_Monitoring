from pydantic import BaseModel, ConfigDict, Field


class CarouselCreate(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=100,
    )

    heads: int = Field(
        ge=1,
    )

    rated_production: int = Field(
        ge=0,
    )

    min_production: int = Field(
        ge=0,
    )

    max_production: int = Field(
        ge=0,
    )

    skip_zero_performance_score: bool = False


class CarouselUpdate(BaseModel):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    heads: int | None = Field(
        default=None,
        ge=1,
    )

    rated_production: int | None = Field(
        default=None,
        ge=0,
    )

    min_production: int | None = Field(
        default=None,
        ge=0,
    )

    max_production: int | None = Field(
        default=None,
        ge=0,
    )

    skip_zero_performance_score: bool | None = None

    display_order: int | None = Field(
        default=None,
        ge=1,
    )

    is_active: bool | None = None


class CarouselResponse(BaseModel):
    id: int
    plant_id: int
    name: str
    heads: int
    rated_production: int
    min_production: int
    max_production: int
    skip_zero_performance_score: bool
    display_order: int
    is_active: bool

    model_config = ConfigDict(
        from_attributes=True,
    )