#!/usr/bin/env python3
"""本機 MPS 跑 Wan 2.2 5B GGUF Q6 i2v（832×480、49 幀、20 steps）。

用法：
  python3 run_wan.py --root ~/CCProject/manga-ep1 --shot SC-05
      # 讀 <root>/out/picks/SC-05.png + <root>/prompts/shots/SC-05.txt
  python3 run_wan.py                       # 原始測試（boy_card.png）

環境變數：COMFY_HOST（預設 127.0.0.1:8188）、COMFY_INPUT（預設 /Volumes/1TOWC/ComfyUI/input）
"""
import argparse
import json
import os
import shutil
import time
import urllib.request
from pathlib import Path

COMFY_HOST = os.environ.get("COMFY_HOST", "127.0.0.1:8188")
COMFY_INPUT = Path(os.environ.get("COMFY_INPUT", "/Volumes/1TOWC/ComfyUI/input"))

PROMPT = ("A teenage boy with short black hair and thin black frame glasses in a white dress shirt, "
          "standing still and breathing gently. He blinks slowly and turns his head slightly. "
          "1980s retro anime style, cel shading, flat colors, clean lineart. "
          "Static camera, plain white background.")
NEG = ("low quality, worst quality, blurry, static, text, watermark, subtitles, "
       "extra fingers, bad hands, bad face, deformed, mutation, fused fingers, "
       "messy background, photorealistic, realistic, 3d, live action, extra limbs")

RAW = {
 "37": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-TI2V-5B-Q6_K.gguf"}},
 "38": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
                                                "type": "wan", "device": "default"}},
 "39": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
 "56": {"class_type": "LoadImage", "inputs": {"image": "boy_card.png", "upload": "image"}},
 "55": {"class_type": "Wan22ImageToVideoLatent",
        "inputs": {"vae": ["39", 0], "start_image": ["56", 0],
                   "width": 832, "height": 480, "length": 49, "batch_size": 1}},
 "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["38", 0], "text": PROMPT}},
 "7": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["38", 0], "text": NEG}},
 "48": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["37", 0], "shift": 8}},
 "3": {"class_type": "KSampler",
       "inputs": {"model": ["48", 0], "positive": ["6", 0], "negative": ["7", 0],
                  "latent_image": ["55", 0], "seed": 20261208, "steps": 20, "cfg": 5,
                  "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1}},
 "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["39", 0]}},
 "57": {"class_type": "CreateVideo", "inputs": {"images": ["8", 0], "fps": 24}},
 "58": {"class_type": "SaveVideo", "inputs": {"video": ["57", 0], "filename_prefix": "wan_boy_mps",
                                               "format": "auto", "codec": "auto"}},
}

ap = argparse.ArgumentParser()
ap.add_argument("--root", default=".", help="專案目錄（含 out/picks 與 prompts/shots）")
ap.add_argument("--shot", help="SC-05：讀 out/picks/SC-05.png + prompts/shots/SC-05.txt")
ap.add_argument("--frames", type=int, default=49, help="幀數（24fps，49≈2s、121≈5s）")
args = ap.parse_args()
ROOT = Path(args.root).expanduser().resolve()

if args.shot:
    img = ROOT / "out" / "picks" / f"{args.shot}.png"
    ptxt = ROOT / "prompts" / "shots" / f"{args.shot}.txt"
    if not img.exists():
        raise SystemExit(f"找不到 {img}（先跑 manga-qc 挑圖）")
    if not ptxt.exists():
        raise SystemExit(f"找不到 {ptxt}（先跑 prompts/build_wan_prompts.py）")
    shutil.copy(img, COMFY_INPUT / f"{args.shot}.png")
    # 第一行是 # SC-xx 註解，不進提示詞
    prompt = "\n".join(ptxt.read_text().splitlines()[1:]).strip()
    RAW["56"]["inputs"]["image"] = f"{args.shot}.png"
    RAW["6"]["inputs"]["text"] = prompt
    RAW["58"]["inputs"]["filename_prefix"] = f"wan_{args.shot}"

RAW["55"]["inputs"]["length"] = args.frames

req = urllib.request.Request(f"http://{COMFY_HOST}/prompt",
                             data=json.dumps({"prompt": RAW}).encode(),
                             headers={"Content-Type": "application/json"})
pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
print("queued", pid, flush=True)
t0 = time.time()
for _ in range(720):          # 最多 60 分鐘
    time.sleep(10)
    try:
        h = json.loads(urllib.request.urlopen(f"http://{COMFY_HOST}/history/{pid}", timeout=15).read())
        if pid in h:
            el = time.time() - t0
            print(f"done {el:.0f}s ({el/60:.1f} min)", flush=True)
            print(json.dumps(h[pid].get("outputs", {}), ensure_ascii=False)[:500], flush=True)
            break
        # 進度：看 queue
        q = json.loads(urllib.request.urlopen(f"http://{COMFY_HOST}/queue", timeout=10).read())
        if not q.get("queue_running") and not q.get("queue_pending"):
            print(f"⚠ queue 空但 history 沒有 {pid}（可能失敗）", flush=True)
            break
    except Exception:
        pass
    if int(time.time() - t0) % 120 < 10:
        print(f"  {int(time.time()-t0)}s ...", flush=True)
