#!/usr/bin/env bash
# 五个观测项一次打印：延迟分布、语音字数、群工具台账、表情台账、承诺账本。
#
# 为什么要有它：这五项的验收都是「等一周数据」，而每一次现拼命令都会漏掉一项
# 或者换一个窗口。五个小节用同一个窗口，读出来的数才能横向比。只读——不改配置、
# 不写账本、不碰 Redis。
#
# 窗口有两种定法，按下面的顺序取第一个能用的：
#   1. `.observe-window` 的第一行（ISO 时间，例如 `2026-11-26T20:00`）——「这一窗从
#      这一刻算起」。它是入库文件，所以「这一窗什么时候开的」有据可查，不靠嘴记；
#   2. `WINDOW_START=...` 环境变量（临时试算用）；
#   3. `SINCE_DAYS`（默认 7 天）——滚动窗口，没有「起点」这个概念。
# 用起点窗口时，延迟那节拿的是**小时级**精度（SINCE=Nh），journal 那两节按行里的
# 时:分比，所以「起窗当天早些时候的对话」不会被算进来。
#
# 用法（宿主上跑，在仓库根目录）：
#   bash scripts/observe.sh                    # 按 .observe-window，没有就最近 7 天
#   bash scripts/observe.sh --new 2026-11-26T20:00   # 换窗：写进 .observe-window
#   SINCE_DAYS=30 bash scripts/observe.sh      # 滚动窗口：放宽到 30 天
#
# 退出码：0 全部读到了（不代表达标，达标与否看每节末尾那句）；
#         1 有某项读不了（缺文件/容器没起）——那是有事要查，不是「0 条」。
set -uo pipefail
cd "$(dirname "$0")/.."

# brain 的落盘位置：拆仓后 memory 跟着 bot 仓走（/root/parter-bot/brain）。
# 解析顺序：显式 $BRAIN_DIR → 同级 parter-bot 检出 → 本仓 brain。
# 写死本仓 brain 的后果不是报错，而是**读数冻在迁移那一刻**（2026-11-22 才想到）。
_BRAIN_PARTER="$(cd .. 2>/dev/null && pwd)/parter-bot/brain"
if [ -n "${BRAIN_DIR:-}" ]; then BRAIN="$BRAIN_DIR"
elif [ -d "$_BRAIN_PARTER/memory" ]; then BRAIN="$_BRAIN_PARTER"
else BRAIN="$PWD/brain"; fi
export BRAIN_MEM="$BRAIN/memory"

WINDOW_FILE="$PWD/.observe-window"

# `--new <ISO>`：换窗。写文件而不是只记在脑子里——下一窗的起点必须能查。
if [ "${1:-}" = "--new" ]; then
  if [ -z "${2:-}" ]; then
    echo "用法：bash scripts/observe.sh --new 2026-11-26T20:00" >&2
    exit 2
  fi
  printf '# 观测窗起点（ISO 本地时间）。改它等于换窗；一行就够，别写代码。\n%s\n' "$2" > "$WINDOW_FILE"
  echo "已起新窗：$2（写进 $WINDOW_FILE）"
fi

WINDOW_START="${WINDOW_START:-}"
if [ -z "$WINDOW_START" ] && [ -f "$WINDOW_FILE" ]; then
  WINDOW_START="$(grep -v '^[[:space:]]*#' "$WINDOW_FILE" 2>/dev/null | grep -v '^[[:space:]]*$' | head -1 | tr -d '\r')"
fi

DAYS="${SINCE_DAYS:-7}"
SINCE="${SINCE:-${DAYS}d}"
WINDOW_HOURS=""
if [ -n "$WINDOW_START" ]; then
  START_EPOCH="$(date -d "$WINDOW_START" +%s 2>/dev/null || true)"
  if [ -z "$START_EPOCH" ]; then
    echo "窗口起点读不懂：$WINDOW_START（要 ISO，例如 2026-11-26T20:00）" >&2
    exit 2
  fi
  ELAPSED=$(( $(date +%s) - START_EPOCH ))
  if [ "$ELAPSED" -lt 0 ]; then
    echo "窗口起点在未来：$WINDOW_START" >&2
    exit 2
  fi
  WINDOW_HOURS=$(( (ELAPSED + 3599) / 3600 ))
  [ "$WINDOW_HOURS" -lt 1 ] && WINDOW_HOURS=1
  DAYS=$(( (WINDOW_HOURS + 23) / 24 ))
  SINCE="${WINDOW_HOURS}h"
