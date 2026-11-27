"""聚合服务：组装 opportunity-funnel 响应（口径版本来自 metric_calibers 表）+ TTL 缓存。

period 语义：YYYY-MM；period_start=当月 1 日 00:00 UTC，period_end_exclusive=次月 1 日 00:00 UTC。
period 缺省时取数据集里最近的业务月份（商机 posted_at 的最大月份）。
"""
import re
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dash.calibers import BREAKDOWN_DIMENSIONS, CALIBER_CODES, CALIBER_LIBRARY_VERSION
from app.dash.cache import funnel_cache
from app.dash.registry import get_calculator
from app.match_client import MatchStatsClient
from app.models.caliber import MetricCaliber
from app.models.opportunity import Opportunity

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class InvalidPeriod(ValueError):
    pass


class InvalidBreakdown(ValueError):
    pass


def period_bounds(period: str) -> tuple[datetime, datetime]:
    year, month = int(period[:4]), int(period[5:7])
    try:
        start = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
        if month == 12:
            end_exclusive = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            end_exclusive = datetime(year, month + 1, 1, tzinfo=timezone.utc)
    except ValueError as exc:
        raise InvalidPeriod(f"period is outside the supported datetime range: {period!r}") from exc
    return start, end_exclusive


def parse_period(period: str | None, db: Session, org_id: str, site_id: str) -> str:
    """校验/推断 period，返回 YYYY-MM。缺省取数据集最近业务月份。"""
    if period is not None:
        if not _PERIOD_RE.match(period):
            raise InvalidPeriod(f"period must be YYYY-MM, got {period!r}")
        year = int(period[:4])
        if not 1 <= year <= 9999:
            raise InvalidPeriod(f"period year must be between 0001 and 9999, got {year:04d}")
        # Validate representability of the full half-open month interval too;
        # e.g. 9999-12 cannot represent its exclusive end in datetime.
        period_bounds(period)
        return period
    latest = db.scalar(
        select(func.max(Opportunity.posted_at)).where(
            Opportunity.org_id == org_id,
            Opportunity.site_id == site_id,
            Opportunity.deleted_at.is_(None),
        )
    )
    if latest is None:
        latest = datetime.now(timezone.utc)
    return f"{latest.year:04d}-{latest.month:02d}"


def parse_breakdown(breakdown: str | None) -> str | None:
    if breakdown is None:
        return None
    if breakdown not in BREAKDOWN_DIMENSIONS:
        raise InvalidBreakdown(f"breakdown must be one of {list(BREAKDOWN_DIMENSIONS)}, got {breakdown!r}")
    return breakdown


def load_caliber_versions(db: Session) -> dict[str, str]:
    """从口径库表读 code -> version（响应里每个指标带的口径版本）。"""
    rows = db.execute(select(MetricCaliber.code, MetricCaliber.version)).all()
    versions = {code: version for code, version in rows}
    missing = [c for c in CALIBER_CODES if c not in versions]
    if missing:
        raise RuntimeError(f"metric_calibers missing rows for: {missing}")
    return versions


def build_funnel_data(
    db: Session,
    org_id: str,
    site_id: str,
    period: str,
    breakdown_dim: str | None,
    match_client: MatchStatsClient,
) -> dict:
    """计算全部指标并组装 data 段（不读缓存，纯计算）。"""
    period_start, period_end_exclusive = period_bounds(period)
    versions = load_caliber_versions(db)

    metrics_payload: dict[str, dict] = {}
    for code in CALIBER_CODES:
        if code == "DASH_MATCH_ACTIVE_CONNECTIONS":
            # 工单：有效连接数只读 S3-MATCH 统计接口，原样透传
            raw = match_client.count_active_connections(db, org_id, site_id, period_end_exclusive)
            value = {"effective_connections": int(raw), "source": "S3-MATCH", "as_of": period_end_exclusive.isoformat()}
        elif code == "DASH_OPP_BREAKDOWN":
            if breakdown_dim is None:
                continue  # 未指定 breakdown 参数时不返回该指标
            fn = get_calculator(code)
            value = fn(db, org_id, site_id, period_start, period_end_exclusive, dimension=breakdown_dim)
        else:
            fn = get_calculator(code)
            value = fn(db, org_id, site_id, period_start, period_end_exclusive)
        metrics_payload[code] = {
            "value": value,
            "caliber_code": code,
            "caliber_version": versions[code],
        }

    closed_won = metrics_payload["DASH_OPP_CLOSED_WON"]["value"]["closed_won"]
    effective = metrics_payload["DASH_MATCH_ACTIVE_CONNECTIONS"]["value"]["effective_connections"]
    data = {
        "site_id": site_id,
        "period": period,
        "period_start": period_start.isoformat(),
        "period_end_exclusive": period_end_exclusive.isoformat(),
        "breakdown": breakdown_dim,
        "caliber_library_version": CALIBER_LIBRARY_VERSION,
        "metrics": metrics_payload,
        # 工单原文：The number of transactions is returned separately and is not mixed
        # with valid connections —— 成交数与有效连接数各自独立成字段，永不相加。
        "closed_won_count": closed_won,
        "effective_connections_count": effective,
    }
    return data


def get_funnel(
    db: Session,
    org_id: str,
    site_id: str,
    period: str | None,
    breakdown: str | None,
    match_client: MatchStatsClient,
    refresh: bool = False,
) -> tuple[dict, bool]:
    """带缓存的入口，返回 (data, cached)。refresh=True 时绕过缓存重算。"""
    resolved = parse_period(period, db, org_id, site_id)
    breakdown_dim = parse_breakdown(breakdown)
    key = (org_id, site_id, resolved, breakdown_dim)
    if not refresh:
        cached = funnel_cache.get(key)
        if cached is not None:
            return cached, True
    data = build_funnel_data(db, org_id, site_id, resolved, breakdown_dim, match_client)
    funnel_cache.put(key, data)
    return data, False
