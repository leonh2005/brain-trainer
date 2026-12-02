#!/usr/bin/env python3
"""角色卡第二段：img2img 拉畫風。沿用第一段的模型、LoRA、IP-Adapter。

shortcut: 原始兩段式腳本未留存；此檔依實測參數（strength 0.55–0.65、IPA 0.5）
          重建，尚未實跑驗證。首次使用請先小圖或單張確認。
用法：
  ~/.venvs/studio/bin/python stage2_img2img.py <ipa_dir> <stage1圖> <參考圖> <輸出> [strength] [ipa_scale]
"""
import os
import sys

import torch
from diffusers import StableDiffusionXLImg2ImgPipeline
from PIL import Image

CKPT = "/Volumes/1TOWC/ComfyUI/models/checkpoints/illustrious-xl-v1.0.safetensors"
LORA = "/Volumes/1TOWC/ComfyUI/models/loras/madoka_xl.safetensors"

IPA_DIR = sys.argv[1] if len(sys.argv) > 1 else "/tmp/ipa_sdxl"
IPA_FILE = "ip-adapter_sdxl_vit-h.safetensors"
INIT = sys.argv[2]
REF = sys.argv[3]
OUT = sys.argv[4]
STRENGTH = float(sys.argv[5]) if len(sys.argv) > 5 else 0.6
IPA_SCALE = float(sys.argv[6]) if len(sys.argv) > 6 else 0.5

if os.path.realpath(OUT) in {os.path.realpath(INIT), os.path.realpath(REF)}:
    sys.exit("錯誤：輸出路徑與 INIT/REF 相同，拒絕覆寫來源")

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
pipe = StableDiffusionXLImg2ImgPipeline.from_single_file(
    CKPT, torch_dtype=torch.float16, use_safetensors=True)
pipe.load_lora_weights(LORA, adapter_name="madoka")
pipe.set_adapters(["madoka"], adapter_weights=[0.7])
print("載入 IP-Adapter...")
pipe.load_ip_adapter(IPA_DIR, subfolder="", weight_name=IPA_FILE,
                     image_encoder_folder="image_encoder")
pipe.set_ip_adapter_scale(IPA_SCALE)
pipe.to("mps")

init = Image.open(INIT).convert("RGB")
ref = Image.open(REF).convert("RGB")

print(f"生成中... strength={STRENGTH} ipa={IPA_SCALE}")
img = pipe(
    prompt=PROMPT,
    negative_prompt=NEG,
    image=init,
    ip_adapter_image=ref,
    strength=STRENGTH,
    num_inference_steps=28,
    guidance_scale=6.0,
    generator=torch.Generator("cpu").manual_seed(20261202),
).images[0]
img.save(OUT)
print("已存:", OUT)
