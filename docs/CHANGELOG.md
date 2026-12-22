# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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
