#!/usr/bin/env bash
# 宿主 CI：构建镜像 + 镜像内冒烟 + 依赖实录 + `/v1` 清单对账，一行结论。
#
#   bash scripts/host-ci.sh                 # 全跑，日志落 /var/log/wat-ci.log
#   LOG=./ci.log bash scripts/host-ci.sh    # 换个日志位置（本地调试用）
#
# 为什么在宿主跑而不是 GHA：私有仓的 GHA 分钟数已耗尽，而且**对账必须连面板**
# （`/v1/docs/v1-endpoints.json` 在 `app:8010` 上）——runner 连不到这个网络。
#
# 输出契约（与面板侧统一，两边互相核对的就靠这三行）：
#   RESULT: PASS|FAIL
#   checks=<n>
#   at=<ISO8601>
#
# 退出码：0 全过；1 有任一步失败；2 缺前提（比如没配 SERVICE_TOKEN 却要求对账）。
set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE="$REPO/docker-compose.bot.yml"
ENVFILE="${ENVFILE:-/root/work-as-team/.env}"
LOG="${LOG:-/var/log/wat-ci.log}"
PIP="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
PANEL_BASE="${PANEL_BASE:-http://app:8010}"

cd "$REPO" || exit 1
mkdir -p "$(dirname "$LOG")" 2>/dev/null || LOG="$REPO/ci.log"

fail=0
checks=0
log() { printf '%s\n' "$*" | tee -a "$LOG"; }
step() { log ""; log "== $* =="; }

{
  log "=== host-ci $(date '+%F %T') ==="

  step "compose 语法"
  if docker compose -f "$COMPOSE" --env-file "$ENVFILE" config -q 2>>"$LOG"; then
    log "ok"
  else
    log "FAIL: compose config"
    fail=1
  fi

  step "构建 bot 镜像"
  if docker compose -f "$COMPOSE" --env-file "$ENVFILE" build \
       --build-arg "PIP_INDEX_URL=$PIP" bot >>"$LOG" 2>&1; then
    log "ok"
  else
    log "FAIL: build"
    fail=1
  fi

  step "镜像内冒烟"
  SMOKE=$(docker compose -f "$COMPOSE" --env-file "$ENVFILE" run --rm -T --no-deps \
          bot python tests/test_smoke_bot.py 2>&1)
  printf '%s\n' "$SMOKE" >>"$LOG"
  if printf '%s' "$SMOKE" | grep -q '^PASS'; then
    checks=$(printf '%s' "$SMOKE" | grep -oE '[0-9]+ checks' | head -1 | grep -oE '[0-9]+')
    checks=${checks:-0}
    log "ok（${checks} checks）"
  else
    log "FAIL: smoke"
    fail=1
  fi

  step "依赖实录与镜像一致"
  if bash scripts/check-lock.sh >>"$LOG" 2>&1; then
    log "ok"
  else
    log "FAIL: check-lock"
    fail=1
  fi

  step "/v1 清单对账"
  TOKEN="${SERVICE_TOKEN:-$(sed -n 's/^SERVICE_TOKEN=//p' "$ENVFILE" 2>/dev/null | head -1)}"
  if [ -z "$TOKEN" ]; then
    log "SKIP: 没拿到 SERVICE_TOKEN（对账不能在「不知道」的时候判绿）"
    fail=1
  else
    REC=$(docker compose -f "$COMPOSE" --env-file "$ENVFILE" run --rm -T --no-deps \
          -e "PANEL_BASE=$PANEL_BASE" -e "SERVICE_TOKEN=$TOKEN" \
          bot python scripts/check-v1-manifest.py --unused unused.json 2>&1)
    printf '%s\n' "$REC" >>"$LOG"
    if printf '%s' "$REC" | grep -q 'RESULT: PASS'; then
      log "ok"
    else
      log "FAIL: 清单对账"
      fail=1
    fi
  fi

  # 机器可读的三行：顺序固定，两边核对时不用猜
  log ""
  if [ "$fail" -eq 0 ]; then log "RESULT: PASS"; else log "RESULT: FAIL"; fi
  log "checks=$checks"
  log "at=$(date -Iseconds)"
} 2>&1 | tee -a "$LOG" >/dev/null

# 上面的 tee 把输出吞给日志了，这里把最后三行再打一遍给调用方
tail -3 "$LOG"
exit "$fail"
