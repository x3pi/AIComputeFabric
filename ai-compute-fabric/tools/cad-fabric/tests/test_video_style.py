"""The video of a built model is set up from a person's own words, for any product: the words become a checked style,
kept per project; what moves is found in the model; housings that hide moving parts become see-through."""
import json, os, shutil, tempfile, unittest

from cadfabric.mech import commands, video

LABELS = ["CRANKCASE_L", "CRANKCASE_R", "PISTON", "CRANKSHAFT", "VALVE_IN", "VALVE_EX", "BRACKET"]


class Words(unittest.TestCase):
    def test_a_video_message_carries_the_words_for_its_look(self):
        self.assertEqual(commands.video_words("xuất video"), "")
        self.assertEqual(commands.video_words("Xuất video: vỏ trong suốt, mặt cắt dọc nhé"), "vỏ trong suốt, mặt cắt dọc")
        self.assertEqual(commands.command("xuất video vỏ trong suốt"), "")             # words: read by the local model first
        self.assertIsNone(commands.video_words("sửa video cò mổ"))
        self.assertEqual(commands.command("tiếp tục"), "continue")

    def test_the_first_request_sent_again_is_recognised(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "request.md")
            self.assertFalse(commands.same_request("Thiết kế động cơ 125cc", path))
            with open(path, "w", encoding="utf-8") as f:
                f.write("Thiết kế động cơ  125cc.\n")
            self.assertTrue(commands.same_request("thiết kế động cơ 125cc", path))
            self.assertFalse(commands.same_request("Thiết kế động cơ 150cc", path))
        finally:
            shutil.rmtree(d)

    def test_the_local_models_answer_is_checked_and_merged_into_the_kept_style(self):
        asked = []

        def llm(system, user):
            asked.append(user)
            return 'ok ```json\n{"xray": ["CRANKCASE_*"], "hide": ["GEARBOX"], "colors": {"PISTON": "#ff0000", "VALVE_*": "red"},' \
                   ' "section": {"axis": "y", "at": 0}, "cycles": 2, "camera": {"orbit": false, "el": 120}}\n```'
        base = dict(video.DEFAULT, labels=["PISTON"])
        style, problems, beyond = video.from_words("vỏ trong suốt, cắt dọc, piston màu đỏ", LABELS, base, llm)
        self.assertEqual(beyond, "")
        self.assertIn("PISTON", asked[0]); self.assertIn("cắt dọc", asked[0])
        self.assertEqual(style["xray"], ["CRANKCASE_*"])
        self.assertEqual(style["hide"], [])                                   # no such part
        self.assertEqual(style["colors"], {"PISTON": "#ff0000"})              # "red" is not #rrggbb
        self.assertEqual(style["section"], {"axis": "y", "at": 0.0, "keep": "+", "parts": []})
        self.assertEqual((style["cycles"], style["camera"]["orbit"], style["camera"]["el"]), (2, False, 89))
        self.assertEqual(style["labels"], ["PISTON"])                         # untouched keys are kept
        self.assertEqual(len(problems), 2)

    def test_no_words_asks_nothing_and_a_garbled_answer_keeps_the_style(self):
        self.assertEqual(video.from_words("  ", LABELS, video.DEFAULT, None), (video.DEFAULT, [], ""))
        style, problems, _ = video.from_words("đẹp hơn", LABELS, video.DEFAULT, lambda s, u: "sorry")
        self.assertEqual(style, video.DEFAULT); self.assertEqual(len(problems), 1)

    def test_a_new_scene_is_named_for_the_design_assistant(self):
        style, problems, beyond = video.from_words("có cảnh rút piston ra", LABELS, video.DEFAULT,
                                                   lambda s, u: '{"focus": ["PISTON"], "beyond": "rút piston ra khỏi xi lanh"}')
        self.assertEqual((style["focus"], beyond), (["PISTON"], "rút piston ra khỏi xi lanh"))

    def test_a_style_is_kept_per_project(self):
        d = tempfile.mkdtemp()
        try:
            self.assertEqual(video.load(d), video.DEFAULT)
            style = video.normalize({"motion": None, "background": "#101010"})[0]
            video.save(d, style)
            self.assertEqual(video.load(d), style)
            self.assertIn("không chuyển động", video.describe(style))
        finally:
            shutil.rmtree(d)


