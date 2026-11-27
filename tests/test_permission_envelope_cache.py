"""权限依赖 + 统一信封 + 缓存 + 口径库一致性测试。"""
from concurrent.futures import ThreadPoolExecutor
import threading

from sqlalchemy import select

import app.dash.cache as cache_module
from app.dash.calibers import CALIBER_CODES, CALIBER_LIBRARY_VERSION
from app.models.caliber import MetricCaliber
from tests.conftest import PERIOD

URL = "/api/dash/opportunity-funnel"


def _headers(org="org-demo", user="user-head-east"):
    return {"X-Org-Id": org, "X-User-Id": user}


def test_authorized_user_gets_200(client, seed_demo_site):
    resp = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD})
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"]["site_id"] == "site-east"
    assert "cached" in body["meta"]


def test_user_without_role_on_site_gets_403_envelope(client, seed_demo_site):
    """会长只能取本会数据：user-head-west 在 site-east 无授权行 → 403 信封。"""
    resp = client.get(URL, headers=_headers(user="user-head-west"), params={"site_id": "site-east", "period": PERIOD})
    assert resp.status_code == 403
    body = resp.json()
    assert body["code"] == 403
    assert body["data"] is None
    assert "no access" in body["message"]


def test_user_from_other_org_gets_403(client, seed_demo_site):
    resp = client.get(
        URL,
        headers=_headers(org="org-other", user="user-head-north"),
        params={"site_id": "site-east", "period": PERIOD},
    )
    assert resp.status_code == 403


def test_admin_with_multi_site_roles_can_access_both(client, seed_demo_site):
    """admin 有 site-east/site-west 两行授权 → 两个站点都能取（跨站点隔离各自正确）。"""
    r1 = client.get(URL, headers=_headers(user="user-admin-demo"), params={"site_id": "site-east", "period": PERIOD})
    assert r1.status_code == 200
    assert r1.json()["data"]["closed_won_count"] == 4

    r2 = client.get(
        URL,
        headers=_headers(user="user-admin-demo"),
        params={"site_id": "site-west", "period": PERIOD},
    )
    assert r2.status_code == 200
    data2 = r2.json()["data"]
    # site-west 只有 1 条 posted 商机，且不混入 site-east 的数据
    stages = {s["stage"]: s["count"] for s in data2["metrics"]["DASH_OPP_FUNNEL_STAGES"]["value"]["stages"]}
    assert stages == {"posted": 1, "reviewing": 0, "staff_followup": 0, "offline_docking": 0, "closed_won": 0}
    assert data2["closed_won_count"] == 0


def test_missing_headers_get_422_envelope(client, seed_demo_site):
    resp = client.get(URL, params={"site_id": "site-east", "period": PERIOD})  # 无 X-Org-Id/X-User-Id
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == 422
    assert body["data"] is None


def test_site_id_length_limit_accepts_64_and_rejects_65(client, seed_demo_site):
    boundary = client.get(
        URL,
        headers=_headers(),
        params={"site_id": "s" * 64, "period": PERIOD},
    )
    too_long = client.get(
        URL,
        headers=_headers(),
        params={"site_id": "s" * 65, "period": PERIOD},
    )
    # 64 chars passes request validation (then fails site authorization); 65 is rejected.
    assert boundary.status_code == 403
    assert too_long.status_code == 422
    assert too_long.json()["code"] == 422


def test_cache_hit_and_refresh(client, seed_demo_site):
    """第二次请求 cached=true；?refresh=1 绕过缓存 cached=false。"""
    r1 = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD})
    assert r1.json()["meta"]["cached"] is False
    r2 = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD})
    assert r2.json()["meta"]["cached"] is True
    assert r2.json()["data"] == r1.json()["data"]
    r3 = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD, "refresh": True})
    assert r3.json()["meta"]["cached"] is False
    assert r3.json()["data"] == r1.json()["data"]


