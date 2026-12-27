"""Release versions, opt-in beta gating, version/cache parity and ZIP integrity."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from scripts.bump_version import next_version
from scripts.release_plan import release_mode


class ReleaseTests(unittest.TestCase):
    def test_ordinary_release_and_holds(self):
        args = ("0.4.3", "v0.4.3", "workflow_run", True, True)
        self.assertEqual(release_mode(*args, ""), "bump")
        self.assertEqual(release_mode(*args, "[skip release]"), "hold")
        self.assertEqual(release_mode("0.4.3", "v0.4.3", "workflow_run", False, True, ""), "hold")
        self.assertEqual(release_mode("0.4.3", "v0.4.3", "workflow_run", True, False, ""), "hold")

    def test_beta_requires_checked_marker_and_never_auto_promotes(self):
        args = ("0.5.0-beta.1", "v0.4.3", "workflow_run", True, True)
        self.assertEqual(release_mode(*args, "[publish beta] [skip release]"), "beta")
        self.assertEqual(release_mode(*args, "[skip release]"), "hold")
        self.assertEqual(release_mode("0.5.0-beta.1", "v0.4.3", "workflow_run", False, True, "[publish beta]"), "hold")
        for event in ("workflow_run", "workflow_dispatch"):
            for version in ("0.5.0-beta.1", "0.5.0"):
                self.assertEqual(release_mode(version, "v0.5.0-beta.1", event, True, True, ""), "hold")
        self.assertEqual(release_mode("0.5.0-beta.2", "v0.5.0-beta.1", "workflow_run", True, True, "[publish beta]"), "beta")
        self.assertEqual(release_mode("0.5.0", "v0.5.0-beta.1", "workflow_run", True, True, "[publish stable]"), "stable")
        with self.assertRaises(ValueError):
            release_mode("0.5.0", "v0.4.3", "workflow_run", True, True, "[publish stable]")
        with self.assertRaises(ValueError):
            release_mode("0.5.0", "v0.4.3", "workflow_run", True, True, "[publish beta]")
        with self.assertRaises(ValueError):
            release_mode("0.4.3-beta.1", "v0.4.3", "workflow_run", True, True, "[publish beta]")
        with self.assertRaises(ValueError):
            release_mode("0.5.0-beta.1", "v0.5.0-beta.2", "workflow_run", True, True, "[publish beta]")

    def test_beta_version_bumps(self):
        self.assertEqual(next_version("0.4.3", "0.5.0-beta.1"), "0.5.0-beta.1")
        self.assertEqual(next_version("0.5.0-beta.1", "0.5.0-beta.2"), "0.5.0-beta.2")
        self.assertEqual(next_version("0.5.0-beta.1", "stable"), "0.5.0")
        with self.assertRaises(SystemExit):
            next_version("0.5.0-beta.1", "patch")

    def test_release_rehearsal(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            for name in ("custom_components", "scripts"):
                shutil.copytree(root / name, target / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("README.md", "CHANGELOG.md", "package.json"):
                shutil.copyfile(root / name, target / name)
            source_version = json.loads((target / "package.json").read_text())["version"]
            if "-beta." in source_version:
                bump = "stable"
                version = source_version.split("-", 1)[0]
            else:
                major, minor, _ = map(int, source_version.split("."))
                bump = version = f"{major}.{minor+1}.0-beta.1"
            result = subprocess.run([sys.executable, str(target / "scripts/bump_version.py"), bump],
                                    cwd=target, capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.strip(), version)
            integration = target / "custom_components/breakerboard"
            self.assertEqual(json.loads((integration / "manifest.json").read_text())["version"], version)
            self.assertEqual(json.loads((target / "package.json").read_text())["version"], version)
            self.assertIn(f'VERSION = "{version}"', (integration / "const.py").read_text())
            for file, count in (("breakerboard.js", 3), ("media.js", 1)):
                text = (integration / "frontend" / file).read_text()
                self.assertEqual(text.count(f"?v={version}"), count)
                self.assertNotIn(f"?v={source_version}", text)
            changelog = (target / "CHANGELOG.md").read_text()
            self.assertNotIn("## Unreleased", changelog)
            self.assertIn(f"## {version}", changelog)
            self.assertIn("@lyle", changelog)
            subprocess.run([sys.executable, str(target / "scripts/package_release.py")],
                           cwd=target, check=True, capture_output=True)
            with zipfile.ZipFile(target / "dist" / f"breakerboard-{version}.zip") as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(json.loads(z.read("custom_components/breakerboard/manifest.json"))["version"], version)
                self.assertIn("custom_components/breakerboard/frontend/core.js", z.namelist())
