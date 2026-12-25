import importlib.util
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPORT_PATH = REPO_ROOT / "scripts" / "export-sidecar.py"


def _load_export():
    spec = importlib.util.spec_from_file_location("export_sidecar", EXPORT_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class TestExportSidecar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_export()

    def test_links_in_the_output_folder_are_replaced_and_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, mine = Path(tmp, "out"), Path(tmp, "mine")
            out.mkdir()
            mine.write_text("mine", encoding="utf-8")
            for name in ("project-harness-sidecar-20261201.zip", "project-harness-sidecar-20261201.zip.sha256"):
                (out / name).symlink_to(mine)
            for _ in range(2):
                zip_path, sha_path, digest, _count = self.mod.export_sidecar(out, date_tag="20261201")
                self.assertEqual(self.mod.sha256_file(zip_path), digest)
                self.assertIn(digest, sha_path.read_text(encoding="utf-8"))
            self.assertEqual(mine.read_text(encoding="utf-8"), "mine")

    def test_export_zip_and_sha256_are_clean_and_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            z1, sha1, d1, c1 = self.mod.export_sidecar(Path(tmp1), date_tag="20261201")
            z2, sha2, d2, c2 = self.mod.export_sidecar(Path(tmp2), date_tag="20261201")

            self.assertEqual(d1, d2)
            self.assertEqual(c1, c2)
            self.assertEqual(sha1.read_text(encoding="utf-8").strip(), f"{d1}  {z1.name}")

            with zipfile.ZipFile(z1, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("AGENTS.md", names)
                self.assertIn("LICENSE", names)
                self.assertIn("docs/OFFLINE_GUIDE.md", names)
                self.assertIn("scripts/adopt.py", names)
                self.assertIn("scripts/check-roadmap.py", names)
                for skill in (
                    "rpi-plan",
                    "rpi-implement",
                    "rpi-verify",
                    "code-review",
                    "deterministify",
                    "project-doc",
                ):
                    self.assertIn(f".agents/skills/{skill}/SKILL.md", names)
                self.assertFalse(any(".git/" in n or "__pycache__" in n or n.startswith("tests/") for n in names))

    def test_e2e_extract_and_adopt_sidecar_leaves_git_status_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "dist"
            extract_dir = base / "unpacked"
            target_repo = base / "team-repo"
            target_repo.mkdir()
            subprocess.run(["git", "init", "-q", str(target_repo)], check=True)
            (target_repo / "README.md").write_text("# Team Repo\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(target_repo), "add", "README.md"], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(target_repo),
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.com",
                    "commit",
                    "-q",
                    "-m",
                    "init",
                ],
                check=True,
            )

            zip_path, _, _, _ = self.mod.export_sidecar(out_dir, date_tag="20261201")
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            res = subprocess.run(
                [
                    sys.executable,
                    str(extract_dir / "scripts" / "adopt.py"),
                    str(target_repo),
                    "--mode",
                    "sidecar",
                    "--adapters",
                    "copilot,claude,cursor",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("[CREATED] AGENTS.md", res.stdout)
            self.assertTrue((target_repo / ".agents" / "skills" / "deterministify" / "SKILL.md").is_file())
            self.assertTrue((target_repo / ".github" / "copilot-instructions.md").is_file())

            status = subprocess.run(
                ["git", "-C", str(target_repo), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(status.stdout.strip(), "", f"dirty git status after sidecar install: {status.stdout}")


if __name__ == "__main__":
    unittest.main()
