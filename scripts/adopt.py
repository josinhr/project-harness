#!/usr/bin/env python3
"""Add project-harness to a repository, new or existing, without overwriting its rules.

Python 3.11+ standard library only. Running it again changes nothing. Files that already
exist are kept, and --update only replaces what it can prove that nobody has edited.

Usage:
  python3 scripts/adopt.py /path/to/repo [--mode tracked|sidecar]
      [--adapters claude,cursor,copilot,opencode] [--update]
      [--plan-close archive|status-in-place] [--dry-run]
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

HARNESS_VERSION = "3.3"
HARNESS_ROOT = Path(__file__).resolve().parent.parent
SKILLS_SRC = HARNESS_ROOT / ".agents" / "skills"
TEMPLATES_SRC = HARNESS_ROOT / "templates"
SKILLS_REL = ".agents/skills"
TEMPLATES_REL = ".agents/templates"
PLANS_REL = ".agents/plans"
MANIFEST_REL = ".agents/.harness-managed.json"
CLAUDE_SKILLS_REL = ".claude/skills"
ADAPTERS = ("claude", "cursor", "copilot", "opencode")
MODES = ("tracked", "sidecar")
PLAN_CLOSE = ("archive", "status-in-place")
MARKER_START = "<!-- project-harness:start -->"
MARKER_END = "<!-- project-harness:end -->"
BLOCK_RE = re.compile(re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END), re.DOTALL)
POLICY_RE = re.compile(r"(\*\*Plan closure policy:\*\* )`([^`\n]*)`")
CACHE_PARTS = {"__pycache__", ".pytest_cache", ".DS_Store"}
CACHE_SUFFIXES = {".pyc", ".pyo"}
BLANK_CHARS = set("\u115f\u1160\u2800\u3164\uffa0")  # Python calls them printable, but nothing is drawn
KEPT = "edited locally or not installed by this script; kept"


# --- Text and hashes -------------------------------------------------------


def read_text(path: Path) -> str:
    """Read without translating line endings, so that they can be written back as they were."""
    return path.read_bytes().decode("utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def to_lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def hash_text(text: str) -> str:
    return hashlib.sha256(to_lf(text).encode("utf-8")).hexdigest()


def hash_directory(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*"), key=lambda p: p.relative_to(directory).as_posix()):
        rel = path.relative_to(directory)
        if path.is_symlink():
            digest.update(f"{rel.as_posix()} -> {path.readlink()}".encode("utf-8", "surrogateescape") + b"\x00")
            continue
        if not path.is_file() or CACHE_PARTS & set(rel.parts) or path.suffix in CACHE_SUFFIXES:
            continue
        digest.update(rel.as_posix().encode("utf-8") + b"\x00")
        # Git may check files out with CRLF on Windows: that is not an edit.
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\x00")
    return digest.hexdigest()


def copy_directory(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*CACHE_PARTS, "*.pyc", "*.pyo"))


def visible(line: str) -> str:
    """Write invisible, combining and control characters as escapes: they could hide text or fake the output."""

    def drawn(c: str) -> bool:
        return c == "\t" or (c.isprintable() and c not in BLANK_CHARS and not unicodedata.category(c).startswith("M"))

    return "".join(c if drawn(c) else c.encode("unicode_escape", "backslashreplace").decode("ascii") for c in line)


def file_diff(rel: str, before: bytes | None, after: bytes | None) -> str:
    """What changes in a file (None: it does not exist). Never empty when something changes."""
    old, new = ((data or b"").replace(b"\r\n", b"\n") for data in (before, after))
    if old == new and (before is None) == (after is None):
        return ""
    title = f"--- now/{visible(rel)}\n+++ new/{visible(rel)}"
    try:
        # Only "\n" separates lines here; other separators are shown as escapes.
        lines = [text.decode("utf-8").split("\n") if text else [] for text in (old, new)]
    except UnicodeDecodeError:
        return f"{title}\n(not text: {len(old)} -> {len(new)} bytes, new sha256 {hashlib.sha256(new).hexdigest()})"
    body = [visible(line) for line in list(difflib.unified_diff(*lines, lineterm=""))[2:]]
    return "\n".join([title, *(body or ["(empty file)"])])


def directory_diff(rel: str, before: Path, after: Path) -> list[str]:
    def files(directory: Path) -> dict[str, bytes]:
        found = ((p.relative_to(directory), p) for p in directory.rglob("*") if p.is_file())
        return {
            name.as_posix(): p.read_bytes()
            for name, p in found
            if not CACHE_PARTS & set(name.parts) and name.suffix not in CACHE_SUFFIXES
        }

    old, new = files(before) if before.is_dir() else {}, files(after)
    diffs = (file_diff(f"{rel}/{name}", old.get(name), new.get(name)) for name in sorted(old.keys() | new.keys()))
    return [d for d in diffs if d]


def build_agents_block(plan_close: str = "archive") -> str:
    """The rules, taken from the marked part of this repository's own AGENTS.md."""
    match = BLOCK_RE.search(to_lf(read_text(HARNESS_ROOT / "AGENTS.md")))
    if match is None:
        raise ValueError("The harness AGENTS.md has no project-harness block")
    return set_policy(match.group(0), plan_close)


