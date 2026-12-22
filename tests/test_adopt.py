import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
ADOPT_PATH = REPO_ROOT / "scripts" / "adopt.py"


def _load_adopt():
    spec = importlib.util.spec_from_file_location("adopt", ADOPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _git_commit_all(repo: Path, msg: str = "init") -> None:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            msg,
        ],
        check=True,
    )


class TestBrownfieldAdopt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_adopt()

    def _init_git_repo(self, path: Path) -> None:
        subprocess.run(["git", "init", "-q", str(path)], check=True)

    def test_brownfield_preserves_existing_rules_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            (repo / "AGENTS.md").write_text("# Existing Project Rules\nDo not delete.\n", encoding="utf-8")
            (repo / "CLAUDE.md").write_text("# Existing Claude Rules\n", encoding="utf-8")

            first = self.mod.adopt_repo(repo, mode="tracked", adapters=["claude", "cursor", "copilot"])
            self.assertIn("AGENTS.md (project-harness block added at the end)", first["updated"])
            self.assertTrue(any(i.startswith("CLAUDE.md (already exists; kept") for i in first["skipped"]))
            self.assertIn(".cursor/rules/project-harness.mdc", first["created"])
            self.assertIn(".github/copilot-instructions.md", first["created"])
            self.assertTrue((repo / ".agents" / ".harness-managed.json").is_file())

            agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# Existing Project Rules", agents_text)
            self.assertIn(self.mod.MARKER_START, agents_text)
            self.assertEqual((repo / "CLAUDE.md").read_text(encoding="utf-8"), "# Existing Claude Rules\n")

            # Second run: nothing changes
            second = self.mod.adopt_repo(repo, mode="tracked", adapters=["claude", "cursor", "copilot"])
            self.assertEqual(second["created"], [])
            self.assertEqual(second["updated"], [])

    def test_sidecar_mode_leaves_git_status_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            self.mod.adopt_repo(repo, mode="sidecar", adapters=["claude", "copilot"])
            status = subprocess.run(
                ["git", "-C", str(repo), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(status.stdout.strip(), "", f"dirty git status in sidecar mode: {status.stdout}")

    def test_sidecar_with_tracked_agents_md_uses_agents_local_and_bridges(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            original = "# Tracked Team AGENTS.md\nKeep untouched.\n"
            (repo / "AGENTS.md").write_text(original, encoding="utf-8")
            _git_commit_all(repo)

            res = self.mod.adopt_repo(repo, mode="sidecar", adapters=["copilot", "opencode"])
            self.assertEqual((repo / "AGENTS.md").read_text(encoding="utf-8"), original)
            self.assertTrue((repo / "AGENTS.local.md").is_file())
            self.assertIn("AGENTS.local.md", res["created"])

            oc = json.loads((repo / "opencode.json").read_text(encoding="utf-8"))
            self.assertEqual(oc.get("instructions"), ["AGENTS.local.md"])
            copilot = (repo / ".github" / "copilot-instructions.md").read_text(encoding="utf-8")
            self.assertIn("AGENTS.local.md", copilot)

            status = subprocess.run(
                ["git", "-C", str(repo), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(status.stdout.strip(), "", f"dirty git status with a tracked AGENTS.md: {status.stdout}")

    def test_worktree_git_exclude_is_resolved_via_rev_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            main_repo = base / "main"
            wt_repo = base / "wt"
            main_repo.mkdir()
            self._init_git_repo(main_repo)
            (main_repo / "README.md").write_text("# Main\n", encoding="utf-8")
            _git_commit_all(main_repo)
            subprocess.run(
                ["git", "-C", str(main_repo), "worktree", "add", "-q", "-b", "feat/wt", str(wt_repo)],
                check=True,
            )
            self.assertTrue((wt_repo / ".git").is_file())

            self.mod.adopt_repo(wt_repo, mode="sidecar", adapters=["claude"])
            status = subprocess.run(
                ["git", "-C", str(wt_repo), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(status.stdout.strip(), "", f"dirty git status in worktree: {status.stdout}")

    def test_sidecar_excludes_only_paths_created_by_adopt_and_supports_plan_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            existing_skill = repo / ".agents" / "skills" / "rpi-plan"
            existing_skill.mkdir(parents=True)
            (existing_skill / "SKILL.md").write_text("# Custom rpi-plan\n", encoding="utf-8")
            (repo / ".agents" / "plans").mkdir(parents=True)
            (repo / ".agents" / "plans" / "keep.md").write_text("# Keep\n", encoding="utf-8")
            _git_commit_all(repo)

            self.mod.adopt_repo(repo, mode="sidecar", plan_close="status-in-place")
            exclude_text = (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertNotIn(".agents/skills/rpi-plan/", exclude_text)
            self.assertNotIn(".agents/plans/", exclude_text)
            self.assertIn("/.agents/skills/deterministify/", exclude_text)

            agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("status-in-place", agents_text)

    def _manifest(self, repo: Path) -> dict:
        return json.loads((repo / ".agents" / ".harness-managed.json").read_text(encoding="utf-8"))

    def _status(self, repo: Path) -> str:
        cmd = ["git", "-C", str(repo), "status", "--porcelain", "-uall"]
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()

    def test_update_refreshes_what_is_unedited_and_keeps_local_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo)
            agents = repo / "AGENTS.md"
            skills = repo / ".agents" / "skills"

            # Pretend that an older version installed the block and one skill.
            old_block = f"{self.mod.MARKER_START}\nOLD BLOCK\n{self.mod.MARKER_END}"
            agents.write_text(f"# Mine\n\n{old_block}\n\nMy last line\n", encoding="utf-8")
            (skills / "code-review" / "SKILL.md").write_text("# Old version\n", encoding="utf-8")
            manifest = self._manifest(repo)
            manifest["block_sha256"] = self.mod.hash_block(old_block)
            manifest["skills"]["code-review"]["sha256"] = self.mod.hash_directory(skills / "code-review")
            (repo / ".agents" / ".harness-managed.json").write_text(json.dumps(manifest), encoding="utf-8")
            # And that the user edited another one.
            (skills / "rpi-plan" / "SKILL.md").write_text("# My edit\n", encoding="utf-8")

            res = self.mod.adopt_repo(repo, update=True)
            text = agents.read_text(encoding="utf-8")
            self.assertNotIn("OLD BLOCK", text)
            self.assertTrue(text.startswith("# Mine\n") and text.endswith("My last line\n"))
            self.assertIn("Two-Axis", (skills / "code-review" / "SKILL.md").read_text(encoding="utf-8"))
            self.assertEqual((skills / "rpi-plan" / "SKILL.md").read_text(encoding="utf-8"), "# My edit\n")
            self.assertTrue(any("rpi-plan" in item for item in res["conflicts"]))

    def test_update_never_replaces_what_it_did_not_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            mine = repo / ".agents" / "skills" / "rpi-plan"
            shutil.copytree(self.mod.SKILLS_SRC / "rpi-plan", mine)
            (mine / "SKILL.md").write_text("---\n  pack: project-harness\n---\nmine\n", encoding="utf-8")
            self.mod.adopt_repo(repo)
            res = self.mod.adopt_repo(repo, update=True)
            self.assertIn("mine", (mine / "SKILL.md").read_text(encoding="utf-8"))
            self.assertTrue(any("rpi-plan" in item for item in res["conflicts"]))

    def test_update_keeps_an_edited_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo)
            agents = repo / "AGENTS.md"
            edited = agents.read_text(encoding="utf-8").replace("### Safety", "### My safety")
            agents.write_text(edited, encoding="utf-8")
            res = self.mod.adopt_repo(repo, update=True)
            self.assertEqual(agents.read_text(encoding="utf-8"), edited)
            self.assertTrue(any("AGENTS.md" in item for item in res["conflicts"]))

    def test_damaged_manifest_stops_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo)
            (repo / ".agents" / ".harness-managed.json").write_text("<<<<<<< HEAD\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(repo, update=True)

    def test_existing_block_contains_the_rules_and_keeps_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            original = b"# Rules\r\nKeep\r\n"
            (repo / "AGENTS.md").write_bytes(original)
            self.mod.adopt_repo(repo)
            data = (repo / "AGENTS.md").read_bytes()
            self.assertTrue(data.startswith(original))
            self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
            self.assertIn(b"explicit human approval", data)
            res = self.mod.adopt_repo(repo, update=True)
            self.assertEqual((res["updated"], res["conflicts"]), ([], []))

    def test_plan_close_can_change_after_installing(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo)
            self.mod.adopt_repo(repo, plan_close="status-in-place")
            self.assertIn("policy:** `status-in-place`", (repo / "AGENTS.md").read_text(encoding="utf-8"))
            res = self.mod.adopt_repo(repo, update=True)
            self.assertEqual((res["updated"], res["conflicts"]), ([], []))

    def test_sidecar_mode_is_remembered_and_hides_only_its_own_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            (repo / "AGENTS.md").write_text("# Team\n", encoding="utf-8")
            _git_commit_all(repo)
            self.mod.adopt_repo(repo, mode="sidecar", adapters=["claude"])
            self.mod.adopt_repo(repo, update=True)
            self.assertEqual(self._status(repo), "")
            self.assertIn("@AGENTS.local.md", (repo / "CLAUDE.local.md").read_text(encoding="utf-8"))

            nested = repo / "packages" / "api" / "AGENTS.local.md"
            nested.parent.mkdir(parents=True)
            nested.write_text("# Theirs\n", encoding="utf-8")
            self.assertIn("packages/api/AGENTS.local.md", self._status(repo))
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(repo, mode="tracked")

    def test_policy_edited_by_hand_is_respected(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo)
            agents = repo / "AGENTS.md"
            edited = agents.read_text(encoding="utf-8").replace("policy:** `archive`", "policy:** `status-in-place`")
            agents.write_text(edited, encoding="utf-8")
            for update in (False, True):
                res = self.mod.adopt_repo(repo, update=update)
                self.assertEqual(agents.read_text(encoding="utf-8"), edited)
                self.assertEqual((res["updated"], res["conflicts"]), ([], []))

    def test_sidecar_failure_writes_nothing_or_leaves_it_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            (repo / ".cursor").write_text("a file", encoding="utf-8")
            (repo / ".github").mkdir()
            (repo / ".github" / "copilot-instructions.md").write_bytes("Team".encode("utf-16"))
            _git_commit_all(repo)
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(repo, mode="sidecar", adapters=["cursor"])
            self.assertFalse((repo / ".agents").exists())

            # Stop in the middle, as if the disk were full.
            with mock.patch.object(self.mod, "link_claude_skills", side_effect=[("created", "x"), OSError("full")]):
                with self.assertRaises(OSError):
                    self.mod.adopt_repo(repo, mode="sidecar", adapters=["claude", "copilot"])
            self.assertTrue((repo / ".agents" / "skills").is_dir())
            self.assertEqual(self._status(repo), "")
            self.mod.adopt_repo(repo, mode="sidecar", adapters=["claude", "copilot"])
            self.assertEqual(self._status(repo), "")

    def test_sidecar_reports_files_that_gitignore_shows(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            (repo / ".gitignore").write_text("*\n!*/\n!*.md\n!.gitignore\n", encoding="utf-8")
            _git_commit_all(repo)
            res = self.mod.adopt_repo(repo, mode="sidecar")
            self.assertTrue(any("still visible" in item for item in res["conflicts"]))

    def test_old_sidecar_install_is_recognised(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_git_repo(repo)
            (repo / "AGENTS.md").write_text("# Team\n", encoding="utf-8")
            _git_commit_all(repo)
            self.mod.adopt_repo(repo, mode="sidecar")
            path = repo / ".agents" / ".harness-managed.json"
            manifest = self._manifest(repo)
            del manifest["mode"]
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.mod.adopt_repo(repo, update=True)
            self.assertEqual(self._status(repo), "")

    def test_sidecar_needs_the_root_of_a_git_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            sub = repo / "sub"
            sub.mkdir()
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(repo, mode="sidecar")
            self._init_git_repo(repo)
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(sub, mode="sidecar")
            self.assertEqual(list(sub.iterdir()), [])

    def test_links_are_kept_and_never_followed_out_of_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared"
            repo = Path(tmp) / "repo"
            (shared / "rpi-plan").mkdir(parents=True)
            (repo / ".agents" / "skills").mkdir(parents=True)
            link = repo / ".agents" / "skills" / "rpi-plan"
            try:
                link.symlink_to(shared / "rpi-plan", target_is_directory=True)
            except OSError:
                self.skipTest("symlinks not available")
            (repo / ".claude").write_text("a file", encoding="utf-8")
            self.mod.adopt_repo(repo)
            self.mod.adopt_repo(repo, update=True)
            self.assertTrue(link.is_symlink())
            self.assertEqual(list((shared / "rpi-plan").iterdir()), [])

            other = Path(tmp) / "other"
            (other / ".agents").mkdir(parents=True)
            (other / ".agents" / "skills").symlink_to(shared, target_is_directory=True)
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(other)
            self.assertEqual([p.name for p in shared.iterdir()], ["rpi-plan"])

            third = Path(tmp) / "third"
            third.mkdir()
            (shared / "global.md").write_text("mine", encoding="utf-8")
            (third / "AGENTS.md").symlink_to(shared / "global.md")
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(third)
            self.assertEqual((shared / "global.md").read_text(encoding="utf-8"), "mine")

    def test_claude_skills_link_exposes_skills_and_preserves_existing_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "new"
            repo.mkdir()
            probe = Path(tmp) / "probe"
            try:
                probe.symlink_to(repo, target_is_directory=True)
            except OSError:
                self.skipTest("symlinks not available")
            res = self.mod.adopt_repo(repo)
            self.assertIn(".claude/skills", res["created"])
            self.assertTrue((repo / ".claude" / "skills" / "rpi-plan" / "SKILL.md").is_file())
            self.assertFalse((repo / ".claude" / "skills").readlink().is_absolute())

            own = Path(tmp) / "own"
            (own / ".claude" / "skills" / "mine").mkdir(parents=True)
            res = self.mod.adopt_repo(own)
            self.assertTrue(any(i.startswith(".claude/skills (already exists; kept") for i in res["skipped"]))
            self.assertFalse((own / ".claude" / "skills").is_symlink())

    def test_new_repo_gets_templates_and_second_run_changes_nothing(self):
        for mode in ("tracked", "sidecar"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                self._init_git_repo(repo)
                self.mod.adopt_repo(repo, mode=mode)
                self.assertTrue((repo / ".agents" / "templates" / "PLAN_TEMPLATE.md").is_file())
                agents = (repo / "AGENTS.md").read_text(encoding="utf-8")

                for update in (False, True):
                    res = self.mod.adopt_repo(repo, mode=mode, update=update)
                    self.assertEqual((res["created"], res["updated"], res["conflicts"]), ([], [], []))
                self.assertEqual((repo / "AGENTS.md").read_text(encoding="utf-8"), agents)
                self.assertFalse((repo / "AGENTS.local.md").exists())

    def test_update_keeps_plan_close_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo, plan_close="status-in-place")
            self.mod.adopt_repo(repo, update=True)
            self.assertIn("status-in-place", (repo / "AGENTS.md").read_text(encoding="utf-8"))

    def test_unknown_adapter_fails_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                self.mod.adopt_repo(Path(tmp), adapters=["claude", "nope"])
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.mod.adopt_repo(repo, mode="tracked", adapters=["claude"], dry_run=True)
            self.assertFalse((repo / "AGENTS.md").exists())
            self.assertFalse((repo / "CLAUDE.md").exists())
            self.assertFalse((repo / ".claude").exists())
            self.assertFalse((repo / ".agents" / ".harness-managed.json").exists())

    def test_dry_run_shows_the_text_that_would_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, src = Path(tmp) / "repo", Path(tmp) / "harness"
            repo.mkdir()
            shutil.copytree(REPO_ROOT, src, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            self.mod.adopt_repo(repo)
            skill = src / ".agents" / "skills" / "rpi-plan" / "SKILL.md"
            skill.write_text(skill.read_text(encoding="utf-8") + "a new line in a skill\n", encoding="utf-8")
            rules = (src / "AGENTS.md").read_text(encoding="utf-8")
            (src / "AGENTS.md").write_text(rules.replace("### Safety", "a new rule\n\n### Safety"), encoding="utf-8")
            extra = src / ".agents" / "skills" / "extra"
            extra.mkdir()
            (extra / "SKILL.md").write_text("a new skill\n", encoding="utf-8")
            res = subprocess.run(
                [sys.executable, str(src / "scripts" / "adopt.py"), str(repo), "--update", "--dry-run"],
                capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            for line in ("+a new rule", "+a new line in a skill", "+a new skill"):
                self.assertIn(line, res.stdout)
            self.assertNotIn("a new rule", (repo / "AGENTS.md").read_text(encoding="utf-8"))

    def test_the_preview_shows_everything_that_is_written(self):
        """Every file written by the real run, except the manifest and links, is in the preview."""
        for mode, own_rules in (("tracked", False), ("tracked", True), ("sidecar", False), ("sidecar", True)):
            with self.subTest(mode=mode, own_rules=own_rules), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                self._init_git_repo(repo)
                if own_rules:
                    (repo / "AGENTS.md").write_text("mine\n", encoding="utf-8")
                    _git_commit_all(repo)
                options = {"mode": mode, "adapters": list(self.mod.ADAPTERS)}
                shown = "\n".join(self.mod.adopt_repo(repo, dry_run=True, **options)["diff"])
                before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts}
                self.mod.adopt_repo(repo, **options)
                for path in repo.rglob("*"):
                    rel = path.relative_to(repo)
                    if not path.is_file() or rel.parts[0] == ".git" or path.name == ".harness-managed.json":
                        continue
                    if rel.parts[:2] == (".claude", "skills") or before.get(path) == path.read_bytes():
                        continue
                    self.assertIn(f"+++ new/{rel.as_posix()}\n", shown)
                    for line in path.read_text(encoding="utf-8").split("\n"):
                        self.assertIn(self.mod.visible(line), shown)

    def test_the_preview_does_not_hide_odd_changes(self):
        diff = self.mod.file_diff
        self.assertIn("\\u2028", diff("a", "# note\u2028run".encode(), b"# note\nrun"))
        self.assertIn("+run", diff("a", "# note\u2028run".encode(), b"# note\nrun"))
        self.assertIn("+\\x1b[2Ka\\u202e", diff("a", b"", "\x1b[2Ka\u202e".encode()))
        for hidden in "\ufe0f\U000e0100\u3164\u2800\u200b\u0301":
            self.assertNotIn(hidden, diff(f"a{hidden}", b"", f"a{hidden}".encode()))
        self.assertNotIn("\x1b", diff("a\x1b[8m.md", None, b"a"))
        self.assertIn("+ñ → é 日本", diff("a", b"", "ñ → é 日本".encode()))
        self.assertIn("not text", diff("a", b"\xff", b"\xfe"))
        self.assertTrue(diff("a", b"a", b"a\n"))
        self.assertIn("(empty file)", diff("a", None, b""))
        self.assertEqual(diff("a", b"a\r\n", b"a\n"), "")

    def test_preview_works_on_a_console_that_is_not_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [sys.executable, str(ADOPT_PATH), tmp, "--dry-run"],
                capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(b"\\u2192", res.stdout)

    def test_manifest_records_the_commit_and_only_moves_with_the_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            manifest = repo / ".agents" / ".harness-managed.json"
            with mock.patch.object(self.mod, "source_commit", return_value="aaa"):
                self.mod.adopt_repo(repo)
            self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["source_commit"], "aaa")
            with mock.patch.object(self.mod, "source_commit", return_value="bbb"):
                res = self.mod.adopt_repo(repo, update=True)
                self.assertEqual(res["updated"], [])
                rules = (repo / "AGENTS.md").read_text(encoding="utf-8")
                with mock.patch.object(
                    self.mod, "build_agents_block", return_value=self.mod.build_agents_block().replace("### Safety", "### Safe")
                ):
                    self.mod.adopt_repo(repo, update=True)
            self.assertNotEqual((repo / "AGENTS.md").read_text(encoding="utf-8"), rules)
            self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["source_commit"], "bbb")

    def test_links_in_the_manifest_the_adapters_or_the_harness_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            outside.mkdir()
            (outside / "file.json").write_text("{}", encoding="utf-8")
            for rel, target in ((".agents/.harness-managed.json", outside / "file.json"), (".cursor/rules", outside)):
                repo = Path(tmp) / rel.replace("/", "-")
                (repo / rel).parent.mkdir(parents=True)
                try:
                    (repo / rel).symlink_to(target, target_is_directory=target.is_dir())
                except OSError:
                    self.skipTest("symlinks not available")
                with self.assertRaises(ValueError):
                    self.mod.adopt_repo(repo, adapters=["cursor"])
            self.assertEqual([p.name for p in outside.iterdir()], ["file.json"])
            self.assertEqual((outside / "file.json").read_text(encoding="utf-8"), "{}")

            skills = Path(tmp) / "skills"
            (skills / "one").mkdir(parents=True)
            (skills / "one" / "key").symlink_to(outside / "file.json")
            repo = Path(tmp) / "clean"
            repo.mkdir()
            with mock.patch.object(self.mod, "SKILLS_SRC", skills), self.assertRaises(ValueError):
                self.mod.adopt_repo(repo)
            self.assertEqual(list(repo.iterdir()), [])
            linked = Path(tmp) / "templates"
            linked.symlink_to(REPO_ROOT / "templates", target_is_directory=True)
            with mock.patch.object(self.mod, "TEMPLATES_SRC", linked), self.assertRaises(ValueError):
                self.mod.adopt_repo(repo)
            self.assertEqual(list(repo.iterdir()), [])
            self.mod.adopt_repo(Path(tmp) / ".cursor-rules")  # without the adapter, that link is not used


if __name__ == "__main__":
    unittest.main()
