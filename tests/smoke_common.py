"""bot 仓冒烟的公共地基：只有 bot 这一半需要的东西。

和面板仓的 `tests/smoke_common.py` 是「同一套断言风格、不同的依赖面」：

* 这里**没有** `db`、`settings`、`templates`、`agent`、`worker`、`monitor`、`notify`、`main`
  —— bot 仓里不存在这些模块（拆仓后它不持库凭据、不跑流水线），写进来就是 ImportError。
* bot 跟面板说话只有一个口：`app/bot/api_client.py` 的 `/v1`。冒烟要「造一条任务行」时
  打桩 `api_client.get/post`，不碰库。
* `check()` / `bump()` / `finish()` 与面板那份同名同义。
"""

from __future__ import annotations

import asyncio  # noqa: F401  —— 有的节自己 import，也有的节靠这里
import atexit
import base64  # noqa: F401
import hashlib  # noqa: F401
import inspect  # noqa: F401
import io  # noqa: F401
import json  # noqa: F401
import os
import re  # noqa: F401
import shutil  # noqa: F401
import sys
import tempfile  # noqa: F401
import threading  # noqa: F401
import time  # noqa: F401
import uuid  # noqa: F401
import zipfile  # noqa: F401
from datetime import datetime, timedelta, timezone  # noqa: F401
from pathlib import Path

R = Path(__file__).resolve().parent.parent
_R = R
sys.path.insert(0, str(R))

import jinja2  # noqa: E402,F401

from app.bot import api_client, bot_chat, bot_onebot, ingress as ingressmod, tasks_entry  # noqa: E402,F401
from app.bot import approval_remind  # noqa: E402,F401  —— B4：超时提醒
from app.bot import task_push  # noqa: E402,F401  —— B2：任务进展推送
from app.bot.tasks_entry import approval_code  # noqa: E402,F401

failures: list[str] = []
checks = 0


def check(ok: bool, message: str) -> bool:
    """一条断言：失败就把话说清楚（断言文本就是失败时的报告）。"""
    global checks
    checks += 1
    if not ok:
        failures.append(message)
        print(f"FAIL {message}")
    return bool(ok)


def bump(n: int) -> None:
    """纯静态断言（读源码、读配置）不经过 check()，用这个记数。"""
    global checks
    checks += int(n)


def rejects(fn, exc, what: str) -> bool:
    try:
        fn()
    except exc:
        return check(True, what)
    except Exception as problem:  # noqa: BLE001
        return check(False, f"{what}（抛的是 {type(problem).__name__}: {problem}）")
    return check(False, f"{what}（它没有拒绝）")


def finish(tail: str = "") -> None:
    """收口：有失败就非零退出（细节已经在 check() 里逐条打过）。"""
    if failures:
        print()
        print(f"FAIL  {len(failures)} 条 / {checks} checks")
        sys.exit(1)
    print()
    print(f"PASS  {checks} checks{tail}")


_QUOTA_KEY = "wat:bot:chatspend:"
_QUOTA_SAVED: dict[str, str | None] = {}


def _quota_client():
    return bot_chat._client()


def _save_quota() -> None:
    try:
        key = f"{_QUOTA_KEY}{datetime.now().strftime('%Y-%m-%d')}"
        _QUOTA_SAVED[key] = _quota_client().get(key)
    except Exception:  # noqa: BLE001  —— 没 Redis 就不还原，别拦住整份冒烟
        return


@atexit.register
def _restore_quota() -> None:
    if not _QUOTA_SAVED:
        return
    try:
        client = _quota_client()
        for key, value in _QUOTA_SAVED.items():
            if value is None:
                client.delete(key)
            else:
                client.set(key, value)
    except Exception:  # noqa: BLE001
        return


_save_quota()