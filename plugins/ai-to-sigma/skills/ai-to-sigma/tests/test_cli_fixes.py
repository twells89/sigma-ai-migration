"""Regression tests for fixes the orchestrator applied to shared scripts in testing round 1."""
import subprocess
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]


class ValidateManifestHelp(unittest.TestCase):
    def test_help_prints_usage_not_file_error(self):
        for flag in ("--help", "-h"):
            r = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate-manifest.py"), flag],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Usage", r.stdout)
            self.assertNotIn("unreadable JSON", r.stdout)


if __name__ == "__main__":
    unittest.main()
