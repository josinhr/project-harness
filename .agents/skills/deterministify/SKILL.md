---
name: deterministify
description: Turn a repeated agent mistake or a written rule into an automatic check (type, linter, test or small script), with a baseline for old violations that can only shrink.
disable-model-invocation: true
user-invocable: true
metadata:
  pack: project-harness
  version: "3.2"
---

# From rule to check (`deterministify`)

Use it when an agent makes the same mistake a second time, or when a rule in `AGENTS.md` matters too much to depend on someone remembering it.

## 1. Choose one rule
- Start with rules the project has already written down (`AGENTS.md`, decision records, templates). They are decided: no need to ask again.
- If the code follows two conventions at once, show an example of each and ask the user which one stays.
- Put the rule in one sentence that is either true or false for a given file. If you cannot, leave it as advice: a check that guesses creates noise and ends up ignored.

## 2. Choose the simplest tool
Take the first option that can express the rule:
1. The formatter or the type system.
2. A rule that the project's linter already includes.
3. The linter's configurable rules, such as forbidden imports or syntax.
4. An existing plugin, or a short script without dependencies, run by the tests or by pre-commit.

## 3. Write errors that explain the fix
Each failure shows:
- The place: `file:line`.
- `What to do:` the concrete correction.
- `Convention:` the document that explains the rule.

## 4. Prove it
Break the rule on purpose and watch the check fail. Undo it and watch the check pass. Until you have seen both, the check is not finished.

## 5. Deal with old violations
If the code already breaks the rule in many places, record them in `.harness-baseline.json` instead of blocking everyone:
- A violation that is not in the baseline fails.
- A baseline entry that no longer exists fails too, until it is removed. That way the list only gets shorter.

## 6. Clean up
Replace the long explanation in `AGENTS.md` with one line: `Enforced by: <check>`. Finish by telling the user what is now checked and what is still advice.
