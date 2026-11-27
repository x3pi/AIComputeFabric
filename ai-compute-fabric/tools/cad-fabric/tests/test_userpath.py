import contextlib, io, os, shutil, tempfile, unittest
from unittest import mock

from cadfabric import userpath


@unittest.skipIf(os.name == "nt", "POSIX folders")
class MenuLaunch(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.home, True)

    def tool(self, folder, name):
        d = os.path.join(self.home, folder); os.makedirs(d, exist_ok=True); p = os.path.join(d, name)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(p, 0o755)
        return p

    def test_tools_in_the_users_folders_are_found_and_system_ones_stay_first(self):
        mine = self.tool(".local/bin", "claude"); self.tool(".local/bin", "sh")
        env = {"PATH": "/usr/bin:/bin"}
        self.assertIsNone(shutil.which("claude", path=env["PATH"]))
        userpath.extend(env, self.home, "linux")
        self.assertEqual(shutil.which("claude", path=env["PATH"]), mine)
        self.assertEqual(shutil.which("sh", path=env["PATH"]), shutil.which("sh", path="/usr/bin:/bin"))
        once = env["PATH"]
        self.assertEqual(userpath.extend(env, self.home, "linux"), []); self.assertEqual(env["PATH"], once)

    def test_newest_node_comes_first_and_missing_folders_are_not_added(self):
        for v in ("v9.1.0", "v20.18.3", "v24.12.0"):
            self.tool(".nvm/versions/node/%s/bin" % v, "node")
        env = {"PATH": "/nowhere"}
        added = userpath.extend(env, self.home, "linux")
        self.assertEqual([a.split(os.sep)[-2] for a in added], ["v24.12.0", "v20.18.3", "v9.1.0"])

    def test_windows_is_left_alone(self):
        self.tool(".local/bin", "claude"); env = {"PATH": "C:\\x"}
        self.assertEqual(userpath.extend(env, self.home, "win32"), []); self.assertEqual(env["PATH"], "C:\\x")

    def test_every_command_extends_the_path(self):
        from cadfabric import cli
        with mock.patch.object(userpath, "extend") as ex, contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            cli.main(["--version"])
        ex.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
