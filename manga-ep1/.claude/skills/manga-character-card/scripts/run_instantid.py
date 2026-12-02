#!/usr/bin/env python3
"""InstantID：單張照片鎖臉，構圖由 prompt 自由控制"""
import math, sys, torch, numpy as np, cv2
from PIL import Image
from diffusers import StableDiffusionXLControlNetPipeline, ControlNetModel
from insightface.app import FaceAnalysis

CKPT = "/Volumes/1TOWC/ComfyUI/models/checkpoints/illustrious-xl-v1.0.safetensors"
LORA = "/Volumes/1TOWC/ComfyUI/models/loras/madoka_xl.safetensors"
IID = "/tmp/instantid"
REF = sys.argv[1] if len(sys.argv) > 1 else "/tmp/boy_ref_sq.jpg"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/instantid_out.png"
W = int(sys.argv[3]) if len(sys.argv) > 3 else 832
H = int(sys.argv[4]) if len(sys.argv) > 4 else 1216
IPA_SCALE = float(sys.argv[5]) if len(sys.argv) > 5 else 0.8
CN_SCALE = float(sys.argv[6]) if len(sys.argv) > 6 else 0.8

PROMPT = ("1boy, solo, teenage boy, 15 years old, high school student, "
          "boyish round face, soft cheeks, youthful, slim build, "
          "short black hair, straight hair, side part, neat hair, "
          "clear glasses, thin black frame glasses, gentle calm expression, "
          "white dress shirt, standing, full body, wide shot, "
          "camera at eye level, straight-on view, facing viewer, "
          "plain white background, character design sheet, "
          "1980s retro anime, vintage anime, cel shading, flat colors, "
          "clean thin lineart, masterpiece")
NEG = ("photorealistic, realistic, 3d, cgi, soft shading, modern anime, "
       "1girl, female, long hair, adult man, beard, low angle, from below, "
       "blurry, lowres, bad anatomy")


def draw_kps(w, h, kps, color_list=None):
    """把 5 個關鍵點畫成 ControlNet 條件圖（InstantID 官方做法）"""
    if color_list is None:
        color_list = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)]
    stickwidth = 4
    limbSeq = np.array([[0, 2], [1, 2], [3, 2], [4, 2]])
    kps = np.array(kps)
    out = np.zeros([h, w, 3])
    for limb in limbSeq:
        color = color_list[limb[0]]
        x, y = kps[limb][:, 0], kps[limb][:, 1]
        length = ((x[0] - x[1]) ** 2 + (y[0] - y[1]) ** 2) ** 0.5
        angle = math.degrees(math.atan2(y[0] - y[1], x[0] - x[1]))
        poly = cv2.ellipse2Poly((int(np.mean(x)), int(np.mean(y))),
                                (int(length / 2), stickwidth), int(angle), 0, 360, 1)
        out = cv2.fillConvexPoly(out.copy(), poly, color)
    out = (out * 0.6).astype(np.uint8)
    for i, kp in enumerate(kps):
        out = cv2.circle(out.copy(), (int(kp[0]), int(kp[1])), 10, color_list[i], -1)
    return Image.fromarray(out)


print("初始化人臉檢測...")
app = FaceAnalysis(name="antelopev2", root=IID, providers=["CPUExecutionProvider"])
app.prepare(ctx_id=0, det_size=(640, 640))

print("偵測參考圖人臉...")
ref_img = np.array(Image.open(REF).convert("RGB"))[:, :, ::-1]   # RGB→BGR
faces = app.get(ref_img)
if not faces:
    print("錯誤：偵測不到人臉"); sys.exit(1)
print(f"偵測到 {len(faces)} 張臉，取最大的一張")
face = sorted(faces, key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]))[-1]
face_emb_1 = torch.from_numpy(face.normed_embedding).unsqueeze(0).unsqueeze(0)
face_emb = face_emb_1.repeat(2, 1, 1).to(dtype=torch.float16, device="mps")
kps_img = draw_kps(W, H, face.kps)

print("載入 ControlNet (IdentityNet)...")
controlnet = ControlNetModel.from_pretrained(
    f"{IID}/ControlNetModel", torch_dtype=torch.float16)

print("載入 pipeline...")
pipe = StableDiffusionXLControlNetPipeline.from_single_file(
    CKPT, controlnet=controlnet, torch_dtype=torch.float16, use_safetensors=True)
pipe.to("mps")
pipe.load_ip_adapter(IID, subfolder="", weight_name="ip-adapter.bin",
                     image_encoder_folder=None)
pipe.set_ip_adapter_scale(IPA_SCALE)
pipe.load_lora_weights(LORA, adapter_name="madoka")
pipe.set_adapters(["madoka"], adapter_weights=[0.7])

print(f"生成中... {W}x{H} ipa={IPA_SCALE} cn={CN_SCALE}")
img = pipe(
    prompt=PROMPT, negative_prompt=NEG,
    image=kps_img,
    controlnet_conditioning_scale=CN_SCALE,
    ip_adapter_image_embeds=[face_emb],
    width=W, height=H,
    num_inference_steps=30,
    guidance_scale=5.0,
    generator=torch.Generator("cpu").manual_seed(20261207),
).images[0]
img.save(OUT)
print("已存:", OUT)
