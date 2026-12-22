"""Contract tests for the skills, templates and skills.sh.json."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO / ".agents" / "skills"

EXPECTED_DISABLE_MODEL = {
    "rpi-plan": "true",
    "rpi-implement": "true",
    "deterministify": "true",
    "rpi-verify": "false",
    "code-review": "false",
    "project-doc": "false",
}


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        raise AssertionError("Missing opening YAML frontmatter delimiter")
    end = text.find("\n---", 3)
    if end == -1:
        raise AssertionError("Missing closing YAML frontmatter delimiter")
    raw_block = text[3:end]
    fm: dict[str, str] = {}
    for line in raw_block.splitlines():
        if not line.strip() or line[0].isspace() or ":" not in line:
            continue
        k, _, v = line.partition(":")
        fm[k.strip()] = v.strip().strip("\"'")
    return fm, raw_block


class TestSkillsContract(unittest.TestCase):
    def test_frontmatter_and_invocation_policy(self):
        found = sorted(p.name for p in SKILLS_DIR.iterdir() if p.is_dir())
        self.assertEqual(found, sorted(EXPECTED_DISABLE_MODEL.keys()))

        for name, expected_disable in EXPECTED_DISABLE_MODEL.items():
            md = SKILLS_DIR / name / "SKILL.md"
            self.assertTrue(md.is_file(), f"Missing {md}")
            text = md.read_text(encoding="utf-8")
            fm, raw_block = parse_frontmatter(text)
            self.assertEqual(fm.get("name"), name)
            self.assertTrue(fm.get("description"), f"Empty description in {name}")
            self.assertEqual(fm.get("user-invocable"), "true")
            self.assertEqual(
                fm.get("disable-model-invocation"),
                expected_disable,
                f"Wrong disable-model-invocation in {name}",
            )
            self.assertNotIn("version", fm, f"Duplicate root version in {name}")
            m_ver = re.search(r'(?m)^\s+version:\s*"([^"]+)"\s*$', raw_block)
            self.assertIsNotNone(m_ver, f"metadata.version must be quoted string in {name}")

    def test_skills_are_only_text(self):
        """Some tools run commands from these keys and from !`command`, so skills do not use them."""
        for path in sorted([*SKILLS_DIR.rglob("*"), *(REPO / "templates").rglob("*")]):
            self.assertFalse(path.is_symlink(), f"{path} is a link")
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"!`|(?m:^```!)", f"{path} runs a command when it loads")
                if path.name == "SKILL.md":
                    fm, _ = parse_frontmatter(text)
                    self.assertFalse({"hooks", "allowed-tools"} & fm.keys(), f"{path} asks for permissions")

    def test_skills_sh_json_groups_all_skills(self):
        manifest = REPO / "skills.sh.json"
        self.assertTrue(manifest.is_file(), "Missing skills.sh.json")
        data = json.loads(manifest.read_text(encoding="utf-8"))
        grouped: list[str] = []
        for group in data.get("groupings", []):
            grouped.extend(group.get("skills", []))
        self.assertEqual(sorted(grouped), sorted(EXPECTED_DISABLE_MODEL.keys()))

    def test_key_rules_present_in_skills_and_template(self):
        plan_tpl = (REPO / "templates" / "PLAN_TEMPLATE.md").read_text(encoding="utf-8")
        self.assertIn("Public Contracts First", plan_tpl)
        self.assertIn("Human Approval Gate", plan_tpl)

        rpi_plan = (SKILLS_DIR / "rpi-plan" / "SKILL.md").read_text(encoding="utf-8").lower()
        self.assertIn("subagent", rpi_plan)

        det = (SKILLS_DIR / "deterministify" / "SKILL.md").read_text(encoding="utf-8").lower()
        self.assertIn("baseline", det)
        self.assertIn("what to do", det)

        verify = (SKILLS_DIR / "rpi-verify" / "SKILL.md").read_text(encoding="utf-8").lower()
        self.assertIn("rollback", verify)
        self.assertIn("desktop", verify)


if __name__ == "__main__":
    unittest.main()
