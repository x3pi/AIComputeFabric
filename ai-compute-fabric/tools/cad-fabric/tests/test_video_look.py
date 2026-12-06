"""The video look (see-through, cut, hidden parts) reaches a scripted TIMELINE video and the assistant's previews."""
import json, os, shutil, tempfile, unittest
from unittest import mock

from cadfabric.mech import agent, agent_tools, engine, video


class Look(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "out"))
        os.makedirs(os.path.join(self.d, "work"))
        with open(os.path.join(self.d, "out", "model.py"), "w") as f:
            f.write('def assemble(P):\n    a = P.get("CRANK_DEG", 0) % 720\n')
        open(os.path.join(self.d, "out", "stl.tar"), "w").close()

    def tearDown(self):
        shutil.rmtree(self.d)

    def meta(self, m):
        with open(os.path.join(self.d, "out", "meta.json"), "w") as f:
            json.dump(m, f)

    def render(self):
        """engine.animate up to Blender: -> (did it sweep the model, the meta Blender was given)."""
        def fake_sweep(box, helpers, src, motion, sweep_dir, log, key=None):
            os.makedirs(sweep_dir, exist_ok=True)
            self.swept = motion
            json.dump({"steps": motion["steps"], "key": key, "mats": {"PISTON": [[1]], "CHAIN": [[2]]},
                       "files": {"PISTON": ["p0.stl"], "SPRING_IN": ["s0.stl", "s1.stl"], "CHAIN": ["c0.stl"]}},
                      open(os.path.join(sweep_dir, "index.json"), "w"))
        with mock.patch.object(engine, "_sweep", side_effect=fake_sweep) as sweep, mock.patch.object(engine, "_run_watching_frames", return_value=(1, "stop here")) as run, \
                mock.patch.object(engine.os.path, "isfile", side_effect=lambda p: True if p == "/b" else os.path.exists(p)):
            with self.assertRaises(RuntimeError):
                engine.animate(self.d, "/b", "/f", None, log=lambda m: None, style=dict(video.DEFAULT, xray=["CRANKCASE_*"]))
        seen = {"meta": json.load(open(os.path.join(self.d, "out", "video_meta.json")))}
        self.env = run.call_args[1]["env"]["CADFABRIC_FRAME_CACHE"]
        self.assertTrue(os.path.isdir(self.env))                                  # kept after the failed render
        return sweep.called, seen.get("meta")

    def test_a_scripted_timeline_is_not_also_swept(self):
        self.meta({"TIMELINE": {"frames": 100, "tracks": [{"parts": ["PISTON"], "keys": [[1, 0, 0, 0, 0]]}]}})
        swept, meta = self.render()
        self.assertFalse(swept)
        self.assertEqual(meta["VIDEO"]["xray"], ["CRANKCASE_*"])
        self.assertNotIn("SWAP", meta)

    def test_parts_that_change_shape_follow_the_timeline(self):
        keys = [[1, 0], [100, 720]]
        self.meta({"TIMELINE": {"frames": 100, "tracks": [{"parts": ["PISTON"], "keys": [[1, 0, 0, 0, 0]]}],
                                "morph": {"param": "CRANK_DEG", "from": 0, "to": 720, "steps": 144, "parts": ["SPRING_*", "CHAIN"], "keys": keys}}})
        swept, meta = self.render()
        self.assertTrue(swept)
        self.assertEqual(self.swept, {"param": "CRANK_DEG", "from": 0.0, "to": 720.0, "steps": 144})
        swap = meta["SWAP"]
        self.assertEqual(sorted(swap["files"]), ["CHAIN", "SPRING_IN"])             # the piston is moved by its track, not swapped
        self.assertEqual(sorted(swap["mats"]), ["CHAIN"])
        self.assertEqual((swap["keys"], swap["from"], swap["to"]), (keys, 0.0, 720.0))

    def test_a_morph_needs_a_parameter_parts_and_keys(self):
        good = {"param": "CRANK_DEG", "from": 0, "to": 720, "parts": ["SPRING_*"], "keys": [[1, 0]]}
        self.assertEqual(video.morph_motion(good)["steps"], 144)
        for bad in (dict(good, param="1x"), dict(good, parts=[]), dict(good, keys=[]), dict(good, to=0), None):
            self.assertIsNone(video.morph_motion(bad))
        self.assertIn('"morph"', agent.SYSTEM)
        src = open(os.path.join(os.path.dirname(engine.__file__), "blender_anim.py"), encoding="utf-8").read()
        self.assertIn('_interp(swap["keys"], f, 1)[0] - a) / (b - a) * steps', src)
        self.assertIn('        if swap.get("keys"):', src)

    def test_a_model_without_a_timeline_is_swept(self):
        self.meta({})
        self.assertTrue(self.render()[0])

    def test_previews_get_the_saved_look_and_the_assistant_may_set_it(self):
        self.meta({"TIMELINE": {"frames": 10}})
        video.save(self.d, dict(video.DEFAULT, xray=["CYL_*"], section={"axis": "y", "at": 0, "keep": "+", "parts": ["CYL_HEAD"]}))
        tmp = tempfile.mkdtemp()
        try:
            m = json.load(open(agent_tools._styled_meta(self.d, os.path.join(self.d, "out", "meta.json"), tmp)))
        finally:
            shutil.rmtree(tmp)
        self.assertEqual((m["VIDEO"]["xray"], m["VIDEO"]["section"]["parts"], m["TIMELINE"]), (["CYL_*"], ["CYL_HEAD"], {"frames": 10}))
        self.assertIn("work/video_style.json", agent_tools.SOURCES)
        self.assertIn("work/video_style.json", agent.SYSTEM)

    def test_the_preview_renders_with_the_look(self):
        self.meta({"TIMELINE": {"frames": 10}})
        video.save(self.d, dict(video.DEFAULT, xray=["CYL_*"]))
        seen = {}
        def blender(cmd, *a, **k):
            seen["meta"] = json.load(open(cmd[cmd.index("--") + 2]))
            raise agent_tools.ToolError("stop here")
        t = agent_tools.Tools(self.d, box_cls=None, mode="execute")
        t.blender, t.ffmpeg = "/b", "/f"
        with mock.patch.object(agent_tools.subprocess, "run", side_effect=blender):
            with self.assertRaises(agent_tools.ToolError):
                t.preview([1])
        self.assertEqual(seen["meta"]["VIDEO"]["xray"], ["CYL_*"])


