#!/usr/bin/env python3
"""Colab T4 上跑 Wan 2.2 TI2V-5B（GGUF Q4）：裝 ComfyUI → 下載模型 → 生成 → 印出成品路徑。

用法：
    colab exec -s wan-t4 --timeout 0 -f wan22_comfy_t4.py
再從本機抓：
    colab download -s wan-t4 /content/ComfyUI/output/<檔名> out/

沿用 manga-ep1/colab/h3_6s_split.py 的實測做法（2026-12-04 T4 成功過）。
"""
import glob
import json
import os
import subprocess
import time
import urllib.request

W, H, N, STEPS = 576, 320, 25, 20
PROMPT = ("1980s anime cel animation, a teenage girl smiling at the camera, "
          "soft cinematic light, film grain, cel shading, flat colors")
NEG = "blurry, low quality, distorted face, static, watermark"

COMFY = "/content/ComfyUI"


def sh(cmd, tail=1200):
    print(f"$ {cmd[:120]}", flush=True)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-tail:], flush=True)
    return r


# === 1. 安裝 ComfyUI（session 已有就跳過） ===
if not os.path.isdir(COMFY):
    print("=== 裝 ComfyUI ===", flush=True)
    sh("git clone -q --depth 1 https://github.com/comfyanonymous/ComfyUI /content/ComfyUI")
    sh(f"cd {COMFY} && pip -q install -r requirements.txt")
    sh(f"git clone -q --depth 1 https://github.com/city96/ComfyUI-GGUF {COMFY}/custom_nodes/ComfyUI-GGUF")
    sh("pip -q install gguf")
else:
    print("=== ComfyUI 已存在 ===", flush=True)

# === 2. 下載模型（已存在就跳過） ===
FILES = {
    "models/diffusion_models": ("QuantStack/Wan2.2-TI2V-5B-GGUF", "Wan2.2-TI2V-5B-Q4_K_M.gguf"),
    "models/text_encoders": ("city96/umt5-xxl-encoder-gguf", "umt5-xxl-encoder-Q4_K_M.gguf"),
    "models/vae": ("QuantStack/Wan2.2-TI2V-5B-GGUF", "VAE/Wan2.2_VAE.safetensors"),
}
missing = False
for sub, (repo, fn) in FILES.items():
    path = os.path.join(COMFY, sub, os.path.basename(fn))
    if not os.path.exists(path):
        missing = True
if missing:
    from huggingface_hub import hf_hub_download
    for sub, (repo, fn) in FILES.items():
        d = os.path.join(COMFY, sub)
        os.makedirs(d, exist_ok=True)
        t = time.time()
        print(f"=== 下載 {fn} ===", flush=True)
        hf_hub_download(repo, fn, local_dir=d)
        print(f"    {time.time()-t:.0f}s", flush=True)
sh(f"ls -lh {COMFY}/models/diffusion_models {COMFY}/models/text_encoders {COMFY}/models/vae")

# === 3. 啟動 ComfyUI ===
print("=== 啟動 ComfyUI ===", flush=True)
subprocess.run("pkill -f 'main.py.*8188' || true", shell=True)
time.sleep(2)
subprocess.Popen(["python", "main.py", "--listen", "127.0.0.1", "--port", "8188", "--lowvram"],
                 cwd=COMFY,
                 stdout=open("/tmp/comfy.log", "w"), stderr=subprocess.STDOUT)
for _ in range(60):
    time.sleep(3)
    try:
        urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5)
        print("ComfyUI ready", flush=True)
        break
    except Exception:
        pass
else:
    print("ComfyUI 啟動失敗:", open("/tmp/comfy.log").read()[-2000:], flush=True)
    raise SystemExit(1)

# === 4. 送工作流（ComfyUI 官方 wan22 5B 範例結構） ===
workflow = {
    "37": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-TI2V-5B-Q4_K_M.gguf"}},
    "38": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "umt5-xxl-encoder-Q4_K_M.gguf", "type": "wan"}},
    "39": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
    "48": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["37", 0], "shift": 8.0}},
    "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["38", 0], "text": PROMPT}},
    "8": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["38", 0], "text": NEG}},
    "55": {"class_type": "Wan22ImageToVideoLatent",
           "inputs": {"vae": ["39", 0], "width": W, "height": H, "length": N, "batch_size": 1}},
    "3": {"class_type": "KSampler",
          "inputs": {"model": ["48", 0], "positive": ["6", 0], "negative": ["8", 0],
                     "latent_image": ["55", 0], "seed": 1234, "steps": STEPS, "cfg": 5.0,
                     "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}},
    "7": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["39", 0]}},
    "47": {"class_type": "SaveWEBM",
           "inputs": {"images": ["7", 0], "filename_prefix": "wan22_t4",
                      "codec": "vp9", "fps": 16, "crf": 20}},
}

req = urllib.request.Request("http://127.0.0.1:8188/prompt",
                             data=json.dumps({"prompt": workflow}).encode(),
                             headers={"Content-Type": "application/json"})
try:
    pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
except urllib.error.HTTPError as e:
    print("SUBMIT FAILED:", e.read().decode()[:2000], flush=True)
    raise SystemExit(1)
print(f"queued {pid}", flush=True)

t0 = time.time()
while True:
    time.sleep(15)
    try:
        h = json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:8188/history/{pid}", timeout=15).read())
    except Exception:
        print("ComfyUI 失聯（可能 OOM）", flush=True)
        print(open("/tmp/comfy.log").read()[-1500:], flush=True)
        raise SystemExit(1)
    if pid in h:
        el = time.time() - t0
        print(f"done {el:.0f}s ({el/60:.1f} min)", flush=True)
        break
    print(f"  {int(time.time()-t0)}s ...", flush=True)
    if time.time() - t0 > 2400:
        print("逾時 40 分鐘", flush=True)
        raise SystemExit(1)

outs = glob.glob(f"{COMFY}/output/wan22_t4*.webm")
print("=== 成品 ===", flush=True)
for f in outs:
    print(f"{f}  {os.path.getsize(f)/1e6:.1f} MB", flush=True)
print("nvidia-smi:", flush=True)
sh("nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader")
