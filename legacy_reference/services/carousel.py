from core.exceptions import (AuthorizationError, BusinessRuleError,
                             ConflictError, NotFoundError)
from models.carousel import Carousel
from models.user import User, UserRole
from repositories.carousel import CarouselRepository
from repositories.plant import PlantRepository
from schemas.carousel import CarouselCreate, CarouselUpdate
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class CarouselService:
    """
    Handles carousel business operations.

    Authorization is enforced at the service layer in addition
    to the API layer so that business rules do not depend only
    on HTTP route protection.
    """
    
    def __init__(
        self,
        db: AsyncSession,
    ) -> None:

        self.db = db

        self.repository = CarouselRepository(
            db
        )

        self.plant_repository = PlantRepository(
            db
        )


    # =========================================================
    # Create Carousel
    # =========================================================

    async def create(
        self,
        *,
        actor: User,
        plant_id: int,
        payload: CarouselCreate,
    ) -> Carousel:
        """
        Create a carousel.

        Only Admin and Super Admin users are authorized.
        """

        self._validate_carousel_management_permission(
            actor=actor,
        )

        plant = await self.plant_repository.get_by_id(
            plant_id
        )

        if plant is None:
            raise NotFoundError(
                f"Plant with id '{plant_id}' was not found."
            )

        if not plant.is_active:
            raise BusinessRuleError(
                f"Cannot create a carousel for inactive "
                f"plant '{plant_id}'."
            )

        self._validate_production_limits(
            min_production=payload.min_production,
            rated_production=payload.rated_production,
            max_production=payload.max_production,
        )

        carousel = Carousel(
            plant_id=plant_id,
            name=payload.name,
            heads=payload.heads,
            rated_production=payload.rated_production,
            min_production=payload.min_production,
            max_production=payload.max_production,
            skip_zero_performance_score=(
                payload.skip_zero_performance_score
            ),
        )

        try:

            self.repository.add(
                carousel
            )

            await self.db.commit()

            await self.db.refresh(
                carousel
            )

            return carousel

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to create carousel because the "
                "carousel data violates a database constraint."
            ) from None


    # =========================================================
    # Get Carousel
    # =========================================================

    async def get_by_id(
        self,
        *,
        actor: User,
        carousel_id: int,
    ) -> Carousel:
        """
        Get a carousel by ID.

        Authentication and authorization rules can be expanded
        here later if plant-level access restrictions are added.
        """
        self._validate_carousel_read_access(
            actor=actor,
        )

        carousel = (
            await self.repository.get_by_id(
                carousel_id
            )
        )

        if carousel is None:

            raise NotFoundError(
                f"Carousel with id '{carousel_id}' "
                "was not found."
            )

        return carousel


    # =========================================================
    # Get Carousels By Plant
    # =========================================================

    async def get_by_plant_id(
        self,
        *,
        actor: User,
        plant_id: int,
    ) -> list[Carousel]:
        """
        Return all carousels belonging to a plant.
        """
        
        self._validate_carousel_read_access(
            actor=actor,
        )

        plant = (
            await self.plant_repository.get_by_id(
                plant_id
            )
        )

        if plant is None:

            raise NotFoundError(
                f"Plant with id '{plant_id}' "
                "was not found."
            )

        return (
            await self.repository.get_by_plant_id(
                plant_id
            )
        )


    # =========================================================
    # Update Carousel
    # =========================================================

    async def update(
        self,
        *,
        actor: User,
        carousel_id: int,
        payload: CarouselUpdate,
    ) -> Carousel:
        """
        Update a carousel.

        Only Admin and Super Admin users are authorized.
        """

        self._validate_carousel_management_permission(
            actor=actor,
        )

        carousel = await self.repository.get_by_id(
            carousel_id
        )

        update_data = payload.model_dump(
            exclude_unset=True,
        )

        production_values = {

            "min_production":carousel.min_production,

            "rated_production":
                carousel.rated_production,

            "max_production":
                carousel.max_production,
        }

        production_values.update(
            {
                field: update_data[field]

                for field in production_values

                if field in update_data
            }
        )

        self._validate_production_limits(
            min_production=(
                production_values[
                    "min_production"
                ]
            ),

            rated_production=(
                production_values[
                    "rated_production"
                ]
            ),

            max_production=(
                production_values[
                    "max_production"
                ]
            ),
        )

        for field, value in update_data.items():

            setattr(
                carousel,
                field,
                value,
            )

        try:

            await self.db.commit()

            await self.db.refresh(
                carousel
            )

            return carousel

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to update carousel because the "
                "carousel data violates a database constraint."
            ) from None


    # =========================================================
    # Deactivate Carousel
    # =========================================================

    async def deactivate(
        self,
        *,
        actor: User,
        carousel_id: int,
    ) -> Carousel:
        """
        Deactivate a carousel.

        Only Admin and Super Admin users are authorized.
        """
        self._validate_carousel_management_permission(
            actor=actor,
        )

        carousel = await self.repository.get_by_id(
            carousel_id
        )

        if not carousel.is_active:

            return carousel

        carousel.is_active = False

        try:

            await self.db.commit()

            await self.db.refresh(
                carousel
            )

            return carousel

        except IntegrityError:

            await self.db.rollback()

            raise ConflictError(
                "Unable to deactivate carousel."
            ) from None


    # =========================================================
    # Authorization
    # =========================================================

    @staticmethod
    def _validate_carousel_management_permission(
        *,
        actor: User,
    ) -> None:
        """
        Validate whether the actor is allowed to manage
        carousel master data.

        Only ADMIN and SUPER_ADMIN can create, update,
        or deactivate carousels.
        """

        if actor.role in (
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        ):
            return

        raise AuthorizationError(
            "You do not have permission to manage "
            "carousels."
        )

    # =========================================================
    # Internal: Carousel Read Authorization
    # =========================================================

    @staticmethod
    def _validate_carousel_read_access(
        *,
        actor: User,
    ) -> None:
        """
        Validate whether the acting user can view carousels.

        Currently all authenticated users can view carousel
        information.

        Restrict this here later if Normal Users should have
        limited plant access.
        """

        if not actor.is_active:
            raise AuthorizationError(
                "Inactive users cannot access carousel data."
            )

        return

    # =========================================================
    # Production Validation
    # =========================================================

    @staticmethod
    def _validate_production_limits(
        *,
        min_production: int,
        rated_production: int,
        max_production: int,
    ) -> None:

        if not (
            min_production
            <= rated_production
            <= max_production
        ):

            raise BusinessRuleError(
                "Production limits must satisfy: "
                "min_production <= rated_production "
                "<= max_production."
            )