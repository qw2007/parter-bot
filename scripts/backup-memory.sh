#!/usr/bin/env bash
# 记忆备份：brain/memory 与 brain/persona 是运行时数据，不在 git 里。
# 2026-11-24 出过一次事故：重新克隆本仓（新目录 + 删旧目录）把 memory 一起删了，
# 只能从 11-21 的手工 tar 快照恢复，中间几天的写入全没了。
#
# 用法：
#   bash scripts/backup-memory.sh              # 存一份到 /root/backups
#   bash scripts/backup-memory.sh --keep 14    # 保留 14 份（默认 30）
#
# 放 cron（宿主）：
#   30 4 * * * root cd /root/parter-bot && bash scripts/backup-memory.sh >> /var/log/wat-memory-backup.log 2>&1
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${DEST:-/root/backups}"
KEEP=30
while [ $# -gt 0 ]; do
  case "$1" in
    --keep) KEEP="$2"; shift 2 ;;
    *) echo "用法: $0 [--keep N]" >&2; exit 2 ;;
  esac
done

[ -d "$REPO/brain/memory" ] || { echo "找不到 $REPO/brain/memory" >&2; exit 1; }
mkdir -p "$DEST"

STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$DEST/brain-memory-$STAMP.tgz"
tar czf "$OUT" -C "$REPO/brain" memory persona
SIZE="$(stat -c %s "$OUT")"

# 自检：归档必须能读、且里面至少有 facts.md 或 people/
if ! tar tzf "$OUT" >/dev/null 2>&1; then
  echo "备份坏了：$OUT" >&2
  exit 1
fi
LIST="$(tar tzf "$OUT")"
if ! printf '%s\n' "$LIST" | grep -qE 'memory/(facts\.md|people/)'; then
  echo "备份内容可疑（没有 facts.md 也没有 people/）：$OUT" >&2
  exit 1
fi

# 老的不留太多
ls -1t "$DEST"/brain-memory-*.tgz 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f

echo "已备份 $OUT（$SIZE 字节），保留最近 $KEEP 份"
