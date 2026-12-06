#!/usr/bin/env python3
"""用 Draw Things HTTP API 批次生圖（candied_anime + lora_2855081）。

關鍵限制（實測）：
- 必須帶 model
- 必須帶 original/target/negative 寬高（不能是 0）
- 不能帶 enum 欄位（compression_artifacts, color_calibration… DT 驗證有 bug）
"""
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

API = "http://127.0.0.1:7859/sdapi/v1/txt2img"
PROJ = Path("/Users/steven/CCProject/manga-ep1")
OUT = PROJ / "out" / "dt_stills"
OUT.mkdir(parents=True, exist_ok=True)

MODEL = "candied_anime_illustriousxl_f16.ckpt"
LORA = "lora_2855081.safetensors"
W, H = 1024, 576
STEPS = 28
NEG = ("modern anime, digital painting, 3d, photorealistic, realistic, photo, blurry, "
       "lowres, text, watermark, signature, extra fingers, bad anatomy, deformed, "
       "split screen, two panels, diptych, triptych, character sheet, multiple panels, "
       "collage, overexposed, dull colors, lying down, lying on ground, prone, "
       "cropped face, chin only, extreme close-up, "
       "insect, bug, cockroach, beetle, creature, animal, monster, "
       "soft gradient shading, airbrushed, smooth shading")
# 空景鏡（無角色）額外壓制人物
NEG_EMPTY = ", person, people, human figure, girl, boy, character, silhouette"

STYLE_SUFFIX = ("1980s retro anime, vintage anime, cel shading, flat colors, "
                "clean thin lineart, film grain, single cinematic frame, one continuous scene, "
                "hand-painted anime background, bold black outlines on trees, "
                "flat two-tone shading, limited color palette")
HIRES = {"hires_fix": True, "hires_fix_width": W * 2, "hires_fix_height": H * 2,
         "hires_fix_strength": 0.45}

SHOT_TYPE = {
    "wide": "wide shot, full body, environment visible",
    "wide_low": "wide shot, low angle, full body",
    "medium": "medium shot, standing upright, upper body",
    "close": "close-up, face fully in frame, both eyes visible",
}
SHOT_TYPE_OBJ = {
    "wide": "wide shot, environment visible",
    "wide_low": "wide shot, low angle",
    "medium": "medium shot, object focus",
    "close": "close-up detail shot",
}


def build_prompt(shot, assets):
    parts = []
    for c in shot.get("chars", []):
        a = assets.get("characters", {}).get(c)
        if a:
            parts.append(a["anchor"])
    sc = assets.get("scenes", {}).get(shot.get("scene", ""))
    if sc:
        parts.append(sc.get("en") or sc.get("name", ""))
    parts.append(shot.get("visual", ""))
    tbl = SHOT_TYPE if shot.get("chars") else SHOT_TYPE_OBJ
    st = tbl.get(shot.get("type", ""))
    if st:
        parts.append(st)
    parts.append(STYLE_SUFFIX)
    return ", ".join(p for p in parts if p)


def gen(prompt, seed, empty=False):
    payload = {
        "prompt": prompt,
        "negative_prompt": NEG + (NEG_EMPTY if empty else ""),
        "model": MODEL,
        "loras": [{"model": LORA, "weight": 0.7}],
        "width": W, "height": H,
        "steps": STEPS,
        "guidance_scale": 6,
        "seed": seed,
        "original_width": W, "original_height": H,
        "target_width": W, "target_height": H,
        "negative_original_width": W, "negative_original_height": H,
        **HIRES,
    }
    req = urllib.request.Request(API, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read())
    imgs = d.get("images", [])
    if not imgs:
        raise RuntimeError(f"空回應: {json.dumps(d)[:200]}")
    return base64.b64decode(imgs[0].split(",", 1)[-1])


def main():
    sb = json.loads((PROJ / "storyboard.json").read_text(encoding="utf-8"))
    assets = sb["assets"]
    ids = [f"SC-{i:02d}" for i in range(1, 20)]
    if len(sys.argv) > 1:
        ids = sys.argv[1].split(",")
    cand = int(sys.argv[2]) if len(sys.argv) > 2 else 3

    for sid in ids:
        shot = next((s for s in sb["shots"] if s["id"] == sid), None)
        if not shot:
            print(f"{sid} 不存在，跳過", flush=True)
            continue
        p = build_prompt(shot, assets)
        for c in range(1, cand + 1):
            f = OUT / f"{sid}_{c}.png"
            if f.exists():
                print(f"{sid}_{c} 已存在", flush=True)
                continue
            t0 = time.time()
            try:
                img = gen(p, 20261205 + c, empty=not shot.get("chars"))
                f.write_bytes(img)
                print(f"{sid}_{c} ✓ {len(img)/1e3:.0f}KB {time.time()-t0:.0f}s", flush=True)
            except Exception as e:
                print(f"{sid}_{c} ✗ {str(e)[:120]}", flush=True)
    print("DT_BATCH_DONE", flush=True)


if __name__ == "__main__":
    main()
