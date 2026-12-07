#!/bin/sh
# 提交信息里还带着哪些真实值：逐条查 message，别只查 diff。
#
#   sh scripts/message-scan.sh          # 只看 HEAD 能到达的提交（改完就查，默认）
#   sh scripts/message-scan.sh --all    # 所有 ref
#
# 为什么单独一个脚本：`history-scan.sh` 用的是 `git log -S`，那是**按 diff 内容**查的，
# 提交信息根本不在它的搜索范围里。2026-11-24 那轮清洗就是这样漏的——文件全干净了，
# 两条 commit message 里还写着真实号码和真实 IP，而它们会一字不改地出现在
# `git log`、GitHub 的 commits 页面、以及每一个 clone 里。
#
# 只处理 `.pii-hard.local` 里的**纯字面**条目（含反斜杠的是 grep -E 正则，
# `--fixed-strings` 查不到，会得到假绿）。输出**不回显命中的值**，只给提交哈希——
# 这份输出可能被贴进 issue 或日志。
#
# 退出码：0 干净 / 1 命中 / 2 读不到硬名单（**不是干净**）
set -u

HARD_FILE=".pii-hard.local"
MODE="${1:-head}"

[ -f "$HARD_FILE" ] || { echo "缺 $HARD_FILE（硬名单，见 .pii-hard.example）" >&2; exit 2; }

VALUES=$(grep -vE '^[[:space:]]*(#|$)' "$HARD_FILE" | grep -v '\\' | tr '\n' ' ')
[ -n "$VALUES" ] || { echo "跳过：$HARD_FILE 里没有纯字面条目"; exit 0; }

if [ "$MODE" = "--all" ]; then
  RANGE="--all"
  LABEL="所有 ref"
else
  RANGE=""
  LABEL="HEAD 可达"
fi

total=0
hits=0
for v in $VALUES; do
  total=$((total + 1))
  # shellcheck disable=SC2086  # $RANGE 为空时就是要它空着
  list=$(git log $RANGE --format='%h' --fixed-strings --grep="$v" 2>/dev/null)
  n=$(printf '%s' "$list" | grep -c . 2>/dev/null || true)
  [ "${n:-0}" -gt 0 ] || continue
  hits=$((hits + 1))
  printf '× 硬名单第 %s 条：提交信息命中 %s 个提交\n' "$total" "$n"
  printf '%s\n' "$list" | head -3 | sed 's/^/    /'
done

echo "---- 纯字面条目 $total 条，提交信息命中 $hits 条（范围：$LABEL）"
if [ "$hits" -eq 0 ]; then
  echo "干净"
  exit 0
fi
echo
echo "命中 = 这些值还能从提交信息里读出来。要洗就先 git bundle create 留回滚点；"
echo "洗的时候用 git_filter_repo 的 --message-callback 一起替换（--replace-text 只洗文件内容）。"
exit 1
