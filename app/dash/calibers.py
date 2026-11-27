"""口径库定义（单一来源）：alembic 迁移、测试夹具都用这一份种子数据。

每个指标一个编码；所有指标取数都按这里的定义实现（app/dash/metrics.py），
响应里每个指标带 caliber_code + caliber_version。

时间口径约定：period=YYYY-MM；period_start=当月 1 日 00:00:00 UTC，
period_end_exclusive=次月 1 日 00:00:00 UTC。
"""
from dataclasses import dataclass

CALIBER_LIBRARY_VERSION = "v1.0.0"

# 五阶段编码与展示名（工单：发布的需求数/待审核或审核中的需求数/员工跟进中/线下对接/成交记录数）
FUNNEL_STAGES: tuple[tuple[str, str], ...] = (
    ("posted", "发布的需求"),
    ("reviewing", "待审核或审核中的需求"),
    ("staff_followup", "员工跟进中"),
    ("offline_docking", "线下对接"),
    ("closed_won", "成交记录"),
)
STAGE_CODES: tuple[str, ...] = tuple(code for code, _name in FUNNEL_STAGES)
STAGE_NAMES: dict[str, str] = dict(FUNNEL_STAGES)

BREAKDOWN_DIMENSIONS = ("staff", "demand_type", "origin")

LOST_REASONS = ("price", "budget", "no_match", "timeout", "other")

WEEKS_IN_TREND = 12


@dataclass(frozen=True)
class Caliber:
    code: str
    version: str
    name: str
    definition: str


CALIBERS: tuple[Caliber, ...] = (
    Caliber(
        code="DASH_OPP_FUNNEL_STAGES",
        version="v1.0.0",
        name="商机漏斗五阶段数量（期末时点快照）",
        definition="月末快照（period_start 至 period_end_exclusive）：按阶段事件表取"
        " entered_at < period_end_exclusive 且 (left_at 为空或 left_at >= period_end_exclusive) 的事件；"
        "商机需 posted_at < period_end_exclusive 且未软删除。五阶段全部返回，无数据计 0。",
    ),
    Caliber(
        code="DASH_OPP_FUNNEL_CONVERSION",
        version="v1.0.0",
        name="相邻阶段转化率（期内进入口径）",
        definition="期内（[period_start, period_end_exclusive)）进入下一阶段的事件数 / 进入上一阶段的"
        "事件数：posted→reviewing、reviewing→staff_followup、staff_followup→offline_docking、"
        "offline_docking→closed_won 四组；分母为 0 时为 null。rate 保留 4 位小数。",
    ),
    Caliber(
        code="DASH_OPP_STAGE_AVG_STAY",
        version="v1.0.0",
        name="各阶段平均停留时长（秒）",
        definition="期内离开该阶段的停留事件（left_at 落在 [period_start, period_end_exclusive)）的"
        "平均停留时长 = avg(left_at - entered_at)，秒取整；排除软删除商机与软删除事件；"
        "期内无完成的停留事件时为 null，并返回 completed_events 计数。"
        "成交/丢单为终止阶段，不参与停留计算。",
    ),
    Caliber(
        code="DASH_MATCH_ACTIVE_CONNECTIONS",
        version="v1.0.0",
        name="有效连接数（北极星指标，读 S3-MATCH 统计接口）",
        definition="调用 S3-MATCH 统计接口（MatchStatsClient.count_active_connections）"
        "返回的有效连接数，原样透传，本服务不做任何二次计算；成交数单独返回，"
        "不与有效连接数混同。",
    ),
    Caliber(
        code="DASH_OPP_TREND_POSTED_12W",
        version="v1.0.0",
        name="近 12 周新发布商机数趋势",
        definition="以 period_end_exclusive 前一刻所在周（周一为一周起点，UTC）为最后一周，往前共 12 周，"
        "每周 posted_at 落在 [周一起点, 周一起点+7天) 的新发布商机数；最后一周只统计到"
        " period_end_exclusive（排他）为止。",
    ),
    Caliber(
        code="DASH_OPP_TREND_CLOSED_WON_12W",
        version="v1.0.0",
        name="近 12 周成交数趋势",
        definition="以 period_end_exclusive 前一刻所在周为最后一周，往前共 12 周，每周进入 closed_won 阶段"
        "（entered_at 落在 [周一起点, min(周一起点+7天, period_end_exclusive)）的商机数。",
    ),
    Caliber(
        code="DASH_MATCH_ACCEPTANCE_RATE",
        version="v1.0.0",
        name="匹配接受率",
        definition="期内 responded_at 落在 [period_start, period_end_exclusive) 的匹配记录："
        "rate = accepted / (accepted + rejected)，保留 4 位小数；pending 不参与；"
        "无已响应记录时 rate 为 null。返回 accepted/rejected/responded 计数与 rate。",
    ),
    Caliber(
        code="DASH_OPP_RESPONSE_TIME_MEDIAN",
        version="v1.0.0",
        name="需求响应时长中位数（秒）",
        definition="期内 first_response_at 落在 [period_start, period_end_exclusive) 的商机，"
        "响应时长 = first_response_at - posted_at（秒）；中位数：样本数为奇数取中间值，"
        "偶数取中间两个值的平均并四舍五入取整；无样本时为 null。返回 sample_size。",
    ),
    Caliber(
        code="DASH_OPP_LOST_REASONS",
        version="v1.0.0",
        name="丢单原因分布",
        definition="期内进入 closed_lost 阶段（事件 entered_at 落在 [period_start, "
        "period_end_exclusive)）的商机按 lost_reason 分组计数；lost_reason 为空计为 unspecified；"
        "返回 reasons 列表与 lost_total。",
    ),
    Caliber(
        code="DASH_OPP_CLOSED_WON",
        version="v1.0.0",
        name="成交数（期末时点快照，单独返回）",
        definition="期末时点处于 closed_won 阶段的商机数（与漏斗第五阶段同一口径）。"
        "成交数单独返回，不与有效连接数（DASH_MATCH_ACTIVE_CONNECTIONS）混同。",
    ),
    Caliber(
        code="DASH_OPP_BREAKDOWN",
        version="v1.0.0",
        name="拆分维度分组（staff | demand_type | origin）",
        definition="breakdown 查询参数指定维度时返回：期末时点快照按维度分组，每组返回"
        "五阶段数量、closed_won 与 closed_lost 计数；维度值为空的 staff 计入 unassigned 组。"
        "每组之和等于未分组总数（验收标准 3）。",
    ),
)

CALIBER_BY_CODE: dict[str, Caliber] = {c.code: c for c in CALIBERS}
CALIBER_CODES: tuple[str, ...] = tuple(c.code for c in CALIBERS)
