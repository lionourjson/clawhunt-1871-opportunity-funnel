# #1871 [S3-DASH-011] Opportunity Funnel Dashboard Aggregation API

FastAPI + SQLAlchemy 2 + Alembic + **PostgreSQL 16** implementation of the
member-space platform's opportunity funnel dashboard aggregation endpoint
(Stage III · Management Cockpit).

**Endpoint**: `GET /api/dash/opportunity-funnel?site_id=&period=&breakdown=staff|demand_type|origin&refresh=`

All data is **fictitious** (companies like 云帆智造 / 东湖新材料, demand refs
`DMD-2026-xxxx`, staff ids `staff-1..3` are all invented for this deliverable).
No real customer name, no real personal or business information. All
configuration is read from environment variables (see `.env.example`). No
third-party SDK that sends data overseas is used. Time durations are stored as
integer seconds; there are no monetary fields in this order.

---

## 1. Acceptance criteria — item-by-item mapping

The original acceptance criteria (from the work order) are quoted verbatim,
each with implementation, verification and boundary notes.

### 1.1 "The quantity and conversion rate of the five stages on the fictional data set are consistent with manual calculation (test)"

- **Implementation**
  - Stage snapshot: `app/dash/metrics.py` — `_stage_snapshot_counts()` /
    `funnel_stages()` (snapshot before `period_end_exclusive`: event with
    `entered_at < period_end_exclusive` and `left_at IS NULL OR left_at >=
    period_end_exclusive`; opportunity `posted_at < period_end_exclusive`, not soft-deleted).
  - Conversion rates: `funnel_conversion()` (period-entry based: entered
    next-stage events / entered previous-stage events within
    `[period_start, period_end_exclusive)`, 4-decimal rounding, `null` when denominator
    is 0).
  - Five-stage codes and names: `app/dash/calibers.py` — `FUNNEL_STAGES`
    (`posted` 发布的需求 → `reviewing` 待审核或审核中 → `staff_followup`
    员工跟进中 → `offline_docking` 线下对接 → `closed_won` 成交记录).
- **Verification** — `tests/test_acceptance1_funnel.py` against the
  hand-checkable dataset in `tests/conftest.py::seed_demo_site` (16
  opportunities). Expected values are derived by hand in
  `tests/expected_values.md`. Real run (PostgreSQL 16.10):

  ```
  $ .venv/Scripts/pytest.exe -q --tb=short -ra --strict-markers
  40 passed, 1 warning in 1.31s
  ```

  Key assertions that passed:
  - `test_funnel_stage_counts_match_manual`: `{posted: 2, reviewing: 2,
    staff_followup: 1, offline_docking: 2, closed_won: 4}`
  - `test_conversion_rates_match_manual`: `posted→reviewing 0.8182` (9/11),
    `reviewing→staff_followup 0.7778` (7/9), `staff_followup→offline_docking
    1.0` (7/7), `offline_docking→closed_won 0.4286` (3/7)
  - `test_stage_avg_stay_match_manual`: posted 96,000 s (9 events),
    reviewing 259,200 s (7), staff_followup 752,914 s (7), offline_docking
    547,200 s (6), closed_won `null` (0 completed — terminal stage)
- **Boundary** — `period_end_exclusive` is the first instant of the following
  month; timestamp filters use `< period_end_exclusive`. The boundary test
  includes a record at `23:59:59.500000` and excludes one exactly at next
  month `00:00:00` (`test_month_end_fractional_second_is_included_and_next_month_start_excluded`).
  Soft-deleted opportunity (`o15`, deleted mid-period) and a period-after
  opportunity (`o16`, posted 2026-11-03) are excluded from every caliber
  (`test_soft_deleted_and_future_opportunities_excluded`); an empty
  month returns all-zero stages with `null` rates/median
  (`test_empty_period_returns_zero_stage_counts`); terminal-stage
  opportunities remain in their terminal stage at later snapshots
  (`test_default_period_uses_latest_posted_month`).

