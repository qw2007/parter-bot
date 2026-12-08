# parter-bot

面板（`work-as-team`）之外的另一半：妲霏雨的**聊天与操作入口**。
QQ / Telegram 进来，经大脑（DSH）回答，必要时落到面板去建任务、查状态。

> 这个仓库从主仓 `work-as-team` 抽出来（2026-11-20），**不带历史**（orphan 首提交）。
> **配套面板版本：v0.5.0**（`/v1` 契约 26 条；配对规则见面板仓 `docs/baseline.md`）。

## 她是什么，和面板是什么关系

一句话：**面板负责「把活干出来」，她负责「跟人说人话」，两边只通过 HTTP 说话。**

```
        QQ / Telegram                    ┌──────────────── 面板那一半（另一个仓库）────────────┐
  人 ────────────────► bot ── /v1 ─────►│ tasks · approvals · schedules · 事件 · 白名单/群设置 │
                          ▲              │ worker：跑阶段、调模型、产出交付物                     │
                          │              └──────────────────────────────────────────────────────┘
                          └── brain（DSH sidecar）：人格、记忆、承诺账本、语音与看图
```

| 谁 | 管什么 | 不管什么 |
| --- | --- | --- |
| **bot（本仓）** | 收消息、判要不要回、怎么回（文字/语音/表情/卡片）、把「人话」翻译成命令、主动开口（早报、承诺到期、余额不足、掉线恢复） | 不跑任务、不碰数据库、不碰 `docker.sock`、不改面板的状态 |
| **面板（另一仓）** | 建任务、跑阶段、调模型、审批、交付物、日程、事件流水、白名单与群设置的唯一真相 | 不直接跟人聊天；它要说话就调 bot 的两个口（`/api/bot/say`、`/api/bot/task-push`） |

### 两条通道，方向是单向的

| 方向 | 口子 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| bot → 面板 | `/v1/*`（26 个端点，清单见面板仓 `docs/v1-endpoints.json`） | `Authorization: Bearer <SERVICE_TOKEN>` | 建任务、读任务、审批名单、白名单、群设置、事件、模板、文档 |
| 面板 → bot | `POST /api/bot/task-push`（任务进展）、`POST /api/bot/say`（告警） | `X-Bot-Token` | 收件人**由 bot 定**（白名单第一个），面板不能指定发给谁 |
| NapCat → bot | `POST /api/bot/onebot` | `X-Signature: sha1=hmac(body, NAPCAT_REPORT_TOKEN)` | 这条路**不进**面板的反代，NapCat 直打 `bot:8010` |

`/bot` 页面是面板反代过来的（`PANEL_BOT_UPSTREAM`，属面板的变量）；反代没配就是 404，不是隐藏菜单。
机器人本身只监听容器内 `8010`，不发布端口。

### 面板挂了，她还能说话吗

能，但只能说话。三点是刻意的：

- **她的脑子在本仓**（`brain` 容器 + `dsh` 子进程），聊天不经过面板；
- **白名单读不到时沿用上一次成功的快照**，并在 `/health` 的 `whitelist` 组件里标 `degraded`——宁可让主人继续能用，也不要因为面板重启就把入口关死；
- **要动状态的事会直接失败**：建任务、审批、查任务都回「面板那边不通」，而不是假装成功。

### 她的特点（为什么不是「一个 LLM 套壳」）

