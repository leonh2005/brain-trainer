#!/usr/bin/env python3
"""把 storyboard.json 的 shot 依時長做成 ffmpeg 運鏡片段並合成一支片。

用圖：out/picks/{鏡號}.png（QC 選定）→ 沒有就用 out/stills/{鏡號}_1.png
用聲：out/voice/manifest.json（gen_voice.py 產出；沒有就靜音）

用法：
  python3 scripts/assemble.py                 # 全片
  python3 scripts/assemble.py --shots SC-01,SC-02
  python3 scripts/assemble.py --dry-run       # 只印指令不執行
輸出：out/final/ep01_<時間>.mp4
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
SB = PROJ / "storyboard.json"
STILLS = PROJ / "out" / "stills"
PICKS = PROJ / "out" / "picks"
CLIPS = PROJ / "out" / "i2v" / "clips"
VOICE = PROJ / "out" / "voice"
FINAL = PROJ / "out" / "final"
FPS = 24

# 運鏡：=> zoompan 表達式（前景放大 1.05 倍避免黑邊）
MOTION = {
    "zoom_in_slow": "z='min(zoom+0.0006,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
    "zoom_in_fast": "z='min(zoom+0.0018,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
    "zoom_out_slow": "z='if(lte(zoom,1.0),1.10,max(1.001,zoom-0.0006))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
    "pan_right": "z='1.08':x='(iw-iw/zoom)*on/(D-1)':y='ih/2-(ih/zoom/2)'",
    "pan_left": "z='1.08':x='(iw-iw/zoom)*(1-on/(D-1))':y='ih/2-(ih/zoom/2)'",
    "tilt_down": "z='1.08':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*on/(D-1)'",
    "tilt_up": "z='1.08':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/(D-1))'",
    "static": "z='1.05':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
}


def pic_for(shot_id: str) -> Path | None:
    p = PICKS / f"{shot_id}.png"
    if p.exists():
        return p
    p = STILLS / f"{shot_id}_1.png"
    return p if p.exists() else None


def clip_for(shot_id: str) -> Path | None:
    p = CLIPS / f"{shot_id}.mp4"
    return p if p.exists() else None


def probe_size(png: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height", "-of", "csv=p=0", str(png)],
                       capture_output=True, text=True)
    try:
        w, h = (int(x) for x in r.stdout.strip().split(","))
    except ValueError:
        raise SystemExit(f"讀不到圖片尺寸：{png}")
    return w - w % 2, h - h % 2


def voice_manifest() -> list[dict]:
    f = VOICE / "manifest.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="逗號分隔鏡號")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    sb = json.loads(SB.read_text(encoding="utf-8"))
    shots = sb.get("shots", [])
    if args.shots:
        wanted = {s.strip() for s in args.shots.split(",")}
        shots = [s for s in shots if s["id"] in wanted]

    missing = [s["id"] for s in shots if clip_for(s["id"]) is None and pic_for(s["id"]) is None]
    if missing:
        print("缺圖／缺片段（先跑 gen_stills 或放 i2v clips）:", ", ".join(missing), file=sys.stderr)
        return 1

    voices = voice_manifest()
    FINAL.mkdir(parents=True, exist_ok=True)
    out = FINAL / f"ep01_{time.strftime('%Y%m%d_%H%M')}.mp4"

    inputs: list[str] = []
    filters: list[str] = []
    concat_in = []
    audio_labels = []
    t = 0.0
    in_idx = 0  # 實際 ffmpeg 輸入序號（影片與音訊交錯加入）
    vmap = {}
    for v in voices:
        vmap.setdefault(v["shot"], []).append(v)

    # 畫布尺寸統一（取第一個鏡頭的來源尺寸，偶數）
    first_src = clip_for(shots[0]["id"]) or pic_for(shots[0]["id"])
    cw, ch = probe_size(first_src)

    for i, shot in enumerate(shots):
        sid = shot["id"]
        dur = float(shot.get("dur", 3))
        frames = max(1, round(dur * FPS))
        clip = clip_for(sid)
        if clip:
            inputs += ["-i", str(clip)]
            filters.append(
                f"[{in_idx}:v]scale={cw}:{ch}:force_original_aspect_ratio=decrease,"
                f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p,"
                f"trim=duration={dur},setpts=PTS-STARTPTS[v{i}]")
            in_idx += 1
        else:
            src = pic_for(sid)
            motion = MOTION.get(shot.get("motion", "static"), MOTION["static"])
            zoom = (f"zoompan={motion}:d={frames}:s={cw}x{ch}:fps={FPS},"
                    "eq=saturation=0.92:contrast=1.03,"
                    "noise=alls=7:allf=t+u,"
                    "format=yuv420p,"
                    f"trim=duration={dur},setpts=PTS-STARTPTS")
            inputs += ["-loop", "1", "-t", str(dur), "-i", str(src)]
            filters.append(f"[{in_idx}:v]scale={cw}:{ch},{zoom}[v{i}]")
            in_idx += 1
        concat_in.append(f"[v{i}]")

        for j, v in enumerate(vmap.get(sid, [])):
            inputs += ["-i", str(VOICE / v["file"])]
            delay = int((t + float(v.get("offset", 0))) * 1000)
            filters.append(f"[{in_idx}:a]adelay={delay}|{delay},volume=1.0[a{i}_{j}]")
            in_idx += 1
            audio_labels.append(f"[a{i}_{j}]")
        t += dur

    n = len(shots)
    filters.append("".join(concat_in) + f"concat=n={n}:v=1:a=0[vout]")
    if audio_labels:
        filters.append("".join(audio_labels) + f"amix=inputs={len(audio_labels)}:normalize=0[amixed]")
        filters.append("[amixed]apad[aout]")  # 補靜音到影片長度（-shortest 取影片）
        amap = "[aout]"
    else:
        filters.append("anullsrc=r=44100:cl=stereo[aout]")
        amap = "[aout]"

    cmd = ["ffmpeg", "-y"] + inputs + [
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", amap,
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(out),
    ]
    if args.dry_run:
        print(" ".join(cmd))
        return 0
    print(f"剪 {n} 鏡、{len(audio_labels)} 句配音 → {out}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-2000:], file=sys.stderr)
        return 1
    print("完成:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
