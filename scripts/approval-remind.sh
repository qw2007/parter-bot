#!/usr/bin/env bash
# 在等审批超 48 小时的，每小时提醒一次（09–23 点）。
# 提醒 ≠ 驳回：这里绝不改任务状态，只把「还在等」再送到人手上。
#
# 拆仓之后这个模块在 bot 容器里（`app/bot/approval_remind.py`），所以往 bot 容器里跑，
# 而不是面板的 app。`--no-deps` 是有意的：提醒只需要 bot 自己活着，
# 不顺带把 napcat / brain 一起拉起来。
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2
LOG="${APPROVAL_REMIND_LOG:-/var/log/wat-approval-remind.log}"
{
  echo "=== $(date -Is) 提醒检查 ==="
  docker compose -f docker-compose.bot.yml run --rm -T --no-deps bot \
    python -m app.bot.approval_remind </dev/null
} >>"$LOG" 2>&1