- **有人格包**：`brain/persona/`（怎么说话、记忆规矩、好感与案例）+ `brain/AGENTS.md`（纪律）。人格是**文件**，改文件就改性格，不用改代码、不用重训。
- **有记忆，而且分层**：`memory/facts.md`（稳定事实）、`memory/people/<号>.md`（对某个人的档案与好感）、`memory/journal/`（流水，按周切片）、`promises.jsonl`（答应过的事）。
- **会主动开口，但有闸**：每天上限、免打扰时段、静音开关、同一件事按天去重；承诺到期会自己找上门，追问只问一次。
- **多模态**：看图（`read_image` / `crop_zoom` / OCR）、收文件（docx/xlsx/pptx/pdf 抽出正文）、发语音（千夏音色，合成失败自动退回微软音色）、发表情与自绘卡片、引用回复、连戳有反应。
- **会拒绝**：说不清的事就说不知道；没解锁时不谈项目；不叫「爸爸/主人」；不编数字。
- **两条聊天通道**：QQ（NapCat）为主，Telegram 为备（默认不启用，填了 token 才启动）。
- **自检是产品的一部分**：`/health` 十来个组件（napcat / brain / stt / gsv / deepseek 余额 / 文档缓存 / 隐私守卫 / 依赖），`scripts/host-ci.sh` 一条命令跑冒烟+对账+锁文件，`scripts/guard.sh` 每天扫真实值。
- **代码里没有模型名**：走哪个模型由面板的 `/v1` 档位决定，bot 只说「我要便宜的」或「我要能看图的」。

### 契约快照：`docs/v1-endpoints.json`

面板的 `/v1` 清单在本仓有一份**只读副本**（26 条）。它存在的唯一理由是让对账**离线**可跑：
CI 与 runner 都连不到面板的网络，没有快照就只能跳过，而「跳过」和「通过」在日志里长得一样。

```bash
python3 scripts/check-v1-manifest.py --unused unused.json   # 默认就读本仓快照
```

三条规矩：

- **改绿的方式只有两种**：删掉本仓多余的调用，或者催面板补清单。**永远不要为了让对账变绿去改快照。**
- 面板加了端点就手动同步一份（从面板仓 `docs/v1-endpoints.json` 拷过来），同一次提交里跑一遍对账；
  快照抄错、抄旧都会在下一次 CI 里以「名单里有、本仓没调」冒出来。
- 退出码 **2 = 拿不到清单**（不是通过）。CI 用 `set -euo pipefail`，所以它照样红。

### 本仓里什么是占位的

所有号码与域名都是编的：`1000100010`（主号）、`1000100011`（测试号）、`2000100010`（群）、`203.0.113.x`（IP）、`example.invalid`（域名）。
真实值只在部署机的 `.env` 与本机 `.pii-hard.local`（`.gitignore` 里），永远不提交。

## 它自己包含什么

| 目录 | 是什么 |
| --- | --- |
| `app/bot/` | 全部 bot 代码：入站、聊天、媒体与语音、表情、任务入口、主动开口、`/bot` 页面、Telegram |
| `app/{config,auth,bus,gsv,tts,file_text}.py` | 它需要的少数几个库模块（原先 `from ..` 借用面板的） |
| `brain/` | 她的大脑 sidecar：`server.mjs`（`/ask`、`/image`、`/digest`、`/promises`）、`AGENTS.md`、`knowledge/`、`persona/` |
| `packages/persona/` | 人格与记忆插件（好感、档案、承诺、换窗） |
| `config/bot/` | 人维护的配置：动作词表、表情清单与图、QQ 表情表、音色参数 |
| `web/bot.*` | `/bot` 页面 |
| `docker-compose.bot.yml` | 六个服务：`bot` `napcat` `brain` `stt` `gsv` `redis-bot` |
| `tests/test_smoke_bot.py` + `tests/smoke_common.py` | bot 那一半冒烟（**1005 checks**） |

## 它不包含什么（边界）

- **没有数据库**。白名单、群设置、任务、审批、事件全走面板的 `/v1`（`Authorization: Bearer <SERVICE_TOKEN>`）。
- **没有 `docker.sock`**。二维码这类要碰 docker 的事，问面板的 `sandboxd`（`/napcat-qr`）。
- **没有工人（worker）**。跑任务、跑阶段是面板的事；bot 只负责「进来说话」和「有事告诉他」。
- **没有面板导航**。`/bot` 页面是独立的，左上角一个「← 面板」链接。

