---
name: pre-commit
description: Quality checklist before committing code to ace-tracker
disable-model-invocation: false
---

# Pre-Commit Quality Checklist

## 1. Run Verification

```bash
uv run python verify_pr.py
```

Runs the unit tests, a syntax check, a full tracker run, and the Playwright
browser tests (`test_ui.py` on Chromium and WebKit, then the accessibility and
page-size checks in `test_ui_audit.py`) in one pass —
prints `OK: ...` on success, or the full diagnostic output for whichever
check failed. All unit tests must pass; the tracker run must generate
every page in `data/` (`ACE_Dashboard.html`, `history.html`, `records.html`,
`what-is-ace.html`) with no errors or NaN values. Use `uv run python verify_pr.py --fast` to skip the live tracker run
and browser tests during quick iteration.

## 2. Security Check

```bash
git status
git diff
```

Verify: no API keys, credentials, personal file paths, or `.env` files staged.

## 3. Commit Message

```
Brief summary (50 chars or less)

Detailed explanation if needed:
- What changed and why
- Breaking changes or migration notes
```

The attribution trailer is added per session; don't hardcode one here.

Good: "Fix duration calculation for subtropical storms"
Bad: "Fixed bug", "Updates"
