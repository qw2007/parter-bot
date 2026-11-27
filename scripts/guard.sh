#!/usr/bin/env bash
# 隐私守卫：把两条扫描跑一遍，把结果写成 `/health` 能读的一行。
#
#   bash scripts/guard.sh            # 跑一次，写 guard/state.json，退出码 = 是否干净
#
# 为什么要有这个包装：`pii-scan.sh`、`history-scan.sh` 只在自己被跑过的时候才发现问题，
# 而「没人跑」与「跑了没问题」在页面上长得一模一样。这里把**最后一次跑的时间**也写下，
# 由 `app/bot/health.py:guard()` 读出来——超过 26 小时没跑就报红。
#
# 字段与面板侧对齐（`{at, ok, hits, took_seconds}`），路径不同：面板读
# `workspaces/.guard/state.json`，本仓读 `guard/state.json`（挂给容器的 /srv/guard）。
#
# 宿主 cron 示例（每天 04:20）：
#   20 4 * * *  cd /root/parter-bot && bash scripts/guard.sh >> /var/log/wat-guard.log 2>&1
set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${GUARD_OUT:-$REPO/guard/state.json}"
START=$(date +%s)

cd "$REPO" || exit 1

PII=0
HIS=0
DETAIL=""

if ! sh scripts/pii-scan.sh --strict > /tmp/guard-pii.$$ 2>&1; then
  PII=$(grep -c '^  ' /tmp/guard-pii.$$ || true)
  DETAIL="pii-scan: $(grep -m1 -v '^$' /tmp/guard-pii.$$ | cut -c1-120)"
fi
if ! sh scripts/history-scan.sh --head > /tmp/guard-his.$$ 2>&1; then
  H=$(grep -c '^  ' /tmp/guard-his.$$ || true)
  HIS=$(( HIS + H ))
  [ -z "$DETAIL" ] && DETAIL="history-scan: $(grep -m1 -v '^$' /tmp/guard-his.$$ | cut -c1-120)"
fi

PII=${PII:-0}
HITS=$(( PII + HIS ))
TOOK=$(( $(date +%s) - START ))
rm -f /tmp/guard-pii.$$ /tmp/guard-his.$$

mkdir -p "$(dirname "$OUT")"
# JSON 用 python 拼：`hits`/`at` 必须是数字，手拼容易多一个引号就变成字符串，
# 而 health 侧是按 float/int 解析的——坏在第 300 行没人看得到的地方更糟。
python3 - "$OUT" "$HITS" "$TOOK" "${DETAIL:-}" <<'PY'
import json, os, sys, time
out, hits, took, detail = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
state = {"at": time.time(), "ok": hits == 0, "hits": hits, "took_seconds": took}
if detail:
    state["first"] = detail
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
