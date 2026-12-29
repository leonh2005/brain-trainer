#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""處置股預測 → 隔日沖清單自動剔除（2026-12-29 新增）。

準處置（任一）就從 chip-tracker「隔日沖」清單與 telebot/data/swing_candidates.json 移除：
- tonight：官方注意股清單已達「第一款連續 3 日」→ 當晚公布處置、明起分盤。
- danger 且 est_hit：連續 2 日，盤中估今日 6 日累積漲跌幅 ≥25% → 今晚可能成為第 3 日。

每 5 分鐘由 LaunchAgent com.steven.disposition-swing-guard 觸發；
只在交易日 08:55–21:30 動作。同一檔同一天只推一次 Telegram。
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime

CC = os.path.expanduser('~/CCProject')
SIGNAL_URL = 'http://127.0.0.1:5950/api/signals/disposition'
CHIP_BASE = 'http://127.0.0.1:5950/svc/5850'
CAND_PATH = f'{CC}/telebot/data/swing_candidates.json'
STATE_PATH = os.path.expanduser('~/.local/share/disposition_swing_guard_state.json')
LOG_PATH = f'{CC}/logs/disposition_swing_guard.log'
TG_TOKEN_FILE = f'{CC}/.secrets/telegram_token.txt'
TG_CHAT = '7556217543'
LIST_NAME = '隔日沖'


def log(msg):
    line = f'[{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def http_json(url, method='GET', payload=None, timeout=20):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def telegram(text):
    try:
        with open(TG_TOKEN_FILE, encoding='utf-8') as f:
            token = f.read().strip()
        data = urllib.parse.urlencode({'chat_id': TG_CHAT, 'text': text}).encode()
        req = urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage', data=data)
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:  # noqa: BLE001 - 推播失敗不影響剔除
        log(f'telegram 失敗: {e}')


def _is_active_window(now):
    if now.weekday() >= 5:
        return False
    try:
        with open(f'{CC}/data/tw_market_holidays.json', encoding='utf-8') as f:
            raw = json.load(f)
        holidays = {d for y in raw.values() for d in y.get('days', [])}
        if now.date().isoformat() in holidays:
            return False
    except (OSError, ValueError):
        pass
    mins = now.hour * 60 + now.minute
    return 8 * 60 + 55 <= mins <= 21 * 60 + 30


def targets_from_predict(predict):
    """準處置名單 {code: 理由}：tonight（確定達標）∪ danger 且盤中估達門檻。"""
    out = {}
    for x in (predict or {}).get('tonight') or []:
        out[x['code']] = f"今晚將被處置（第一款連續 {x.get('streak', 3)} 日）"
    for x in (predict or {}).get('danger') or []:
        if x.get('est_hit'):
            est = x.get('est_pct')
            out[x['code']] = f'連續 2 日注意＋盤中估 6 日 {est:+.2f}%（≥25%）→ 今晚可能處置'
    return out


def _load_state():
    try:
        with open(STATE_PATH, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False)


def _drop_from_candidates(codes):
    """swing_candidates.json（5950「隔日沖候選」卡片資料）也剔除。"""
    try:
        with open(CAND_PATH, encoding='utf-8') as f:
            cand = json.load(f)
        before = cand.get('results') or []
        keep = [r for r in before if str(r.get('code')) not in codes]
        if len(keep) == len(before):
            return []
        cand['results'] = keep
        tmp = CAND_PATH + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cand, f, ensure_ascii=False, default=float)
        os.replace(tmp, CAND_PATH)
        return [str(r.get('code')) for r in before if str(r.get('code')) in codes]
    except (OSError, ValueError) as e:
        log(f'swing_candidates 更新失敗: {e}')
        return []


def main():
    now = datetime.now()
    if not _is_active_window(now):
        return
    sig = http_json(SIGNAL_URL, timeout=60)
    if not sig.get('ok'):
        log(f"signal 失敗: {sig.get('error')}")
        return
    targets = targets_from_predict((sig.get('data') or {}).get('predict'))
    if not targets:
        return
    data = http_json(f'{CHIP_BASE}/api/data', timeout=20)
    target_list = next((l for l in data.get('lists', []) if l.get('name') == LIST_NAME), None)
    if not target_list:
        return
    in_list = {s['code']: s.get('name', '') for s in target_list.get('stocks', [])}
    hits = sorted(set(targets) & set(in_list))
    if not hits:
        return
    removed = []
    for code in hits:
        try:
            http_json(f'{CHIP_BASE}/api/stocks/lists', method='DELETE',
                      payload={'code': code, 'list_id': target_list['id']})
            removed.append(code)
            log(f"移除隔日沖 {code} {in_list.get(code, '')}：{targets[code]}")
        except Exception as e:  # noqa: BLE001
            log(f'移除 {code} 失敗: {e}')
    if not removed:
        return
    dropped = _drop_from_candidates(set(removed))
    if dropped:
        log(f'swing_candidates.json 同步剔除: {dropped}')
    state = _load_state()
    today = now.date().isoformat()
    notified_by_day = state.get('notified') or {}
    notified = set(notified_by_day.get(today, []))
    fresh = [c for c in removed if c not in notified]
    if fresh:
        lines = [f"🚫 準處置剔除隔日沖：{c} {in_list.get(c, '')} — {targets[c]}" for c in fresh]
        telegram('\n'.join(lines))
        notified_by_day[today] = sorted(notified | set(fresh))
        state['notified'] = {d: notified_by_day[d] for d in sorted(notified_by_day)[-7:]}
        _save_state(state)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - LaunchAgent 要留 log
        log(f'失敗: {type(exc).__name__}: {exc}')
        sys.exit(1)
