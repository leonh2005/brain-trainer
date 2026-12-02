#!/usr/bin/env python3
"""生成場景空景卡（無人），供分鏡共用背景"""
import sys, torch
from diffusers import StableDiffusionXLPipeline

CKPT = "/Volumes/1TOWC/ComfyUI/models/checkpoints/illustrious-xl-v1.0.safetensors"
LORA = "/Volumes/1TOWC/ComfyUI/models/loras/madoka_xl.safetensors"
OUTDIR = "/Users/steven/CCProject/manga-ep1/scenes"
W, H = 1024, 576      # 16:9

STYLE = ("1980s retro anime background art, vintage anime, cel shading, "
         "flat colors, clean thin lineart, film grain, no people, empty scene, "
         "strong warm afternoon sunlight, golden light, high contrast, "
         "dramatic light and shadow, god rays through leaves, "
         "highly detailed background, masterpiece")
NEG = ("people, person, character, 1boy, 1girl, human, figure, silhouette, "
       "text, watermark, signature, modern anime, digital painting, "
       "overcast, cloudy, gray, grey, dull, flat lighting, muted colors, "
       "fog, haze, desaturated, 3d, photorealistic, realistic, photo, "
       "blurry, lowres")

SCENES = [
    ("01_stairs", "long stone staircase winding upward through trees, "
     "afternoon sunlight filtering through leaves, cicada summer atmosphere, "
     "dappled shadows on stone steps, distant top of stairs"),
    ("19_classroom", "japanese high school classroom in the morning, "
     "wooden desks in rows, chalk dust floating in light beams from windows, "
     "blackboard, empty room, warm morning light"),
    ("27_schoolback", "school back area, iron fence, overgrown bushes, "
     "dim afternoon light, shadowed corner, concrete wall, "
     "narrow alley between buildings, moody atmosphere"),
    ("52_court", "outdoor basketball court at sunset, concrete painted orange "
     "by golden hour, long shadows on the ground, basketball hoop in distance, "
     "chain link fence, empty court"),
    ("67_nightstreet", "school gate at night, street lamps turning on one by one, "
     "empty sidewalk, telephone poles, 1980s japanese residential street, "
     "deep blue night sky, warm lamp glow"),
]


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    print("載入模型...")
    pipe = StableDiffusionXLPipeline.from_single_file(
        CKPT, torch_dtype=torch.float16, use_safetensors=True)
    pipe.to("mps")
    pipe.load_lora_weights(LORA, adapter_name="madoka")
    pipe.set_adapters(["madoka"], adapter_weights=[0.5])

    import os
    os.makedirs(OUTDIR, exist_ok=True)

    for name, desc in SCENES:
        if only and only not in name:
            continue
        print(f"生成 {name} ...")
        img = pipe(
            prompt=f"{desc}, {STYLE}",
            negative_prompt=NEG,
            width=W, height=H,
            num_inference_steps=28,
            guidance_scale=7.5,
            generator=torch.Generator("cpu").manual_seed(20261210),
        ).images[0]
        p = f"{OUTDIR}/{name}.png"
        img.save(p)
        print("  已存:", p)


if __name__ == "__main__":
    main()
