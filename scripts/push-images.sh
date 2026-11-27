#!/usr/bin/env bash
# 把自建的四个镜像推到 ACR 个人版（单级仓库名）。
#
#   ACR_REGISTRY=registry.cn-hangzhou.aliyuncs.com \
#   ACR_USER=... ACR_PASS=... bash scripts/push-images.sh v0.2.0
#
# 只推 bot / brain / stt / gsv；napcat、redis-bot 用上游镜像 + digest 固定，不自己存。
#
# 为什么「只在打 tag 时推」：bot 镜像 1.2 GB（torch + funasr），日常构建就推是纯浪费带宽。
# 为什么不用 `latest`：`latest` 让人无法回答「线上这份是哪个提交」，而 `<sha12>` 能。
set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || exit 1

TAG="${1:-}"
SHA=$(git rev-parse --short=12 HEAD 2>/dev/null || echo "unknown")
REGISTRY="${ACR_REGISTRY:-}"
USER_="${ACR_USER:-}"
PASS_="${ACR_PASS:-}"
NAMESPACE="${ACR_NAMESPACE:-qwspace}"

if [ -z "$TAG" ]; then
  echo "用法：bash scripts/push-images.sh v0.2.0   （必须显式给版本号，别用 latest）" >&2
  exit 2
fi
case "$TAG" in
  latest) echo "拒绝推 latest：线上那份就再也说不清是哪个提交了" >&2; exit 2 ;;
esac
if [ -z "$REGISTRY" ] || [ -z "$USER_" ] || [ -z "$PASS_" ]; then
  echo "缺 ACR_REGISTRY / ACR_USER / ACR_PASS（只从环境来，不写进仓库）" >&2
  exit 2
fi
if [ -n "$(git status --porcelain)" ]; then
  echo "工作树不干净，先提交再打 tag（推出去的镜像要能对上提交）" >&2
  exit 2
fi
if ! git describe --tags --exact-match "$TAG" >/dev/null 2>&1; then
  echo "本机没有 tag $TAG：先 git tag -a $TAG -m '...' 并推到远端，再推镜像" >&2
  exit 2
fi

echo "$PASS_" | docker login "$REGISTRY" -u "$USER_" --password-stdin >/dev/null || {
  echo "docker login 失败" >&2; exit 1; }

# 服务 → 本仓 compose 里的构建目标（与 docker-compose.bot.yml 的键名一致）
SERVICES="bot brain stt gsv"
fail=0
for svc in $SERVICES; do
  local_tag="wat-bot-$svc:latest"
  if ! docker image inspect "$local_tag" >/dev/null 2>&1; then
    echo "[push] 本机没有 $local_tag，先构建："
    echo "       docker compose -f docker-compose.bot.yml build $svc"
    fail=1
    continue
  fi
  for t in "$TAG" "$SHA"; do
    dest="$REGISTRY/$NAMESPACE/pbot-$svc:$t"
    docker tag "$local_tag" "$dest" && echo "[push] $dest" && docker push "$dest" || fail=1
  done
done

[ "$fail" -eq 0 ] || exit 1
echo
echo "推完了。给部署侧的两行："
echo "  pbot-bot = $REGISTRY/$NAMESPACE/pbot-bot:$TAG   # 或 :$SHA（可追溯到提交）"
