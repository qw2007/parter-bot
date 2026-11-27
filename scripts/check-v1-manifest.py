#!/usr/bin/env python3
"""对账：bot 实际调用的 `/v1` 端点 ⊆ 面板公布的清单。

面板那边有一份机器可读清单（`docs/v1-endpoints.json`，25 条），线上可以
`GET /v1/docs/v1-endpoints.json` 按名字取到（带 ETag，304 即没变）。它的语义边界见
面板仓 `docs/v1-manifest-for-bot.md`——那份文件也经 `/v1/docs` 同步到了本仓容器的
`/srv/docs-cache`，可以当参考。

这个脚本回答一个问题：**我调的每一条 `/v1` 路径，面板真的有吗？**
调错的表现是运行时 404，而且往往只在某条分支上才走到——所以要在发布前查一次。

用法（宿主或容器内都行，只要能连上面板）：

    SERVICE_TOKEN=... PANEL_BASE=http://app:8010 python3 scripts/check-v1-manifest.py
    python3 scripts/check-v1-manifest.py --manifest /srv/docs-cache/v1-endpoints.json

退出码：0 全部对上；1 有本仓调用但清单里没有（要改代码或催面板）；2 拿不到清单
（连不上面板且没给 `--manifest`）——**2 不是通过**，别把它当绿。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALL_RE = re.compile(r"""api_client\.(get|post|get_raw)\(\s*f?["'](/v1/[^"']*)["']""")


def used_pairs() -> set[tuple[str, str]]:
    """扫本仓代码里字面量的 `/v1` 调用。动态拼的（`f"/v1/tasks/{tid}"`）会留下来，
    由 `_matches()` 用前缀规则去对——所以这里保留原样，不做归一化。"""
    out: set[tuple[str, str]] = set()
    for path in sorted((ROOT / "app").rglob("*.py")):
        for m in CALL_RE.finditer(path.read_text(encoding="utf-8")):
            # `get_raw` 是同一个 GET，只是不解析 JSON（文档正文/清单用）
            method = "GET" if m.group(1) == "get_raw" else m.group(1).upper()
            out.add((method, m.group(2)))
    return out


def fetch_manifest(base: str, token: str) -> list[dict]:
    req = urllib.request.Request(base.rstrip("/") + "/v1/docs/v1-endpoints.json",
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read())


PLACEHOLDER = re.compile(r"\{[^}]*\}")


def _segments(path: str) -> list[str]:
    return [s for s in path.strip("/").split("/") if s]


def _matches(used: str, declared: str) -> bool:
    """按段比：`{...}` 占位符两边都算通配。

    只比前缀是不行的——`/v1/tasks/{id}` 与 `/v1/tasks/{id}/docs` 是两条不同的路由，
    前缀规则会把后者当成前者。
    """
    u, d = _segments(used), _segments(declared)
    if len(u) != len(d):
        return False
    for a, b in zip(u, d):
        if a == b:
            continue
        if PLACEHOLDER.fullmatch(a) or PLACEHOLDER.fullmatch(b):
            continue
        return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", help="本地清单文件（离线核对用）")
    ap.add_argument("--base", default=os.environ.get("PANEL_BASE", "http://app:8010"))
    args = ap.parse_args()

    if args.manifest:
        rows = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("SERVICE_TOKEN", "").strip()
        if not token:
            print("拿不到清单：没给 --manifest，也没有 SERVICE_TOKEN", file=sys.stderr)
            return 2
        try:
            rows = fetch_manifest(args.base, token)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            print(f"拿不到清单：{type(exc).__name__}: {exc}（--base={args.base}）",
                  file=sys.stderr)
            return 2

    declared = {(str(e.get("method") or "").upper(), str(e.get("path") or ""))
                for e in rows if isinstance(e, dict)}
    used = used_pairs()

    missing: list[tuple[str, str]] = []
    for method, path in sorted(used):
        if not any(method == dm and _matches(path, dp) for dm, dp in declared):
            missing.append((method, path))

    unused = sorted(d for d in declared
                    if not any(d[0] == um and _matches(up, d[1]) for um, up in used))

    print(f"清单 {len(declared)} 条，本仓调用 {len(used)} 条")
    if missing:
        print("清单里没有（要改代码或催面板）：")
        for method, path in missing:
            print(f"  - {method} {path}")
    if unused:
        print(f"清单里有、本仓没调（仅供参考，{len(unused)} 条）：")
        for method, path in unused:
            print(f"  - {method} {path}")
    if missing:
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
