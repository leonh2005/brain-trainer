#!/usr/bin/env python3
"""H3 量產：逐鏡 i2v（首幀=picks 圖），依時長自動分段。

用法（在 Colab session 上）：
  colab exec -s <sess> -f colab/h3_batch.py --timeout 0 --env SHOTS=SC-01,SC-02

環境變數：
  SHOTS  逗號分隔鏡號；不給就跑 manifest 全部
  SKIP_EXISTING  1=已有輸出就跳過（斷點續跑）
"""
import glob
import json
import os
import subprocess
import time
import urllib.request

SHOTS = os.environ.get("SHOTS", "")
SKIP_EXISTING = os.environ.get("SKIP_EXISTING", "1") == "1"
PROJ = "/content/proj"
OUT = "/content/ComfyUI/output"

# 讀 manifest（由本機 prepare 產生：id, dur, prompt, frames）
manifest = json.load(open(f"{PROJ}/manifest.json"))
if SHOTS:
    wanted = {s.strip() for s in SHOTS.split(",")}
    manifest = [m for m in manifest if m["id"] in wanted]

print(f"待生成 {len(manifest)} 鏡", flush=True)


def sh(cmd, tail=600):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-tail:], flush=True)
    return r


def start_comfy():
    subprocess.run("pkill -f 'main.py.*8188' || true", shell=True)
    time.sleep(2)
    subprocess.Popen(["python", "main.py", "--listen", "127.0.0.1", "--port", "8188", "--lowvram"],
                     cwd="/content/ComfyUI",
                     stdout=open("/tmp/comfy.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(3)
        try:
            urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5)
            return True
        except Exception:
            pass
    return False


def post(workflow, label):
    req = urllib.request.Request("http://127.0.0.1:8188/prompt",
        data=json.dumps({"prompt": workflow}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
    except urllib.error.HTTPError as e:
        print(f"SUBMIT FAILED ({label}):", e.read().decode()[:1200], flush=True)
        return None
    print(f"  {label} queued {pid}", flush=True)
    t0 = time.time()
    while True:
        time.sleep(15)
        try:
            h = json.loads(urllib.request.urlopen(
                f"http://127.0.0.1:8188/history/{pid}", timeout=15).read())
        except Exception:
            print(f"  {label} ComfyUI 失聯（OOM）", flush=True)
            return None
        if pid in h:
            el = time.time() - t0
            print(f"  {label} done {el:.0f}s ({el/60:.1f} min)", flush=True)
            return h[pid].get("outputs", {})
        if int(time.time() - t0) % 180 < 15:
            print(f"    {label} {int(time.time()-t0)}s ...", flush=True)


def workflow(shot_id, prompt, frames, first_image=None, prefix=None, shot_w=832, shot_h=480):
    wf = {
     "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf"}},
     "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", "type": "minimax"}},
     "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"}},
     "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
     "6": {"class_type": "MiniMaxH3ImageToVideo",
           "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": prompt,
                      "width": shot_w, "height": shot_h, "length": frames}},
     "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
     "8": {"class_type": "BasicScheduler", "inputs": {"model": ["10", 0], "scheduler": "simple", "steps": 8, "denoise": 1}},
     "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
     "10": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["1", 0], "shift_video": 12, "shift_audio": 3}},
     "11": {"class_type": "BasicGuider", "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
     "12": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["9", 0], "guider": ["11", 0], "sampler": ["7", 0], "sigmas": ["8", 0], "latent_image": ["6", 1]}},
     "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["3", 0]}},
     "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
     "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": 24, "audio": ["14", 0]}},
     "16": {"class_type": "SaveVideo", "inputs": {"video": ["15", 0], "filename_prefix": prefix or shot_id, "format": "auto", "codec": "auto"}},
    }
    if first_image:
        wf["5"] = {"class_type": "LoadImage", "inputs": {"image": first_image, "upload": "image"}}
        wf["6"]["inputs"]["first_frame"] = ["5", 0]
    return wf


