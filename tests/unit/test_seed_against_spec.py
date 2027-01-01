"""The migration seeds must equal the tables of agent.md (sections 13.4, 13.5, 13.7, 22.1)."""

from migrations.seeds.auth_seed import MENUS, PERMISSIONS, ROLE_MENUS, ROLES
from migrations.seeds.settings_seed import SETTINGS
from tests.spec import ROLE_ORDER, menu_matrix, permission_matrix, setting_defaults, setting_keys


def test_eight_roles_in_spec_order() -> None:
    assert [r[0] for r in ROLES] == ROLE_ORDER
    assert {r[0]: r[2] for r in ROLES} == {
        "super_admin": "all", "admin": "all", "hqo": "all", "zonal_operation": "zone",
        "plant_incharge": "plant", "maintenance_officer": "plant", "planning_officer": "plant", "viewer": "assigned",
    }  # fmt: skip


def test_permissions_equal_section_13_5() -> None:
    spec = permission_matrix()
    assert len(spec) == 26
    assert {code: set(roles) for code, (_, roles) in PERMISSIONS.items()} == spec


def test_plant_schema_variant_only_super_admin() -> None:
    assert PERMISSIONS["plant.schema_variant.manage"][1] == ["super_admin"]


def test_menus_equal_section_13_7() -> None:
    spec = menu_matrix()
    by_code = {m[0]: m for m in MENUS}
    seeded: dict[str, set[str]] = {}
    for role, code in ROLE_MENUS:
        seeded.setdefault(code, set()).add(role)
    admin_roles = spec["Admin (all pages except the next one)"]
    for code, menu in by_code.items():
        label = menu[2]
        if code == "admin_schema_variants":
            expected = spec["Admin: Schema Variants"]
        elif code == "admin" or code.startswith("admin_"):
            expected = admin_roles
        else:
            expected = spec[label]
        assert seeded[code] == expected, code
    plain = {m[2] for m in MENUS if not m[0].startswith("admin")}
    assert plain == {label for label in spec if not label.startswith("Admin")}


def test_only_p0_screens_are_active() -> None:
    active = {m[0] for m in MENUS if m[6]}
    assert active == {
        "my_plant_users",
        "admin",
        "admin_users",
        "admin_roles",
        "admin_settings",
        "admin_audit_log",
    }


def test_settings_keys_equal_section_22_1() -> None:
    assert [s[0] for s in SETTINGS] == setting_keys()
    assert len(setting_keys()) == len(set(setting_keys()))


def test_setting_defaults_match_the_spec_table() -> None:
    spec = setting_defaults()
    for key, value_type, default, *_ in SETTINGS:
        cell = spec[key]
        if default is None:
            assert cell.startswith("not set"), key
        elif value_type == "boolean":
            assert cell == str(default).lower(), key
        elif value_type == "string":
            assert cell == f"`{default}`", key
        elif value_type == "enum":
            assert cell == f"`{default}`", key
        else:
            assert cell == str(default), key
