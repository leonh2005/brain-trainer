# -*- coding: utf-8 -*-
"""主控台錯誤 → 自動呼叫 CC 修復（非同步，不阻塞回應）。

錯誤經 scripts/cc_autofix.sh 丢給 OpenCode agent；它修不好才 Telegram 通知 Steven。
這裡只負責 fire-and-forget；節流與鎖都在 cc_autofix.sh。
"""
import subprocess

SCRIPT = '/Users/steven/CCProject/scripts/cc_autofix.sh'


def report(source: str, error: str, context_log: str = None) -> None:
    try:
        args = ['/bin/bash', SCRIPT, str(source), str(error)[:1500]]
        if context_log:
            args.append(context_log)
        subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True,
        )
    except Exception:
        pass
