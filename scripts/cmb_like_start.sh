#!/bin/bash
# ============================================================
# Coffee Meets Bagel 自動按心 — 啟動
#
# 流程：推薦頁點「愛心」→ 加訊息畫面點「喜歡」
#       → 若跳出付費彈窗，點最下方的「發送一個喜歡」（避開送花/訂閱）
# 結束：底部「推薦」徽章沒有數字時自動停止（沒有候選了）
# 停止：執行 cmb_like_stop.sh
# ============================================================
# 2026-11-30 修：原寫死 Android Studio SDK 路徑，~/Library/Android 於 11-29 被清空後
# adb 消失，裝置偵測永遠拿不到 → 「找不到手機」。改用 PATH 上的 adb，退回 Homebrew cask。
ADB=$(command -v adb 2>/dev/null)
[ -x "$ADB" ] || ADB="/opt/homebrew/bin/adb"
LOG="$HOME/CCProject/logs/cmb_like.log"
PIDF="$HOME/.cmb_like.pid"
NOTIFIER="$HOME/CCProject/scripts/cmb_notify.sh"
TOKEN_FILE="$HOME/CCProject/.secrets/telegram_token.txt"
TG_CHAT="7556217543"

notify() {
  local TOKEN; TOKEN=$(cat "$TOKEN_FILE" 2>/dev/null)
  [ -z "$TOKEN" ] && return 0
  curl -s -m 10 "https://api.telegram.org/bot$TOKEN/sendMessage" \
    -d chat_id="$TG_CHAT" --data-urlencode "text=$1" >/dev/null 2>&1
}

# 守門：PID 存在且該程序確實是 adb 才算在跑（PID 被重用時不會誤擋）
if [ -f "$PIDF" ] && ps -p "$(cat "$PIDF")" -o comm= 2>/dev/null | grep -qE '(^|/)adb$'; then
  echo "⚠️  已在執行中 (PID $(cat "$PIDF"))，如要停止請執行 cmb_like_stop.sh"
  exit 0
fi

# 自檢 1/6：adb 執行檔存在（11-30 的失敗就是這條；不先擋，會被誤報成「手機沒連」）
if [ ! -x "$ADB" ]; then
  MSG="❌ CMB 按心失敗：本機找不到 adb 執行檔（PATH 與 /opt/homebrew/bin 皆無）。"
  echo "$MSG"; notify "$MSG"; exit 1
fi

# 找裝置：USB → adb mDNS → USB 在就切 tcpip 5555 → 上次成功的 IP
# 2026-12-05 修：macOS 的 dns-sd 在這台拿不到 _adb-tls-connect（實測 0 結果），
# 改成 adb 內建 mdns + 固定 5555 兩條路；無線偵錯的隨機 port 不能寫死。
source "$HOME/CCProject/scripts/adb_ensure_device.sh"
DEV=$(ensure_adb_device)
[ -n "$DEV" ] && echo "📱 裝置: $DEV"
if [ -z "$DEV" ]; then
  MSG="❌ CMB 按心失敗：找不到手機（USB 未插、無線 adb 也連不上）。請確認手機已開無線偵錯或改插 USB。"
  echo "$MSG"
  notify "$MSG"
  exit 1
fi


# ── Preflight 自檢（2026-11-30）：把六種已知失敗模式轉成檢查，能修的自動修 ──
# 對照 project_cmb_like.md：①adb 路徑（上面已擋）②連線 ③螢幕鎖 ④App 前景
# ⑤uiautomator（下方原有 probe）⑥卡片狀態／座標（迴圈內已狀態感知，免檢查）

# 自檢 2/6：裝置看得到但無回應（unauthorized / offline）
if ! "$ADB" -s "$DEV" shell true >/dev/null 2>&1; then
  MSG="❌ CMB 按心失敗：adb 看得到 $DEV 但無回應（未授權或 offline），請在手機上重新允許 USB 偵錯。"
  echo "$MSG"; notify "$MSG"; exit 1
fi

# 自檢 3/6：螢幕休眠／鎖屏 → 喚醒、解鎖；解不開明確報錯（曾因鎖屏白跑整輪）
"$ADB" -s "$DEV" shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1
sleep 1
"$ADB" -s "$DEV" shell wm dismiss-keyguard >/dev/null 2>&1
sleep 1
FOCUS=$("$ADB" -s "$DEV" shell dumpsys window 2>/dev/null | grep -m1 mCurrentFocus)
if echo "$FOCUS" | grep -qE 'Keyguard|NotificationShade'; then
  "$ADB" -s "$DEV" shell input swipe 540 2000 540 600 300 >/dev/null 2>&1
  sleep 2
  FOCUS=$("$ADB" -s "$DEV" shell dumpsys window 2>/dev/null | grep -m1 mCurrentFocus)
  if echo "$FOCUS" | grep -qE 'Keyguard|NotificationShade'; then
    MSG="❌ CMB 按心失敗：螢幕鎖著（可能有 PIN），請先解鎖手機再跑。"
    echo "$MSG"; notify "$MSG"; exit 1
  fi
