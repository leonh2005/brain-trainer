#!/bin/bash
# 把 Oracle VM 的 LLM 代理（8081）與 WebUI（8082）接到本機
# 用法：bash ~/CCProject/scripts/vm-llm-tunnel.sh          （前景，Ctrl+C 結束）
#       bash ~/CCProject/scripts/vm-llm-tunnel.sh -d       （背景，記錄 PID 到 /tmp/vm-llm-tunnel.pid）
set -u
HOST=ubuntu@161.33.42.181
PORT=4546
KEY=$HOME/.ssh/oracle_line_bot
PIDFILE=/tmp/vm-llm-tunnel.pid

if [ "${1:-}" = "-d" ]; then
  if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    echo "已在跑（PID $(cat "$PIDFILE")）"; exit 0
  fi
  nohup ssh -p "$PORT" -i "$KEY" -N \
    -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
    -L 8081:127.0.0.1:8081 -L 8082:127.0.0.1:8082 "$HOST" \
    >/tmp/vm-llm-tunnel.log 2>&1 &
  echo $! > "$PIDFILE"
  sleep 2
  echo "背景啟動 PID $(cat "$PIDFILE")"
  echo "  API : http://127.0.0.1:8081/v1"
  echo "  WebUI: http://127.0.0.1:8082"
  exit 0
fi

exec ssh -p "$PORT" -i "$KEY" -N \
  -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -L 8081:127.0.0.1:8081 -L 8082:127.0.0.1:8082 "$HOST"