class Motion(unittest.TestCase):
    def test_the_models_own_parameter_is_swept(self):
        src = 'def assemble(P):\n    th = float(P.get("CRANK_DEG", 0.0)) % 720\n'
        self.assertEqual(video.detect_motion(src), {"param": "CRANK_DEG", "from": 0.0, "to": 720.0, "steps": 72})
        self.assertEqual(video.detect_motion('a = P.get("LIFT_MM", 0)\nb = x % 720\n')["to"], 360.0)   # another number taken modulo 720
        self.assertIsNone(video.detect_motion("def assemble(P):\n    return {}\n"))
        self.assertEqual(video.resolve_motion({"motion": "auto"}, src)["param"], "CRANK_DEG")
        self.assertIsNone(video.resolve_motion({"motion": None}, src))
        m = video.normalize({"motion": {"param": "DOOR", "from": 0, "to": 90, "steps": 1000}})[0]["motion"]
        self.assertEqual(m, {"param": "DOOR", "from": 0.0, "to": 90.0, "steps": 240})
        self.assertEqual(video.normalize({"motion": {"param": "DOOR", "from": 5, "to": 5}})[1], ["motion: khoảng chạy rỗng"])

    def test_frames_follow_the_steps_cycles_or_the_asked_length(self):
        m = {"param": "A", "from": 0, "to": 720, "steps": 72}
        self.assertEqual(video.frames({"cycles": 2}, m), 144)
        self.assertEqual(video.frames({"cycles": 6, "seconds": 0}, {"steps": 240}), 1440)                # past 999: four-digit frame names
        self.assertEqual(video.frames({"seconds": 10}, m), 240)
        self.assertEqual(video.frames({}, None), 144)

    def test_only_still_parts_that_enclose_a_moving_one_turn_see_through(self):
        boxes = {"CASE": [0, 0, 0, 100, 100, 100], "PISTON": [40, 40, 40, 60, 60, 60], "BRACKET": [200, 0, 0, 220, 20, 20],
                 "SHAFT": [10, 10, 10, 90, 20, 20]}
        self.assertEqual(video.auto_xray(boxes, ["PISTON", "SHAFT"]), ["CASE"])
        self.assertEqual(video.auto_xray(boxes, []), [])