fi

# 自檢 4/6：CMB 不在前景 → 自動開啟（否則點擊落在別的 App 上）
if ! echo "$FOCUS" | grep -q coffeemeetsbagel; then
  echo "💡 CMB 不在前景，自動開啟..."
  "$ADB" -s "$DEV" shell monkey -p com.coffeemeetsbagel -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
  sleep 4
fi

rm -f "$LOG"

# ── 自癒：uiautomator 有時會卡在「null root node returned by UiTestAutomationBridge」
#    （無障礙連線壞掉，連系統 App 都 dump 不出來；常見於 dump 被系統殺掉之後）。
#    解法是重新綁定無障礙服務——重開機有效就是因為它也會重新綁定，但不需真的重開機。
#
#    2026-10-29 補充：CMB 前景時 plain dump 會穩定失敗（3/3），但 `dump --windows`
#    成功且節點一樣齊全（實測 ivActionButton bounds[843,1102][1008,1267]、
#    main_tab__suggested 都在），因此每個 dump 都加 --windows 後援。
probe=$("$ADB" -s "$DEV" shell 'pkill -f "^/system/bin/app_process.*uiautomator" 2>/dev/null; sleep 1; rm -f /sdcard/_cmb_probe.xml; uiautomator dump /sdcard/_cmb_probe.xml >/dev/null 2>&1; [ -s /sdcard/_cmb_probe.xml ] || uiautomator dump --windows /sdcard/_cmb_probe.xml >/dev/null 2>&1; [ -s /sdcard/_cmb_probe.xml ] && echo "dumped to /sdcard/_cmb_probe.xml"')
if ! echo "$probe" | grep -q "dumped to"; then
  # 2026-12-07：SwapFree≈0、MemAvailable < 1GB 時，uiautomator 會被 OOM killer SIGKILL（rc=137）
  # → 看起來像「找不到愛心鈕」，其實 dump 根本沒產出。先釋放快取程序再試。
  echo "⚠️  uiautomator dump 失敗，先釋放記憶體並清掉殘留程序..."
  "$ADB" -s "$DEV" shell 'am kill-all >/dev/null 2>&1; sleep 2; pkill -f "^/system/bin/app_process.*uiautomator" 2>/dev/null' >/dev/null 2>&1
  sleep 1
  probe=$("$ADB" -s "$DEV" shell 'pkill -f "^/system/bin/app_process.*uiautomator" 2>/dev/null; sleep 1; rm -f /sdcard/_cmb_probe.xml; uiautomator dump /sdcard/_cmb_probe.xml >/dev/null 2>&1; [ -s /sdcard/_cmb_probe.xml ] || uiautomator dump --windows /sdcard/_cmb_probe.xml >/dev/null 2>&1; [ -s /sdcard/_cmb_probe.xml ] && echo "dumped to /sdcard/_cmb_probe.xml"')
fi
if ! echo "$probe" | grep -q "dumped to"; then
  echo "⚠️  uiautomator dump 仍失敗，嘗試重新綁定無障礙服務..."
  A11Y=$("$ADB" -s "$DEV" shell settings get secure enabled_accessibility_services 2>/dev/null | tr -d '\r')
  APP=$(echo "$A11Y" | cut -d: -f1 | cut -d/ -f1)
  if [ -n "$APP" ] && [ "$APP" != "null" ]; then
    "$ADB" -s "$DEV" shell pm disable-user --user 0 "$APP" >/dev/null 2>&1
    sleep 1.5
    "$ADB" -s "$DEV" shell pm enable "$APP" >/dev/null 2>&1
    sleep 1.5
    probe=$("$ADB" -s "$DEV" shell 'pkill -f "^/system/bin/app_process.*uiautomator" 2>/dev/null; sleep 1; rm -f /sdcard/_cmb_probe.xml; uiautomator dump /sdcard/_cmb_probe.xml >/dev/null 2>&1; [ -s /sdcard/_cmb_probe.xml ] || uiautomator dump --windows /sdcard/_cmb_probe.xml >/dev/null 2>&1; [ -s /sdcard/_cmb_probe.xml ] && echo "dumped to /sdcard/_cmb_probe.xml"')
  fi
fi
"$ADB" -s "$DEV" shell rm -f /sdcard/_cmb_probe.xml >/dev/null 2>&1
if ! echo "$probe" | grep -q "dumped to"; then
  MSG="❌ CMB 按心失敗：uiautomator 無法 dump（重新綁定無效），請重開手機後再試。"
  echo "$MSG"
  notify "$MSG"
  exit 1
fi
echo "✅ uiautomator 正常"

