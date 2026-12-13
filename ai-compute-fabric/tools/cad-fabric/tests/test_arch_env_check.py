"""The architecture environment check must tell the truth: a library that does not import is reported, hard ones fail the exit code."""
import io, os, sys, unittest
from unittest import mock

from cadfabric.arch import env_check as E


class Check(unittest.TestCase):
    def test_this_interpreter_is_judged_by_real_imports(self):
        rep = E.check(py=sys.executable, blender="")
        names = {r["module"]: r for r in rep["modules"]}
        self.assertEqual(set(names), {m for m, *_ in E.REQUIRED})
        for m, r in names.items():                                      # agrees with a direct import in this very interpreter
            try:
                __import__(m)
                direct = True
            except Exception:  # noqa: BLE001
                direct = False
            self.assertEqual(r["ok"], direct, m)
        self.assertEqual(rep["ok_hard"], not rep["missing_hard"])

    def test_missing_hard_module_fails_and_optional_only_warns(self):
        def fake(py, timeout=None):
            return {m: ({"ok": False, "error": "ModuleNotFoundError: x"} if m in bad else {"ok": True, "version": "1"}) for m, *_ in E.REQUIRED}
        for bad, hard_ok, all_ok, rc in ((set(), True, True, 0), ({"ortools"}, True, False, 0), ({"shapely"}, False, False, 1), ({"shapely", "ortools"}, False, False, 1)):
            with mock.patch.object(E, "probe", fake):
                rep = E.check(py="x", blender="/b")
            out = io.StringIO()
            self.assertEqual(E.report(rep, line=lambda s: out.write(s + "\n")), rc, bad)
            self.assertEqual((rep["ok_hard"], rep["ok_all"]), (hard_ok, all_ok), bad)
            self.assertEqual("arch setup --install" in out.getvalue(), not hard_ok, bad)

    def test_no_python_found_is_a_failure_with_the_fix_named(self):
        with mock.patch("cadfabric.arch.sandbox.local_arch_python", lambda: None), mock.patch.dict(os.environ, {"CADFABRIC_ARCH_PYTHON": ""}), \
                mock.patch.object(E, "default_target", lambda: "/nonexistent/zz"):
            rep = E.check(blender="")
        self.assertIsNone(rep["python"])
        self.assertFalse(rep["ok_hard"])
        out = io.StringIO()
        self.assertEqual(E.report(rep, line=lambda s: out.write(s + "\n")), 1)
        self.assertIn("arch setup --install", out.getvalue())

    def test_blender_missing_is_only_a_warning(self):
        with mock.patch.object(E, "probe", lambda py, timeout=None: {m: {"ok": True, "version": "1"} for m, *_ in E.REQUIRED}):
            rep = E.check(py="x", blender="")
        out = io.StringIO()
        self.assertEqual(E.report(rep, line=lambda s: out.write(s + "\n")), 0)
        self.assertIn("WARN", out.getvalue())

    def test_a_broken_probe_is_reported_not_raised(self):
        with mock.patch.object(E, "probe", mock.Mock(side_effect=RuntimeError("boom"))):
            rep = E.check(py="x", blender="")
        self.assertFalse(rep["ok_hard"])
        self.assertTrue(all("probe" in r["error"] for r in rep["modules"]))

    def test_install_offline_uses_the_wheelhouse_and_never_the_network(self):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(E.subprocess, "run", run), mock.patch.object(E, "check", lambda py=None, blender=None: {"ok_hard": True}), \
                mock.patch("os.path.isfile", lambda p: str(p).replace("\\", "/").endswith("/bin/python")):
            E.install(target="/t", wheelhouse="/wh")
        pip = [c for c in calls if "pip" in c][0]
        self.assertIn("--no-index", pip)
        self.assertEqual(pip[pip.index("--find-links") + 1], os.path.abspath("/wh"))
        self.assertEqual(len([a for a in pip if ">=" in a]), len(E.REQUIRED))

    def test_install_failure_raises_with_pip_output(self):
        with mock.patch.object(E.subprocess, "run", lambda c, **k: mock.Mock(returncode=1, stdout="", stderr="no matching distribution")), mock.patch("os.path.isfile", lambda p: str(p).replace("\\", "/").endswith("/bin/python")):
            with self.assertRaises(RuntimeError) as cm:
                E.install(target="/t")
        self.assertIn("no matching distribution", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
