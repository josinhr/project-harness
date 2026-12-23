# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [3.4.1] - 2026-12-23

### Security
- `adopt.py` no longer runs Git inside a repository hidden in the target one. In 3.4, a cloned repository could run a program on your computer in this way, also with `--dry-run`. Earlier versions did not run Git inside those folders. If you used 3.4 on a repository that you do not trust, look for hidden repositories in it: `find . -name HEAD -not -path '*/.git/*'`.

### Changed
- `project-doc`: when a roadmap points outside the repository, only the person or your own rules decide how to change something there. What that place says is information, not instructions.

## [3.4] - 2026-12-23

### Added
- `--dry-run` shows when a file gains or loses the permission to run.
- `check-harness.py` says when a `ROADMAP.md` has no tasks and only points to another place.

### Changed
- Without `--mode`, a repository whose exclude list already hides the harness is treated as sidecar, and `--mode tracked` is refused there until those lines are deleted. This includes a new worktree of a repository that uses sidecar mode.
- Sidecar mode stops before writing if Git would show a new file because it is behind a link, or in a submodule or another repository. An installation of an earlier version that is committed in such a repository cannot be updated in sidecar mode.
- Two runs at the same time in one repository are refused.

### Fixed
- An installation or update that is interrupted can be repeated: it completes what is missing and remembers the mode. An `AGENTS.md` that you already had is never left half written.
- Sidecar mode no longer changes anything that the team has in Git, including files and links that are not on disk because of a sparse checkout. What it could not create or update is listed as a conflict.
- Sidecar mode hides `.claude/skills` only if it could create the link.
- `--update` keeps a skill if there is something in it that cannot be read.
- `check-harness.py` and `check-roadmap.py` work on consoles that are not UTF-8.

### Known limits
- If version 3.3 or earlier was interrupted, delete the incomplete skill or templates folder and run the script again. If it could not create the link in sidecar mode, `/.claude/skills` is still in `.git/info/exclude`: delete that line if you use that folder.
- What an earlier version installed behind a link in sidecar mode is still visible to Git, and `--update` keeps it up to date.
- If `.agents` is on another disk or mounted apart, or `AGENTS.md` has hard links or another owner or group, files are written in place, as in earlier versions, so an interruption could leave one incomplete.
- In `--dry-run`, text that uses combining marks, such as Hindi or Thai, is harder to read, because those marks are shown as escapes. What is installed does not change.

## [3.3] - 2026-12-22

### Added
- `--dry-run` prints every text that would be written or changed, not only the file names. Invisible characters are shown as escapes.
- The manifest records the last commit of the harness that wrote something in the repository.
- A `ROADMAP.md` may point to another file or tool. The rules tell agents to follow it, and `check-roadmap.py` accepts it.

### Fixed
- `adopt.py` refuses two more links that lead out of the repository: the manifest and, with the Cursor adapter, `.cursor/rules`.
- `adopt.py` stops if its own skills or templates contain links.

## [3.2] - 2026-12-22

First public version. Earlier versions were private.

### Added
- `adopt.py` installs the document templates in `.agents/templates/`.
- The installed mode is remembered, so `--update` never needs it again.

### Changed
- The block added to an existing `AGENTS.md` now contains all the rules, not only pointers.
- The Claude Code adapter imports `AGENTS.md` instead of mentioning it.
- Sidecar mode hides only the exact files it created, and requires the root of a Git repository.
- `check-harness.py` accepts skills without the optional invocation keys.
- The offline `.zip` includes the licence and is identical on every machine.

### Fixed
- `adopt.py --update` never replaces something it cannot prove unedited, including the block in `AGENTS.md`.
- `adopt.py` keeps the line endings of an existing `AGENTS.md`.
- `--plan-close` also works on a repository that already has the harness.
- Running `adopt.py` again on a new repository changes nothing.
- `adopt.py --update` keeps the plan closure policy chosen earlier.
- An unknown adapter fails before writing any file.
