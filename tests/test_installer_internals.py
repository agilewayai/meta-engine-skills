"""Unit tests for installer internals: frontmatter guard, orphan pruning, and
failure rollback. These exercise the functions directly (faster and more
targeted than driving the CLI through a subprocess)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from init.synapse_cli.installer import (  # noqa: E402
    OPENCLAW_NATIVE_SKILL_NAMES,
    _openclaw_skill_text,
    apply_plan,
    build_plan,
)
from init.synapse_cli.adapters import get_adapter  # noqa: E402


class OpenclawFrontmatterGuardTests(unittest.TestCase):
    def test_prepends_frontmatter_when_source_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "SKILL.md"
            src.write_text("# No frontmatter here\nbody\n", encoding="utf-8")
            out = _openclaw_skill_text(src, "xuan-master")
            expected = OPENCLAW_NATIVE_SKILL_NAMES["xuan-master"]
            self.assertTrue(out.startswith("---\n"))
            self.assertIn(f"name: {expected}", out)
            self.assertIn("# No frontmatter here", out)
            # a downstream verify would now find the expected name
            self.assertIn(f"name: {expected}", out.split("---\n", 2)[1])

    def test_rewrites_name_in_place_when_frontmatter_present(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "SKILL.md"
            src.write_text("---\nname: xuan-master\ndescription: x\n---\nbody\n", encoding="utf-8")
            out = _openclaw_skill_text(src, "xuan-master")
            self.assertIn("name: xuan_master", out)
            # replaced, not duplicated
            self.assertEqual(out.count("name: xuan_master"), 1)
            self.assertNotIn("name: xuan-master\n", out)


class PruneOrphansTests(unittest.TestCase):
    def test_update_removes_orphans_but_keeps_legit_payload(self) -> None:
        adapter = get_adapter("generic")
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "host"

            first = apply_plan(REPO_ROOT, build_plan(REPO_ROOT, adapter, str(target), "copy"))
            self.assertEqual("installed", first["status"])
            install_root = Path(first["install_root"])

            # plant stale artifacts inside a managed payload dir, simulating a
            # model dir / file that was removed upstream
            orphan_dir = install_root / "xuan-master" / "999-orphan-removed"
            orphan_dir.mkdir()
            (orphan_dir / "SKILL.md").write_text("ghost", encoding="utf-8")
            orphan_file = install_root / "xuan-master" / "ghost.md"
            orphan_file.write_text("ghost", encoding="utf-8")

            plan = build_plan(REPO_ROOT, adapter, str(target), "copy")
            self.assertEqual("update", plan["install_mode"])
            result = apply_plan(REPO_ROOT, plan)

            self.assertEqual("installed", result["status"])
            self.assertFalse(orphan_dir.exists(), "orphan dir should be pruned")
            self.assertFalse(orphan_file.exists(), "orphan file should be pruned")
            pruned = [Path(p).as_posix() for p in result["pruned"]]
            self.assertTrue(any("999-orphan-removed" in p for p in pruned))
            self.assertTrue(any("ghost.md" in p for p in pruned))
            # a real model dir survives the prune
            self.assertTrue((install_root / "xuan-master" / "001-layered-architecture").is_dir())


class ApplyPlanRollbackTests(unittest.TestCase):
    def test_mid_install_failure_records_failed_manifest_and_returns_failed(self) -> None:
        adapter = get_adapter("generic")
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "host"
            plan = build_plan(REPO_ROOT, adapter, str(target), "copy")
            # sabotage one copy op so _copy_path raises mid-loop
            for op in plan["operations"]:
                if op["action"] == "copy" and op["destination"].endswith("LICENSE"):
                    op["source"] = str(Path(d) / "does-not-exist")

            result = apply_plan(REPO_ROOT, plan)

            self.assertEqual("failed", result["status"])
            self.assertIn("operations", result)
            manifest_path = Path(result["install_root"]) / "synapseos-install-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual("failed", manifest["status"])
            self.assertIn("error", manifest)
            self.assertEqual(manifest["applied_operations"], result["operations"])


class DoctorInitStateTests(unittest.TestCase):
    """P1-7: doctor must consume the .synapseos/state.json that `init` writes."""

    def test_read_init_state_reads_metadata_file(self) -> None:
        from init.synapse_cli.main import _read_init_state
        with tempfile.TemporaryDirectory() as d:
            md = Path(d)
            self.assertIsNone(_read_init_state(md))  # absent -> None
            (md / "state.json").write_text(
                json.dumps({"synapse_cli_version": "9.9.9", "initialized_at": "X"}), encoding="utf-8"
            )
            state = _read_init_state(md)
            self.assertIsNotNone(state)
            self.assertEqual(state["synapse_cli_version"], "9.9.9")

    def test_read_init_state_returns_none_on_invalid_json(self) -> None:
        from init.synapse_cli.main import _read_init_state
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "state.json").write_text("{not json", encoding="utf-8")
            self.assertIsNone(_read_init_state(Path(d)))


if __name__ == "__main__":
    unittest.main()
