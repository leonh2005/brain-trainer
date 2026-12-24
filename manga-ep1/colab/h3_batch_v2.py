#!/usr/bin/env python3
"""H3 量產 v2（Colab T4）：素材從 Kaggle dataset 取，逐鏡 i2v，每鏡後重啟 ComfyUI。

環境變數：
  SHOTS     逗號分隔鏡號（不給=manifest_rest 全部，排除 SC-03）
  KG_TOKEN  Kaggle access token（KGAT_...）
"""
import glob
import json
import os
import subprocess
import time
import urllib.request

SHOTS = os.environ.get("SHOTS", "")
PROJ = "/content/proj"
OUT = "/content/output"
COMFY = "/content/ComfyUI"
os.makedirs(OUT, exist_ok=True)


def sh(cmd, tail=600):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-tail:], flush=True)
    return r


# === 素材：Kaggle dataset（含 manifest_rest.json + 19 張首幀）===
if not os.path.exists(f"{PROJ}/manifest_rest.json"):
    tok = os.environ["KG_TOKEN"]
    os.makedirs(PROJ, exist_ok=True)
    print("=== 取素材 ===", flush=True)
    sh(f'curl -sL -H "Authorization: Bearer {tok}" '
       f'https://www.kaggle.com/api/v1/datasets/download/stevenhung2026/h3-picks-ep01 '
       f'-o /tmp/picks.zip')
    sh(f'unzip -oq /tmp/picks.zip -d {PROJ}')
    print("picks:", sorted(os.listdir(PROJ))[:4], "...", flush=True)

manifest = json.load(open(f"{PROJ}/manifest_rest.json"))
manifest = [m for m in manifest if m["id"] != "SC-03"]  # 本機已有
if SHOTS:
    wanted = {s.strip() for s in SHOTS.split(",")}
    manifest = [m for m in manifest if m["id"] in wanted]
print(f"待生成 {len(manifest)} 鏡", flush=True)

# === ComfyUI ===
if not os.path.isdir(COMFY):
    print("=== 安裝 ComfyUI ===", flush=True)
    os.chdir("/content")
    sh("git clone -q https://github.com/comfyanonymous/ComfyUI")
    sh(f"git clone -q https://github.com/city96/ComfyUI-GGUF {COMFY}/custom_nodes/ComfyUI-GGUF")
    sh(f"cd {COMFY} && pip install -q -r requirements.txt && pip install -q gguf sentencepiece", tail=600)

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
missing = [(r, f, d) for r, f, d in need if not os.path.exists(os.path.join(d, f.split("/")[-1]))]
if missing:
    print(f"=== 下載模型（{len(missing)} 個）===", flush=True)
    from huggingface_hub import hf_hub_download
    for r, f, d in missing:
        os.makedirs(d, exist_ok=True)
        print("dl:", f, flush=True)
        hf_hub_download(r, f, local_dir=d)

os.makedirs(f"{COMFY}/input", exist_ok=True)
for m in manifest:
    src = f"{PROJ}/{m['image']}"
    if os.path.exists(src):
        sh(f'cp "{src}" {COMFY}/input/')


def launch_comfy():
    """每鏡後整個重啟：避免 12GB RAM 累積（Kaggle 學到的教訓）。"""
    subprocess.run("pkill -f 'main.py.*8188' || true", shell=True)
    time.sleep(3)
    subprocess.Popen(["python", "main.py", "--listen", "127.0.0.1", "--port", "8188"],
                     cwd=COMFY, stdout=open("/tmp/comfy.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(3)
        try:
            urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5)
            return True
        except Exception:
            pass
    print("ComfyUI 啟動失敗:", open("/tmp/comfy.log").read()[-1500:], flush=True)
    return False


def post(workflow, label, wait_min=40):
    req = urllib.request.Request("http://127.0.0.1:8188/prompt",
        data=json.dumps({"prompt": workflow}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
    except urllib.error.HTTPError as e:
        print(f"SUBMIT FAILED ({label}):", e.read().decode()[:800], flush=True)
        return False
    print(f"  {label} queued", flush=True)
    t0 = time.time()
    while time.time() - t0 < wait_min * 60:
        time.sleep(15)
        try:
            h = json.loads(urllib.request.urlopen(
                f"http://127.0.0.1:8188/history/{pid}", timeout=15).read())
        except Exception:
            print(f"  {label} ComfyUI 失聯（OOM）", flush=True)
            return False
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                err = [x for x in st.get("messages", []) if x[0] == "execution_error"]
                emsg = "?"
                if err:
                    d = err[-1][1]
                    emsg = d.get("exception_message", "?") if isinstance(d, dict) else str(d)
                print(f"  {label} EXEC ERROR: {emsg[:250]}", flush=True)
                return False
            print(f"  {label} done {(time.time()-t0)/60:.1f} min", flush=True)
            return True
        if int(time.time() - t0) % 180 < 15:
            print(f"    {label} {int(time.time()-t0)}s ...", flush=True)
    print(f"  {label} 逾時", flush=True)
    return False


def workflow(sid, prompt, frames, w, h, img):
    return {
     "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf"}},
     "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", "type": "minimax"}},
     "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"}},
     "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
     "5": {"class_type": "LoadImage", "inputs": {"image": img, "upload": "image"}},
     "6": {"class_type": "MiniMaxH3ImageToVideo",
           "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": prompt,
                      "width": w, "height": h, "length": frames, "first_frame": ["5", 0]}},
     "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
     "8": {"class_type": "BasicScheduler", "inputs": {"model": ["10", 0], "scheduler": "simple", "steps": 8, "denoise": 1}},
     "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
     "10": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["1", 0], "shift_video": 12, "shift_audio": 3}},
     "11": {"class_type": "BasicGuider", "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
     "12": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["9", 0], "guider": ["11", 0], "sampler": ["7", 0], "sigmas": ["8", 0], "latent_image": ["6", 1]}},
     "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["3", 0]}},
     "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
     "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": 24, "audio": ["14", 0]}},
     "16": {"class_type": "SaveVideo", "inputs": {"video": ["15", 0], "filename_prefix": sid, "format": "auto", "codec": "auto"}},
    }


print("=== 啟動 ComfyUI ===", flush=True)
if not launch_comfy():
    raise SystemExit(1)
print("ready", flush=True)

done, failed = [], []
for m in manifest:
    sid = m["id"]
    final = f"{OUT}/{sid}.mp4"
    if os.path.exists(final):
        print(f"[{sid}] 已存在，跳過", flush=True)
        done.append(sid)
        continue
    print(f"=== [{sid}] {m['dur']}s {m['width']}x{m['height']} {m['frames']} 幀 ===", flush=True)
    ok = post(workflow(sid, m["prompt"], m["frames"], m["width"], m["height"], m["image"]), sid)
    if ok:
        vids = sorted(glob.glob(f"{COMFY}/output/{sid}_*.mp4"))
        if vids:
            subprocess.run(f'cp "{vids[-1]}" "{final}"', shell=True)
            print(f"[{sid}] ✓ {os.path.getsize(final)/1e6:.1f} MB", flush=True)
            done.append(sid)
        else:
            print(f"[{sid}] 無輸出檔", flush=True)
            failed.append(sid)
    else:
        failed.append(sid)
    launch_comfy()  # 每鏡後清記憶體

print(f"=== 完成 {len(done)}、失敗 {len(failed)} ===", flush=True)
print("DONE:", ",".join(done), flush=True)
print("FAILED:", ",".join(failed), flush=True)
print("H3_BATCH_DONE", flush=True)