def test_cache_key_includes_breakdown(client, seed_demo_site):
    """缓存 key 含 breakdown：staff 与 demand_type 各自缓存，不串数据。"""
    r_staff = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD, "breakdown": "staff"})
    r_type = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD, "breakdown": "demand_type"})
    assert r_type.json()["meta"]["cached"] is False  # 不同 key，未命中 staff 的缓存
    r_staff2 = client.get(URL, headers=_headers(), params={"site_id": "site-east", "period": PERIOD, "breakdown": "staff"})
    assert r_staff2.json()["meta"]["cached"] is True
    assert r_staff2.json()["data"]["metrics"]["DASH_OPP_BREAKDOWN"]["value"]["dimension"] == "staff"


def test_ttl_cache_enforces_capacity_and_evicts_least_recently_used():
    cache = cache_module.TTLCache(ttl_seconds=60, max_entries=2)
    cache.put(("org", "site", "2026-10", None), "first")
    cache.put(("org", "site", "2026-11", None), "second")

    assert cache.get(("org", "site", "2026-10", None)) == "first"
    cache.put(("org", "site", "2026-12", None), "third")

    assert len(cache._store) == 2
    assert cache.get(("org", "site", "2026-10", None)) == "first"
    assert cache.get(("org", "site", "2026-11", None)) is None
    assert cache.get(("org", "site", "2026-12", None)) == "third"


def test_ttl_cache_rejects_invalid_capacity():
    import pytest

    with pytest.raises(ValueError, match="max_entries must be positive"):
        cache_module.TTLCache(ttl_seconds=60, max_entries=0)


def test_ttl_cache_expiry_does_not_delete_concurrent_refresh(monkeypatch):
    """过期 get 与并发 put 串行化，旧值清理不能删除新缓存。"""
    cache = cache_module.TTLCache(ttl_seconds=1)
    key = ("org-demo", "site-east", "2026-10", None)
    cache._store[key] = (1.0, "old")

    reader_entered = threading.Event()
    writer_attempted = threading.Event()
    writer_done = threading.Event()
    writer_was_done_during_reader = []

    def controlled_monotonic():
        if threading.current_thread().name.startswith("cache-reader"):
            reader_entered.set()
            assert writer_attempted.wait(timeout=2)
            writer_was_done_during_reader.append(writer_done.is_set())
        return 2.0

    monkeypatch.setattr(cache_module.time, "monotonic", controlled_monotonic)

    def refresh():
        writer_attempted.set()
        cache.put(key, "new")
        writer_done.set()

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="cache-reader") as pool:
        reader = pool.submit(cache.get, key)
        assert reader_entered.wait(timeout=2)
        # Give the writer its own thread name while it waits for the cache lock.
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="cache-writer") as writer_pool:
            writer = writer_pool.submit(refresh)
            assert reader.result(timeout=2) is None
            writer.result(timeout=2)

    assert writer_was_done_during_reader == [False]
    assert cache.get(key) == "new"


def test_metric_calibers_table_matches_registry(test_tx):
    """口径库表（迁移 0001 种子）与 CALIBERS 一一对应，版本 = v1.0.0。"""
    rows = test_tx.execute(select(MetricCaliber.code, MetricCaliber.version)).all()
    table = dict(rows)
    assert set(table) == set(CALIBER_CODES)
    assert all(v == "v1.0.0" for v in table.values())


def test_every_metric_in_response_carries_caliber_code_and_version(client, seed_demo_site):
    headers = _headers()
    resp = client.get(URL, headers=headers, params={"site_id": "site-east", "period": PERIOD, "breakdown": "origin"})
    metrics = resp.json()["data"]["metrics"]
    assert set(metrics) == set(CALIBER_CODES) - {"DASH_OPP_BREAKDOWN"} | {"DASH_OPP_BREAKDOWN"}
    for code, payload in metrics.items():
        assert payload["caliber_code"] == code
        assert payload["caliber_version"] == "v1.0.0"
    assert resp.json()["data"]["caliber_library_version"] == CALIBER_LIBRARY_VERSION
