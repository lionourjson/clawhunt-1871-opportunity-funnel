"""验收 1：虚构数据集上五个阶段的数量与转化率与手工计算一致（测试）。

手工计算表：tests/expected_values.md。
"""
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.opportunity import OpportunityStageEvent
from tests.conftest import PERIOD, _mk_opportunity

FUNNEL = "DASH_OPP_FUNNEL_STAGES"
CONV = "DASH_OPP_FUNNEL_CONVERSION"
STAY = "DASH_OPP_STAGE_AVG_STAY"
MEDIAN = "DASH_OPP_RESPONSE_TIME_MEDIAN"
LOST = "DASH_OPP_LOST_REASONS"
RATE = "DASH_MATCH_ACCEPTANCE_RATE"
CLOSED = "DASH_OPP_CLOSED_WON"


def _get_metrics(client, seed_demo_site, **params):
    headers = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}
    params = {"site_id": "site-east", "period": PERIOD, **params}
    resp = client.get("/api/dash/opportunity-funnel", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == 0
    return body["data"]["metrics"]


def test_funnel_stage_counts_match_manual(client, seed_demo_site):
    """验收 1（快照部分）：五阶段数量与手工计算一致。"""
    metrics = _get_metrics(client, seed_demo_site)
    stages = {s["stage"]: s["count"] for s in metrics[FUNNEL]["value"]["stages"]}
    assert stages == {
        "posted": 2,
        "reviewing": 2,
        "staff_followup": 1,
        "offline_docking": 2,
        "closed_won": 4,
    }


def test_conversion_rates_match_manual(client, seed_demo_site):
    """验收 1（转化率部分）：相邻阶段转化率与手工计算一致。"""
    metrics = _get_metrics(client, seed_demo_site)
    rates = metrics[CONV]["value"]["conversion_rates"]
    assert rates == [
        {"from": "posted", "to": "reviewing", "rate": 0.8182},
        {"from": "reviewing", "to": "staff_followup", "rate": 0.7778},
        {"from": "staff_followup", "to": "offline_docking", "rate": 1.0},
        {"from": "offline_docking", "to": "closed_won", "rate": 0.4286},
    ]


def test_stage_avg_stay_match_manual(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    stays = {s["stage"]: s for s in metrics[STAY]["value"]["stages"]}
    assert stays["posted"]["avg_stay_seconds"] == 96000
    assert stays["posted"]["completed_events"] == 9
    assert stays["reviewing"]["avg_stay_seconds"] == 259200
    assert stays["reviewing"]["completed_events"] == 7
    assert stays["staff_followup"]["avg_stay_seconds"] == 752914
    assert stays["staff_followup"]["completed_events"] == 7
    assert stays["offline_docking"]["avg_stay_seconds"] == 547200
    assert stays["offline_docking"]["completed_events"] == 6
    # 终止阶段无离开事件
    assert stays["closed_won"]["avg_stay_seconds"] is None
    assert stays["closed_won"]["completed_events"] == 0


def test_response_time_median_match_manual(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    assert metrics[MEDIAN]["value"]["median_response_seconds"] == 86400
    assert metrics[MEDIAN]["value"]["sample_size"] == 9


def test_acceptance_rate_match_manual(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    assert metrics[RATE]["value"] == {
        "accepted": 5,
        "rejected": 3,
        "responded": 8,
        "rate": 0.625,
    }


def test_lost_reasons_match_manual(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    assert metrics[LOST]["value"]["reasons"] == [
        {"reason": "budget", "count": 1},
        {"reason": "no_match", "count": 1},
        {"reason": "price", "count": 1},
    ]
    assert metrics[LOST]["value"]["lost_total"] == 3


def test_closed_won_snapshot_separate_metric(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    assert metrics[CLOSED]["value"]["closed_won"] == 4


def test_trend_posted_12w_match_manual(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    weeks = metrics["DASH_OPP_TREND_POSTED_12W"]["value"]["weeks"]
    assert [w["week_start"] for w in weeks] == [
        "2026-08-10", "2026-08-17", "2026-08-24", "2026-08-31", "2026-09-07", "2026-09-14",
        "2026-09-21", "2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26",
    ]
    assert [w["posted"] for w in weeks] == [1, 0, 0, 1, 0, 1, 0, 1, 3, 3, 2, 2]


def test_trend_closed_won_12w_match_manual(client, seed_demo_site):
    metrics = _get_metrics(client, seed_demo_site)
    weeks = metrics["DASH_OPP_TREND_CLOSED_WON_12W"]["value"]["weeks"]
    assert [w["week_start"] for w in weeks] == [
        "2026-08-10", "2026-08-17", "2026-08-24", "2026-08-31", "2026-09-07", "2026-09-14",
        "2026-09-21", "2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26",
    ]
    assert [w["closed_won"] for w in weeks] == [0, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 2]


def test_soft_deleted_and_future_opportunities_excluded(client, seed_demo_site):
    """排除项：软删除商机（o15）与期外商机（o16）都不计入任何口径。"""
    metrics = _get_metrics(client, seed_demo_site)
    stages = {s["stage"]: s["count"] for s in metrics[FUNNEL]["value"]["stages"]}
    # o15 在 reviewing、o16 在 posted：若未被排除，reviewing 会是 3、posted 会是 3
    assert stages["posted"] == 2
    assert stages["reviewing"] == 2
    assert metrics[MEDIAN]["value"]["sample_size"] == 9  # o15/o16 的响应不算
    assert metrics[RATE]["value"]["responded"] == 8  # o15 的 accepted 匹配不算


def test_default_period_uses_latest_posted_month(client, seed_demo_site):
    """period 缺省：取数据集最近业务月份（o16 的 11-03 → 2026-11）。

    快照语义：终态商机（成交/丢单）在 2026-11-30 仍处于终态，未完结的商机仍在原阶段。
    """
    headers = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}
    resp = client.get("/api/dash/opportunity-funnel", headers=headers, params={"site_id": "site-east"})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["period"] == "2026-11"
    stages = {s["stage"]: s["count"] for s in data["metrics"][FUNNEL]["value"]["stages"]}
    # posted: o10, o13, o16（11-03 发布）；closed_won: o1,o2,o3,o14 仍处终态
    assert stages == {
        "posted": 3,
        "reviewing": 2,
        "staff_followup": 1,
        "offline_docking": 2,
        "closed_won": 4,
    }


def test_month_end_fractional_second_is_included_and_next_month_start_excluded(client, test_tx, seed_demo_site):
    """The exclusive next-month bound includes the month's final fractional second only."""
    from app.models.opportunity import OpportunityStageEvent
    from app.dash.service import period_bounds

    start, end_exclusive = period_bounds(PERIOD)
    assert start == datetime(2026, 10, 1, tzinfo=timezone.utc)
    assert end_exclusive == datetime(2026, 11, 1, tzinfo=timezone.utc)

    last_instant = datetime(2026, 10, 31, 23, 59, 59, 500000, tzinfo=timezone.utc)
    boundary = datetime(2026, 11, 1, 0, 0, 0, tzinfo=timezone.utc)
    in_month = _mk_opportunity(
        test_tx, "虚构边界企业甲", "DMD-2026-9001", "venue", "workbench", "staff-1",
        chain=[("posted", "2026-10-31T23:59:59", None)], first_response=None,
    )
    next_month = _mk_opportunity(
        test_tx, "虚构边界企业乙", "DMD-2026-9002", "venue", "workbench", "staff-1",
        chain=[("posted", "2026-11-01T00:00:00", None)], first_response=None,
    )
    in_month.posted_at = last_instant
    in_month.first_response_at = last_instant
    next_month.posted_at = boundary
    next_month.first_response_at = boundary
    test_tx.flush()
    for opportunity, timestamp in ((in_month, last_instant), (next_month, boundary)):
        event = test_tx.query(OpportunityStageEvent).filter_by(opportunity_id=opportunity.id).one()
        event.entered_at = timestamp
    test_tx.flush()

    metrics = _get_metrics(client, seed_demo_site)
    stages = {s["stage"]: s["count"] for s in metrics[FUNNEL]["value"]["stages"]}
    assert stages["posted"] == 3  # 两条种子记录 + 月末小数秒记录；次月边界记录不计
    assert metrics[CONV]["value"]["conversion_rates"][0]["rate"] == 0.75  # 9 / (11 + 月末事件)
    assert metrics[MEDIAN]["value"]["sample_size"] == 10  # 月末响应计入，次月边界响应排除


def test_empty_period_returns_zero_stage_counts(client, seed_demo_site):
    """无任何数据的月份：五阶段全 0，rate/中位数/停留为 null（边界）。"""
    metrics = _get_metrics(client, seed_demo_site, period="2025-01")
    stages = {s["stage"]: s["count"] for s in metrics[FUNNEL]["value"]["stages"]}
    assert stages == {"posted": 0, "reviewing": 0, "staff_followup": 0, "offline_docking": 0, "closed_won": 0}
    assert metrics[MEDIAN]["value"]["median_response_seconds"] is None
    assert metrics[RATE]["value"]["rate"] is None
    rates = metrics[CONV]["value"]["conversion_rates"]
    assert all(r["rate"] is None for r in rates)
    assert metrics[LOST]["value"]["lost_total"] == 0


def test_stage_event_rejects_missing_opportunity(test_tx):
    """阶段事件引用不存在的商机时由数据库外键拒绝。"""
    event = OpportunityStageEvent(
        org_id="org-demo",
        site_id="site-east",
        opportunity_id=uuid.uuid4(),
        stage="posted",
        entered_at=datetime(2026, 10, 1, tzinfo=timezone.utc),
    )
    with pytest.raises(IntegrityError):
        with test_tx.begin_nested():
            test_tx.add(event)
            test_tx.flush()
