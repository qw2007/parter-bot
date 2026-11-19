"""带外令牌比较：与面板 `app/bot_push.token_ok()` 同一套（constant-time）。

拆仓后 bot 不再 import 面板的 `bot_push`——那个模块里的「把任务推送打给
bot 容器」是面板的事，bot 侧只需要「这个头对不对」。
"""

from __future__ import annotations

import hmac
import os


def token_ok(sent: str) -> bool:
    want = os.environ.get("BOT_TOKEN") or ""
    if not want or not sent:
        return False
    return hmac.compare_digest(sent, want)
