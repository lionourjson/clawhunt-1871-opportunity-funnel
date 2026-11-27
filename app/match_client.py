"""S3-MATCH 统计接口客户端（依赖工单 S3-MATCH：接口桩先行，真实对接只换配置）。

工单口径：有效连接数（北极星指标）只读 S3-MATCH 的统计接口，本服务不做二次计算。
本文件定义统一接口 MatchStatsClient 与两个实现：

- HttpMatchStatsClient：真实对接点。GET
    {APP_MATCH_API_BASE_URL}/internal/stats/active-connections?org_id=&site_id=&as_of=
  响应 JSON：{"active_connections": <int>}。需要 APP_MATCH_API_BASE_URL 环境变量。
- StubMatchStatsClient：接口桩。读本仓库的 polaris_connections 桩表（模拟 S3-MATCH
  自己的库），按排他 as_of 上界统计（connected_at < as_of 且
  disconnected_at 为空或 >= as_of）的记录数。

选择：环境变量 APP_MATCH_CLIENT = stub（默认）| http。测试注入假客户端用
app.main.get_match_client 的 dependency override（tests/test_acceptance2_mock.py）。
"""
import os
from datetime import datetime
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.opportunity import PolarisConnection
from app.models.base import soft_delete_filter


class MatchStatsClient(Protocol):
    """S3-MATCH 统计接口的统一接口。"""

    def count_active_connections(self, db: Session, org_id: str, site_id: str, as_of: datetime) -> int: ...


class StubMatchStatsClient:
    """接口桩：读 polaris_connections 桩表（模拟 S3-MATCH 侧数据）。"""

    def count_active_connections(self, db: Session, org_id: str, site_id: str, as_of: datetime) -> int:
        n = db.scalar(
            select(func.count())
            .select_from(PolarisConnection)
            .where(
                PolarisConnection.org_id == org_id,
                PolarisConnection.site_id == site_id,
                soft_delete_filter(PolarisConnection),
                PolarisConnection.connected_at < as_of,
                (PolarisConnection.disconnected_at.is_(None))
                | (PolarisConnection.disconnected_at >= as_of),
            )
        )
        return int(n or 0)


class HttpMatchStatsClient:
    """真实对接实现：调 S3-MATCH 的 HTTP 统计接口。"""

    def __init__(self, base_url: str | None = None, timeout_seconds: float = 5.0):
        self.base_url = (base_url or os.environ.get("APP_MATCH_API_BASE_URL", "")).rstrip("/")
        if not self.base_url:
            raise ValueError("APP_MATCH_API_BASE_URL is required for HttpMatchStatsClient")
        self.timeout_seconds = timeout_seconds

    def count_active_connections(self, db: Session, org_id: str, site_id: str, as_of: datetime) -> int:
        import httpx  # 延迟导入：stub 模式不依赖 httpx

        resp = httpx.get(
            f"{self.base_url}/internal/stats/active-connections",
            params={"org_id": org_id, "site_id": site_id, "as_of": as_of.isoformat()},
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        return int(data["active_connections"])


def client_from_env() -> MatchStatsClient:
    kind = os.environ.get("APP_MATCH_CLIENT", "stub").strip().lower()
    if kind == "http":
        return HttpMatchStatsClient()
    if kind == "stub":
        return StubMatchStatsClient()
    raise ValueError(f"APP_MATCH_CLIENT must be 'stub' or 'http', got {kind!r}")
