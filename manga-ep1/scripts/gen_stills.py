#!/usr/bin/env python3
"""依 storyboard.json 用本機 MPS（SDXL + LoRA）批量生成分鏡靜幀。

用法：
  ~/.venvs/studio/bin/python scripts/gen_stills.py                # 全部鏡頭
  ~/.venvs/studio/bin/python scripts/gen_stills.py --shots SC-01,SC-02
  ~/.venvs/studio/bin/python scripts/gen_stills.py --limit 5 --candidates 2
  ... --force   # 覆蓋既有檔

輸出：out/stills/{鏡號}_{序號}.png
"""
import argparse
import json
import sys
from pathlib import Path

import torch
from diffusers import StableDiffusionXLPipeline

PROJ = Path(__file__).resolve().parent.parent
SB = PROJ / "storyboard.json"
MODELS = Path("/Volumes/1TOWC/ComfyUI/models")

STYLE_SUFFIX = ("1980s retro anime, vintage anime, cel shading, flat colors, "
                "clean thin lineart, film grain, single cinematic frame, "
                "one continuous scene, masterpiece")

NEG = ("modern anime, digital painting, 3d, photorealistic, realistic, photo, "
       "blurry, lowres, text, watermark, signature, extra fingers, bad anatomy, "
       "deformed, split screen, two panels, diptych, triptych, character sheet, "
       "multiple panels, collage, overexposed, dull colors, "
       "lying down, lying on ground, prone, cropped face, chin only, extreme close-up")


SHOT_TYPE = {
    "wide": "wide shot, full body, environment visible",
    "wide_low": "wide shot, low angle, full body",
    "medium": "medium shot, standing upright, upper body",
    "close": "close-up, face fully in frame, both eyes visible",
}
# 無角色的物件鏡：不套人物景別，避免「站立的草帽」
SHOT_TYPE_OBJ = {
    "wide": "wide shot, environment visible",
    "wide_low": "wide shot, low angle",
    "medium": "medium shot, object focus",
    "close": "close-up detail shot",
}


def build_prompt(shot: dict, style: str, assets: dict | None = None) -> str:
    parts = []
    # 資產錨點前置（鎖角色外觀，見 prompts 六維規則）
    for c in shot.get("chars", []):
        a = (assets or {}).get("characters", {}).get(c)
        if a:
            parts.append(a["anchor"])
    # 場景描述（@場景N → 英文場景詞；SDXL 不懂 @ 錨點，只送 en 描述）
    sc = (assets or {}).get("scenes", {}).get(shot.get("scene", ""))
    if sc:
        parts.append(sc.get("en") or sc.get("name", ""))
    parts.append(shot.get("visual", ""))
    # 景別與姿態（壓制實測到的躺著／只剩下巴等構圖漂移）
    tbl = SHOT_TYPE if shot.get("chars") else SHOT_TYPE_OBJ
    st = tbl.get(shot.get("type", ""))
    if st:
        parts.append(st)
    if style:
        parts.append(style)
    parts.append(STYLE_SUFFIX)
    return ", ".join(p for p in parts if p)


def build_neg(shot: dict) -> str:
    """動態負面詞：鎖髮色／性別／帽子配戴，壓制已觀測到的漂移。"""
    neg = NEG
    chars = shot.get("chars", [])
    if "圖2" in chars:          # 周慧青：黑長髮綠眼，實測會漂成金/綠髮
        neg += ", blonde hair, green hair, orange hair, short hair"
    if "圖1" in chars:          # 洪成益：男生，實測會畫成女性感
        neg += ", female, woman, feminine face, makeup"
    v = (shot.get("visual") or "").lower()
    if "straw hat" in v and "wearing" not in v:
        neg += ", wearing hat, hat on head"
    return neg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="逗號分隔鏡號，如 SC-01,SC-05")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--candidates", type=int, default=3)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--size", default="1024x576")
    ap.add_argument("--ckpt", default="")
    ap.add_argument("--lora", default="")
    ap.add_argument("--lora-weight", type=float, default=None)
    ap.add_argument("--steps", type=int, default=28)
    ap.add_argument("--cfg", type=float, default=7.5)
    ap.add_argument("--out", default=str(PROJ / "out" / "stills"))
    ap.add_argument("--dtype", choices=["fp16", "bf16", "fp32"], default="fp16")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    sb = json.loads(SB.read_text(encoding="utf-8"))
    lora_cfg = sb.get("lora", {})

    def resolve(p: Path, fallback: Path) -> Path:
        if p.exists():
            return p
        if fallback.exists():
            print(f"⚠ {p.name} 不存在，改用 {fallback.name}（外接碟實際檔）")
            return fallback
        raise SystemExit(f"找不到模型：{p} 或 {fallback}")

    ckpt = Path(args.ckpt) if args.ckpt else resolve(
        MODELS / "checkpoints" / lora_cfg.get("base_model", "illustrious-xl-v1.0.safetensors"),
        MODELS / "checkpoints" / "illustrious-xl-v1.0.safetensors")
    lora = Path(args.lora) if args.lora else resolve(
        MODELS / "loras" / lora_cfg.get("model", "madoka_xl.safetensors"),
        MODELS / "loras" / "madoka_xl.safetensors")
    lora_weight = args.lora_weight if args.lora_weight is not None else float(lora_cfg.get("weight", 0.7))
    width, height = (int(x) for x in args.size.lower().split("x"))
    style = sb.get("style", "")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    shots = sb.get("shots", [])
    if args.shots:
        wanted = {s.strip() for s in args.shots.split(",")}
        shots = [s for s in shots if s["id"] in wanted]
    if args.limit:
        shots = shots[: args.limit]
    if not shots:
        print("沒有符合的鏡頭", file=sys.stderr)
        return 1

    dtype = {"fp16": torch.float16, "bf16": torch.bfloat16, "fp32": torch.float32}[args.dtype]
    print(f"載入模型 {ckpt.name} + LoRA {lora.name}({lora_weight}) dtype={args.dtype} ...")
    pipe = StableDiffusionXLPipeline.from_single_file(
        str(ckpt), torch_dtype=dtype, use_safetensors=True)
    pipe.load_lora_weights(str(lora), adapter_name="style")
    pipe.set_adapters(["style"], adapter_weights=[lora_weight])
    pipe.to("mps")

    total = len(shots) * args.candidates
    assets = sb.get("assets", {})
    done = 0
    for shot in shots:
        prompt = build_prompt(shot, style, assets)
        neg = build_neg(shot)
        for n in range(1, args.candidates + 1):
            dst = out_dir / f"{shot['id']}_{n}.png"
            done += 1
            if dst.exists() and not args.force:
                print(f"[{done}/{total}] {dst.name} 已存在，跳過")
                continue
            gen = torch.Generator("cpu").manual_seed(args.seed + n)
            img = pipe(prompt=prompt, negative_prompt=neg, width=width, height=height,
                       num_inference_steps=args.steps, guidance_scale=args.cfg,
                       generator=gen).images[0]
            img.save(dst)
            print(f"[{done}/{total}] 已存 {dst}")
    print("完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
