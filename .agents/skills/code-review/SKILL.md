---
name: code-review
description: Review changes since a base ref along two axes (Standards and Spec) plus a pre-commit quality and security checklist.
disable-model-invocation: false
user-invocable: true
metadata:
  pack: project-harness
  version: "3.2"
---

# Two-Axis Code Review (`code-review`)

Review the diff between `HEAD` (or working tree) and a base ref (`main`, commit, or merge-base) along two axes:

## Axis 1 — Standards & Quality
- Does the diff follow `AGENTS.md` and documented project conventions?
- Are changes minimal, readable, and free of dead code, debug logs, or unrelated edits?
- Are security boundaries respected (no hardcoded secrets, no PII, safe input handling)?

## Axis 2 — Spec & Regressions
- Does the implementation satisfy every requirement in the user request or active plan?
- Are edge cases covered by automated tests?
- Could any modified contract break existing callers?

## Output Format
Group findings by severity (**Blocker**, **Suggestion**, **Nit**) with `file:line` references and a clear **Approve / Request Changes** verdict.