nohup "$ADB" -s "$DEV" shell '
rm -f /sdcard/cmb_stop
XML=/sdcard/cmb.xml
n=0; miss=0; expand=0; nobadge=0
while [ ! -f /sdcard/cmb_stop ]; do
  # 抓推薦頁；dump 偶爾會被系統殺掉或卡在無法 idle（推薦頁每秒跳動的倒數計時），
  # 快速重試而非直接判定結束
  ok=0
  for k in 1 2 3 4 5; do
    rm -f $XML
    # 2026-12-07：stale uiautomator 佔住無障礙連線，新 dump 會被 SIGKILL（rc=137），
    # 整個迴圈因此一直「找不到愛心鈕」。第 2 次起先清掉殘留程序。
    [ $k -ge 2 ] && { pkill -f "^/system/bin/app_process.*uiautomator" 2>/dev/null; sleep 1.2; }
    [ $k -eq 3 ] && { am kill-all 2>/dev/null; sleep 2; }
    uiautomator dump --compressed $XML >/dev/null 2>&1
    [ -s $XML ] || uiautomator dump --windows $XML >/dev/null 2>&1
    [ -s $XML ] && { ok=1; break; }
    sleep 0.8
  done
  if [ $ok -eq 0 ]; then echo "== dump 連續失敗，結束 == 共送出 $n 個"; break; fi

  # 底部「推薦」徽章沒有數字 = 沒有候選了 → 自動停止
  # 但要連續 3 次都讀不到才採信：dump 可能截斷或剛好抓到彈窗蓋住底部導覽列，
  # 單次讀空就 break 會誤判成「沒候選」而提前結束整輪
  BADGE=$(tr ">" "\n" < $XML | grep -A3 "main_tab__suggested" | grep -o "text=\"[0-9][0-9]*\"" | head -1 | grep -o "[0-9][0-9]*")
  if [ -z "$BADGE" ]; then
    nobadge=$((nobadge+1))
    if [ $nobadge -ge 3 ]; then echo "== 推薦已無候選，自動停止 == 共送出 $n 個"; break; fi
    sleep 0.8
    continue
  fi
  nobadge=0

  # 兩種卡片狀態都要能處理（2026-10-15 修：舊版只認收合狀態，卡片若停在上一次
  # 留下的展開狀態就永遠找不到愛心鈕，試滿 5 次放棄並把展開狀態再留給下一次執行）
  #
  # 座標一定要湊滿 4 個數字才動：dump 若被截斷會只解出 2~3 個，
  # 此時 $(( ($1+$3)/2 )) 會是語法錯誤，直接讓整個 shell 中止（整輪靜默結束）
  #
  # A. 展開的卡片（加訊息畫面）→ 直接送喜歡，也讓殘留的展開狀態自動接續
  LINE=$(tr ">" "\n" < $XML | grep primaryBtn | grep "text=\"喜歡\"" | head -1)
  C=$(echo "$LINE" | grep -o "bounds=\"\[[0-9]*,[0-9]*\]\[[0-9]*,[0-9]*\]\"" | head -1 | grep -o "[0-9]*")
  set -- $C
  if [ $# -eq 4 ]; then
    input tap $(( ($1+$3)/2 )) $(( ($2+$4)/2 ))
    sleep 1.2
    input tap 540 1819
    sleep 1.2
    n=$((n+1)); miss=0; expand=0
    echo "已送出第 $n 個喜歡"
    continue
  fi

  # B. 收合的卡片 → 點愛心展開，下一輪走 A
  # 座標每次從 dump 取，不寫死：CMB 改版會位移
  # （2026-10-04 實測曾從 (925,1184) 移到 (925,1530)，舊座標會點到大頭照開相簿）
  H=$(tr ">" "\n" < $XML | grep ivActionButton | grep -o "bounds=\"\[[0-9]*,[0-9]*\]\[[0-9]*,[0-9]*\]\"" | head -1 | grep -o "[0-9]*")
  set -- $H
  if [ $# -eq 4 ]; then
    input tap $(( ($1+$3)/2 )) $(( ($2+$4)/2 ))
    sleep 1.2
    expand=$((expand+1))
    if [ $expand -ge 5 ]; then echo "== 連續 5 次點愛心都沒展開加訊息畫面，結束 == 共送出 $n 個"; break; fi
    continue
  fi

  miss=$((miss+1))
  if [ $miss -ge 5 ]; then echo "== 連續 5 次找不到愛心鈕/喜歡鈕，結束 == 共送出 $n 個"; break; fi
  echo "[$n] 找不到愛心鈕/喜歡鈕，重試..."
  sleep 0.8
done
' >>"$LOG" 2>&1 &

CMB_PID=$!
echo "$CMB_PID" > "$PIDF"

# 背景監看：迴圈結束（跑完或被停止）後推播 log 最後一行，避免靜默失敗
if [ -f "$NOTIFIER" ]; then
  nohup bash "$NOTIFIER" "$CMB_PID" "$LOG" >/dev/null 2>&1 &
fi

echo "▶️  已啟動 (PID $CMB_PID)"
echo "📄 進度記錄: $LOG"
echo "⏹  停止指令: bash ~/Desktop/cmb_like_stop.sh"
