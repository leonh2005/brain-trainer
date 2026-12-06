#!/bin/bash
# 用官方 google-colab-cli 跑 Wan 2.2 TI2V-5B（T4 / GGUF Q4）
# 用法：bash ~/CCProject/scripts/colab_wan/run_wan_colab.sh
set -u
COLAB="$HOME/.venvs/colab/bin/colab"
HERE="$(cd "$(dirname "$0")" && pwd)"
S=wan-t4
OUT="$HERE/out"
mkdir -p "$OUT"

echo "=== usage ==="
"$COLAB" usage 2>&1 | tail -4

echo "=== new session ==="
if ! "$COLAB" new -s "$S" --gpu T4 2>&1 | tee /tmp/wan_new.log | tail -3; then :; fi
if grep -q "503\|error\|Error" /tmp/wan_new.log; then
  echo "!! 開不了 T4：可能是今日額度或容量（見上）"
  exit 1
fi

echo "=== exec（生成，最長 45 分） ==="
"$COLAB" exec -s "$S" --timeout 0 -f "$HERE/wan22_comfy_t4.py"

echo "=== download ==="
for f in $("$COLAB" ls -s "$S" /content/ComfyUI/output 2>/dev/null | grep -o 'wan22_t4[^ ]*\.webm' | sort -u); do
  echo "抓 $f"
  "$COLAB" download -s "$S" "/content/ComfyUI/output/$f" "$OUT/$f"
done
ls -lh "$OUT"

echo "=== stop ==="
"$COLAB" stop -s "$S"
