# -*- coding: utf-8 -*-
"""每週 Inbox 彙整：掃 Obsidian 00_Inbox 最近 7 天的新檔案，LLM 摘要成週報。

輸出：<vault>/Resources/每週彙整/YYYY-Www.md
用途：Inbox 只進不出會變成垃圾場；這支負責定期把新東西整理成可讀的知識。
"""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

VAULT = (Path.home() / 'Library' / 'CloudStorage'
         / 'GoogleDrive-leonh2005@gmail.com' / '我的雲端硬碟'
         / '📚 學習 & 筆記' / '第二大腦')
INBOX = VAULT / '00_收件匣'
OUT_DIR = VAULT / '05_資源' / '每週彙整'
DAYS = 7
MAX_ITEMS = 40
MAX_CHARS = 400


def read_frontmatter(text):
    m = re.match(r'^---\n(.*?)\n---\n', text, re.S)
    meta = {}
    if not m:
        return meta, text
    for line in m.group(1).splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, text[m.end():]


def collect_recent():
    if not INBOX.exists():
        return []
    cutoff = datetime.now() - timedelta(days=DAYS)
    items = []
    for p in INBOX.rglob('*.md'):
        try:
            if datetime.fromtimestamp(p.stat().st_mtime) < cutoff:
                continue
            text = p.read_text(encoding='utf-8', errors='replace')
            meta, body = read_frontmatter(text)
            body = re.sub(r'\s+', ' ', body).strip()
            items.append({
                'source': meta.get('source', p.parent.name),
                'title': (meta.get('url') or p.stem)[:100],
                'url': meta.get('url', ''),
                'path': str(p.relative_to(VAULT)),
                'body': body[:MAX_CHARS],
            })
        except Exception:
            continue
    items.sort(key=lambda x: x['source'])
    return items[:MAX_ITEMS]


def call_llm(items):
    key = json.load(open(os.path.expanduser('~/.claude/settings.json')))['env']['ANTHROPIC_API_KEY']
    lines = []
    for i, it in enumerate(items, 1):
        lines.append(f"[{i}] ({it['source']}) {it['title']}\n{it['body']}")
    prompt = f"""以下是本週新進 Inbox 的 {len(items)} 筆資料。請用繁體中文寫一份週報：

1. 依來源分組（github-stars / threads-saved / keep / 其他）
2. 每筆給一句話說明「這是什麼」＋一句「對 Steven 的價值」
3. 挑出最重要的 3 筆放在最前面，標明為什麼重要
4. 最後給一段「本週觀察」：這些資料反映什麼趨勢

格式用 Markdown，直接輸出週報內容，不要前言。

資料：
{chr(10).join(lines)}"""
    body = json.dumps({
        'model': 'claude-haiku-5-5',
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': 3000,
    }).encode()
    req = urllib.request.Request(
        'https://opencode.ai/zen/go/v1/chat/completions', data=body,
        headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json',
                 'x-opencode-session': 'weekly-inbox-digest',
                 'User-Agent': 'weekly-inbox-digest/1.0'}, method='POST')
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())['choices'][0]['message']['content']


def notify(text):
    token = open(os.path.expanduser('~/CCProject/.secrets/telegram_token.txt')).read().strip()
    data = urllib.parse.urlencode({'chat_id': '7556217543', 'text': text,
                                   'disable_web_page_preview': 'true'}).encode()
    req = urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage', data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read()).get('ok')


def main():
    items = collect_recent()
    if not items:
        print('最近 7 天沒有新 Inbox 資料')
        return
    print(f'收集到 {len(items)} 筆')
    digest = call_llm(items)

    now = datetime.now()
    year, week, _ = now.isocalendar()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f'{year}-W{week:02d}.md'
    header = f"""---
source: weekly-digest
week: {year}-W{week:02d}
generated_at: {now:%Y-%m-%d %H:%M}
item_count: {len(items)}
status: processed
---

# 每週 Inbox 彙整 {year}-W{week:02d}

> 涵蓋 {len(items)} 筆新資料 · 產生於 {now:%Y-%m-%d %H:%M}

"""
    out.write_text(header + digest, encoding='utf-8')
    print(f'寫入 {out}')

    try:
        notify(f'📚 每週 Inbox 彙整完成\n{len(items)} 筆 → Resources/每週彙整/{out.name}')
    except Exception as e:
        print(f'Telegram 通知失敗: {e}')


if __name__ == '__main__':
    main()
