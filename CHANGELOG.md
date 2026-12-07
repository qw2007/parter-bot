# 变更记录

只记**用户能感知的变化**与**会让人踩第二次的坑**。内部重构不写。

格式按 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号按语义化版本。

## [Unreleased]

（暂无）

## [0.2.0] - 2026-12-07

配套面板 **v0.5.0**（`/v1` 契约 26 条；配对规则见面板仓 `docs/baseline.md`）。

### 变更

- 解旗跟着面板 v0.4.2 的语义拆分走：`/resume` 现在**先撤旗、再显式回队**
  （`POST /v1/kill/{cid}/resume` → `POST /v1/kill/{cid}/requeue`），
  不再依赖过渡参数 `also_requeue`。回队被 `403 kill_still_active` 拒绝时
  提示「还有别的旗子压着」，不报成故障。
- `/v1/kills` 带 `?limit=200` 取清单：默认页只有 20 条且正序，新按的旗子会被截在页外
  （真机踩过：刚 `/kill` 完 `/resume` 却说「没有生效中的急停」）。


### 新增
- 项目文档不再跟着本仓走：`app/bot/docs_cache.py` 每 6 小时按 `/v1/docs` 的 `sha256` 比一次，
  变了才取正文（`If-None-Match` 命中就是 304），落到 `docs-cache/`（不进 git），
  再只读挂给 `brain` 当 `/docs`。`/health` 多一条 `docs` 组件报本地份数与上次同步时间。

### 变更
- `brain` 的 `/docs` 从 `./docs:/docs:ro`（面板仓文档）换成 `./docs-cache:/docs:ro`——
  拆仓之后最后一个跨仓挂载到此结束。
- 文档缓存写盘失败（最常见是目录属主不对）不再只打日志：记进 `STATS.error`，
  `/health` 那条当场变红，并带出第一个出错的文件名。

### 修复
- `template_catalog` 两处静默失效：读 `data["templates"]`（面板回的是 `items`，永远取空）、
  `load_template()` 打 `GET /v1/templates/{name}`（面板**没有**这条路由，404 被吞掉）。
  现在只打 `GET /v1/templates`，按 `id`/`name` 选，清单缓存 60 秒。
- 面板 `GET /v1/bot/settings` 从 2026-11-26 起把 `BOT_*` 也并进同一个快照，来源词表变成
  `库（谁改）/.env/默认`；本仓映射一次认全，并把「远端回空值」继续往 env → 出厂值走
  （清空过的开关不再显示成空输入框）。
- `Dockerfile.bot` 漏拷 `.observe-window`：逐项 `COPY` 带不上根目录下的点号文件，
  `observe.sh` 在镜像里读不到窗口起点（冒烟当场 `FileNotFoundError`）。

### 新增（对账）
- `scripts/check-v1-manifest.py`：扫本仓 `api_client.{get,post,get_raw}` 的字面量路径，
  与面板 `docs/v1-endpoints.json` 对账。退出码 0 全部对得上 / 1 有本仓调用但清单里没有 /
  **2 拿不到清单（不算通过）**。第一次跑就抓到上面 `templates/{name}` 那条。
- 冒烟加两节：对账脚本三条行为（真实调用集 PASS、少一条 FAIL、多出端点不判红）+
  「不依赖面板 `app.*`」的守卫（`from ..` 只许 `auth/bus/config/file_text/gsv/tts`，
  不许 `import app.main`，本仓不该出现 `bot_proxy.py` / `bot_store.py`）。

## [0.1.2] - 2026-11-27

### 修复
- `.gitignore` 被 `.dockerignore` 整类排除，镜像里没有它，新加的「guard/ 必须被忽略」断言
  在容器内 `FileNotFoundError`。加 `!.gitignore` 例外——和当初 `.env.bot.example` 同一类问题。

（0.1.1 的 tag 留在它自己的提交上不动；镜像从 0.1.2 开始推，免得镜像内容与版本号对不上。）
## [0.1.1] - 2026-11-27

### 新增
- `scripts/check-v1-manifest.py`：`/v1` 清单对账（双向，`--unused unused.json` 说明「为什么没调」），
  第一次跑就抓到 `template_catalog` 调了一个不存在的端点、并且读错了 `items` 键。
- `scripts/guard.sh` + `/health` 的 `guard` 组件：把「没人跑」和「跑了没问题」分开。
- `scripts/host-ci.sh`：宿主上的冒烟 + 依赖实录 + 对账，末尾固定三行（`RESULT/checks/at`）。
- `scripts/push-images.sh`：ACR 推送（缺凭据、工作树脏、`latest`、没有对应 tag 都拒跑）。

