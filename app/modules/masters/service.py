"""Masters used by other modules: zones, regions and plants (agent.md 5.1). P0 holds only what scopes need."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.masters.models import Plant, Region, Zone


async def existing_plants(session: AsyncSession, sap_ids: list[str]) -> set[str]:
    if not sap_ids:
        return set()
    rows = await session.execute(select(Plant.sap_id).where(Plant.sap_id.in_(sap_ids)))
    return set(rows.scalars())


async def existing_zones(session: AsyncSession, zone_codes: list[str]) -> set[str]:
    if not zone_codes:
        return set()
    rows = await session.execute(select(Zone.zone_code).where(Zone.zone_code.in_(zone_codes)))
    return set(rows.scalars())


async def create_test_master(
    session: AsyncSession, zone_code: str, region_name: str, sap_id: str, plant_name: str
) -> None:
    """Create a zone, a region and an inactive plant without connection details (test users only)."""
    if await session.get(Zone, zone_code) is None:
        session.add(Zone(zone_code=zone_code, zone_name=zone_code))
        await session.flush()
    region = (
        await session.execute(select(Region).where(Region.region_name == region_name))
    ).scalar_one_or_none()
    if region is None:
        region = Region(region_name=region_name, zone_code=zone_code)
        session.add(region)
        await session.flush()
    if await session.get(Plant, sap_id) is None:
        session.add(
            Plant(sap_id=sap_id, plant_name=plant_name, region_id=region.region_id, db_type="postgres")
        )
        await session.flush()
