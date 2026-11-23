#!/bin/sh
# 隐私扫描：把「这台机器上的真实值」挡在仓库外。
#
#   sh scripts/pii-scan.sh        # 扫工作树；退出码 0=干净，1=有命中
#
# 判据是「形状 + 白名单」：具体值会换（换 IP、换小号），形状不会；
# 而形状必然误报，所以凡是合成值都写进 .pii-allow（一行一个，按字面匹配）。
#
# 两类会被拦下：
#   1. 真实域名 / 历史 IP / @qq.com 邮箱  —— 直接给真实值，没得商量
#   2. 9–11 位连续数字                    —— 可能是 QQ 号 / 群号
set -u

ALLOW_FILE=".pii-allow"
[ -f "$ALLOW_FILE" ] || { echo "缺 $ALLOW_FILE（合成值白名单）" >&2; exit 1; }
ALLOW=$(grep -vE '^[[:space:]]*(#|$)' "$ALLOW_FILE" | paste -sd'|' -)

# 明确要拦下的真实值（换机器时只改这一段）
HARD='wat\.example\.invalid|42\.121\.221\.78|1(15|21)\.(29|41|196)\.[0-9]{1,3}\.[0-9]{1,3}|@qq\.com'

hits=0
files=$(git ls-files | grep -vE '\.(png|jpg|jpeg|gif|webp|zip|gz|tar|silk|wav|mp3|onnx|pth|ckpt)$')
for f in $files; do
  [ -f "$f" ] || continue
  case "$f" in scripts/pii-scan.sh|"$ALLOW_FILE") continue ;; esac

  out=$(grep -nE "$HARD" "$f" 2>/dev/null | head -3)
  if [ -n "$out" ]; then
    printf '× %s\n%s\n' "$f" "$out"
    hits=$((hits+1))
    continue
  fi

  out=$(grep -nE '(^|[^0-9])[0-9]{9,11}([^0-9]|$)' "$f" 2>/dev/null \
        | grep -vE "($ALLOW)" | head -3)
  if [ -n "$out" ]; then
    printf '? %s（9–11 位数字；是合成值就写进 %s）\n%s\n' "$f" "$ALLOW_FILE" "$out"
    hits=$((hits+1))
  fi
done

if [ "$hits" -eq 0 ]; then
  echo "clean：没有发现真实值"
  exit 0
fi
echo
echo "有 $hits 个文件命中。真实的号/域名/IP 不进仓库，换成占位（见 README「脱敏与扫描」）。"
exit 1
