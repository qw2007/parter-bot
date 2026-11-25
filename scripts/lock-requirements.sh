#!/usr/bin/env bash
# 刷新 requirements.lock.txt：从**已经建好的镜像**里取真实版本。
#
# 为什么不是 `pip freeze` 本机：本机装的未必是镜像里那套（版本、平台标记、可选依赖都可能不同），
# 而写进锁文件的意义正是「和我们实际跑的是同一套」。
#
# 用法：
#   bash scripts/lock-requirements.sh            # 从 wat-bot-bot:latest 取
#   IMAGE=wat-bot-bot:dev OUT=req.lock bash scripts/lock-requirements.sh
set -euo pipefail

IMAGE="${IMAGE:-wat-bot-bot:latest}"
OUT="${OUT:-requirements.lock.txt}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"

HEADER='# 运行时依赖的**真实版本**（从已经建好的镜像里 pip freeze 出来）。
#
# 这份文件是记录与复现用的，不是 Dockerfile 的构建输入——镜像仍按 requirements.txt 装。
# 用途有两个：
#   1. 别人想复现「和我们跑的一模一样的那套包」：pip install -r requirements.lock.txt
#   2. CI 里比对「锁文件对不上镜像」：bash scripts/check-lock.sh
#
# 刷新办法：bash scripts/lock-requirements.sh   （从 '"$IMAGE"' 里取）
# 最后刷新：'"$(date +%F)"'，镜像 '"$IMAGE"'
'

docker run --rm --entrypoint python "$IMAGE" \
  -m pip freeze --disable-pip-version-check \
  | sort -u > "$HERE/.lock.tmp"

{ printf '%s\n' "$HEADER"; cat "$HERE/.lock.tmp"; } > "$HERE/$OUT"
rm -f "$HERE/.lock.tmp"

echo "写好 $OUT：$(grep -c '==' "$HERE/$OUT" || true) 个包（源镜像 $IMAGE）"
