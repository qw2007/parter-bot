"""模板清单：先问面板，问不到用常量兜底。

拆仓前的实现是 `from .. import templates`——那是面板的流水线注册表（`contract`、
`hooks`、`commands`、`gates`、`registry` 一整串）。bot 只需要三件事：
「有哪些模板名」「这个模板的预算上限」「它有几个阶段」。

返回形状与面板的模板文档一致（`{"id", "name", "budget": {"usd"}, "stages": [...]}`），
因为 `tasks_entry` 是按面板那份写的：改这里比改调用方安全。

面板还没有 `GET /v1/templates`，所以这里先：① 有端点就用端点；② 没有就用
`DEFAULT_TEMPLATES` 兜底，预算一律 `DEFAULT_BUDGET`。等端点上线，删掉兜底即可。
"""

from __future__ import annotations

import os

from . import api_client

DEFAULT_TEMPLATES = ("default", "kaggle", "conflict")
DEFAULT_BUDGET = float(os.environ.get("BOT_TASK_DEFAULT_BUDGET") or 20.0)
# 兜底时的阶段列表没有实际用途（排阶段的是面板），但 `_template_or_error`
# 会把「没有阶段」当成坏模板，所以给一个非空列表。
FALLBACK_STAGES = ["goal", "design", "prototype", "dev", "eng", "deliver"]


def list_templates() -> list[str]:
    try:
        data = api_client.get("/v1/templates")
    except Exception:  # noqa: BLE001 —— 端点还没有时也要能用
        return list(DEFAULT_TEMPLATES)
    names = [str(n) for n in (data.get("templates") or []) if str(n).strip()]
    return names or list(DEFAULT_TEMPLATES)


def _usd(value, default: float) -> float:
    """面板的模板写 `budget: {usd: 20}`；也容忍直接给个数字。"""
    if isinstance(value, dict):
        value = value.get("usd")
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def load_template(name: str) -> dict:
    """返回面板形状的模板文档；查不到就抛，由调用方转成人话。"""
    try:
        data = api_client.get(f"/v1/templates/{name}")
    except Exception:  # noqa: BLE001
        if name not in DEFAULT_TEMPLATES:
            raise
        return {
            "id": name,
            "name": name,
            "budget": {"usd": DEFAULT_BUDGET},
            "stages": list(FALLBACK_STAGES),
        }
    if not isinstance(data, dict):
        raise ValueError(f"模板 {name} 的返回看不懂：{type(data).__name__}")
    return {
        "id": str(data.get("id") or data.get("name") or name),
        "name": str(data.get("name") or name),
        "budget": {"usd": _usd(data.get("budget"), DEFAULT_BUDGET)},
        "stages": data.get("stages") or list(FALLBACK_STAGES),
    }
