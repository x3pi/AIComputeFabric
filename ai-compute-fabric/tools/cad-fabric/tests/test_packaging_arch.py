"""Consistency checks between env_check.REQUIRED, pyproject.toml optional dependencies, and Windows/Linux packaging scripts."""
import os
import subprocess
import sys
import unittest

try:
    import tomllib
except ImportError:  # pragma: no cover - Python < 3.11
    tomllib = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PackagingArchParityTests(unittest.TestCase):
    @unittest.skipIf(tomllib is None, "needs Python 3.11+ tomllib")
    def test_pyproject_arch_extras_cover_env_check_required(self):
        from cadfabric.arch.env_check import REQUIRED

        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
            data = tomllib.load(f)
        opt = data["project"]["optional-dependencies"]
        arch_reqs = set(opt.get("arch") or [])
        arch_full_reqs = set(opt.get("arch-full") or [])

        hard_pips = {pip for _mod, pip, _why, hard in REQUIRED if hard}
        all_pips = {pip for _mod, pip, _why, _hard in REQUIRED}

        self.assertTrue(hard_pips.issubset(arch_reqs), f"missing in [arch]: {hard_pips - arch_reqs}")
        self.assertTrue(all_pips.issubset(arch_full_reqs), f"missing in [arch-full]: {all_pips - arch_full_reqs}")

    def test_bundle_scripts_syntax_and_arch_wheels_flag(self):
        win_build = os.path.join(ROOT, "packaging", "build_windows_bundle.sh")
        lin_build = os.path.join(ROOT, "packaging", "build_linux_bundle.sh")
        for p in (win_build, lin_build):
            r = subprocess.run(["bash", "-n", p], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"bash -n failed for {p}: {r.stderr}")

        win_txt = open(win_build, encoding="utf-8").read()
        self.assertIn("ARCH_WHEELS", win_txt)
        self.assertIn("arch-wheelhouse", win_txt)

    def test_windows_installer_supports_with_arch_and_online(self):
        ps1 = open(os.path.join(ROOT, "packaging", "windows", "install.ps1"), encoding="utf-8").read()
        self.assertIn("$WithArch", ps1)
        self.assertIn("$Online", ps1)
        self.assertIn("arch-wheelhouse", ps1)
        self.assertIn("'arch', 'setup', '--install'", ps1)


if __name__ == "__main__":
    unittest.main()
