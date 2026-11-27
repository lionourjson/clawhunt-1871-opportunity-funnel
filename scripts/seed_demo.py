"""虚构数据种子脚本：把测试用的同一套虚构数据集写入 APP_DATABASE_URL 指向的库。

先跑迁移再跑本脚本：
    python -m alembic upgrade head
    python scripts/seed_demo.py

幂等：口径库 on conflict do nothing；业务数据先按 org/site 清理再插入（重复执行结果一致）。
全部数据为虚构（企业名、商机编号均为自拟），不含任何真实信息。
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import DATABASE_URL  # noqa: E402
from app.dash.calibers import CALIBERS  # noqa: E402
from app.models import (  # noqa: E402
    MatchRecord,
    MetricCaliber,
    Opportunity,
    OpportunityStageEvent,
    PolarisConnection,
    UserRole,
)
from app.models.base import new_uuid  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from conftest import _dt, _mk_match, _mk_opportunity  # noqa: E402

# 与 tests/conftest.py::seed_demo_site 相同的数据（单一事实来源是 conftest，这里复用其构造函数）


def main() -> None:
    engine = create_engine(DATABASE_URL, future=True)
    with Session(engine) as session:
        # 口径库种子（幂等：只补缺失的 code）
        existing = {code for (code,) in session.execute(text("select code from metric_calibers"))}
        for c in CALIBERS:
            if c.code in existing:
                continue
            session.add(
                MetricCaliber(
                    id=new_uuid(),
                    code=c.code,
                    version=c.version,
                    name=c.name,
                    definition=c.definition,
                )
            )
        session.flush()

        # 清理旧业务数据（幂等重跑）
        for table in (
            MatchRecord.__tablename__,
            OpportunityStageEvent.__tablename__,
            Opportunity.__tablename__,
            PolarisConnection.__tablename__,
            UserRole.__tablename__,
        ):
            session.execute(text(f"delete from {table} where org_id = 'org-demo'"))

        # ---- org-demo / site-east（与 tests/conftest.py::seed_demo_site 相同的 14+2 条）----
        ops = {}
        specs = [
            ("云帆智造", "DMD-2026-0001", "supply_chain", "workbench", "staff-1", [
                ("posted", "2026-08-12T09:00:00", "2026-08-13T09:00:00"),
                ("reviewing", "2026-08-13T09:00:00", "2026-08-14T09:00:00"),
                ("staff_followup", "2026-08-14T09:00:00", "2026-09-10T09:00:00"),
                ("offline_docking", "2026-09-10T09:00:00", "2026-09-20T09:00:00"),
                ("closed_won", "2026-09-20T09:00:00", None),
            ], "2026-08-13T09:00:00", None, None),
            ("东湖新材料", "DMD-2026-0002", "tech_coop", "mini_program", "staff-2", [
                ("posted", "2026-09-01T09:00:00", "2026-09-02T09:00:00"),
                ("reviewing", "2026-09-02T09:00:00", "2026-09-05T09:00:00"),
                ("staff_followup", "2026-09-05T09:00:00", "2026-09-25T09:00:00"),
                ("offline_docking", "2026-09-25T09:00:00", "2026-10-05T09:00:00"),
                ("closed_won", "2026-10-05T09:00:00", None),
            ], "2026-09-02T09:00:00", None, None),
            ("南屿数字", "DMD-2026-0003", "venue", "ops_import", "staff-1", [
                ("posted", "2026-10-02T09:00:00", "2026-10-03T09:00:00"),
                ("reviewing", "2026-10-03T09:00:00", "2026-10-08T09:00:00"),
                ("staff_followup", "2026-10-08T09:00:00", "2026-10-18T09:00:00"),
                ("offline_docking", "2026-10-18T09:00:00", "2026-10-28T09:00:00"),
                ("closed_won", "2026-10-28T09:00:00", None),
            ], "2026-10-03T09:00:00", None, None),
            ("临江生物", "DMD-2026-0004", "supply_chain", "referral", "staff-3", [
                ("posted", "2026-10-05T09:00:00", "2026-10-06T09:00:00"),
                ("reviewing", "2026-10-06T09:00:00", "2026-10-09T09:00:00"),
                ("staff_followup", "2026-10-09T09:00:00", "2026-10-20T09:00:00"),
                ("offline_docking", "2026-10-20T09:00:00", "2026-10-26T09:00:00"),
                ("closed_lost", "2026-10-26T09:00:00", None),
            ], "2026-10-06T09:00:00", "price", None),
            ("青梧设计", "DMD-2026-0005", "talent", "workbench", "staff-2", [
                ("posted", "2026-09-15T09:00:00", "2026-09-16T09:00:00"),
                ("reviewing", "2026-09-16T09:00:00", "2026-09-20T09:00:00"),
                ("staff_followup", "2026-09-20T09:00:00", "2026-10-10T09:00:00"),
                ("offline_docking", "2026-10-10T09:00:00", "2026-10-14T09:00:00"),
                ("closed_lost", "2026-10-14T09:00:00", None),
            ], "2026-09-16T09:00:00", "no_match", None),
            ("白鹭物流", "DMD-2026-0006", "venue", "ops_import", "staff-1", [
                ("posted", "2026-10-10T09:00:00", "2026-10-11T09:00:00"),
                ("reviewing", "2026-10-11T09:00:00", "2026-10-12T09:00:00"),
                ("staff_followup", "2026-10-12T09:00:00", "2026-10-15T09:00:00"),
                ("offline_docking", "2026-10-15T09:00:00", "2026-10-19T09:00:00"),
                ("closed_lost", "2026-10-19T09:00:00", None),
            ], "2026-10-11T09:00:00", "budget", None),
            ("栖霞农业", "DMD-2026-0007", "tech_coop", "mini_program", "staff-2", [
                ("posted", "2026-10-20T09:00:00", "2026-10-22T09:00:00"),
                ("reviewing", "2026-10-22T09:00:00", None),
            ], "2026-10-22T09:00:00", None, None),
            ("松岭能源", "DMD-2026-0008", "supply_chain", "workbench", "staff-3", [
                ("posted", "2026-10-08T09:00:00", "2026-10-09T09:00:00"),
                ("reviewing", "2026-10-09T09:00:00", "2026-10-14T09:00:00"),
                ("staff_followup", "2026-10-14T09:00:00", None),
            ], "2026-10-09T09:00:00", None, None),
            ("云杉检测", "DMD-2026-0009", "talent", "referral", "staff-1", [
                ("posted", "2026-10-12T09:00:00", "2026-10-13T09:00:00"),
                ("reviewing", "2026-10-13T09:00:00", "2026-10-16T09:00:00"),
                ("staff_followup", "2026-10-16T09:00:00", "2026-10-22T09:00:00"),
                ("offline_docking", "2026-10-22T09:00:00", None),
            ], "2026-10-13T09:00:00", None, None),
            ("汀兰文化", "DMD-2026-0010", "venue", "ops_import", None, [
                ("posted", "2026-10-25T09:00:00", None),
            ], None, None, None),
            ("榕城会展", "DMD-2026-0011", "tech_coop", "workbench", None, [
                ("posted", "2026-10-26T09:00:00", "2026-10-27T09:00:00"),
                ("reviewing", "2026-10-27T09:00:00", None),
            ], "2026-10-27T09:00:00", None, None),
            ("南风咨询", "DMD-2026-0012", "supply_chain", "mini_program", "staff-2", [
                ("posted", "2026-10-15T09:00:00", "2026-10-16T09:00:00"),
                ("reviewing", "2026-10-16T09:00:00", "2026-10-18T09:00:00"),
                ("staff_followup", "2026-10-18T09:00:00", "2026-10-24T09:00:00"),
                ("offline_docking", "2026-10-24T09:00:00", None),
            ], "2026-10-16T09:00:00", None, None),
            ("凌云门窗", "DMD-2026-0013", "talent", "referral", "staff-3", [
                ("posted", "2026-10-30T09:00:00", None),
            ], None, None, None),
            ("竹里茶室", "DMD-2026-0014", "venue", "workbench", "staff-1", [
                ("posted", "2026-10-18T09:00:00", "2026-10-19T09:00:00"),
                ("reviewing", "2026-10-19T09:00:00", "2026-10-21T09:00:00"),
                ("staff_followup", "2026-10-21T09:00:00", "2026-10-26T09:00:00"),
                ("offline_docking", "2026-10-26T09:00:00", "2026-10-30T09:00:00"),
                ("closed_won", "2026-10-30T09:00:00", None),
            ], "2026-10-19T09:00:00", None, None),
            # 排除项（软删除 / 期外）
            ("已删除测试商", "DMD-2026-0015", "venue", "workbench", "staff-1", [
                ("posted", "2026-10-05T09:00:00", "2026-10-06T09:00:00"),
                ("reviewing", "2026-10-06T09:00:00", None),
            ], "2026-10-06T09:00:00", None, "2026-10-20T00:00:00"),
            ("十一月新商", "DMD-2026-0016", "talent", "referral", "staff-2", [
                ("posted", "2026-11-03T09:00:00", None),
            ], "2026-11-04T09:00:00", None, None),
        ]
        for name, ref, dtype, origin, staff, chain, fr, lost, deleted in specs:
            ops[ref] = _mk_opportunity(
                session, name, ref, dtype, origin, staff,
                chain=chain, first_response=fr, lost_reason=lost, deleted=deleted,
            )

        matches = [
            ("DMD-2026-0001", "accepted", "2026-09-08T09:00:00", "2026-09-10T09:00:00"),
            ("DMD-2026-0002", "rejected", "2026-09-28T09:00:00", "2026-10-02T09:00:00"),
            ("DMD-2026-0003", "accepted", "2026-10-04T09:00:00", "2026-10-05T09:00:00"),
            ("DMD-2026-0003", "accepted", "2026-10-04T09:00:00", "2026-10-06T09:00:00"),
            ("DMD-2026-0004", "rejected", "2026-10-11T09:00:00", "2026-10-12T09:00:00"),
            ("DMD-2026-0008", "accepted", "2026-10-10T09:00:00", "2026-10-11T09:00:00"),
            ("DMD-2026-0009", "pending", "2026-10-25T09:00:00", None),
            ("DMD-2026-0014", "accepted", "2026-10-22T09:00:00", "2026-10-22T09:00:00"),
            ("DMD-2026-0014", "accepted", "2026-10-22T09:00:00", "2026-10-23T09:00:00"),
            ("DMD-2026-0014", "rejected", "2026-10-22T09:00:00", "2026-10-24T09:00:00"),
            ("DMD-2026-0007", "pending", "2026-10-30T09:00:00", None),
            ("DMD-2026-0015", "accepted", "2026-10-08T09:00:00", "2026-10-09T09:00:00"),
        ]
        for ref, status, matched, responded in matches:
            _mk_match(session, ops[ref], status, matched, responded)

        connections = [
            ("云帆智造", "东湖新材料", "2026-08-01T09:00:00", None),
            ("南屿数字", "临江生物", "2026-09-15T09:00:00", None),
            ("青梧设计", "白鹭物流", "2026-09-20T09:00:00", "2026-10-15T09:00:00"),
            ("汀兰文化", "榕城会展", "2026-11-05T09:00:00", None),
            ("松岭能源", "云杉检测", "2026-10-20T09:00:00", None),
        ]
        for a, b, connected, disconnected in connections:
            session.add(
                PolarisConnection(
                    org_id="org-demo",
                    site_id="site-east",
                    company_a_ref=a,
                    company_b_ref=b,
                    connected_at=_dt(connected),
                    disconnected_at=_dt(disconnected) if disconnected else None,
                    created_by="seed",
                )
            )

        session.add_all(
            [
                UserRole(user_id="user-head-east", org_id="org-demo", site_id="site-east", role="club_head", created_by="seed"),
                UserRole(user_id="user-head-west", org_id="org-demo", site_id="site-west", role="club_head", created_by="seed"),
                UserRole(user_id="user-admin-demo", org_id="org-demo", site_id="site-east", role="admin", created_by="seed"),
            ]
        )
        session.commit()
        print("seeded org-demo/site-east: 16 opportunities, 12 matches, 5 connections, 3 user_roles")


if __name__ == "__main__":
    main()
