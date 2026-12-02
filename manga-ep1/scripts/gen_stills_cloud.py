#!/usr/bin/env python3
"""Cloudflare Workers AI 出圖（免費額度 10k neurons/天）。

前置：
  export CF_ACCOUNT_ID=...        # Cloudflare dashboard 右下 Account ID
  export CF_API_TOKEN=...         # API Token（Workers AI 權限）

用法：
  python3 scripts/gen_stills_cloud.py --shots SC-01 --candidates 1
  python3 scripts/gen_stills_cloud.py --limit 5 --model "@cf/black-forest-labs/flux-1-schnell"

注意：
- model id 以 Cloudflare 官方文件為準（免費模型常變動），先用預設值實測。
- 產物寫入 out/stills/{SC}_{n}.png，供 manga-qc 與 manga-assemble 接手。
- 無自訂 LoRA：畫風靠提示詞 + 後製（ffmpeg 顆粒/調色）。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
SB = PROJ / "storyboard.json"
OUT = PROJ / "out" / "stills"
SUFFIX = ("1980s retro anime, vintage anime, cel shading, flat colors, clean thin lineart, "
          "film grain, single cinematic frame, masterpiece")
NEG = ("modern anime, digital painting, 3d, photorealistic, photo, blurry, lowres, text, "
       "watermark, split screen, two panels, diptych, character sheet, collage")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--candidates", type=int, default=1)
    ap.add_argument("--model", default="@cf/black-forest-labs/flux-1-schnell")
    ap.add_argument("--size", default="1024x576")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    account = os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = os.environ.get("CF_API_TOKEN", "").strip()
    if not account or not token:
        print("缺 CF_ACCOUNT_ID / CF_API_TOKEN（見檔頭說明）", file=sys.stderr)
        return 1

    sb = json.loads(SB.read_text(encoding="utf-8"))
    shots = sb.get("shots", [])
    if args.shots:
        wanted = {s.strip() for s in args.shots.split(",")}
        shots = [s for s in shots if s["id"] in wanted]
    if args.limit:
        shots = shots[: args.limit]
    width, height = (int(x) for x in args.size.lower().split("x"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{args.model}"
    done = 0
    for shot in shots:
        prompt = ", ".join(p for p in [shot.get("visual", ""), sb.get("style", ""), SUFFIX] if p)
        for n in range(1, args.candidates + 1):
            payload = {"prompt": prompt + ", negative: " + NEG, "width": width, "height": height}
            req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                          headers={"Authorization": "Bearer " + token,
                                                   "Content-Type": "application/json"})
            try:
                r = urllib.request.urlopen(req, timeout=120)
                data = r.read()
            except Exception as e:
                print(f"失敗 {shot['id']}: {e}", file=sys.stderr)
                continue
            dst = out_dir / f"{shot['id']}_{n}.png"
            dst.write_bytes(data)
            done += 1
            print(f"✓ {dst}")
    print(f"完成 {done} 張")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
