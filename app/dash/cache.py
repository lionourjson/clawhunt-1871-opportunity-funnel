"""进程内 TTL 缓存（默认 10 分钟，与驾驶舱其他聚合接口一致）。

key = (org_id, site_id, period, breakdown)。TTL 从环境变量 APP_DASH_CACHE_TTL_SECONDS
读，0 表示禁用（测试用）。工单统一技术协议里的 Redis 在本单不引入：
缓存是纯进程内的 key->value 表，上 Redis 时把 TTLCache 换成 Redis GET/SET 即可
（README 集成点里有说明）。
"""
import os
import threading
import time


class TTLCache:
    def __init__(self, ttl_seconds: int):
        self.ttl_seconds = ttl_seconds
        self._store: dict[tuple, tuple[float, object]] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.ttl_seconds > 0

    def get(self, key: tuple):
        if not self.enabled:
            return None
        with self._lock:
            hit = self._store.get(key)
            if hit is None:
                return None
            expires_at, value = hit
            if time.monotonic() >= expires_at:
                self._store.pop(key, None)
                return None
            return value

    def put(self, key: tuple, value: object) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._store[key] = (time.monotonic() + self.ttl_seconds, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


def default_ttl_seconds() -> int:
    return int(os.environ.get("APP_DASH_CACHE_TTL_SECONDS", "600"))


funnel_cache = TTLCache(default_ttl_seconds())