## 运维入口：SSH 直连被墙时走 Cloudflare Access

宿主 `203.0.113.10:2222` 会因为密集部署触发 fail2ban/云防护临时拒绝（现象是
`kex_exchange_identification: Connection closed by remote host`，TCP 能连上但服务器不发 banner）。
同一个隧道的 `ssh.example.invalid` 走 Cloudflare Access，出口只用 443，绕开安全组白名单：

```bash
ssh -o ProxyCommand="cloudflared access ssh --hostname %h" root@ssh.example.invalid
scp -o ProxyCommand="cloudflared access ssh --hostname %h" 本地路径 root@ssh.example.invalid:/root/
```

首次要 `cloudflared access login https://ssh.example.invalid` 过一次浏览器授权，之后 token 缓存在
`~/.cloudflared/`。注意隧道里 22 与宿主 2222 是同一个 sshd，所以两种走法看到的机器状态一致。

## 怎么起

```bash
cp .env.bot.example .env      # 填值；BOT_TOKEN / NAPCAT_TOKEN / SERVICE_TOKEN 是三个必须的
docker network create work-as-team_default   # 拆仓之后由面板那边建，名字不能改
docker compose -f docker-compose.bot.yml up -d
```

前提：面板先起（`app` 在 `work-as-team_default` 上，`sandboxd` 也是）。
启动顺序反了会看到 bot 一直重试 `/v1`。

**同机部署时不要复制面板那份 `.env`**，直接指向它，免得两边值悄悄漂：

```bash
cd /root/parter-bot && docker compose -f docker-compose.bot.yml \
  --env-file /root/work-as-team/.env up -d
```

打镜像时**换源**，否则在这台机器上光 `jieba` 那个 19 MB 的包就要等好几分钟，
`brain` 更狠——默认 Debian 源卡在 `libicu72` 上，整轮 70 分钟走不完：

```bash
docker compose -f docker-compose.bot.yml build \
  --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple bot
docker compose -f docker-compose.bot.yml build \
  --build-arg APT_MIRROR=mirrors.cloud.aliyuncs.com \
  --build-arg NPM_REGISTRY=https://registry.npmmirror.com brain
```

首提交（`59c3dc3`）时的验收：既有镜像挂载本仓跑 19 个模块 import → `bad: 0`；
从本仓真打出的镜像里 `panel modules present: []`（`app.worker` / `app.api_v1` /
`app.bot_panel` / `app.kill` / `app.nav` 都不在），`templates: ['default','kaggle','conflict']`。

## 真机跑过一轮（2026-11-20）

生产原本跑面板仓构建的 `work-as-team-bot-1`。这次换成**本仓构建的镜像**跑真实入站：

```bash
cd /root/work-as-team && docker compose stop bot          # 先停旧的（两个一起跑会各回一句）
cd /root/parter-bot && docker compose -f docker-compose.bot.yml \
  --env-file /root/work-as-team/.env up -d --no-deps bot  # --no-deps：redis-bot 复用面板那份
```

三处对得上才算通：

| 位置 | 读数 |
| --- | --- |
| bot 容器日志 | `POST /api/bot/onebot 200`、`brain 答完 total=3413ms spawn=2ms boot=1707ms first=3335ms rounds=1 replies=8` |
| NapCat | `18:21:55 妲霏雨 \| 发送 -> 私聊 (1000100011) 在了，自检收到。` |
| 面板 `events` 表 | `23721 bot.message {"chat":"private:…","msg_kind":"private"}`、`23722 bot.reply {…,"pieces":1}` —— 这两条是经 `POST /v1/events` 写的，走的就是重写后的 `app/bus.py` |

两个坑：

- 入站闸认的是 `NAPCAT_REPORT_TOKEN`（没配才退回 `BOT_TOKEN`），拿 `BOT_TOKEN` 去探会 401。
- `--env-file` 直接用面板那份 `.env`，别把密钥抄到第二个目录；查环境变量只看长度，别把值打到命令行。

