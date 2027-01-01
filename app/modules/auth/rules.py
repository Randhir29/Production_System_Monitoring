"""Rules that protect the permission matrix (agent.md 13.6). Pure functions: no database, no web code.

Each check returns None when allowed, or the text of the violation.
"""

from collections.abc import Iterable

SUPER_ADMIN = "super_admin"
PLANT_INCHARGE = "plant_incharge"
PLANT_INCHARGE_MAY_MANAGE = frozenset({"maintenance_officer", "planning_officer", "viewer"})
SUPER_ADMIN_ONLY_PERMISSIONS = frozenset({"plant.schema_variant.manage", "role.assign_super_admin"})
ZONE_ROLES = frozenset({"zonal_operation", "viewer"})
PLANT_ROLES = frozenset({"plant_incharge", "maintenance_officer", "planning_officer", "viewer"})


def touches_super_admin(current_roles: Iterable[str], new_roles: Iterable[str] | None = None) -> bool:
    return SUPER_ADMIN in set(current_roles) or SUPER_ADMIN in set(new_roles or ())


def rule1_super_admin_only(actor_may_assign_super_admin: bool, touches: bool) -> str | None:
    """Rule 1: only Super Admin may assign, remove, edit, disable, delete or reset a Super Admin."""
    if touches and not actor_may_assign_super_admin:
        return "Only a Super Admin may change a Super Admin"
    return None


def rule2_last_super_admin(
    target_is_active_super_admin: bool, ends_it: bool, other_active_count: int
) -> str | None:
    """Rule 2: the last active Super Admin cannot be removed, disabled or deleted."""
    if target_is_active_super_admin and ends_it and other_active_count == 0:
        return "The last active Super Admin cannot be removed, disabled or deleted"
    return None


def rule3_not_self(actor_id: int, target_id: int) -> str | None:
    """Rule 3: nobody changes their own roles or scopes."""
    if actor_id == target_id:
        return "You cannot change your own roles or scopes"
    return None


def rule4_plant_incharge_may_manage(
    target_roles: Iterable[str],
    target_plant_scopes: Iterable[str],
    target_has_zone_scope: bool,
    incharge_plants: set[str],
) -> str | None:
    """Rule 4: every role is Maintenance Officer, Planning Officer or Viewer; every scope is an own plant."""
    if not set(target_roles) <= PLANT_INCHARGE_MAY_MANAGE:
        return "A Plant Incharge may manage only Maintenance Officer, Planning Officer and Viewer users"
    if target_has_zone_scope or not set(target_plant_scopes) <= incharge_plants:
        return "A Plant Incharge may manage only users of the own plant"
    return None


def rule6_scope_matches_roles(roles: Iterable[str], plant_scopes: int, zone_scopes: int) -> str | None:
    """Rule 6: zone scopes go with Zonal Operation or Viewer; plant scopes with plant roles or Viewer."""
    held = set(roles)
    if zone_scopes and not held & ZONE_ROLES:
        return "A zone scope needs the role Zonal Operation or Viewer"
    if plant_scopes and not held & PLANT_ROLES:
        return "A plant scope needs a plant role or Viewer"
    return None


def rule11_protected_permissions(role_code: str, permissions: Iterable[str]) -> str | None:
    """Rule 11: Super-Admin-only permissions cannot be given to another role."""
    bad = SUPER_ADMIN_ONLY_PERMISSIONS & set(permissions)
    if role_code != SUPER_ADMIN and bad:
        return "Permission " + ", ".join(sorted(bad)) + " belongs to Super Admin only"
    return None
