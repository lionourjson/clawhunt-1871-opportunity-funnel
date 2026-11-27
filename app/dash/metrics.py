"""指标计算实现：口径库 app/dash/calibers.py 里每个编码的计算函数。

全部函数签名统一为 fn(db, org_id, site_id, period_start, period_end_exclusive, **kwargs)，
在 app/dash/registry.py 注册。所有查询都带 org/site 过滤 + 软删除过滤。
"""
import statistics
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.dash.calibers import LOST_REASONS, STAGE_CODES, STAGE_NAMES, WEEKS_IN_TREND
from app.models.opportunity import MatchRecord, Opportunity, OpportunityStageEvent
from app.models.base import soft_delete_filter


def _opp_filters(org_id: str, site_id: str):
    return (
        Opportunity.org_id == org_id,
        Opportunity.site_id == site_id,
        soft_delete_filter(Opportunity),
    )


def _stage_snapshot_counts(db: Session, org_id: str, site_id: str, period_start: datetime, period_end_exclusive: datetime) -> dict[str, int]:
    """月末快照：每个商机在 period_end_exclusive 前所处的阶段（事件 entered_at < bound 且
    (left_at 为空或 left_at >= bound)），按阶段计数。五阶段全部返回（无数据计 0）。
    """
    rows = db.execute(
        select(OpportunityStageEvent.stage, func.count())
        .join(Opportunity, Opportunity.id == OpportunityStageEvent.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.entered_at < period_end_exclusive,
            (OpportunityStageEvent.left_at.is_(None)) | (OpportunityStageEvent.left_at >= period_end_exclusive),
            Opportunity.posted_at < period_end_exclusive,
        )
        .group_by(OpportunityStageEvent.stage)
    ).all()
    counts = {code: 0 for code in STAGE_CODES}
    for stage, n in rows:
        if stage in counts:
            counts[stage] = n
    return counts


