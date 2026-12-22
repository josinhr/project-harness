---
name: rpi-implement
description: Execute one vertical slice of an approved RPI plan using Red-Green-Refactor TDD, update plan checkboxes, and pause for review before committing.
disable-model-invocation: true
user-invocable: true
metadata:
  pack: project-harness
  version: "3.2"
---

# RPI Implement (`rpi-implement`)

Execute **one vertical slice at a time** from an approved plan in `.agents/plans/`. Never implement all slices at once unless the user explicitly asks to batch them.

## Workflow (TDD integrated)
1. **Confirm slice scope:** Re-read the active slice and its public contracts. Do not expand scope silently.
2. **Red:** Write or update failing unit/integration tests that encode the slice's acceptance criteria and observe them fail.
3. **Green:** Write the simplest implementation that makes the tests pass cleanly.
4. **Refactor:** Clean up duplication and adhere strictly to `AGENTS.md` conventions while keeping tests green.
5. **Checkpoint:** Mark completed checkboxes in the active plan and run `rpi-verify` before asking the user to approve the commit.
