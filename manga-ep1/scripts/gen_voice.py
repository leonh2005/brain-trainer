#!/usr/bin/env python3
"""把 script.md「配音對照」表逐句轉成 wav（mlx-audio / Kokoro，lang_code=z）。

用法：
  ~/.venvs/audio/bin/python scripts/gen_voice.py                # 全部台詞
  ~/.venvs/audio/bin/python scripts/gen_voice.py --shots SC-06,SC-07
  ... --force  # 重產
輸出：out/voice/{鏡號}_{序號}.wav ＋ out/voice/manifest.json
manifest 供 assemble.py 排時間軸：每句有 shot / file / offset(秒)
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
SCRIPT = PROJ / "script.md"
OUT = PROJ / "out" / "voice"
VENV_PY = Path.home() / ".venvs" / "audio" / "bin" / "python"
MODEL = "mlx-community/Kokoro-82M-bf16"

DEFAULT_VOICES = {
    "洪成益": "zm_yunjian",
    "周慧青": "zf_xiaobei",
    "林意芳": "zf_xiaoni",
    "洪棠": "zf_xiaoxiao",
    "同學": "zm_yunxi",
    "女同學": "zf_yunxia",
}
SKIP = {"", "——", "…", "……"}


def parse_lines() -> list[dict]:
    text = SCRIPT.read_text(encoding="utf-8")
    sec = text.split("## 配音對照", 1)
    if len(sec) < 2:
        raise SystemExit("script.md 找不到「配音對照」段")
    rows = []
    for line in sec[1].splitlines():
        if not line.startswith("| SC-"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        shot, speaker, words = cells[0], cells[1], cells[2]
        if words in SKIP:
            continue
        speaker = re.sub(r"[（(].*?[)）]", "", speaker).strip()
        rows.append({"shot": shot, "speaker": speaker, "text": words})
    return rows


def probe_duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 2)
    except ValueError:
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="逗號分隔鏡號")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--model", default=MODEL)
    args = ap.parse_args()

    rows = parse_lines()
    if args.shots:
        wanted = {s.strip() for s in args.shots.split(",")}
        rows = [r for r in rows if r["shot"] in wanted]
    if not rows:
        print("沒有符合的台詞", file=sys.stderr)
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    idx_by_shot: dict[str, int] = {}
    offset_by_shot: dict[str, float] = {}

    for row in rows:
        shot = row["shot"]
        idx_by_shot[shot] = idx_by_shot.get(shot, 0) + 1
        idx = idx_by_shot[shot]
        name = f"{shot}_{idx:02d}"
        dst = OUT / f"{name}.wav"
        if not (dst.exists() and not args.force):
            voice = DEFAULT_VOICES.get(row["speaker"], "zm_yunjian")
            prefix = f"tmp_{name}"
            cmd = [str(VENV_PY), "-m", "mlx_audio.tts.generate",
                   "--model", args.model, "--text", row["text"],
                   "--voice", voice, "--lang_code", "z",
                   "--output_path", str(OUT), "--file_prefix", prefix]
            r = subprocess.run(cmd, capture_output=True, text=True)
            produced = sorted(OUT.glob(f"{prefix}_*.wav"))
            if r.returncode != 0 or not produced:
                print(f"失敗 {name}: {(r.stderr or r.stdout)[-300:]}", file=sys.stderr)
                continue
            produced[0].rename(dst)
            for extra in OUT.glob(f"{prefix}_*.wav"):
                extra.unlink()
        dur = probe_duration(dst)
        off = offset_by_shot.get(shot, 0.0)
        manifest.append({"shot": shot, "file": dst.name, "speaker": row["speaker"],
                         "text": row["text"], "offset": round(off, 2), "duration": dur})
        offset_by_shot[shot] = off + dur + 0.15
        print(f"✓ {dst.name}  {row['speaker']}「{row['text'][:16]}」 {dur}s")

    mf = OUT / "manifest.json"
    mf.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"完成 {len(manifest)} 句 → {mf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