### 1.2 "The number of valid connections is consistent with the S3-MATCH count interface return value (mock assertion)"

- **Implementation** — `app/match_client.py`: `MatchStatsClient` protocol +
  two implementations:
  - `StubMatchStatsClient` (default, `APP_MATCH_CLIENT=stub`): reads the
    `polaris_connections` stub table that *simulates S3-MATCH's own database*
    (exclusive month boundary: `connected_at < as_of` and
    `disconnected_at IS NULL OR disconnected_at >= as_of`).
  - `HttpMatchStatsClient` (`APP_MATCH_CLIENT=http`): real integration point —
    `GET {APP_MATCH_API_BASE_URL}/internal/stats/active-connections?org_id=&site_id=&as_of=`,
    response `{"active_connections": <int>}`.
  - `app/dash/service.py::build_funnel_data` passes the client's return value
    through **unchanged** (`effective_connections`), no secondary calculation.
- **Verification** — `tests/test_acceptance2_mock.py`:
  - `test_effective_connections_is_mock_value_passthrough`: a `FakeMatchClient`
    fixed to return 42 is injected via FastAPI dependency override; the
    response contains exactly 42 and the recorded call args are
    `("org-demo", "site-east", period_end)` — the mock assertion.
  - `test_stub_client_matches_manual_polaris_count`: stub path returns 3 on the
    fictional dataset (hand-counted in `tests/expected_values.md`).
- **Boundary** — `closed_won_count` (4) and `effective_connections_count` (3)
  are separate top-level fields backed by two distinct caliber codes;
  `test_closed_won_returned_separately_not_mixed` and
  `test_mock_value_does_not_change_funnel` (mock 999 does not perturb funnel or
  closed-won values). `APP_MATCH_CLIENT=http` without a base URL raises
  `ValueError` (`test_client_from_env_selection`).

### 1.3 "The sum of the groups in the three split dimensions is equal to the total number (test)"

- **Implementation** — `app/dash/metrics.py::breakdown()` (dimension
  `staff | demand_type | origin`; empty `staff_id` goes to the `unassigned`
  group; each group returns the five stage counts + `closed_lost`).
- **Verification** — `tests/test_acceptance3_breakdown.py`:
  - `test_breakdown_group_sums_equal_totals[staff|demand_type|origin]`: for
    each dimension, the per-stage sum over groups equals the ungrouped funnel
    totals (2/2/1/2/4) and the `closed_lost` sum equals 3.
  - Manual group values verified: staff groups `staff-1/2/3/unassigned`,
    demand-type groups `supply_chain/tech_coop/venue/talent`, origin groups
    `workbench/mini_program/ops_import/referral`.
- **Boundary** — no `breakdown` parameter → `DASH_OPP_BREAKDOWN` metric is
  omitted (`test_no_breakdown_param_omits_breakdown_metric`); invalid
  dimension → HTTP 400 envelope (`test_invalid_breakdown_returns_400_envelope`).

---

## 2. Scope of the work order — item-by-item mapping