扫码（整机重启后必掉登录态）：

```bash
bash scripts/qr-url.sh --refresh --png     # 打印容器内二维码路径并拷出来
```

## 2026-11-22：六个服务全部归本仓

这一天之前只有 `bot` 一个服务来自本仓，`napcat/brain/stt/gsv/redis-bot` 还在面板 compose 里。
现在整组都在 `wat-bot` 项目下（`docker compose -f docker-compose.bot.yml ps` 应看到六个），
面板只剩 `app/postgres/redis/litellm/sandboxd/dsh-runner`。

记忆也跟着过来了：`brain/memory/` 在本仓、不在面板仓（备份 `/root/wip-cutover/brain-runtime-*.tgz`）。
所以看读数的脚本必须**在本仓跑**，或者显式 `BRAIN_DIR=/root/parter-bot/brain`：

```bash
cd /root/parter-bot && bash scripts/observe.sh        # 五项一条命令，数据源是本仓 brain + 本仓容器日志
```

`scripts/*.sh` 里凡是取容器名/日志的地方都按本仓的 `wat-bot-*` 写；面板那份是给面板用的，别混。

## 宿主上的三件事（cron / 发布 / 轮换）

### 1. 两条 cron

```cron
# /etc/cron.d/wat-guard-bot —— 隐私守卫，结果给 /health 的 guard 组件读
20 4 * * *  root  cd /root/parter-bot && bash scripts/guard.sh >> /var/log/wat-guard.log 2>&1

# /etc/cron.d/wat-ci-bot —— 冒烟 + 依赖实录 + 清单对账（面板 #6 的分工：bot 归这边）
30 4 * * *  root  cd /root/parter-bot && bash scripts/host-ci.sh >> /var/log/wat-ci.log 2>&1
```

两条都落日志、都由人看末尾三行（`RESULT:` / `checks=` / `at=`），与面板侧同格式。
`guard.sh` 写的 `guard/state.json` 只读挂进容器，`/health` 的 `guard` 组件超过 26 小时没跑就报红——
**「没人跑」和「跑了没问题」不能长一样**。

### 2. 镜像发布（ACR 个人版）

只推**自建**的三个；`napcat`、`redis-bot` 用上游镜像 + digest 固定，不自己存。
命名是**单级仓库名**（ACR 个人版不支持 `ns/repo/sub` 两级）：

| 服务 | 仓库 | tag |
| --- | --- | --- |
| bot | `qwspace/pbot-bot` | `vX.Y.Z` + `<git-sha12>` |
| brain | `qwspace/pbot-brain` | 同上 |
| stt | `qwspace/pbot-stt` | 同上 |
| gsv | —（不推） | 用上游 `python:3.10-slim` + 宿主 venv（`GSV_PATH_MAP`），推成镜像反而丢掉 venv |

构建这条链有个坑（2026-11-27 实测）：ACR **个人版**会拒绝带 attestation 的 manifest，
报 `unknown manifest class for application/vnd.oci.empty.v1+json`。所以构建要关掉这两样：

```bash
docker compose -f docker-compose.bot.yml build --provenance=false --sbom=false \
  --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple bot
```

不关也能 build 成功、也能跑，只有 push 那一秒炸——所以「本地跑得好好的」不算数。
同地域 ECS 上用 `-vpc` 内网域名推/拉，省公网流量：
`crpi-9akuruochb61ocri-vpc.cn-hangzhou.personal.cr.aliyuncs.com/qwspace/pbot-<svc>`。

规则：**只在打 tag 时推**（`bot` 镜像 1.2 GB，日常推是纯浪费）、**永不 `latest`**。
推送脚本 `scripts/push-images.sh` 读 `ACR_USER/ACR_PASS/ACR_REGISTRY`，缺了直接拒跑。

