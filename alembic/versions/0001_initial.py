"""初始迁移：商机漏斗驾驶舱聚合接口数据表 + 口径库种子数据。

Revision ID: 0001
Revises:
Create Date: 2026-11-19

表：
- opportunities             商机（S3-MATCH 域只读对象桩，含 staff/demand_type/origin 维度）
- opportunity_stage_events  阶段流转事件（五阶段 + closed_lost）
- match_records             S3-MATCH 匹配记录（匹配接受率口径）
- polaris_connections       有效连接桩表（模拟 S3-MATCH 侧数据，StubMatchStatsClient 读）
- metric_calibers           口径库（平台级，种子来自 app.dash.calibers.CALIBERS）
- user_roles                用户-站点授权（会长只能取本会数据）
"""
import uuid

import sqlalchemy as sa
from alembic import op

from app.dash.calibers import CALIBERS

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("org_id", sa.String(length=64), nullable=False),
    sa.Column("site_id", sa.String(length=64), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("created_by", sa.String(length=64), nullable=True),
]


def upgrade() -> None:
    cols = [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("demand_ref", sa.String(length=64), nullable=False),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("demand_type", sa.String(length=32), nullable=False),
        sa.Column("origin", sa.String(length=32), nullable=False),
        sa.Column("staff_id", sa.String(length=64), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lost_reason", sa.String(length=32), nullable=True),
    ] + _AUDIT_COLS
    op.create_table(
        "opportunities",
        *cols,
        sa.CheckConstraint(
            "demand_type in ('supply_chain','tech_coop','venue','talent')",
            name="ck_opportunities_demand_type",
        ),
        sa.CheckConstraint(
            "origin in ('mini_program','workbench','ops_import','referral')",
            name="ck_opportunities_origin",
        ),
        sa.CheckConstraint(
            "lost_reason is null or lost_reason in ('price','budget','no_match','timeout','other')",
            name="ck_opportunities_lost_reason",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_opportunities_dashboard", "opportunities", ["org_id", "site_id", "deleted_at", "posted_at"])
    op.create_index("ix_opportunities_first_response", "opportunities", ["org_id", "site_id", "first_response_at"])

    op.create_table(
        "opportunity_stage_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("opportunity_id", sa.Uuid(), sa.ForeignKey("opportunities.id"), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("entered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        *_AUDIT_COLS,
        sa.CheckConstraint(
            "stage in ('posted','reviewing','staff_followup','offline_docking','closed_won','closed_lost')",
            name="ck_stage_events_stage",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_opportunity_stage_events_opportunity_id"), "opportunity_stage_events", ["opportunity_id"])
    op.create_index("ix_stage_events_dashboard", "opportunity_stage_events", ["org_id", "site_id", "stage", "entered_at"])
    op.create_index("ix_stage_events_left_at", "opportunity_stage_events", ["org_id", "site_id", "left_at"])

    op.create_table(
        "match_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("opportunity_id", sa.Uuid(), sa.ForeignKey("opportunities.id"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        *_AUDIT_COLS,
        sa.CheckConstraint("status in ('accepted','rejected','pending')", name="ck_match_records_status"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_match_records_opportunity_id"), "match_records", ["opportunity_id"])
    op.create_index("ix_match_records_responded", "match_records", ["org_id", "site_id", "responded_at"])

    op.create_table(
        "polaris_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_a_ref", sa.String(length=200), nullable=False),
        sa.Column("company_b_ref", sa.String(length=200), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
        *_AUDIT_COLS,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_polaris_connections_window",
        "polaris_connections",
        ["org_id", "site_id", "connected_at", "disconnected_at"],
    )

    op.create_table(
        "metric_calibers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("version", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_metric_calibers_code"),
    )

    op.create_table(
        "user_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        *_AUDIT_COLS,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_roles_user_id"), "user_roles", ["user_id"])
    op.create_index(op.f("ix_user_roles_org_id"), "user_roles", ["org_id"])
    op.create_index(op.f("ix_user_roles_site_id"), "user_roles", ["site_id"])

    # 口径库种子（单一来源：app.dash.calibers）
    op.bulk_insert(
        sa.table(
            "metric_calibers",
            sa.column("id", sa.Uuid),
            sa.column("code", sa.String),
            sa.column("version", sa.String),
            sa.column("name", sa.String),
            sa.column("definition", sa.Text),
        ),
        [
            {
                "id": uuid.uuid5(uuid.NAMESPACE_URL, f"caliber:{c.code}"),
                "code": c.code,
                "version": c.version,
                "name": c.name,
                "definition": c.definition,
            }
            for c in CALIBERS
        ],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_user_roles_site_id"), table_name="user_roles")
    op.drop_index(op.f("ix_user_roles_org_id"), table_name="user_roles")
    op.drop_index(op.f("ix_user_roles_user_id"), table_name="user_roles")
    op.drop_table("user_roles")
    op.drop_table("metric_calibers")
    op.drop_index("ix_polaris_connections_window", table_name="polaris_connections")
    op.drop_table("polaris_connections")
    op.drop_index("ix_match_records_responded", table_name="match_records")
    op.drop_index(op.f("ix_match_records_opportunity_id"), table_name="match_records")
    op.drop_table("match_records")
    op.drop_index("ix_stage_events_left_at", table_name="opportunity_stage_events")
    op.drop_index("ix_stage_events_dashboard", table_name="opportunity_stage_events")
    op.drop_index(op.f("ix_opportunity_stage_events_opportunity_id"), table_name="opportunity_stage_events")
    op.drop_table("opportunity_stage_events")
    op.drop_index("ix_opportunities_first_response", table_name="opportunities")
    op.drop_index("ix_opportunities_dashboard", table_name="opportunities")
    op.drop_table("opportunities")
