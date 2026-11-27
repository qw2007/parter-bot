"""bot 的两条健康探针（`/health` 里叫 `napcat` 与 `bot`）。

为什么这两条必须属于 bot 而不是主系统：它们的判据完全是 QQ 通道的语义
（`get_login_info` 的 retcode、最后一次 OneBot 上报的时间），主系统只需要
知道「有个组件叫 napcat」——名字与探测逻辑跟着 bot 走，拆包后一起消失。
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.request


log = logging.getLogger("uvicorn.error")


def napcat() -> dict:
    """QQ 通道到底能不能收消息。

    为什么必须单独一条：NapCat 掉登录态时，它的 OneBot HTTP 服务**根本不监听**，
    app 的 /health 却照样是 ok（依赖都在），容器 `Up`、`docker compose ps` 也漂亮。
    结果就是「bot 不理人」永远不会被发现——2026-10-26、10-28、10-30 三次重启都这样。

    判据只看 `get_login_info` 的 retcode 与 user_id：能返回这两个值才叫登录着。
    """
    base = (os.environ.get("NAPCAT_API_URL") or "").strip()
    if not base:
        return {"ok": True, "detail": "没配 NAPCAT_API_URL（QQ 通道没开，不算故障）"}
    token = os.environ.get("NAPCAT_TOKEN") or ""
    req = urllib.request.Request(
        base.rstrip("/") + "/get_login_info",
        headers={"Authorization": "Bearer " + token} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.load(resp)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": (
            "连不上/没登录（%s: %s）。恢复：ssh -N -L 6099:127.0.0.1:6099 开 WebUI 扫码，"
            "或从 `docker compose logs napcat | grep 二维码解码URL` 取那张码"
            % (type(exc).__name__, str(exc)[:120]))}
    info = data.get("data") or {}
    if int(data.get("retcode") or 0) != 0 or not info.get("user_id"):
        return {"ok": False, "detail": "NapCat 说没登录：retcode=%s %s" % (
            data.get("retcode"), str(data.get("message") or "")[:100])}
    return {"ok": True, "detail": "已登录 %s（%s）" % (
        info.get("user_id"), info.get("nickname") or "")}


def _ts_of(value):
    """`events.ts` 从 `/v1` 过来是字符串；库里直读是 datetime。两种都认。"""
    if value is None:
        return None
    if hasattr(value, "timestamp"):
        return value
    try:
        from datetime import datetime

        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def report() -> dict:
    """最后一次 QQ 上报距今多久 +（拆进程后）bot 容器有没有降级。

    只走 `/v1/events`：A4 之后 bot 不再持有数据库凭据，读不到就如实说读不到。

    两件事必须都做：**自己的心跳**与**看一眼 bot 容器的 `deps`**。早先写成
    「没有上报就 return」，于是容器整个没起来 / 白名单空表这些更严重的情况
    反而看不见——「没有坏消息」不等于「好消息」。
    """
    ok = True
    detail = "还没收到过上报（通道没开过）"
    try:
        from . import api_client

        rows = api_client.events(limit=500, kind="bot.report")
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail = "读不到上报记录（/v1）：%s" % str(exc)[:120]
    else:
        stamps = [_ts_of(r.get("ts")) for r in rows]
        stamps = [t for t in stamps if t]
        last = max(stamps) if stamps else None
        if last is not None:
            age_h = (time.time() - last.timestamp()) / 3600.0
            limit = float(os.environ.get("BOT_REPORT_MAX_AGE_H") or 48)
            ok = age_h <= limit
            detail = "最后一次上报 %.1f 小时前" % age_h

    # 拆进程之后，主系统的 /health 还要替人看一眼 bot 容器：它的 /health 里
    # 有 `deps`（白名单空表、群设置沿用旧值）。这里只做「读一眼、并进 detail」，
    # 判据留在 bot 容器自己那边，免得两份判定各说各话。
    base = (os.environ.get("BOT_HEALTH_URL") or "").strip()
    if base:
        try:
            with urllib.request.urlopen(base.rstrip("/") + "/health", timeout=3) as resp:
                remote = json.load(resp)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": "%s；连不上 bot 容器（%s: %s）" % (
                detail, type(exc).__name__, str(exc)[:100])}
        comps = remote.get("components") or {}
        deps = comps.get("deps") or {}
        if deps.get("ok") is False:
            ok = False
            detail = "%s；bot 容器降级：%s" % (detail, str(deps.get("detail") or "")[:200])
        if remote.get("ok") is False:
            ok = False
    return {"ok": ok, "detail": detail}


def stt() -> dict:
    """语音转文字的服务（compose 里的 `stt`）在不在。

    为什么它得单独报一条：它坏掉的表现是「语音消息她听不懂/当没听到」，
    消息照收、日志照写、没有任何一处会红——只有这条会。
    """
    base = (os.environ.get("STT_URL") or "").rstrip("/")
    if not base:
        return {"ok": True, "detail": "没配 STT_URL（语音转文字没开，不算故障）"}
    try:
        with urllib.request.urlopen(base + "/health", timeout=5) as resp:
            data = json.load(resp)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": (
            "连不上转写服务（%s: %s）：她听不了语音消息，表现是「没听懂」。"
            "查 `docker compose -f docker-compose.bot.yml logs stt`"
            % (type(exc).__name__, str(exc)[:120]))}
    ok = bool(data.get("ok", True))
    return {"ok": ok, "detail": "在（模型%s）" % ("已加载" if data.get("loaded") else "未加载")}


#: 阈值的缓存：`_value` 会走一次 `/v1/bot/settings`，而 `/health` 每 30 秒被拉一次。
_FLOOR: dict[str, float] = {"at": float("-inf"), "value": 10.0}
_FLOOR_TTL = 60.0


def floor_cny(now: float | None = None) -> float:
    """余额底线（元）：`/bot` 页面的开关优先（库 → env → 出厂 10）。

    为什么不在进程启动时把环境变量读一次就完：页面上的「存」会让人觉得当场生效，
    而那样的实现只有重启才动。这里读一次缓存 60 秒——`/health` 被轮询也不至于
    每次多一条 HTTP。

    **0 或负数 = 关掉余额这条线**（不报红、不告警）：有钱没钱是运维自己盯的事。
    """
    at = time.monotonic() if now is None else now
    if at - _FLOOR["at"] < _FLOOR_TTL:
        return _FLOOR["value"]

    raw = (os.environ.get("BOT_BALANCE_MIN_CNY") or "10").strip()
    try:
        from . import bot_panel

        value, _source = bot_panel._value("BOT_BALANCE_MIN_CNY", raw)
        raw = (value or raw).strip()
    except Exception as exc:  # noqa: BLE001
        log.warning("读 BOT_BALANCE_MIN_CNY 失败，按 env/出厂走：%s: %s",
                    type(exc).__name__, exc)

    try:
        floor = float(raw)
    except ValueError:
        floor = 10.0
    _FLOOR["at"] = at
    _FLOOR["value"] = floor
    return floor


def deepseek() -> dict:
    """她的脑子还有没有钱（DeepSeek 余额）。

    为什么必须单列一条：余额耗尽的表现是「所有回复都变成失败话术」，与模型故障、
    网络故障、key 被吊销长得一模一样——等用户先发现「她答不上来」，已经花掉一轮排障。
    阈值 `BOT_BALANCE_MIN_CNY`（默认 10 元）：低于它算 degraded，但别的东西不受影响。

    读的是 brain 的 `GET /balance`（key 只存在 brain 容器里，这里不复制一份）：
    brain 自己没通时返回 ok=True 并指路——那是 `brain` 组件的红，不该在这一条重复报。
    """
    from . import brain

    data = brain.balance()
    if not data:
        return {"ok": True, "detail": "读不到余额（brain 没通，另见 brain 那条）"}
    if data.get("ok") is False:
        return {"ok": False, "detail": "DeepSeek 查不动：%s" % (data.get("detail") or "未知原因")}
    total = float(data.get("total") or 0.0)
    currency = data.get("currency") or "CNY"
    floor = floor_cny()
    if not data.get("available", True):
        return {"ok": False, "detail": "账户不可用（余额 %s %s）" % (total, currency)}
    if floor <= 0:
        return {"ok": True, "detail": "余额 %s %s（余额告警关着）" % (total, currency)}
    if total < floor:
        return {"ok": False, "detail": "余额 %s %s，低于阈值 %s，快没钱说话了" % (total, currency, floor)}
    return {"ok": True, "detail": "余额 %s %s（阈值 %s）" % (total, currency, floor)}


def gsv() -> dict:
    """千夏音色（compose 里的 `gsv`）。坏掉的表现是「她换成微软音色」，不报错。"""
    from .. import gsv as gsv_mod

    try:
        return gsv_mod.probe()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": "%s: %s" % (type(exc).__name__, str(exc)[:120])}


#: 守卫状态文件（宿主 cron 写、容器只读）。字段与面板侧对齐：`{at, ok, hits, took_seconds}`。
GUARD_STATE = (os.environ.get("BOT_GUARD_STATE") or "/srv/guard/state.json").strip()
#: 超过这么久没跑就报「已经 N 小时没跑」——扫描停了比扫出问题更危险（看起来一直是绿的）。
GUARD_STALE_HOURS = 26.0


def guard() -> dict:
    """隐私守卫上次扫描的结果（`scripts/guard.sh` 写、宿主 cron 跑）。

    为什么这条要进 `/health`：`pii-scan.sh` 只在自己被跑过的时候才发现问题，
    而「没人跑」与「跑了没问题」在页面上长得一模一样。把最后一次的时间摊开，
    才发现「已经 3 天没扫过」——这正是审计里最容易烂掉的一类绿灯。
    """
    from pathlib import Path

    path = Path(GUARD_STATE)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": False, "detail": "还没跑过守卫扫描（%s 不存在，宿主 cron 装了吗）" % GUARD_STATE}
    except (OSError, ValueError) as exc:
        return {"ok": False, "detail": "读不了守卫状态：%s: %s" % (type(exc).__name__, str(exc)[:100])}
    if not isinstance(raw, dict):
        return {"ok": False, "detail": "守卫状态不是对象（%s）" % type(raw).__name__}

    at = raw.get("at")
    try:
        stamp = float(at)
    except (TypeError, ValueError):
        return {"ok": False, "detail": "守卫状态没有可解析的 at：%r" % (at,)}
    age_h = max(0.0, (time.time() - stamp) / 3600.0)
    try:
        hits = int(raw.get("hits") or 0)
    except (TypeError, ValueError):
        hits = -1
    took = raw.get("took_seconds")
    took_txt = ("，用时 %ss" % took) if took not in (None, "") else ""

    if age_h > GUARD_STALE_HOURS:
        return {"ok": False,
                "detail": "守卫扫描已经 %.0f 小时没跑了（阈值 %.0f 小时）——这期间是盲的"
                          % (age_h, GUARD_STALE_HOURS)}
    if hits < 0:
        return {"ok": False, "detail": "守卫状态里的 hits 不是数字：%r" % (raw.get("hits"),)}
    if hits:
        first = raw.get("first") or ""
        return {"ok": False,
                "detail": "上次扫描 %.0f 小时前命中 %d 处%s%s"
                          % (age_h, hits, ("：" + str(first)[:80]) if first else "", took_txt)}
    return {"ok": True, "detail": "上次扫描 %.0f 小时前，干净%s" % (age_h, took_txt)}
