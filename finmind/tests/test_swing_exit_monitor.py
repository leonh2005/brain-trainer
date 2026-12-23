import json
from datetime import datetime

import intraday_monitor as m


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def reset_swing_state(monkeypatch):
    monkeypatch.setattr(m, '_universe', {})
    monkeypatch.setattr(m, '_universe_joined', {})
    monkeypatch.setattr(m, '_universe_missed', {})
    monkeypatch.setattr(m, '_ever_fixed', set())
    monkeypatch.setattr(m, '_swing_exit_positions', {})
    monkeypatch.setattr(m, '_swing_exit_loaded', False)
    monkeypatch.setattr(m, '_swing_exit_load_warned', False)
    monkeypatch.setattr(m, '_swing_exit_alerted', set())
    monkeypatch.setattr(m, '_swing_exit_subscribe_alerted', set())
    monkeypatch.setattr(m, '_fixed_watch_alerted', set())


def test_load_swing_exit_positions_uses_list_and_latest_strategy_baseline(monkeypatch, tmp_path):
    reset_swing_state(monkeypatch)
    track_path = tmp_path / 'swing_track.json'
    track_path.write_text(json.dumps({
        '2026-12-21': {'candidates': [{'code': '7767', 'name': '舊名', 'close': 90}]},
        '2026-12-23': {'candidates': [{'code': '7767', 'name': '仁大資訊', 'close': 96.5}]},
    }), encoding='utf-8')
    monkeypatch.setattr(m, 'SWING_TRACK_FILE', str(track_path))
    monkeypatch.setattr(m, 'SWING_EXIT_STATE', str(tmp_path / 'state.json'))
    monkeypatch.setattr(
        m.SESSION,
        'get',
        lambda *args, **kwargs: FakeResponse({
            'lists': [
                {'name': '觀察', 'stocks': [{'code': '2330', 'name': '台積電'}]},
                {'name': '隔日沖', 'stocks': [{'code': '7767', 'name': '仁大資訊'}]},
            ],
        }),
    )

    assert m.load_swing_exit_positions() is True
    assert m._swing_exit_positions == {
        '7767': {'name': '仁大資訊', 'baseline': 96.5, 'baseline_date': '2026-12-23'}
    }


def test_load_failure_alerts_once_and_retries(monkeypatch):
    reset_swing_state(monkeypatch)
    sent = []

    def fail(*_args, **_kwargs):
        raise OSError('service unavailable')

    monkeypatch.setattr(m.SESSION, 'get', fail)
    monkeypatch.setattr(m, 'send_telegram', lambda message: sent.append(message) or True)

    assert m.load_swing_exit_positions() is False
    assert m.load_swing_exit_positions() is False

    assert len(sent) == 1
    assert m._swing_exit_loaded is False


def test_sync_universe_keeps_swing_list_codes_subscribed(monkeypatch):
    reset_swing_state(monkeypatch)
    monkeypatch.setattr(m, '_vshape_watch', {'long': [], 'short': []})
    monkeypatch.setattr(
        m, 'load_swing_exit_positions',
        lambda: m._swing_exit_positions.update({
            '7767': {'name': '仁大資訊', 'baseline': 96.5, 'baseline_date': '2026-12-23'}
        }) or True,
    )
    monkeypatch.setattr(m, 'load_vshape_watch', lambda: {'long': [], 'short': []})
    monkeypatch.setattr(m, 'pick_universe', lambda: {})

    def subscribe(code, name, now, keep_ticks=False):
        m._universe[code] = name
        m._universe_joined[code] = now
        m._universe_missed[code] = 0
        return True

    monkeypatch.setattr(m, '_subscribe', subscribe)
    monkeypatch.setattr(m, 'send_telegram', lambda _message: True)

    m.sync_universe()

    assert m._universe['7767'] == '仁大資訊'


def test_check_swing_exit_sends_once_and_persists_state(monkeypatch, tmp_path):
    reset_swing_state(monkeypatch)
    m._swing_exit_positions['7767'] = {
        'name': '仁大資訊', 'baseline': 100.0, 'baseline_date': '2026-12-23',
    }
    state_path = tmp_path / 'state.json'
    monkeypatch.setattr(m, 'SWING_EXIT_STATE', str(state_path))
    sent = []
    monkeypatch.setattr(m, 'send_telegram', lambda message: sent.append(message) or True)

    bars = [
        {'t': f'09:0{i}', 'low': 99.0, 'close': 100.0, 'volume': 100}
        for i in range(5)
    ]
    bars.append({'t': '09:05', 'low': 97.9, 'close': 99.0, 'volume': 100})
    now = datetime(2026, 12, 24, 9, 6)

    m.check_swing_exit('7767', bars, now)
    m.check_swing_exit('7767', bars, now)

    assert len(sent) == 1
    assert '觸及進場基準價 -2% 停損' in sent[0]
    saved = json.loads(state_path.read_text(encoding='utf-8'))
    assert saved[datetime.now().date().isoformat()]['7767']['reason'] == 'stop_loss'
