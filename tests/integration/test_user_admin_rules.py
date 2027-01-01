"""Rules of agent.md 13.6 through the API, each with an allowed and a refused case."""

import psycopg
from httpx import AsyncClient

from tests.integration.conftest import DB_URL, PASSWORD, Maker, _sync, login

API = "/api/v1"
LONG = "a-long-password-1"


def body(ads: str, roles: list[str], scopes: list[dict[str, str]] | None = None) -> dict[str, object]:
    return {"ads_id": ads, "password": LONG, "roles": roles, "scopes": scopes or []}


async def test_rule1_only_super_admin_touches_super_admin(client: AsyncClient, make_user: Maker) -> None:
    sa = await make_user("root", ["super_admin"])
    await make_user("adm", ["admin"])
    admin = await login(client, "adm")
    assert (
        await client.post(f"{API}/admin/users", headers=admin, json=body("new_sa", ["super_admin"]))
    ).status_code == 403
    assert (
        await client.patch(f"{API}/admin/users/{sa}", headers=admin, json={"full_name": "x"})
    ).status_code == 403
    assert (
        await client.put(f"{API}/admin/users/{sa}/roles", headers=admin, json={"roles": ["viewer"]})
    ).status_code == 403
    assert (
        await client.post(
            f"{API}/admin/users/{sa}/reset-password", headers=admin, json={"new_password": LONG}
        )
    ).status_code == 403
    assert (await client.delete(f"{API}/admin/users/{sa}", headers=admin)).status_code == 403
    assert (
        await client.put(
            f"{API}/admin/roles/super_admin/permissions", headers=admin, json={"permissions": []}
        )
    ).status_code == 403
    root = await login(client, "root")
    ok = await client.post(f"{API}/admin/users", headers=root, json=body("second_sa", ["super_admin"]))
    assert ok.status_code == 201 and ok.json()["roles"] == ["super_admin"]


async def test_rule2_last_super_admin_cannot_be_disabled_or_deleted(
    client: AsyncClient, make_user: Maker
) -> None:
    only = await make_user("root", ["super_admin"])
    root = await login(client, "root")
    assert (
        await client.patch(f"{API}/admin/users/{only}", headers=root, json={"is_active": False})
    ).status_code == 403
    assert (await client.delete(f"{API}/admin/users/{only}", headers=root)).status_code == 403
    second = await make_user("root2", ["super_admin"])
    assert (
        await client.patch(f"{API}/admin/users/{second}", headers=root, json={"is_active": False})
    ).status_code == 200
    assert (await client.delete(f"{API}/admin/users/{second}", headers=root)).status_code == 204
    assert (
        await client.delete(f"{API}/admin/users/{only}", headers=root)
    ).status_code == 403  # last one again


async def test_rule2_removing_the_role_from_the_last_super_admin(
    client: AsyncClient, make_user: Maker
) -> None:
    first = await make_user("root", ["super_admin"])
    second = await make_user("root2", ["super_admin"])
    r2 = await login(client, "root2")
    assert (
        await client.put(f"{API}/admin/users/{first}/roles", headers=r2, json={"roles": ["admin"]})
    ).status_code == 200
    # root2 is now the last Super Admin; nobody else may change it, and it may not change itself (rule 3)
    assert (
        await client.put(f"{API}/admin/users/{second}/roles", headers=r2, json={"roles": ["admin"]})
    ).status_code == 403


async def test_rule3_nobody_changes_own_roles_or_scopes(
    client: AsyncClient, make_user: Maker, masters: None
) -> None:
    sa = await make_user("root", ["super_admin"])
    root = await login(client, "root")
    assert (
        await client.put(
            f"{API}/admin/users/{sa}/roles", headers=root, json={"roles": ["super_admin", "viewer"]}
        )
    ).status_code == 403
    assert (
        await client.put(f"{API}/admin/users/{sa}/scopes", headers=root, json={"scopes": []})
    ).status_code == 403


