#!/usr/bin/env python3
"""Phosphene H3 批次生片（i2v：用首幀圖驅動）

讀 manifest（JSON 陣列），逐鏡呼叫 phosphene CLI，跳過已完成的鏡，
記錄每鏡耗時到 out/timings.csv。

用法：
  python3 phos_batch.py manifest.json [--out out] [--quality draft] [--seconds 3]
  python3 phos_batch.py manifest.json --dry-run      # 只印指令不執行

manifest 每筆：
  {"id": "S24", "image": "kos-bible/refs/clean/scene_park_dusk_01.png", "prompt": "...", "seconds": 3}
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

APP = Path.home() / "Library/Application Support/Phosphene/app/current"
PY = APP / "ltx-2-mlx/env/bin/python"
CLI = APP / "agents/phosphene_cli.py"


def studio_url() -> str:
    """確認 Phosphene studio 有在跑，回傳 URL。"""
    r = subprocess.run([str(PY), str(CLI), "servers"], capture_output=True, text=True, timeout=60)
    for line in r.stdout.splitlines():
        if line.startswith("http://"):
            return line.split()[0]
    sys.exit("找不到 Phosphene studio：先開 Phosphene App，等它顯示 Ready")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--out", default="out/phos")
    ap.add_argument("--quality", default="draft")
    ap.add_argument("--seconds", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    shots = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    timing = out / "timings.csv"
    url = None if args.dry_run else studio_url()

    for s in shots:
        sid = s["id"]
        target = out / f"{sid}.mp4"
        if target.exists() and target.stat().st_size > 10000:
            print(f"[{sid}] 已存在，跳過")
            continue
        image = Path(s["image"]).expanduser()
        if not image.exists():
            print(f"[{sid}] 缺首幀：{image}")
            continue

        cmd = [str(PY), str(CLI), "video", s["prompt"],
               "--engine", "h3",
               "--quality", s.get("quality", args.quality),
               "--seconds", str(s.get("seconds", args.seconds)),
               "--image", str(image),
               "--wait", "--out", str(out / sid), "--timeout", "3000", "--json"]
        # 全域選項要放在子命令之前（CLI 預設就會自動找 studio，通常不需要 --url）
        if url:
            cmd[2:2] = ["--url", url]

        print(f"[{sid}] 開始（{' '.join(cmd[-8:-6])}）", flush=True)
        if args.dry_run:
            print("  " + " ".join(cmd))
            continue

        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True)
        dt = time.time() - t0
        ok = r.returncode == 0
        print(f"[{sid}] {'完成' if ok else '失敗'} {dt/60:.1f} 分", flush=True)
        if not ok:
            print((r.stderr or r.stdout)[-600:], flush=True)

        # CLI 的 --out 會產生子目錄，把影片搬成 <id>.mp4
        got = list((out / sid).glob("*.mp4")) if (out / sid).exists() else []
        if got:
            got[0].rename(target)

        new = not timing.exists()
        with timing.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "seconds", "quality", "minutes", "ok"])
            w.writerow([sid, s.get("seconds", args.seconds), s.get("quality", args.quality),
                        round(dt / 60, 2), ok])

    print("=== 全部結束 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
