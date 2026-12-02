#!/usr/bin/env python3
"""pstack 兩週實驗：使用率與成效代理指標。

用法：python3 scripts/pstack_experiment.py [--since 2026-11-21] [--until 2026-12-05]
輸出：~/CCProject/reports/pstack-experiment/report_<until>.md + .json
"""
from __future__ import annotations

import argparse, glob, json, os, re
from collections import Counter, defaultdict
from datetime import date, datetime

ROOTS = [os.path.expanduser("~/.claude/projects"), os.path.expanduser("~/pstack-config/projects")]
OUT_DIR = os.path.join(os.path.expanduser("~"), "CCProject", "reports", "pstack-experiment")
PSTACK = "pstack:"


def family(skill: str) -> str:
    if skill.startswith(PSTACK):
        return "pstack"
    if skill.startswith("superpowers:"):
        return "superpowers"
    if skill in ("code-review", "simplify", "security-review", "init", "run"):
        return "claude-builtin"
    return skill.split(":")[0] if ":" in skill else skill


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-11-21")
    ap.add_argument("--until", default=date.today().isoformat())
    args = ap.parse_args()

    daily = defaultdict(lambda: {"sessions": set(), "msgs": 0, "tools": 0, "skills": Counter(),
                                 "pstack_events": [], "tokens_in": 0, "tokens_out": 0,
                                 "tokens_cache_read": 0, "tokens_cache_write": 0})
    files = []
    for r in ROOTS:
        files.extend(glob.glob(os.path.join(r, "*", "*.jsonl")))

    for f in files:
        sid = os.path.basename(f)[:-6]
        try:
            with open(f, "r", errors="ignore") as fh:
                for line in fh:
                    if '"timestamp"' not in line:
                        continue
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    ts = (o.get("timestamp") or "")[:10]
                    if not ts or ts < args.since or ts > args.until:
                        continue
                    d = daily[ts]
                    d["sessions"].add(sid)
                    msg = o.get("message") or {}
                    usage = msg.get("usage") or {}
                    d["tokens_in"] += int(usage.get("input_tokens") or 0)
                    d["tokens_out"] += int(usage.get("output_tokens") or 0)
                    d["tokens_cache_read"] += int(usage.get("cache_read_input_tokens") or 0)
                    d["tokens_cache_write"] += int(usage.get("cache_creation_input_tokens") or 0)
                    if o.get("type") == "user":
                        c = msg.get("content")
                        if isinstance(c, str) and "<command-name>" not in c:
                            d["msgs"] += 1
                    if isinstance(msg.get("content"), list):
                        for item in msg["content"]:
                            if isinstance(item, dict) and item.get("type") == "tool_use":
                                d["tools"] += 1
                                if item.get("name") == "Skill":
                                    sk = (item.get("input") or {}).get("skill", "")
                                    d["skills"][sk] += 1
                                    if sk.startswith(PSTACK):
                                        d["pstack_events"].append((ts, sid[:8], sk))
        except Exception:
            continue

    os.makedirs(OUT_DIR, exist_ok=True)
    rows = []
    fams = Counter()
    for day in sorted(daily):
        d = daily[day]
        fam = Counter(family(s) for s in d["skills"].elements())
        fams.update(fam)
        rows.append({
            "date": day,
            "sessions": len(d["sessions"]),
            "user_msgs": d["msgs"],
            "tool_calls": d["tools"],
            "skills": sum(d["skills"].values()),
            "pstack_calls": sum(v for k, v in d["skills"].items() if k.startswith(PSTACK)),
            "top_skills": d["skills"].most_common(5),
            "tokens_in": d["tokens_in"], "tokens_out": d["tokens_out"],
            "cache_read": d["tokens_cache_read"], "cache_write": d["tokens_cache_write"],
        })
    total = {k: sum(r[k] for r in rows) for k in
             ("sessions", "user_msgs", "tool_calls", "skills", "pstack_calls",
              "tokens_in", "tokens_out", "cache_read", "cache_write")}
    report = {"since": args.since, "until": args.until, "days": rows,
              "totals": total, "skill_families": fams.most_common(),
              "pstack_events": [e for d in daily.values() for e in d["pstack_events"]]}
    json_path = os.path.join(OUT_DIR, f"report_{args.until}.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)

    md = [f"# pstack 實驗報告（{args.since} → {args.until}）", "",
          f"- 總覽：sessions {total['sessions']}｜user msgs {total['user_msgs']}｜tool calls {total['tool_calls']}｜Skill 呼叫 {total['skills']}",
          f"- **pstack 呼叫：{total['pstack_calls']}**",
          f"- tokens：in {total['tokens_in']:,}｜out {total['tokens_out']:,}｜cache read {total['cache_read']:,}｜cache write {total['cache_write']:,}",
          "", "## Skill 家族分布", ""]
    for name, n in fams.most_common(10):
        md.append(f"- {name}: {n}")
    md += ["", "## 每日", "", "| 日期 | sessions | msgs | tools | skills | pstack | tok in | tok out |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append("| {date} | {sessions} | {user_msgs} | {tool_calls} | {skills} | {pstack_calls} | {tokens_in:,} | {tokens_out:,} |".format(**r))
    md += ["", "## pstack 事件", ""]
    for e in report["pstack_events"]:
        md.append(f"- {e[0]} {e[2]} ({e[1]})")
    if not report["pstack_events"]:
        md.append("- （無）")
    md_path = os.path.join(OUT_DIR, f"report_{args.until}.md")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("wrote", md_path)
    print("pstack calls:", total["pstack_calls"], "| skills total:", total["skills"], "| sessions:", total["sessions"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
