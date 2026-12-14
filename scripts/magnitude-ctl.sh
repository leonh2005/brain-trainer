#!/bin/bash
# Magnitude 控制器：平時不開，需要時才啟動
#   bash magnitude-ctl.sh start           啟動服務（模型仍是未載入狀態）
#   bash magnitude-ctl.sh load MTP-Q5_K   載入模型（會吃記憶體）
#   bash magnitude-ctl.sh stop            停止服務（順便卸載模型）
#   bash magnitude-ctl.sh status          看狀態
#
# 設計原則：不裝 LaunchAgent，開機不會自動跑；記憶體 16 GB 很緊，用到才開。
set -u
M=/Applications/Magnitude.app/Contents/Resources/magnitude
PIDFILE=/tmp/magnitude-serve.pid
LOG=/tmp/magnitude-serve.log

running() {
  LC_ALL=C pgrep -f "Resources/magnitude serve" >/dev/null 2>&1 && return 0
  [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null
}

case "${1:-status}" in
  start)
    if running; then echo "已在跑（PID $(cat "$PIDFILE")）"; exit 0; fi
    nohup "$M" serve >"$LOG" 2>&1 &
    echo $! > "$PIDFILE"
    sleep 3
    if running; then
      echo "已啟動 PID $(cat "$PIDFILE")"
      echo "  API   : http://127.0.0.1:$(grep -oE 'port [0-9]+' "$LOG" | head -1 | awk '{print $2}' || echo 8080)"
      echo "  模型  : 尚未載入（要用時下 load）"
    else
      echo "啟動失敗，看 $LOG"; tail -5 "$LOG"
    fi
    ;;
  stop)
    if running; then
      "$M" models stop 2>/dev/null | tail -1
      kill "$(cat "$PIDFILE")" 2>/dev/null
      rm -f "$PIDFILE"
      echo "已停止"
    else
      echo "沒在跑"
    fi
    ;;
  load)
    if ! running; then echo "服務沒開，先跑 start"; exit 1; fi
    "$M" models load "${2:?需要模型 id}" 2>&1 | tail -3
    ;;
  list)
    if ! running; then echo "服務沒開，先跑 start"; exit 1; fi
    "$M" models list 2>&1 | tail -10
    ;;
  status)
    if running; then
      echo "服務：執行中（PID $(LC_ALL=C pgrep -f "Resources/magnitude serve" | head -1)）"
      "$M" models list 2>&1 | tail -6
    else
      echo "服務：未啟動（需要時跑 start）"
    fi
    ;;
  *)
    echo "用法：$0 {start|stop|load <model>|list|status}"; exit 1;;
esac
