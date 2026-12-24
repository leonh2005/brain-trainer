#!/usr/bin/env python3
"""從 Editkin 匯出的成片產出 .srt 字幕（不燒進畫面）。

用法（venv 必須是 ~/.venvs/audio）：
    ~/.venvs/audio/bin/python make_srt.py 成片.mp4 [另一支.mp4 ...]

    # 指定輸出、語言、模型
    ~/.venvs/audio/bin/python make_srt.py 成片.mp4 --out 成片.srt
    ~/.venvs/audio/bin/python make_srt.py 成片.mp4 --lang zh --model mlx-community/whisper-large-v3-turbo

預設輸出：與影片同目錄、同名 .srt（UTF-8，繁體，OpenCC s2twp）。

前提：使用者在 Editkin 匯出時要「關掉字幕軌」，否則燒進畫面的字幕會和 SRT 疊在一起。
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

MODEL = "mlx-community/whisper-large-v3-turbo"


def extract_wav(video: Path, wav: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn",
         "-ac", "1", "-ar", "16000", str(wav)],
        check=True,
    )


def fmt_ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def tighten(seg, pad=0.08):
    """Whisper 的段落界線常含前後靜音，用 word 時間收斂到實際發話範圍。"""
    words = seg.get("words") or []
    if not words:
        return seg["start"], seg["end"]
    start = max(seg["start"], words[0]["start"] - pad)
    end = min(seg["end"], words[-1]["end"] + pad)
    return start, end


def to_srt(segments, cc) -> str:
    blocks = []
    for seg in segments:
        text = seg["text"].strip()
        if not text:
            continue
        start, end = tighten(seg)
        blocks.append(
            f"{len(blocks) + 1}\n"
            f"{fmt_ts(start)} --> {fmt_ts(end)}\n"
            f"{cc.convert(text) if cc else text}\n"
        )
    return "\n".join(blocks)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, help="只給一支影片時可用")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--keep-variant", action="store_true", help="不做簡→繁轉換")
    args = ap.parse_args()

    if args.out and len(args.videos) > 1:
        sys.exit("--out 只能搭配一支影片")

    import mlx_whisper
    from opencc import OpenCC

    cc = None if args.keep_variant else OpenCC("s2twp")

    for video in args.videos:
        if not video.exists():
            sys.exit(f"找不到檔案：{video}")
        out = args.out or video.with_suffix(".srt")
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "a.wav"
            extract_wav(video, wav)
            result = mlx_whisper.transcribe(
                str(wav),
                path_or_hf_repo=args.model,
                language=args.lang,
                word_timestamps=True,
                condition_on_previous_text=False,
            )
        srt = to_srt(result["segments"], cc)
        out.write_text(srt, encoding="utf-8")
        n = srt.count(" --> ")
        print(f"{out.name}  {n} 句")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