def funnel_stages(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    counts = _stage_snapshot_counts(db, org_id, site_id, period_start, period_end_exclusive)
    return {
        "stages": [
            {"stage": code, "name": STAGE_NAMES[code], "count": counts[code]}
            for code in STAGE_CODES
        ]
    }


def _entered_counts(db, org_id, site_id, period_start, period_end_exclusive) -> dict[str, int]:
    """期内进入各阶段的事件数（含 closed_lost）。排除软删除商机的事件。"""
    rows = db.execute(
        select(OpportunityStageEvent.stage, func.count())
        .join(Opportunity, Opportunity.id == OpportunityStageEvent.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.entered_at >= period_start,
            OpportunityStageEvent.entered_at < period_end_exclusive,
        )
        .group_by(OpportunityStageEvent.stage)
    ).all()
    return {stage: n for stage, n in rows}


def funnel_conversion(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    entered = _entered_counts(db, org_id, site_id, period_start, period_end_exclusive)
    rates = []
    for i in range(len(STAGE_CODES) - 1):
        frm, to = STAGE_CODES[i], STAGE_CODES[i + 1]
        denom = entered.get(frm, 0)
        num = entered.get(to, 0)
        if denom == 0:
            rate = None
        else:
            rate = float(Decimal(num) / Decimal(denom))
            rate = float(round(rate, 4))
        rates.append({"from": frm, "to": to, "rate": rate})
    return {"conversion_rates": rates}


def stage_avg_stay(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    """各阶段平均停留时长：期内离开的停留事件（left_at 在期内）的平均时长，秒取整。"""
    expr = func.avg(
        func.extract("epoch", OpportunityStageEvent.left_at - OpportunityStageEvent.entered_at)
    )
    cnt = func.count()
    rows = db.execute(
        select(OpportunityStageEvent.stage, expr, cnt)
        .join(Opportunity, Opportunity.id == OpportunityStageEvent.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.left_at.isnot(None),
            OpportunityStageEvent.left_at >= period_start,
            OpportunityStageEvent.left_at < period_end_exclusive,
        )
        .group_by(OpportunityStageEvent.stage)
    ).all()
    by_stage = {stage: (avg_seconds, n) for stage, avg_seconds, n in rows}
    stages = []
    for code in STAGE_CODES:
        avg_seconds, n = by_stage.get(code, (None, 0))
        stages.append(
            {
                "stage": code,
                "avg_stay_seconds": int(round(avg_seconds)) if avg_seconds is not None else None,
                "completed_events": n,
            }
        )
    return {"stages": stages}


def trend_posted_12w(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    """近 12 周新发布商机数趋势：周一为一周起点；最后一周只统计到 period_end_exclusive。"""
    weeks = week_buckets(period_end_exclusive, WEEKS_IN_TREND)
    posted = db.scalars(
        select(Opportunity.posted_at).where(*_opp_filters(org_id, site_id), Opportunity.posted_at < period_end_exclusive)
    ).all()
    buckets = [0] * len(weeks)
    for ts in posted:
        for i, (ws, we) in enumerate(weeks):
            if ws <= ts < we:
                buckets[i] += 1
                break
    return {"weeks": [{"week_start": ws.date().isoformat(), "posted": n} for (ws, _we), n in zip(weeks, buckets)]}


def trend_closed_won_12w(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    weeks = week_buckets(period_end_exclusive, WEEKS_IN_TREND)
    entered = db.scalars(
        select(OpportunityStageEvent.entered_at)
        .join(Opportunity, Opportunity.id == OpportunityStageEvent.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.stage == "closed_won",
            OpportunityStageEvent.entered_at < period_end_exclusive,
        )
    ).all()
    buckets = [0] * len(weeks)
    for ts in entered:
        for i, (ws, we) in enumerate(weeks):
            if ws <= ts < we:
                buckets[i] += 1
                break
    return {"weeks": [{"week_start": ws.date().isoformat(), "closed_won": n} for (ws, _we), n in zip(weeks, buckets)]}


def week_buckets(period_end_exclusive: datetime, n_weeks: int) -> list[tuple[datetime, datetime]]:
    """以 period_end_exclusive 所在周（周一 00:00 UTC 起点）为最后一周，往前共 n_weeks 个
    [week_start, week_start+7d) 区间；返回按时间升序的区间列表。
    """
    last_included = period_end_exclusive - timedelta(microseconds=1)
    monday = (last_included - timedelta(days=last_included.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    weeks = []
    for i in range(n_weeks - 1, -1, -1):
        ws = monday - timedelta(days=7 * i)
        weeks.append((ws, ws + timedelta(days=7)))
    return weeks


def acceptance_rate(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    """匹配接受率：期内响应的匹配记录 accepted/(accepted+rejected)。"""
    rows = db.execute(
        select(MatchRecord.status, func.count())
        .join(Opportunity, Opportunity.id == MatchRecord.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            MatchRecord.org_id == org_id,
            MatchRecord.site_id == site_id,
            soft_delete_filter(MatchRecord),
            MatchRecord.responded_at.isnot(None),
            MatchRecord.responded_at >= period_start,
            MatchRecord.responded_at < period_end_exclusive,
        )
        .group_by(MatchRecord.status)
    ).all()
    counts = {status: n for status, n in rows}
    accepted = counts.get("accepted", 0)
    rejected = counts.get("rejected", 0)
    responded = accepted + rejected
    rate = float(round(Decimal(accepted) / Decimal(responded), 4)) if responded else None
    return {"accepted": accepted, "rejected": rejected, "responded": responded, "rate": rate}


def response_time_median(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    """需求响应时长中位数（秒）：期内首次响应的商机。"""
    rows = db.execute(
        select(Opportunity.posted_at, Opportunity.first_response_at).where(
            *_opp_filters(org_id, site_id),
            Opportunity.first_response_at.isnot(None),
            Opportunity.first_response_at >= period_start,
            Opportunity.first_response_at < period_end_exclusive,
        )
    ).all()
    samples = sorted(
        int((fr - posted).total_seconds()) for posted, fr in rows
    )
    if not samples:
        return {"median_response_seconds": None, "sample_size": 0}
    if len(samples) % 2 == 1:
        median = samples[len(samples) // 2]
    else:
        median = int(
            Decimal(statistics.median(samples)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
    return {"median_response_seconds": median, "sample_size": len(samples)}


def lost_reasons(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    """丢单原因分布：期内进入 closed_lost 的商机按 lost_reason 分组。"""
    rows = db.execute(
        select(Opportunity.lost_reason, func.count())
        .join(OpportunityStageEvent, OpportunityStageEvent.opportunity_id == Opportunity.id)
        .where(
            and_(*_opp_filters(org_id, site_id)),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.stage == "closed_lost",
            OpportunityStageEvent.entered_at >= period_start,
            OpportunityStageEvent.entered_at < period_end_exclusive,
        )
        .group_by(Opportunity.lost_reason)
    ).all()
    counts: dict[str, int] = {}
    for reason, n in rows:
        key = reason if reason in LOST_REASONS else "unspecified"
        counts[key] = counts.get(key, 0) + n
    reasons = [
        {"reason": key, "count": counts[key]}
        for key in sorted(counts, key=lambda k: (-counts[k], k))
    ]
    return {"reasons": reasons, "lost_total": sum(counts.values())}


def closed_won_count(db, org_id, site_id, period_start, period_end_exclusive) -> dict:
    """成交数：期末时点处于 closed_won 的商机数（快照，与漏斗第五阶段同口径）。"""
    n = db.scalar(
        select(func.count())
        .select_from(OpportunityStageEvent)
        .join(Opportunity, Opportunity.id == OpportunityStageEvent.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.stage == "closed_won",
            OpportunityStageEvent.entered_at < period_end_exclusive,
            (OpportunityStageEvent.left_at.is_(None)) | (OpportunityStageEvent.left_at >= period_end_exclusive),
            Opportunity.posted_at < period_end_exclusive,
        )
    )
    return {"closed_won": int(n or 0)}


_DIM_COLUMN = {"staff": Opportunity.staff_id, "demand_type": Opportunity.demand_type, "origin": Opportunity.origin}


def breakdown(db, org_id, site_id, period_start, period_end_exclusive, *, dimension: str) -> dict:
    """拆分维度分组：期末时点快照按维度分组（staff 空值计 unassigned）。

    每组返回五阶段 + closed_lost 计数；各组之和等于未分组总数。
    """
    col = _DIM_COLUMN[dimension]
    stage_expr = func.coalesce(col, "unassigned")
    rows = db.execute(
        select(stage_expr, OpportunityStageEvent.stage, func.count())
        .join(Opportunity, Opportunity.id == OpportunityStageEvent.opportunity_id)
        .where(
            *_opp_filters(org_id, site_id),
            OpportunityStageEvent.org_id == org_id,
            OpportunityStageEvent.site_id == site_id,
            soft_delete_filter(OpportunityStageEvent),
            OpportunityStageEvent.entered_at < period_end_exclusive,
            (OpportunityStageEvent.left_at.is_(None)) | (OpportunityStageEvent.left_at >= period_end_exclusive),
            Opportunity.posted_at < period_end_exclusive,
        )
        .group_by(stage_expr, OpportunityStageEvent.stage)
    ).all()
    groups: dict[str, dict] = {}

    def _blank() -> dict:
        return {code: 0 for code in STAGE_CODES} | {"closed_lost": 0}

    for key, stage, n in rows:
        g = groups.setdefault(str(key), _blank())
        if stage in g:
            g[stage] = n
        else:
            g["closed_lost"] = n
    # 已成交/丢单终止阶段：处于终态的商机不再有 left 事件，上面快照已覆盖；
    # 按固定键序输出，未出现的键补 0。
    ordered = []
    for key in sorted(groups):
        counts = groups[key]
        ordered.append({"key": key, "stages": counts})
    return {"dimension": dimension, "groups": ordered}
