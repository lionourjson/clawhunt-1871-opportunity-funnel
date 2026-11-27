"""计算函数注册表：口径编码 -> 计算函数。

新增指标时在这里注册，并把口径定义加进 app/dash/calibers.py（迁移与测试共用）。
"""
from app.dash import metrics
from app.dash.calibers import CALIBER_CODES

CALCULATORS = {
    "DASH_OPP_FUNNEL_STAGES": metrics.funnel_stages,
    "DASH_OPP_FUNNEL_CONVERSION": metrics.funnel_conversion,
    "DASH_OPP_STAGE_AVG_STAY": metrics.stage_avg_stay,
    "DASH_MATCH_ACTIVE_CONNECTIONS": None,  # 由服务层注入 MatchStatsClient 调用，见 service.py
    "DASH_OPP_TREND_POSTED_12W": metrics.trend_posted_12w,
    "DASH_OPP_TREND_CLOSED_WON_12W": metrics.trend_closed_won_12w,
    "DASH_MATCH_ACCEPTANCE_RATE": metrics.acceptance_rate,
    "DASH_OPP_RESPONSE_TIME_MEDIAN": metrics.response_time_median,
    "DASH_OPP_LOST_REASONS": metrics.lost_reasons,
    "DASH_OPP_CLOSED_WON": metrics.closed_won_count,
    "DASH_OPP_BREAKDOWN": metrics.breakdown,  # 需要 dimension 关键字参数，见 service.py
}


def get_calculator(code: str):
    """按口径编码取计算函数；未注册的编码直接报错（防止口径与实现脱节）。"""
    fn = CALCULATORS.get(code)
    if fn is None:
        raise KeyError(f"caliber {code} has no registered calculator")
    return fn


# 启动即校验：口径库里的每个编码都必须有注册项（None 表示由服务层特殊处理）
_missing = [c for c in CALIBER_CODES if c not in CALCULATORS]
if _missing:
    raise RuntimeError(f"calibers missing calculators: {_missing}")
_extra = [c for c in CALCULATORS if c not in CALIBER_CODES]
if _extra:
    raise RuntimeError(f"calculators missing caliber definitions: {_extra}")
