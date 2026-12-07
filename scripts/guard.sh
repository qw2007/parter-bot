#!/usr/bin/env bash
# 隐私守卫：把三条扫描跑一遍（文件内容 / 历史内容 / 提交信息），把结果写成 `/health` 能读的一行。
#
#   bash scripts/guard.sh            # 跑一次，写 guard/state.json，退出码 = 是否干净
#
# 为什么要有这个包装：`pii-scan.sh`、`history-scan.sh`、`message-scan.sh` 只在自己被跑过的时候
# 才发现问题，
# 而「没人跑」与「跑了没问题」在页面上长得一模一样。这里把**最后一次跑的时间**也写下，
# 由 `app/bot/health.py:guard()` 读出来——超过 26 小时没跑就报红。
#
# 字段与面板侧对齐（`{at, ok, hits, took_seconds}`），路径不同：面板读
# `workspaces/.guard/state.json`，本仓读 `guard/state.json`（挂给容器的 /srv/guard）。
# 四个字段是契约，`first` 等是扩展；消费方忽略未知键（面板侧已按这条实现）。
#
# ⚠ `first` **只存 `文件:行号`，不存原文**。这里曾经存「第一条命中的前 80 字」，
#   而命中的内容正是真实号码/域名/桶名——state 文件在仓库目录里，一旦被 `git add`
#   就把刚洗过的历史又弄脏一次；更糟的是 `pii-scan.sh --strict` 会把这段原文当命中，
#   于是「守卫的红来自守卫自己的日志」，永远清不掉。看原文请去日志。
#
# 宿主 cron 示例（每天 04:20）：
#   20 4 * * *  cd /root/parter-bot && bash scripts/guard.sh >> /var/log/wat-guard.log 2>&1
set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${GUARD_OUT:-$REPO/guard/state.json}"
START=$(date +%s)

cd "$REPO" || exit 1

# 从扫描输出里取「第一个命中的 文件:行号」。输出形状：
#   × scripts/x.sh
#   12:  1000100011
#   ? scripts/y.sh（9–11 位数字；是编的就写进 .pii-allow）
#   40:  1000100010
# 取第一行 `×`/`?` 的文件名（去掉 `（…）` 后缀）+ 紧跟着那行的行号，绝不取冒号后面的原文。
first_loc() {  # $1 = 扫描日志；stdout = "path:line" 或空
  awk '
    /^[×?] / {
      f = $2
      sub(/（.*$/, "", f)
      if ((getline line) > 0) {
        sub(/:.*$/, "", line)
        if (line ~ /^[0-9]+$/) { print f ":" line; exit }
        print f; exit
      }
    }
  ' "$1" 2>/dev/null
}

PII=0
HIS=0
MSG=0
DETAIL=""

if ! sh scripts/pii-scan.sh --strict > /tmp/guard-pii.$$ 2>&1; then
  PII=$(grep -cE '^[×?] ' /tmp/guard-pii.$$ || true)
  loc=$(first_loc /tmp/guard-pii.$$)
  # 扫描失败但一条都解析不出来（例如缺硬名单）也是红：否则 count=0 会被当成干净。
  [ "${PII:-0}" -gt 0 ] || PII=1
  DETAIL="pii-scan${loc:+（$loc）}"
fi
if ! sh scripts/message-scan.sh > /tmp/guard-msg.$$ 2>&1; then
  M=$(grep -cE '^× ' /tmp/guard-msg.$$ || true)
  [ "${M:-0}" -gt 0 ] || M=1
  MSG=$(( MSG + M ))
  # 命中的是提交信息，报短哈希就够（原文不回显，理由同上）。
  sha=$(awk '/^    [0-9a-f]+/{print $1; exit}' /tmp/guard-msg.$$)
  [ -z "$DETAIL" ] && DETAIL="message-scan${sha:+（提交 $sha）}"
fi
if ! sh scripts/history-scan.sh --head > /tmp/guard-his.$$ 2>&1; then
  H=$(grep -cE '^× ' /tmp/guard-his.$$ || true)
  [ "${H:-0}" -gt 0 ] || H=1
  HIS=$(( HIS + H ))
  # history-scan 的输出第一列就是命中的真实值，不能抄进 state 文件。
  [ -z "$DETAIL" ] && DETAIL="history-scan（命中 $HIS 处，原文只在 /var/log/wat-guard.log）"
fi

PII=${PII:-0}
HITS=$(( PII + HIS + MSG ))
TOOK=$(( $(date +%s) - START ))
# 日志留着（原文在这），但别涨得没边：只留最近 2000 行。
if [ -f /var/log/wat-guard.log ]; then
  tail -n 2000 /var/log/wat-guard.log > /tmp/wat-guard.tail.$$ 2>/dev/null \
    && cat /tmp/wat-guard.tail.$$ > /var/log/wat-guard.log 2>/dev/null
  rm -f /tmp/wat-guard.tail.$$
fi
cat /tmp/guard-pii.$$ /tmp/guard-his.$$ /tmp/guard-msg.$$ 2>/dev/null
rm -f /tmp/guard-pii.$$ /tmp/guard-his.$$ /tmp/guard-msg.$$

mkdir -p "$(dirname "$OUT")"
# JSON 用 python 拼：`hits`/`at` 必须是数字，手拼容易多一个引号就变成字符串，
# 而 health 侧是按 float/int 解析的——坏在第 300 行没人看得到的地方更糟。
python3 - "$OUT" "$HITS" "$TOOK" "${DETAIL:-}" <<'PY'
import json, os, sys, time
out, hits, took, detail = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
state = {"at": time.time(), "ok": hits == 0, "hits": hits, "took_seconds": took}
if detail:
    state["first"] = detail          # 只有「文件:行号」，没有原文（见文件头那段为什么）
tmp = out + ".tmp"
with open(tmp, "w", encoding="utf-8") as fh:
    json.dump(state, fh, ensure_ascii=False)
os.replace(tmp, out)
print("[guard] %s  hits=%d  took=%ds" % (out, hits, took))
if detail:
    print("[guard] 首个命中：" + detail)
PY
chmod 0644 "$OUT" 2>/dev/null || true

[ "$HITS" -eq 0 ] || exit 1
