"""模板清单：先问面板，问不到用常量兜底。

拆仓前的实现是 `from .. import templates`——那是面板的流水线注册表（`contract`、
`hooks`、`commands`、`gates`、`registry` 一整串）。bot 只需要两件事：
「有哪些模板名」和「这个模板的预算上限」。

面板还没有 `GET /v1/templates`，所以这里先：① 有端点就用端点；② 没有就用
`DEFAULT_TEMPLATES` 兜底，预算一律 `DEFAULT_BUDGET`。等端点上线，删掉兜底即可。
"""

from __future__ import annotations

import os

from . import api_client

DEFAULT_TEMPLATES = ("default", "kaggle", "conflict")
DEFAULT_BUDGET = float(os.environ.get("BOT_TASK_DEFAULT_BUDGET") or 20.0)


def list_templates() -> list[str]:
    try:
        data = api_client.get("/v1/templates")
    except Exception:  # noqa: BLE001 —— 端点还没有时也要能用
        return list(DEFAULT_TEMPLATES)
    names = [str(n) for n in (data.get("templates") or []) if str(n).strip()]
    return names or list(DEFAULT_TEMPLATES)


def load_template(name: str) -> dict:
    """返回 `{"name", "budget", "stages": [...]}`；查不到就抛，由调用方转成人话。"""
    try:
        data = api_client.get(f"/v1/templates/{name}")
    except Exception:  # noqa: BLE001
        if name not in DEFAULT_TEMPLATES:
            raise
        return {"name": name, "budget": DEFAULT_BUDGET, "stages": ["stub"]}
    if not isinstance(data, dict):
        raise ValueError(f"模板 {name} 的返回看不懂：{type(data).__name__}")
    return {
        "name": name,
        "budget": float(data.get("budget") or DEFAULT_BUDGET),
        "stages": data.get("stages") or [],
    }
