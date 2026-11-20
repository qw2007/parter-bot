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

## 清完之后（2026-11-20 晚）

`python tests/test_smoke_bot.py` 在 `wat-bot-bot-1` 里 **`PASS 897 checks（bot 那一半）`**。
从 983 条变成 897 条，少的那些与为什么：

| 处置 | 具体 |
| --- | --- |
| 搬到面板仓 | intake/讨论区整节；`appsettings`/`WHITELIST` 运行时开关整节；`app/bot_store.py` 与 `/v1/bot/*` 的实现断言；`app/api_v1.py`；`app/monitor.py` 的 tick 所有权；`app/main.py` 的导航补位与 `/v1` 身份闸；`app/prune_approvals.py` + `scripts/prune-approvals.sh`；`scripts/observe.sh`；`A1 外部 webhook`（14 条）、`A2 Redis 落盘`（3 条）；`prune-sessions/group-tool-audit/prune-journal` 三节；`app/sandboxd.py` 的重启口 |
| 改走 `/v1` | 白名单整节（打桩 `wl.api_client.get/post`，反向漂移扫本仓 `app/**`）；`task_push` 的取数改 `task_push.task_source.one`；`client_id` 断言改看 `body["client_id"]` + `idempotent=bool(client_id)` |
| 改读本仓 | compose 断言全改 `docker-compose.bot.yml`（并换成「别把面板的依赖抄回来」：无 `postgres`/`redis`、`redis-bot` 有健康检查与命名卷、网络与五个卷都 `external`）；`app/bot/health.py` 的 `stt`/`gsv` 两条腿 |
| 删 | `bot_chat.agent` 兜底（改成 fail-closed 正面断言）、`app/nav.py` 的存在性断言、`app/bot_push.py` 桥的源码断言（桥已改成 HTTP）、`db/migrations/*` 读取 |

两个只在真跑时才现形的坑，记在这里免得下次再踩：

1. **额度与每日条数读的是线上 Redis 的实时值**：`brain_msgs_left()` 在这台机器上是负数
   （她真聊过），于是「接了大脑就回」那条断言拿到的是额度话术。断言里先把
   `budget_left`/`brain_msgs_left` 换成固定值，`finally` 还原。
2. **`scp a b c dest` 会把三个文件都塞进 `dest` 这一层**：`app/bot/health.py` 落成
   `parter-bot/health.py`，随后的 `docker cp .../tests/test_smoke_bot.py` 拷进去的还是旧文件，
   于是「明明改了却还是那 6 条红」。多源拷贝要写全目标路径。

