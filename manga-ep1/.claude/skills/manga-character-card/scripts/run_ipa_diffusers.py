#!/usr/bin/env python3
"""用 diffusers 官方實作跑 SDXL + IP-Adapter，繞過 ComfyUI 的版本不相容"""
import os
import sys

import torch
from diffusers import StableDiffusionXLPipeline
from PIL import Image

CKPT = "/Volumes/1TOWC/ComfyUI/models/checkpoints/illustrious-xl-v1.0.safetensors"
LORA = "/Volumes/1TOWC/ComfyUI/models/loras/madoka_xl.safetensors"
IPA_DIR = sys.argv[1] if len(sys.argv) > 1 else "/tmp/ipa_sdxl"
IPA_FILE = sys.argv[2] if len(sys.argv) > 2 else "ip-adapter_sdxl_vit-h.safetensors"
REF = sys.argv[3] if len(sys.argv) > 3 else "/tmp/boy_ref_sq.jpg"
OUT = sys.argv[4] if len(sys.argv) > 4 else "/tmp/diff_ipa.png"
IPA_SCALE = float(sys.argv[5]) if len(sys.argv) > 5 else 0.8

if os.path.realpath(OUT) == os.path.realpath(REF):
    sys.exit("錯誤：輸出路徑與參考圖相同，拒絕覆寫來源")

PROMPT = ("1boy, solo, teenage boy, 15 years old, high school student, "
          "boyish face, round cheeks, youthful, short black hair, straight hair, "
          "side part, clear glasses, thin black frame glasses, gentle expression, "
          "white dress shirt, upper body portrait, plain white background, "
          "1980s retro anime style, cel shading, clean lineart, flat colors, masterpiece")
NEG = ("1girl, female, feminine, long hair, brown hair, sunglasses, "
       "adult man, mature face, beard, stubble, muscular, sharp jawline, "
       "realistic, photorealistic, photo, 3d, cgi, thick outlines, harsh shadows, "
       "background, scenery, bad anatomy, blurry, lowres")

print("載入主模型...")
pipe = StableDiffusionXLPipeline.from_single_file(
    CKPT, torch_dtype=torch.float16, use_safetensors=True)
pipe.to("mps")

print("載入 LoRA...")
pipe.load_lora_weights(LORA, adapter_name="madoka")
pipe.set_adapters(["madoka"], adapter_weights=[0.7])

print("載入 IP-Adapter...")
pipe.load_ip_adapter(IPA_DIR, subfolder="", weight_name=IPA_FILE,
                     image_encoder_folder="image_encoder")
pipe.set_ip_adapter_scale(IPA_SCALE)

print("編碼參考圖...")
ref = Image.open(REF).convert("RGB")

print("生成中...")
img = pipe(
    prompt=PROMPT,
    negative_prompt=NEG,
    ip_adapter_image=ref,
    width=768, height=1024,
    num_inference_steps=28,
    guidance_scale=6.0,
    generator=torch.Generator("cpu").manual_seed(20261202),
).images[0]

img.save(OUT)
print("已存:", OUT)