| # | Work-order requirement (paraphrased) | Where | Evidence |
|---|---|---|---|
| 1 | `GET /api/dash/opportunity-funnel?site_id=&period=&breakdown=...` | `app/main.py` | smoke + `tests/test_permission_envelope_cache.py::test_authorized_user_gets_200` |
| 2 | Five stage counts (posted / reviewing / staff follow-up / offline docking / closed-won) | `app/dash/metrics.py::funnel_stages` | `test_funnel_stage_counts_match_manual` |
| 3 | Adjacent-stage conversion rates | `app/dash/metrics.py::funnel_conversion` | `test_conversion_rates_match_manual` |
| 4 | Average stay duration per stage | `app/dash/metrics.py::stage_avg_stay` | `test_stage_avg_stay_match_manual` |
| 5 | Active connections (Polaris, from S3-MATCH count API) | `app/match_client.py` + `app/dash/service.py` | `test_effective_connections_is_mock_value_passthrough`, `test_stub_client_matches_manual_polaris_count` |
| 6 | 12-week trend | `app/dash/metrics.py::trend_posted_12w` / `trend_closed_won_12w` | `test_trend_posted_12w_match_manual`, `test_trend_closed_won_12w_match_manual` (weeks 2026-08-10 … 2026-10-26, Monday starts; values `[1,0,0,1,0,1,0,1,3,3,2,2]` posted / `[0,0,0,0,0,1,0,0,1,0,0,2]` closed-won) |
| 7 | Matching acceptance rate | `app/dash/metrics.py::acceptance_rate` | `test_acceptance_rate_match_manual` (accepted 5 / rejected 3 / rate 0.625) |
| 8 | Median demand response time | `app/dash/metrics.py::response_time_median` | `test_response_time_median_match_manual` (86,400 s, n=9) |
| 9 | Distribution of lost-deal reasons | `app/dash/metrics.py::lost_reasons` | `test_lost_reasons_match_manual` (budget/no_match/price ×1) |
| 10 | Grouped results by breakdown dimension | `app/dash/metrics.py::breakdown` | `test_breakdown_*` (acceptance 3) |
| 11 | Transactions returned separately, not mixed with valid connections | `app/dash/service.py` (`closed_won_count` vs `effective_connections_count`) | `test_closed_won_returned_separately_not_mixed` |
| 12 | Data read only from S3-MATCH (interface stub first) | `app/match_client.py` | stub + http client tests; integration points below |
| 13 | Numbers by caliber-library code | `app/dash/calibers.py` + `metric_calibers` table | `test_metric_calibers_table_matches_registry`, every metric carries `caliber_code`/`caliber_version` |
| 14 | Unified response envelope | `app/main.py::_envelope` + exception handlers | `test_authorized_user_gets_200`, 400/403/422 and MatchStats 502/504 envelope tests |
| 15 | Permission dependency | `app/main.py::require_site_access` + `user_roles` table | `test_user_without_role_on_site_gets_403_envelope`, `test_user_from_other_org_gets_403`, `test_admin_with_multi_site_roles_can_access_both`, `test_missing_headers_get_422_envelope` |
| 16 | Cache | `app/dash/cache.py` (in-process TTL and bounded LRU capacity, `APP_DASH_CACHE_TTL_SECONDS`, `APP_DASH_CACHE_MAX_ENTRIES`, `?refresh=1` bypass) | `test_cache_hit_and_refresh`, `test_cache_key_includes_breakdown`, `test_ttl_cache_enforces_capacity_and_evicts_least_recently_used` |
| 17 | Aggregation API code | whole `app/` package | this repository |
| 18 | Caliber-library calculator registry | `app/dash/registry.py` (startup check: every caliber code has a calculator) | import-time validation; `tests/test_permission_envelope_cache.py::test_metric_calibers_table_matches_registry` |
| 19 | Fictional dataset and tests | `tests/conftest.py` (16 opportunities + matches + connections), `scripts/seed_demo.py` | 46 tests passed in the latest full-suite run |
| 20 | OpenAPI documentation snippet | `scripts/dump_openapi.py` → `docs/openapi-opportunity-funnel.json` | file present (5,288 bytes, paths `/healthz`, `/api/dash/opportunity-funnel`) |

---

## 3. Quick start

Requirements: Python 3.11+ (tested on 3.14.3), PostgreSQL 16 (tested on
16.10). No other services required.

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt   # Windows; on Linux use .venv/bin/python

# environment (all config from env vars — see .env.example)
export APP_DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:5432/opportunity_funnel"
export APP_DATABASE_ADMIN_URL="postgresql+psycopg://postgres@127.0.0.1:5432/postgres"
export APP_DATABASE_TEST_URL="postgresql+psycopg://postgres@127.0.0.1:5432/opportunity_funnel_test"

