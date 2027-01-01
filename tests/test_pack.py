from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check


class PackInput(unittest.TestCase):
    def test_absent_and_empty_skills_dir_are_not_green(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for exists in (False, True):
                if exists:
                    (root / "skills").mkdir()
                run = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/check.py"), "check", "--root", temp],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 1)
                self.assertNotIn("Traceback", run.stderr)

    def test_reference_to_missing_target_skill_file(self):
        pack = check._pack(check.CLEAN + "\n- `broken-target` §2\n")
        pack["broken-target"] = {"missing": True}
        errors, _ = check.check(pack)
        self.assertTrue(any("broken-target §2" in e for e in errors))
        self.assertTrue(any("SKILL.md 不存在" in e for e in errors))

    def test_self_reference_must_resolve_too(self):
        good = check._pack(check.CLEAN + "\n- `sample` §2\n")
        bad = check._pack(check.CLEAN + "\n- `sample` §999\n")
        self.assertFalse(check.check(good)[0])
        self.assertTrue(any("sample §999" in e for e in check.check(bad)[0]))