async def test_rule4_plant_incharge_manages_only_own_plant_and_three_roles(
    client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("pi", ["plant_incharge"], [("plant", "P1", None)])
    own = await make_user("own_mo", ["maintenance_officer"], [("plant", "P1", None)])
    other = await make_user("other_v", ["viewer"], [("plant", "P2", None)])
    mixed = await make_user("mixed", ["viewer"], [("plant", "P1", None), ("plant", "P2", None)])
    zoned = await make_user("zoned", ["zonal_operation"], [("zone", None, "Z1")])
    colleague = await make_user("colleague_pi", ["plant_incharge"], [("plant", "P1", None)])
    pi = await login(client, "pi")
    listed = {u["ads_id"] for u in (await client.get(f"{API}/admin/users", headers=pi)).json()["items"]}
    assert listed == {"own_mo"}  # rule 8: filtered in SQL, so others are not even listed
    assert (await client.get(f"{API}/admin/users/{own}", headers=pi)).status_code == 200
    for hidden in (other, mixed, zoned, colleague):
        assert (await client.get(f"{API}/admin/users/{hidden}", headers=pi)).status_code == 404
        assert (
            await client.patch(f"{API}/admin/users/{hidden}", headers=pi, json={"full_name": "x"})
        ).status_code == 404
    assert (
        await client.put(f"{API}/admin/users/{own}/roles", headers=pi, json={"roles": ["planning_officer"]})
    ).status_code == 200
    for bad_role in ("plant_incharge", "admin", "hqo", "zonal_operation", "super_admin"):
        r = await client.put(f"{API}/admin/users/{own}/roles", headers=pi, json={"roles": [bad_role]})
        assert r.status_code == 403, bad_role
    assert (
        await client.put(
            f"{API}/admin/users/{own}/scopes",
            headers=pi,
            json={"scopes": [{"scope_type": "plant", "sap_id": "P2"}]},
        )
    ).status_code == 403
    assert (
        await client.put(
            f"{API}/admin/users/{own}/scopes",
            headers=pi,
            json={"scopes": [{"scope_type": "zone", "zone_code": "Z1"}]},
        )
    ).status_code == 403


async def test_rule5_new_user_of_plant_incharge_gets_the_plant_and_lookup_is_exact(
    client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("pi", ["plant_incharge"], [("plant", "P1", None)])
    await make_user("free_viewer", ["viewer"])  # no scope yet
    await make_user("elsewhere", ["viewer"], [("plant", "P2", None)])
    pi = await login(client, "pi")
    created = await client.post(f"{API}/admin/users", headers=pi, json=body("fresh", ["planning_officer"]))
    assert created.status_code == 201
    assert created.json()["scopes"] == [{"scope_type": "plant", "sap_id": "P1", "zone_code": None}]
    assert (await client.post(f"{API}/admin/users", headers=pi, json=body("d", []))).json()["roles"] == [
        "viewer"
    ]
    hit = await client.get(f"{API}/admin/users/lookup", headers=pi, params={"ads_id": "free_viewer"})
    assert hit.status_code == 200 and hit.json()["has_scope"] is False
    assert (
        await client.get(f"{API}/admin/users/lookup", headers=pi, params={"ads_id": "free_vi"})
    ).status_code == 404  # exact only
    assert (
        await client.get(f"{API}/admin/users/lookup", headers=pi, params={"ads_id": "elsewhere"})
    ).status_code == 404
    add = await client.put(
        f"{API}/admin/users/{hit.json()['user_id']}/scopes",
        headers=pi,
        json={"scopes": [{"scope_type": "plant", "sap_id": "P1"}]},
    )
    assert add.status_code == 200 and add.json()["scopes"][0]["sap_id"] == "P1"


async def test_plant_incharge_with_two_plants_must_name_the_plant(
    client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("pi2", ["plant_incharge"], [("plant", "P1", None), ("plant", "P2", None)])
    pi = await login(client, "pi2")
    assert (
        await client.post(f"{API}/admin/users", headers=pi, json=body("x", ["viewer"]))
    ).status_code == 422
    ok = await client.post(
        f"{API}/admin/users",
        headers=pi,
        json=body("x", ["viewer"], [{"scope_type": "plant", "sap_id": "P2"}]),
    )
    assert ok.status_code == 201


async def test_rule6_scope_type_goes_with_role(client: AsyncClient, make_user: Maker, masters: None) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    plant, zone = {"scope_type": "plant", "sap_id": "P1"}, {"scope_type": "zone", "zone_code": "Z1"}
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("a", ["zonal_operation"], [zone]))
    ).status_code == 201
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("b", ["plant_incharge"], [plant]))
    ).status_code == 201
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("c", ["viewer"], [plant, zone]))
    ).status_code == 201
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("d", ["plant_incharge"], [zone]))
    ).status_code == 422
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("e", ["zonal_operation"], [plant]))
    ).status_code == 422
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("f", ["hqo"], [plant]))
    ).status_code == 422
    unknown = await client.post(
        f"{API}/admin/users",
        headers=root,
        json=body("g", ["viewer"], [{"scope_type": "plant", "sap_id": "NOPE"}]),
    )
    assert unknown.status_code == 422


