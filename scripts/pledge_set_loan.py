#!/usr/bin/env python3
"""更新質押『實際動用借款金額』（維持率分母）。

理由：證券商的不限用途借貸餘額沒有 API（shioaji 只有期貨 margin 與交割帳戶餘額），
只能手動更新。改完 holiday-guard 卡片會顯示更新日期，避免又用舊數字算維持率。

用法：
  python3 scripts/pledge_set_loan.py 1031000
  python3 scripts/pledge_set_loan.py --show
"""
import json
import sys
from datetime import date
from pathlib import Path

CFG = Path.home() / "CCProject" / "config" / "pledge_portfolio.json"


def main() -> int:
    d = json.loads(CFG.read_text(encoding="utf-8"))
    if not sys.argv[1:] or sys.argv[1] == "--show":
        print(f"實際動用 loan_amount = {d.get('loan_amount', 0):,}")
        print(f"核准額度 credit_limit = {d.get('credit_limit', 0):,}")
        print(f"更新日期 loan_updated_at = {d.get('loan_updated_at', '（未記錄）')}")
        return 0
    try:
        amount = int(float(sys.argv[1].replace(",", "")))
    except ValueError:
        print("請給數字，例如：1031000"); return 1
    d["loan_amount"] = amount
    d["loan_updated_at"] = date.today().isoformat()
    CFG.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    limit = int(d.get("credit_limit", 0))
    print(f"已更新：實際動用 {amount:,}｜核准額度 {limit:,}｜未動用 {limit - amount:,}｜{d['loan_updated_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
