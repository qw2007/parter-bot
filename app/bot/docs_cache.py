"""把面板仓的 `docs/` 拉到本地，给 brain 当 `/docs` 用。

拆仓之后这份文档不再跟着 bot 仓走，而她又确实要读它（`brain/AGENTS.md:116` 写着
「可以读 `/docs/`，说事实时带出处」）。面板那边已经有只读口：

    GET /v1/docs            → {"items": [...8 份交接文档...], "files": [...65 份顶层 md + sha256]}
    GET /v1/docs/{name}     → 正文，带 etag / x-content-sha256，If-None-Match 命中回 304

所以这里只做三件事：比 sha256 决定要不要取、取回来原子落盘、删掉面板已经不存在的文件。

三条边界：

1. **只读面板给的清单**，不自己扫 `docs/`，也不接受清单外的名字（`_safe()` 挡 `..` 与绝对路径）。
2. **失败不改现状**：一次同步拿不到清单就保留上一份，绝不先清空再下载——她在此时说的话
   不该因为面板重启就变成「查不到」。
3. **写盘用临时文件 + `os.replace`**，免得她正好在这一刻 `read` 到半个文件。

缓存目录由 `BOT_DOCS_DIR` 指定（compose 里是 `/srv/docs-cache`，宿主 `./docs-cache`），
它**不进 git**：内容归面板，这里只是副本。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import api_client

log = logging.getLogger("uvicorn.error")

DEST = Path(os.environ.get("BOT_DOCS_DIR") or "/srv/docs-cache")
INTERVAL = float(os.environ.get("BOT_DOCS_SYNC_SECONDS") or 6 * 3600)

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.md$")

STATS: dict[str, object] = {"at": 0.0, "files": 0, "fetched": 0, "skipped": 0, "removed": 0, "error": ""}
_lock = threading.Lock()


def _safe(name: str) -> bool:
    """只接受 `docs/` 顶层的普通 .md 文件名（面板给的清单里也只有这种）。"""
    return bool(_NAME.match(name or "")) and ".." not in name and "/" not in name


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _local(name: str) -> Path:
    return DEST / name


def _write(name: str, data: bytes) -> None:
    path = _local(name)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def sync(force: bool = False) -> dict:
    """跑一次同步。返回这一次的读数（也写进 STATS 给 /health 看）。"""
    with _lock:
        try:
            listing = json.loads(api_client.get_raw("/v1/docs", timeout=20) or b"{}")
        except Exception as exc:  # 清单都拿不到就什么都不动
            STATS["error"] = f"{type(exc).__name__}: {exc}"
            log.warning("文档同步：拿不到清单，保留上一份（%s）", exc)
            return dict(STATS)

        files = (listing or {}).get("files") or []
        if not isinstance(files, list) or not files:
            STATS["error"] = "清单是空的"
            log.warning("文档同步：面板给的清单是空的，这次不动")
            return dict(STATS)

        try:
            DEST.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            STATS["error"] = f"建目录失败：{exc}"
            log.warning("文档同步：建 %s 失败（%s）", DEST, exc)
            return dict(STATS)

        fetched = skipped = 0
        problems: list[str] = []
        keep: set[str] = set()
        for row in files:
            name = str((row or {}).get("name") or "")
            if not _safe(name):
                log.warning("文档同步：跳过不安全的名字 %r", name)
                continue
            keep.add(name)
            want = str(row.get("sha256") or "")
            have = _local(name)
            if not force and have.is_file() and _sha(have.read_bytes()) == want:
                skipped += 1
                continue
            try:
                body = api_client.get_raw(f"/v1/docs/{name}", timeout=30)
            except Exception as exc:
                # 取正文失败也要进 STATS：只写日志的话，`/health` 会说「同步过了、0 份」，
                # 而这正是最难查的形态——面板好好的、她查不到文档。
                problems.append(f"取 {name} 失败：{exc}")
                log.warning("文档同步：取 %s 失败（%s），这份保留旧的", name, exc)
                continue
            if not body:
                log.warning("文档同步：%s 回来是空的，这份保留旧的", name)
                continue
            if want and _sha(body) != want:
                log.warning("文档同步：%s 的 sha256 与清单不一致，仍然落盘（下次会再比）", name)
            try:
                _write(name, body)
            except OSError as exc:
                # 目录属主不对是最常见的一种（容器 uid 10001 写宿主 root:755 的目录）。
                # 记进 problems，最后并进 STATS.error，`/health` 那条就会红——
                # 别让它只出现在日志里，那种错会静默持续好几天。
                problems.append(f"{name}: {exc.strerror or exc}")
                log.warning("文档同步：写 %s 失败（%s）", name, exc)
                continue
            fetched += 1

        if not keep:
            problems.append("清单里没有一个可用的文件名")

        removed = 0
        for old in DEST.glob("*.md"):
            if old.name not in keep:
                old.unlink(missing_ok=True)
                removed += 1

        STATS.update(
            at=time.time(), files=len(keep), fetched=fetched, skipped=skipped, removed=removed,
            error=("；".join(problems[:3]) + ("…" if len(problems) > 3 else "")) if problems else "",
        )
        if fetched or removed:
            log.info("文档同步：%s 份（取 %s / 跳过 %s / 删 %s）", len(keep), fetched, skipped, removed)
        return dict(STATS)


def state() -> dict:
    """给 /health 用：报缓存里有几份、最后同步什么时候、上次错在哪。"""
    files = sorted(p.name for p in DEST.glob("*.md")) if DEST.is_dir() else []
    at = float(STATS.get("at") or 0)
    stale = bool(at) and (time.time() - at) > INTERVAL * 2
    detail = f"本地 {len(files)} 份"
    if at:
        detail += f"，{int((time.time() - at) / 60)} 分钟前同步"
        if stale:
            detail += "（有点久了）"
    else:
        detail += "，还没同步过"
    if STATS.get("error"):
        detail += f"；上次错：{STATS['error']}"
    return {"ok": bool(files) and not STATS.get("error"), "detail": detail}


def _loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            sync()
        except Exception as exc:  # sync 自己已经兜了，这里只防万一
            log.warning("文档同步：循环里出错（%s）", exc)
        stop.wait(INTERVAL)


def start() -> threading.Event | None:
    """起一个后台线程：开机先同步一次，之后每 INTERVAL 秒一次。"""
    if os.environ.get("BOT_DOCS_SYNC", "1") in ("0", "false", "False"):
        return None
    stop = threading.Event()
    threading.Thread(target=_loop, args=(stop,), name="bot-docs", daemon=True).start()
    return stop


def main() -> int:
    """`python -m app.bot.docs_cache`：手动跑一次，打印读数。"""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(json.dumps(sync(force=True), ensure_ascii=False))
    return 0 if not STATS.get("error") else 1


if __name__ == "__main__":
    raise SystemExit(main())
