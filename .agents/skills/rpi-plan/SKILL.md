---
name: rpi-plan
description: Create a lean Research-Plan-Implement (RPI) plan with public contracts first, vertical end-to-end slices, and a mandatory human approval gate before coding.
disable-model-invocation: true
user-invocable: true
metadata:
  pack: project-harness
  version: "3.2"
---

# RPI Plan (`rpi-plan`)

Use when planning a feature, refactor, or non-trivial fix. Avoid heavy multi-document bureaucracy: produce one concise plan in `.agents/plans/PLAN-YYYYMMDD-<slug>.md` using `PLAN_TEMPLATE.md` (in `.agents/templates/` or `templates/`).

## Workflow
1. **Research (read-only):** Inspect relevant files, existing conventions (`AGENTS.md`), tests, and target language/locale.
   - If the task touches several areas and your tool has subagents, give each one a single area and a closed question. They should answer with paths, contracts and conventions, not with file contents.
2. **Clarify ambiguities (tool-agnostic):** Ask concise clarifying questions (using an interactive question tool if available, or plain text) only for decisions the codebase cannot answer.
3. **Lean Spec (1–3 lines):** State the exact user-visible outcome and out-of-scope boundaries.
4. **Public Contracts First:** Define interfaces, types, CLI flags, or API schemas before internal implementation details.
5. **Vertical Slices (end-to-end):** Break work into 1–5 vertical slices where each slice delivers working logic + automated tests + verification (never horizontal backend → frontend → tests waterfalls).
6. **Human Approval Gate (mandatory):** Present the plan and wait for explicit user approval before creating/modifying production code.
