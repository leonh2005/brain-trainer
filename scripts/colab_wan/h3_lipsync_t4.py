#!/usr/bin/env python3
"""Colab T4：MiniMax H3 Ref2VA 對嘴測試（角色圖 + 台詞 wav → 影片）

做法沿用 manga-ep1/colab/h3_6s_split.py 的實測工作流，只把 conditioning 節點
換成 MiniMaxH3ReferenceToVideo（吃參考圖與參考音檔）。

用法：
  colab upload -s <session> ref_char.png /content/assets/ref_char.png
  colab upload -s <session> line_01.wav  /content/assets/line_01.wav
  colab exec -s <session> --timeout 0 -f h3_lipsync_t4.py
"""
import glob
import json
import os
import subprocess
import time
import urllib.request

COMFY = "/content/ComfyUI"
ASSETS = "/content/assets"
W = int(os.environ.get("W", 576))
H = int(os.environ.get("H", 1024))
N = int(os.environ.get("N", 73))
STEPS = int(os.environ.get("STEPS", 8))
SEED = int(os.environ.get("SEED", 1489))
REF_IMG = os.environ.get("REF_IMG", "ref_char.png")
REF_AUDIO = os.environ.get("REF_AUDIO", "line_01.wav")
PROMPT = os.environ.get(
    "PROMPT",
    "The girl from <Picture 1> stands by a classroom window in the late afternoon, "
    "wearing her green sailor uniform. She looks into the camera and speaks one short "
    "sentence with <Audio 1>, lips moving naturally. Medium close-up, slow slight "
    "push-in, soft window light, shallow depth of field, 50mm lens, film grain.",
)


def sh(cmd, tail=800):
    print(f"$ {cmd[:110]}", flush=True)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-tail:], flush=True)
    return r


# === 1. ComfyUI ===
if not os.path.isdir(COMFY):
    print("=== 裝 ComfyUI ===", flush=True)
    sh("git clone -q --depth 1 https://github.com/comfyanonymous/ComfyUI /content/ComfyUI")
    sh(f"cd {COMFY} && pip -q install -r requirements.txt")
    sh(f"git clone -q --depth 1 https://github.com/city96/ComfyUI-GGUF {COMFY}/custom_nodes/ComfyUI-GGUF")
    sh("pip -q install gguf sentencepiece")
else:
    print("=== ComfyUI 已存在 ===", flush=True)
sh('pip -q install -U "protobuf>=7.36.1"')

# === 2. 模型（H3 GGUF：10.8 + 8.5 + 2.8 + 0.6 ≈ 22.7 GB）===
M = f"{COMFY}/models"
need = [
    ("vantagewithai/FastVideo-FastH3-8-Step-V2-ComfyUI-GGUF",
     "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf", f"{M}/diffusion_models"),
    ("Raretutor/Qwen3-VL-32B-MiniMax-H3-GGUF",
     "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", f"{M}/text_encoders"),
    ("Comfy-Org/MiniMax-H3",
     "vae/minimax_h3_video_vae_int8_convrot.safetensors", M),
    ("Comfy-Org/MiniMax-H3",
     "vae/minimax_h3_audio_vae_fp32.safetensors", M),
]
missing = [(r, f, d) for r, f, d in need
           if not os.path.exists(os.path.join(d, os.path.basename(f)))]
if missing:
    from huggingface_hub import hf_hub_download
    for r, f, d in missing:
        os.makedirs(d, exist_ok=True)
        t = time.time()
        print("dl:", f, flush=True)
        hf_hub_download(r, f, local_dir=d)
        print(f"    {time.time()-t:.0f}s", flush=True)

os.makedirs(f"{COMFY}/input", exist_ok=True)
for name in (REF_IMG, REF_AUDIO):
    src = os.path.join(ASSETS, name)
    if os.path.exists(src):
        sh(f'cp "{src}" {COMFY}/input/')
    else:
        print(f"!! 找不到 {src}", flush=True)

# === 3. 啟動 ComfyUI ===
print("=== 啟動 ComfyUI ===", flush=True)
subprocess.run("pkill -f 'main.py.*8188' || true", shell=True)
time.sleep(2)
subprocess.Popen(["python", "main.py", "--listen", "127.0.0.1", "--port", "8188", "--lowvram"],
                 cwd=COMFY, stdout=open("/tmp/comfy.log", "w"), stderr=subprocess.STDOUT)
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

