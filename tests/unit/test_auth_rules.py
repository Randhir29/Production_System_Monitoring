"""Rules of agent.md 13.6, one allowed and one refused case each."""

from app.modules.auth import rules

OWN = {"P1", "P2"}


def test_rule1_only_super_admin_touches_super_admin() -> None:
    assert rules.rule1_super_admin_only(False, rules.touches_super_admin(["viewer"])) is None
    assert rules.rule1_super_admin_only(False, rules.touches_super_admin(["super_admin"])) is not None
    assert (
        rules.rule1_super_admin_only(False, rules.touches_super_admin(["viewer"], ["super_admin"]))
        is not None
    )
    assert rules.rule1_super_admin_only(True, rules.touches_super_admin(["super_admin"])) is None


def test_rule2_last_super_admin() -> None:
    assert rules.rule2_last_super_admin(True, True, 0) is not None
    assert rules.rule2_last_super_admin(True, True, 1) is None
    assert rules.rule2_last_super_admin(True, False, 0) is None
    assert rules.rule2_last_super_admin(False, True, 0) is None


def test_rule3_not_self() -> None:
    assert rules.rule3_not_self(5, 5) is not None
    assert rules.rule3_not_self(5, 6) is None


def test_rule4_plant_incharge_scope_and_roles() -> None:
    ok = rules.rule4_plant_incharge_may_manage
    assert ok(["viewer"], ["P1"], False, OWN) is None
    assert ok(["maintenance_officer", "planning_officer"], ["P1", "P2"], False, OWN) is None
    assert ok([], [], False, OWN) is None  # a user without role or scope can be added (rule 5)
    assert ok(["plant_incharge"], ["P1"], False, OWN) is not None
    assert ok(["viewer", "admin"], ["P1"], False, OWN) is not None  # every role must qualify
    assert ok(["viewer"], ["P1", "P9"], False, OWN) is not None  # every scope must be own
    assert ok(["viewer"], ["P1"], True, OWN) is not None  # zone scope is never own


def test_rule6_scope_type_matches_roles() -> None:
    check = rules.rule6_scope_matches_roles
    assert check(["zonal_operation"], 0, 2) is None
    assert check(["plant_incharge"], 1, 0) is None
    assert check(["viewer"], 1, 1) is None
    assert check(["plant_incharge"], 0, 1) is not None
    assert check(["zonal_operation"], 1, 0) is not None
    assert check(["admin"], 1, 0) is not None


def test_rule11_protected_permissions() -> None:
    check = rules.rule11_protected_permissions
    assert check("super_admin", ["plant.schema_variant.manage"]) is None
    assert check("admin", ["plant.schema_variant.manage"]) is not None
    assert check("viewer", ["analytics.view", "role.assign_super_admin"]) is not None
    assert check("admin", ["role.manage"]) is None
