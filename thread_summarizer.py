#!/usr/bin/env python3
"""
Thread 珍藏摘要產生器
每天早上 7:00 執行，讀取前一天新增的筆記並產生摘要
"""

import os
from datetime import date, timedelta
from pathlib import Path

from google import genai

GEMINI_API_KEY = open(os.path.expanduser("~/CCProject/.secrets/gemini_key.txt")).read().strip()
VAULT_PATH = Path("/Users/steven/Library/CloudStorage/GoogleDrive-leonh2005@gmail.com/我的雲端硬碟/📚 學習 & 筆記/第二大腦")
THREAD_DIR = VAULT_PATH / "10_雜項" / "thread"
SUMMARY_DIR = THREAD_DIR / "摘要"
# marker 放本機：Google Drive 對 dotfile 的讀取會 timeout（實測 .last_summarized 連續三次 Errno 60）
MARKER_FILE = Path(os.path.expanduser("~/.local/state/thread_summarizer_last.txt"))


def get_notes_to_summarize() -> list[Path]:
    """取得需要摘要的筆記：第一次執行讀全部，之後只讀前一天的"""
    all_notes = [
        p for p in THREAD_DIR.glob("*.md")
        if p.parent == THREAD_DIR  # 只讀 thread/ 根目錄，不含子資料夾
    ]

    if not MARKER_FILE.exists():
        # 第一次執行，讀取全部
        return all_notes

    # 讀取上次執行日期
    last_date = date.fromisoformat(MARKER_FILE.read_text().strip())
    yesterday = date.today() - timedelta(days=1)

    # 只取前一天新增/修改的筆記
    return [
        p for p in all_notes
        if date.fromtimestamp(p.stat().st_mtime) == yesterday
    ]


def summarize_notes(notes: list[Path], target_date: date) -> str:
    """用 Gemini 產生摘要"""
    if not notes:
        return f"# {target_date} Thread 珍藏摘要\n\n今日無新增珍藏。\n"

    combined = ""
    for note in notes:
        content = note.read_text(encoding="utf-8").strip()
        if content:
            combined += f"=== {note.stem} ===\n{content}\n\n"

    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = (
        f"以下是 {target_date} 的 Threads 珍藏筆記內容，請幫我整理成繁體中文摘要。\n"
        "每一則筆記用小標題區分，重點條列式呈現，簡潔易讀。\n\n"
        f"{combined}"
    )

    result = client.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=[prompt]
    )

    header = f"# {target_date} Thread 珍藏摘要\n\n"
    return header + result.text.strip() + "\n"


def main():
    notes = get_notes_to_summarize()
    target_date = date.today() - timedelta(days=1) if MARKER_FILE.exists() else date.today()

    if not notes:
        print(f"{target_date} 無新增珍藏，跳過摘要。")
        MARKER_FILE.write_text(date.today().isoformat())
        return

    summary_content = summarize_notes(notes, target_date)

    # 建立摘要資料夾
    today_str = date.today().isoformat()
    output_dir = SUMMARY_DIR / today_str
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / "摘要.md"
    output_file.write_text(summary_content, encoding="utf-8")
    print(f"摘要已儲存：{output_file}")

    # 更新 marker
    MARKER_FILE.write_text(date.today().isoformat())


if __name__ == "__main__":
    main()
