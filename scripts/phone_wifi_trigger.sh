#!/bin/bash
# 手機「從戶外回到家、重新連上 WiFi」後 20 分鐘，自動執行 CMB 按心。
# 由 LaunchAgent com.steven.phone-wifi-trigger 每 60 秒呼叫一次（單次執行，不常駐）。
#
# 狀態機（存在 ~/.phone_wifi_state）：
#   last_online=1 且 now 在線          → 一直在家，不動作
#   last_online=0 且 now 在線          → 剛回家！first_seen=now 開始計時
#   計時中且滿 DELAY 且未執行           → 執行 CMB 一次（fired=1）
#   連續 OFFLINE_RESET 次離線           → 認定出門，重置（last_online=0）
#   短暫斷線（<OFFLINE_RESET 次）       → 不動，容忍 WiFi 抖動
#
# 首次啟動（無狀態檔）預設 last_online=1：若手機已在家，不會被誤判成「剛回家」。
#
# 測試：DELAY=3 OFFLINE_RESET=1 CMB_CMD="echo TEST" bash phone_wifi_trigger.sh

set -uo pipefail

PHONE_MAC="${PHONE_MAC:-f8:1a:2b:2f:29:15}"
PHONE_IP="${PHONE_IP:-192.168.68.100}"
DELAY="${DELAY:-1200}"                 # 回家後延遲（20 分鐘）
OFFLINE_RESET="${OFFLINE_RESET:-5}"    # 連續幾次離線（每次間隔 60s）才算真的出門
CMB_CMD="${CMB_CMD:-bash $HOME/CCProject/scripts/cmb_like_start.sh}"

# 測試/調參用覆蓋檔（launchd 不會傳 EnvironmentVariables，用檔案最可靠）
CONFIG="$HOME/.phone_wifi_config"
# shellcheck disable=SC1090
[ -f "$CONFIG" ] && . "$CONFIG"
STATE="$HOME/.phone_wifi_state"
LOG="$HOME/CCProject/logs/phone_wifi_trigger.log"
mkdir -p "$(dirname "$LOG")"

now=$(date +%s)

# ── 偵測手機在不在線（只用 ping：ARP 快取會讓已離線的手機看起來還在）──
# 2026-12-14 修：原用 arp -a 比對 MAC，手機飛航後 stale 條目仍顯示 MAC，
# 導致整個離線期間都被判在線、永遠等不到「回家」事件。ping 是即時的真實連通性。
online=0
for _ in 1 2; do
    ping -c1 -W500 "$PHONE_IP" >/dev/null 2>&1 && { online=1; break; }
    sleep 0.5
done
# 只信任 ping 通的「手機」：ping 後 ARP 條目已刷新，MAC 不符表示 .100 被別的裝置佔用
if [ "$online" -eq 1 ] && ! arp -a 2>/dev/null | grep -qi "$PHONE_MAC"; then
    online=0
fi

# ── 讀狀態（預設：假設手機已在家，不計時）──
last_online=1
first_seen=""
fired=0
offline_count=0
# shellcheck disable=SC1090
[ -f "$STATE" ] && . "$STATE" 2>/dev/null

if [ "$online" -eq 1 ]; then
    offline_count=0
    if [ "$last_online" -eq 0 ]; then
        # 從離線變成在線 = 剛回家
        first_seen=$now
        fired=0
        echo "$(date '+%F %T') 手機回家上線，開始計時 ${DELAY}s" >> "$LOG"
    fi
    last_online=1
    if [ -n "$first_seen" ] && [ "$fired" -eq 0 ] && [ $((now - first_seen)) -ge "$DELAY" ]; then
        echo "$(date '+%F %T') 已滿 ${DELAY}s，執行：$CMB_CMD" >> "$LOG"
        bash -c "$CMB_CMD" >> "$LOG" 2>&1
        fired=1
        echo "$(date '+%F %T') 執行完成" >> "$LOG"
    fi
else
    offline_count=$((offline_count + 1))
    if [ "$offline_count" -ge "$OFFLINE_RESET" ]; then
        if [ "$last_online" -eq 1 ] || [ -n "$first_seen" ]; then
            echo "$(date '+%F %T') 手機離家（連續 ${offline_count} 次離線），重置計時" >> "$LOG"
        fi
        last_online=0
        first_seen=""
        fired=0
    fi
fi

printf 'last_online=%s; first_seen="%s"; fired=%s; offline_count=%s\n' \
    "$last_online" "$first_seen" "$fired" "$offline_count" > "$STATE"
