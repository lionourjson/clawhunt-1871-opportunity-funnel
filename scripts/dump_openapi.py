"""导出 OpenAPI 文档片段（交付物：OpenAPI documentation snippets）。

    python scripts/dump_openapi.py docs/openapi-opportunity-funnel.json

输出 docs/ 下的 JSON：完整 OpenAPI 3.1 文档（info + /api/dash/opportunity-funnel
+ /healthz 的 path/item schema）。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402


def main() -> None:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/openapi-opportunity-funnel.json")
    spec = app.openapi()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OpenAPI spec written to {out_path} ({out_path.stat().st_size} bytes)")
    print("paths:", ", ".join(spec["paths"]))


if __name__ == "__main__":
    main()
