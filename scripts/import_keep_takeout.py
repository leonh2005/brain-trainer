# -*- coding: utf-8 -*-
"""把 Google Takeout 的 Keep 匯出轉成 Markdown，放進 Obsidian 00_Inbox/keep/。

用法：
  python3 import_keep_takeout.py ~/Downloads/Takeout/Keep
支援 Takeout 的兩種格式：
  - .json（2024 後新版，優先）
  - .html（舊版）

Keep 沒有官方 API，這支是「半自動」補救：你定期下載 Takeout，
解壓後跑一次，新增的筆記就會進 Inbox。
"""
import json
import re
import sys
from datetime import datetime
from html import unescape
from pathlib import Path

VAULT = (Path.home() / 'Library' / 'CloudStorage'
         / 'GoogleDrive-leonh2005@gmail.com' / '我的雲端硬碟'
         / '📚 學習 & 筆記' / '第二大腦')
OUT_DIR = VAULT / '00_收件匣' / 'keep'


def safe_name(title, fallback):
    name = re.sub(r'[\\/:*?"<>|]', '-', title or fallback).strip()[:80]
    return name or fallback


def ts_to_date(usec):
    try:
        return datetime.fromtimestamp(int(usec) / 1e6).strftime('%Y-%m-%d')
    except Exception:
        return datetime.now().strftime('%Y-%m-%d')


def render(title, body, created, labels, source_id):
    tag_line = ', '.join(labels) if labels else 'keep'
    return f"""---
source: keep
created: {created}
tags: [keep-import, {tag_line}]
keep_id: {source_id}
status: inbox
---

# {title or '（無標題）'}

{body}
"""


def parse_json_note(data):
    title = data.get('title', '')
    created = ts_to_date(data.get('createdTimestampUsec'))
    labels = [l.get('name', '') for l in data.get('labels', []) if l.get('name')]
    lines = []
    if data.get('textContent'):
        lines.append(data['textContent'].strip())
    for item in data.get('listContent', []) or []:
        mark = 'x' if item.get('isChecked') else ' '
        lines.append(f"- [{mark}] {item.get('text', '').strip()}")
    body = '\n'.join(lines).strip()
    return title, body, created, labels, data.get('id', '')


def parse_html_note(path):
    html = path.read_text(encoding='utf-8', errors='replace')

    def grab(cls):
        m = re.search(rf'<div class="{cls}">(.*?)</div>', html, re.S)
        return unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip() if m else ''

    title = grab('title')
    text = grab('text')
    lines = []
    if text:
        lines.append(text)
    for m in re.finditer(r'<li[^>]*>(.*?)</li>', html, re.S):
        item = unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip()
        checked = 'checked' in (m.group(0).split('>')[0] or '')
        lines.append(f"- [{'x' if checked else ' '}] {item}")
    created = datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d')
    return title or path.stem, '\n'.join(lines).strip(), created, [], path.stem


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = Path(sys.argv[1]).expanduser()
    if not src.is_dir():
        print(f'找不到資料夾：{src}')
        sys.exit(1)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    written = skipped = 0

    json_files = sorted(src.glob('*.json'))
    if json_files:
        for p in json_files:
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
            except Exception as e:
                print(f'跳過 {p.name}：{e}')
                continue
            title, body, created, labels, sid = parse_json_note(data)
            if not (title or body):
                skipped += 1
                continue
            out = OUT_DIR / f'{safe_name(title, p.stem)}.md'
            if out.exists():
                skipped += 1
                continue
            out.write_text(render(title, body, created, labels, sid), encoding='utf-8')
            written += 1
    else:
        for p in sorted(src.glob('*.html')):
            title, body, created, labels, sid = parse_html_note(p)
            if not (title or body):
                skipped += 1
                continue
            out = OUT_DIR / f'{safe_name(title, p.stem)}.md'
            if out.exists():
                skipped += 1
                continue
            out.write_text(render(title, body, created, labels, sid), encoding='utf-8')
            written += 1

    print(f'完成：寫入 {written} 篇，略過 {skipped} 篇（空白或已存在）')
    print(f'輸出：{OUT_DIR}')


if __name__ == '__main__':
    main()
