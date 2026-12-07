#!/usr/bin/env python3
"""对账：bot 实际调用的 `/v1` 端点 ⊆ 面板公布的清单。

面板那边有一份机器可读清单（`docs/v1-endpoints.json`，26 条），线上可以
`GET /v1/docs/v1-endpoints.json` 按名字取到（带 ETag，304 即没变）。它的语义边界见
面板仓 `docs/v1-manifest-for-bot.md`——那份文件也经 `/v1/docs` 同步到了本仓容器的
`/srv/docs-cache`，可以当参考。

这个脚本回答一个问题：**我调的每一条 `/v1` 路径，面板真的有吗？**
调错的表现是运行时 404，而且往往只在某条分支上才走到——所以要在发布前查一次。

用法（宿主或容器内都行，只要能连上面板）：

    SERVICE_TOKEN=... PANEL_BASE=http://app:8010 python3 scripts/check-v1-manifest.py
    python3 scripts/check-v1-manifest.py --manifest /srv/docs-cache/v1-endpoints.json
    python3 scripts/check-v1-manifest.py --manifest /tmp/v1.json --unused unused.json

`--unused unused.json` 打开第二个方向：清单里每条要么本仓有调用，要么在 `unused.json`
里写一句为什么故意不调（形如 `[{"method","path","why"}]`）。不打开时那一侧只打印参考。

退出码：0 全部对上；1 有本仓调用但清单里没有（要改代码或催面板），或开了 `--unused`
却没写说明；2 拿不到清单（连不上面板且没给 `--manifest`）——**2 不是通过**，别把它当绿。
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
# 前缀 `api_client.` 可省：`app/bot/api_client.py` 里的包装函数自己写的是 `get("/v1/...")`，
# 早先只认带前缀的写法，于是 10 条真调用被漏掉、平白多了 8 条「清单有但没调」。
CALL_RE = re.compile(
    r"""(?:api_client\.)?(get|post|get_raw)\(\s*f?["'](/v1/[^"']*)["']""")


def used_pairs(root: Path | None = None) -> dict[tuple[str, str], str]:
    """扫本仓代码里字面量的 `/v1` 调用，返回 调用 → 首个出现位置。

    动态拼的（`f"/v1/tasks/{tid}"`）保留占位符原样，由 `_matches()` 按段通配去对。
    """
    base = root or ROOT
    out: dict[tuple[str, str], str] = {}
    for path in sorted((base / "app").rglob("*.py")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in CALL_RE.finditer(line):
                # `get_raw` 是同一个 GET，只是不解析 JSON（文档正文/清单用）
                method = "GET" if m.group(1) == "get_raw" else m.group(1).upper()
                # 带 query 的调用按路径比：`/v1/kills?limit=200` 不是新端点
                out.setdefault((method, m.group(2).split("?", 1)[0]),
                               f"{path.relative_to(base)}:{lineno}")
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
    snapshot = ROOT / "docs" / "v1-endpoints.json"
    ap.add_argument(
        "--manifest",
        default=str(snapshot) if snapshot.exists() else None,
        help="本地清单文件（默认读本仓 docs/v1-endpoints.json 快照；没有就得联网）",
    )
    ap.add_argument("--base", default=os.environ.get("PANEL_BASE", "http://app:8010"))
    ap.add_argument("--unused", help="故意不调的条目说明（JSON 数组），给了就双向卡口")
    ap.add_argument("--root", default=str(ROOT), help="被扫的仓库根（默认本文件上一级）")
    args = ap.parse_args()
    root = Path(args.root).resolve()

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
    used = used_pairs(root)

    missing: list[tuple[str, str]] = []
    for method, path in sorted(used):
        if not any(method == dm and _matches(path, dp) for dm, dp in declared):
            missing.append((method, path))

    # 第二个方向：清单里有、本仓没调的，要么写进 unused.json，要么就是「没跟上」
    explained: set[tuple[str, str]] = set()
    if args.unused:
        try:
            raw = json.loads(Path(args.unused).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"unused.json 读不出来：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or not item.get("why"):
                print(f"unused.json 每条都要 method/path/why：{item!r}", file=sys.stderr)
                return 1
            explained.add((str(item.get("method") or "").upper(),
                           str(item.get("path") or "")))

    uncovered = sorted(d for d in declared
                       if not any(d[0] == um and _matches(up, d[1]) for um, up in used))
    unexplained = [d for d in uncovered if d not in explained]

    print(f"清单 {len(declared)} 条，本仓调用 {len(used)} 条")
    if missing:
        print("清单里没有（要改代码或催面板）：")
        for method, path in missing:
            print(f"  - {method} {path} @ {used[(method, path)]}")
    if uncovered:
        tail = "" if args.unused else "（仅供参考：没开 --unused）"
        print(f"清单里有、本仓没调 {len(uncovered)} 条{tail}：")
        for method, path in uncovered:
            mark = "已说明" if (method, path) in explained else "没说明"
            print(f"  - {method} {path}  [{mark}]")
    if missing:
        print(f"RESULT: FAIL（{len(missing)} 条本仓调用不在清单里）")
        return 1
    if args.unused and unexplained:
        print(f"RESULT: FAIL（{len(unexplained)} 条清单项既没调用也没在 unused.json 里说明）")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
