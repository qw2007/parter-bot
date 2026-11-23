#!/bin/sh
# 隐私与密钥扫描：把「这台机器上的真实值」挡在仓库外。
#
#   sh scripts/pii-scan.sh            # 扫工作树
#   sh scripts/pii-scan.sh --staged   # 只扫已 staged 的内容（pre-commit 用）
#
# 判据是「形状 + 占位白名单」，不是具体值清单：
# 具体值会换（换 IP、换小号），形状不会。
# 退出码 0 = 干净，1 = 有命中（打印文件:行:命中片段）。
set -u

MODE="${1:-worktree}"

# 占位（建仓时统一换成这套，必须放行）
ALLOW_NUMBERS='1000100010|1000100011|1000100012|2000100010|2000100011'
ALLOW_IPS='127\.0\.0\.1|0\.0\.0\.0|203\.0\.113\.[0-9]{1,3}|172\.18\.0\.1|10\.0\.0\.1|192\.168\.'

# 命中即算脏
PATTERNS="
wat.example.invalid
42\.121\.221\.78
115\.29\.[0-9]{1,3}\.[0-9]{1,3}
121\.(196|41)\.[0-9]{1,3}\.[0-9]{1,3}
@qq\.com
wat-[0-9]{8}-[0-9]{6}\.dump
(^|[^0-9])(${ALLOW_NUMBERS})([^0-9]|$)
"

# 上面最后一行的写法是「放行占位」的反向：先把占位抠掉，再看还剩不剩 9–11 位数字串。
hits=0
for f in $(git ls-files | grep -vE '\.(png|jpg|jpeg|gif|webp|zip|gz|tar|silk|wav|mp3|onnx|pth|ckpt)$'); do
  [ -f "$f" ] || continue
  case "$f" in
    scripts/pii-scan.sh) continue ;;
  esac
  for pat in 'wat\.example\.invalid' '42\.121\.221\.78' '1(15|21)\.(29|41|196)\.[0-9]{1,3}\.[0-9]{1,3}' '@qq\.com' 'wat-[0-9]{8}-[0-9]{6}\.dump'; do
    out=$(grep -nE "$pat" "$f" 2>/dev/null | head -3)
    [ -n "$out" ] && { printf '× %s\n%s\n' "$f" "$out"; hits=$((hits+1)); }
  done
  # 9–11 位连续数字，但排除占位与明显的时间戳/端口/ID
  out=$(grep -nE '(^|[^0-9])[0-9]{9,11}([^0-9]|$)' "$f" 2>/dev/null \
        | grep -vE "(${ALLOW_NUMBERS})" \
        | grep -vE '20[0-9]{2}-[0-9]{2}-[0-9]{2}|[0-9]{10,}\.dump|[0-9]{9,}ms' | head -3)
  [ -n "$out" ] && { printf '? %s（9–11 位数字，确认不是真号）\n%s\n' "$f" "$out"; hits=$((hits+1)); }
done

if [ "$hits" -eq 0 ]; then
  echo "clean：没有发现真实值（工作树）"
  exit 0
fi
echo
echo "有 $hits 处命中：真实的号/域名/IP/备份名不该进仓库；换成占位（见 README「脱敏与扫描」）"
exit 1
