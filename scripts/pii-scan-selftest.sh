#!/bin/sh
# 扫描器自检：证明「示例文件不是盲区」。
#
# 背景：2026-11-24 面板仓与 bot 仓各踩过一次同一形状的坑——
# `.pii-hard.local` 里写着真 dump 名，而 `.pii-hard.example` 里**也抄了同一个真名**。
# 面板那边当时把 `*.example` 整类排除在文件清单外，于是「硬名单有它」与「示例里有它」
# 可以同时成立而不报警。
#
# 本仓的做法是**不排除任何被跟踪文件**（只用 `git ls-files` 取清单，跳过
# `.pii-hard.local` / `.pii-allow` / 脚本自身），所以示例文件本来就在扫描范围内。
# 这个自检用来把这句话钉住：往示例文件里注一个硬名单值，扫描必须红；还原后必须绿。
#
#   sh scripts/pii-scan-selftest.sh
#   退出码 0 = 扫描器按预期工作；1 = 有问题（或环境不满足）
set -u

HARD_FILE=".pii-hard.local"
EXAMPLE=".pii-hard.example"
[ -f "$HARD_FILE" ] || { echo "跳过：没有 $HARD_FILE（自检需要一份真实硬名单）"; exit 0; }
[ -f "$EXAMPLE" ] || { echo "失败：没有 $EXAMPLE"; exit 1; }

# 取硬名单里第一条「纯字面」的值——不能带正则元字符。
# 硬名单条目本来是 grep -E 正则（如 `wat\.example\.invalid`），把正则原文注入文件
# 等于注入了反斜杠，扫描器按正则去匹配它自己当然匹配不上，自检会假红。
VALUE=$(grep -vE '^[[:space:]]*(#|$)' "$HARD_FILE" | grep -E '^[A-Za-z0-9._@-]+$' | head -1)
[ -n "$VALUE" ] || { echo "跳过：$HARD_FILE 里没有纯字面条目（都是正则）"; exit 0; }

cp "$EXAMPLE" "$EXAMPLE.selftest.bak"
trap 'mv -f "$EXAMPLE.selftest.bak" "$EXAMPLE" 2>/dev/null' EXIT INT TERM

printf '\n# selftest: 这一行故意注入一个硬名单值，扫描必须报出来\n# %s\n' "$VALUE" >> "$EXAMPLE"

out=$(sh scripts/pii-scan.sh --strict 2>&1)
rc=$?

if [ "$rc" -eq 0 ]; then
  echo "失败：注入了硬名单值，扫描仍是绿的"
  echo "$out"
  exit 1
fi
printf '%s\n' "$out" | grep -q "$EXAMPLE" || {
  echo "失败：扫描红了，但没有点名 $EXAMPLE"
  echo "$out"
  exit 1
}

mv -f "$EXAMPLE.selftest.bak" "$EXAMPLE"
trap - EXIT INT TERM
sh scripts/pii-scan.sh --strict >/dev/null 2>&1 || {
  echo "失败：还原之后扫描不绿了——$EXAMPLE 可能被改坏"
  exit 1
}

echo "ok：示例文件在扫描范围内（注入 → 红；还原 → 绿）"
