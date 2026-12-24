import live_daily


STRATEGIES = ('SNR', 'JINHYUNG', 'TURTLE', 'RESONANCE_W3', 'VWAP', 'SNR_B')


def sample_state(data_update=None):
    return {
        'latest_date': '2026-12-24',
        'generated_at': '2026-12-24 17:17:00',
        'data_update': data_update,
        'books': {
            key: {
                'metrics': {
                    'total_return_pct': 1.25,
                    'trades': 12,
                    'win_rate': 58.3,
                    'avg_r': 0.42,
                    'max_drawdown_pct': 3.1,
                },
                'open_positions': [{}],
                'today_signals': [{}],
            }
            for key in STRATEGIES
        },
    }


def test_summary_lists_six_strategies_and_marks_it_as_simulation():
    message = live_daily.build_telegram_summary(sample_state())

    assert '資料日 2026-12-24' in message
    assert '產生時間 2026-12-24 17:17:00' in message
    assert '歷史策略回測／模擬，不是實際成交' in message
    assert all(name in message for name in (
        'SNR-A（日線）', '金亨俊新高法', '完整海龜',
        '策略共振（W=3 日）', 'VWAP Reclaim（5分）', 'SNR-B（日線＋60分）',
    ))


def test_summary_warns_when_yahoo_refresh_was_partial():
    state = sample_state({
        'status': 'partial',
        'codes_total': 1500,
        'codes_with_rows': 898,
        'codes_with_latest_day': 870,
    })

    message = live_daily.build_telegram_summary(state)

    assert '日線更新不完整' in message
    assert '870/1500' in message


def test_summary_says_not_updated_when_no_refresh_metadata():
    message = live_daily.build_telegram_summary(sample_state())

    assert '日線更新狀態未記錄' in message


def test_send_summary_uses_secret_file_and_reports_success(monkeypatch, tmp_path):
    token_file = tmp_path / 'telegram_token.txt'
    token_file.write_text('test-token-only', encoding='utf-8')
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(request, timeout):
        seen['url'] = request.full_url
        seen['body'] = request.data.decode()
        seen['timeout'] = timeout
        return Response()

    monkeypatch.setattr(live_daily, 'TELEGRAM_TOKEN_FILE', str(token_file))
    monkeypatch.setattr(live_daily, 'urlopen', fake_urlopen)

    assert live_daily.send_telegram_summary('summary') is True
    assert '/bottest-token-only/sendMessage' in seen['url']
    assert 'chat_id=7556217543' in seen['body']
    assert 'text=summary' in seen['body']
