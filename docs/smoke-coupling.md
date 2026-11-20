# bot 冒烟与面板的耦合（2026-11-20 量）

拆仓只切了文件，没切「断言读哪儿」。这份文件现在在 bot 仓里，但下面这些块
仍在读面板的库/源码/模板——bot 仓单独跑会 `ImportError` / `FileNotFoundError`。

合计 **10** 块、**983** 条 check；其中 **4** 块、**694** 条 check 依赖面板。

| 块 | 行号 | check | 依赖面板的地方 |
| --- | --- | --- | --- |
| （文件头：import 与地基） | L1–L418 | 108 | — |
| 大脑（M3.12） | L419–L466 | 7 | agent.×3 |
| 主动说话（M3.12） | L467–L1056 | 112 | prune-sessions×1、healthcheck.sh×1 |
| 消息段 | L1057–L1132 | 22 | — |
| 戳一戳 | L1133–L1312 | 33 | — |
| 送图 | L1313–L1395 | 36 | — |
| 收文件 | L1396–L1704 | 70 | — |
| 千夏的音色（GSV） | L1705–L1810 | 20 | — |
| 引用（M3.22） | L1811–L3198 | 314 | settings.×34、db.×20、appsettings.×6、mainmod.×4、worker.×3、app/worker.py×1、healthcheck.sh×1、bot_store.py×1 |
| A3 卡住了先说一句，后台再补一次 | L3199–L4396 | 261 | db.×39、sandboxd×9、bot_store.py×3、settings.×2、app/db.py×2、worker.×1、monitor.×1、app/monitor.py×1 |

## 怎么收

逐块做，不做全局替换——按语句删会删出悬空引用（实测：`_v1_posts` 的初始化被删，
下一句取 `[-1]` 就 IndexError）。每块的处置方式：

1. **改走 `/v1`**：需要面板数据的（建任务、读任务、设置、事件）用 `api_client` 取，
   断言从「读库」变成「读接口」。
2. **搬到面板仓**：断言面板源码/模板/脚本的（`app/db.py`、`app/monitor.py`、
   `web/*.html`、`scripts/prune-*`），本来就该在面板仓的冒烟里。
3. **删**：测的是已经搬走的接口（例如 `bot_chat.agent` 兜底——拆仓后已删）。