def get_policy(block: str) -> str | None:
    match = POLICY_RE.search(block)
    return match.group(2) if match else None


def hash_block(block: str) -> str:
    """The closure policy is an option, so choosing another one does not count as an edit."""
    return hash_text(set_policy(block, "archive"))


def set_policy(block: str, plan_close: str) -> str:
    return POLICY_RE.sub(lambda m: f"{m.group(1)}`{plan_close}`", block, count=1)


# --- Git -------------------------------------------------------------------


def git(repo: Path, *args: str) -> str | None:
    """Output of a git command, or None if it fails or git is not installed."""
    try:
        res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    except OSError:
        return None
    return res.stdout.decode("utf-8", "surrogateescape").strip() if res.returncode == 0 else None


def is_git_root(repo: Path) -> bool:
    top = git(repo, "rev-parse", "--show-toplevel")
    return bool(top) and os.path.samefile(top, repo)


def is_git_tracked(repo: Path, rel: str) -> bool:
    return git(repo, "ls-files", "--error-unmatch", "--", rel) is not None


def source_commit() -> str | None:
    """Commit of this copy of the harness ("-dirty" if it has local changes), or None without Git."""
    commit = git(HARNESS_ROOT, "rev-parse", "--verify", "HEAD") if is_git_root(HARNESS_ROOT) else None
    return f"{commit}-dirty" if commit and git(HARNESS_ROOT, "status", "--porcelain") else commit


def exclude_file(repo: Path) -> Path:
    raw = git(repo, "rev-parse", "--git-path", "info/exclude")
    if not raw:
        raise ValueError(f"Cannot find .git/info/exclude in {repo}")
    return repo / raw  # an absolute path replaces repo


def add_git_excludes(repo: Path, entries: list[str], dry_run: bool) -> list[str]:
    path = exclude_file(repo)
    current = path.read_bytes() if path.is_file() else b""
    existing = set(current.splitlines())
    added = [e for e in dict.fromkeys(entries) if e.encode("utf-8") not in existing]
    if added and not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        sep = b"" if not current or current.endswith(b"\n") else b"\n"
        path.write_bytes(current + sep + "".join(f"{e}\n" for e in added).encode("utf-8"))
    return added


# --- Checks before writing -------------------------------------------------


