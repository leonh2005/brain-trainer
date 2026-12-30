#!/usr/bin/env python3
"""本機 vault 複本與 Google Drive vault 的雙向同步。

預設（pull）：Google Drive → ~/CCProject/vault-mirror（只複製可讀檔，略過 dataless）。
--push：~/CCProject/vault-mirror → Google Drive（把 ingest 新增/更新的檔案寫回）。
       只寫「複本比 Drive 新」或 Drive 沒有的檔案；unreadable/dataless 沿用原檔不覆蓋。

Google Drive CloudStorage 內 dataless 檔案讀取會回 EDEADLK；本機複本是 ingest 的讀寫來源。
"""
import shutil
import sys
from datetime import datetime
from pathlib import Path

VAULT = Path.home() / "Library/CloudStorage/GoogleDrive-leonh2005@gmail.com/我的雲端硬碟/📚 學習 & 筆記/第二大腦"
MIRROR = Path.home() / "CCProject/vault-mirror"
LOG = Path.home() / "CCProject/logs/vault-mirror-sync.log"


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")
    print(msg)


def pull() -> int:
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
        except Exception:
            failed += 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)
            copied += 1

    log(f"{datetime.now().isoformat(timespec='seconds')} pull copied={copied} dataless_skipped={skipped} other_failed={failed}")
    for ex in skipped_examples:
        log(f"  skipped: {ex}")
    return 0


def push() -> int:
    pushed = skipped = failed = 0
    for src in MIRROR.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(MIRROR)
        dst = VAULT / rel
        try:
            if dst.exists():
                sd, ss = dst.stat(), src.stat()
                if sd.st_size == ss.st_size and int(sd.st_mtime) >= int(ss.st_mtime):
                    skipped += 1
                    continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            pushed += 1
        except Exception as e:
            failed += 1
            if failed <= 5:
                log(f"  push failed: {rel} ({type(e).__name__}: {e})")
    log(f"{datetime.now().isoformat(timespec='seconds')} push pushed={pushed} skipped={skipped} failed={failed}")
    return 0


def main() -> int:
    if "--push" in sys.argv:
        return push()
    return pull()


if __name__ == "__main__":
    sys.exit(main())
