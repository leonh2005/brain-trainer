#!/usr/bin/env python3
"""H3 6 秒（兩段拼接）：t2v 73 幀 → 抽最後幀 → i2v 73 幀 → concat。

用法：colab exec -s test-t4 -f colab/h3_6s_split.py --timeout 0
"""
import glob
import json
import os
import subprocess
import time
import urllib.request

W, H, N, STEPS = 832, 480, 73, 8   # 73 = 17*4+5，3.04 秒/段
PROMPT = ("1980s retro anime, long stone staircase winding upward, afternoon sunlight "
          "through tree leaves, cicada summer atmosphere, leaves rustling in wind, warm light "
          "shifts across the stone steps. 1980s retro anime style, cel shading, flat colors, "
          "clean lineart.")


def sh(cmd, tail=800):
    print(f"$ {cmd[:110]}", flush=True)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-tail:], flush=True)
    return r


def post(workflow, label):
    req = urllib.request.Request("http://127.0.0.1:8188/prompt",
        data=json.dumps({"prompt": workflow}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
    except urllib.error.HTTPError as e:
        print(f"SUBMIT FAILED ({label}):", e.read().decode()[:1500], flush=True)
        raise
    print(f"{label} queued {pid}", flush=True)
    t0 = time.time()
    while True:
        time.sleep(15)
        try:
            h = json.loads(urllib.request.urlopen(
                f"http://127.0.0.1:8188/history/{pid}", timeout=15).read())
        except Exception:
            print(f"{label} ComfyUI 失聯（可能 OOM）", flush=True)
            raise SystemExit(1)
        if pid in h:
            el = time.time() - t0
            print(f"{label} done {el:.0f}s ({el/60:.1f} min)", flush=True)
            return h[pid].get("outputs", {})
        if int(time.time() - t0) % 120 < 15:
            print(f"  {label} {int(time.time()-t0)}s ...", flush=True)


BASE = {
 "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "fastvideo_fasth3_8step_v2_pruned-Q3_K_M.gguf"}},
 "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen3_VL_32B_MiniMax_H3_Q2.gguf", "type": "minimax"}},
 "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"}},
 "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
 "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
 "8": {"class_type": "BasicScheduler", "inputs": {"model": ["10", 0], "scheduler": "simple", "steps": STEPS, "denoise": 1}},
 "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
 "10": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["1", 0], "shift_video": 12, "shift_audio": 3}},
 "11": {"class_type": "BasicGuider", "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
 "12": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["9", 0], "guider": ["11", 0], "sampler": ["7", 0], "sigmas": ["8", 0], "latent_image": ["6", 1]}},
 "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["3", 0]}},
 "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
 "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": 24, "audio": ["14", 0]}},
}

print("=== 1. 啟動 ComfyUI ===", flush=True)
subprocess.run("pkill -f 'main.py.*8188' || true", shell=True)
time.sleep(2)
subprocess.Popen(["python", "main.py", "--listen", "127.0.0.1", "--port", "8188", "--lowvram"],
                 cwd="/content/ComfyUI",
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

# === 第一段：t2v ===
print("=== 2. 第一段 t2v (73 幀) ===", flush=True)
wf_a = dict(BASE)
wf_a["6"] = {"class_type": "MiniMaxH3ImageToVideo",
             "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": PROMPT,
                        "width": W, "height": H, "length": N}}
wf_a["16"] = {"class_type": "SaveVideo", "inputs": {"video": ["15", 0],
             "filename_prefix": "h3_segA", "format": "auto", "codec": "auto"}}
post(wf_a, "segA")
seg_a = sorted(glob.glob("/content/ComfyUI/output/h3_segA*.mp4"))[-1]
print("segA:", seg_a, flush=True)

# === 抽最後一幀 ===
print("=== 3. 抽 segA 最後一幀 ===", flush=True)
sh(f'ffmpeg -y -loglevel error -sseof -0.1 -i "{seg_a}" -frames:v 1 /content/ComfyUI/input/lastframe.png')
print("lastframe ok", os.path.getsize("/content/ComfyUI/input/lastframe.png"), flush=True)

# === 第二段：i2v（接第一段最後幀）===
print("=== 4. 第二段 i2v (73 幀) ===", flush=True)
wf_b = dict(BASE)
wf_b["5"] = {"class_type": "LoadImage", "inputs": {"image": "lastframe.png", "upload": "image"}}
wf_b["6"] = {"class_type": "MiniMaxH3ImageToVideo",
             "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": PROMPT,
                        "width": W, "height": H, "length": N, "first_frame": ["5", 0]}}
wf_b["16"] = {"class_type": "SaveVideo", "inputs": {"video": ["15", 0],
             "filename_prefix": "h3_segB", "format": "auto", "codec": "auto"}}
post(wf_b, "segB")
seg_b = sorted(glob.glob("/content/ComfyUI/output/h3_segB*.mp4"))[-1]
print("segB:", seg_b, flush=True)

# === 拼接 ===
print("=== 5. ffmpeg 拼接 ===", flush=True)
with open("/tmp/concat.txt", "w") as f:
    f.write(f"file '{seg_a}'\nfile '{seg_b}'\n")
sh('ffmpeg -y -loglevel error -f concat -safe 0 -i /tmp/concat.txt -c copy /content/ComfyUI/output/h3_6s_final.mp4')
final = "/content/ComfyUI/output/h3_6s_final.mp4"
print("FINAL:", final, os.path.getsize(final), "bytes", flush=True)
sh(f'ffprobe -v error -show_entries format=duration -show_entries stream=nb_frames -of default=noprint_wrappers=1 "{final}"')
print("H3_SPLIT_DONE", flush=True)