class Resume(unittest.TestCase):
    """A stopped render keeps its finished frames; the next run with the same inputs takes them, other inputs start clean."""
    def test_frames_are_kept_for_the_same_inputs_only(self):
        d = tempfile.mkdtemp()
        try:
            a = os.path.join(d, "a.json")
            with open(a, "w") as f:
                f.write("{}")
            cache = engine._frame_cache(d, [a], 960)
            open(os.path.join(cache, "done_000.png"), "w").close()
            self.assertTrue(os.path.isfile(os.path.join(engine._frame_cache(d, [a], 960), "done_000.png")))
            self.assertFalse(os.path.isfile(os.path.join(engine._frame_cache(d, [a], 961), "done_000.png")))    # other length
            open(os.path.join(cache, "done_000.png"), "w").close()
            with open(a, "w") as f:
                f.write('{"x": 1}')
            self.assertFalse(os.path.isfile(os.path.join(engine._frame_cache(d, [a], 961), "done_000.png")))    # other scene
        finally:
            shutil.rmtree(d)

    def test_the_renderer_takes_kept_frames_and_keeps_new_ones(self):
        src = open(os.path.join(os.path.dirname(engine.__file__), "blender_anim.py"), encoding="utf-8").read()
        self.assertIn('if cache and os.path.isfile(os.path.join(cache, f"done_{i:04d}.png")):', src)
        self.assertIn('os.replace(os.path.join(cache, f"done_{i:04d}.tmp"), os.path.join(cache, f"done_{i:04d}.png"))', src)
        self.assertIn('cache = "" if only else os.environ.get("CADFABRIC_FRAME_CACHE"', src)


class ChangingLook(unittest.TestCase):
    """Solid first, see-through later (TIMELINE fade), the section opening over time (cut), and an outline on see-through parts."""
    src = open(os.path.join(os.path.dirname(engine.__file__), "blender_anim.py"), encoding="utf-8").read()

    def test_fade_and_cut_are_keyframed_and_documented(self):
        self.assertIn('_animate_look(timeline, imported, extra, video)', self.src)
        self.assertIn('node.outputs[0].keyframe_insert("default_value", frame=fr)', self.src)
        self.assertIn('cutter.location[ax] = base + away * (1.0 - amount) * travel', self.src)
        self.assertIn('cutter["travel"] = (hi - lo)[ax]', self.src)            # backs off by the model's length, not the cutter's
        self.assertIn('"fade":[{"parts"', agent.SYSTEM)
        self.assertIn('"cut":[[frame,amount]]', agent.SYSTEM)

    def test_see_through_parts_keep_an_outline_unless_asked(self):
        self.assertIn('f = op("POWER", lw.outputs["Facing"], 2.5)', self.src)
        self.assertIn('if m is None or m.get("cf_xray"):', self.src)           # a shared material is made see-through once
        self.assertTrue(video.DEFAULT["xray_edges"])
        self.assertFalse(video.normalize({"xray_edges": False})[0]["xray_edges"])


class Pretty(unittest.TestCase):
    def test_a_realistic_look_on_the_gpu_is_a_style(self):
        style, problems = video.normalize({"render": "pretty", "device": "GPU", "samples": 999})
        self.assertEqual((style["render"], style["device"], style["samples"], problems), ("pretty", "gpu", 256, []))
        self.assertIn("Cycles GPU", video.describe(style))
        self.assertEqual(video.DEFAULT["render"], "draft")                  # the fast look unless asked
        style, problems = video.normalize({"render": "photo", "device": "tpu"})
        self.assertEqual((style["render"], style["device"]), ("draft", "cpu"))
        self.assertTrue(problems)
        self.assertIn('"render"', video.PROMPT)

    def test_blender_switches_to_cycles_only_for_the_pretty_look(self):
        src = open(os.path.join(os.path.dirname(engine.__file__), "blender_anim.py"), encoding="utf-8").read()
        self.assertIn('if video.get("render") == "pretty":\n        _pretty(sc, center, diag, video, studio)', src)
        self.assertIn('links.new(out, bsdf.inputs["Alpha"])', src)                 # see-through in Cycles too


if __name__ == "__main__":
    unittest.main()
