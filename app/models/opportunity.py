"""商机漏斗数据表（S3-MATCH 域的驾驶舱只读对象桩）。

- Opportunity        商机（来自 S3-MATCH 的需求对接记录，含维度字段 staff/demand_type/origin）
- OpportunityStageEvent  阶段流转事件（五阶段 + closed_lost；进入/离开时间成链）
- MatchRecord        S3-MATCH 产生的匹配记录（接受/拒绝/待响应）——匹配接受率口径
- PolarisConnection  有效连接（北极星指标）桩表：模拟 S3-MATCH 自己的库，
  仅由 StubMatchStatsClient（app/match_client.py）读取；真实对接时换成 HTTP 客户端。

约定：
- 五阶段编码（app/dash/calibers.py FUNNEL_STAGES）：
  posted 发布的需求 -> reviewing 待审核或审核中 -> staff_followup 员工跟进中
  -> offline_docking 线下对接 -> closed_won 成交记录；closed_lost 丢单（不在五阶段内）。
- 每个商机的阶段事件按 entered_at 成链：第 i 个事件的 left_at == 第 i+1 个事件的
  entered_at；最后一个事件 left_at 为 NULL（当前所处阶段）。
- 首个事件 stage='posted' 且 entered_at == posted_at。
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuditMixin, Base, new_uuid

OPPORTUNITY_STAGE_VALUES = (
    "posted",
    "reviewing",
    "staff_followup",
    "offline_docking",
    "closed_won",
    "closed_lost",
)

DEMAND_TYPE_VALUES = ("supply_chain", "tech_coop", "venue", "talent")
ORIGIN_VALUES = ("mini_program", "workbench", "ops_import", "referral")
LOST_REASON_VALUES = ("price", "budget", "no_match", "timeout", "other")
MATCH_STATUS_VALUES = ("accepted", "rejected", "pending")


class Opportunity(AuditMixin, Base):
    """商机。current 阶段不落列，一律由 OpportunityStageEvent 推导（支持任意时点快照）。"""

    __tablename__ = "opportunities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    demand_ref: Mapped[str] = mapped_column(String(64), nullable=False)  # S3-MATCH 需求 ID（虚构）
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)  # 虚构企业名
    demand_type: Mapped[str] = mapped_column(String(32), nullable=False)  # 拆分维度 1
    origin: Mapped[str] = mapped_column(String(32), nullable=False)  # 拆分维度 2
    staff_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # 拆分维度 3（可为空=未分配）
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lost_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)  # 丢单原因（closed_lost 时必填）

    __table_args__ = (
        CheckConstraint(
            "demand_type in ('supply_chain','tech_coop','venue','talent')",
            name="ck_opportunities_demand_type",
        ),
        CheckConstraint(
            "origin in ('mini_program','workbench','ops_import','referral')",
            name="ck_opportunities_origin",
        ),
        CheckConstraint(
            "lost_reason is null or lost_reason in ('price','budget','no_match','timeout','other')",
            name="ck_opportunities_lost_reason",
        ),
        Index("ix_opportunities_dashboard", "org_id", "site_id", "deleted_at", "posted_at"),
        Index("ix_opportunities_first_response", "org_id", "site_id", "first_response_at"),
    )


class OpportunityStageEvent(AuditMixin, Base):
    """阶段流转事件。left_at 为 NULL 表示商机当前处于该阶段。"""

    __tablename__ = "opportunity_stage_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("opportunities.id"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "stage in ('posted','reviewing','staff_followup','offline_docking','closed_won','closed_lost')",
            name="ck_stage_events_stage",
        ),
        Index("ix_stage_events_dashboard", "org_id", "site_id", "stage", "entered_at"),
        Index("ix_stage_events_left_at", "org_id", "site_id", "left_at"),
    )


class MatchRecord(AuditMixin, Base):
    """S3-MATCH 匹配记录（驾驶舱只读）。匹配接受率口径的数据来源。"""

    __tablename__ = "match_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("opportunities.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    matched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status in ('accepted','rejected','pending')", name="ck_match_records_status"),
        Index("ix_match_records_responded", "org_id", "site_id", "responded_at"),
    )


class PolarisConnection(AuditMixin, Base):
    """有效连接桩表：模拟 S3-MATCH 侧的北极星连接数据。

    注意：真实部署时本表由 S3-MATCH 服务持有，驾驶舱只通过
    MatchStatsClient（HTTP）读统计接口，不直连本表。
    """

    __tablename__ = "polaris_connections"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    company_a_ref: Mapped[str] = mapped_column(String(200), nullable=False)  # 虚构企业名
    company_b_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_polaris_connections_window", "org_id", "site_id", "connected_at", "disconnected_at"),
    )
