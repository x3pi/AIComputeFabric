"""The Stop button ends an advisor command line at once, with whatever it started."""
import os, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock
from cadfabric import advisors, planners, proc

CHILD = "import subprocess,sys,time\np=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\nopen(sys.argv[1],'w').write(str(p.pid))\ntime.sleep(60)\n"
SLEEP = "import time; time.sleep(60)"


def alive(pid):
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            return f.read().rsplit(b")", 1)[1].split()[0] != b"Z"
    except OSError:
        return False


def stop_when_running(count=1, delay=0.3):
    def go():
        for _ in range(500):
            if len(proc._running) >= count:
                break
            time.sleep(0.01)
        time.sleep(delay); proc.stop_all()
    t = threading.Thread(target=go, daemon=True); t.start()
    return t


class Run(unittest.TestCase):
    def test_an_ordinary_run_returns_like_subprocess_run(self):
        big = "x" * 3_000_000                                       # far more than a pipe holds, both ways
        r = proc.run([sys.executable, "-c", "import sys; d=sys.stdin.read(); print(len(d)); sys.stderr.write('e'*100000); sys.exit(3)"], input=big,
                     capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip(), len(r.stderr)), (3, "3000000", 100000))
        self.assertEqual(proc._running, {})

    def test_a_slow_reader_still_gets_all_its_input(self):
        r = proc.run([sys.executable, "-c", "import sys,time; time.sleep(0.8); print(len(sys.stdin.read()))"], input="y" * 2_000_000, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), "2000000")

    def test_stop_ends_it_at_once(self):
        stop_when_running(); t = time.time()
        with self.assertRaises(proc.Stopped):
            proc.run([sys.executable, "-c", SLEEP], text=True, timeout=60)
        self.assertLess(time.time() - t, 10); self.assertEqual(proc._running, {})

    def test_a_time_out_is_still_a_time_out(self):
        t = time.time()
        with self.assertRaises(subprocess.TimeoutExpired):
            proc.run([sys.executable, "-c", SLEEP], text=True, timeout=1)
        self.assertLess(time.time() - t, 10); self.assertEqual(proc._running, {})

    @unittest.skipUnless(os.path.isdir("/proc/self"), "reads /proc")
    def test_what_the_program_started_ends_with_it(self):
        for how in ("stop", "time-out"):
            with tempfile.TemporaryDirectory() as d:
                mark = os.path.join(d, "pid")
                if how == "stop":
                    stop_when_running(delay=1.0)
                t = time.time()
                with self.assertRaises(proc.Stopped if how == "stop" else subprocess.TimeoutExpired):
                    proc.run([sys.executable, "-c", CHILD, mark], text=True, timeout=60 if how == "stop" else 2)
                self.assertLess(time.time() - t, 10, how)
                with open(mark) as f:
                    pid = int(f.read())
                for _ in range(100):
                    if not alive(pid):
                        break
                    time.sleep(0.02)
                self.assertFalse(alive(pid), how)


class AdvisorsStop(unittest.TestCase):
    """Every way an advisor program is launched answers the Stop button."""

    def check(self, call):
        stop_when_running(); t = time.time()
        out = call()
        self.assertLess(time.time() - t, 15)
        self.assertEqual((out[0], out[1]), ("", "stopped by user"))
        self.assertEqual(proc._running, {})

    def fake_argv(self, tail=()):
        return mock.patch.object(advisors, "cli_argv", lambda a, cfg, cwd, skills=False: ([sys.executable, "-c", SLEEP, *tail], False))

    def test_antigravity(self):
        with self.fake_argv():
            self.check(lambda: advisors.ask_metered({"type": "cli", "preset": "agy"}, "hi", {}, 60))

    def test_claude(self):
        with self.fake_argv(("--tools", "")):
            self.check(lambda: advisors.ask_metered({"type": "cli", "preset": "claude"}, "hi", {}, 60))

    def test_codex_with_progress_events(self):
        with self.fake_argv(("-",)):
            self.check(lambda: advisors.ask({"id": "codex", "type": "cli", "preset": "codex"}, "hi", {}, 60))

    def test_a_custom_command(self):
        with self.fake_argv():
            self.check(lambda: advisors.ask({"id": "mine", "type": "cli", "preset": "custom"}, "hi", {}, 60))

    def test_the_built_in_codex(self):
        real = proc.run
        with mock.patch.object(planners, "find_codex", lambda cfg: "codex"), \
             mock.patch.object(planners.proc, "run", lambda argv, **kw: real([sys.executable, "-c", SLEEP], **kw)):
            self.check(lambda: planners.ask_codex("hi", {}, 60))


if __name__ == "__main__":
    unittest.main()
