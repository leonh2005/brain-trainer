#!/usr/bin/env python3
"""MiniMax H3 FastVideo 8-step FL2VA 測試（ComfyUI MPS）。

用官方 comfy-core 節點組合，模型為 GGUF Q4_K_M（13.6GB）+ Qwen3-VL Q2 text encoder。
用法：python3 run_h3.py --image <首幀png> --prompt "..." [--seconds 2]
"""
import argparse
import json
import shutil
import time
import urllib.request
from pathlib import Path

COMFY = "http://127.0.0.1:8188"
COMFY_INPUT = Path("/Volumes/1TOWC/ComfyUI/input")

ap = argparse.ArgumentParser()
ap.add_argument("--image", required=True)
ap.add_argument("--prompt", required=True)
ap.add_argument("--seconds", type=float, default=2.0)
ap.add_argument("--width", type=int, default=832)
ap.add_argument("--height", type=int, default=480)
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--steps", type=int, default=8)
ap.add_argument("--model", default="fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf")
args = ap.parse_args()

# 17k+5 frame grid
n = max(5, round(args.seconds * 24))
while n % 17 != 5:
    n += 1

img = Path(args.image).expanduser().resolve()
name = img.name
shutil.copy(img, COMFY_INPUT / name)

RAW = {
 "1": {"class_type": "UnetLoaderGGUF",
       "inputs": {"unet_name": args.model}},
 "2": {"class_type": "CLIPLoaderGGUF",
       "inputs": {"clip_name": "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", "type": "minimax"}},
 "3": {"class_type": "VAELoader",
       "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"}},
 "4": {"class_type": "VAELoader",
       "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
 "5": {"class_type": "LoadImage", "inputs": {"image": name, "upload": "image"}},
 "6": {"class_type": "MiniMaxH3ImageToVideo",
       "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": args.prompt,
                  "width": args.width, "height": args.height, "length": n,
                  "first_frame": ["5", 0]}},
 "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
 "8": {"class_type": "BasicScheduler",
       "inputs": {"model": ["10", 0], "scheduler": "simple",
                  "steps": args.steps, "denoise": 1}},
 "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": args.seed}},
 "10": {"class_type": "MiniMaxH3SigmaShift",
        "inputs": {"model": ["1", 0], "shift_video": 12, "shift_audio": 3}},
 "11": {"class_type": "BasicGuider",
        "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
 "12": {"class_type": "SamplerCustomAdvanced",
        "inputs": {"noise": ["9", 0], "guider": ["11", 0], "sampler": ["7", 0],
                   "sigmas": ["8", 0], "latent_image": ["6", 1]}},
 "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["3", 0]}},
 "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
 "15": {"class_type": "CreateVideo",
        "inputs": {"images": ["13", 0], "fps": 24, "audio": ["14", 0]}},
 "16": {"class_type": "SaveVideo",
        "inputs": {"video": ["15", 0], "filename_prefix": "h3_test",
                   "format": "auto", "codec": "auto"}},
}

req = urllib.request.Request(f"{COMFY}/prompt",
                             data=json.dumps({"prompt": RAW}).encode(),
                             headers={"Content-Type": "application/json"})
try:
    resp = json.loads(urllib.request.urlopen(req, timeout=60).read())
except urllib.error.HTTPError as e:
    print("SUBMIT FAILED:", e.read().decode()[:2000])
    raise SystemExit(1)

pid = resp["prompt_id"]
print(f"queued {pid} | {args.width}x{args.height}, {n} frames, {args.steps} steps", flush=True)
t0 = time.time()
while True:
    time.sleep(10)
    try:
        h = json.loads(urllib.request.urlopen(f"{COMFY}/history/{pid}", timeout=15).read())
        if pid in h:
            el = time.time() - t0
            print(f"done {el:.0f}s ({el/60:.1f} min)")
            print(json.dumps(h[pid].get("outputs", {}), ensure_ascii=False)[:600])
            break
        q = json.loads(urllib.request.urlopen(f"{COMFY}/queue", timeout=10).read())
        if not q.get("queue_running") and not q.get("queue_pending"):
            print("⚠ queue empty but no history — check ComfyUI log")
            break
    except Exception:
        pass
    if int(time.time() - t0) % 120 < 12:
        print(f"  {int(time.time()-t0)}s ...", flush=True)
