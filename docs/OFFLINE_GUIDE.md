# Offline and sidecar installation

For machines without internet access, or for shared repositories where you want the harness only on your side. It needs Git and Python 3.11 or later, and nothing else. On Windows, use `py -3` instead of `python3`.

## 1. Pack it

On a machine that has this repository:

```bash
python3 scripts/export-sidecar.py --out dist/
```

This creates `project-harness-sidecar-YYYYMMDD.zip` and its `.sha256` file. Copy both.

## 2. Check the copy

- Linux: `sha256sum -c project-harness-sidecar-*.zip.sha256`
- macOS: `shasum -a 256 -c project-harness-sidecar-*.zip.sha256`
- Windows (PowerShell): `Get-FileHash .\project-harness-sidecar-*.zip -Algorithm SHA256`, and compare it with the `.sha256` file.

## 3. Install it

Extract the `.zip` outside your repository and run, from the extracted folder:

```bash
python3 scripts/adopt.py /path/to/repo --mode sidecar --adapters claude,copilot --dry-run
python3 scripts/adopt.py /path/to/repo --mode sidecar --adapters claude,copilot
```

The first command only shows what would change.

Sidecar mode adds every file it creates to `.git/info/exclude`, a list that Git never shares. Your teammates see nothing and `git status` stays clean. It never changes what your team already has in Git. Run it on the root folder of the repository. If Git would show the new files because they are behind a link or in a submodule, it stops before writing.

If the repository already has its own `AGENTS.md`, the harness writes `AGENTS.local.md` instead and leaves the original alone. Agents do not read that file by themselves, so name your tools with `--adapters`. If a tool's file already exists, it is kept and the script tells you.

Three things to know, all because of how Git treats excluded files:

- All the worktrees of a repository share the same exclude list. A path hidden in one is hidden in all of them, so a worktree uses sidecar mode too, unless its branch already has the harness in Git.
- If your team later adds a file with the same name, such as `AGENTS.md`, `git pull` replaces yours without asking. Keep a copy of anything you edit.
- Rules in the team's `.gitignore` that start with `!` win over the exclude list. If one of them shows a file, the script lists it as a conflict. In a partial clone, it cannot if Git has not downloaded that `.gitignore` yet: look at `git status` after installing.

Check your team's rules on AI tools before using it in a repository that is not yours.

## Uninstall

The files that were added are listed at the end of `.git/info/exclude`, all starting with `/`. Move your plans out of `.agents/plans/` if you want to keep them. Then delete those files, and those lines.