### 3. 轮换令牌：要设一个变量

面板的 `scripts/rotate-token.sh` 已经能自己找 NapCat 栈，但它不知道**我们的** compose 在哪：

```bash
export NAP_COMPOSE_FILE=/root/parter-bot/docker-compose.bot.yml   # 注意是本仓的文件名
bash /root/work-as-team/scripts/rotate-token.sh                   # 不带 --apply 只打印计划
```

轮换 NapCat 的上报令牌**必须重启 NapCat = 掉登录态 = 要扫码**，所以这一步天生是人工事件，
跑之前把手机上的扫码准备好。

## ⚠️ 重新克隆本仓会删掉她的记忆

`brain/memory/`（事实、人物档案、journal、承诺账本）与 `brain/persona/` 是**运行时数据，不在 git 里**。
所以下面这种操作等于删档：

```bash
mv parter-bot parter-bot.old && git clone … parter-bot && rm -rf parter-bot.old   # ← memory 一起没了
```

而且 `brain` 容器的 bind mount 指向**旧 inode**：宿主目录被 `mv`/`rm` 之后，容器里 `cwd` 会变成
指向已删除目录，`dsh` 子进程一启动就 `ENOENT: uv_cwd`，表现为「每条消息都回失败话术」。
（2026-11-24 真实发生过一次，见下。）

**要重新克隆之前**：

```bash
bash scripts/backup-memory.sh          # 存到 /root/backups/brain-memory-<时间戳>.tgz
```

克隆完再恢复（只恢复 memory，persona 走 git，避免把真实号码带进库）：

```bash
tar xzf /root/backups/brain-memory-*.tgz -C /root/parter-bot/brain --exclude 'persona*'
chown -R 10001:10001 /root/parter-bot/brain/memory
docker compose -f docker-compose.bot.yml --env-file /root/work-as-team/.env \
  up -d --no-deps --force-recreate brain
```

**换了目录就要重建容器**——bind mount 不会跟着 `mv` 走。

宿主的每日备份（`/etc/cron.d/wat-memory-backup`，04:30）：

```bash
30 4 * * * root cd /root/parter-bot && bash scripts/backup-memory.sh >> /var/log/wat-memory-backup.log 2>&1
```

## 与面板的契约（改这里之前先看）

| 用途 | 端点 |
| --- | --- |
| 白名单读写 | `GET/POST /v1/bot/whitelist` |
| 群设置 | `GET/POST /v1/bot/groups` |
| 运行开关 | `GET/POST /v1/bot/settings` |
| 建任务（服务端算额度、幂等） | `POST /v1/tasks` |
| 任务与审批 | `/v1/tasks`、`/v1/approvals`、`/v1/kill` |
| 写事件 | `POST /v1/events`（只收 `bot.` / `group.` / `whitelist.` 前缀） |
| 面板把任务推送打进来 | `POST /api/bot/task-push`（`X-Bot-Token`） |

契约细节在面板仓的 `docs/v1-endpoints.json` 与 `docs/v1-tasks-contract.md`。
**`/v1` 只增不改**；要改字段先改契约、两仓同时动。

清单对不对得上，跑一次就知道（这也是「调了个不存在的端点」的唯一发现手段，
第一次跑就抓到 `GET /v1/templates/{name}` 面板其实没有）：

```bash
# 宿主或容器内都行，只要能连上面板
SERVICE_TOKEN=... PANEL_BASE=http://app:8010 python3 scripts/check-v1-manifest.py
python3 scripts/check-v1-manifest.py --manifest /path/to/v1-endpoints.json   # 离线
```

退出码 `0` 全对上；`1` 有本仓调用但清单没有；**`2` 是拿不到清单，不算通过**。

### `PANEL_BOT_UPSTREAM` 归谁、怎么反代

这个变量**属于面板**，不属于本仓——写在这里只是为了让两边口径一致：

