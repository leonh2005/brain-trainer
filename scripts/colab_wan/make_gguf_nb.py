import json

NTFY = "https://ntfy.sh/wan22probe-steven-9f3k2"

cells = []

cells.append({
    "cell_type": "markdown",
    "metadata": {},
    "source": [
        "# Wan 2.2 TI2V-5B GGUF Q4 on Colab T4\n",
        "\n",
        "ComfyUI + ComfyUI-GGUF，Q4_K_M transformer、Q4_K_M umt5、wan2.2 VAE。\n",
        "進度與結果自動上傳到 ntfy。\n",
    ],
})

setup = '''import subprocess, time, os, json, sys

NTFY = "https://ntfy.sh/wan22probe-steven-9f3k2"
T0 = time.time()

def say(msg):
    print(msg, flush=True)
    try:
        subprocess.run(["curl", "-s", "-m", "20", "-d", msg[:3000], NTFY],
                       capture_output=True, text=True)
    except Exception:
        pass

def sh(cmd, timeout=1800):
    r = subprocess.run(cmd, shell=True, text=True, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        say("FAILED: " + cmd[:80] + "\\n" + (r.stderr or "")[-600:])
        raise SystemExit(1)
    return r.stdout

say("stage1 start: env")
print(sh("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader"))
print(sh("free -g | head -2"))
print(sh("df -h /content | tail -1"))

say("stage2: clone ComfyUI")
if not os.path.isdir("/content/ComfyUI"):
    sh("git clone -q --depth 1 https://github.com/comfyanonymous/ComfyUI /content/ComfyUI")
sh("cd /content/ComfyUI && pip -q install -r requirements.txt 2>&1 | tail -3")
if not os.path.isdir("/content/ComfyUI/custom_nodes/ComfyUI-GGUF"):
    sh("git clone -q --depth 1 https://github.com/city96/ComfyUI-GGUF /content/ComfyUI/custom_nodes/ComfyUI-GGUF")
sh("pip -q install gguf sentencepiece 2>&1 | tail -2")
print(sh("/opt/bin/python -c 'import torch;print(torch.__version__, torch.cuda.is_available())' 2>/dev/null || python -c 'import torch;print(torch.__version__, torch.cuda.is_available())'"))
say("stage2 done: ComfyUI ready, %.0fs" % (time.time() - T0))
'''

cells.append({
    "cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
    "source": setup.splitlines(True),
})

models = '''from huggingface_hub import hf_hub_download
import os, time

paths = {
 "/content/ComfyUI/models/diffusion_models": ("QuantStack/Wan2.2-TI2V-5B-GGUF", "Wan2.2-TI2V-5B-Q4_K_M.gguf"),
 "/content/ComfyUI/models/text_encoders": ("city96/umt5-xxl-encoder-gguf", "umt5-xxl-encoder-Q4_K_M.gguf"),
 "/content/ComfyUI/models/vae": ("QuantStack/Wan2.2-TI2V-5B-GGUF", "VAE/Wan2.2_VAE.safetensors"),
}
for d in paths:
    os.makedirs(d, exist_ok=True)

t = time.time()
for d, (repo, fn) in paths.items():
    say("downloading " + fn)
    hf_hub_download(repo, fn, local_dir=d)
    say("got " + fn + " %.0fs" % (time.time() - t))

import subprocess
print(subprocess.run("ls -lh /content/ComfyUI/models/diffusion_models /content/ComfyUI/models/text_encoders /content/ComfyUI/models/vae",
                     shell=True, capture_output=True, text=True).stdout)
say("stage3 done: models downloaded %.0fs total" % (time.time() - T0))
'''

cells.append({
    "cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
    "source": models.splitlines(True),
})

