"""配置全部从环境变量读取，不写死任何密钥或路径。见 .env.example。"""
import os


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


APP_ENV = _get("APP_ENV", "dev")

# 业务库连接串，例如：
# postgresql+psycopg://app_user:app_pass@127.0.0.1:5432/opportunity_funnel
DATABASE_URL = _get("APP_DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:5432/opportunity_funnel")

# 测试库管理连接串（pytest 的 conftest 用它建库/删库），只在测试环境用
DATABASE_ADMIN_URL = _get(
    "APP_DATABASE_ADMIN_URL",
    "postgresql+psycopg://postgres@127.0.0.1:5432/postgres",
)

HOST = _get("APP_HOST", "127.0.0.1")
PORT = int(_get("APP_PORT", "8000"))

# 聚合接口缓存 TTL（秒）。0 = 禁用（测试用）
DASH_CACHE_TTL_SECONDS = int(_get("APP_DASH_CACHE_TTL_SECONDS", "600"))

# S3-MATCH 对接：stub（默认，读桩表）| http（真实对接，需要 APP_MATCH_API_BASE_URL）
MATCH_CLIENT = _get("APP_MATCH_CLIENT", "stub")
MATCH_API_BASE_URL = _get("APP_MATCH_API_BASE_URL", "")
MATCH_API_TIMEOUT_SECONDS = float(_get("APP_MATCH_API_TIMEOUT_SECONDS", "5"))
