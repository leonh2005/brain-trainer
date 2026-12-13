#!/bin/bash
# 手機連上家中 WiFi 20 分鐘後，自動喚醒並執行 CMB 按心。
# 由 LaunchAgent com.steven.phone-wifi-trigger 每 60 秒呼叫一次（單次執行，不常駐）。
#
# 狀態機（存在 ~/.phone_wifi_state）：
#   手機不在線          → 清空狀態
#   手機剛上線          → 記下 first_seen，開始計時
#   上線且滿 DELAY 秒   → 執行 CMB（只執行一次，fired=1）
#   手機離線            → 重置（下次上線重新計時）
#
# 測試用：CMB_CMD="echo would-run" DELAY=30 bash phone_wifi_trigger.sh

set -uo pipefail

PHONE_MAC="${PHONE_MAC:-f8:1a:2b:2f:29:15}"
PHONE_IP="${PHONE_IP:-192.168.68.100}"
DELAY="${DELAY:-1200}"   # 20 分鐘
CMB_CMD="${CMB_CMD:-bash $HOME/Desktop/cmb_like_start.sh}"
STATE="$HOME/.phone_wifi_state"
LOG="$HOME/CCProject/logs/phone_wifi_trigger.log"
mkdir -p "$(dirname "$LOG")"

now=$(date +%s)

# ── 偵測手機在不在線（ARP 表優先，沒有就 ping 一次再看）──
online=0
arp -a 2>/dev/null | grep -qi "$PHONE_MAC" && online=1
if [ "$online" -eq 0 ]; then
    ping -c1 -W500 "$PHONE_IP" >/dev/null 2>&1
    arp -a 2>/dev/null | grep -qi "$PHONE_MAC" && online=1
fi

# ── 讀狀態 ──
first_seen=""
fired=0
# shellcheck disable=SC1090
[ -f "$STATE" ] && . "$STATE" 2>/dev/null

if [ "$online" -eq 0 ]; then
    if [ -n "$first_seen" ]; then
        echo "$(date '+%F %T') 手機離線，計時重置" >> "$LOG"
    fi
    printf 'first_seen=""; fired=0\n' > "$STATE"
    exit 0
fi

if [ -z "$first_seen" ]; then
    printf 'first_seen="%s"; fired=0\n' "$now" > "$STATE"
    echo "$(date '+%F %T') 偵測到手機上線，開始計時 ${DELAY}s" >> "$LOG"
    exit 0
fi

if [ "$fired" -eq 0 ] && [ $((now - first_seen)) -ge "$DELAY" ]; then
    echo "$(date '+%F %T') 已滿 ${DELAY}s，執行：$CMB_CMD" >> "$LOG"
    bash -c "$CMB_CMD" >> "$LOG" 2>&1
    printf 'first_seen="%s"; fired=1\n' "$first_seen" > "$STATE"
    echo "$(date '+%F %T') 執行完成" >> "$LOG"
fi
