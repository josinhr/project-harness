# project-harness

A small set of rules, skills and templates that make coding agents work in a predictable way: **research, plan, wait for your approval, implement in small slices, verify with evidence**.

It is plain Markdown plus four Python scripts without dependencies. It works with any agent that reads `AGENTS.md`, and includes pointer files for Claude Code, Cursor, GitHub Copilot and OpenCode.

## Why

Agents write code quickly, but they also skip the plan, widen the scope, say "done" without running anything, and forget the rules when the context is compacted. This project tackles each problem with the simplest thing that works:

| Problem | Answer |
|---|---|
| Codes before you agree on what to build | A short plan with a mandatory approval gate |
| Huge changes that nobody can review | Vertical slices, one at a time, tests first |
| "It works" without proof | Fresh command output and evidence before closing |
| The same mistake again and again | The rule becomes an automatic check |
| Loses the thread after compaction | A recovery routine: rules, plan, `git status`, tests |

## Quick start

You need Git and Python 3.11 or later. Use `python3` on Linux and macOS, or `py -3` on Windows.

```bash
git clone https://github.com/josinhr/project-harness.git
cd project-harness
python3 scripts/adopt.py /path/to/your-project --dry-run   # look first
python3 scripts/adopt.py /path/to/your-project
```

It never overwrites your rules: if you already have an `AGENTS.md`, it adds a marked block at the end. Running it again changes nothing.

Then ask your agent for a plan. In Claude Code, type `/rpi-plan add login with email`. In other tools, ask for it by name: *"Use the rpi-plan skill to add login with email"*.

`rpi-plan`, `rpi-implement` and `deterministify` only start when you ask for them. The other three can also start by themselves.

## What it installs

```text
your-project/
├── AGENTS.md                      # the rules (or a block added to yours)
├── .agents/
│   ├── skills/                    # the six skills below
│   ├── templates/                 # plan, roadmap, bugs and changelog
│   ├── plans/                     # one file per plan, with an archive
│   └── .harness-managed.json      # hashes, so updates respect your edits
└── .claude/skills                 # link to .agents/skills for Claude Code
```

| Skill | What it does |
|---|---|
| `rpi-plan` | Researches the code and writes a short plan for you to approve |
| `rpi-implement` | Builds one slice of the plan, tests first |
| `rpi-verify` | Runs the checks, gathers evidence and closes the plan |
| `code-review` | Reviews a diff on two axes: project standards and what was asked |
| `deterministify` | Turns a repeated mistake into an automatic check |
| `project-doc` | Keeps the roadmap, bugs and changelog short and true |

## Make it yours

Nothing here is meant to be used as is. Write your own rules in `AGENTS.md`, and edit or replace any skill.

| Option | Effect |
|---|---|
| `--adapters claude,cursor,copilot,opencode` | Adds a pointer file for each tool you name |
| `--plan-close archive` or `status-in-place` | Moves finished plans to an archive, or marks them where they are |
| `--mode sidecar` | Keeps everything out of `git status`, for shared repositories |
| `--dry-run` | Lists what would be written or changed, with the text of every rule, skill, template and pointer file, and writes nothing |
| `--update` | Brings new versions of the block, the skills and the templates. Anything you edited is kept and listed as a conflict |

Your agents follow this text with your permissions, so read it before each update:

```bash
git pull
python3 scripts/adopt.py /path/to/your-project --update --dry-run   # read the changes
python3 scripts/adopt.py /path/to/your-project --update
```

Your projects never change by themselves: each one keeps its own copy, and `.harness-managed.json` records the last commit that wrote something in it. New skills also arrive when you run the script without `--update`. If a run is interrupted, repeat the same command and it completes what is missing.

To take the new version of something you edited, delete it and run the script again: the marked block, the skill, or the whole `.agents/templates/` folder, which is treated as one piece. For the same reason, a skill you delete comes back the next time you run it.

There is also an [offline installation](docs/OFFLINE_GUIDE.md).

### Uninstall

Delete the marked block from `AGENTS.md`, the files listed in "What it installs" that you do not want, and the pointer files. Move your plans out of `.agents/plans/` first if you want to keep them. For sidecar mode, see the [offline guide](docs/OFFLINE_GUIDE.md#uninstall).

## Checks

```bash
python3 scripts/check-harness.py /path/to/your-project   # skills, line endings, roadmap
python3 scripts/check-roadmap.py path/to/ROADMAP.md      # roadmap format only
python3 -m unittest discover -s tests                    # this repository's own tests
```

## Contributing

Issues and pull requests are welcome. The maintainer reviews and applies accepted changes, so your pull request may appear as closed instead of merged. To report a security problem, use *Security → Report a vulnerability* instead of a public issue.

## Credits

The main ideas come from people who shared them first. The wording and the code were written for this project, with the help of AI agents.

- [HumanLayer](https://github.com/humanlayer/humanlayer): the research, plan, implement workflow.
- [Codely](https://github.com/CodelyTV/agent-harness): plans that start with the public contracts, research with subagents, turning conventions into deterministic checks with a baseline, and grouping skills in `skills.sh.json`.
- [Matt Pocock](https://github.com/mattpocock/skills): reviewing a diff separately against the standards and the spec.

## Licence

[MIT](LICENSE)
