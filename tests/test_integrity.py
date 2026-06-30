"""Content-integrity tests for the SynapseOS skills corpus.

These tests guard the classes of regression that slipped through before there
was CI: broken optimization scripts, drifted model/scene counts, mismatched
versions, broken internal links, and a catalog router that emits skill paths an
agent cannot load. They compute ground truth from the repository itself (the
numbered model directories and the enumerated scene rows) and assert that every
user-facing doc advertises the same numbers — so legitimately adding a model
only requires keeping the counts consistent, not editing this file.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import py_compile
import re
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
XUAN_MASTER = REPO_ROOT / "xuan-master"
CATALOG = XUAN_MASTER / "00-entry" / "SKILL.md"


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _model_dir_count() -> int:
    return len([d for d in os.listdir(XUAN_MASTER) if re.match(r"^\d{3}-", d)])


def _scene_row_count() -> int:
    """Count enumerated scene rows in the 00-entry 场景推荐 section."""
    text = CATALOG.read_text(encoding="utf-8")
    m = re.search(r"(?ms)^## .*场景推荐.*?$(.*?)(?=^## |\Z)", text)
    section = m.group(1) if m else ""
    rows = [
        line for line in section.splitlines()
        if line.startswith("|")
        and not line.startswith("|--")
        and not line.startswith("|---")
        and re.search(r"\d{3}", line)
    ]
    return len(rows)


def _all_matches(text: str, pattern: str) -> list[str]:
    return re.findall(pattern, text)


# (file, regex) specs. Every captured number must equal the ground-truth count.
MODEL_COUNT_SPECS = [
    ("README.md", r"packages (\d+) reusable reasoning models"),
    ("AGENTS.md", r"(\d+) cognitive models · \d+ scene"),
    ("AGENTS.md", r"(\d+) deep cognitive models"),
    ("xuan-master/SKILL.md", r"(\d+)-model knowledge kernel"),
    ("xuan-master/SKILL.md", r"the (\d+) cognitive models"),
    ("xuan-master/SKILL.md", r"the (\d+) model directories"),
    ("xuan-master/00-entry/SKILL.md", r"(\d+) 个深层认知模型的集合首页"),
    ("xuan-master/00-entry/SKILL.md", r"模型数量\*\*: (\d+)"),
    ("xuan-master/00-entry/SKILL.md", r"(\d+) 个模型按\*\*三大分类"),
    ("xuan-master/00-entry/SKILL.md", r"看完所有 (\d+) 个"),
    ("xuan-master/00-entry/SKILL.md", r"提供元认知与 (\d+) 个深层模型"),
    ("archon/enabled/SKILL.md", r"(\d+) 个深层认知模型"),
    ("archon/interview/SKILL.md", r"(\d+) 个深层认知模型"),
    ("docs/OPENCLAW_INSTALL.md", r"(\d+)-model cognition core"),
    ("docs/HERMES_INSTALL.md", r"(\d+)-model cognition core"),
    ("install/hermes-chat-install/SKILL.md", r"(\d+)-model cognition core"),
]

SCENE_COUNT_SPECS = [
    ("AGENTS.md", r"(\d+) scene combinations"),
    ("AGENTS.md", r"all (\d+) scene combinations"),
    ("AGENTS.md", r"catalog \+ (\d+) scene combos"),
    ("xuan-master/00-entry/SKILL.md", r"场景组合\*\*: (\d+)"),
    ("xuan-master/00-entry/SKILL.md", r"场景推荐（(\d+) 个场景）"),
    ("xuan-master/00-entry/SKILL.md", r"\| 场景组合 \| (\d+)"),
    ("archon/enabled/SKILL.md", r"(\d+) 个场景表"),
    ("archon/enabled/SKILL.md", r"(\d+) 个场景中精选"),
    ("archon/enabled/references/problem-diagnosis-guide.md", r"(\d+) 个场景中没有精确匹配"),
]


class ModelCountTests(unittest.TestCase):
    def test_every_doc_matches_real_model_count(self) -> None:
        expected = _model_dir_count()
        failures: list[str] = []
        for rel, pattern in MODEL_COUNT_SPECS:
            matches = _all_matches(_read(rel), pattern)
            if not matches:
                failures.append(f"{rel}: no match for {pattern!r}")
            for value in matches:
                if int(value) != expected:
                    failures.append(f"{rel}: claims {value} models, expected {expected}")
        self.assertEqual(failures, [], "Model-count drift:\n  " + "\n  ".join(failures))


class SceneCountTests(unittest.TestCase):
    def test_every_doc_matches_real_scene_count(self) -> None:
        expected = _scene_row_count()
        failures: list[str] = []
        for rel, pattern in SCENE_COUNT_SPECS:
            matches = _all_matches(_read(rel), pattern)
            if not matches:
                failures.append(f"{rel}: no match for {pattern!r}")
            for value in matches:
                if int(value) != expected:
                    failures.append(f"{rel}: claims {value} scenes, expected {expected}")
        self.assertEqual(failures, [], "Scene-count drift:\n  " + "\n  ".join(failures))


class VersionCoherenceTests(unittest.TestCase):
    def _frontmatter_version(self) -> str:
        text = CATALOG.read_text(encoding="utf-8")
        m = re.search(r"(?m)^version:\s*([\d.]+)", text)
        self.assertIsNotNone(m, "00-entry frontmatter has no version field")
        return m.group(1)

    def test_versions_agree_across_canonical_sources(self) -> None:
        agents = _all_matches(_read("AGENTS.md"), r"Version:\s*([\d.]+)")
        body = _all_matches(_read("xuan-master/00-entry/SKILL.md"), r"版本\*\*: ([\d.]+)")
        fm = self._frontmatter_version()
        self.assertTrue(agents, "AGENTS.md has no 'Version:' line")
        self.assertTrue(body, "00-entry body has no '版本' headline")
        self.assertEqual(agents[0], fm, f"AGENTS.md Version {agents[0]!r} != 00-entry frontmatter {fm!r}")
        self.assertEqual(body[0], fm, f"00-entry body 版本 {body[0]!r} != frontmatter {fm!r}")


class LinkIntegrityTests(unittest.TestCase):
    def _iter_markdown_files(self):
        for path in REPO_ROOT.rglob("*.md"):
            rel = path.relative_to(REPO_ROOT).as_posix()
            if rel.startswith(".aries_harness/"):
                continue  # historical harness artifacts, not shipped docs
            yield path

    def test_no_broken_internal_markdown_links(self) -> None:
        link_re = re.compile(r"\]\(([^)]+\.md)(?:\s+\"[^\"]*\")?\)")
        broken: list[str] = []
        for path in self._iter_markdown_files():
            text = path.read_text(encoding="utf-8")
            for m in link_re.finditer(text):
                target = m.group(1)
                if target.startswith(("http://", "https://", "#")):
                    continue
                dest = target.split("#", 1)[0]
                resolved = (path.parent / dest).resolve()
                if not resolved.exists():
                    broken.append(f"{path.relative_to(REPO_ROOT)}: -> {target}")
        self.assertEqual(broken, [], "Broken internal .md links:\n  " + "\n  ".join(broken))

    def test_no_nnn_placeholder_links(self) -> None:
        # Flag NNN only when it appears inside a markdown link target — that is
        # the defect (a rendered-but-broken link). Bare "NNN" in prose or code
        # spans describing a naming convention is legitimate.
        link_with_nnn = re.compile(r"\]\([^)]*NNN[^)]*\)")
        offenders: list[str] = []
        for path in self._iter_markdown_files():
            text = path.read_text(encoding="utf-8")
            if link_with_nnn.search(text):
                offenders.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual(offenders, [], "Placeholder links remain:\n  " + "\n  ".join(offenders))


class ScriptHealthTests(unittest.TestCase):
    def test_optimization_scripts_compile(self) -> None:
        # This would have caught the full_audit.py SyntaxError before it landed.
        for rel in ("optimization/scripts/full_audit.py", "archon/enabled/scripts/model-selector.py"):
            py_compile.compile(str(REPO_ROOT / rel), doraise=True)

    def test_model_selector_emits_loadable_dirs(self) -> None:
        # Import the hyphen-named module via importlib.
        spec = importlib.util.spec_from_file_location(
            "model_selector", REPO_ROOT / "archon" / "enabled" / "scripts" / "model-selector.py"
        )
        self.assertIsNotNone(spec and spec.loader)
        module = importlib.util.module_from_spec(spec)
        sys.modules["model_selector"] = module
        spec.loader.exec_module(module)  # type: ignore[union-attr]

        for problem in (
            "项目延期了，团队没动力",
            "我要做量化回测和交易复盘",
            "系统架构设计",
            "AI agent 元认知反思",
        ):
            result = module.diagnose(problem)
            self.assertEqual(result["status"], "match", f"no scene for {problem!r}")
            self.assertEqual(
                result.get("unresolved_models"), [],
                f"{problem!r}: unresolved model numbers {result.get('unresolved_models')}",
            )
            for rel_dir in result["model_dirs"]:
                self.assertTrue(
                    (XUAN_MASTER / rel_dir).is_dir(),
                    f"{problem!r}: model-selector emitted non-existent dir xuan-master/{rel_dir}",
                )

    def test_installer_payload_version_canonical(self) -> None:
        # The installer must source the payload version from 00-entry frontmatter
        # (the canonical source), not from a regex over AGENTS.md.
        sys.path.insert(0, str(REPO_ROOT))
        try:
            from init.synapse_cli.installer import _source_payload_version  # type: ignore
        finally:
            sys.path.pop(0)
        version = _source_payload_version(REPO_ROOT)
        self.assertEqual(version, self._frontmatter_version(),
                         f"installer sourced version {version!r}, expected 00-entry frontmatter value")

    def _frontmatter_version(self) -> str:
        text = CATALOG.read_text(encoding="utf-8")
        return re.search(r"(?m)^version:\s*([\d.]+)", text).group(1)


class I18nAndHarnessTests(unittest.TestCase):
    """P2-10: a declared i18n contract and a machine-readable audit output that
    wires the optimization loop into the harness feedback path."""

    def test_i18n_contract_doc_states_the_rules(self) -> None:
        doc = REPO_ROOT / "docs" / "I18N.md"
        self.assertTrue(doc.exists(), "docs/I18N.md should declare the i18n contract")
        text = doc.read_text(encoding="utf-8")
        # model numbers are the cross-language lingua franca
        self.assertIn("lingua franca", text.lower() + " " + text)
        self.assertTrue(
            "model numbers" in text.lower() or "model *numbers*" in text or "编号" in text,
            "i18n contract must state that model numbers are the cross-language reference",
        )
        # language placement is declared for both surfaces
        self.assertIn("Simplified Chinese", text)
        self.assertIn("English", text)

    def test_full_audit_json_emits_machine_readable_payload(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "optimization" / "scripts" / "full_audit.py"), "--json"],
            capture_output=True, text=True, check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["total_models"], _model_dir_count())
        self.assertEqual(len(payload["models"]), _model_dir_count())
        self.assertIsInstance(payload["priority_findings"], list)
        for model in payload["models"]:
            self.assertIn("num", model)
            self.assertIn("chars", model)


if __name__ == "__main__":
    unittest.main()
