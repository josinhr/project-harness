#!/usr/bin/env python3
"""Check that a ROADMAP.md follows the checklist format of ROADMAP_TEMPLATE.md.

A file without blocks or tasks that leads to another file or address is also valid: it says
that the roadmap lives there. It needs a link, an address or a path in backticks.

Python 3.11+ standard library only. Works on Linux, macOS and Windows.

Usage:
  python3 scripts/check-roadmap.py [path/to/ROADMAP.md] [--if-present]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

CONVENTION = "ROADMAP_TEMPLATE.md"
TASK_RE = re.compile(r"^- \[(x| )\] \S+")
# A Markdown link, an address, or a path in backticks
PLACE_RE = re.compile(r"\]\([^)\s]+\)|https?://\S+|`[^`\s]*/[^`\s]*`")
CANDIDATE_PATHS = ("docs/ROADMAP.md", "ROADMAP.md")


def visible(text: str) -> str:
    """Write control and invisible characters as escapes: text of the repository could fake the output."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in text)


def find_roadmap(repo_root: Path) -> Path | None:
    for rel in CANDIDATE_PATHS:
        candidate = repo_root / rel
        if candidate.is_file():
            return candidate
    return None


def find_pointer(lines: list[str]) -> str | None:
    """The place where the roadmap lives, if the file has no blocks or tasks and names one."""
    if any(re.match(r"\s*(##|[-*+] \[)", line) for line in lines):
        return None
    return next((match.group(0) for line in lines if (match := PLACE_RE.search(line))), None)


def pointer_note(path: Path) -> str | None:
    place = find_pointer(path.read_text(encoding="utf-8").splitlines())
    return f"{path.as_posix()} has no tasks and points to another place: {place.strip('[]()`')}" if place else None


def validate_roadmap(path: Path) -> list[str]:
    errors: list[str] = []
    display = path.as_posix()
    lines = path.read_text(encoding="utf-8").splitlines()

    if not lines or not lines[0].startswith("# Roadmap"):
        errors.append(
            f"{display}: line 1 must be '# Roadmap — <name>'. "
            f"What to do: start the file with '# Roadmap — <project>'. Convention: {CONVENTION}"
        )

    if find_pointer(lines):
        return errors

    blocks = 0
    tasks = 0
    in_block = False
    for idx, line in enumerate(lines, start=1):
        if line.startswith("## "):
            blocks += 1
            in_block = True
        elif line.startswith("- ["):
            if not in_block:
                errors.append(
                    f"{display}:{idx}: task outside a '##' block. "
                    f"What to do: move it under a '## Block' heading. Convention: {CONVENTION}"
                )
            if not TASK_RE.match(line):
                errors.append(
                    f"{display}:{idx}: invalid checklist syntax ({line!r}). "
                    f"What to do: use '- [x] text' or '- [ ] text'. Convention: {CONVENTION}"
                )
            else:
                tasks += 1

    if blocks == 0:
        errors.append(
            f"{display}: no '##' block found. "
            f"What to do: add at least one, such as '## Block 1'. Convention: {CONVENTION}"
        )
    if tasks == 0:
        errors.append(
            f"{display}: no '- [x]' or '- [ ]' task found. "
            f"What to do: add at least one verifiable task. Convention: {CONVENTION}"
        )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the format of a ROADMAP.md")
    parser.add_argument("path", nargs="?", type=Path, help="Path to the file (default: look in the usual places)")
    parser.add_argument(
        "--if-present",
        action="store_true",
        help="Exit with 0 if there is no ROADMAP.md",
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # consoles that are not UTF-8

    if args.path is not None:
        target = args.path
        if not target.is_file():
            if args.if_present:
                print(f"[SKIP] {target.as_posix()} not found (--if-present)")
                return 0
            print(f"[FAIL] File not found: {target.as_posix()}", file=sys.stderr)
            return 1
    else:
        target = find_roadmap(Path.cwd())
        if target is None:
            if args.if_present:
                print("[SKIP] No ROADMAP.md found (--if-present)")
                return 0
            print(
                f"[FAIL] docs/ROADMAP.md and ROADMAP.md not found. "
                f"What to do: create one from {CONVENTION}",
                file=sys.stderr,
            )
            return 1

    errors = validate_roadmap(target)
    if errors:
        for err in errors:
            print(f"[FAIL] {visible(err)}", file=sys.stderr)
        return 1

    print(f"[OK] {visible(pointer_note(target) or f'{target.as_posix()} follows the ROADMAP.md format')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
