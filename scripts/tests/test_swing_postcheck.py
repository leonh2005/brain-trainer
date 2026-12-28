"""隔日沖盤後檢查必須採用今日最後一次選股結果。"""
import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / 'swing_postcheck.py'


@pytest.fixture
def postcheck():
    spec = importlib.util.spec_from_file_location('swing_postcheck', _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _set_log(postcheck, tmp_path, monkeypatch, text):
    path = tmp_path / 'screener.log'
    path.write_text(text, encoding='utf-8')
    monkeypatch.setattr(postcheck, 'SCREENER_LOG', str(path))


def test_success_after_earlier_failure_uses_latest_result(postcheck, tmp_path, monkeypatch):
    _set_log(postcheck, tmp_path, monkeypatch, (
        '2026-12-28 13:00:32,743 ERROR ⚠️ 隔日沖選股失敗：快照為空\n'
        '2026-12-28 13:17:13,523 INFO 深度篩選耗時 24.6s（候選 14 檔，通過 0 檔）\n'
        '2026-12-28 13:17:13,523 INFO ===== 選股完成：0 檔（全部分析候選 14 檔）=====\n'
    ))

    assert postcheck.screener_status('2026-12-28') == ('ok', '選股完成，深度篩選 24.6s')


def test_failure_after_earlier_success_is_still_failure(postcheck, tmp_path, monkeypatch):
    _set_log(postcheck, tmp_path, monkeypatch, (
        '2026-12-28 13:00:13,523 INFO 深度篩選耗時 20.0s（候選 10 檔，通過 1 檔）\n'
        '2026-12-28 13:00:13,523 INFO ===== 選股完成：1 檔 =====\n'
        '2026-12-28 13:10:32,743 ERROR ⚠️ 隔日沖選股失敗：快照為空\n'
    ))

    assert postcheck.screener_status('2026-12-28') == ('fail', '選股失敗（見 screener.log）')
