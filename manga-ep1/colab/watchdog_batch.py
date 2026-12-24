#!/usr/bin/env python3
"""H3 批次 watchdog：定期下載完成的鏡、全部到齊後拼接並傳 Telegram。

背景執行，最多 10 小時。
"""
import json
import subprocess
import time
from pathlib import Path

SESSION = "h3-batch"
LOCAL = Path.home() / "CCProject/manga-ep1/out/h3_batch"
LOCAL.mkdir(parents=True, exist_ok=True)
MANIFEST = json.loads(Path("/tmp/h3_batch/manifest.json").read_text())
IDS = [m["id"] for m in MANIFEST]
TG_TOKEN = (Path.home() / "CCProject/.secrets/telegram_token.txt").read_text().strip()
TG_CHAT = "7556217543"


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def sh(cmd, timeout=300):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)


deadline = time.time() + 10 * 3600
sent_final = False

while time.time() < deadline:
    try:
        ls = sh(f"colab ls -s {SESSION} /content/ComfyUI/output 2>&1", timeout=120).stdout
    except Exception as e:
        log(f"colab ls 失敗: {e}")
        time.sleep(300)
        continue

    got = []
    for sid in IDS:
        fname = f"{sid}_final.mp4"
        local = LOCAL / fname
        if local.exists() and local.stat().st_size > 1000:
            got.append(sid)
            continue
        if fname in ls:
            try:
                r = sh(f'colab download -s {SESSION} /content/ComfyUI/output/{fname} "{local}"', timeout=300)
                if local.exists() and local.stat().st_size > 1000:
                    log(f"下載 {sid} ({local.stat().st_size/1e6:.1f} MB)")
                    got.append(sid)
                else:
                    log(f"下載 {sid} 失敗: {r.stdout[-200:]}")
            except Exception as e:
                log(f"下載 {sid} 錯誤: {e}")

    log(f"進度 {len(got)}/{len(IDS)}: {','.join(got[-5:])}")

    if len(got) == len(IDS) and not sent_final:
        log("全部到齊，開始拼接")
        listfile = LOCAL / "concat.txt"
        with open(listfile, "w") as f:
            for sid in IDS:
                p = LOCAL / f"{sid}_final.mp4"
                if p.exists():
                    f.write(f"file '{p}'\n")
        final = LOCAL / "ep01_first_minute.mp4"
        r = sh(f'ffmpeg -y -loglevel error -f concat -safe 0 -i "{listfile}" -c copy "{final}"', timeout=600)
        if final.exists():
            log(f"拼接完成: {final} ({final.stat().st_size/1e6:.1f} MB)")
            dur = sh(f'ffprobe -v error -show_entries format=duration -of csv=p=0 "{final}"').stdout.strip()
            log(f"總長: {dur} 秒")
            sh(f'curl -s -F "chat_id={TG_CHAT}" -F "video=@{final}" '
               f'-F "caption=橙路 EP1 第一分鐘（H3 i2v，{len(IDS)} 鏡拼接，{dur}s）" '
               f'"https://api.telegram.org/bot{TG_TOKEN}/sendVideo"', timeout=300)
            log("已傳 Telegram")
        else:
            log(f"拼接失敗: {r.stderr[-300:]}")
        sent_final = True
        break

    time.sleep(600)

log("watchdog 結束")
