#!/usr/bin/env python3
"""Wan 2.2 TI2V 5B 圖生影片（ComfyUI 原生，不經 DT）。"""
import json
import sys
import time
import urllib.request

API = "http://127.0.0.1:8188"
IMAGE = sys.argv[1] if len(sys.argv) > 1 else "madoka_latest.png"
FRAMES = int(sys.argv[2]) if len(sys.argv) > 2 else 49
W = int(sys.argv[3]) if len(sys.argv) > 3 else 768
H = int(sys.argv[4]) if len(sys.argv) > 4 else 512
STEPS = int(sys.argv[5]) if len(sys.argv) > 5 else 20

wf = {
 "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-TI2V-5B-Q6_K.gguf"}},
 "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
 "3": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
 "4": {"class_type": "LoadImage", "inputs": {"image": IMAGE}},
 "5": {"class_type": "Wan22ImageToVideoLatent", "inputs": {
     "vae": ["3", 0], "width": W, "height": H, "length": FRAMES,
     "batch_size": 1, "start_image": ["4", 0]}},
 "6": {"class_type": "CLIPTextEncode", "inputs": {
     "text": "madoka ayukawa, 1980s retro anime style, cel shading, gentle head movement, "
             "subtle breathing, blinking, hair swaying, warm cafe lighting, cinematic",
     "clip": ["2", 0]}},
 "7": {"class_type": "CLIPTextEncode", "inputs": {
     "text": "modern anime, 3d, realistic, blurry, lowres, distorted face, deformed",
     "clip": ["2", 0]}},
 "8": {"class_type": "KSampler", "inputs": {
     "model": ["1", 0], "positive": ["6", 0], "negative": ["7", 0],
     "latent_image": ["5", 0], "seed": 42, "steps": STEPS, "cfg": 6,
     "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
 "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
 "10": {"class_type": "CreateVideo", "inputs": {"images": ["9", 0], "fps": 24}},
 "11": {"class_type": "SaveVideo", "inputs": {
     "video": ["10", 0], "filename_prefix": "wan22_test",
     "format": "auto", "codec": "auto"}},
}

print(f"提交: {IMAGE} {W}x{H} {FRAMES} 幀 {STEPS} 步", flush=True)
req = urllib.request.Request(f"{API}/prompt",
    data=json.dumps({"prompt": wf}).encode(),
    headers={"Content-Type": "application/json"})
try:
    pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
except urllib.error.HTTPError as e:
    print("提交失敗:", e.read().decode()[:600])
    sys.exit(1)
print("queued", pid, flush=True)

t0 = time.time()
while True:
    time.sleep(15)
    try:
        h = json.loads(urllib.request.urlopen(f"{API}/history/{pid}", timeout=20).read())
    except Exception:
        print("ComfyUI 失聯", flush=True)
        break
    if pid in h:
        st = h[pid].get("status", {})
        if st.get("status_str") == "error":
            err = [x for x in st.get("messages", []) if x[0] == "execution_error"]
            msg = "?"
            if err:
                d = err[-1][1]
                msg = d.get("exception_message", "?") if isinstance(d, dict) else str(d)
            print("EXEC ERROR:", msg[:300])
        else:
            print(f"完成 {(time.time()-t0)/60:.1f} 分鐘", flush=True)
            for node, out in h[pid].get("outputs", {}).items():
                for k, v in out.items():
                    print(f"  輸出 {node}/{k}: {json.dumps(v)[:200]}", flush=True)
        break
    if int(time.time() - t0) % 120 < 15:
        print(f"  {int(time.time()-t0)}s ...", flush=True)
