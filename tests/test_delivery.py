import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import install
import package_cli as package


class Delivery(unittest.TestCase):
    def test_reproducible_bundle_without_git(self):
        meta = package.metadata()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / package.OUTPUT
            package.build(path, meta)
            original = path.read_bytes()
            package.build(path, meta)
            self.assertEqual(path.read_bytes(), original)
            with zipfile.ZipFile(path) as archive:
                archive.extractall(root)
            with patch.object(install, "HERE", Path(root)), patch.object(
                    install.subprocess, "check_output", side_effect=AssertionError):
                files = install.release(meta["tag"], meta["commit"], True)
                self.assertIn("lifecycle/cli.py", files)
                self.assertNotIn("bundle.json", files)
                with self.assertRaises(ValueError):
                    install.release(meta["tag"], "0" * 40, True)
                with self.assertRaises(ValueError):
                    install.release("v0.0.0", meta["commit"], True)

    def test_incomplete_package(self):
        meta = package.metadata()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / package.OUTPUT
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("bundle.json", json.dumps(meta))
            with self.assertRaises(ValueError):
                package.smoke(path, meta)