| 项 | 口径 |
| --- | --- |
| 谁反代谁 | 面板 `app/bot_proxy.py` 把 `/bot` 与 `/api/bot/*` 反代到本仓 bot 容器；本仓 bot 只监听 `8010`，不对外发布端口 |
| 变量 | `PANEL_BOT_UPSTREAM`（面板侧，形如 `http://bot:8010`）。**空 = 完全不注册反代**，`/bot` 就是 404 |
| 例外 | `/api/bot/onebot` **不进反代**：NapCat 的上报直接打 `bot:8010`，签名闸在 bot 这一侧 |
| 路径细节 | `/bot/` 由面板 301 到 `/bot`（页面里 `app.css` 是相对路径，带斜杠会白屏） |
| 网络前提 | 两仓共用 external network `work-as-team_default`；没有它，`http://bot:8010` 解析不到 |
| 别在本仓配它 | `PANEL_BOT_UPSTREAM` 是「面板 → bot」方向；bot 自己配了等于自己调自己（`_DIRECTIONAL` 那条断言） |

反方向（bot → 面板）是 `API_BASE_URL`（默认 `http://app:8010`）+ `SERVICE_TOKEN`；
面板 → bot 的写口用 `X-Bot-Token`（`/api/bot/task-push`、`/api/bot/say`）。三套令牌互不替代。


## 还没做完的（v0 的已知缺口）

1. ~~`/v1/templates` 还不存在~~ 已上线（2026-11-26）。`app/bot/template_catalog.py` 只打
   `GET /v1/templates`（回 `items`，按 `id`/`name` 选，缓存 60 秒），拿不到时退回
   `default` / `kaggle` / `conflict` 三个名字与 `BOT_TASK_DEFAULT_BUDGET`（默认 20）——
   **兜底只在面板不可达时才用**，模板预算以面板给的 `budget.usd` 为准。
   2026-11-27 修掉两处静默失效：旧版读 `data["templates"]`（面板回的是 `items`，永远取空）、
   旧版 `load_template()` 打 `GET /v1/templates/{name}`（面板**没有**这条路由，404 后被吞）。
2. ~~`/v1/docs` 还不存在~~ 已上线（2026-11-26）。`app/bot/docs_cache.py` 每 6 小时按
   `files[].sha256` 比一次、变了才取正文，落到 `docs-cache/`（不进 git），
   再只读挂给 `brain` 当 `/docs`。**本仓的 `docs/` 只剩 `v1-endpoints.json` 契约快照**，
   计划与交接文档在私有仓 `qw2007/work-as-team-plan-design`，不再冒充面板文档。
3. `app/bus.py` 的进程内订阅只在 bot 进程内有效；跨进程推送走面板的 `task-push` 桥。
   等面板把事件总线也拆过来，这块可以合并。4. ~~CI 还没建~~ 已建：`.github/workflows/ci.yml` 先按同名造出 external 网络与五个卷，
   再 `config -q` → `build` → 起 `redis-bot` → **在镜像里**跑 `tests/test_smoke_bot.py`。
   不需要面板 app：冒烟里对 `/v1` 的调用全是打桩的，NapCat 与 brain 也是桩。
5. ~~`COPY . .` 未瘦身~~ 已收：`Dockerfile.bot` 逐项 `COPY`（`app` / `brain` / `packages` /
   `config` / `web` / `scripts` / `tests` + compose + Dockerfile），`docs/` 与 `README.md`
   由 `.dockerignore` 挡在上下文外（例外：`docs/v1-endpoints.json` 与 `.github/workflows/ci.yml`
   ——冒烟要在镜像里断言它们，不带就只能跳过）。镜像总大小仍是 **1.2 GB**——那是 `funasr`/`torch` 这些
   依赖的体积，瘦身省下的是「不该进层的东西」，不是 GB。清单漂移由冒烟兜住：
   少 COPY 一项，读它的断言当场 `FileNotFoundError`。