async def test_rule10_every_change_is_audited_with_old_and_new_value(
    client: AsyncClient, make_user: Maker, masters: None
) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    created = (
        await client.post(
            f"{API}/admin/users",
            headers=root,
            json=body("t", ["viewer"], [{"scope_type": "plant", "sap_id": "P1"}]),
        )
    ).json()
    uid = created["user_id"]
    await client.put(f"{API}/admin/users/{uid}/roles", headers=root, json={"roles": ["planning_officer"]})
    await client.put(
        f"{API}/admin/users/{uid}/scopes",
        headers=root,
        json={"scopes": [{"scope_type": "plant", "sap_id": "P2"}]},
    )
    await client.post(
        f"{API}/admin/users/{uid}/reset-password", headers=root, json={"new_password": "another-long-pass"}
    )
    await client.delete(f"{API}/admin/users/{uid}", headers=root)
    response = await client.get(
        f"{API}/admin/audit-log?from_date=2026-01-01&to_date=2026-12-31&entity_type=user&entity_id={uid}",
        headers=root,
    )
    assert response.status_code == 200, response.text
    audit = response.json()
    actions = [e["action"] for e in reversed(audit["items"])]
    assert actions == [
        "user.create",
        "user.role.assign",
        "user.scope.assign",
        "user.password.reset",
        "user.delete",
    ]
    role_change = next(e for e in audit["items"] if e["action"] == "user.role.assign")
    assert role_change["before_data"]["roles"] == ["viewer"] and role_change["after_data"]["roles"] == [
        "planning_officer"
    ]
    scope_change = next(e for e in audit["items"] if e["action"] == "user.scope.assign")
    assert scope_change["before_data"]["scopes"] == [{"sap_id": "P1", "zone_code": None}]
    assert scope_change["after_data"]["scopes"] == [{"sap_id": "P2", "zone_code": None}]
    assert "password" not in str(audit).lower().replace(
        "user.password", ""
    )  # no password, no hash in the trail
    assert "argon2" not in str(audit)


async def test_rule11_protected_permissions(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    perms = (await client.get(f"{API}/admin/roles", headers=root)).json()
    admin_perms = next(r for r in perms if r["role_code"] == "admin")["permissions"]
    for code in ("plant.schema_variant.manage", "role.assign_super_admin"):
        r = await client.put(
            f"{API}/admin/roles/admin/permissions", headers=root, json={"permissions": [*admin_perms, code]}
        )
        assert r.status_code == 403, code
    assert (
        await client.put(
            f"{API}/admin/roles/admin/permissions", headers=root, json={"permissions": admin_perms}
        )
    ).status_code == 200
    # the database refuses it too, even for a direct write
    assert DB_URL
    with psycopg.connect(_sync(DB_URL), autocommit=True) as conn:
        try:
            conn.execute("INSERT INTO role_permissions VALUES ('viewer', 'plant.schema_variant.manage')")
        except psycopg.errors.RaiseException as exc:
            assert "super_admin only" in str(exc)
        else:
            raise AssertionError("trigger did not fire")


async def test_audit_log_is_append_only_in_the_database(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    assert DB_URL
    with psycopg.connect(_sync(DB_URL), autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] >= 1  # type: ignore[index]
        for statement in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"):
            try:
                conn.execute(statement)
            except psycopg.errors.RaiseException as exc:
                assert "append-only" in str(exc)
            else:
                raise AssertionError(statement)


async def test_local_user_validations(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("Dup", ["viewer"]))
    ).status_code == 201
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("dup", ["viewer"]))
    ).status_code == 409  # lower-cased
    assert (
        await client.post(f"{API}/admin/users", headers=root, json={"ads_id": "nopw", "roles": ["viewer"]})
    ).status_code == 422
    short = await client.post(
        f"{API}/admin/users", headers=root, json={**body("sh", ["viewer"]), "password": "short"}
    )
    assert short.status_code == 422
    assert (
        await client.post(f"{API}/admin/users", headers=root, json=body("bad", ["no_such_role"]))
    ).status_code == 422
    new_pw = await client.post(f"{API}/auth/login", json={"ads_id": "dup", "password": LONG})
    assert new_pw.status_code == 200
    assert PASSWORD != LONG
