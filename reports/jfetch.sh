#!/bin/bash
# 用 r.jina.ai 讀取被封鎖的電商／品牌頁，輸出 markdown
# 用法: ./jfetch.sh <url> [grep關鍵字...]
u="$1"; shift
out=$(curl -s -m 60 -A "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131 Safari/537.36" "https://r.jina.ai/$u")
if [ $# -gt 0 ]; then
  echo "$out" | grep -n -i -E "$*" | head -60
else
  echo "$out"
fi