class LongRuns(unittest.TestCase):
    def test_the_sweep_is_cut_into_steps_and_kept_by_what_it_was_made_from(self):
        self.assertEqual(video.chunks(14, 6), [(0, 6), (6, 12), (12, 14)])
        m = {"param": "A", "from": 0, "to": 720, "steps": 72}
        k = video.sweep_key("model", m, "cadlib")
        self.assertEqual(k, video.sweep_key("model", dict(m), "cadlib"))
        for other in (video.sweep_key("model2", m, "cadlib"), video.sweep_key("model", dict(m, steps=36), "cadlib"), video.sweep_key("model", m, "cadlib2")):
            self.assertNotEqual(k, other)

    FAKE_SWEEP = r'''
import json, os, sys
os.makedirs("sweep", exist_ok=True); os.makedirs("made", exist_ok=True)
mode = sys.argv[1]
with open(os.environ["SWEEP_CALLS"], "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
if os.path.isfile(os.environ["SWEEP_CALLS"] + ".fail") and sys.argv[1] == "poses" and sys.argv[6] == "9":
    sys.exit("stopped")
if mode == "parts":
    open("made/ARM.brep", "w").write("x"); open("made/BASE.brep", "w").write("x")
elif mode == "poses":
    assert os.path.isfile("made/ARM.brep"), "parts not handed over"
    n, k0, k1 = int(sys.argv[5]), int(sys.argv[6]), int(sys.argv[7])
    for k in range(k0, k1):
        if k:
            assert os.path.isfile("sweep/sig_000.json"), "step 0 not handed over"
            open("sweep/ARM__%03d.stl" % k, "w").write("arm %d" % k)
        if not k:
            json.dump({"ARM": [0, 0, 0, 1, 1, 1], "BASE": [0, 0, 0, 9, 9, 9]}, open("sweep/boxes.json", "w"))
        json.dump({"ARM": "a%d" % k, "BASE": "b"}, open("sweep/sig_%03d.json" % k, "w"))
elif mode == "finish":
    n = int(sys.argv[5])
    missing = [k for k in range(n) if not os.path.isfile("sweep/sig_%03d.json" % k)]
    assert not missing, missing
    open("sweep/ARM__ref.stl", "w").write("ref")
    json.dump({"steps": n, "moving": ["ARM"], "files": {"ARM": ["ARM__ref.stl"] + ["ARM__%03d.stl" % k for k in range(1, n)]},
               "boxes": json.load(open("sweep/boxes.json"))}, open("sweep/index.json", "w"))
'''

    def test_the_steps_are_shared_out_over_several_sandboxes_and_gathered_in_one(self):
        from unittest import mock
        from cadfabric.mech import engine, sandbox
        made = []

        class Box(sandbox.LocalBox):
            def __init__(self, tag="x", **kw):
                super().__init__(tag, python=__import__("sys").executable); made.append(self)
        top = tempfile.mkdtemp()
        d, calls = os.path.join(top, "sweep"), os.path.join(top, "calls")
        go = lambda: engine._sweep(Box, [("cadlib.py", "")], "MODEL", {"param": "A", "from": 0, "to": 360, "steps": 14}, d,
                                   log=lambda m: None, key="K1")
        try:
            with mock.patch.object(video, "SWEEP_SCRIPT", self.FAKE_SWEEP), mock.patch.object(video, "SWEEP_CHUNK", 3), \
                    mock.patch.object(video, "SWEEP_BOXES", 3), mock.patch.object(engine.os, "cpu_count", return_value=20), \
                    mock.patch.dict(os.environ, SWEEP_CALLS=calls):
                open(calls + ".fail", "w").close()
                with self.assertRaises(RuntimeError):
                    go()                                                  # stopped at steps 9..11
                with self.assertRaises(RuntimeError):                     # another model: what was kept is not its own
                    engine._sweep(Box, [("cadlib.py", "")], "MODEL2", {"param": "A", "from": 0, "to": 360, "steps": 14}, d,
                                  log=lambda m: None, key="K2")
                self.assertEqual(open(calls).read().split("\n").count("parts"), 2)
                with self.assertRaises(RuntimeError):
                    go()                                                  # the first model again, stopped at the same place
                os.remove(calls + ".fail"); os.remove(calls)
                go()
                again = open(calls).read().split("\n")
            self.assertNotIn("parts", again)                              # nothing done before is done again
            self.assertEqual(sorted(l.split()[5] for l in again if l.startswith("poses")), ["9"])
            self.assertFalse(os.path.isdir(d + ".partial"))
            made.clear(); os.remove(calls)
            with mock.patch.object(video, "SWEEP_SCRIPT", self.FAKE_SWEEP), mock.patch.object(video, "SWEEP_CHUNK", 3), \
                    mock.patch.object(video, "SWEEP_BOXES", 3), mock.patch.object(engine.os, "cpu_count", return_value=20), \
                    mock.patch.dict(os.environ, SWEEP_CALLS=calls):
                go()
            self.assertEqual(len(made), 3)
            index = json.load(open(os.path.join(d, "index.json")))
            self.assertEqual(index["moving"], ["ARM"])
            self.assertTrue(all(os.path.isfile(os.path.join(d, f)) for f in index["files"]["ARM"]))     # every step's mesh came home
            self.assertTrue(all(not os.path.isdir(b.workdir) for b in made))                             # all closed
        finally:
            shutil.rmtree(top)

    def test_a_renderer_runs_as_long_as_it_makes_frames_and_is_stopped_when_it_stops(self):
        import sys, time
        from cadfabric.mech import engine
        d = tempfile.mkdtemp()
        try:
            busy = "import os, time\nfor i in range(4):\n    time.sleep(1.5); open(os.path.join(%r, 'f%%d' %% i), 'w').close()\nprint('done')" % d
            t = time.monotonic()
            rc, said = engine._run_watching_frames([sys.executable, "-c", busy], d, 4, log=lambda m: None)
            self.assertEqual((rc, said.strip()), (0, "done"))                 # 6 s in all, longer than the 4 s idle limit
            hung = "import time\ntime.sleep(60)"
            rc, said = engine._run_watching_frames([sys.executable, "-c", hung], d, 3, log=lambda m: None)
            self.assertEqual(rc, 124); self.assertIn("no new frame", said)
            self.assertLess(time.monotonic() - t, 30)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
