#!/bin/bash
# ============================================================
# 共用：確保 adb 有可用裝置
# 順序：已連線 → adb mDNS → USB 在就開 tcpip 5555 並用 Wi-Fi IP → 上次成功的 IP
# 成功時把裝置序號印到 stdout、回傳 0；失敗回傳 1。
# ============================================================
ADB="${ADB:-$(command -v adb 2>/dev/null)}"
[ -x "$ADB" ] || ADB="/opt/homebrew/bin/adb"
LAST_IP_FILE="$HOME/.adb_last_ip"
VERBOSE="${ADB_ENSURE_VERBOSE:-0}"

_adb_first_device() { "$ADB" devices | awk '$2=="device"{print $1; exit}'; }
_adb_log() { [ "$VERBOSE" = "1" ] && echo "$1" >&2; }

adb_wifi_ip() {
  "$ADB" shell ip -4 addr show wlan0 2>/dev/null \
    | awk '/inet /{sub("/.*","",$2); print $2; exit}'
}

ensure_adb_device() {
  [ -x "$ADB" ] || { echo "找不到 adb 執行檔" >&2; return 1; }

  "$ADB" start-server >/dev/null 2>&1
  local dev ip svc wireless usb_dev
  wireless=$("$ADB" devices | awk '$2=="device" && $1 ~ /:[0-9]+$/ {print $1; exit}')
  if [ -n "$wireless" ]; then
    printf '%s\n' "${wireless%:*}" > "$LAST_IP_FILE"
    echo "$wireless"; return 0
  fi

  # 只有 USB：順手把無線也開好（tcpip 5555），拔線後才不會突然找不到手機
  usb_dev=$("$ADB" devices -l | awk '$2=="device" && /usb:/ {print $1; exit}')
  if [ -n "$usb_dev" ]; then
    ip=$(adb_wifi_ip)
    if [ -n "$ip" ]; then
      _adb_log "USB 偵測到 Wi-Fi IP $ip，切 tcpip 5555"
      "$ADB" tcpip 5555 >/dev/null 2>&1
      sleep 1
      "$ADB" connect "$ip:5555" >/dev/null 2>&1
      printf '%s\n' "$ip" > "$LAST_IP_FILE"
    fi
    echo "$usb_dev"
    return 0
  fi

  # 1) adb 內建 mDNS（比 macOS dns-sd 可靠；dns-sd 在這台常拿不到結果）
  "$ADB" mdns check >/dev/null 2>&1
  svc=$("$ADB" mdns services 2>/dev/null | awk '/_adb-tls-connect/{print $NF; exit}')
  if [ -n "$svc" ]; then
    _adb_log "mDNS 找到 $svc"
    "$ADB" connect "$svc" >/dev/null 2>&1
    dev=$(_adb_first_device)
    [ -n "$dev" ] && { echo "$dev"; return 0; }
  fi

  # 2) 上次成功的 IP（拔掉 USB 後最快恢復）
  if [ -f "$LAST_IP_FILE" ]; then
    ip=$(cat "$LAST_IP_FILE" 2>/dev/null)
    if [ -n "$ip" ]; then
      _adb_log "嘗試上次的 IP $ip:5555"
      "$ADB" connect "$ip:5555" >/dev/null 2>&1
      sleep 1
      dev=$(_adb_first_device)
      [ -n "$dev" ] && { echo "$dev"; return 0; }
    fi
  fi

  return 1
}
