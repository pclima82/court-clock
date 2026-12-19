# CLAUDE.md — court-clock

Python 3.11+ library + CLI: procedural deadlines and case-assignment simulation.
Work plan and status: see `PLAN.md`.

## Structure
- `src/court_clock/` — package code (src layout)
- `tests/` — pytest tests (real edge cases)
- `calendars/` — example YAML jurisdictions (`br-labor`, `us-federal`)
- `.github/workflows/` — CI (pytest, ruff, mypy)

## Rules
- Code, comments, commits and README in English. Commits use conventional commits.
- Talk to Pedro in short Brazilian Portuguese: say what a step does and why, one at a time.
- One milestone at a time: run tests, summarize changes, update PLAN.md, commit, then STOP and wait for OK.
- Use ONLY synthetic or public data. Never real court data, names, case numbers or third-party personal data.
- Never commit secrets (tokens, keys, .env).
- Never put screenshots, transcripts or logs of AI sessions in the repo.
- Never invent facts about Pedro's experience in the README.
- Only one tool edits files at a time (Claude or Gemini). Commit before switching.
- Downloads go to `D:\downloads`, never to C:.

## Environment (Windows)
- Python: `D:\uv\python\cpython-3.13.14-windows-x86_64-none\python.exe`; `uv` is installed.
- `gh` is at `C:\Program Files\GitHub CLI\gh.exe` (not on PATH yet).
- Repo: https://github.com/pclima82/court-clock (public, MIT).
