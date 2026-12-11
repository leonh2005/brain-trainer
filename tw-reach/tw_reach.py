"""tw-reach：台灣常用來源的統一搜尋 CLI。

用法：
    python3 tw_reach.py <來源> search "<關鍵字>" [--limit N]
    python3 tw_reach.py <來源> read "<url>"
"""

import argparse
import json
import sys

from sources import bahamut, ptt, threads, x_twitter

SOURCES = {"ptt": ptt, "x": x_twitter, "bahamut": bahamut, "threads": threads}


def main() -> int:
    parser = argparse.ArgumentParser(description="台灣常用來源搜尋")
    parser.add_argument("source", choices=sorted(SOURCES))
    parser.add_argument("action", choices=["search", "read"])
    parser.add_argument("target", help="搜尋關鍵字或文章 URL")
    parser.add_argument("--board", default="", help="PTT 看板名稱（預設 Gossiping）")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    mod = SOURCES[args.source]
    try:
        if args.action == "search":
            if args.source == "ptt":
                data = mod.search(args.board or "Gossiping", args.target, args.limit)
            else:
                data = mod.search(args.target, args.limit)
        else:
            data = mod.read(args.target)
    except Exception as exc:  # noqa: BLE001 - CLI 頂層錯誤直接回報
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1

    print(json.dumps({"ok": True, "source": args.source, "data": data}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
