#!/usr/bin/env python3
"""盤中日內結構觸發通知：空方／多方控盤成立時推 Telegram（每方向每天只推一次）。

資料來源與 command-center 共用（證交所 5 秒指數 + 成交統計 + MIS 權值股）。
排程：LaunchAgent 每 5 分鐘跑一次；非交易時段或非當日資料會自動跳過。
用法：
  python3 scripts/day_structure_alert.py            # 正常檢查
  python3 scripts/day_structure_alert.py --test     # 推一則測試訊息
  python3 scripts/day_structure_alert.py --dry-run  # 只印不推
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import urllib.parse
import urllib.request

HOME = Path.home()
sys.path.insert(0, str(HOME / "CCProject" / "command-center"))

import sources  # noqa: E402

STATE = HOME / ".local/share/day_structure_state.json"
TOKEN_FILE = HOME / "CCProject/.secrets/telegram_token.txt"
CHAT_ID = "7556217543"
LOG = HOME / "CCProject/logs/day_structure_alert.log"


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def telegram(text: str) -> bool:
    token = TOKEN_FILE.read_text().strip()
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as exc:  # 網路問題不讓排程爆掉
        log(f"telegram 失敗：{exc!r}")
        return False


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False))


def fmt(n, digits=0):
    return "—" if n is None else f"{n:,.{digits}f}"


def fmt(n, digits=0):
    return "—" if n is None else f"{n:,.{digits}f}"


def _quote(d: dict) -> str:
    sign = "+" if d["change"] > 0 else ""
    return f"加權 {fmt(d['price'],2)}　{sign}{fmt(d['change'],2)}（{d['change_pct']}%）"


def item_messages(side: str, d: dict) -> list[tuple[str, str]]:
    """回傳 [(去重 key, 訊息)]：每個檢查項各自一則。"""
    weak = side == "weak"
    icon = "🩸" if weak else "🟢"
    label = "空方" if weak else "多方"
    want = "bear" if weak else "bull"
    out: list[tuple[str, str]] = []

    for st in d["stages"]:
        if st["state"] != want:
            continue
        title = {"09:30": "站不回開盤價" if weak else "站上開盤價",
                 "10:30": "跌破均價線／早盤低" if weak else "站上均價線／過早盤高",
                 "12:30": "未過反彈高點" if weak else "守住回檔低點"}[st["time"]]
        out.append((f"stage{st['time']}",
                    f"{icon} {label}訊號 {st['time']}：{title}\n{st['detail']}\n{_quote(d)}"))

    op = d.get("opening", {})
    if op.get("state") == want:
        out.append(("opening",
                    f"{icon} {label}訊號 09:15：{'開盤三連跌' if weak else '開盤三連漲'}\n"
                    f"{op.get('detail')}\n{_quote(d)}"))

    leaders = d.get("leaders") or []
    hits = d.get("leader_bear" if weak else "leader_bull", 0)
    if hits >= 2:
        parts = "、".join(f"{q['code']} {fmt(q['price'],2)}" for q in leaders if q["state"] == want)
        out.append(("leaders",
                    f"{icon} {label}訊號：權值股{'同步破底' if weak else '同步創高'} {hits}/3\n"
                    f"{parts}\n{_quote(d)}"))

    if d["score"] == 3:
        out.append(("all3",
                    f"{icon} {label}控盤確認 3/3（{'一路走低' if weak else '一路走高'}）\n"
                    f"{_quote(d)}\n量能：{'下跌段 ' + str(d['volume'].get('down_pct')) + '%' if weak else '上漲段 ' + str(d['volume'].get('up_pct')) + '%'}\n"
                    f"（訊號僅供參考，非投資建議）"))
    return out


def check(side: str, data: dict, state: dict, dry: bool) -> None:
    sent = state.setdefault("sent", {})
    for item, msg in item_messages(side, data):
        key = f"{data['date']}:{side}:{item}"
        if key in sent:
            continue
        if dry:
            print("--- dry-run ---\n" + msg + "\n")
        elif telegram(msg):
            sent[key] = datetime.now().strftime("%H:%M:%S")
            save_state(state)
            log(f"已推播 {side}:{item}")
        else:
            log(f"推播失敗 {side}:{item}")


def main() -> int:
    if "--test" in sys.argv:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        ok = telegram(f"🧪 日內結構通知測試\n{now}\n空方／多方控盤成立時會推這則到這裡。")
        print("test sent" if ok else "test failed")
        return 0 if ok else 1

    dry = "--dry-run" in sys.argv
    now_hm = datetime.now().strftime("%H:%M")
    if not dry and not ("09:00" <= now_hm <= "13:40"):
        return 0

    state = load_state()
    for side, fn in (("weak", sources.weakday), ("strong", sources.strongday)):
        res = fn()
        if not res.get("ok"):
            log(f"{side} 讀取失敗：{res.get('error')}")
            continue
        data = res["data"]
        # 2026-12-10：每次執行都記一行心跳，用來判斷「沒發通知」是
        # ① 資料不是今天（is_today=False，證交所當日 5 分資料還沒出）
        # ② 有跑但當下沒有訊號（score 不足）
        log(f"run {side} date={data.get('date')} is_today={data.get('is_today')} "
            f"verdict={data.get('verdict')} score={data.get('score')} now={data.get('now_hm')}")
        if not data.get("is_today") and not dry:
            continue
        check(side, data, state, dry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
