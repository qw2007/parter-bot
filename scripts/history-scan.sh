#!/bin/sh
# 历史里还带着哪些真实值：**逐条** -S，而不是按「类」数正则。
#
#   sh scripts/history-scan.sh          # 全历史（--all）
#   sh scripts/history-scan.sh --head   # 只看 HEAD 里还有没有（更快，用于改完就查）
#
# 为什么不能按类：`git grep -l -E '<一条大正则>'` 数的是「这一类的写法出现过没有」，
# 而 `wat-YYYYMMDD-HHMMSS` 这种「类里有、正则没覆盖」的具体文件名它数不出来——
# 面板仓就是这么漏过一条，洗完之后 tip 里还剩它。
#
# 只处理 `.pii-hard.local` 里的**纯字面**条目：
# 含反斜杠的是 grep -E 正则（`wat\.example\.com`），`git log -S` 按字面查会失配，
# 查出来的 0 是假绿（本仓写自检时踩过同一个坑）。
set -u

HARD_FILE=".pii-hard.local"
MODE="${1:-all}"

[ -f "$HARD_FILE" ] || { echo "缺 $HARD_FILE（硬名单，见 .pii-hard.example）" >&2; exit 2; }

VALUES=$(grep -vE '^[[:space:]]*(#|$)' "$HARD_FILE" | grep -v '\\' | tr '\n' ' ')
[ -n "$VALUES" ] || { echo "跳过：$HARD_FILE 里没有纯字面条目"; exit 0; }

total=0
hits=0
for v in $VALUES; do
  if [ "$MODE" = "--head" ]; then
    n=$(git grep -l -F -- "$v" HEAD -- . 2>/dev/null | wc -l | tr -d ' ')
    label="HEAD 文件"
  else
    n=$(git log --all --oneline -S"$v" | wc -l | tr -d ' ')
    label="历史提交"
  fi
  total=$((total + 1))
  [ "$n" -gt 0 ] || continue
  hits=$((hits + 1))
  printf '× %-14s %s %s 个\n' "$v" "$label" "$n"
  [ "$MODE" = "--head" ] && git grep -l -F -- "$v" HEAD -- . 2>/dev/null | head -3 | sed 's/^/    /'
  [ "$MODE" = "--head" ] || git log --all --oneline -S"$v" | head -3 | sed 's/^/    /'
done

echo "---- 纯字面条目 $total 条，命中 $hits 条（模式：$MODE）"
if [ "$hits" -eq 0 ]; then
  echo "干净"
  exit 0
fi
echo
echo "命中 = 这些值还能从历史里取出来。要洗就先 git bundle create 留回滚点；"
echo "洗完三条一起验收：--no-local 克隆 tip 干净 + 本脚本为 0 + 冒烟 PASS。"
exit 1
