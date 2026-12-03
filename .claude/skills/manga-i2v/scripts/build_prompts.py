#!/usr/bin/env python3
"""從 storyboard.json 組 Wan 2.2 i2v 提示詞，輸出 <root>/prompts/shots/SC-xx.txt。

規則見 ../references/prompt-template.md。這是通用版：關鍵鏡（動作/特效鏡）
組完後要人工補物理細節。

用法：python3 build_prompts.py --root ~/CCProject/manga-ep1
"""
import argparse
import json
import re
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--root", default=".", help="專案目錄（含 storyboard.json）")
ap.add_argument("--style", default="1980s retro anime style, cel shading, flat colors, clean lineart.",
                help="風格尾段；不同專案可覆蓋（如 3D render、watercolor）")
args = ap.parse_args()

ROOT = Path(args.root).expanduser().resolve()
OUT = ROOT / "prompts" / "shots"

STYLE_TAIL = args.style

CAMERA = {
    "static": "Static camera, subtle handheld breathing.",
    "zoom_in_slow": "Slow dolly in, 5% push toward subject.",
    "zoom_out_slow": "Slow dolly out, subject recedes.",
    "track_back": "Camera tracking backward as subject walks away.",
    "pan_left": "Slow horizontal pan left following subject.",
    "pan_right": "Slow horizontal pan right following subject.",
    "medium_slowmo": "Slow motion, 0.5x speed, suspended particles.",
    "fade_in": "Fade in from black.",
}

# visual 裡的風格詞移除，避免與 STYLE_TAIL 重複
STRIP = re.compile(
    r",?\s*(1980s anime( style| background art)?|anime background art|background art|"
    r"1980s anime style|1980s anime)\s*", re.IGNORECASE)

PHYSIO = [
    (r"surprised|startled|shock", "pupils dilating, breath catching"),
    (r"teary|crying|tears", "eyes glistening, lower lip trembling"),
    (r"determined|serious|clenching", "jaw tightening, gaze locking forward"),
    (r"puzzled|confused|curious", "head tilting slightly, one slow blink"),
    (r"frightened|nervous", "shoulders drawing in, shallow breathing"),
    (r"smile|gentle", "corners of the mouth lifting slightly, soft blink"),
]
PHYSIO_DEFAULT = "one slow blink, subtle breathing"

MOTION_WORDS = re.compile(
    r"running|walking|jumping|falling|flying|dropping|slap|dribbling|throwing|"
    r"reaching|pointing|stepping", re.IGNORECASE)


def build(shot, assets):
    sid = shot["id"]
    visual = (shot.get("visual") or "").strip()
    if not visual:                       # SC-72 黑底字卡，不需 i2v
        return None

    parts = []

    # 1) 角色錨點（[圖N] 原文）
    for c in shot.get("chars", []):
        a = assets["characters"].get(c)
        if a:
            parts.append(f"[{c}] {a['anchor']}.")

    # 2) 場景
    sc = assets["scenes"].get(shot.get("scene", ""))
    if sc:
        parts.append(f"{shot['scene']} {sc.get('en') or sc['name']}.")

    # 3) 動作（清理風格詞後的 visual）
    v = STRIP.sub("", visual).strip(" ,")
    if v:
        parts.append(v[0].upper() + v[1:] + ".")

    # 4) 道具錨點
    for p in shot.get("props", []):
        a = assets["props"].get(p)
        if a:
            parts.append(f"[{p}] {a['anchor']}.")

    # 5) 重力回饋
    if MOTION_WORDS.search(visual):
        parts.append("Cloth and hair follow momentum, dust and particles react to movement.")
    else:
        parts.append("Fabric settling naturally, hair strands drifting in the air.")

    # 6) 生理應激
    physio = next((p for pat, p in PHYSIO if re.search(pat, visual, re.IGNORECASE)),
                  PHYSIO_DEFAULT)
    parts.append(physio[0].upper() + physio[1:] + ".")

    # 7) 相機 + 8) 風格
    parts.append(CAMERA.get(shot.get("motion", "static"), CAMERA["static"]))
    parts.append(STYLE_TAIL)

    return f"# {sid} ({shot.get('type','')}, {shot.get('dur','')}s)\n" + " ".join(parts)


def main():
    d = json.load(open(ROOT / "storyboard.json"))
    assets = d["assets"]
    OUT.mkdir(parents=True, exist_ok=True)
    n = 0
    for shot in d["shots"]:
        text = build(shot, assets)
        if text is None:
            continue
        (OUT / f"{shot['id']}.txt").write_text(text + "\n")
        n += 1
    print(f"wrote {n} prompts to {OUT}")


if __name__ == "__main__":
    main()