fi
export SINCE WINDOW_START
NOW="$(date '+%Y-%m-%d %H:%M')"
declare -a NOTES=()
FAILED=0

section() {
  printf '\n\033[1m== %s ==\033[0m\n' "$1"
}

hint() {
  printf '  %s\n' "$1"
}

# 子脚本各自会打印自己的解读；这里只负责「按同一窗口跑一遍 + 记下退出码」。
run_child() {
  local title="$1" script="$2"
  section "$title"
  if [ ! -f "$script" ]; then
    hint "缺 $script（还没写？）"
    NOTES+=("$title：脚本不存在")
    FAILED=1
    return
  fi
  if SINCE_DAYS="$DAYS" SINCE="$SINCE" bash "$script" 2>&1 | sed 's/^/  /'; then
    :
  else
    NOTES+=("$title：读失败（退出码 $?）")
    FAILED=1
  fi
}

section "观察窗"
if [ -n "$WINDOW_HOURS" ]; then
  hint "窗口起点 ${WINDOW_START}（已过 ${WINDOW_HOURS} 小时）· 现在 ${NOW} · 主机 $(hostname)"
else
  hint "滚动窗口 ${DAYS} 天 · 现在 ${NOW} · 主机 $(hostname)"
fi
hint "五项判据见 docs/target-bot-companion.md §4 与 docs/bot-backlog.md 第 11/16 条"

run_child "① 延迟分布（G4：纯文字 P50≤3.5s / P95≤8s，带图 P95≤8s）" scripts/timing-summary.sh
run_child "③ 群里的工具台账（群里出现 bash/write 就算越界）" scripts/group-tool-audit.sh
run_child "④ 表情台账（说出来 / 发出去 / 丢了）" scripts/sticker-stats.sh
run_child "⑤ 承诺账本（P5：写了几条、兑现几条、工具调用过没有）" scripts/promise-stats.sh

# ---- ② 语音字数：这一项没有现成脚本，数据只有两处合起来能回答 ----
section "② 语音（BOT_VOICE_MAX_CHARS 到底该 25 还是 20）"
VOICE_MAX="$(docker exec wat-bot-bot-1 printenv BOT_VOICE_MAX_CHARS 2>/dev/null | tr -d '\r' || true)"
if [ -z "$VOICE_MAX" ]; then
  # 本仓没有 .env（共用面板那份），两处都试
  for f in .env ../work-as-team/.env; do
    VOICE_MAX="$(grep -E '^BOT_VOICE_MAX_CHARS=' "$f" 2>/dev/null | tail -1 | cut -d= -f2- || true)"
    [ -n "$VOICE_MAX" ] && break
  done
fi
if [ -z "$VOICE_MAX" ]; then
  hint "读不到 BOT_VOICE_MAX_CHARS（bot 容器没起、.env 也没有）"
  NOTES+=("语音：读不到上限")
  FAILED=1
else
  hint "当前上限：${VOICE_MAX} 字/条"
  python3 - "$DAYS" "$VOICE_MAX" "${WINDOW_START:-}" <<'PY'
import glob, os, re, sys, datetime

days = int(sys.argv[1])
limit = int(float(sys.argv[2] or 0))
start = sys.argv[3].strip() if len(sys.argv) > 3 else ""
# 有起点就比到分钟（起窗当天早些时候的对话不算这一窗），没有就退回按日期切。
start_at = None
if start:
    try:
        start_at = datetime.datetime.strptime(start[:16], "%Y-%m-%dT%H:%M")
    except ValueError:
        start_at = None
cutoff = datetime.date.today() - datetime.timedelta(days=days)
# journal 头：`- 2026/11/15 21:24 [private:…] 用户：… ｜ 妲霏雨：… ｜ 工具：…`
head = re.compile(r"^- (\d{4})/(\d{1,2})/(\d{1,2}) (\d{1,2}):(\d{2}) ")
want = re.compile(r"\[\[\s*(语音|voice)\s*\]\]", re.IGNORECASE)
sizes, lines, total = [], 0, 0
for path in sorted(glob.glob(os.path.join(os.environ["BRAIN_MEM"], "journal", "*.md"))):
    for line in open(path, encoding="utf-8"):
        if "[private:probe" in line:  # 探针自己造的读数不算数
            continue
        m = head.match(line)
        if not m:
            continue
        try:
            when = datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                                     int(m.group(4)), int(m.group(5)))
        except ValueError:
            continue
        if start_at is not None:
            if when < start_at:
                continue
        elif when.date() < cutoff:
            continue
        total += 1
        if not want.search(line):
            continue
        lines += 1
        body = line.split("｜", 1)[-1]
        reply = body.split("：", 1)[-1] if "：" in body else body
        sizes.append(len(reply.strip()))

