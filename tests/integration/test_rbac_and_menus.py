"""Permission matrix (13.5) and menus (13.7) checked through the real API, expected values read from agent.md."""

import pytest
from httpx import AsyncClient

from tests.integration.conftest import Maker, login
from tests.spec import ROLE_ORDER, menu_matrix, permission_matrix

API = "/api/v1"
SCOPES = {
    "zonal_operation": [("zone", None, "Z1")],
    "plant_incharge": [("plant", "P1", None)],
    "maintenance_officer": [("plant", "P1", None)],
    "planning_officer": [("plant", "P1", None)],
    "viewer": [("plant", "P1", None)],
}
RANGE = "from_date=2026-01-01&to_date=2026-01-31"

# endpoint -> permissions of which at least one is needed
ENDPOINTS = {
    ("GET", f"{API}/admin/users"): {"user.manage_all", "user.manage_plant"},
    ("GET", f"{API}/admin/roles"): {"role.manage"},
    ("GET", f"{API}/admin/settings"): {"settings.manage"},
    ("GET", f"{API}/admin/audit-log?{RANGE}"): {"audit.view"},
    ("GET", f"{API}/admin/users/lookup?ads_id=nobody"): {"user.manage_plant"},
}


@pytest.mark.parametrize("role", ROLE_ORDER)
async def test_every_endpoint_is_allowed_or_refused_by_permission(
    role: str, client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("u_" + role, [role], SCOPES.get(role))
    headers = await login(client, "u_" + role)
    held = {code for code, roles in permission_matrix().items() if role in roles}
    for (method, url), needed in ENDPOINTS.items():
        response = await client.request(method, url, headers=headers)
        if held & needed:
            assert response.status_code in (200, 404), (
                role,
                url,
                response.text,
            )  # 404: lookup of a missing user
            if response.status_code == 404:
                assert "lookup" in url
        else:
            assert response.status_code == 403, (role, url)
            assert response.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.parametrize("role", ROLE_ORDER)
async def test_me_permissions_equal_section_13_5(
    role: str, client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("u_" + role, [role], SCOPES.get(role))
    me = (await client.get(f"{API}/auth/me", headers=await login(client, "u_" + role))).json()
    assert set(me["permissions"]) == {c for c, roles in permission_matrix().items() if role in roles}


async def test_endpoints_need_a_login(client: AsyncClient) -> None:
    for method, url in ENDPOINTS:
        response = await client.request(method, url)
        assert response.status_code == 401, url


@pytest.mark.parametrize("role", ROLE_ORDER)
async def test_menu_of_each_role_equals_section_13_7(
    role: str, client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("u_" + role, [role], SCOPES.get(role))
    me = (await client.get(f"{API}/auth/me", headers=await login(client, "u_" + role))).json()
    spec = menu_matrix()
    admin_row = spec["Admin (all pages except the next one)"]
    expected_labels = {
        label for label, roles in spec.items() if role in roles and not label.startswith("Admin")
    }
    got = {m["label"] for m in me["menus"] if not m["label"].startswith("Admin")}
    assert got == expected_labels
    admin_items = [m for m in me["menus"] if m["menu_code"] == "admin" or m["menu_code"].startswith("admin_")]
    assert bool(admin_items) == (role in admin_row)
    has_variants = any(m["menu_code"] == "admin_schema_variants" for m in admin_items)
    assert has_variants == (role in spec["Admin: Schema Variants"])
    # items of later phases are returned but not enabled
    enabled = {m["menu_code"] for m in me["menus"] if m["enabled"]}
    assert enabled <= {
        "my_plant_users",
        "admin",
        "admin_users",
        "admin_roles",
        "admin_settings",
        "admin_audit_log",
    }


async def test_new_permission_works_at_once_after_a_role_change(
    client: AsyncClient, make_user: Maker
) -> None:
    await make_user("root", ["super_admin"])
    await make_user("v", ["viewer"])
    viewer = await login(client, "v")
    assert (await client.get(f"{API}/admin/users", headers=viewer)).status_code == 403  # cached snapshot of v
    root = await login(client, "root")
    perms = (await client.get(f"{API}/auth/me", headers=viewer)).json()["permissions"]
    put = await client.put(
        f"{API}/admin/roles/viewer/permissions",
        headers=root,
        json={"permissions": [*perms, "user.manage_all"]},
    )
    assert put.status_code == 200
    assert (await client.get(f"{API}/admin/users", headers=viewer)).status_code == 200