6. ~~`/v1` 清单对账没进 CI~~ 已进（2026-12-07）：本仓有 `docs/v1-endpoints.json` 快照，
   CI 在**构建镜像之前**跑离线对账（`--unused unused.json` 打开第二方向），宿主
   `scripts/host-ci.sh` 同样先对账再构建。在线对账（连面板）仍保留在 host-ci 的后半段。
7. ~~`guard` 没挂 cron~~ 已挂（宿主 `/etc/cron.d/wat-guard-bot` 每天 04:20，
   `host-ci.sh` 04:30）。三条扫描：文件内容、历史内容、**提交信息**（`scripts/message-scan.sh`
   ——`history-scan.sh` 用的 `git log -S` 只搜 diff，message 是它看不见的一半）。
   GHA 里仍不跑 guard（额度耗尽 + 需要本机 `.pii-hard.local`）。
8. **intake 回写先不做**（2026-12-07 定）：谈完建任务时再写一条 `POST /v1/events`
   （`kind="bot.intake"`，payload 存草稿与理由）目前只是把 `task.created` + `decisions`
   换个表再说一遍。等面板的 B1（任务 schema）定了结构再一起做，免得先造一个要改的形状。

## 依赖：意图与实录

- `requirements.txt` 是**意图**（带 `>=`），`Dockerfile.bot` 按它装。
- `requirements.lock.txt` 是**实录**——从建好的镜像里 `pip freeze` 出来，**95 个包**。
  它不是构建输入；作用是复现（`pip install -r requirements.lock.txt`）与 CI 比对。
- `bash scripts/lock-requirements.sh` 刷新实录；`bash scripts/check-lock.sh` 比对
  「锁文件对不对得上镜像」——CI 里跑这条，改了依赖没刷新就红。**别手改锁文件。**


## 脱敏

本仓是**从主仓抽出来的副本**，里面的 QQ 号、群号、域名与历史 IP 已换成占位
（`1000100010` 一类）。真实值只在面板仓的 `.env` 与宿主上，不要写回这个仓库。

## 脱敏与扫描（发布前必跑）

这个仓库来自一次真实部署，所以「机器上的真实值」必须留在外面。建仓时统一换过一套占位：

| 真东西 | 占位 |
| --- | --- |
| 两个 QQ 小号 / 主号 | `1000100010` `1000100011` `1000100012` |
| 两个群号 | `2000100010` `2000100011` |
| 面板域名 | `wat.example.invalid` |
| 服务器 IP | `203.0.113.10`–`203.0.113.16`（RFC 5737 文档段） |

**改完任何文档/注释/测试前跑一次**（形状判据，不依赖具体值清单）：

```bash
sh scripts/pii-scan.sh          # 扫工作树；退出码 1 = 有命中
```

形状判据必然误报，所以测试与示例里**编出来的**号写在 `.pii-allow`（一行一个，按字面匹配）。
判断标准只有一条：**真实的号永远不写进去**；写进去的一定是编的。

装上 pre-commit 后它会自动跑：

```bash
pipx install pre-commit && pre-commit install
```

为什么不是"建仓时脱过一遍就行了"：脱敏脚本是一次性的，而**之后每次补文档都可能再带进来**——
本仓就发生过两次（README 的 NapCat 日志样例、`group-tool-audit.sh` 的格式示例），
所以要有能随时跑的那条命令，而不是相信记忆。

## 2026-11-24：历史洗过一遍

`git filter-repo` 两轮（`--replace-text` + `--message-callback`），25 → **24** 个提交：

| 项 | 洗完的读数 |
| --- | --- |
| `pii-scan.sh --strict` | clean |
| `pii-scan-selftest.sh` | ok（注入→红，还原→绿） |
| `history-scan.sh`（全历史逐条） | 0 |
| `history-scan.sh --head` | 干净 |
| 冒烟（新镜像里跑） | `PASS 897` |
| 旧哈希 `git cat-file -t` | `dc10387`/`ff43376`/`59c3dc3` 全部 `Not a valid object name` |

