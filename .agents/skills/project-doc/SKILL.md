---
name: project-doc
description: Maintain lightweight project documentation (ROADMAP.md, BUGS.md, CHANGELOG.md) recording only verified functionality, decisions, or bugs.
disable-model-invocation: false
user-invocable: true
metadata:
  pack: project-harness
  version: "3.3"
---

# Project Documentation (`project-doc`)

Keep project docs accurate with minimal friction. Never document trivial reads or unverified drafts.

## Rules
- **`docs/ROADMAP.md` (or root `ROADMAP.md`):** Use the checklist (`## Block` → `### Phase` → `- [x]` / `- [ ]`).
- **A roadmap that points elsewhere:** if it has no checklist and leads to another file or tool, progress lives there. Read and change it there, in the way that place asks for; if it is outside this repository and nothing tells you how, ask first. Do not add tasks to the pointer or create another roadmap.
- **`docs/CHANGELOG.md`:** Log only verified user-facing changes, fixes, or breaking changes.
- **`docs/BUGS.md`:** Record reproducible bugs with root cause and fix commit when resolved.
- Keep entries concise (1–2 lines per item) and link to commits or files where helpful.
