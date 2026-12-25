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
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

HARNESS_VERSION = "3.4.2"
HARNESS_ROOT = Path(__file__).resolve().parent.parent
SKILLS_SRC = HARNESS_ROOT / ".agents" / "skills"
TEMPLATES_SRC = HARNESS_ROOT / "templates"
SKILLS_REL = ".agents/skills"
TEMPLATES_REL = ".agents/templates"
PLANS_REL = ".agents/plans"
MANIFEST_REL = ".agents/.harness-managed.json"
STAGING_REL = ".agents/.harness-tmp"
CLAUDE_SKILLS_REL = ".claude/skills"
ADAPTERS = ("claude", "cursor", "copilot", "opencode")
MODES = ("tracked", "sidecar")
PLAN_CLOSE = ("archive", "status-in-place")
MARKER_START = "<!-- project-harness:start -->"
MARKER_END = "<!-- project-harness:end -->"
BLOCK_RE = re.compile(re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END), re.DOTALL)
# Any other text there is an edit: it could be instructions for your agents.
POLICY_RE = re.compile(rf"(\*\*Plan closure policy:\*\* )`({'|'.join(PLAN_CLOSE)})`")
CACHE_PARTS = {"__pycache__", ".pytest_cache", ".DS_Store"}
CACHE_SUFFIXES = {".pyc", ".pyo"}
BLANK_CHARS = set("\u115f\u1160\u2800\u3164\uffa0")  # Python calls them printable, but nothing is drawn
KEPT = "edited locally or not installed by this script; kept"
IN_GIT = "in Git or in another repository, so sidecar mode does not change it"
# Git sets most of these for its hooks and aliases. They would make it look in another folder, or not find the repository.
GIT_CALLER = {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_CEILING_DIRECTORIES"}
# Never download what is missing: the config of a repository that came in a .zip can name the program that does it.
# Old versions of Git only know the first one, a list of protocols. It is random because the config can define any name.
GIT_OFFLINE = {"GIT_ALLOW_PROTOCOL": os.urandom(16).hex(), "GIT_NO_LAZY_FETCH": "1"}


# --- Text and hashes -------------------------------------------------------


def read_text(path: Path) -> str:
    """Read without translating line endings, so that they can be written back as they were."""
    return path.read_bytes().decode("utf-8")


def to_lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def hash_text(text: str) -> str:
    return hashlib.sha256(to_lf(text).encode("utf-8")).hexdigest()


def walk(directory: Path) -> list[Path]:
    """Everything in a folder. Unlike rglob, it fails if it cannot read something, instead of leaving it out."""

    def fail(error: OSError) -> None:
        raise error

    found = (Path(folder) / name for folder, *names in os.walk(directory, onerror=fail) for name in names[0] + names[1])
    return sorted(found, key=lambda p: p.relative_to(directory).as_posix())


def hash_directory(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in walk(directory):
        rel = path.relative_to(directory)
        kind = path.lstat().st_mode
        if stat.S_ISLNK(kind):
            digest.update(f"{rel.as_posix()} -> {path.readlink()}".encode("utf-8", "surrogateescape") + b"\x00")
            continue
        if stat.S_ISDIR(kind) or CACHE_PARTS & set(rel.parts) or path.suffix in CACHE_SUFFIXES:
            continue
        digest.update(rel.as_posix().encode("utf-8") + b"\x00")
        # Git may check files out with CRLF on Windows: that is not an edit.
        content = path.read_bytes().replace(b"\r\n", b"\n") if stat.S_ISREG(kind) else b"not a file"
        digest.update(content + b"\x00")
    return digest.hexdigest()


def hash_installed(directory: Path) -> str:
    """Never the hash of an unedited copy if there is something that cannot be read."""
    try:
        return hash_directory(directory)
    except OSError:
        return "unreadable"


def visible(line: str) -> str:
    """Write invisible, combining and control characters as escapes: they could hide text or fake the output."""

    def drawn(c: str) -> bool:
        return c == "\t" or (c.isprintable() and c not in BLANK_CHARS and not unicodedata.category(c).startswith("M"))

    return "".join(c if drawn(c) else c.encode("unicode_escape", "backslashreplace").decode("ascii") for c in line)


def file_diff(rel: str, before: bytes | None, after: bytes | None, mode: str = "") -> str:
    """What changes in a file (None: it does not exist). Never empty when something changes."""
    old, new = ((data or b"").replace(b"\r\n", b"\n") for data in (before, after))
    same_text = old == new and (before is None) == (after is None)
    if same_text and not mode:
        return ""
    title = f"--- now/{visible(rel)}\n+++ new/{visible(rel)}" + (f"\n{mode}" if mode else "")
    if same_text:
        return title
    try:
        # Only "\n" separates lines here; other separators are shown as escapes.
        lines = [text.decode("utf-8").split("\n") if text else [] for text in (old, new)]
    except UnicodeDecodeError:
        return f"{title}\n(not text: {len(old)} -> {len(new)} bytes, new sha256 {hashlib.sha256(new).hexdigest()})"
    body = [visible(line) for line in list(difflib.unified_diff(*lines, lineterm=""))[2:]]
    return "\n".join([title, *(body or ["(empty file)"])])


def mode_diff(before: Path | None, after: Path | None) -> str:
    """Whether a file gains or loses the permission to run, in the words of Git."""
    old, new = ((0o100755 if p.stat().st_mode & 0o111 else 0o100644) if p else None for p in (before, after))
    if old is None:
        return f"new file mode {new:o}" if new == 0o100755 else ""
    return f"old mode {old:o}\nnew mode {new:o}" if new and new != old else ""


def directory_diff(rel: str, before: Path, after: Path) -> list[str]:
    def files(directory: Path) -> dict[str, Path]:
        found = ((p.relative_to(directory), p) for p in directory.rglob("*") if p.is_file() and not p.is_symlink())
        return {
            name.as_posix(): p
            for name, p in found
            if not CACHE_PARTS & set(name.parts) and name.suffix not in CACHE_SUFFIXES
        }

    old, new = files(before) if before.is_dir() else {}, files(after)
    # Not what a link leads to: it could be a file from outside the repository.
    links = sorted(p for p in before.rglob("*") if p.is_symlink()) if before.is_dir() else []
    names = [(f"{rel}/{p.relative_to(before).as_posix()}", str(p.readlink())) for p in links]
    diffs = [f"--- now/{visible(name)}\n(a link to {visible(leads)}, which is deleted)" for name, leads in names]
    for name in sorted(old.keys() | new.keys()):
        pair = old.get(name), new.get(name)
        diffs.append(file_diff(f"{rel}/{name}", *(p and p.read_bytes() for p in pair), mode_diff(*pair)))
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


# For Git before 2.38, which does not know the first option, is_hidden_repo() does the same.
DISTRUST = ("-c", "safe.bareRepository=explicit", "-c", "core.fsmonitor=false")


def is_hidden_repo(folder: Path) -> bool:
    """A cloned folder can be a repository for Git without having .git, and its config can name a program to run."""
    for place in (folder.resolve(), *folder.resolve().parents):
        if (place / ".git").exists():
            return False
        if os.path.lexists(place / "HEAD"):
            return True
    return False


def git(repo: Path, *args: str) -> str | None:
    """Output of a git command, or None if it fails, git is not installed or the repository is not to be trusted."""
    if is_hidden_repo(repo):
        return None
    env = {name: value for name, value in os.environ.items() if name not in GIT_CALLER}
    env |= GIT_OFFLINE
    try:
        res = subprocess.run(["git", *DISTRUST, "-C", str(repo), *args], capture_output=True, check=False, env=env)
    except OSError:
        return None
    return res.stdout.decode("utf-8", "surrogateescape").strip() if res.returncode == 0 else None


def is_git_root(repo: Path) -> bool:
    top = git(repo, "rev-parse", "--show-toplevel")
    return bool(top) and os.path.samefile(top, repo)


def real_names(repo: Path, rel: str) -> set[Path]:
    """Part of a path can be a link, and then Git knows it by another name."""
    path = repo / rel
    return {path.parent.resolve() / path.name, path.resolve()}


def is_git_tracked(repo: Path, rel: str) -> bool:
    return any(git(repo, "ls-files", "--error-unmatch", "--", str(name)) is not None for name in real_names(repo, rel))


def is_in_other_repo(repo: Path, rel: str) -> bool:
    """In a repository inside this one. Git is never run there: it would obey the config of that repository."""
    root = repo.resolve()
    parents = {parent for name in real_names(repo, rel) for parent in name.parents}
    return any(os.path.lexists(p / ".git") for p in parents if p != root and p.is_relative_to(root))


def is_of_the_team(repo: Path, rel: str) -> bool:
    """Sidecar mode never changes it. What does not exist yet in another repository is refused by check_hideable()."""
    return is_git_tracked(repo, rel) or (os.path.lexists(repo / rel) and is_in_other_repo(repo, rel))


def check_hideable(repo: Path, paths: list[str]) -> None:
    """Git shows what is written in another repository, and behind a link unless something already ignores it."""
    root = repo.resolve()
    parents = {rel: [p.as_posix() for p in Path(rel).parents if p != Path(".")] for rel in paths}

    def is_entry(folder: str) -> bool:
        """A link or a submodule is one entry in Git, even if it is not on disk."""
        entries = (git(repo, "ls-files", "--stage", "--", folder) or "").splitlines()
        return any(line.endswith(f"\t{folder}") for line in entries)

    entries = {folder for folder in set().union(*parents.values()) if is_entry(folder)}
    for rel in paths:
        real = (repo / rel).resolve()
        direct = real == root / rel and not entries & set(parents[rel])
        ignored = direct or git(repo, "check-ignore", "--", str(real)) is not None
        if is_in_other_repo(repo, rel) or not ignored:
            raise ValueError(f"{rel} is behind a link or in another repository, so sidecar mode cannot hide it")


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
        with path.open("ab") as file:  # only add: a cut must not lose the lines of other tools
            file.write(sep + "".join(f"{e}\n" for e in added).encode("utf-8"))
    return added


def is_sidecar_hidden(repo: Path) -> bool:
    """Sidecar mode hides its manifest before writing anything, so this line tells the mode of a run that was cut."""
    return is_git_root(repo) and not add_git_excludes(repo, [f"/{MANIFEST_REL}"], True)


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
    for rel in (*folders, *parents, MANIFEST_REL, STAGING_REL, "AGENTS.md", "AGENTS.local.md"):
        path, root = repo / rel, repo.resolve()
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"{rel} points outside the repository")
        if ".git" in (part.casefold() for part in path.resolve().relative_to(root).parts):
            raise ValueError(f"{rel} points to the folder of Git")
        if rel in folders and path.exists() and not path.is_dir():
            raise ValueError(f"{rel} exists and is not a directory")
    staging = repo / STAGING_REL
    strange = staging.is_symlink() or (staging.exists() and not {p.name for p in staging.iterdir()} <= {"new", "old"})
    if strange or is_git_tracked(repo, STAGING_REL):
        raise ValueError(f"{STAGING_REL} was not created by this script. Move it before running this again")


# --- Writing ---------------------------------------------------------------


@contextmanager
def only_run(repo: Path) -> Iterator[None]:
    """Two runs at once would mix their files. The system frees the lock even if the program is killed."""
    busy = ValueError(f"Another run is working in {repo}. Wait until it ends")
    if os.name == "nt":
        import msvcrt

        name = hashlib.sha256(str(repo).encode("utf-8", "surrogatepass")).hexdigest()[:16]
        with open(Path(tempfile.gettempdir()) / f"project-harness-{name}.lock", "ab") as file:
            file.seek(0)
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise busy from None
            try:
                yield
            finally:
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    folder = os.open(repo, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(folder)
        raise busy from None
    except OSError:
        pass  # some network disks have no locks
    try:
        yield
    finally:
        os.close(folder)


def clear_staging(repo: Path) -> None:
    staging = repo / STAGING_REL
    if staging.is_dir():
        with suppress(OSError):
            make_writable(staging)
        shutil.rmtree(staging, ignore_errors=True)


def make_writable(path: Path) -> None:
    """Folders copied from a read-only harness could not be moved, updated or deleted."""
    for item in (path, *path.rglob("*")):
        mode = stat.S_IMODE(item.lstat().st_mode)
        wanted = mode | (0o700 if item.is_dir() else 0o200)
        if not item.is_symlink() and mode != wanted:
            item.chmod(wanted)


def is_only_ours(repo: Path, dst: Path) -> bool:
    """A new file would lose the other names (hard links), the owner or the group of the one it replaces."""
    ours, now = (repo / STAGING_REL).stat(), dst.stat()
    return now.st_nlink == 1 and (now.st_uid, now.st_gid) == (ours.st_uid, ours.st_gid)


def put(repo: Path, dst: Path, fill: Callable[[Path], object]) -> None:
    """Prepare a file or a folder apart and then move it, so that a cut never leaves half of it in place."""
    new, old = (repo / STAGING_REL / name for name in ("new", "old"))
    clear_staging(repo)
    new.parent.mkdir(parents=True)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_dir():
            make_writable(dst)
        if not dst.is_file() or is_only_ours(repo, dst):
            fill(new)
            try:
                if dst.is_dir():
                    dst.rename(old)
                new.replace(dst)
                return
            except OSError as exc:
                if old.exists():
                    old.rename(dst)
                if exc.errno not in (errno.EXDEV, errno.EBUSY):  # another disk, or something mounted there
                    raise
        if dst.is_dir():
            shutil.rmtree(dst)
        fill(dst)
    finally:
        clear_staging(repo)


def put_text(repo: Path, rel: str, text: str) -> None:
    dst = (repo / rel).resolve()  # a link inside the repository stays a link

    def fill(path: Path) -> None:
        with path.open("wb") as file:
            file.write(text.encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
        if path != dst and dst.exists():
            shutil.copystat(dst, path)  # permissions, but not the date
            os.utime(path)

    put(repo, dst, fill)


def put_directory(repo: Path, rel: str, src: Path) -> None:
    def fill(path: Path) -> None:
        shutil.copytree(src, path, ignore=shutil.ignore_patterns(*CACHE_PARTS, "*.pyc", "*.pyo"))
        make_writable(path)

    put(repo, repo / rel, fill)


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


def link_claude_skills(repo: Path, dry_run: bool, sidecar: bool = False) -> tuple[str, str]:
    """Link .claude/skills -> ../.agents/skills, where Claude Code looks for project skills."""
    link = repo / CLAUDE_SKILLS_REL
    target = Path("..") / ".agents" / "skills"
    if link.is_symlink() and link.readlink() == target:
        return "skipped", f"{CLAUDE_SKILLS_REL} (already linked)"
    if link.is_symlink() or link.exists():
        return "skipped", f"{CLAUDE_SKILLS_REL} (already exists; kept. Claude Code only sees the skills in it)"
    if sidecar and is_git_tracked(repo, CLAUDE_SKILLS_REL):
        return "conflicts", f"{CLAUDE_SKILLS_REL} ({IN_GIT})"
    if sidecar:
        try:
            check_hideable(repo, [CLAUDE_SKILLS_REL])
        except ValueError as exc:
            return "skipped", str(exc)
    if not dry_run:
        test = repo / STAGING_REL / "new"
        try:
            test.parent.mkdir(parents=True)
            test.symlink_to(target, target_is_directory=True)
            link.parent.mkdir(parents=True, exist_ok=True)
            if not os.access(link.parent, os.W_OK):
                raise PermissionError(errno.EACCES, "Permission denied")
            if sidecar:  # not before: if there is no link, whatever is created there later belongs to someone else
                add_git_excludes(repo, [f"/{CLAUDE_SKILLS_REL}"], False)
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            # For example, Windows without Developer Mode.
            return "skipped", f"{CLAUDE_SKILLS_REL} (cannot create the link: {exc.strerror})"
        finally:
            clear_staging(repo)
    return "created", CLAUDE_SKILLS_REL


def adopt_repo(
    target_repo: Path,
    mode: str | None = None,
    adapters: list[str] | None = None,
    dry_run: bool = False,
    update: bool = False,
    plan_close: str | None = None,
) -> dict[str, list[str]]:
    if not target_repo.is_dir():
        raise FileNotFoundError(f"Directory not found: {target_repo}")
    if dry_run:
        return _adopt(target_repo, mode, adapters, True, update, plan_close)
    with only_run(target_repo):
        return _adopt(target_repo, mode, adapters, False, update, plan_close)


def _adopt(
    target_repo: Path, mode: str | None, adapters: list[str] | None, dry_run: bool, update: bool, plan_close: str | None
) -> dict[str, list[str]]:
    # Everything that can be checked is checked here, before writing.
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
    hidden = not old_mode and is_sidecar_hidden(target_repo)
    if hidden and mode == "tracked":
        raise ValueError(f"{exclude_file(target_repo)} hides the harness. Delete its lines there before using tracked mode")
    mode = mode or old_mode or ("sidecar" if hidden else "tracked")
    if old_mode and mode != old_mode:
        raise ValueError(f"Already installed in {old_mode} mode. Uninstall it before changing the mode.")
    if mode == "sidecar" and not is_git_root(target_repo):
        raise ValueError("Sidecar mode needs the root folder of a Git repository")
    if mode == "sidecar" and any(p.is_symlink() for p in (exclude_file(target_repo), exclude_file(target_repo).parent)):
        raise ValueError(f"{exclude_file(target_repo)} is behind a link, and sidecar mode does not write through it")
    if mode == "sidecar" and is_of_the_team(target_repo, MANIFEST_REL):
        raise ValueError(f"{MANIFEST_REL} is in Git or in another repository, so sidecar mode cannot use it")

    if not dry_run:
        # Rehearse without writing: it finds unreadable files and wrong paths, and it tells
        # which paths to hide. Hiding them first means that a failure never leaves them visible.
        plan = _adopt(target_repo, mode, adapters, True, update, plan_close)
        if mode == "sidecar":
            # link_claude_skills hides its own link.
            add_git_excludes(target_repo, [e for e in plan["excluded"] if e != f"/{CLAUDE_SKILLS_REL}"], False)
        clear_staging(target_repo)  # left by a run that was cut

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

    def in_git(rel: str) -> bool:
        return mode == "sidecar" and is_of_the_team(target_repo, rel)

    # 1. Rules: AGENTS.md, or AGENTS.local.md in sidecar mode when the repo has its own AGENTS.md
    agents = target_repo / "AGENTS.md"
    using_local_agents = mode == "sidecar" and (
        agents.is_symlink()
        or in_git("AGENTS.md")
        or (agents.is_file() and MARKER_START not in read_text(agents))
    )
    rules_rel = "AGENTS.local.md" if using_local_agents else "AGENTS.md"
    rules = target_repo / rules_rel
    if in_git(rules_rel):
        raise ValueError(f"{rules_rel} is in Git or in another repository, so sidecar mode cannot use it")
    block_sha = old.get("block_sha256")

    if not rules.exists():
        if using_local_agents:
            text = "# Local rules\n\n" + block + "\n"
        else:
            source = to_lf(read_text(HARNESS_ROOT / "AGENTS.md"))
            text = BLOCK_RE.sub(lambda _: block, source, count=1)
        actions["diff"].append(file_diff(rules_rel, None, text.encode("utf-8")))
        if not dry_run:
            put_text(target_repo, rules_rel, text)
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
            if content.count(MARKER_START) > 1:
                actions["conflicts"].append(f"{rules_rel} (more than one project-harness block; only the first one is checked)")
            elif new_block == block:
                if new_block == current:
                    actions["skipped"].append(f"{rules_rel} (up to date)")
            elif update:
                actions["conflicts"].append(f"{rules_rel} (block {KEPT})")
            elif new_block == current:
                actions["skipped"].append(f"{rules_rel} (block already present)")
        if new_content != content:
            if not os.access(rules, os.W_OK):
                raise PermissionError(errno.EACCES, "Read-only file", rules_rel)
            actions["diff"].append(file_diff(rules_rel, content.encode("utf-8"), new_content.encode("utf-8")))
            if not dry_run:
                put_text(target_repo, rules_rel, new_content)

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
        if in_git(rel):
            missing_or_old = not dst.exists() or (update and hash_installed(dst) != src_sha)
            actions["conflicts" if missing_or_old else "skipped"].append(f"{rel} ({IN_GIT})")
            continue
        if not dst.exists():
            actions["diff"] += directory_diff(rel, dst, src)
            if not dry_run:
                put_directory(target_repo, rel, src)
            actions["created"].append(rel)
            created_paths.append(rel + "/")
            known_sha = src_sha
        else:
            current_sha = hash_installed(dst)
            if current_sha == src_sha:
                actions["skipped"].append(f"{rel} (up to date)")
                known_sha = src_sha
            elif not update:
                actions["skipped"].append(f"{rel} (already exists)")
            elif current_sha == known_sha:
                actions["diff"] += directory_diff(rel, dst, src)
                if not dry_run:
                    put_directory(target_repo, rel, src)
                actions["updated"].append(rel)
                known_sha = src_sha
            else:
                actions["conflicts"].append(f"{rel} ({KEPT})")
        if known_sha:
            if rel == TEMPLATES_REL:
                templates = {"sha256": known_sha}
            else:
                skills[src.name] = {"sha256": known_sha}

    key, item = link_claude_skills(target_repo, dry_run, mode == "sidecar")
    actions[key].append(item)
    if key == "created":
        created_paths.append(CLAUDE_SKILLS_REL)

    # 3. Folder for plans
    plans = target_repo / PLANS_REL
    if in_git(PLANS_REL):
        actions["skipped" if plans.exists() else "conflicts"].append(f"{PLANS_REL} ({IN_GIT})")
    elif not (plans / "archive").exists():
        if not plans.exists():
            created_paths.append(PLANS_REL + "/")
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
        if in_git(rel):
            actions["conflicts"].append(f"{rel} ({IN_GIT})")
            continue
        if dst.parent != target_repo and any(p.exists() and not p.is_dir() for p in dst.parents):
            raise ValueError(f"Cannot create {rel}: part of its path is a file")
        actions["diff"].append(file_diff(rel, None, body.encode("utf-8")))
        if not dry_run:
            put_text(target_repo, rel, body)
        actions["created"].append(rel)
        created_paths.append(rel)

    # 5. Manifest. The commit is the last one that wrote something here.
    # What a run that was cut had already written is not in the diff, but its hashes are new.
    commit = old.get("source_commit")
    recorded = {"block_sha256": block_sha, "skills": dict(sorted(skills.items())), "templates": templates}
    wrote = actions["diff"] or any(old.get(key) != value for key, value in recorded.items())
    if wrote or (update and old.get("harness_version") != HARNESS_VERSION):
        commit = source_commit()
    manifest = {
        "harness_version": HARNESS_VERSION if update or not installed else old.get("harness_version"),
        **({"source_commit": commit} if commit else {}),
        "mode": mode,
        **recorded,
    }
    if manifest != old:
        if not dry_run:
            put_text(target_repo, MANIFEST_REL, json.dumps(manifest, indent=2) + "\n")
        actions["updated" if installed else "created"].append(MANIFEST_REL)
    if not installed:
        created_paths.append(MANIFEST_REL)

    # 6. Sidecar mode: hide the exact paths created here ("/" ties them to the root)
    if mode == "sidecar" and dry_run:
        check_hideable(target_repo, created_paths)
        hidden = [f"/{STAGING_REL}/", *(f"/{p}" for p in created_paths)]
        actions["excluded"] = add_git_excludes(target_repo, hidden, True)
    elif mode == "sidecar":
        linked = CLAUDE_SKILLS_REL in created_paths
        actions["excluded"] = [e for e in plan["excluded"] if linked or e != f"/{CLAUDE_SKILLS_REL}"]
        # A .gitignore with "!" rules wins over .git/info/exclude. Not "git status": to compare files, it runs the
        # filters that the config names. Without a path: with one, Git ignores a .gitignore that is not on disk.
        shown = (git(target_repo, "ls-files", "-z", "--others", "--exclude-standard") or "").split("\0")
        for path in created_paths:
            if any(name == path or (path.endswith("/") and name.startswith(path)) for name in shown):
                actions["conflicts"].append(f"{path} (still visible to Git: a .gitignore rule shows it)")

    return actions


def find_target(given: Path) -> Path:
    """The real folder. A link in a cloned repository must not take the installation to another place."""
    real, path = given.resolve(), Path(os.path.abspath(given))
    for parent in path.parents:
        if (parent / ".git").exists() and not real.is_relative_to(parent.resolve()):
            raise ValueError(f"{given} leads to {real}, outside the repository in {parent}. To install it there, give that path")
    if ".git" in (part.casefold() for part in real.parts) and not (real / ".git").exists():  # a worktree can be there
        raise ValueError(f"{given} leads to {real}, in the folder of Git")
    return real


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

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # consoles that are not UTF-8
    prefix = "[DRY-RUN] " if args.dry_run else ""
    try:
        target = find_target(args.target)
        print(f"{prefix}Target: {visible(str(target))}", flush=True)
        os.chdir(HARNESS_ROOT)  # Windows would run a git.exe that is in the current folder, which may be the target
        actions = adopt_repo(
            target,
            mode=args.mode,
            adapters=[a.strip() for a in args.adapters.split(",") if a.strip()],
            dry_run=args.dry_run,
            update=args.update,
            plan_close=args.plan_close,
        )
    except (OSError, ValueError) as exc:
        print(f"[FAIL] {visible(str(exc))}", file=sys.stderr)
        return 1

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
