#!/usr/bin/env bash
# 宿主 CI：构建镜像 + 镜像内冒烟 + 依赖实录 + `/v1` 清单对账，一行结论。
#
#   bash scripts/host-ci.sh                 # 全跑，日志落 /var/log/wat-ci.log
#   LOG=./ci.log bash scripts/host-ci.sh    # 换个日志位置（本地调试用）
#
# 为什么在宿主跑而不是 GHA：私有仓的 GHA 分钟数已耗尽，而且**在线对账必须连面板**
# （`/v1/docs/v1-endpoints.json` 在 `app:8010` 上）——runner 连不到这个网络。
# 离线对账（本仓 `docs/v1-endpoints.json` 快照）不依赖网络，放在构建之前：契约漂移
# 不该先花一次镜像构建。
#
# 输出契约（与面板侧统一，两边互相核对的就靠这三行）：
#   RESULT: PASS|FAIL
#   checks=<n>
#   at=<ISO8601>
#
# 退出码：0 全过；1 有任一步失败（含「没拿到 SERVICE_TOKEN 所以对账没跑」）。
set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE="$REPO/docker-compose.bot.yml"
ENVFILE="${ENVFILE:-/root/work-as-team/.env}"
LOG="${LOG:-/var/log/wat-ci.log}"
PIP="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
PANEL_BASE="${PANEL_BASE:-http://app:8010}"

cd "$REPO" || exit 1
mkdir -p "$(dirname "$LOG")" 2>/dev/null || LOG="$REPO/ci.log"
: > "${LOG}.tmp" 2>/dev/null || LOG="$REPO/ci.log"

fail=0
checks=0
# 只打印，不落盘：落盘由最后那一次 tee 统一做（早先 log() 自己也 tee，
# 外层又 tee，日志里每一行都出现两遍——排查时会以为自己跑了两遍）。
log() { printf '%s\n' "$*"; }

run() {
  log ""
  log "== $* =="

  log "-- compose 语法"
  if docker compose -f "$COMPOSE" --env-file "$ENVFILE" config -q 2>&1; then
    log "ok"
  else
    log "FAIL: compose config"
    fail=1
  fi

  log "-- /v1 契约对账（离线：本仓快照）"
  if python3 scripts/check-v1-manifest.py \
       --manifest docs/v1-endpoints.json --unused unused.json 2>&1 | tail -3; then
    log "ok"
  else
    log "FAIL: 离线对账（契约漂移，改代码或同步快照）"
    fail=1
  fi

  log "-- 构建 bot 镜像"
  if docker compose -f "$COMPOSE" --env-file "$ENVFILE" build \
       --build-arg "PIP_INDEX_URL=$PIP" bot 2>&1 | tail -2; then
    log "ok"
  else
    log "FAIL: build"
    fail=1
  fi

  log "-- 镜像内冒烟"
  local smoke
  smoke=$(docker compose -f "$COMPOSE" --env-file "$ENVFILE" run --rm -T --no-deps \
          bot python tests/test_smoke_bot.py 2>&1)
  printf '%s\n' "$smoke" | tail -6
  if printf '%s' "$smoke" | grep -q '^PASS'; then
    checks=$(printf '%s' "$smoke" | grep -oE '[0-9]+ checks' | head -1 | grep -oE '[0-9]+')
    checks=${checks:-0}
    log "ok（${checks} checks）"
  else
    # 失败时也把条数报出来：checks=0 看起来像「没跑」，其实是「跑了但红了」。
    checks=$(printf '%s' "$smoke" | grep -oE '[0-9]+ checks' | head -1 | grep -oE '[0-9]+')
    checks=${checks:-0}
    log "FAIL: smoke（${checks} checks 里有红的）"
    fail=1
  fi

  log "-- 依赖实录与镜像一致"
  if bash scripts/check-lock.sh 2>&1 | tail -2; then
    log "ok"
  else
    log "FAIL: check-lock"
    fail=1
  fi

  log "-- /v1 清单对账"
  local token token_src
  token="${SERVICE_TOKEN:-}"
  token_src="环境变量"
  if [ -z "$token" ] && [ -r "$ENVFILE" ]; then
    token=$(sed -n 's/^SERVICE_TOKEN=//p' "$ENVFILE" | head -1)
    token_src="$ENVFILE"
  fi
  if [ -z "$token" ]; then
    log "SKIP: 没拿到 SERVICE_TOKEN（对账不能在「不知道」的时候判绿）"
    fail=1
  else
    local rec
    rec=$(docker compose -f "$COMPOSE" --env-file "$ENVFILE" run --rm -T --no-deps \
          -e "PANEL_BASE=$PANEL_BASE" -e "SERVICE_TOKEN=$token" \
          bot python scripts/check-v1-manifest.py --unused unused.json 2>&1)
    printf '%s\n' "$rec" | tail -4
    if printf '%s' "$rec" | grep -q 'RESULT: PASS'; then
      log "ok（token 来自 $token_src）"
    else
      log "FAIL: 清单对账"
      fail=1
    fi
  fi
}

{
  log "=== host-ci $(date '+%F %T') ==="
  run "$@"
  log ""
  if [ "$fail" -eq 0 ]; then log "RESULT: PASS"; else log "RESULT: FAIL"; fi
  log "checks=$checks"
  log "at=$(date -Iseconds)"
} 2>&1 | tee -a "$LOG" | tail -3

exit "$fail"
