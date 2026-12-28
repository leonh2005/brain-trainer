#!/usr/bin/env python3
"""建立/更新 Obsidian vault 的本機同步複本（只複製可讀檔，略過 dataless）。

Google Drive CloudStorage 內 dataless 檔案讀取會回 EDEADLK，直接複製只會得到空殼；
本腳本逐一試讀，能讀才複製到 ~/CCProject/vault-mirror/，並記錄略過數量。
待 Drive 設為離線可用、檔案 materialize 後，重跑本腳本即可補齊內容。
不刪除複本內任何檔案。
"""
import errno
import shutil
import sys
from datetime import datetime
from pathlib import Path

VAULT = Path.home() / "Library/CloudStorage/GoogleDrive-leonh2005@gmail.com/我的雲端硬碟/📚 學習 & 筆記/第二大腦"
MIRROR = Path.home() / "CCProject/vault-mirror"
LOG = Path.home() / "CCProject/logs/vault-mirror-sync.log"


def main() -> int:
    copied = skipped = failed = 0
    skipped_examples = []
    for src in VAULT.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(VAULT)
        dst = MIRROR / rel
        try:
            with src.open("rb") as f:
                f.read(1)
        except OSError as e:
            skipped += 1
            if len(skipped_examples) < 5:
                skipped_examples.append(f"{rel} ({e.errno})")
            continue
        except Exception as e:
            failed += 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)
            copied += 1

    msg = f"{datetime.now().isoformat(timespec='seconds')} copied={copied} dataless_skipped={skipped} other_failed={failed}"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")
    print(msg)
    for ex in skipped_examples:
        print("  skipped:", ex)
    return 0


if __name__ == "__main__":
    sys.exit(main())