def read_manifest(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        data = None
    valid = isinstance(data, dict) and all(isinstance(data.get(k, {}), dict) for k in ("skills", "templates"))
    if not valid or not all(isinstance(v, dict) for v in data.get("skills", {}).values()):
        raise ValueError(f"{path} is damaged. Restore it before running this again.")
    return data


def check_paths(repo: Path, adapters: list[str]) -> None:
    """Refuse to write through links that lead out of the repository."""
    folders = (".agents", SKILLS_REL, TEMPLATES_REL, PLANS_REL)
    parents = [".claude"]
    parents += [".cursor", ".cursor/rules"] if "cursor" in adapters else []
    parents += [".github"] if "copilot" in adapters else []
    for rel in (*folders, *parents, MANIFEST_REL, "AGENTS.md", "AGENTS.local.md"):
        path = repo / rel
        if not path.resolve().is_relative_to(repo.resolve()):
            raise ValueError(f"{rel} points outside the repository")
        if rel in folders and path.exists() and not path.is_dir():
            raise ValueError(f"{rel} exists and is not a directory")


# --- Installation ----------------------------------------------------------


def adapter_content(adapter: str, using_local_agents: bool, sidecar: bool = False) -> tuple[str, str]:
    docs = "`AGENTS.md` and `AGENTS.local.md`" if using_local_agents else "`AGENTS.md`"
    if adapter == "claude":
        # Claude Code does not read AGENTS.md when any CLAUDE file exists, so import it.
        imports = ["@AGENTS.md"] + (["@AGENTS.local.md"] if using_local_agents else [])
        name = "CLAUDE.local.md" if sidecar else "CLAUDE.md"
        return name, "".join(f"{line}\n" for line in imports)
    if adapter == "copilot":
        return ".github/copilot-instructions.md", f"Follow the rules in {docs}.\n"
    if adapter == "cursor":
        return (
            ".cursor/rules/project-harness.mdc",
            f"---\ndescription: Project rules\nalwaysApply: true\n---\n\nFollow the rules in {docs}.\n",
        )
    if adapter == "opencode":
        name = "AGENTS.local.md" if using_local_agents else "AGENTS.md"
        return "opencode.json", json.dumps({"instructions": [name]}, indent=2) + "\n"
    raise ValueError(f"Unknown adapter: {adapter!r} (choose from {', '.join(ADAPTERS)})")


def link_claude_skills(repo: Path, dry_run: bool) -> tuple[str, str]:
    """Link .claude/skills -> ../.agents/skills, where Claude Code looks for project skills."""
    link = repo / CLAUDE_SKILLS_REL
    target = Path("..") / ".agents" / "skills"
    if link.is_symlink() and link.readlink() == target:
        return "skipped", f"{CLAUDE_SKILLS_REL} (already linked)"
    if link.is_symlink() or link.exists():
        return "skipped", f"{CLAUDE_SKILLS_REL} (already exists; kept. Claude Code only sees the skills in it)"
    if not dry_run:
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            # For example, Windows without Developer Mode.
            return "skipped", f"{CLAUDE_SKILLS_REL} (cannot create the link: {exc.strerror})"
    return "created", CLAUDE_SKILLS_REL


def adopt_repo(
    target_repo: Path,
    mode: str | None = None,
    adapters: list[str] | None = None,
    dry_run: bool = False,
    update: bool = False,
    plan_close: str | None = None,
) -> dict[str, list[str]]:
    # Everything that can be checked is checked here, before writing.
    if not target_repo.is_dir():
        raise FileNotFoundError(f"Directory not found: {target_repo}")
    for adapter in adapters or []:
        adapter_content(adapter, False)
    if mode not in (None, *MODES):
        raise ValueError(f"Invalid mode: {mode!r}")
    if plan_close not in (None, *PLAN_CLOSE):
        raise ValueError(f"Invalid plan_close policy: {plan_close!r}")
    check_paths(target_repo, adapters or [])
    for source in (HARNESS_ROOT / "AGENTS.md", SKILLS_SRC.parent, SKILLS_SRC, TEMPLATES_SRC):
        if link := next((p for p in (source, *source.rglob("*")) if p.is_symlink()), None):
            raise ValueError(f"{link} is a link. This copy of the harness has been altered")

    manifest_path = target_repo / MANIFEST_REL
    installed = manifest_path.is_file()
    old = read_manifest(manifest_path)
    old_mode = old.get("mode") if installed else None
    if installed and old_mode not in MODES:
        # Installed by a version that did not record the mode.
        ignored = git(target_repo, "check-ignore", "--", MANIFEST_REL) is not None
        old_mode = "sidecar" if ignored else "tracked"
    mode = mode or old_mode or "tracked"
    if old_mode and mode != old_mode:
        raise ValueError(f"Already installed in {old_mode} mode. Uninstall it before changing the mode.")
    if mode == "sidecar" and not is_git_root(target_repo):
        raise ValueError("Sidecar mode needs the root folder of a Git repository")

    if not dry_run:
        # Rehearse without writing: it finds unreadable files and wrong paths, and it tells
        # which paths to hide. Hiding them first means that a failure never leaves them visible.
        plan = adopt_repo(target_repo, mode, adapters, True, update, plan_close)
        if mode == "sidecar":
            add_git_excludes(target_repo, plan["excluded"], False)

    actions: dict[str, list[str]] = {
        "created": [],
        "updated": [],
        "skipped": [],
        "conflicts": [],
        "excluded": [],
        "diff": [],
    }
    created_paths: list[str] = []
    block = build_agents_block(plan_close or "archive")

    # 1. Rules: AGENTS.md, or AGENTS.local.md in sidecar mode when the repo has its own AGENTS.md
    agents = target_repo / "AGENTS.md"
    using_local_agents = (
        mode == "sidecar"
        and agents.is_file()
        and (MARKER_START not in read_text(agents) or is_git_tracked(target_repo, "AGENTS.md"))
    )
    rules_rel = "AGENTS.local.md" if using_local_agents else "AGENTS.md"
    rules = target_repo / rules_rel
    if mode == "sidecar" and is_git_tracked(target_repo, rules_rel):
        raise ValueError(f"{rules_rel} is in Git, so sidecar mode cannot use it")
    block_sha = old.get("block_sha256")

    if not rules.exists():
        if using_local_agents:
            text = "# Local rules\n\n" + block + "\n"
        else:
            source = to_lf(read_text(HARNESS_ROOT / "AGENTS.md"))
            text = BLOCK_RE.sub(lambda _: block, source, count=1)
        actions["diff"].append(file_diff(rules_rel, None, text.encode("utf-8")))
        if not dry_run:
            write_text(rules, text)
        actions["created"].append(rules_rel)
        created_paths.append(rules_rel)
        block_sha = hash_block(block)
    else:
        content = read_text(rules)
        newline = "\r\n" if "\r\n" in content else "\n"
        match = BLOCK_RE.search(content)
        if match is None:
            sep = "" if not content or content.endswith("\n") else newline
            new_content = content + sep + newline + (block + "\n").replace("\n", newline)
            actions["updated"].append(f"{rules_rel} (project-harness block added at the end)")
            block_sha = hash_block(block)
        else:
            current = to_lf(match.group(0))
            policy = plan_close or get_policy(current)
            if policy:
                block = set_policy(block, policy)
            pristine = hash_block(current) == block_sha
            new_block = block if update and pristine else current
            if plan_close:
                new_block = set_policy(new_block, plan_close)
                if get_policy(new_block) is None:
                    actions["conflicts"].append(f"{rules_rel} (no closure policy line; --plan-close not applied)")
            new_content = content
            if new_block != current:
                new_content = content[: match.start()] + new_block.replace("\n", newline) + content[match.end() :]
                actions["updated"].append(f"{rules_rel} (project-harness block updated)")
            if pristine or new_block == block:
                block_sha = hash_block(new_block)
            if new_block == block:
                if new_block == current:
                    actions["skipped"].append(f"{rules_rel} (up to date)")
            elif update:
                actions["conflicts"].append(f"{rules_rel} (block {KEPT})")
            elif new_block == current:
                actions["skipped"].append(f"{rules_rel} (block already present)")
        if new_content != content:
            actions["diff"].append(file_diff(rules_rel, content.encode("utf-8"), new_content.encode("utf-8")))
            if not dry_run:
                write_text(rules, new_content)

    # 2. Skills and templates, recorded by SHA-256
    skills = {k: v for k, v in (old.get("skills") or {}).items()}
    templates = old.get("templates") or {}
    managed = [(p, f"{SKILLS_REL}/{p.name}") for p in sorted(SKILLS_SRC.iterdir()) if p.is_dir()]
    managed.append((TEMPLATES_SRC, TEMPLATES_REL))

    for src, rel in managed:
        dst = target_repo / rel
        src_sha = hash_directory(src)
        known_sha = (templates if rel == TEMPLATES_REL else skills.get(src.name, {})).get("sha256")
        if dst.is_symlink() or (dst.exists() and not dst.is_dir()):
            actions["skipped"].append(f"{rel} (already exists; kept)")
            continue
        if not dst.exists():
            actions["diff"] += directory_diff(rel, dst, src)
            if not dry_run:
                copy_directory(src, dst)
            actions["created"].append(rel)
            created_paths.append(rel + "/")
            known_sha = src_sha
        else:
            current_sha = hash_directory(dst)
            if current_sha == src_sha:
                actions["skipped"].append(f"{rel} (up to date)")
                known_sha = src_sha
            elif not update:
                actions["skipped"].append(f"{rel} (already exists)")
            elif current_sha == known_sha:
                actions["diff"] += directory_diff(rel, dst, src)
                if not dry_run:
                    shutil.rmtree(dst)
                    copy_directory(src, dst)
                actions["updated"].append(rel)
                known_sha = src_sha
            else:
                actions["conflicts"].append(f"{rel} ({KEPT})")
        if known_sha:
            if rel == TEMPLATES_REL:
                templates = {"sha256": known_sha}
            else:
                skills[src.name] = {"sha256": known_sha}

    key, item = link_claude_skills(target_repo, dry_run)
    actions[key].append(item)
    if key == "created":
        created_paths.append(CLAUDE_SKILLS_REL)

    # 3. Folder for plans
    plans = target_repo / PLANS_REL
    if not plans.exists():
        created_paths.append(PLANS_REL + "/")
    if not (plans / "archive").exists():
        if not dry_run:
            (plans / "archive").mkdir(parents=True)
        actions["created"].append(f"{PLANS_REL}/archive")

    # 4. Pointer files for each tool
    for adapter in adapters or []:
        rel, body = adapter_content(adapter, using_local_agents, mode == "sidecar")
        dst = target_repo / rel
        if dst.is_symlink() or dst.exists():
            same = dst.is_file() and dst.read_bytes().replace(b"\r\n", b"\n") == body.encode("utf-8")
            note = "already set" if same else f"kept. Check that it leads to {rules_rel}"
            actions["skipped"].append(f"{rel} (already exists; {note})")
            continue
        if dst.parent != target_repo and any(p.exists() and not p.is_dir() for p in dst.parents):
            raise ValueError(f"Cannot create {rel}: part of its path is a file")
        actions["diff"].append(file_diff(rel, None, body.encode("utf-8")))
        if not dry_run:
            write_text(dst, body)
        actions["created"].append(rel)
        created_paths.append(rel)

    # 5. Manifest. The commit is the last one that wrote something here.
    commit = old.get("source_commit")
    if actions["diff"] or (update and old.get("harness_version") != HARNESS_VERSION):
        commit = source_commit()
    manifest = {
        "harness_version": HARNESS_VERSION if update or not installed else old.get("harness_version"),
        **({"source_commit": commit} if commit else {}),
        "mode": mode,
        "block_sha256": block_sha,
        "skills": dict(sorted(skills.items())),
        "templates": templates,
    }
    if manifest != old:
        if not dry_run:
            write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")
        actions["updated" if installed else "created"].append(MANIFEST_REL)
    if not installed:
        created_paths.append(MANIFEST_REL)

    # 6. Sidecar mode: hide the exact paths created here ("/" ties them to the root)
    if mode == "sidecar" and dry_run:
        actions["excluded"] = add_git_excludes(target_repo, [f"/{p}" for p in created_paths], True)
    elif mode == "sidecar":
        actions["excluded"] = plan["excluded"]
        for path in created_paths:
            # A .gitignore with "!" rules wins over .git/info/exclude.
            if git(target_repo, "status", "--porcelain", "-uall", "--", path):
                actions["conflicts"].append(f"{path} (still visible to Git: a .gitignore rule shows it)")

    return actions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Add project-harness to a repository")
    parser.add_argument("target", type=Path, help="Path to the target repository")
    parser.add_argument(
        "--mode",
        choices=MODES,
        help="tracked: files to commit; sidecar: hidden from git status (default: the mode already used, else tracked)",
    )
    parser.add_argument("--adapters", default="", help="Comma-separated list: " + ",".join(ADAPTERS))
    parser.add_argument(
        "--plan-close",
        choices=PLAN_CLOSE,
        help="What to do with finished plans (default: the policy already set, else archive)",
    )
    parser.add_argument("--update", action="store_true", help="Bring new versions of whatever has no local edits")
    parser.add_argument("--dry-run", action="store_true", help="Show what would change, with the text, without writing")
    args = parser.parse_args(argv)

    try:
        actions = adopt_repo(
            args.target.resolve(),
            mode=args.mode,
            adapters=[a.strip() for a in args.adapters.split(",") if a.strip()],
            dry_run=args.dry_run,
            update=args.update,
            plan_close=args.plan_close,
        )
    except (OSError, ValueError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # consoles that are not UTF-8
    prefix = "[DRY-RUN] " if args.dry_run else ""
    diffs = actions.pop("diff")
    for key, items in actions.items():
        for item in items:
            print(f"{prefix}[{key.upper()}] {visible(item)}")
    if args.dry_run and diffs:
        print("\nYour agents will follow this text. Read it before you install it:\n")
        print("\n\n".join(diffs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
