#!/usr/bin/env bash
# 比对 requirements.lock.txt 与镜像里真实的包版本。
#
# 为什么要有这条：锁文件是「记录」，Dockerfile 不会读它——于是它**只会悄悄过期**。
# 过期后的坏处不是构建失败，而是别人照它复现出一套「看起来一致、其实不同」的环境，
# 排障时会被带偏。CI 里跑一次，改了依赖没刷新就红。
#
# 用法：
#   bash scripts/check-lock.sh                      # 比 wat-bot-bot:latest
#   IMAGE=wat-bot-bot:dev bash scripts/check-lock.sh
set -euo pipefail

IMAGE="${IMAGE:-wat-bot-bot:latest}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
LOCK="$HERE/requirements.lock.txt"

if [ ! -f "$LOCK" ]; then
  echo "没有 $LOCK：先跑 bash scripts/lock-requirements.sh" >&2
  exit 2
fi

# 锁文件去掉注释与空行，与 freeze 的排序输出直接比
grep -v '^#' "$LOCK" | grep -v '^[[:space:]]*$' | sort -u > /tmp/lock.want
docker run --rm --entrypoint python "$IMAGE" \
  -m pip freeze --disable-pip-version-check | sort -u > /tmp/lock.got

if diff -u /tmp/lock.want /tmp/lock.got; then
  echo "锁文件与镜像一致：$(wc -l < /tmp/lock.got | tr -d ' ') 个包（$IMAGE）"
else
  echo "锁文件与镜像不一致：跑 bash scripts/lock-requirements.sh 刷新，别手改" >&2
  exit 1
fi
