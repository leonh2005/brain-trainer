#!/usr/bin/env python3
"""H3 6 秒生成（colab run 用）：裝 ComfyUI → 下模型 → 生成 141 幀 → 印出結果路徑。

用法：colab run --gpu T4 --keep --timeout 0 colab/h3_6s.py
"""
import glob
import json
import os
import subprocess
import time
import urllib.request


def sh(cmd, tail=1500):
    print(f"$ {cmd[:120]}", flush=True)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    out = (r.stdout or "")[-tail:]
    if out:
        print(out, flush=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-tail:], flush=True)
    return r


print("=== 1. GPU ===", flush=True)
sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
sh("df -h /content | tail -1")

print("=== 2. 安裝 ComfyUI ===", flush=True)
os.chdir("/content")
if not os.path.isdir("/content/ComfyUI"):
    sh("git clone -q https://github.com/comfyanonymous/ComfyUI")
    sh("git clone -q https://github.com/city96/ComfyUI-GGUF /content/ComfyUI/custom_nodes/ComfyUI-GGUF")
    sh("cd /content/ComfyUI && pip install -q -r requirements.txt && pip install -q gguf sentencepiece", tail=800)

print("=== 3. 下載模型 ===", flush=True)
from huggingface_hub import hf_hub_download

M = "/content/ComfyUI/models"
for d in ("diffusion_models", "text_encoders", "vae"):
    os.makedirs(f"{M}/{d}", exist_ok=True)
files = [
    ("vantagewithai/FastVideo-FastH3-8-Step-V2-ComfyUI-GGUF",
     "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf", f"{M}/diffusion_models"),
    ("Raretutor/Qwen3-VL-32B-MiniMax-H3-GGUF",
     "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", f"{M}/text_encoders"),
    ("Comfy-Org/MiniMax-H3",
     "vae/minimax_h3_video_vae_int8_convrot.safetensors", M),
    ("Comfy-Org/MiniMax-H3",
     "vae/minimax_h3_audio_vae_fp32.safetensors", M),
]
for repo, fn, dest in files:
    print("dl:", fn, flush=True)
    hf_hub_download(repo, fn, local_dir=dest)

print("=== 4. 啟動 ComfyUI ===", flush=True)
subprocess.run("pkill -f 'main.py.*8188' || true", shell=True)
time.sleep(2)
proc = subprocess.Popen(
    ["python", "main.py", "--listen", "127.0.0.1", "--port", "8188", "--lowvram"],
    cwd="/content/ComfyUI",
    stdout=open("/tmp/comfy.log", "w"), stderr=subprocess.STDOUT)
ready = False
for _ in range(60):
    time.sleep(3)
    try:
        urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5)
        ready = True
        break
    except Exception:
        pass
if not ready:
    print("ComfyUI 啟動失敗:", open("/tmp/comfy.log").read()[-3000:], flush=True)
    raise SystemExit(1)
print("ComfyUI ready", flush=True)

print("=== 5. 生成 6 秒（141 幀）===", flush=True)
W, H, N, STEPS = 640, 352, 141, 8
PROMPT = ("1980s retro anime, long stone staircase winding upward, afternoon sunlight "
          "through tree leaves, cicada summer atmosphere, leaves rustling in wind, warm light "
          "shifts across the stone steps. 1980s retro anime style, cel shading, flat colors, "
          "clean lineart.")
RAW = {
 "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf"}},
 "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", "type": "minimax"}},
 "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"}},
 "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
 "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": PROMPT, "width": W, "height": H, "length": N}},
 "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
 "8": {"class_type": "BasicScheduler", "inputs": {"model": ["10", 0], "scheduler": "simple", "steps": STEPS, "denoise": 1}},
 "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
 "10": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["1", 0], "shift_video": 12, "shift_audio": 3}},
 "11": {"class_type": "BasicGuider", "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
 "12": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["9", 0], "guider": ["11", 0], "sampler": ["7", 0], "sigmas": ["8", 0], "latent_image": ["6", 1]}},
 "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["3", 0]}},
 "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
 "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": 24, "audio": ["14", 0]}},
 "16": {"class_type": "SaveVideo", "inputs": {"video": ["15", 0], "filename_prefix": "h3_6s", "format": "auto", "codec": "auto"}},
}
req = urllib.request.Request("http://127.0.0.1:8188/prompt",
    data=json.dumps({"prompt": RAW}).encode(),
    headers={"Content-Type": "application/json"})
try:
    pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
except urllib.error.HTTPError as e:
    print("SUBMIT FAILED:", e.read().decode()[:2000], flush=True)
    raise
print("queued", pid, flush=True)
t0 = time.time()
while True:
    time.sleep(15)
    h = json.loads(urllib.request.urlopen(f"http://127.0.0.1:8188/history/{pid}", timeout=15).read())
    if pid in h:
        el = time.time() - t0
        print(f"done {el:.0f}s ({el/60:.1f} min)", flush=True)
        print(json.dumps(h[pid].get("outputs", {}), ensure_ascii=False)[:600], flush=True)
        break
    if int(time.time() - t0) % 120 < 15:
        print(f"  {int(time.time()-t0)}s ...", flush=True)

print("=== 6. 結果 ===", flush=True)
vids = glob.glob("/content/ComfyUI/output/h3_6s*.mp4")
for v in vids:
    print("VIDEO:", v, os.path.getsize(v), "bytes", flush=True)
print("H3_6S_DONE", flush=True)
