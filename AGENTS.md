# Agent Guidelines

Write your project's own rules here, outside the marked block. They win over the block and over the skills.

<!-- project-harness:start -->
## How to work: Research → Plan → Implement → Verify

1. **Research and plan (`rpi-plan`):** read the code and its conventions first. Write a short plan in `.agents/plans/PLAN-YYYYMMDD-<name>.md` with the public contracts and vertical, end-to-end slices. **Wait for explicit human approval** before coding.
2. **Implement (`rpi-implement`):** one slice at a time, test first (red, green, refactor). Tick the plan's checkboxes and pause for review before committing.
3. **Verify (`rpi-verify`, `code-review`):** run tests and lint (exit `0`), show evidence, review the diff against the project's standards and against the request, then close the plan.
4. **Automate (`deterministify`):** when the same mistake happens twice, turn the rule into a check that fails by itself.

Small, obvious changes do not need a plan. The skills are in `.agents/skills/`.

- **Plan closure policy:** `archive`. (`archive`: move finished plans to `.agents/plans/archive/`; `status-in-place`: mark them `DONE` where they are.)

### Documentation (`project-doc`)

- `docs/ROADMAP.md` (or `ROADMAP.md`): checklist format of `ROADMAP_TEMPLATE.md`, so that people and scripts read progress the same way. If it only points to another place, progress lives there: follow it, and do not start a second checklist here.
- `docs/BUGS.md`: reproducible bugs, open and fixed.
- `docs/CHANGELOG.md`: verified changes and architectural decisions.

Templates are in `.agents/templates/`. Create each file only when the project needs it.

### Safety

- Never commit keys, tokens, passwords or personal data.
- Ask before destructive, irreversible or public actions.

### After context compaction

Do not guess conventions or state. Before editing anything:

1. Read `AGENTS.md` again (and `AGENTS.local.md` if it exists), and the active plan in `.agents/plans/`.
2. Run `git status` and the project's verification command.
<!-- project-harness:end -->
