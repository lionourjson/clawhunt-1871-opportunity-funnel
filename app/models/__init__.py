"""模型注册：import 以便 Alembic / Base.metadata 发现全部表。"""
from app.models.base import AuditMixin, Base, OrgMixin, TimestampMixin, new_uuid, soft_delete_filter  # noqa: F401
from app.models.caliber import MetricCaliber  # noqa: F401
from app.models.opportunity import (  # noqa: F401
    DEMAND_TYPE_VALUES,
    LOST_REASON_VALUES,
    MATCH_STATUS_VALUES,
    OPPORTUNITY_STAGE_VALUES,
    ORIGIN_VALUES,
    MatchRecord,
    Opportunity,
    OpportunityStageEvent,
    PolarisConnection,
)
from app.models.user_role import ROLES, UserRole  # noqa: F401
