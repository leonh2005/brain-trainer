#!/bin/bash
# 每天 00:00 透過無線 adb (Wireless debugging) 重開 Pixel 5，緩解長時間不重開機累積的記憶體壓力（含App推播連鎖卡死ANR）。
# 手機需與 Mac 在同一區網、開啟 Wi-Fi、Wireless debugging 已在 Developer options 開啟（一次性設定，重開機後仍持續有效）。
LOG=/Users/steven/CCProject/logs/phone_reboot.log
ADB=/opt/homebrew/bin/adb

# 2026-12-20 停用：自動重開機後 Android 無線偵錯會關掉 → 白天 CMB 回家自動腳本抓不到手機。
# 要恢復：刪掉 ~/.phone_reboot_disabled 即恢復原本行為。
if [ -f "$HOME/.phone_reboot_disabled" ]; then
  echo "$(date '+%Y-%m-%d %H:%M:%S') 已停用（~/.phone_reboot_disabled）" >> "$LOG"
  exit 0
fi

echo "$(date '+%Y-%m-%d %H:%M:%S') 開始嘗試重開手機" >> "$LOG"
"$ADB" start-server >> "$LOG" 2>&1
sleep 5

source /Users/steven/CCProject/scripts/adb_ensure_device.sh
TARGET=$(ensure_adb_device)
if [ -z "$TARGET" ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') 找不到無線 adb 裝置，跳過（手機可能離線或不在同一網路）" >> "$LOG"
    exit 1
fi

"$ADB" -s "$TARGET" shell reboot >> "$LOG" 2>&1
echo "$(date '+%Y-%m-%d %H:%M:%S') 已送出重開機指令：$TARGET" >> "$LOG"