# schema (alembic) + fictional dataset
createdb opportunity_funnel            # or: CREATE DATABASE opportunity_funnel;
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe scripts/seed_demo.py

# run
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8307
curl -H "X-Org-Id: org-demo" -H "X-User-Id: user-head-east" \
  "http://127.0.0.1:8307/api/dash/opportunity-funnel?site_id=site-east&period=2026-10"

# tests (conftest creates the dedicated test DB if absent, and drops it only if this run created it;
# an existing DB is preserved)
.venv/Scripts/python.exe -m pytest -q
```

An authorized request requires the `X-Org-Id` and `X-User-Id` headers and a
matching row in `user_roles` for the requested `site_id` (403 otherwise).
Seeded identities: `user-head-east` → org-demo/site-east (club_head),
`user-admin-demo` → org-demo site-east+site-west (admin).

---

## 4. Verification records

Initial delivery verification used Python 3.14.3 and PostgreSQL 16.10. The
full PostgreSQL-backed suite at that commit passed after adding explicit HTTP
MatchStatsClient request, failure, timeout, and concurrent cache coverage:

```
$ .venv/Scripts/pytest.exe -q --tb=short -ra --strict-markers
40 passed, 1 warning in 1.31s
```

The warning was Starlette's deprecation warning for
`anyio.abc.BlockingPortal`. For the month-end boundary rework, the relevant
funnel and MatchStatsClient tests were rerun with:

```
$ python -m pytest -q tests/test_acceptance1_funnel.py tests/test_acceptance2_mock.py --tb=short -ra
22 passed, 1 warning in 1.32s
```

Before the cache capacity change, a full-suite run used:

```
$ python -m pytest -q
44 passed, 1 warning in 1.75s
```

The warning is Starlette's deprecation warning about using `httpx` with
`starlette.testclient`. The test files are `test_acceptance1_funnel.py`,
`test_acceptance2_mock.py`, `test_acceptance3_breakdown.py`, and
`test_permission_envelope_cache.py`.

After adding a configurable cache capacity and least-recently-used eviction,
the full suite was rerun from the repository root:

```
$ python -m pytest -q
46 passed, 1 warning in 1.57s
```

The additional cache tests check eviction at capacity and reject a zero-entry
limit. The cache defaults to a maximum of 10000 entries; set
`APP_DASH_CACHE_MAX_ENTRIES` to tune it. Expired entries are removed during
insertions, and the configured limit still bounds live entries.

Alembic was exercised against a dedicated empty PostgreSQL database with this
sequence: `upgrade head` → `downgrade base` → `upgrade head`. All three
commands completed successfully. `python -m compileall -q app tests scripts` also
completed successfully.

Uvicorn smoke run against a separately seeded fictional dataset:

```
GET /healthz                                  -> {"ok":true}
GET /api/dash/opportunity-funnel?...period=2026-10 -> code=0, cached=false
  stages: posted 2, reviewing 2, staff_followup 1, offline_docking 2, closed_won 4
  conversion: 0.8182 / 0.7778 / 1.0 / 0.4286
  closed_won_count=4, effective_connections_count=3 (separate fields)