print(f"  窗口内对话 {total} 条；她想用语音 {lines} 次")
if sizes:
    sizes.sort()
    print(f"  那些回复的字数：最短 {sizes[0]}、中位 {sizes[len(sizes)//2]}、最长 {sizes[-1]}")
    if limit > 0:
        over = sum(1 for n in sizes if n > limit)
        print(f"  超过 {limit} 字的 {over} 条（这些会被改发文字，等于语音能力没用上）")
    print("  读法：中位数长期贴着上限，说明上限在卡她的话；中位数远低于上限，说明 25 这个数没被用到。")
else:
    print("  窗口里一次都没用过语音——先确认她知不知道这个能力（brain/AGENTS.md 的语音节）。")
PY
fi

section "总览"
if [ ${#NOTES[@]} -eq 0 ]; then
  hint "五项都读到了。达标与否看各节最后一句，不要拿「有数」当「达标」。"
else
  for n in "${NOTES[@]}"; do hint "有事要查：$n"; done
fi

# 窗口内 0 次有两种意思：从没用过（能力有问题），或只是这个窗口里没用（行为问题）。
# 这一节只回答第二件事——历史上到底有没有用过、最近一次是哪天。
section "⑥ 历史对照（窗口内 0 不等于从来没发生）"
python3 - "$DAYS" <<'PY'
import glob, os, re, sys, datetime

days = int(sys.argv[1])
cutoff = datetime.date.today() - datetime.timedelta(days=days)
head = re.compile(r"^- (\d{4})/(\d{1,2})/(\d{1,2}) (\d{1,2}):(\d{2}) ")
# 「历史」故意不受窗口起点限制：这一节回答的是「以前到底有没有过」。
start_at = None
marks = {"表情卡": re.compile(r"\[\[\s*(图|sticker)\s*:"), "语音": re.compile(r"\[\[\s*(语音|voice)\s*\]\]"),
         "分条": re.compile(r"\[\[\s*分条\s*\]\]"), "承诺工具": re.compile(r"promise\(")}
hits = {k: [] for k in marks}
for path in sorted(glob.glob(os.path.join(os.environ["BRAIN_MEM"], "journal", "*.md"))):
    for line in open(path, encoding="utf-8"):
        if "[private:probe" in line:  # 探针自己造的读数不算数
            continue
        m = head.match(line)
        if not m:
            continue
        day = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        for name, rx in marks.items():
            if rx.search(line):
                hits[name].append(day)

for name, ds in hits.items():
    inside = sum(1 for d in ds if datetime.date.fromisoformat(d) >= cutoff)
    last = max(ds) if ds else "—"
    print(f"  {name}：窗口内 {inside} 次 / 历史共 {len(ds)} 次，最近一次 {last}")
print("  读法：窗口内 0 但历史有过 → 能力没坏，是这几天的对话里没用上（看教法/机会）；")
print("        历史也是 0 → 能力或教法有问题，先查工具注册与 prompt。")
PY

# 读不到要叫得响：cron 只往日志里写一行，而日志没有人看。
# 静默 12 小时 + 按天去重：同一件事一天最多叫一次；连续坏一周就是七条，不会淹掉别的告警。
# 只在「有项读不了」时叫——读数不达标（P95 超了、语音没用上）是给人看的判断，不是故障。
if [ "$FAILED" -ne 0 ]; then
  detail="五项观测有 ${#NOTES[@]} 项读不了：$(printf '%s；' "${NOTES[@]}")跑 bash scripts/observe.sh 看细节"
  # 告警腿在面板仓（app 容器 + 库）。本仓单独部署时它不在场：照原样跑只会
  # 天天报「告警没送出去」，所以先看有没有那个 compose —— 没有就只留日志。
  if [ -f docker-compose.yml ] && grep -q '^  app:' docker-compose.yml; then
    docker compose run --rm -T --no-deps app python -m app.alerts \
        --kind observe.failed \
        --detail "$detail" \
        --severity warn \
        --dedup-key "observe/$(date '+%F')" \
        --silence 720 >/dev/null 2>&1 \
      || hint "告警没送出去（app 容器或库不可用）——这一条本身也要查"
  else
    hint "面板仓不在场（没有 app 容器）：这条只进日志，不会发 QQ"
  fi
fi

exit "$FAILED"
