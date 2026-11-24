#!/bin/sh
# 隐私扫描：把「这台机器上的真实值」挡在仓库外。
#
#   sh scripts/pii-scan.sh            # 扫工作树；退出码 0=干净，1=有命中
#   sh scripts/pii-scan.sh --strict   # 缺硬名单直接失败（pre-commit / CI 用）
#
# 为什么要有 --strict：本地开发允许「没有 .pii-hard.local → 只扫号码形状」，
# 但那在 CI 里等于**默认通过**——降级到底可不可见，取决于人有没有读那行 warn。
#
# 判据是「形状 + 白名单」：具体值会换（换 IP、换小号），形状不会；
# 而形状必然误报，所以凡是编出来的值都写进 .pii-allow（一行一个，按字面匹配）。
#
# 真实的域名/IP 这类「一定得拦」的值**不写进这个脚本**——脚本本身也要发布。
# 它们放在 .pii-hard.local（已被 .gitignore 排除，只在跑它的机器上存在）。
set -u

STRICT=0
case "${1:-}" in
  --strict) STRICT=1 ;;
  "") ;;
  *) echo "用法：$0 [--strict]" >&2; exit 2 ;;
esac

ALLOW_FILE=".pii-allow"
HARD_FILE=".pii-hard.local"

[ -f "$ALLOW_FILE" ] || { echo "缺 $ALLOW_FILE（合成值白名单，见 README）" >&2; exit 1; }
ALLOW=$(grep -vE '^[[:space:]]*(#|$)' "$ALLOW_FILE" | paste -sd'|' -)

HARD=""
if [ -f "$HARD_FILE" ]; then
  HARD=$(grep -vE '^[[:space:]]*(#|$)' "$HARD_FILE" | paste -sd'|' -)
elif [ "$STRICT" = "1" ]; then
  echo "strict: 缺 $HARD_FILE —— 硬名单没配就退出（照 .pii-hard.example 建一份）" >&2
  exit 2
else
  echo "warn: 没有 $HARD_FILE —— 只做形状扫描（真域名/真 IP 类拦不住）" >&2
fi

hits=0
# 文件清单用 `git ls-files` 全量——**不排除 *.example**。
# 示例文件也在仓库里，往里面抄真值等于换个地方泄露（2026-11-24 面板仓踩过，
# 因为他们把 `*.example` 整类排除了，于是"硬名单有它"和"示例里有它"能同时成立）。
# 这条由 scripts/pii-scan-selftest.sh 钉住：注入 → 必须红；还原 → 必须绿。
files=$(git ls-files | grep -vE '\.(png|jpg|jpeg|gif|webp|zip|gz|tar|silk|wav|mp3|onnx|pth|ckpt)$')
for f in $files; do
  [ -f "$f" ] || continue
  case "$f" in scripts/pii-scan.sh|"$ALLOW_FILE"|"$HARD_FILE") continue ;; esac

  if [ -n "$HARD" ]; then
    out=$(grep -nE "$HARD" "$f" 2>/dev/null | head -3)
    if [ -n "$out" ]; then
      printf '× %s\n%s\n' "$f" "$out"
      hits=$((hits+1))
      continue
    fi
  fi

  out=$(grep -nE '(^|[^0-9])[0-9]{9,11}([^0-9]|$)' "$f" 2>/dev/null \
        | grep -vE "($ALLOW)" | head -3)
  if [ -n "$out" ]; then
    printf '? %s（9–11 位数字；是编的就写进 %s）\n%s\n' "$f" "$ALLOW_FILE" "$out"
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
