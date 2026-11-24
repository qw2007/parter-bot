"""余额不够时，单独叫一声。

`/health` 会把 `deepseek` 那条标红，但红只存在于「打开页面看一眼」的人眼里；
这一条走 QQ 直发，按天去重——同一天不会因为监控线程每轮都扫而刷屏。

**为什么不并进 `proactive.tick()` 那套闸**：那套闸管的是「她要主动说话」的额度
（每天几条、免打扰、静音）。余额告警是运维消息，被「夜里别吵」挡掉才是坏事；
所以这里只借它的发信通道，不借它的限额。

**为什么不重复查余额**：`health.deepseek()` 背后是 `brain GET /balance`（60 秒缓存），
所以每轮 tick 调一次的实际代价接近于零。
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Callable

from . import bot_onebot, health, proactive, redis_client

log = logging.getLogger("uvicorn.error")

#: 事件类型。`bot.` 前缀是 `/v1/events` 允许的那几类之一（见 app/bus.py）。
KIND = "bot.balance.low"

#: 占座键按天走：`wat:bot:balance:2026-11-24`。
KEY = "wat:bot:balance:"

#: 26 小时，跨过零点还能挡住「刚发完又到第二天零点」的重复。
TTL_SECONDS = 26 * 3600


def _claim(key: str, ttl: int) -> bool:
    """占座：真 Redis 的 `SET NX`，第一次返回 True。"""
    client = redis_client.client()
    return bool(client.set(key, "1", nx=True, ex=ttl))


def _text(info: dict) -> str:
    detail = str(info.get("detail") or "余额不对")
    return (
        f"[warn] DeepSeek 余额不够了：{detail}。"
        "充上之后她自己就恢复了，这条不用回。"
    )


def maybe_alert(claim: Callable[[str, int], bool] | None = None) -> dict:
    """余额低于底线时发一条；同一天只发一次。

    返回 `{ok, alerted, detail}`：`alerted=True` 表示这一轮真发出去了。
    `claim` 只为测试可注入——真实现是 Redis 的 `SET NX`。
    """
    info = health.deepseek()
    if info.get("ok"):
        return {"ok": True, "alerted": False, "detail": "余额够"}

    floor = health.floor_cny()
    if floor <= 0:
        # 阈值填 0 是明说「别拿余额烦我」，这条通道整个关掉。
        return {"ok": True, "alerted": False,
                "detail": "余额告警关着（BOT_BALANCE_MIN_CNY=0）"}

    key = KEY + datetime.now().strftime("%Y-%m-%d")
    claim = claim or _claim
    try:
        first = claim(key, TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001
        # 占不了座就别发：宁可漏一条，也不要在 Redis 抖动时刷屏。
        log.warning("余额告警占座失败，这一轮不发：%s: %s", type(exc).__name__, exc)
        return {"ok": False, "alerted": False,
                "detail": f"{type(exc).__name__}: {exc}"}
    if not first:
        return {"ok": True, "alerted": False, "detail": "今天已经叫过了"}

    text = _text(info)
    try:
        bot_onebot.send(
            os.environ.get("NAPCAT_API_URL", ""),
            os.environ.get("NAPCAT_TOKEN", ""),
            proactive._ev(proactive.owner()),
            text,
        )
    except Exception as exc:  # noqa: BLE001
        # 发不出去就把座还回去，下一轮还有机会。
        try:
            redis_client.client().delete(key)
        except Exception:  # noqa: BLE001
            pass
        log.warning("余额告警没发出去：%s: %s", type(exc).__name__, exc)
        return {"ok": False, "alerted": False,
                "detail": f"{type(exc).__name__}: {exc}"}

    log.warning("余额告警已发：%s", info.get("detail"))
    return {"ok": True, "alerted": True, "detail": str(info.get("detail") or "")}


__all__ = ["KIND", "KEY", "TTL_SECONDS", "maybe_alert"]