gen = '''import subprocess, time, json, os, glob

say("stage4: start ComfyUI server")
log = open("/content/comfy.log", "w")
proc = subprocess.Popen(
    "cd /content/ComfyUI && python main.py --port 8188 --listen 127.0.0.1 --reserve-vram 0.8",
    shell=True, stdout=log, stderr=log)

srv = False
for i in range(90):
    time.sleep(3)
    try:
        import urllib.request
        urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=3)
        srv = True
        break
    except Exception:
        pass
if not srv:
    say("FAILED: server no start\\n" + open("/content/comfy.log").read()[-800:])
    raise SystemExit(1)
info = json.loads(urllib.request.urlopen("http://127.0.0.1:8188/object_info", timeout=20).read())
names = set(info.keys())
say("stage4 done: server up %.0fs, UNET_GGUF=%s CLIP_GGUF=%s Wan22Latent=%s" % (
    time.time() - T0, "UnetLoaderGGUF" in names, "CLIPLoaderGGUF" in names,
    "Wan22ImageToVideoLatent" in names))

unet_node = "UnetLoaderGGUF" if "UnetLoaderGGUF" in names else "UNETLoader"
clip_node = "CLIPLoaderGGUF" if "CLIPLoaderGGUF" in names else "CLIPLoader"

prompt = {
  "37": {"class_type": unet_node, "inputs": {"unet_name": "Wan2.2-TI2V-5B-Q4_K_M.gguf"}},
  "38": {"class_type": clip_node, "inputs": {"clip_name": "umt5-xxl-encoder-Q4_K_M.gguf", "type": "wan"}},
  "39": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
  "48": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["37", 0], "shift": 8.0}},
  "6":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["38", 0], "text": "1980s anime cel animation, a teenage girl smiling at the camera, soft cinematic light, film grain"}},
  "8":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["38", 0], "text": "blurry, low quality, distorted face, static, watermark"}},
  "55": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["39", 0], "width": 576, "height": 320, "length": 25, "batch_size": 1}},
  "3":  {"class_type": "KSampler", "inputs": {"model": ["48", 0], "positive": ["6", 0], "negative": ["8", 0],
          "latent_image": ["55", 0], "seed": 1234, "steps": 20, "cfg": 5.0,
          "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}},
  "7":  {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["39", 0]}},
  "47": {"class_type": "SaveWEBM", "inputs": {"images": ["7", 0], "filename_prefix": "wan22_t4",
          "codec": "vp9", "fps": 16, "crf": 20}},
}

import urllib.request
req = urllib.request.Request("http://127.0.0.1:8188/prompt",
                             data=json.dumps({"prompt": prompt, "client_id": "probe"}).encode(),
                             headers={"Content-Type": "application/json"})
try:
    r = json.loads(urllib.request.urlopen(req, timeout=30).read())
except Exception as e:
    body = getattr(e, "read", lambda: b"")()
    say("FAILED: prompt submit " + str(e)[:200] + " " + body.decode()[:600])
    raise SystemExit(1)
pid = r["prompt_id"]
say("stage5: queued " + pid + ", %.0fs elapsed" % (time.time() - T0))

done = None
last_report = 0
for i in range(240):  # 最多 40 分鐘
    time.sleep(10)
    h = json.loads(urllib.request.urlopen("http://127.0.0.1:8188/history/" + pid, timeout=20).read())
    if pid in h:
        done = h[pid]
        break
    el = time.time() - T0
    if el - last_report > 300:
        last_report = el
        say("still sampling %.0fs elapsed" % el)

if not done:
    say("FAILED: generation timeout after %.0fs" % (time.time() - T0))
    raise SystemExit(1)

status = done.get("status", {})
say("GEN DONE status=%s in %.0fs total" % (status.get("status_str"), time.time() - T0))

files = []
for node_out in (done.get("outputs") or {}).values():
    for key in ("images", "gifs", "videos"):
        for f in node_out.get(key, []) or []:
            files.append(f.get("filename"))
print("outputs:", files)
say("outputs: " + str(files))

for f in files:
    p = "/content/ComfyUI/output/" + str(f)
    if os.path.exists(p):
        sz = os.path.getsize(p) / 1e6
        say("file %s %.1f MB" % (f, sz))
        up = subprocess.run(["curl", "-s", "-m", "180", "-F", "reqtype=fileupload",
                             "-F", "fileToUpload=@" + p, "https://catbox.moe/user/api.php"],
                            capture_output=True, text=True)
        say("upload: " + (up.stdout or up.stderr)[:200])

try:
    print(open("/content/comfy.log").read()[-1500:])
except Exception:
    pass
'''

cells.append({
    "cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
    "source": gen.splitlines(True),
})

nb = {
    "cells": cells,
    "metadata": {"accelerator": "GPU",
                 "colab": {"provenance": [], "gpuType": "T4"},
                 "kernelspec": {"display_name": "Python 3", "name": "python3"}},
    "nbformat": 4, "nbformat_minor": 0,
}
json.dump(nb, open("/tmp/wan_colab_gguf.ipynb", "w"), ensure_ascii=False, indent=1)
print("ok cells", len(cells))
