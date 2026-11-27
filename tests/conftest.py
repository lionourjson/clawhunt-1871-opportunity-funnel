"""pytest fixture：连真实 PostgreSQL 16。

- 测试库 APP_DATABASE_TEST_URL（默认 postgresql+psycopg://postgres@127.0.0.1:5432/opportunity_funnel_test）
  不存在时用 APP_DATABASE_ADMIN_URL 自动创建；
- 建表后写入口径库种子（与 alembic 0001 同源：app.dash.calibers）；
- 每个用例一个共享事务（test_tx）：client 与各 seed fixture 都用同一个会话，
  用例结束回滚，互相隔离；
- FastAPI 用 DependencyOverrides 把 get_db 换成测试会话。
"""
import os
import warnings
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app import db as app_db
from app.config import DATABASE_ADMIN_URL
from app.dash.cache import funnel_cache
from app.dash.calibers import CALIBERS
from app.models import Base, UserRole  # noqa: F401
from app.models.base import new_uuid

TEST_DB_URL = os.environ.get(
    "APP_DATABASE_TEST_URL",
    "postgresql+psycopg://postgres@127.0.0.1:5432/opportunity_funnel_test",
)

HEADERS_ORG_DEMO = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}

PERIOD = "2026-10"
PERIOD_START = datetime(2026, 10, 1, tzinfo=timezone.utc)
PERIOD_END = datetime(2026, 10, 31, 23, 59, 59, tzinfo=timezone.utc)


def _ensure_test_db(admin_url: str, test_url: str) -> tuple[str, bool]:
    from sqlalchemy.engine import make_url

    dbname = make_url(test_url).database
    if not dbname or not dbname.replace("_", "").isalnum():
        raise ValueError("APP_DATABASE_TEST_URL must use a simple database name")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    created = False
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("select 1 from pg_database where datname = :d"), {"d": dbname}
            ).scalar()
            if not exists:
                conn.execute(text(f'create database "{dbname}"'))
                created = True
    finally:
        admin.dispose()
    return dbname, created


def _drop_test_db(admin_url: str, dbname: str) -> None:
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            active = conn.execute(
                text("select count(*) from pg_stat_activity where datname = :d"),
                {"d": dbname},
            ).scalar_one()
            if active:
                warnings.warn(
                    f"Leaving temporary test database {dbname!r}: another client is connected",
                    RuntimeWarning,
                    stacklevel=2,
                )
                return
            conn.execute(text(f'drop database "{dbname}"'))
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def pg_engine() -> Generator[Engine, None, None]:
    dbname, created = _ensure_test_db(DATABASE_ADMIN_URL, TEST_DB_URL)
    engine = create_engine(TEST_DB_URL, future=True)
    try:
        Base.metadata.create_all(engine)
        # 口径库种子（与迁移 0001 同源）
        with engine.begin() as conn:
            conn.execute(
                text(
                    "insert into metric_calibers (id, code, version, name, definition) "
                    "values (:id, :code, :version, :name, :definition) on conflict (code) do nothing"
                ),
                [
                    {
                        "id": new_uuid(),
                        "code": c.code,
                        "version": c.version,
                        "name": c.name,
                        "definition": c.definition,
                    }
                    for c in CALIBERS
                ],
            )
        yield engine
    finally:
        engine.dispose()
        if created:
            _drop_test_db(DATABASE_ADMIN_URL, dbname)


@pytest.fixture()
def test_tx(pg_engine: Engine) -> Generator[Session, None, None]:
    """每个用例一个事务级会话：client 与 seed fixture 共享，结束回滚。"""
    maker = sessionmaker(bind=pg_engine, autoflush=False, expire_on_commit=False, future=True)
    conn = pg_engine.connect()
    trans = conn.begin()
    session = maker(bind=conn)
    yield session
    session.close()
    trans.rollback()
    conn.close()


