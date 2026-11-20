# bot 冒烟与面板的耦合：现状与重写计划（2026-11-20）

`tests/test_smoke_bot.py` 是从面板仓切过来的（983 条 check），**断言还在直读面板的东西**，
所以在 bot 仓里跑不起来：

```
ImportError: cannot import name 'agent' from 'app'
```

耦合的量化（面板仓 `docs/smoke-coupling.md` 有同一份表）：全文 10 块、4 块共 694 条依赖面板。

| 块 | 行范围 | 条数 | 面板的东西 |
| --- | --- | --- | --- |
| 提醒（M3.22） | 1811–3198 | 314 | `db.`、`settings.`、`appsettings.`、`mainmod.`、`worker.`、`healthcheck.sh`、`bot_store.py` |
| A3 记住我说一句 | 3199–4396 | 261 | `db.`、`monitor.`、`settings.`、`worker.`、`sandboxd` |
| 聊天（M3.12） | 467–1056 | 112 | `healthcheck.sh`、`prune-sessions` |
| 兜底（M3.12） | 419–466 | 7 | `bot_chat.agent`（拆仓时已删） |

## 「提醒（M3.22）」这一块的实际结构

| 行范围 | 条数 | 小节 |
| --- | --- | --- |
| 1811–3075 | 297 | 引用（M3.22） |
| 3076–3192 | 14 | A1 外部 webhook（不经过 QQ 的送达路径） |
| 3193–3198 | 3 | A2 Redis 落盘（重启不白送一天额度） |

## 一次失败的做法（留着别再试）

按语句自动裁剪（`ast` 顶层语句 + 未知全局名 + 悬空引用，九轮迭代）能把文件跑起来一部分，
但**会删掉合法断言**：`file_text` 的 `a.txt` 用例、`app/bot/ingress.py` 的源码断言都被
「本仓不存在这个文件」这条规则误杀；而且删掉初始化语句、留下使用语句时会以
`IndexError`/`NameError` 的形状在很后面才炸（`_v1_posts[-1]`、`bot_chat.agent.ask`）。

结论：**逐块重写，不自动裁剪**。每一块先按「bot 侧行为 / 面板内部实现」分两列，
bot 侧的改写走 `api_client` 与本地 stub，面板侧的直接删并在
`docs/smoke-coupling.md`（面板仓）记一行「搬回面板」。

## 下一块怎么改

1. `A2 Redis 落盘`（3 条）：删——它读面板 `docker-compose.yml` 的 `redis` 命令。
2. `A1 外部 webhook`（14 条）：删——`app/notify.py` 不在本仓；等价断言在面板仓。
3. `引用（M3.22）`（297 条）：拆三份
   * **保留**：审批短码 `approval_code()` 的可读性、`/approve` 认短码、推送去重键、免打扰攒批、
     `task_push` 五类推送——全部用 `task_push.task_source.one` / `api_client.get` 打桩；
   * **改走 `/v1`**：建任务（`POST /v1/tasks`）、读任务（`GET /v1/tasks/{id}`）、事件（`POST /v1/events`）；
   * **删**：intake/讨论区、`appsettings`/`mainmod` 开关、读 `app/{db,worker,monitor,main,bot_store,bot_push}.py` 源码的断言。
