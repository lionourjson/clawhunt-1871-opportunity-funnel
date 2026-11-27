"""商机漏斗驾驶舱聚合接口（#1871 S3-DASH-011）。

GET /api/dash/opportunity-funnel?site_id=&period=&breakdown=staff|demand_type|origin&refresh=
- 权限：X-Org-Id + X-User-Id 请求头 + user_roles 表授权；用户在请求的 site_id
  没有授权行即 403（会长只能取本会数据）。org_id 从 X-Org-Id 头读，不在 URL 传。
- 响应统一信封：{"code", "message", "data", "meta"}；每个指标带 caliber_code +
  caliber_version（口径库 metric_calibers 表）。
- 有效连接数：只读 S3-MATCH 统计接口（app/match_client.py，stub|http 由环境变量选），
  原样透传；成交数单独返回，不与有效连接数混同。
- 缓存：进程内 TTL 缓存，默认 600 秒（APP_DASH_CACHE_TTL_SECONDS 可配，0 禁用），
  ?refresh=1 绕过缓存重算。
"""
import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dash.service import InvalidBreakdown, InvalidPeriod, get_funnel
from app.db import get_db
from app.match_client import MatchStatsClient, client_from_env
from app.models.user_role import UserRole

app = FastAPI(
    title="会员空间平台 · 商机漏斗驾驶舱聚合接口（FastAPI+SQLAlchemy2+PostgreSQL16）",
    version="1.0.0",
)


def _envelope(code: int, message: str, data=None, **meta) -> dict:
    body = {"code": code, "message": message, "data": data}
    if meta:
        body["meta"] = meta
    return body


@app.exception_handler(HTTPException)
async def http_exception_envelope(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=_envelope(exc.status_code, str(exc.detail)))


@app.exception_handler(RequestValidationError)
async def validation_exception_envelope(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content=_envelope(422, "validation error: " + str(exc.errors()[:3])))


@app.exception_handler(httpx.TimeoutException)
async def upstream_timeout_envelope(request: Request, exc: httpx.TimeoutException) -> JSONResponse:
    return JSONResponse(status_code=504, content=_envelope(504, "S3-MATCH statistics request timed out"))


@app.exception_handler(httpx.HTTPStatusError)
async def upstream_http_error_envelope(request: Request, exc: httpx.HTTPStatusError) -> JSONResponse:
    return JSONResponse(status_code=502, content=_envelope(502, "S3-MATCH statistics service returned an error"))


@app.exception_handler(InvalidPeriod)
async def invalid_period_envelope(request: Request, exc: InvalidPeriod) -> JSONResponse:
    return JSONResponse(status_code=400, content=_envelope(400, str(exc)))


@app.exception_handler(InvalidBreakdown)
async def invalid_breakdown_envelope(request: Request, exc: InvalidBreakdown) -> JSONResponse:
    return JSONResponse(status_code=400, content=_envelope(400, str(exc)))


def require_site_access(
    x_org_id: str = Header(..., min_length=1, max_length=64),
    x_user_id: str = Header(..., min_length=1, max_length=64),
    site_id: str = Query(..., min_length=1, max_length=64),
    db: Session = Depends(get_db),
) -> str:
    """权限依赖：用户必须在该 org + site 上有授权行（user_roles），否则 403。

    会长（club_head）每个站点只有自己的一行授权，因此只能取到本会数据。
    """
    row = db.scalar(
        select(UserRole).where(
            UserRole.user_id == x_user_id,
            UserRole.org_id == x_org_id,
            UserRole.site_id == site_id,
            UserRole.deleted_at.is_(None),
        )
    )
    if row is None:
        raise HTTPException(status_code=403, detail=f"user {x_user_id} has no access to site {site_id}")
    return site_id


def get_match_client() -> MatchStatsClient:
    """S3-MATCH 统计接口客户端（测试用 dependency_overrides 注入假客户端）。"""
    return client_from_env()


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/api/dash/opportunity-funnel")
def opportunity_funnel(
    refresh: bool = Query(False, description="绕过缓存重算"),
    period: str | None = Query(None, description="统计月份 YYYY-MM，缺省取数据集最近业务月份"),
    breakdown: str | None = Query(None, description="拆分维度：staff | demand_type | origin"),
    x_org_id: str = Header(..., min_length=1, max_length=64),
    site_id: str = Depends(require_site_access),
    db: Session = Depends(get_db),
    match_client: MatchStatsClient = Depends(get_match_client),
) -> dict:
    """商机漏斗驾驶舱聚合接口（口径版本随每个指标返回）。"""
    data, cached = get_funnel(
        db,
        org_id=x_org_id,
        site_id=site_id,
        period=period,
        breakdown=breakdown,
        match_client=match_client,
        refresh=refresh,
    )
    return _envelope(0, "ok", data, cached=cached)
