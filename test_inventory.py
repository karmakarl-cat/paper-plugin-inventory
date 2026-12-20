import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from plugin_inventory import inventory


class InventoryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def jar(self, name, **entries):
        with zipfile.ZipFile(self.root / name, "w") as archive:
            for path, text in entries.items():
                archive.writestr(path, text)

    def test_missing_dependency_command_overlap_and_alias_provider(self):
        self.jar("alpha.jar", **{"plugin.yml": "name: Alpha\nversion: 1.0\nprovides: [Bridge]\n"
                                 "commands:\n  tools:\n    aliases: [to]\n"})
        self.jar("beta.jar", **{"plugin.yml": "name: Beta\nversion: '2.0'\ndepend: [Bridge, Missing]\n"
                                "softdepend: [Ignored]\ncommands:\n  to:\n"})
        report = inventory(self.root)
        self.assertEqual(report["issues"], [
            {"type": "missing-required-plugin", "jar": "beta.jar", "name": "Missing"},
            {"type": "command-overlap", "name": "to", "jars": ["alpha.jar", "beta.jar"]},
        ])
        self.assertEqual(report["plugins"][1]["optional"], ["Ignored"])

    def test_modern_descriptor_precedence_and_required_flags(self):
        self.jar("modern.jar", **{
            "plugin.yml": "name: Old\nversion: 9\ncommands:\n  unused:\n",
            "paper-plugin.yml": "name: Modern\nversion: 1\ndependencies:\n  bootstrap:\n"
                                "    Bootstrap:\n      required: false\n"
                                "  server:\n    Service:\n      required: true\n",
        })
        report = inventory(self.root)
        self.assertEqual(report["plugins"][0]["name"], "Modern")
        self.assertEqual(report["plugins"][0]["commands"], [])
        self.assertEqual(report["issues"][0]["name"], "Service")

    def test_corrupted_archive_and_invalid_yaml_are_reported(self):
        self.jar("alias.jar", **{"plugin.yml": "name: Alpha\nversion: &value [*value]\n"})
        self.jar("duplicate.jar", **{"plugin.yml": "name: Alpha\nname: Beta\nversion: 1"})
        (self.root / "bad.jar").write_bytes(b"fixture")
        report = inventory(self.root)
        self.assertEqual(report["plugins"], [])
        self.assertEqual({issue["jar"] for issue in report["issues"]}, {"alias.jar", "duplicate.jar", "bad.jar"})

    def test_cli_has_json_and_does_not_extract_entries(self):
        self.jar("valid.jar", **{"plugin.yml": "name: Sample\nversion: 2\n", "files/trap.txt": "sample"})
        result = subprocess.run([sys.executable, "-m", "plugin_inventory", str(self.root)],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["plugins"][0]["archive"], "valid.jar")
        self.assertEqual([path.name for path in self.root.iterdir()], ["valid.jar"])
