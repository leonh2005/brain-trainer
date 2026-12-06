#!/usr/bin/env python3
"""單張 DT 生圖迭代工具：改 prompt / 參數後直接看效果。

用法：
  dt_one.py --shot SC-01 [--extra "curving path"] [--seed 99] [--no-hires]
"""
import argparse
import base64
import json
import time
import urllib.request
from pathlib import Path

PROJ = Path("/Users/steven/CCProject/manga-ep1")
API = "http://127.0.0.1:7859/sdapi/v1/txt2img"
MODEL = "candied_anime_illustriousxl_f16.ckpt"
LORA = "lora_2855081.safetensors"

NEG = ("modern anime, digital painting, 3d, photorealistic, realistic, photo, blurry, "
       "lowres, text, watermark, signature, extra fingers, bad anatomy, deformed, "
       "split screen, two panels, diptych, triptych, character sheet, multiple panels, "
       "collage, overexposed, dull colors, lying down, lying on ground, prone, "
       "cropped face, chin only, extreme close-up, "
       "insect, bug, cockroach, beetle, creature, animal, monster, "
       "soft gradient shading, airbrushed, smooth shading")
NEG_EMPTY = (", person, people, human figure, girl, boy, character, silhouette, "
             "crowd, pedestrian, backpack, hat on head, standing figure")

STYLE = ("1980s retro anime, vintage anime, cel shading, flat colors, "
         "clean thin lineart, film grain, single cinematic frame, one continuous scene, "
         "hand-painted anime background, bold black outlines on trees, "
         "flat two-tone shading, limited color palette")

SHOT_TYPE = {
    "wide": "wide shot, full body, environment visible",
    "wide_low": "wide shot, low angle, full body",
    "medium": "medium shot, standing upright, upper body",
    "close": "close-up, face fully in frame, both eyes visible",
}
SHOT_TYPE_OBJ = {
    "wide": "wide shot, environment visible, empty scene",
    "wide_low": "wide shot, low angle",
    "medium": "medium shot, object focus",
    "close": "close-up detail shot",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", default="SC-01")
    ap.add_argument("--extra", default="", help="附加在 visual 後面的提示詞")
    ap.add_argument("--seed", type=int, default=20261206)
    ap.add_argument("--steps", type=int, default=28)
    ap.add_argument("--cfg", type=float, default=6)
    ap.add_argument("--no-hires", action="store_true")
    ap.add_argument("--lora-weight", type=float, default=0.7)
    ap.add_argument("--out", default="/tmp/dt_iter.png")
    args = ap.parse_args()

    sb = json.loads((PROJ / "storyboard.json").read_text(encoding="utf-8"))
    shot = next(s for s in sb["shots"] if s["id"] == args.shot)
    assets = sb["assets"]
    sc = assets.get("scenes", {}).get(shot.get("scene", ""), {})

    parts = []
    for c in shot.get("chars", []):
        a = assets.get("characters", {}).get(c)
        if a:
            parts.append(a["anchor"])
    if sc:
        parts.append(sc.get("en") or sc.get("name", ""))
    parts.append(shot.get("visual", ""))
    if args.extra:
        parts.append(args.extra)
    tbl = SHOT_TYPE if shot.get("chars") else SHOT_TYPE_OBJ
    if tbl.get(shot.get("type")):
        parts.append(tbl[shot["type"]])
    parts.append(STYLE)
    prompt = ", ".join(p for p in parts if p)

    W, H = 1024, 576
    payload = {
        "prompt": prompt,
        "negative_prompt": NEG + (NEG_EMPTY if not shot.get("chars") else ""),
        "model": MODEL,
        "loras": [{"model": LORA, "weight": args.lora_weight}],
        "width": W, "height": H,
        "steps": args.steps,
        "guidance_scale": args.cfg,
        "seed": args.seed,
        "original_width": W, "original_height": H,
        "target_width": W, "target_height": H,
        "negative_original_width": W, "negative_original_height": H,
    }
    if not args.no_hires:
        payload.update({"hires_fix": True, "hires_fix_width": W * 2,
                        "hires_fix_height": H * 2, "hires_fix_strength": 0.45})

    print("PROMPT:", prompt[:400], flush=True)
    t0 = time.time()
    req = urllib.request.Request(API, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(req, timeout=900).read())
    imgs = d.get("images", [])
    if not imgs:
        print("空回應:", json.dumps(d)[:300])
        return
    b = base64.b64decode(imgs[0].split(",", 1)[-1])
    Path(args.out).write_bytes(b)
    print(f"存 {args.out} ({len(b)/1e3:.0f}KB, {time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
