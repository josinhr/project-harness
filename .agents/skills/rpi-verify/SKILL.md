---
name: rpi-verify
description: Run deterministic verification (tests, lint, typecheck, build) and produce platform-agnostic evidence (PR, MR, ticket, or local) before closing a slice or plan.
disable-model-invocation: false
user-invocable: true
metadata:
  pack: project-harness
  version: "3.2"
---

# RPI Verify & Evidence (`rpi-verify`)

Run before marking a slice or plan complete. Never claim work is done without fresh command output and concrete evidence.

## 1. Deterministic Checks
1. **Automated suite:** Run the project's test suite, linter, typecheck/build, and `scripts/check-roadmap.py` (if present); require exit code `0`.
2. **Diff hygiene:** Inspect `git status` and `git diff --stat` to confirm no unintended files, debug leftovers, or secrets are included.

## 2. Platform-Agnostic Evidence (PR / MR / Ticket / Local)
Tailor the proof to the type of change:
- **Frontend / UI:** Before/after **desktop and mobile** viewport screenshots (or short recording for complex motion/flows).
- **Backend / CLI / Infra:** Exact command output, pass/fail counts, and a concise flow/architecture diagram if contracts or topology changed.
- **Deploy / Rollback (when applicable):** Include concrete deploy order and rollback steps whenever the change touches production, migrations, or shared infrastructure.

## 3. Closure Summary
Always report:
- **How it was verified:** exact commands and results.
- **Estimated complexity:** `S` / `M` / `L` + any residual risks.
- **Close plan:** Follow the repo's configured plan-close policy (`archive`: move completed plan to `.agents/plans/archive/` via `git mv`; or `status-in-place`: mark `Status: DONE` in place) and update `ROADMAP.md` / `CHANGELOG.md` if applicable.
