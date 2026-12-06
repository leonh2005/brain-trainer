import time

import modal

app = modal.App("wan22-phase1-probe")
vol = modal.Volume.from_name("wan22-hf-cache", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.5.1",
        "diffusers>=0.35",
        "transformers>=4.46",
        "accelerate",
        "safetensors",
        "sentencepiece",
        "protobuf",
        "imageio",
        "imageio-ffmpeg",
        "huggingface_hub",
    )
)


@app.function(gpu="A10G", timeout=3600, image=image, volumes={"/root/.cache/huggingface": vol})
def probe():
    import os
    import torch
    from diffusers import DiffusionPipeline
    from diffusers.utils import export_to_video

    props = torch.cuda.get_device_properties(0)
    print(f"GPU: {props.name}  {props.total_memory/1e9:.1f} GB", flush=True)
    print("torch", torch.__version__, "cuda", torch.version.cuda, flush=True)

    t0 = time.time()
    pipe = DiffusionPipeline.from_pretrained(
        "Wan-AI/Wan2.2-TI2V-5B", torch_dtype=torch.float16
    )
    print("pipeline class:", type(pipe).__name__, flush=True)
    print(f"load {time.time()-t0:.1f}s", flush=True)
    pipe.enable_model_cpu_offload()
    try:
        pipe.vae.enable_tiling()
    except Exception as e:
        print("vae tiling skip:", e, flush=True)

    gen = torch.Generator(device="cpu").manual_seed(1234)
    t0 = time.time()
    out = pipe(
        prompt="1980s anime cel animation, a teenage girl smiling at the camera, soft cinematic light, film grain",
        negative_prompt="blurry, low quality, distorted face",
        height=480,
        width=832,
        num_frames=25,
        num_inference_steps=20,
        guidance_scale=5.0,
        generator=gen,
    )
    dt = time.time() - t0
    peak = torch.cuda.max_memory_allocated() / 1e9
    print(f"GEN OK: 25 frames 480p in {dt:.1f}s ({dt/25:.2f}s/frame), peak {peak:.1f} GB", flush=True)

    os.makedirs("/tmp/out", exist_ok=True)
    export_to_video(out.frames[0], "/tmp/out/test.mp4", fps=24)
    print("saved /tmp/out/test.mp4", flush=True)


@app.local_entrypoint()
def main():
    probe.remote()