### 修复
- `guard/state.json` 的 `first` 原来存命中的前 80 字——那是真号码/域名/桶名，等于把刚洗过的
  历史再弄脏一次，还会让 `pii-scan` 命中自己的日志。现在只存 `文件:行号`。
- 命中数原来按缩进行数，永远数到 0（扫描器打的是 `12:  值`），于是「扫描红了」被写成
  `ok:true, hits:0`。现在按 `× / ?` 行头数，且「失败但解析不出命中」也判红。

## [0.1.0] - 2026-11-25

第一个可以单独部署的版本：它自己就是一个 QQ 聊天机器人（QQ 收发 + 大脑 + 记忆 + 语音 + 面板），
**不读面板的数据库**，与面板之间只有 `HTTP /v1` 一张契约。

### 新增

- 独立仓库：从主仓 `work-as-team` 抽出 bot 这一半（orphan 首提交，无历史）。
- 部署自成一组：`docker-compose.bot.yml` 六个服务（`bot` / `brain` / `napcat` / `stt` / `gsv` / `redis-bot`），
  五个命名卷与默认网络按 `external` 接进来，可整组起停。
- 独立冒烟：`tests/test_smoke_bot.py`（**917 条**），全部只断言本仓能力；在**镜像里**跑，而不是在工作树里跑。
- 独立 CI：`.github/workflows/ci.yml` —— 造网络与卷 → `config -q` → `build` → 起 `redis-bot` → 跑冒烟。
- 记忆备份：`scripts/backup-memory.sh`（tar `brain/{memory,persona}` 到 `/root/backups`，留 30 份，
  两条自检），配 cron 示例。
- 余额观测：`/health` 的 `deepseek` 组件（阈值 `BOT_BALANCE_MIN_CNY`，默认 10 元）+ 余额不足时
  单独发一条 QQ 告警（`app/bot/balance_watch.py`，按天去重，**不占**她「主动开口」的额度）。
- 面板留一道窄口 `POST /api/bot/say`：只发不收，收件人固定是白名单第一个，给面板的告警用。
- 观测脚本随仓：`scripts/{observe,timing-summary,group-tool-audit,sticker-stats,promise-stats}.sh`，
  brain 位置可解析（本仓 `brain/` 或同级的 `parter-bot/brain/`）。

### 变更

- 镜像从 `COPY . .` 收成逐项 `COPY`；`docs/` 与 `README.md` 挡在构建上下文之外。
  体积仍是 1.2 GB——那是 `funasr`/`torch` 的体重，瘦身省的是「不该进层的东西」。
- 大脑挂掉不再偷偷换成面板的单轮接口：直接一句失败话术（fail-closed），
  免得人格、额度、记账三者不可追溯。
- `POST /api/bot/switch` 遇到「主系统可写名单里没有这个键」时回 **400 + 原话**，
  不再表现成 500。

### 安全

- 建仓时统一脱敏：两个 QQ 小号 / 主号、两个群号、面板域名、五个历史 IP 全部换占位
  （`1000100010` 一类，IP 用 RFC 5737 文档段）。
- `scripts/pii-scan.sh`：形状判据扫描（不依赖具体值清单），真实值只存 `.pii-hard.local`（不入库）；
  `--strict` 给 CI 用；`scripts/pii-scan-selftest.sh` 注入必须红、还原必须绿。
- `scripts/history-scan.sh`：逐条查全历史（`git log --all -S`），不再按「类」数正则。
- 历史用 `git filter-repo` 洗了两轮（值形态 + 转义形态），25 → 24 个提交，回滚点两个 bundle。
- `LICENSE` = MIT；`.pre-commit-config.yaml` 跑 `pii-scan.sh --strict`。

### 修复（都是真机上才会现形的）

- 备份自检 `tar tzf | grep -q` 在 `set -o pipefail` 下会因 SIGPIPE（141）误报「内容可疑」→ 先取列表再判断。
- `scripts/qr-url.sh` 写死容器名 `work-as-team-napcat-1` → 改成按 compose 服务名找（切组后容器改叫 `wat-bot-napcat-1`）。
- `brain` 镜像缺 `vendor/crop-zoom-src.tar.gz` 会直接构建失败（`.gitignore` 早就留了例外，文件没跟着来）。
- 观测脚本写死 `$REPO/brain`：记忆搬家后读数会**静默冻在迁移那一刻**，改成三档解析。

### 已知缺口

见 `README.md` 的「还没做完的」：`/v1/templates`、`/v1/docs`、跨进程事件总线。
