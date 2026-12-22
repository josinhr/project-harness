# Plan: {{PLAN_NAME}}

- **Project:** {{PROJECT_NAME}} · **Created:** {{DATE}} · **Status:** `DRAFT` (`DRAFT` → `APPROVED` → `DONE`)

## Recovery Anchor (Autocompact)
- **Conventions:** Re-read `AGENTS.md` before editing after any compaction.
- **Verify command:** `{{VERIFY_CMD}}` (run to restore ground truth).

## Lean Spec
- **Outcome:** One-sentence description of the user-visible result.
- **Out of scope:** Explicit boundaries to prevent scope creep.

## Public Contracts First
Define interfaces, types, CLI flags, API payloads, or file formats before internal implementation details:
- `Contract 1:` ...

## Human Approval Gate
- [ ] Plan, contracts, and vertical slices explicitly approved by the user before writing production code.

---

## Vertical Slice 1: {{SLICE_1_NAME}}
- [ ] **Red:** Write failing automated test(s) for slice 1 acceptance criteria
- [ ] **Green + Refactor:** Implement minimal end-to-end logic (backend + UI/CLI if applicable)
- [ ] **Verify:** Run test suite / lint (exit `0`) and confirm user-visible behavior

## Vertical Slice 2: {{SLICE_2_NAME}}
- [ ] **Red:** Write failing automated test(s) for slice 2 acceptance criteria
- [ ] **Green + Refactor:** Implement minimal end-to-end logic
- [ ] **Verify:** Run test suite / lint (exit `0`) and confirm user-visible behavior

---

## Closure
- [ ] Two-axis `code-review` (Standards + Spec) clean
- [ ] Close plan (`archive` via `git mv` to `.agents/plans/archive/` or `status-in-place`) and update `ROADMAP.md` / `CHANGELOG.md` if applicable