info = json.loads(urllib.request.urlopen("http://127.0.0.1:8188/object_info", timeout=30).read())
print("nodes ok:", all(k in info for k in
                       ("MiniMaxH3ReferenceToVideo", "LoadAudio", "VAEDecodeAudio", "CreateVideo")),
      flush=True)

# === 4. 工作流（節點結構同 h3_6s_split，conditioning 換成 Ref2VA）===
workflow = {
    "1": {"class_type": "UnetLoaderGGUF",
          "inputs": {"unet_name": "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf"}},
    "2": {"class_type": "CLIPLoaderGGUF",
          "inputs": {"clip_name": "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", "type": "minimax"}},
    "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"}},
    "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
    "5": {"class_type": "LoadImage", "inputs": {"image": REF_IMG}},
    "6a": {"class_type": "LoadAudio", "inputs": {"audio": REF_AUDIO}},
    "6": {"class_type": "MiniMaxH3ReferenceToVideo",
          "inputs": {"clip": ["2", 0], "vae": ["3", 0], "audio_vae": ["4", 0],
                     "prompt": PROMPT, "width": W, "height": H, "length": N,
                     "ref_image_size": "match",
                     # autogrow 輸入在 API 格式是「一個 dict」，不是 ref_image_0 這種扁平 key
                     # （2026-12-07 實測：扁平 key 會噴 unexpected keyword argument）
                     "ref_images": {"ref_image_0": ["5", 0]},
                     "ref_audios": {"ref_audio_0": ["6a", 0]}}},
    "10": {"class_type": "MiniMaxH3SigmaShift",
           "inputs": {"model": ["1", 0], "shift_video": 12, "shift_audio": 3}},
    "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
    "8": {"class_type": "BasicScheduler",
          "inputs": {"model": ["10", 0], "scheduler": "simple", "steps": STEPS, "denoise": 1}},
    "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": SEED}},
    "11": {"class_type": "BasicGuider", "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
    "12": {"class_type": "SamplerCustomAdvanced",
           "inputs": {"noise": ["9", 0], "guider": ["11", 0], "sampler": ["7", 0],
                      "sigmas": ["8", 0], "latent_image": ["6", 1]}},
    "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["3", 0]}},
    "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
    "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": 24, "audio": ["14", 0]}},
    "16": {"class_type": "SaveVideo",
           "inputs": {"video": ["15", 0], "filename_prefix": "h3_lip", "format": "auto", "codec": "auto"}},
}

req = urllib.request.Request("http://127.0.0.1:8188/prompt",
                             data=json.dumps({"prompt": workflow}).encode(),
                             headers={"Content-Type": "application/json"})
try:
    pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
except urllib.error.HTTPError as e:
    print("SUBMIT FAILED:", e.read().decode()[:2500], flush=True)
    raise SystemExit(1)
print(f"queued {pid}", flush=True)

t0 = time.time()
while True:
    time.sleep(15)
    try:
        h = json.loads(urllib.request.urlopen(f"http://127.0.0.1:8188/history/{pid}", timeout=15).read())
    except Exception:
        print("ComfyUI 失聯（可能 OOM）", flush=True)
        print(open("/tmp/comfy.log").read()[-1500:], flush=True)
        raise SystemExit(1)
    if pid in h:
        el = time.time() - t0
        st = h[pid].get("status", {})
        print(f"done {el:.0f}s ({el/60:.1f} min) status={st.get('status_str')}", flush=True)
        if st.get("status_str") == "error":
            for m in st.get("messages", []):
                if m[0] == "execution_error":
                    d = m[1]
                    print("!! 節點", d.get("node_id"), d.get("node_type"), flush=True)
                    print("!!", str(d.get("exception_message"))[:1500], flush=True)
            print(open("/tmp/comfy.log").read()[-2000:], flush=True)
        break
    print(f"  {int(time.time()-t0)}s ...", flush=True)
    if time.time() - t0 > 1800:
        print("逾時 30 分鐘", flush=True)
        break

print("=== 成品 ===", flush=True)
for f in glob.glob(f"{COMFY}/output/h3_lip*"):
    print(f, f"{os.path.getsize(f)/1e6:.1f} MB", flush=True)