少掉的那个提交是「补掉两处漏网的真实号码」：它修的问题被全局替换覆盖后，diff 变空，filter-repo 顺手丢掉。

**为什么要跑两轮**：第一轮只写了真实形态（`wat.example.com` 这种），复查发现还有**转义形态**
（`wat\.example\.invalid`——讲"硬名单是 grep -E 正则"时抄进注释和提交信息里的）。
同一件事有「值形态」和「正则形态」两种写法，只扫一种等于只扫了一半。第二轮补上转义形态与兜底才归零。

回滚点是两个 bundle（`bot-pre-filter.bundle`、`bot-pre-filter-backup.bundle`，各 694890 B，
`git bundle verify` → `The bundle records a complete history`）。

**2026-11-26 已删**（用户决定）：验收全过、tag 打过、双远端与 VPS 三处一致之后才动的手。
删之前它是唯一能回到洗历史前状态的东西；删之后旧值就真的只存在于别人的记忆里——所以这条
写在清单里而不是藏在某次提交信息里。

GitHub 侧只能做到「旧哈希从 ref 上消失、`fetch <旧哈希>` 取不到」；服务端对象何时真正回收不由我们决定。

## v0.1 之前（硬绑定，别让"下次再说"变成本意）

- [x] **历史清洗**：2026-11-24 做完，读数见上一节。
- [x] **洗完还要 gc**：裸库 `reflog expire` + `gc --prune=now` 已跑，VPS 上的 clone 也重克隆过。
      判据（旧哈希 `cat-file -t` 报 `Not a valid object name`）已验。
- [x] **三条一起验收**：`--no-local` 克隆 tip 干净 + `history-scan.sh` 为 0 + 冒烟 `PASS 897`，三条都过。
- [x] **删回滚 bundle**（`bot-pre-filter*.bundle`）：2026-11-26 删掉（`v0.1.0` `2541ce5` 之后）。
- [x] **CHANGELOG.md 第一版** + `v0.1.0` tag + release notes：2026-11-25 做完（见 `CHANGELOG.md`）。
- [x] **依赖实录**：`requirements.lock.txt`（95 个包）+ `scripts/lock-requirements.sh` / `scripts/check-lock.sh`，
      CI 里比一次——锁文件只会悄悄过期，没人比它就一直错着。

## 资源标识也算隐私

bucket 名、对象存储前缀、备份机器名、域名，和号码一样属于「定向信息」：
风险低于凭据，但足够让人对上号。所以它们也进 `.pii-hard.local`，
`.pii-hard.example` 里给了写法（`oss://<你的bucket>`）。

## 探针不许用真号——她会当真记住

2026-11-24 的事：一次真机探针用**真号**问「记住，我喝咖啡只喝冰美式」，
`remember` 把它写进 `brain/memory/people/<真号>.md`，也进了 `facts.md` 和流水。
之后每次聊天她都认真复述这条**根本不存在**的偏好（用户原话：
「她记得我喜欢喝冰美式这些你测试时产生的数据」）。

规矩：

- 探针、冒烟、`/ask` 自检的 `from_qq` 一律用占位号（`1000100011` / 群 `2000100010`），
  只有要验「真号才走的路」时才用真号，且跑完立刻清场。
- 清场三步：**备份 `brain/memory` → 按精确子串删行 → `chown -R 10001:10001` + 复测**。
  删完补一行「更正」，否则她会照着流水里的旧说法复述。
- **流水（`brain/memory/journal/*.md`）也是来源**：她回话前会用 `read` 去翻流水，
  只删 `people/` 里那行不够——这就是第一次清理后她仍说「冰美式」的原因。

## 安全

发现凭据泄漏、越权、注入之类的问题，别开公开 issue，按 [`SECURITY.md`](SECURITY.md) 的方式报。
