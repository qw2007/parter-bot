"""bot 侧的事件出口：写事件走面板的 `POST /v1/events`，不再 import 面板的 db。

拆仓前它是 `from . import db`——bot 虽无 `DATABASE_URL`，代码里却一直加载着面板的
数据层。现在这条依赖断掉：写事件是一次 HTTP，失败只记日志（事件是观察手段，
不该反过来把回复搞挂）。

进程内订阅还留着（同一进程里的消费者用它），但它**只在 bot 进程内有效**：
跨进程的任务推送走面板 → `POST /api/bot/task-push` 的那座桥。
"""

from __future__ import annotations

import logging
import time

from .bot import api_client

log = logging.getLogger("uvicorn.error")

PREFIXES = ("bot.", "group.", "whitelist.")
_SUBSCRIBERS: list[tuple[object, tuple[str, ...] | None]] = []
_STATS = {"published": 0, "delivered": 0, "failed": 0}


def subscribe(fn, kinds=None) -> None:
    _SUBSCRIBERS.append((fn, tuple(kinds) if kinds else None))
    _STATS.setdefault("subscribers", len(_SUBSCRIBERS))


def _wanted(kind: str, filters: tuple[str, ...] | None) -> bool:
    return filters is None or any(kind == f or kind.startswith(f) for f in filters)


def publish(kind: str, *, client_id: str | None = None, **payload) -> int:
    if "kind" in payload:
        raise TypeError("payload 里不许叫 kind（那是位置参数）")
    _STATS["published"] += 1
    event_id = 0
    if kind.startswith(PREFIXES):
        body = {"kind": kind, "payload": payload}
        if client_id:
            body["client_id"] = client_id
        try:
            data = api_client.post("/v1/events", body, idempotent=bool(client_id))
            event_id = int((data or {}).get("id") or 0)
        except Exception as exc:  # noqa: BLE001
            _STATS["failed"] += 1
            log.warning("事件没写成（%s）：%s", kind, exc)
    for fn, filters in list(_SUBSCRIBERS):
        if not _wanted(kind, filters):
            continue
        try:
            fn(event_id, kind, payload)
            _STATS["delivered"] += 1
        except Exception:  # noqa: BLE001
            _STATS["failed"] += 1
            log.warning("订阅方处理 %s 时炸了", kind, exc_info=True)
    return event_id


def stats() -> dict:
    return {**_STATS, "subscribers": len(_SUBSCRIBERS), "ts": time.time()}


def reset() -> None:
    _SUBSCRIBERS.clear()
    for key in ("published", "delivered", "failed"):
        _STATS[key] = 0
