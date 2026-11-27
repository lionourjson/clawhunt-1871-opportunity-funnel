"""验收 2：有效连接数与 S3-MATCH 统计接口返回值一致（mock 断言）。

- FakeMatchClient 固定返回 42：响应里的有效连接数必须原样等于 42（原样透传，无二次计算）；
- 默认 stub 客户端：与 polaris_connections 桩表的手工计数一致（=3）；
- 成交数单独返回，不与有效连接数混同。
"""
import pytest

from tests.conftest import PERIOD, PERIOD_END

FUNNEL = "DASH_OPP_FUNNEL_STAGES"
CONN = "DASH_MATCH_ACTIVE_CONNECTIONS"
CLOSED = "DASH_OPP_CLOSED_WON"


def _get(client, **params):
    headers = {"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"}
    params = {"site_id": "site-east", "period": PERIOD, **params}
    resp = client.get("/api/dash/opportunity-funnel", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def test_effective_connections_is_mock_value_passthrough(client_with_fake_match, fake_match_client, seed_demo_site):
    """验收 2（mock 断言）：假客户端返回 42，响应必须原样是 42。"""
    fake_match_client.value = 42
    data = _get(client_with_fake_match)
    assert data["metrics"][CONN]["value"]["effective_connections"] == 42
    assert data["effective_connections_count"] == 42
    assert data["metrics"][CONN]["value"]["source"] == "S3-MATCH"
    # 客户端确实被调用，且参数是（org, site, period_end）
    assert fake_match_client.calls == [("org-demo", "site-east", PERIOD_END)]


def test_stub_client_matches_manual_polaris_count(client, seed_demo_site):
    """默认 stub 客户端：期末 active 连接 3 条（手工核对见 expected_values.md）。"""
    data = _get(client)
    assert data["metrics"][CONN]["value"]["effective_connections"] == 3
    assert data["effective_connections_count"] == 3


def test_closed_won_returned_separately_not_mixed(client, seed_demo_site):
    """工单原文：The number of transactions is returned separately and is not mixed
    with valid connections —— 两个独立字段、两个独立口径编码，数值互不影响。"""
    data = _get(client)
    # 字段分离：两个独立顶层字段
    assert "closed_won_count" in data
    assert "effective_connections_count" in data
    assert data["closed_won_count"] == 4
    assert data["effective_connections_count"] == 3
    # 口径分离：两个不同的 caliber 编码
    assert data["metrics"][CLOSED]["caliber_code"] == CLOSED
    assert data["metrics"][CONN]["caliber_code"] == CONN
    # 与漏斗第五阶段同口径：closed_won 快照 = 漏斗第 5 阶段计数
    stages = {s["stage"]: s["count"] for s in data["metrics"][FUNNEL]["value"]["stages"]}
    assert stages["closed_won"] == data["closed_won_count"]


def test_mock_value_does_not_change_funnel(client_with_fake_match, fake_match_client, seed_demo_site):
    """有效连接数换成 mock 值后，漏斗/成交数仍然来自本地数据集，互不混同。"""
    fake_match_client.value = 999
    data = _get(client_with_fake_match)
    assert data["effective_connections_count"] == 999
    assert data["closed_won_count"] == 4
    stages = {s["stage"]: s["count"] for s in data["metrics"][FUNNEL]["value"]["stages"]}
    assert stages["closed_won"] == 4


def test_client_from_env_selection(monkeypatch):
    """APP_MATCH_CLIENT 环境变量选择实现；http 未配 base_url 时报错（边界）。"""
    from app.match_client import HttpMatchStatsClient, StubMatchStatsClient, client_from_env

    monkeypatch.delenv("APP_MATCH_CLIENT", raising=False)
    monkeypatch.delenv("APP_MATCH_API_BASE_URL", raising=False)
    assert isinstance(client_from_env(), StubMatchStatsClient)

    monkeypatch.setenv("APP_MATCH_CLIENT", "http")
    with pytest.raises(ValueError):
        client_from_env()  # 未配置 APP_MATCH_API_BASE_URL
    monkeypatch.setenv("APP_MATCH_API_BASE_URL", "http://s3-match.internal")
    assert isinstance(client_from_env(), HttpMatchStatsClient)

    monkeypatch.setenv("APP_MATCH_CLIENT", "nonsense")
    with pytest.raises(ValueError):
        client_from_env()


def test_http_match_stats_client_passes_query_and_returns_count(monkeypatch):
    """HTTP 对接契约：请求参数和计数值原样按接口约定传递。"""
    from datetime import datetime, timezone

    import httpx

    from app.match_client import HttpMatchStatsClient

    seen = {}

    def fake_get(url, *, params, timeout):
        seen.update(url=url, params=params, timeout=timeout)
        return httpx.Response(
            200, json={"active_connections": 42}, request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    as_of = datetime(2026, 11, 1, 0, 0, 0, tzinfo=timezone.utc)
    client = HttpMatchStatsClient("http://match-stub", timeout_seconds=2.5)

    assert client.count_active_connections(None, "org-demo", "site-east", as_of) == 42
    assert seen == {
        "url": "http://match-stub/internal/stats/active-connections",
        "params": {
            "org_id": "org-demo",
            "site_id": "site-east",
            "as_of": as_of.isoformat(),
        },
        "timeout": 2.5,
    }


def test_http_match_stats_client_propagates_http_failure(monkeypatch):
    """S3-MATCH 非成功 HTTP 状态不被吞掉。"""
    import httpx

    from app.match_client import HttpMatchStatsClient

    def failed_get(url, **kwargs):
        return httpx.Response(503, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", failed_get)
    with pytest.raises(httpx.HTTPStatusError):
        HttpMatchStatsClient("http://match-stub").count_active_connections(
            None, "org-demo", "site-east", PERIOD_END
        )


def test_http_match_stats_client_propagates_timeout(monkeypatch):
    """依赖超时会传回调用方，避免伪造计数。"""
    import httpx

    from app.match_client import HttpMatchStatsClient

    def timeout_get(url, **kwargs):
        raise httpx.TimeoutException("mock timeout")

    monkeypatch.setattr(httpx, "get", timeout_get)
    with pytest.raises(httpx.TimeoutException):
        HttpMatchStatsClient("http://match-stub").count_active_connections(
            None, "org-demo", "site-east", PERIOD_END
        )


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [("http", 502), ("timeout", 504)],
)
def test_match_dependency_failures_return_error_envelope(
    client, seed_demo_site, failure, expected_status
):
    """聚合 API 将 MatchStatsClient 依赖错误转换为统一错误信封。"""
    import httpx

    from app.main import app, get_match_client

    class FailingMatchClient:
        def count_active_connections(self, *args):
            if failure == "http":
                request = httpx.Request("GET", "http://match-stub")
                response = httpx.Response(503, request=request)
                raise httpx.HTTPStatusError("upstream unavailable", request=request, response=response)
            raise httpx.ReadTimeout("mock timeout")

    app.dependency_overrides[get_match_client] = lambda: FailingMatchClient()
    response = client.get(
        "/api/dash/opportunity-funnel",
        headers={"X-Org-Id": "org-demo", "X-User-Id": "user-head-east"},
        params={"site_id": "site-east", "period": PERIOD},
    )

    assert response.status_code == expected_status
    body = response.json()
    assert body["code"] == expected_status
    assert isinstance(body["message"], str) and body["message"]
    assert body["data"] is None