second identical request                     -> meta {"cached": true}
?breakdown=staff                              -> groups staff-1/2/3/unassigned; per-stage sums match totals
```

The HTTP MatchStatsClient contract is verified with mocked responses, including
successful count passthrough, non-success status propagation, and timeout
propagation. No live S3-MATCH service was available or contacted.

Dependencies pinned in `requirements.txt`: fastapi 0.118.0, uvicorn[standard]
0.37.0, sqlalchemy 2.0.44, alembic 1.16.5, psycopg[binary] 3.2.10,
pydantic 2.12.3, pytest 8.4.2, httpx 0.28.1.

---

## 5. Caliber catalog (single source: `app/dash/calibers.py`)

| caliber_code | meaning | key fields |
|---|---|---|
| `DASH_OPP_FUNNEL_STAGES` | five-stage snapshot at period_end | `stages[].count` |
| `DASH_OPP_FUNNEL_CONVERSION` | adjacent-stage conversion (period-entry based) | `conversion_rates[].rate` |
| `DASH_OPP_STAGE_AVG_STAY` | average stay per stage (completed stays in period) | `stages[].avg_stay_seconds`, `completed_events` |
| `DASH_MATCH_ACTIVE_CONNECTIONS` | Polaris active connections from S3-MATCH | `effective_connections`, `source="S3-MATCH"` |
| `DASH_OPP_TREND_POSTED_12W` | 12-week posted trend (Monday weeks) | `weeks[].posted` |
| `DASH_OPP_TREND_CLOSED_WON_12W` | 12-week closed-won trend | `weeks[].closed_won` |
| `DASH_MATCH_ACCEPTANCE_RATE` | accepted/(accepted+rejected) among matches responded in period | `rate`, counts |
| `DASH_OPP_RESPONSE_TIME_MEDIAN` | median first-response latency (seconds) | `median_response_seconds`, `sample_size` |
| `DASH_OPP_LOST_REASONS` | lost-deal reason distribution (period) | `reasons[]`, `lost_total` |
| `DASH_OPP_CLOSED_WON` | closed-won snapshot (returned separately) | `closed_won` |
| `DASH_OPP_BREAKDOWN` | grouped snapshot (breakdown param present) | `groups[].stages` |

Response envelope: `{"code": 0, "message": "ok", "data": {...}, "meta":
{"cached": bool}}`; errors use the same envelope with HTTP 400/403/404/422. MatchStats
HTTP status failures map to 502 and timeouts map to 504, also using this envelope.
Every metric in `data.metrics` carries `caliber_code` + `caliber_version`
(from the `metric_calibers` table, seeded by migration 0001 from
`app/dash/calibers.py`).

---

## 6. Integration points (dependencies on other work orders)

| Dependency | This order uses | Real integration change |
|---|---|---|
| S3-MATCH (supply/demand, matching, opportunities) | `MatchStatsClient` protocol; stub client reads the local `polaris_connections` stub table | Set `APP_MATCH_CLIENT=http` and `APP_MATCH_API_BASE_URL` to the S3-MATCH base URL; implement `GET /internal/stats/active-connections` returning `{"active_connections": int}`. Also replace the local `opportunities`/`opportunity_stage_events`/`match_records` tables with S3-MATCH-owned data (read-only) — the SQL in `app/dash/metrics.py` stays unchanged if the table/column names are kept. |
| Redis (unified tech agreement) | Not used in this order; cache is an in-process TTL map (`app/dash/cache.py`) with the same key semantics, bounded by `APP_DASH_CACHE_MAX_ENTRIES` (default 10000) and evicted by least-recently-used order | Swap `TTLCache.get/put` for Redis GET/SET; the service layer does not change. |
| Cockpit frontend (S3-DASH family) | JSON contract above + `docs/openapi-opportunity-funnel.json` | Mount this FastAPI app or import the router; keep the `X-Org-Id`/`X-User-Id` header contract. |

`period` defaults to the latest business month found in the dataset (max
`posted_at`); invalid `period` (including year 0000 or a month whose exclusive
end cannot be represented) or `breakdown` value → HTTP 400 envelope.

## 7. Constraints compliance

- Fictitious data only; no real customer names anywhere in code, seed or docs.
- No keys or secrets in the repo; all configuration via environment variables
  (`.env.example` documents every variable).
- No monetary fields in this order; durations stored as integer seconds.
- Soft delete (`deleted_at`) is respected by every caliber; multi-tenant
  isolation by `org_id`/`site_id` on every query; permission via `user_roles`.
- Migration includes a `downgrade()` (alembic `downgrade base` verified).
- Tests run against **real PostgreSQL 16** (no SQLite anywhere).