# === 環境準備 ===
if not os.path.isdir("/content/ComfyUI"):
    print("=== 安裝 ComfyUI ===", flush=True)
    os.chdir("/content")
    sh("git clone -q https://github.com/comfyanonymous/ComfyUI")
    sh("git clone -q https://github.com/city96/ComfyUI-GGUF /content/ComfyUI/custom_nodes/ComfyUI-GGUF")
    sh("cd /content/ComfyUI && pip install -q -r requirements.txt && pip install -q gguf sentencepiece", tail=600)

M = "/content/ComfyUI/models"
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

# 把 manifest 的首幀圖複製到 ComfyUI/input
os.makedirs("/content/ComfyUI/input", exist_ok=True)
for m in manifest:
    src = f"{PROJ}/{m['image']}"
    if os.path.exists(src):
        sh(f'cp "{src}" /content/ComfyUI/input/')

print("=== 啟動 ComfyUI ===", flush=True)
if not start_comfy():
    print("ComfyUI 啟動失敗", flush=True)
    raise SystemExit(1)
print("ready", flush=True)

done, failed = [], []
for m in manifest:
    sid = m["id"]
    dur = m["dur"]
    frames = m["frames"]
    segs = m["segs"]          # 1 或 2
    img = m.get("image")       # 首幀檔名（已在 ComfyUI/input）
    prompt = m["prompt"]

    final_path = f"{OUT}/{sid}_final.mp4"
    if SKIP_EXISTING and os.path.exists(final_path):
        print(f"[{sid}] 已存在，跳過", flush=True)
        done.append(sid)
        continue

    print(f"=== [{sid}] {dur}s, {frames} 幀, {segs} 段 ===", flush=True)

    if segs == 1:
        r = post(workflow(sid, prompt, frames, img, prefix=f"{sid}_segA", shot_w=m.get("width",832), shot_h=m.get("height",480)), f"{sid}_A")
        if r is None:
            failed.append(sid)
            start_comfy()
            continue
        vids = sorted(glob.glob(f"{OUT}/{sid}_segA*.mp4"))
        if not vids:
            print(f"[{sid}] 無輸出", flush=True)
            failed.append(sid)
            continue
        sh(f'cp "{vids[-1]}" "{final_path}"')
    else:
        # 兩段：每段 frames//2 對齊到 17k+5
        f1 = 56
        r1 = post(workflow(sid, prompt, f1, img, prefix=f"{sid}_segA", shot_w=m.get("width",832), shot_h=m.get("height",480)), f"{sid}_A")
        if r1 is None:
            failed.append(sid)
            start_comfy()
            continue
        va = sorted(glob.glob(f"{OUT}/{sid}_segA*.mp4"))[-1]
        lf = f"{sid}_lastframe.png"
        sh(f'ffmpeg -y -loglevel error -sseof -0.1 -i "{va}" -frames:v 1 "/content/ComfyUI/input/{lf}"')
        r2 = post(workflow(sid, prompt, f1, lf, prefix=f"{sid}_segB", shot_w=m.get("width",832), shot_h=m.get("height",480)), f"{sid}_B")
        if r2 is None:
            failed.append(sid)
            start_comfy()
            continue
        vb = sorted(glob.glob(f"{OUT}/{sid}_segB*.mp4"))[-1]
        with open("/tmp/cc.txt", "w") as f:
            f.write(f"file '{va}'\nfile '{vb}'\n")
        sh(f'ffmpeg -y -loglevel error -f concat -safe 0 -i /tmp/cc.txt -c copy "{final_path}"')

    if os.path.exists(final_path):
        sz = os.path.getsize(final_path)
        print(f"[{sid}] ✓ {final_path} ({sz/1e6:.1f} MB)", flush=True)
        done.append(sid)
    else:
        failed.append(sid)

print(f"=== 完成 {len(done)} 鏡、失敗 {len(failed)} 鏡 ===", flush=True)
print("DONE:", ",".join(done), flush=True)
print("FAILED:", ",".join(failed), flush=True)
print("H3_BATCH_DONE", flush=True)
