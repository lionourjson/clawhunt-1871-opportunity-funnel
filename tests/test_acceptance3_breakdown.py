"""验收 3：三个拆分维度（staff | demand_type | origin）的分组之和等于总数（测试）。"""
import pytest

from tests.conftest import PERIOD

STAGES = ("posted", "reviewing", "staff_followup", "offline_docking", "closed_won")
BD = "DASH_OPP_BREAKDOWN"


def _get(client, **params):
    headers = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}
    params = {"site_id": "site-east", "period": PERIOD, **params}
    resp = client.get("/api/dash/opportunity-funnel", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _totals(data):
    return {s["stage"]: s["count"] for s in data["metrics"]["DASH_OPP_FUNNEL_STAGES"]["value"]["stages"]}


@pytest.mark.parametrize("dimension", ["staff", "demand_type", "origin"])
def test_breakdown_group_sums_equal_totals(client, seed_demo_site, dimension):
    """验收 3：每组五阶段之和 = 未分组总数；closed_lost 之和 = 3。"""
    data = _get(client, breakdown=dimension)
    payload = data["metrics"][BD]["value"]
    assert payload["dimension"] == dimension

    totals = _totals(data)
    sums = {code: 0 for code in STAGES}
    lost_sum = 0
    for group in payload["groups"]:
        counts = group["stages"]
        for code in STAGES:
            sums[code] += counts[code]
        lost_sum += counts["closed_lost"]
    assert sums == totals
    assert lost_sum == 3


def test_breakdown_staff_groups_and_manual_values(client, seed_demo_site):
    """staff 维度分组值与手工计算一致（含 unassigned 组，expected_values.md）。"""
    data = _get(client, breakdown="staff")
    groups = {g["key"]: g["stages"] for g in data["metrics"][BD]["value"]["groups"]}
    assert set(groups) == {"staff-1", "staff-2", "staff-3", "unassigned"}
    assert groups["staff-1"] == {"posted": 0, "reviewing": 0, "staff_followup": 0, "offline_docking": 1, "closed_won": 3, "closed_lost": 1}
    assert groups["staff-2"] == {"posted": 0, "reviewing": 1, "staff_followup": 0, "offline_docking": 1, "closed_won": 1, "closed_lost": 1}
    assert groups["staff-3"] == {"posted": 1, "reviewing": 0, "staff_followup": 1, "offline_docking": 0, "closed_won": 0, "closed_lost": 1}
    assert groups["unassigned"] == {"posted": 1, "reviewing": 1, "staff_followup": 0, "offline_docking": 0, "closed_won": 0, "closed_lost": 0}


def test_breakdown_demand_type_manual_values(client, seed_demo_site):
    data = _get(client, breakdown="demand_type")
    groups = {g["key"]: g["stages"] for g in data["metrics"][BD]["value"]["groups"]}
    assert set(groups) == {"supply_chain", "tech_coop", "venue", "talent"}
    assert groups["supply_chain"]["closed_won"] == 1
    assert groups["tech_coop"]["reviewing"] == 2
    assert groups["venue"]["closed_won"] == 2
    assert groups["talent"]["offline_docking"] == 1


def test_breakdown_origin_manual_values(client, seed_demo_site):
    data = _get(client, breakdown="origin")
    groups = {g["key"]: g["stages"] for g in data["metrics"][BD]["value"]["groups"]}
    assert set(groups) == {"workbench", "mini_program", "ops_import", "referral"}
    assert groups["workbench"]["closed_won"] == 2
    assert groups["mini_program"]["offline_docking"] == 1
    assert groups["ops_import"]["posted"] == 1
    assert groups["referral"]["posted"] == 1


def test_no_breakdown_param_omits_breakdown_metric(client, seed_demo_site):
    """不带 breakdown 参数：不返回 DASH_OPP_BREAKDOWN 指标。"""
    data = _get(client)
    assert "DASH_OPP_BREAKDOWN" not in data["metrics"]
    assert data["breakdown"] is None


def test_invalid_breakdown_returns_400_envelope(client, seed_demo_site):
    headers = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}
    resp = client.get(
        "/api/dash/opportunity-funnel",
        headers=headers,
        params={"site_id": "site-east", "period": PERIOD, "breakdown": "company"},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == 400
    assert "breakdown" in body["message"]
    assert body["data"] is None


def test_invalid_period_returns_400_envelope(client, seed_demo_site):
    headers = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}
    for bad in ("2026-13", "202610", "abc", "0000-01", "9999-12"):
        resp = client.get(
            "/api/dash/opportunity-funnel",
            headers=headers,
            params={"site_id": "site-east", "period": bad},
        )
        assert resp.status_code == 400, bad
        assert resp.json()["code"] == 400
