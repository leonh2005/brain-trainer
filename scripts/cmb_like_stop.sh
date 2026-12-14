#!/bin/bash
# ============================================================
# Coffee Meets Bagel 自動按心 — 停止
# ============================================================
# 2026-11-30 修：SDK adb 路徑已不存在，改用 PATH 上的 adb（同 cmb_like_start.sh）
ADB=$(command -v adb 2>/dev/null)
[ -x "$ADB" ] || ADB="/opt/homebrew/bin/adb"
PIDF="$HOME/.cmb_like.pid"

# 1. 通知手機端的迴圈停止（最主要的停止機制）
DEV=$("$ADB" devices | awk '$2=="device"{print $1; exit}')
if [ -n "$DEV" ]; then
  "$ADB" -s "$DEV" shell 'touch /sdcard/cmb_stop' 2>/dev/null
fi

# 2. 砍掉本機殘留的 adb shell 程序
if [ -f "$PIDF" ]; then
  PID=$(cat "$PIDF")
  # 確認該 PID 真的是 adb（PID 被重用時不會誤殺別的程序）
  if ps -p "$PID" -o comm= 2>/dev/null | grep -qE '(^|/)adb$'; then
    kill "$PID" 2>/dev/null
    sleep 1
    kill -9 "$PID" 2>/dev/null
    echo "⏹  已停止 (PID $PID)"
  else
    echo "（程序已不在執行）"
  fi
  rm -f "$PIDF"
else
  echo "（找不到執行中的記錄）"
fi

# 3. 清除手機端殘留檔
if [ -n "$DEV" ]; then
  "$ADB" -s "$DEV" shell 'rm -f /sdcard/cmb.xml /sdcard/cmb_stop' 2>/dev/null
fi
