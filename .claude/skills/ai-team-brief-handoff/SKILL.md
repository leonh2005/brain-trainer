---
name: ai-team-brief-handoff
description: Use when alerting Muse agent via ai-team/briefs handoff.
category: automation
---

# ai-team-brief-handoff

When a local automation detects a condition requiring the resident Muse agent to act, write a timestamped Markdown brief to `/Users/steven/ai-team/briefs/` (atomic: write `.tmp` then `os.replace`) and keep existing notification channels (e.g. Telegram).

- Filename: `YYYYMMDD-HHMMSS-<slug>.md`; content must state time, source script, what happened, and the exact action requested.
- Smoke-test the writer by redirecting the briefs dir to a temp dir; never write test briefs into the real `/Users/steven/ai-team/briefs/`.