@pytest.fixture()
def client(pg_engine: Engine, test_tx: Session) -> Generator[object, None, None]:
    funnel_cache.clear()

    def override_get_db():
        # 不 commit：种子数据在 test_tx 的外部事务里，commit 会把会话移出该事务，
        # 后续请求就看不到种子行（多请求用例 403 的根因）。测试只读，无需提交。
        yield test_tx

    from fastapi.testclient import TestClient

    from app.main import app

    app.dependency_overrides[app_db.get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _dt(day: str) -> datetime:
    return datetime.fromisoformat(day).replace(tzinfo=timezone.utc)


def _mk_opportunity(
    session: Session,
    name: str,
    demand_ref: str,
    demand_type: str,
    origin: str,
    staff_id: str | None,
    chain: list[tuple[str, str, str | None]],  # (stage, entered, left|None)
    first_response: str | None,
    lost_reason: str | None = None,
    deleted: str | None = None,
    site: str = "site-east",
    org: str = "org-demo",
):
    """建一个商机 + 成链的阶段事件（chain 按 entered 时间升序）。"""
    posted_at = _dt(chain[0][1])
    if first_response is not None and first_response < chain[0][1]:
        raise ValueError("first_response must be >= posted_at")
    from app.models.opportunity import Opportunity, OpportunityStageEvent

    opp = Opportunity(
        demand_ref=demand_ref,
        company_name=name,
        org_id=org,
        site_id=site,
        demand_type=demand_type,
        origin=origin,
        staff_id=staff_id,
        posted_at=posted_at,
        first_response_at=_dt(first_response) if first_response else None,
        lost_reason=lost_reason,
        created_by="test",
    )
    if deleted:
        opp.deleted_at = _dt(deleted)
    session.add(opp)
    session.flush()
    for stage, entered, left in chain:
        session.add(
            OpportunityStageEvent(
                opportunity_id=opp.id,
                org_id=org,
                site_id=site,
                stage=stage,
                entered_at=_dt(entered),
                left_at=_dt(left) if left else None,
                created_by="test",
            )
        )
    return opp


def _mk_match(session: Session, opp, status: str, matched: str, responded: str | None, site: str = "site-east", org: str = "org-demo"):
    from app.models.opportunity import MatchRecord

    m = MatchRecord(
        opportunity_id=opp.id,
        org_id=org,
        site_id=site,
        status=status,
        matched_at=_dt(matched),
        responded_at=_dt(responded) if responded else None,
        created_by="test",
    )
    session.add(m)
    return m


@pytest.fixture()
def seed_demo_site(test_tx: Session) -> dict:
    """固定的小型虚构站点（org-demo/site-east），手工可算，供验收 1/2/3 逐项核对。

    全部企业名与编号均为虚构。手工计算表见 tests/expected_values.md。
    """
    session = test_tx

    # ---- 期内进入各阶段与期末快照见 expected_values.md；此处逐条建商机 ----
    ops = {}
    # 商机1：8月发布，9月成交（期末快照 closed_won；期内无进入事件）
    ops["o1"] = _mk_opportunity(
        session, "云帆智造", "DMD-2026-0001", "supply_chain", "workbench", "staff-1",
        chain=[
            ("posted", "2026-08-12T09:00:00", "2026-08-13T09:00:00"),
            ("reviewing", "2026-08-13T09:00:00", "2026-08-14T09:00:00"),
            ("staff_followup", "2026-08-14T09:00:00", "2026-09-10T09:00:00"),
            ("offline_docking", "2026-09-10T09:00:00", "2026-09-20T09:00:00"),
            ("closed_won", "2026-09-20T09:00:00", None),
        ],
        first_response="2026-08-13T09:00:00",
    )
    # 商机2：9月发布，10-05 成交
    ops["o2"] = _mk_opportunity(
        session, "东湖新材料", "DMD-2026-0002", "tech_coop", "mini_program", "staff-2",
        chain=[
            ("posted", "2026-09-01T09:00:00", "2026-09-02T09:00:00"),
            ("reviewing", "2026-09-02T09:00:00", "2026-09-05T09:00:00"),
            ("staff_followup", "2026-09-05T09:00:00", "2026-09-25T09:00:00"),
            ("offline_docking", "2026-09-25T09:00:00", "2026-10-05T09:00:00"),
            ("closed_won", "2026-10-05T09:00:00", None),
        ],
        first_response="2026-09-02T09:00:00",
    )
    # 商机3：10-02 发布，10-28 成交
    ops["o3"] = _mk_opportunity(
        session, "南屿数字", "DMD-2026-0003", "venue", "ops_import", "staff-1",
        chain=[
            ("posted", "2026-10-02T09:00:00", "2026-10-03T09:00:00"),
            ("reviewing", "2026-10-03T09:00:00", "2026-10-08T09:00:00"),
            ("staff_followup", "2026-10-08T09:00:00", "2026-10-18T09:00:00"),
            ("offline_docking", "2026-10-18T09:00:00", "2026-10-28T09:00:00"),
            ("closed_won", "2026-10-28T09:00:00", None),
        ],
        first_response="2026-10-03T09:00:00",
    )
    # 商机4：10-05 发布，10-26 丢单（price）
    ops["o4"] = _mk_opportunity(
        session, "临江生物", "DMD-2026-0004", "supply_chain", "referral", "staff-3",
        chain=[
            ("posted", "2026-10-05T09:00:00", "2026-10-06T09:00:00"),
            ("reviewing", "2026-10-06T09:00:00", "2026-10-09T09:00:00"),
            ("staff_followup", "2026-10-09T09:00:00", "2026-10-20T09:00:00"),
            ("offline_docking", "2026-10-20T09:00:00", "2026-10-26T09:00:00"),
            ("closed_lost", "2026-10-26T09:00:00", None),
        ],
        first_response="2026-10-06T09:00:00",
        lost_reason="price",
    )
    # 商机5：9月发布，10-14 丢单（no_match）
    ops["o5"] = _mk_opportunity(
        session, "青梧设计", "DMD-2026-0005", "talent", "workbench", "staff-2",
        chain=[
            ("posted", "2026-09-15T09:00:00", "2026-09-16T09:00:00"),
            ("reviewing", "2026-09-16T09:00:00", "2026-09-20T09:00:00"),
            ("staff_followup", "2026-09-20T09:00:00", "2026-10-10T09:00:00"),
            ("offline_docking", "2026-10-10T09:00:00", "2026-10-14T09:00:00"),
            ("closed_lost", "2026-10-14T09:00:00", None),
        ],
        first_response="2026-09-16T09:00:00",
        lost_reason="no_match",
    )
    # 商机6：10-10 发布，10-19 丢单（budget）
    ops["o6"] = _mk_opportunity(
        session, "白鹭物流", "DMD-2026-0006", "venue", "ops_import", "staff-1",
        chain=[
            ("posted", "2026-10-10T09:00:00", "2026-10-11T09:00:00"),
            ("reviewing", "2026-10-11T09:00:00", "2026-10-12T09:00:00"),
            ("staff_followup", "2026-10-12T09:00:00", "2026-10-15T09:00:00"),
            ("offline_docking", "2026-10-15T09:00:00", "2026-10-19T09:00:00"),
            ("closed_lost", "2026-10-19T09:00:00", None),
        ],
        first_response="2026-10-11T09:00:00",
        lost_reason="budget",
    )
    # 商机7：10-20 发布，期末仍在审核中
    ops["o7"] = _mk_opportunity(
        session, "栖霞农业", "DMD-2026-0007", "tech_coop", "mini_program", "staff-2",
        chain=[
            ("posted", "2026-10-20T09:00:00", "2026-10-22T09:00:00"),
            ("reviewing", "2026-10-22T09:00:00", None),
        ],
        first_response="2026-10-22T09:00:00",
    )
    # 商机8：10-08 发布，期末仍在员工跟进中
    ops["o8"] = _mk_opportunity(
        session, "松岭能源", "DMD-2026-0008", "supply_chain", "workbench", "staff-3",
        chain=[
            ("posted", "2026-10-08T09:00:00", "2026-10-09T09:00:00"),
            ("reviewing", "2026-10-09T09:00:00", "2026-10-14T09:00:00"),
            ("staff_followup", "2026-10-14T09:00:00", None),
        ],
        first_response="2026-10-09T09:00:00",
    )
    # 商机9：10-12 发布，期末在线下对接
    ops["o9"] = _mk_opportunity(
        session, "云杉检测", "DMD-2026-0009", "talent", "referral", "staff-1",
        chain=[
            ("posted", "2026-10-12T09:00:00", "2026-10-13T09:00:00"),
            ("reviewing", "2026-10-13T09:00:00", "2026-10-16T09:00:00"),
            ("staff_followup", "2026-10-16T09:00:00", "2026-10-22T09:00:00"),
            ("offline_docking", "2026-10-22T09:00:00", None),
        ],
        first_response="2026-10-13T09:00:00",
    )
    # 商机10：10-25 发布，未分配员工，无首次响应，期末仍在 posted
    ops["o10"] = _mk_opportunity(
        session, "汀兰文化", "DMD-2026-0010", "venue", "ops_import", None,
        chain=[("posted", "2026-10-25T09:00:00", None)],
        first_response=None,
    )
    # 商机11：10-26 发布，未分配员工，期末在 reviewing
    ops["o11"] = _mk_opportunity(
        session, "榕城会展", "DMD-2026-0011", "tech_coop", "workbench", None,
        chain=[
            ("posted", "2026-10-26T09:00:00", "2026-10-27T09:00:00"),
            ("reviewing", "2026-10-27T09:00:00", None),
        ],
        first_response="2026-10-27T09:00:00",
    )
    # 商机12：10-15 发布，期末在线下对接
    ops["o12"] = _mk_opportunity(
        session, "南风咨询", "DMD-2026-0012", "supply_chain", "mini_program", "staff-2",
        chain=[
            ("posted", "2026-10-15T09:00:00", "2026-10-16T09:00:00"),
            ("reviewing", "2026-10-16T09:00:00", "2026-10-18T09:00:00"),
            ("staff_followup", "2026-10-18T09:00:00", "2026-10-24T09:00:00"),
            ("offline_docking", "2026-10-24T09:00:00", None),
        ],
        first_response="2026-10-16T09:00:00",
    )
    # 商机13：10-30 发布，无响应，期末仍在 posted
    ops["o13"] = _mk_opportunity(
        session, "凌云门窗", "DMD-2026-0013", "talent", "referral", "staff-3",
        chain=[("posted", "2026-10-30T09:00:00", None)],
        first_response=None,
    )
    # 商机14：10-18 发布，10-30 成交
    ops["o14"] = _mk_opportunity(
        session, "竹里茶室", "DMD-2026-0014", "venue", "workbench", "staff-1",
        chain=[
            ("posted", "2026-10-18T09:00:00", "2026-10-19T09:00:00"),
            ("reviewing", "2026-10-19T09:00:00", "2026-10-21T09:00:00"),
            ("staff_followup", "2026-10-21T09:00:00", "2026-10-26T09:00:00"),
            ("offline_docking", "2026-10-26T09:00:00", "2026-10-30T09:00:00"),
            ("closed_won", "2026-10-30T09:00:00", None),
        ],
        first_response="2026-10-19T09:00:00",
    )
    # 排除项15：软删除的商机（10 月发布过，不计入任何指标）
    ops["o15"] = _mk_opportunity(
        session, "已删除测试商", "DMD-2026-0015", "venue", "workbench", "staff-1",
        chain=[
            ("posted", "2026-10-05T09:00:00", "2026-10-06T09:00:00"),
            ("reviewing", "2026-10-06T09:00:00", None),
        ],
        first_response="2026-10-06T09:00:00",
        deleted="2026-10-20T00:00:00",
    )
    # 排除项16：11 月才发布（期外，不计入 2026-10 任何指标）
    ops["o16"] = _mk_opportunity(
        session, "十一月新商", "DMD-2026-0016", "talent", "referral", "staff-2",
        chain=[("posted", "2026-11-03T09:00:00", None)],
        first_response="2026-11-04T09:00:00",
    )
    session.flush()

    # ---- 匹配记录（匹配接受率口径：期内 responded 的 accepted/(accepted+rejected)）----
    _mk_match(session, ops["o1"], "accepted", "2026-09-08T09:00:00", "2026-09-10T09:00:00")  # 9月，不算
    _mk_match(session, ops["o2"], "rejected", "2026-09-28T09:00:00", "2026-10-02T09:00:00")  # 期内 rejected
    _mk_match(session, ops["o3"], "accepted", "2026-10-04T09:00:00", "2026-10-05T09:00:00")
    _mk_match(session, ops["o3"], "accepted", "2026-10-04T09:00:00", "2026-10-06T09:00:00")
    _mk_match(session, ops["o4"], "rejected", "2026-10-11T09:00:00", "2026-10-12T09:00:00")
    _mk_match(session, ops["o8"], "accepted", "2026-10-10T09:00:00", "2026-10-11T09:00:00")
    _mk_match(session, ops["o9"], "pending", "2026-10-25T09:00:00", None)  # pending 不参与
    _mk_match(session, ops["o14"], "accepted", "2026-10-22T09:00:00", "2026-10-22T09:00:00")
    _mk_match(session, ops["o14"], "accepted", "2026-10-22T09:00:00", "2026-10-23T09:00:00")
    _mk_match(session, ops["o14"], "rejected", "2026-10-22T09:00:00", "2026-10-24T09:00:00")
    _mk_match(session, ops["o7"], "pending", "2026-10-30T09:00:00", None)
    _mk_match(session, ops["o15"], "accepted", "2026-10-08T09:00:00", "2026-10-09T09:00:00")  # 软删除商机，不计
    session.flush()

    # ---- 有效连接桩表（模拟 S3-MATCH 侧数据；期末时点 active = 3）----
    def conn(a: str, b: str, connected: str, disconnected: str | None, site: str = "site-east", org: str = "org-demo"):
        from app.models.opportunity import PolarisConnection

        session.add(
            PolarisConnection(
                org_id=org,
                site_id=site,
                company_a_ref=a,
                company_b_ref=b,
                connected_at=_dt(connected),
                disconnected_at=_dt(disconnected) if disconnected else None,
                created_by="test",
            )
        )

    conn("云帆智造", "东湖新材料", "2026-08-01T09:00:00", None)  # active
    conn("南屿数字", "临江生物", "2026-09-15T09:00:00", None)  # active
    conn("青梧设计", "白鹭物流", "2026-09-20T09:00:00", "2026-10-15T09:00:00")  # 期内断开
    conn("汀兰文化", "榕城会展", "2026-11-05T09:00:00", None)  # 期后才连接
    conn("松岭能源", "云杉检测", "2026-10-20T09:00:00", None)  # active
    session.flush()

    # ---- 权限：会长只能取本会；admin 双站点；另一组织 ----
    session.add_all(
        [
            UserRole(user_id="user-head-east", org_id="org-demo", site_id="site-east", role="club_head", created_by="test"),
            UserRole(user_id="user-head-west", org_id="org-demo", site_id="site-west", role="club_head", created_by="test"),
            UserRole(user_id="user-head-north", org_id="org-other", site_id="site-north", role="club_head", created_by="test"),
            UserRole(user_id="user-admin-demo", org_id="org-demo", site_id="site-east", role="admin", created_by="test"),
            UserRole(user_id="user-admin-demo", org_id="org-demo", site_id="site-west", role="admin", created_by="test"),
        ]
    )
    session.flush()

    # site-west 放 1 条商机（跨站点隔离测试：site-east 的数字不能包含它）
    _mk_opportunity(
        session, "西站独有商", "DMD-2026-0021", "venue", "workbench", "staff-1",
        chain=[("posted", "2026-10-08T09:00:00", None)],
        first_response="2026-10-09T09:00:00",
        site="site-west",
    )
    session.flush()
    return {"opportunities": ops}


class FakeMatchClient:
    """验收 2 的 mock 客户端：固定返回值 + 调用参数记录。"""

    def __init__(self, value: int = 0):
        self.value = value
        self.calls: list[tuple[str, str, datetime]] = []

    def count_active_connections(self, db, org_id: str, site_id: str, as_of: datetime) -> int:
        self.calls.append((org_id, site_id, as_of))
        return self.value


@pytest.fixture()
def fake_match_client():
    return FakeMatchClient(value=0)


@pytest.fixture()
def client_with_fake_match(pg_engine: Engine, test_tx: Session, fake_match_client):
    """把 S3-MATCH 客户端替换成 FakeMatchClient 的 TestClient（get_db 覆盖同 client）。"""
    funnel_cache.clear()

    def override_get_db():
        yield test_tx  # 同上：不 commit

    from fastapi.testclient import TestClient

    from app import main as main_module
    from app.main import app

    app.dependency_overrides[app_db.get_db] = override_get_db
    app.dependency_overrides[main_module.get_match_client] = lambda: fake_match_client
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def week_start(dt: datetime) -> datetime:
    """周一 00:00 UTC（与 app.dash.metrics.week_buckets 同义，仅供测试脚本核对用）。"""
    return (dt - timedelta(days=dt.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
