"""SIGNALS 回傳契約測試。

2026-11-28 事故：新加的 holiday-guard 忘了 @_wrap，API 回 200 但前端
`loadCard` 的 `res.ok` 是 undefined，卡片顯示「讀取失敗」。
curl 看不出來，要看 dump-dom 或這支測試。
"""

import sources


def test_every_signal_is_wrapped():
    """每個 SIGNAL 都必須被 @_wrap 包過，否則前端拿不到 {ok, data, updated}。"""
    for name, fn in sources.SIGNALS.items():
        assert fn is not None, f"{name}: SIGNALS 裡是 None"
        assert fn.__qualname__ == "_wrap.<locals>.inner", (
            f"{name}: 缺少 @_wrap（qualname={fn.__qualname__}）。"
            "前端 loadCard 會因 res.ok 為 undefined 顯示「讀取失敗」"
        )


def test_wrap_envelope_shape():
    """_wrap 的輸出必須是 {ok: True, data, updated}。"""

    @sources._wrap
    def sample():
        return {"x": 1}, "2026-11-28 12:00"

    assert sample() == {"ok": True, "data": {"x": 1}, "updated": "2026-11-28 12:00"}


def test_wrap_catches_exception():
    """_wrap 必須把例外轉成 {ok: False, error}，不能讓卡片整個爆掉。"""
    import autofix
    orig_report = autofix.report
    autofix.report = lambda *a, **k: None
    try:
        @sources._wrap
        def broken():
            raise ValueError("boom")

        result = broken()
    finally:
        autofix.report = orig_report
    assert result["ok"] is False
    assert "ValueError" in result["error"]
    assert result["updated"] == ""


def test_paper_card_source_uses_all_six_spec_live_books(monkeypatch):
    labels = {
        "SNR": "SNR-A（日線）",
        "JINHYUNG": "金亨俊新高法",
        "TURTLE": "完整海龜",
        "RESONANCE_W3": "策略共振（W=3 日）",
        "VWAP": "VWAP Reclaim（5分）",
        "SNR_B": "SNR-B（日線＋60分）",
    }
    state = {
        "latest_date": "2026-12-23",
        "generated_at": "2026-12-23 17:17:00",
        "data_update": {
            "status": "partial",
            "codes_total": 1500,
            "codes_with_latest_day": 870,
        },
        "books": {
            key: {
                "metrics": {
                    "total_return_pct": 1.25,
                    "trades": 12,
                    "win_rate": 58.3,
                    "avg_r": 0.42,
                    "max_drawdown_pct": -3.1,
                    "profit_factor": 1.3,
                },
                "open_positions": [{"code": "2330"}],
                "today_signals": [{"code": "2454"}],
            }
            for key in labels
        },
    }
    monkeypatch.setattr(sources, "_read_json", lambda _path: state)
    monkeypatch.setattr(sources, "_mtime", lambda _path: "2026-12-23 17:17")

    response = sources.SIGNALS["paper"]()

    assert response["ok"] is True
    assert response["updated"] == "2026-12-23 17:17"
    assert response["data"]["latest_date"] == "2026-12-23"
    assert response["data"]["generated_at"] == "2026-12-23 17:17:00"
    assert response["data"]["data_update"]["codes_with_latest_day"] == 870
    assert [book["book"] for book in response["data"]["books"]] == list(labels)
    assert [book["label"] for book in response["data"]["books"]] == list(labels.values())
    assert response["data"]["books"][0]["return_pct"] == 1.25
    assert response["data"]["books"][0]["open_positions"] == 1
    assert response["data"]["books"][0]["today_signals"] == 1
