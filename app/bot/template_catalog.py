"""模板清单：先问面板，问不到用常量兜底。

拆仓前的实现是 `from .. import templates`——那是面板的流水线注册表（`contract`、
`hooks`、`commands`、`gates`、`registry` 一整串）。bot 只需要三件事：
「有哪些模板名」「这个模板的预算上限」「它有几个阶段」。

## 与面板的形状约定

面板 `GET /v1/templates` 回 `{"items": [{"id", "name", "budget": {"usd"}, "stages"}]}`，
**没有**单模板端点。这里只打这一个口，取回来按 `id`/`name` 选。

返回形状与面板的模板文档一致（`{"id", "name", "budget": {"usd"}, "stages": [...]}`），
因为 `tasks_entry` 是按面板那份写的：改这里比改调用方安全。

## 两处曾经静默失效的读法（2026-11-27 修）

1. 旧版读 `data.get("templates")`——面板回的是 `items`，于是永远取不到，`/new` 里
   列模板永远只有兜底那三个；
2. 旧版 `load_template()` 打 `GET /v1/templates/{name}`——**面板没有这条路由**，
   每次 404 之后对非兜底模板直接抛。`scripts/check-v1-manifest.py` 就是为抓这类
   「调了个不存在的端点」而写的，它第一次跑就抓到了第 2 条。
"""

from __future__ import annotations

import os
import time

from . import api_client

DEFAULT_TEMPLATES = ("default", "kaggle", "conflict")
DEFAULT_BUDGET = float(os.environ.get("BOT_TASK_DEFAULT_BUDGET") or 20.0)
# 兜底时的阶段列表没有实际用途（排阶段的是面板），但 `_template_or_error`
# 会把「没有阶段」当成坏模板，所以给一个非空列表。
FALLBACK_STAGES = ["goal", "design", "prototype", "dev", "eng", "deliver"]
#: 清单缓存：`/new` 可能连着来，但模板清单一天也变不了一次。
CACHE_SECONDS = 60.0
_CACHE: dict[str, float | list[dict]] = {"at": float("-inf"), "rows": []}


def _usd(value, default: float) -> float:
    """面板的模板写 `budget: {usd: 20}`；也容忍直接给个数字。"""
    if isinstance(value, dict):
        value = value.get("usd")
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _normalise(row: dict, fallback_name: str) -> dict:
    return {
        "id": str(row.get("id") or row.get("name") or fallback_name),
        "name": str(row.get("name") or row.get("id") or fallback_name),
        "budget": {"usd": _usd(row.get("budget"), DEFAULT_BUDGET)},
        "stages": [str(s) for s in (row.get("stages") or FALLBACK_STAGES)],
    }


def catalog() -> list[dict]:
    """面板的模板清单（已归一化）；拿不到就回兜底那三个。"""
    now = time.monotonic()
    rows = _CACHE.get("rows") or []
    if isinstance(rows, list) and rows and now - float(_CACHE.get("at") or 0) < CACHE_SECONDS:
        return list(rows)  # type: ignore[arg-type]
    try:
        data = api_client.get("/v1/templates")
    except Exception:  # noqa: BLE001 —— 面板不可达时也要能用
        return [_normalise({"id": n}, n) for n in DEFAULT_TEMPLATES]
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return [_normalise({"id": n}, n) for n in DEFAULT_TEMPLATES]
    rows = [_normalise(row, str((row or {}).get("id") or "default"))
            for row in items if isinstance(row, dict)]
    _CACHE["at"] = now
    _CACHE["rows"] = rows
    return list(rows)


def list_templates() -> list[str]:
    return [row["id"] for row in catalog()]


def load_template(name: str) -> dict:
    """返回面板形状的模板文档；查不到就抛 `ValueError`，由调用方转成人话。"""
    wanted = str(name or "").strip()
    for row in catalog():
        if wanted in {row["id"], row["name"]}:
            return row
    known = ", ".join(list_templates()) or "（面板没给清单）"
    raise ValueError(f"没有这个模板：{wanted}。有的是：{known}")
