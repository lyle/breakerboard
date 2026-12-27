"""The minor release must keep cache keys and contributor notes in sync."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile


class ReleaseTests(unittest.TestCase):
    def test_minor_release_rehearsal(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            for name in ("custom_components", "scripts"):
                shutil.copytree(root / name, target / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("README.md", "CHANGELOG.md", "package.json"):
                shutil.copyfile(root / name, target / name)
            source_version = json.loads((target / "package.json").read_text())["version"]
            major, minor, _ = map(int, source_version.split("."))
            version = f"{major}.{minor+1}.0"
            result = subprocess.run([sys.executable, str(target / "scripts/bump_version.py"), "minor"],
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
