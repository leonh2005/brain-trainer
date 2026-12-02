#!/usr/bin/env python3
"""用 cmux-cua 驅動 Firefox 的 Gemini 網頁版生圖並抓回原圖。

用法：
  python3 scripts/gemini_web_gen.py --text "提示詞" --out out/chars/名字.png
可選：--app Firefox|Nightly  --timeout 240
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

CCU = os.path.expanduser(
    "~/Library/Application Support/cmux/cmux-cua/helper/com.cmuxterm.app/"
    "cmux Computer Use.app/Contents/MacOS/cmux-cua")
DOWNLOADS = Path.home() / "Downloads"


def ccu_call(tool: str, args: dict) -> dict:
    p = subprocess.run([CCU, "call", tool, json.dumps(args)],
                       capture_output=True, text=True, timeout=60)
    out = (p.stdout or "").strip()
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {}


def find_window(app: str) -> tuple[int, int, float, float] | None:
    p = subprocess.run([CCU, "list_windows"], capture_output=True, text=True, timeout=30)
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        return None
    for w in data.get("windows", []):
        if app.lower() in w["app_name"].lower() and w["bounds"]["width"] > 500 and w["is_on_screen"]:
            return w["pid"], w["window_id"], w["bounds"]["x"], w["bounds"]["y"]
    return None


def state(pid: int, wid: int) -> dict:
    return ccu_call("get_window_state", {"pid": pid, "window_id": wid, "include_screenshot": False})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--app", default="Firefox")
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()

    win = find_window(args.app)
    if not win:
        print(f"找不到 {args.app} 視窗", file=sys.stderr)
        return 1
    pid, wid, wx, wy = win

    subprocess.run(["open", "-a", args.app, "https://gemini.google.com/app"], check=False)
    time.sleep(5)
    subprocess.run([CCU, "call", "bring_to_front", json.dumps({"pid": pid})],
                   capture_output=True, text=True)

    st = state(pid, wid)
    sw, sh = st.get("screenshot_width"), st.get("screenshot_height")
    if not sw:
        print("讀不到視窗截圖尺寸", file=sys.stderr)
        return 1
    st2 = ccu_call("get_window_state", {"pid": pid, "window_id": wid, "include_screenshot": False,
                                        "screenshot_out_file": "/tmp/gm_state.png"})
    # 視窗尺寸：由 AX 視窗元件 frame 取得（scale 用 screenshot/窗寬）
    win_frame = next((e.get("frame") for e in st2.get("elements", [])
                      if e.get("role") == "AXWindow"), None)
    win_w = win_frame["w"] if win_frame else 1918
    sx = sw / win_w

    # 1) 貼上提示詞：點輸入框（視窗比例位置）→ cmd+a → cmd+v
    subprocess.run(["pbcopy"], input=args.text.encode(), check=False)
    ccu_call("click", {"pid": pid, "window_id": wid, "x": int(sw * 0.574), "y": int(sh * 0.535)})
    time.sleep(0.8)
    ccu_call("hotkey", {"pid": pid, "window_id": wid, "keys": ["cmd", "a"]})
    time.sleep(0.4)
    ccu_call("hotkey", {"pid": pid, "window_id": wid, "keys": ["cmd", "v"]})
    time.sleep(0.8)
    # 2) Enter 送出
    ccu_call("press_key", {"pid": pid, "window_id": wid, "key": "return"})

    # 3) 等「下載原尺寸圖片」按鈕出現，換算座標後點擊
    before = {p.name for p in DOWNLOADS.iterdir()} if DOWNLOADS.exists() else set()
    deadline = time.time() + args.timeout
    clicked = False
    while time.time() < deadline:
        time.sleep(5)
        st = state(pid, wid)
        btn = next((e for e in st.get("elements", [])
                    if "下載原尺寸圖片" in (e.get("label") or "")), None)
        if btn:
            f = btn["frame"]
            px = int((f["x"] - wx + f["w"] / 2) * sx)
            py = int((f["y"] - wy + f["h"] / 2) * sx)
            ccu_call("click", {"pid": pid, "window_id": wid, "x": px, "y": py})
            clicked = True
            break
    if not clicked:
        print("等待下載按鈕逾時（可能是額度或生成失敗）", file=sys.stderr)
        return 1

    # 4) 等新檔落地
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(30):
        time.sleep(2)
        new = [p for p in DOWNLOADS.iterdir() if p.name not in before]
        if new:
            latest = max(new, key=lambda p: p.stat().st_mtime)
            if latest.stat().st_size > 100 * 1024:
                shutil.move(str(latest), str(out))
                print(f"OK {out} ({out.stat().st_size//1024}KB)")
                return 0
    print("下載逾時或檔案太小", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
