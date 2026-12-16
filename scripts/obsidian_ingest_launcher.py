#!/usr/bin/env python3
"""LaunchAgent 的入口：由 /opt/homebrew/bin/python3 啟動後再跑 obsidian_ingest.sh。

為什麼不讓 launchd 直接跑 /bin/bash：
  macOS TCC 會擋 launchd-spawned /bin/bash 讀取 ~/Library/CloudStorage（Google Drive），
  回 "Operation not permitted"（2026-11-30 將 VAULT 從外接碟改到 CloudStorage 後，
  到 12-16 每天都失敗）。/opt/homebrew/bin/python3 已有 Full Disk Access，
  子程序（bash → claude）會繼承它的 TCC 身分。
"""
import os
import subprocess

script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'obsidian_ingest.sh')
raise SystemExit(subprocess.call(['/bin/bash', script]))
