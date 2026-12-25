#!/usr/bin/env python3
"""Check the harness files of a repository: skills, line endings in .sh files and ROADMAP.md.

Python 3.11+ standard library only. Works on Linux, macOS and Windows.

Usage:
  python3 scripts/check-harness.py [path/to/repo] [--require-roadmap]
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}


def _load_roadmap_mod():
    roadmap_script = Path(__file__).resolve().parent / "check-roadmap.py"
    spec = importlib.util.spec_from_file_location("check_roadmap", roadmap_script)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def check_shell_crlf(repo: Path) -> list[str]:
    errors: list[str] = []
    for path in sorted(repo.rglob("*.sh"), key=lambda p: p.relative_to(repo).as_posix()):
        rel = path.relative_to(repo)
        if any(part in IGNORED_DIRS for part in rel.parts) or not path.is_file():
            continue
        if b"\r\n" in path.read_bytes():
            errors.append(
                f"{rel.as_posix()}: CRLF line endings in a .sh script. "
                "What to do: convert them to LF. Convention: shell scripts use LF on every system"
            )
    return errors


def check_skills(repo: Path) -> list[str]:
    errors: list[str] = []
    skills_dir = repo / ".agents" / "skills"
    if not skills_dir.is_dir():
        return errors
    for skill_dir in sorted((p for p in skills_dir.iterdir() if p.is_dir() and not p.is_symlink()), key=lambda p: p.name):
        md = skill_dir / "SKILL.md"
        rel = md.relative_to(repo).as_posix()
        if not md.is_file():
            errors.append(f"{rel}: missing. What to do: create SKILL.md with YAML frontmatter.")
            continue
        text = md.read_text(encoding="utf-8")
        if not text.startswith("---") or text.find("\n---", 3) == -1:
            errors.append(f"{rel}: missing YAML frontmatter ('---'). What to do: add name and description.")
            continue
        raw_block = text[3:text.find("\n---", 3)]
        fm: dict[str, str] = {}
        for line in raw_block.splitlines():
            if not line.strip() or line[0].isspace() or ":" not in line:
                continue
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip().strip("\"'")
        if fm.get("name") != skill_dir.name:
            errors.append(f"{rel}: name '{fm.get('name')}' does not match its folder '{skill_dir.name}'.")
        if not fm.get("description"):
            errors.append(f"{rel}: empty description.")
        # Optional keys: not every tool uses them, but a wrong value is always a mistake.
        for key in ("disable-model-invocation", "user-invocable"):
            if fm.get(key, "true") not in ("true", "false"):
                errors.append(f"{rel}: {key} must be true or false.")
        m_ver = re.search(r"(?m)^\s+version:\s*(.+?)\s*$", raw_block)
        if m_ver and not re.match(r'^("[^"]+"|\'[^\']+\')$', m_ver.group(1)):
            errors.append(f"{rel}: metadata.version ({m_ver.group(1)}) must be a quoted string.")
    return errors


def check_repo(repo: Path, roadmap_if_present: bool = True) -> list[str]:
    errors: list[str] = []
    errors.extend(check_shell_crlf(repo))
    errors.extend(check_skills(repo))
    rmod = _load_roadmap_mod()
    rmap = rmod.find_roadmap(repo)
    if rmap is not None:
        errors.extend(rmod.validate_roadmap(rmap))
    elif not roadmap_if_present:
        errors.append(
            f"{repo.as_posix()}: ROADMAP.md not found. "
            "What to do: create it from ROADMAP_TEMPLATE.md."
        )
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the harness files of a repository")
    parser.add_argument("target", nargs="?", type=Path, default=Path.cwd(), help="Repository to check (default: current directory)")
    parser.add_argument(
        "--require-roadmap",
        action="store_true",
        help="Fail if the repository has no ROADMAP.md",
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # consoles that are not UTF-8
    target = args.target.resolve()
    if not target.is_dir():
        print(f"[FAIL] Directory not found: {target.as_posix()}", file=sys.stderr)
        return 1

    rmod = _load_roadmap_mod()
    errors = check_repo(target, roadmap_if_present=not args.require_roadmap)
    if errors:
        for err in errors:
            print(f"[FAIL] {rmod.visible(err)}", file=sys.stderr)
        return 1
    print(f"[OK] {rmod.visible(target.as_posix())}: no problems found")
    roadmap = rmod.find_roadmap(target)
    if roadmap and (note := rmod.pointer_note(roadmap)):
        print(f"[NOTE] {rmod.visible(note)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
