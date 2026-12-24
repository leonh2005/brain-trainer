#!/usr/bin/env python3
"""本機端：為 H3 量產準備 manifest 與素材（第一分鐘）。

用法：python3 colab/prepare_batch.py [--max-seconds 60] [--out /tmp/h3_batch]
"""
import argparse
import json
import os
import shutil
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
OUT = Path("/tmp/h3_batch")

ap = argparse.ArgumentParser()
ap.add_argument("--max-seconds", type=float, default=60.0)
ap.add_argument("--out", default=str(OUT))
args = ap.parse_args()
dest = Path(args.out)
dest.mkdir(parents=True, exist_ok=True)

sb = json.loads((PROJ / "storyboard.json").read_text(encoding="utf-8"))
prompts_dir = PROJ / "prompts" / "shots"
picks_dir = PROJ / "out" / "picks"

# 幀數對齊：17k+5
def align(n):
    n = max(5, round(n))
    while n % 17 != 5:
        n += 1
    return n

def segs_for(frames):
    # T4 實測：73 幀可、107 不可 → >73 拆兩段
    return 1 if frames <= 73 else 2

manifest = []
t = 0.0
for s in sb["shots"]:
    if t >= args.max_seconds:
        break
    sid = s["id"]
    dur = s["dur"]
    t += dur
    pick = picks_dir / f"{sid}.png"
    if not pick.exists():
        print(f"⚠ {sid} 沒有 picks，跳過")
        continue
    pf = prompts_dir / f"{sid}.txt"
    if pf.exists():
        lines = pf.read_text(encoding="utf-8").splitlines()
        prompt = " ".join(lines[1:]).strip() if lines and lines[0].startswith("#") else pf.read_text(encoding="utf-8").strip()
    else:
        prompt = s.get("visual") or ""

    frames = align(dur * 24)
    segs = segs_for(frames)
    shutil.copy(pick, dest / f"{sid}.png")
    manifest.append({
        "id": sid, "dur": dur, "frames": frames, "segs": segs,
        "image": f"{sid}.png", "prompt": prompt,
        "chars": s.get("chars", []), "scene": s.get("scene", ""),
    })

(dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

total_min = sum((17 if m["frames"] <= 73 else 34) for m in manifest)
print(f"manifest: {len(manifest)} 鏡, 總時長 {t:.0f}s, 估 {total_min/60:.1f} 小時")
for m in manifest:
    print(f"  {m['id']}: {m['dur']}s → {m['frames']} 幀, {m['segs']} 段, chars={m['chars']}")
print(f"輸出目錄: {dest}")
