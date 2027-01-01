import psycopg
from httpx import AsyncClient

from tests.integration.conftest import DB_URL, Maker, _sync, login
from tests.spec import setting_keys

API = "/api/v1"
URL = f"{API}/admin/settings"


def rows(query: str) -> list[tuple[object, ...]]:
    assert DB_URL
    with psycopg.connect(_sync(DB_URL), autocommit=True) as conn:
        return conn.execute(query).fetchall()


async def test_list_has_every_setting_of_section_22_1(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    listed = (await client.get(URL, headers=await login(client, "root"))).json()
    assert [s["setting_key"] for s in listed] == sorted(setting_keys())
    by_key = {s["setting_key"]: s for s in listed}
    assert by_key["sync.interval_seconds"]["value"] == 60
    assert by_key["spares.high_usage_value"]["value"] is None  # not set: the feature stays off
    assert by_key["mail.sending_enabled"]["value"] is False  # off in test (agent.md 12)


async def test_change_is_validated_stored_with_history_and_audit(
    client: AsyncClient, make_user: Maker
) -> None:
    uid = await make_user("root", ["super_admin"])
    root = await login(client, "root")
    ok = await client.patch(
        URL, headers=root, json={"changes": [{"key": "sync.interval_seconds", "value": 120}]}
    )
    assert ok.status_code == 200 and ok.json()[0]["value"] == 120
    history = (await client.get(f"{URL}/sync.interval_seconds/history", headers=root)).json()
    assert [h["value"] for h in history] == [120, 60]
    assert history[0]["valid_to"] is None and history[1]["valid_to"] is not None
    assert history[0]["changed_by"] == uid
    audit = rows(
        "SELECT before_data->>'value', after_data->>'value' FROM audit_log WHERE action = 'setting.update'"
    )
    assert audit == [("60", "120")]
    same = await client.patch(
        URL, headers=root, json={"changes": [{"key": "sync.interval_seconds", "value": 120}]}
    )
    assert same.status_code == 200
    assert (
        len((await client.get(f"{URL}/sync.interval_seconds/history", headers=root)).json()) == 2
    )  # no new row


async def test_limits_types_and_atomicity(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    for key, bad in [
        ("sync.interval_seconds", 9), ("sync.interval_seconds", 3601), ("sync.interval_seconds", "60"),
        ("auth.session_hours", 25), ("tickets.attachment_max_mb", 6), ("alerts.breach_mail_frequency", "day"),
        ("mail.sending_enabled", "yes"), ("nonfunctional.mail_time", "25:00"), ("spares.high_usage_value", 0),
        ("spares.contract_warning_percents", [101]), ("spares.contract_warning_percents", []),
    ]:  # fmt: skip
        r = await client.patch(URL, headers=root, json={"changes": [{"key": key, "value": bad}]})
        assert r.status_code == 422, (key, bad)
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    for key, good in [
        ("sync.interval_seconds", 10), ("sync.interval_seconds", 3600), ("alerts.breach_mail_frequency", "hour"),
        ("nonfunctional.mail_time", "06:30"), ("spares.high_usage_value", 0.5),
        ("spares.contract_warning_percents", [70, 90]), ("mail.sending_enabled", True),
    ]:  # fmt: skip
        assert (
            await client.patch(URL, headers=root, json={"changes": [{"key": key, "value": good}]})
        ).status_code == 200, key
    # all or none
    mixed = {"changes": [{"key": "sync.batch_rows", "value": 600}, {"key": "sync.batch_rows ", "value": 1}]}
    assert (await client.patch(URL, headers=root, json=mixed)).status_code == 404
    bad_second = {
        "changes": [{"key": "sync.batch_rows", "value": 600}, {"key": "sync.overlap_rows", "value": 999999}]
    }
    assert (await client.patch(URL, headers=root, json=bad_second)).status_code == 422
    listed = {s["setting_key"]: s["value"] for s in (await client.get(URL, headers=root)).json()}
    assert listed["sync.batch_rows"] == 500
    twice = {"changes": [{"key": "sync.batch_rows", "value": 600}, {"key": "sync.batch_rows", "value": 700}]}
    assert (await client.patch(URL, headers=root, json=twice)).status_code == 422


async def test_unset_only_where_the_spec_says_not_set(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    assert (
        await client.patch(
            URL, headers=root, json={"changes": [{"key": "sync.interval_seconds", "value": None}]}
        )
    ).status_code == 422
    await client.patch(URL, headers=root, json={"changes": [{"key": "retention.audit_years", "value": 3}]})
    back = await client.patch(
        URL, headers=root, json={"changes": [{"key": "retention.audit_years", "value": None}]}
    )
    assert back.status_code == 200 and back.json()[0]["value"] is None


async def test_editable_by_roles(client: AsyncClient, make_user: Maker, masters: None) -> None:
    await make_user("root", ["super_admin"])
    await make_user("po", ["planning_officer"], [("plant", "P1", None)])
    root, po = await login(client, "root"), await login(client, "po")
    assert (await client.get(URL, headers=po)).status_code == 403
    grant = {
        "changes": [
            {
                "key": "scales.under_performing_rows",
                "editable_by_roles": ["super_admin", "admin", "planning_officer"],
            }
        ]
    }
    assert (await client.patch(URL, headers=root, json=grant)).status_code == 200
    po = await login(client, "po")
    listed = (await client.get(URL, headers=po)).json()
    assert [s["setting_key"] for s in listed] == ["scales.under_performing_rows"]
    assert (
        await client.patch(
            URL, headers=po, json={"changes": [{"key": "scales.under_performing_rows", "value": 12}]}
        )
    ).status_code == 200
    assert (
        await client.patch(URL, headers=po, json={"changes": [{"key": "scales.inaccurate_rows", "value": 6}]})
    ).status_code == 403
    own_list = {
        "changes": [{"key": "scales.under_performing_rows", "editable_by_roles": ["planning_officer"]}]
    }
    assert (
        await client.patch(URL, headers=po, json=own_list)
    ).status_code == 403  # only settings.manage changes who edits
    assert (await client.get(f"{URL}/scales.inaccurate_rows/history", headers=po)).status_code == 403
    unknown = {"changes": [{"key": "scales.under_performing_rows", "editable_by_roles": ["nobody"]}]}
    assert (await client.patch(URL, headers=root, json=unknown)).status_code == 422
    assert (
        await client.patch(URL, headers=root, json={"changes": [{"key": "no.such.key", "value": 1}]})
    ).status_code == 404


async def test_audit_log_filters_range_and_secret_scrub(client: AsyncClient, make_user: Maker) -> None:
    await make_user("root", ["super_admin"])
    root = await login(client, "root")
    url = f"{API}/admin/audit-log"
    first = await client.get(f"{url}?from_date=2026-01-01&to_date=2026-12-31", headers=root)
    assert first.status_code == 200 and first.json()["total"] >= 1
    assert (await client.get(f"{url}?from_date=2026-01-01&to_date=2027-12-31", headers=root)).json()["error"][
        "code"
    ] == "DATE_RANGE_TOO_LARGE"
    assert (
        await client.get(f"{url}?from_date=2026-02-01&to_date=2026-01-01", headers=root)
    ).status_code == 422
    assert (
        await client.get(f"{url}?to_date=2026-01-01", headers=root)
    ).status_code == 422  # the range is mandatory
    nothing = await client.get(
        f"{url}?from_date=2026-01-01&to_date=2026-12-31&entity_type=plant", headers=root
    )
    assert nothing.json()["items"] == [] and nothing.json()["total"] == 0
    paged = await client.get(
        f"{url}?from_date=2026-01-01&to_date=2026-12-31&page=1&page_size=1", headers=root
    )
    assert len(paged.json()["items"]) == 1 and paged.json()["page_size"] == 1


def test_scrub_hides_secret_keys() -> None:
    from app.modules.audit.service import scrub

    assert scrub({"password_hash": "x", "token": "y", "ads_id": "a", "client_secret": "z"}) == {
        "password_hash": "<hidden>", "token": "<hidden>", "ads_id": "a", "client_secret": "<hidden>",
    }  # fmt: skip
    assert scrub(None) is None
