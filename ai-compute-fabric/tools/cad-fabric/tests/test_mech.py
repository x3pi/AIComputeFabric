import contextlib, io, json, os, shutil, tempfile, unittest
import time

from cadfabric.mech import engine

PLAN = '''TASKS = [("plate", "make a plate"), ("pin", "make a pin")]
def check_plate(s): pass
'''
ASSEMBLE = '''def assemble(P):
    return P, {}
'''
STEPS = ["```python\n%s```" % PLAN, "```python\n%s```" % ASSEMBLE]
GOOD = "```python\ndef task_%s():\n    return 'GOOD'\n```"
BAD = "```python\ndef task_%s():\n    return 'BAD'\n```"


class FakeBox:
    grades = []                                  # results the fake checker returns, in order

    def __init__(self, tag):
        self.files = {}

    def put(self, name, text):
        self.files[name] = text

    def run(self, args, timeout=600):
        if "list_tasks.py" in args:
            return 0, "TASKS " + json.dumps([["plate", "make a plate"], ["pin", "make a pin"]])
        if "run_task.py" in args:
            code = self.files["module.py"].split("def task_%s(" % args[-1])[-1]
            return (0, "TASK OK") if "GOOD" in code else (1, "AssertionError: not good")
        if "check.py" in args:
            g = FakeBox.grades.pop(0)
            return 0, "GRADE " + json.dumps({"passed": g, "total": 3, "results": [{"check": "c%d" % i, "ok": i < g, "detail": "d"} for i in range(3)]})
        return 0, ""

    def pull_tar(self, folder):
        return b""

    def push_tar(self, data):
        pass

    def save_folder(self, folder, dest):
        return []

    def close(self):
        pass


class MechPipeline(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "spec.md"), "w") as f:
            f.write("a plate and a pin")
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def project(self, worker=(), strong=(), **opt):
        worker, strong = list(worker), list(strong)

        def make(who, queue, usd):
            def f(system, user):
                self.calls.append((who, user))
                return queue.pop(0), {"usd": usd, "output": 1}
            return f

        return engine.Project(self.dir, make("worker", worker, 0), make("strong", strong, 1.0), FakeBox, log=lambda m: None, **opt)

    def planned(self, **kw):
        p = self.project(strong=STEPS + list(kw.pop("strong", [])), **kw)
        p.plan(); p.approve()
        return p

    def test_nothing_runs_before_approval_and_a_changed_plan_needs_it_again(self):
        p = self.project(strong=list(STEPS))
        p.plan()
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            p.run()
        p.approve()
        with open(os.path.join(self.dir, "plan.py"), "a") as f:
            f.write("# edited\n")
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            p.run()
        self.assertEqual([c[0] for c in self.calls], ["strong", "strong"])

    def test_local_model_passing_costs_no_advisor_call(self):
        FakeBox.grades = [3]
        p = self.planned(worker=[GOOD % "plate", GOOD % "pin"])
        r = p.run()
        self.assertEqual([c[0] for c in self.calls[2:]], ["worker", "worker"])
        self.assertEqual((r["stopped"], r["grade"]["passed"], r["usd"]), (None, 3, 2.0))

    def test_stuck_task_gets_advice_then_the_advisor_writes_it(self):
        FakeBox.grades = [3]
        p = self.planned(worker=[BAD % "plate"] * 3 + [GOOD % "pin"], strong=["use a bigger plate", GOOD % "plate"], worker_tries=2, worker_tries_after_advice=1)
        p.run()
        self.assertEqual([c[0] for c in self.calls[2:]], ["worker", "worker", "strong", "worker", "strong", "worker"])
        self.assertIn("use a bigger plate", self.calls[5][1])
        self.assertEqual(p.state["tasks"]["plate"]["by"], "strong")
        self.assertEqual(p.state["tasks"]["pin"]["by"], "worker")

    def test_every_finished_step_is_reported_with_how_long_it_took(self):
        marks = []
        FakeBox.grades = [3]
        p = self.project(strong=STEPS + ["use a bigger plate", GOOD % "plate"], worker=[BAD % "plate"] * 3 + [GOOD % "pin"], worker_tries=2, worker_tries_after_advice=1)
        p.on_event = lambda kind, **kw: marks.append(kw) if kind == "mark" else None
        p.plan(); p.approve(); p.run()
        self.assertEqual([m["text"] for m in marks], ["Xong: kế hoạch bước 1/2 (thiết kế)", "Xong: kế hoạch bước 2/2 (lắp ghép)", "Xong: gợi ý cho chi tiết plate",
                                                     "Xong chi tiết plate (cố vấn viết, 4 lần thử)", "Xong chi tiết pin (Qwen viết, 1 lần thử)", "Kiểm lắp ghép vòng 0: 3/3 đạt"])
        self.assertTrue(all(m["sec"] >= 0 and m["ok"] for m in marks))

    def test_advisor_budget_stops_the_run(self):
        p = self.planned(worker=[BAD % "plate"] * 3, budget_usd=2.0)
        r = p.run()
        self.assertIn("budget", r["stopped"])
        self.assertEqual(sum(c[0] == "strong" for c in self.calls), 2)

    def test_a_fix_that_makes_it_worse_is_discarded_and_resume_skips_done_tasks(self):
        FakeBox.grades = [2, 1, 3]
        p = self.planned(worker=[GOOD % "plate", GOOD % "pin"], strong=["```python\nWORSE = 1\n```", "```python\nBETTER = 1\n```"])
        p.run()
        self.assertIn("discarded", self.calls[-1][1])
        self.assertNotIn("WORSE", self.calls[-1][1])
        fixes = p.read("work/fixes.py")
        self.assertIn("BETTER", fixes); self.assertNotIn("WORSE", fixes)
        n = len(self.calls); FakeBox.grades = [3]; p.state["assembly"] = []
        p.run()
        self.assertEqual(len(self.calls), n)

    def test_a_failed_assembly_step_keeps_the_design_and_counts_the_cost(self):
        def broken(system, user):
            self.calls.append(("strong", user))
            if "STEP 2" not in system:
                return STEPS[0], {"usd": 1.0}
            e = RuntimeError("too long"); e.usd = 0.5
            raise e

        p = engine.Project(self.dir, None, broken, FakeBox, log=lambda m: None)
        with self.assertRaisesRegex(RuntimeError, "too long"):
            p.plan()
        self.assertEqual(p.state["usd"], 1.5)
        q = self.project(strong=[STEPS[1]])
        self.calls.clear(); q.plan()
        self.assertEqual(len(self.calls), 1)
        self.assertIn("YOUR MODULE FROM STEP 1", self.calls[0][1])

    def test_superseded_definitions_are_not_resent(self):
        text = engine.latest("def a():\n    return 1\n\nX = 2\n\ndef a():\n    return 3\n")
        self.assertNotIn("return 1", text); self.assertIn("return 3", text); self.assertIn("X = 2", text)

    def test_cutoff_reply_salvages_complete_definitions_and_continues(self):
        cut = '```python\nX = 1\nTASKS = [("plate", "make a plate"), ("pin", "make a pin")]\ndef half_written(\n'
        cont = "```python\ndef check_plate(s): pass\n```"
        p = self.project(strong=[cut, cont, STEPS[1]])
        tasks = p.plan()
        self.assertEqual([t[0] for t in tasks], ["plate", "pin"])
        self.assertIn("YOUR ANSWER SO FAR (was cut off", self.calls[1][1])
        self.assertIn("X = 1", self.calls[1][1])
        self.assertIn("TASKS =", self.calls[1][1])
        self.assertNotIn("half_written", self.calls[1][1])
        plan = p.read("plan.py")
        self.assertIn("def check_plate", plan)
        self.assertNotIn("half_written", plan)

        # No python code at all in attempt 1 should include PREVIOUS ATTEMPT FAILED in attempt 2
        d2 = tempfile.mkdtemp()
        try:
            with open(os.path.join(d2, "spec.md"), "w") as f:
                f.write("a plate")
            calls2 = []
            def strong2(system, user):
                calls2.append(user)
                return (["blah"] + STEPS)[len(calls2) - 1], {"usd": 0.1, "output": 1}
            p2 = engine.Project(d2, None, strong2, FakeBox, log=lambda m: None)
            p2.plan()
            self.assertIn("PREVIOUS ATTEMPT FAILED", calls2[1])
        finally:
            shutil.rmtree(d2)

    def test_strong_supports_builtin_agy_codex_and_128k_claude_cap(self):
        from cadfabric import advisors, mech
        from cadfabric.mech import models
        seen = []
        old_ask, old_env = advisors.ask_metered, os.environ.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS")
        def fake_ask(a, prompt, cfg=None, timeout=600, system=None, images=None, max_tokens=None, temperature=0.2):
            seen.append((dict(a), max_tokens, os.environ.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS")))
            return "OK", "", {"usd": 0.0, "output": 1}
        advisors.ask_metered = fake_ask
        os.environ.pop("CLAUDE_CODE_MAX_OUTPUT_TOKENS", None)
        try:
            cfg = {"url": "http://127.0.0.1:1/v1", "model": "q", "advisors": [{"id": "claude", "type": "cli", "preset": "claude"}]}
            models.strong(cfg, "agy:gemini-4-carbon@high", "S", "U")
            self.assertEqual((seen[-1][0]["preset"], seen[-1][0]["model"], seen[-1][0]["effort"]), ("agy", "gemini-4-carbon", "high"))
            models.strong(cfg, "claude", "S", "U")
            self.assertTrue(seen[-1][0].get("stream"))
            self.assertEqual(seen[-1][2], "128000")

            home = tempfile.mkdtemp()
            try:
                os.makedirs(os.path.join(home, ".gemini", "antigravity-cli"))
                with open(os.path.join(home, ".gemini", "antigravity-cli", "settings.json"), "w") as f:
                    json.dump({"model": "Orchestrator (Carbon)"}, f)
                self.assertEqual(advisors.agy_direct_model(home), "gemini-4-carbon")
                self.assertEqual(advisors._agy_model_effort("", "medium", home), ("gemini-4-carbon", "medium"))
                self.assertEqual(advisors._agy_model_effort("", "", home), ("", ""))
                old_direct = advisors.agy_direct_model
                advisors.agy_direct_model = lambda h=None: old_direct(home)
                try:
                    models.strong(cfg, "agy", "S", "U")
                    self.assertEqual(seen[-1][0].get("model"), "gemini-4-carbon")
                finally:
                    advisors.agy_direct_model = old_direct
            finally:
                shutil.rmtree(home)
        finally:
            advisors.ask_metered = old_ask
            if old_env is None:
                os.environ.pop("CLAUDE_CODE_MAX_OUTPUT_TOKENS", None)
            else:
                os.environ["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = old_env

    def test_claude_stream_json_ignores_thinking_and_recovers_max_tokens_text(self):
        from cadfabric import advisors
        lines = [
            json.dumps({"type": "assistant", "message": {"id": "m1", "content": [{"type": "thinking", "thinking": "SECRET_THINKING"}, {"type": "text", "text": "```python\nX = 1\n"}]}}),
            json.dumps({"type": "assistant", "message": {"id": "m1", "content": [{"type": "thinking", "thinking": "SECRET_THINKING"}, {"type": "text", "text": "```python\nX = 1\nTASKS = []"}]}}),
            json.dumps({"type": "result", "is_error": True, "error": "max_output_tokens", "result": "API Error: Claude's response exceeded the 128000 output token maximum.", "usage": {"input_tokens": 10, "output_tokens": 128000}, "total_cost_usd": 1.25}),
        ]
        class R:
            returncode = 1
            stderr = ""
            stdout = "\n".join(lines) + "\n"
        seen_argv = []
        old_run, old_which = advisors.proc.run, advisors.shutil.which
        advisors.shutil.which = lambda n: "/bin/claude" if n == "claude" else old_which(n)
        advisors.proc.run = lambda argv, **kw: (seen_argv.append(argv), R())[1]
        try:
            text, err, usage = advisors.ask_metered({"type": "cli", "preset": "claude", "stream": True}, "hi", {})
        finally:
            advisors.proc.run, advisors.shutil.which = old_run, old_which
        self.assertEqual(err, "")
        self.assertEqual(text, "```python\nX = 1\nTASKS = []")
        self.assertNotIn("SECRET_THINKING", text)
        self.assertTrue(usage.get("truncated"))
        self.assertEqual(usage.get("usd"), 1.25)
        self.assertIn("stream-json", seen_argv[0])

    def test_mech_view_opens_assembly_step_in_app(self):
        from cadfabric import cli as root_cli
        from cadfabric.mech import cli as mech_cli
        os.makedirs(os.path.join(self.dir, "out"), exist_ok=True)
        with open(os.path.join(self.dir, "out", "assembly.step"), "w") as f:
            f.write("ISO-10303-21;\n")
        seen = []
        old_main = root_cli.main
        root_cli.main = lambda argv=None: (seen.append(list(argv)), 0)[1]
        try:
            rc = mech_cli.main(["view", "--project", self.dir, "--no-browser"])
        finally:
            root_cli.main = old_main
        self.assertEqual(rc, 0)
        self.assertEqual(seen, [["app", "--project", self.dir, "--view", "out/assembly.step", "--no-browser"]])

    def test_mech_animate_wires_blender_and_ffmpeg(self):
        from cadfabric import config as cfg_mod, viewers
        from cadfabric.mech import cli as mech_cli
        out_dir = os.path.join(self.dir, "out")
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "stl.tar"), "wb") as f:
            f.write(b"tar")
        with open(os.path.join(out_dir, "meta.json"), "w") as f:
            f.write("{}")
        seen = []
        old_load, old_bl, old_sh, old_anim = cfg_mod.load, viewers.blender_path, mech_cli.shutil.which, engine.animate
        cfg_mod.load = lambda: {"planner": "off", "worker": "qwen", "url": "http://127.0.0.1:1/v1", "blender": ""}
        viewers.blender_path = lambda: "/fake/blender"
        mech_cli.shutil.which = lambda n: "/fake/ffmpeg" if n == "ffmpeg" else None
        def fake_anim(proj, bl, ff, box_cls, frames=144, log=print):
            seen.append((proj, bl, ff, frames))
            return {"blend": proj + "/out/scene.blend", "glb": proj + "/out/scene.glb", "mp4": proj + "/out/animation.mp4"}
        engine.animate = fake_anim
        try:
            rc = mech_cli.main(["animate", "--project", self.dir, "--frames", "48"])
        finally:
            cfg_mod.load, viewers.blender_path, mech_cli.shutil.which, engine.animate = old_load, old_bl, old_sh, old_anim
        self.assertEqual(rc, 0)
        self.assertEqual(seen, [(self.dir, "/fake/blender", "/fake/ffmpeg", 48)])

    def test_stage_aware_effort_lowers_followup_stages(self):
        from cadfabric import advisors
        from cadfabric.mech import models
        seen_efforts = []
        old_ask = advisors.ask_metered
        def fake_ask(adv, prompt, cfg=None, timeout=600, system=None, images=None, max_tokens=None, temperature=0.2):
            seen_efforts.append(adv.get("effort"))
            return "ok", "", {"usd": 0.01}
        advisors.ask_metered = fake_ask
        cfg = {"planner": "agy", "worker": "qwen", "url": "http://127.0.0.1:1/v1", "followup_effort": "auto", "advisors": []}
        try:
            for st in ("plan-design", "plan-assembly", "advice-leg", "fix"):
                models.strong(cfg, "agy", "sys", "usr", effort="high", stage=st)
        finally:
            advisors.ask_metered = old_ask
        self.assertEqual(seen_efforts, ["high", "medium", "low", "medium"])
        self.assertEqual(models.stage_effort("spec", "high", "auto"), "low")
        self.assertEqual(models.stage_effort("advice-leg", "high", "low"), "low")
        self.assertEqual(models.stage_effort("fix", "high", "high"), "high")
        # Non-Qwen mech worker delegates cleanly via advisors.chat_model tuple
        old_cm = advisors.chat_model
        advisors.chat_model = lambda cfg_i, wid, llm_o, sys_m, usr_m, **kw: ("ok_code", {"input": 12, "cache_read": 340, "cache_write": 56, "output": 78, "usd": 0.012})
        try:
            txt, wu = models.worker(cfg, "S", "U", worker_id="claude", effort="low")
            self.assertEqual(txt, "ok_code")
            self.assertEqual(wu["cache_read"], 340)
            self.assertEqual(wu["usd"], 0.012)
        finally:
            advisors.chat_model = old_cm

    def test_edit_task_rebuilds_only_target_part_with_worker(self):
        os.makedirs(os.path.join(self.dir, "work", "tasks"), exist_ok=True)
        with open(os.path.join(self.dir, "plan.py"), "w") as f:
            f.write(PLAN + "\n" + ASSEMBLE)
        with open(os.path.join(self.dir, "work", "tasks", "plate.py"), "w") as f:
            f.write("def task_plate():\n    return 'GOOD_OLD'\n")
        with open(os.path.join(self.dir, "work", "tasks", "pin.py"), "w") as f:
            f.write("def task_pin():\n    return 'GOOD_PIN'\n")
        FakeBox.grades = [3]
        worker_prompts = []
        strong_stages = []
        def wk(s, u):
            worker_prompts.append(u)
            return "```python\ndef task_plate():\n    return 'GOOD_EDITED'\n```", {"usd": 0}
        def st(s, u, stage=None):
            strong_stages.append(stage)
            return "", {"usd": 0}
        p = engine.Project(self.dir, wk, st, FakeBox, log=lambda m: None)
        res = p.edit_task("plate", "increase thickness by 2 mm")
        self.assertEqual(len(worker_prompts), 1)
        self.assertIn("increase thickness by 2 mm", worker_prompts[0])
        self.assertIn("GOOD_OLD", worker_prompts[0])
        self.assertEqual(strong_stages, [])
        self.assertIn("GOOD_EDITED", p.read("work/tasks/plate.py"))
        self.assertIn("GOOD_PIN", p.read("work/tasks/pin.py"))
        self.assertEqual(res["grade"]["passed"], 3)
        # Prefix resolution: @plate_L1 resolves to task_plate
        FakeBox.grades = [3]
        res2 = p.edit_task("plate_L1", "chamfer corner")
        self.assertIn("instance selected: plate_L1", worker_prompts[-1])
        self.assertEqual(res2["grade"]["passed"], 3)

    def test_web_mech_settings_and_role_allocation(self):
        from cadfabric import config as cfg_mod, web
        clean, err = cfg_mod.validate_settings({
            "url": "http://127.0.0.1:18080/v1/chat/completions", "model": "qwen3", "planner": "nothink", "worker": "qwen",
            "design_mode": "mech", "planner_model": "sonnet", "planner_effort": "high",
            "followup_effort": "low", "worker_model": "qwen3-coder", "worker_effort": "nothink", "mech_budget_usd": 12.5,
        })
        self.assertEqual(err, "")
        self.assertEqual(clean["design_mode"], "mech")
        self.assertEqual(clean["followup_effort"], "low")
        self.assertEqual(clean["mech_budget_usd"], 12.5)
        sess = web.Session(None, dict(cfg_mod.DEFAULTS, workspace=self.dir, design_mode="mech"), local=True)
        pub = web.public_settings(sess.cfg)
        self.assertEqual(pub["design_mode"], "mech")
        self.assertEqual(pub["followup_effort"], "auto")
        # Verify HTML has no duplicate JS function names and keeps required composer/print selectors
        html = open(web.PAGE, encoding="utf-8").read()
        self.assertIn('id="modebtn"', html)
        self.assertIn('.mpill[hidden]{display:none}', html)
        self.assertIn('id="s_fueffort"', html)
        self.assertIn('mech-setup', html)
        self.assertIn('for="print_mode"', html)
        self.assertIn('id="p_trig"', html)
        self.assertIn('id="w_trig" popovertarget="mpop_w" hidden', html)
        self.assertNotIn('$("w_trig").hidden=!', html)

    def test_sandbox_ensure_image_auto_builds_when_missing(self):
        from cadfabric.mech import sandbox
        calls, logs = [], []
        old_which, old_sh, old_ready = sandbox.shutil.which, sandbox.Box._sh, set(sandbox._READY_IMAGES)
        sandbox._READY_IMAGES.clear()
        sandbox.shutil.which = lambda n: "/usr/bin/docker" if n == "docker" else None
        def fake_sh(argv, data=None, timeout=600):
            calls.append((list(argv), data is not None))
            if argv[:3] == ["docker", "image", "inspect"]:
                return (1, "Error: No such image", b"") if len(calls) == 1 else (0, "{}", b"")
            if argv[:2] == ["docker", "build"]:
                return 0, "Successfully built", b""
            return 0, "", b""
        sandbox.Box._sh = staticmethod(fake_sh)
        try:
            img = sandbox.ensure_image("test-mech-img", log=logs.append)
            self.assertEqual(img, "test-mech-img")
            self.assertEqual([c[0][:3] for c in calls], [["docker", "image", "inspect"], ["docker", "build", "-t"]])
            self.assertTrue(calls[1][1])
            self.assertEqual(len(logs), 1)
            # Second call is cached and makes no docker calls
            self.assertEqual(sandbox.ensure_image("test-mech-img"), "test-mech-img")
            self.assertEqual(len(calls), 2)
            # Daemon unreachable raises explicit error
            sandbox._READY_IMAGES.clear()
            sandbox.Box._sh = staticmethod(lambda argv, data=None, timeout=600: (1, "Cannot connect to the Docker daemon", b""))
            with self.assertRaises(RuntimeError) as ctx:
                sandbox.ensure_image("test-mech-img-2")
            self.assertIn("Docker daemon", str(ctx.exception))
        finally:
            sandbox.shutil.which = old_which
            sandbox.Box._sh = staticmethod(old_sh)
            sandbox._READY_IMAGES.clear()
            sandbox._READY_IMAGES.update(old_ready)

    def test_stepmesh_extracts_named_xcaf_parts(self):
        import cadquery as cq, subprocess, sys
        assy = cq.Assembly(name="demo")
        assy.add(cq.Workplane("XY").box(20, 10, 4), name="body", color=cq.Color(0.8, 0.2, 0.1, 1.0))
        assy.add(cq.Workplane("XY").center(15, 0).box(10, 6, 4), name="arm_L1", color=cq.Color(0.1, 0.5, 0.9, 1.0))
        step_p = os.path.join(self.dir, "multi.step")
        assy.export(step_p, "STEP")
        sm_py = os.path.join(os.path.dirname(engine.__file__), "..", "stepmesh.py")
        r = subprocess.run([sys.executable, "-I", os.path.abspath(sm_py), step_p], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual([p["id"] for p in d["parts"]], ["body", "arm_L1"])
        self.assertTrue(all("part" in f for f in d["faces"]))
        self.assertEqual({f["part"] for f in d["faces"]}, {0, 1})
        self.assertTrue(d["parts"][0]["color"].startswith("#"))

    def test_mech_receives_approved_skills_and_lessons_and_emits_gate(self):
        from cadfabric import lessons as lessons_mod
        with open(os.path.join(self.dir, "plan.py"), "w") as f:
            f.write(PLAN + "\n" + ASSEMBLE)
        FakeBox.grades = [1, 3]
        seen_w, seen_s, events = [], [], []
        def wk(s, u):
            seen_w.append(u)
            return GOOD % ("plate" if "TASK `plate`:" in u else "pin"), {"usd": 0}
        def st(s, u, stage=None):
            seen_s.append(u)
            return "```python\ndef fix(): pass\n```", {"usd": 0.01}
        p = engine.Project(self.dir, wk, st, FakeBox, log=lambda m: None,
                           on_event=lambda k, **kw: events.append(dict(kw, kind=k)),
                           skills={"director": "DIR_SKILL_RULE", "worker": "WRK_SKILL_RULE"})
        p.approve()
        res = p.run()
        self.assertEqual(res["grade"]["passed"], 3)
        self.assertTrue(seen_w and all("WRK_SKILL_RULE" in u for u in seen_w))
        self.assertTrue(seen_s and all("DIR_SKILL_RULE" in u for u in seen_s))
        self.assertTrue(any(e.get("kind") == "gate" for e in events))
        events.append({"kind": "final", "text": "ok", "warnings": 0})
        self.assertTrue(lessons_mod.auto_signals(events))

    def test_project_models_listing_and_switching(self):
        from cadfabric import config as cfg_mod, web
        # Set up workspace with mech deliverables, a .scene folder, a sub/ .step, and a standalone .stl
        os.makedirs(os.path.join(self.dir, "out"), exist_ok=True)
        os.makedirs(os.path.join(self.dir, "sub"), exist_ok=True)
        with open(os.path.join(self.dir, "plan.py"), "w") as f:
            f.write(PLAN + "\n" + ASSEMBLE)
        with open(os.path.join(self.dir, "out", "assembly.step"), "w") as f:
            f.write("ISO-10303-21;\n")
        with open(os.path.join(self.dir, "out", "scene.glb"), "wb") as f:
            f.write(b"glTF")
        sdir = os.path.join(self.dir, "bot.scene")
        os.makedirs(os.path.join(sdir, "parts"), exist_ok=True)
        with open(os.path.join(sdir, "plan.json"), "w") as f:
            json.dump({"parts": [{"id": "base"}]}, f)
        with open(os.path.join(self.dir, "bot.step"), "w") as f:
            f.write("ISO-10303-21;\n")
        with open(os.path.join(self.dir, "sub", "extra.step"), "w") as f:
            f.write("ISO-10303-21;\n")
        with open(os.path.join(self.dir, "extra.stl"), "w") as f:
            f.write("solid s\nendsolid s\n")
        tmp_data = tempfile.mkdtemp()
        old_dd = cfg_mod.data_dir
        cfg_mod.data_dir = lambda c: tmp_data
        try:
            sess = web.Session(None, dict(cfg_mod.DEFAULTS, workspace=self.dir), local=True)
            listed = sess.list_project_models()
            ids = {m["id"] for m in listed["models"]}
            self.assertEqual(ids, {"mech:out/assembly.step", "mech:out/scene.glb", "scene:bot", "file:sub/extra.step", "file:extra.stl"})
            st_sc, r_sc = sess.select_project_model(path="bot.step")
            self.assertEqual(st_sc, 200)
            self.assertEqual(r_sc["id"], "scene:bot")
            self.assertEqual(r_sc["mode"], "scene")
            self.assertTrue(sess.history.get("scene3d"))
            self.assertIsNotNone(sess.measure)
            sess.events.append({"kind": "user", "text": "edit bot"})
            st_fl, r_fl = sess.select_project_model(path="sub/extra.step", reset_chat=True)
            self.assertEqual(st_fl, 200)
            self.assertEqual(r_fl["id"], "file:sub/extra.step")
            self.assertEqual(r_fl["kind"], "step")
            self.assertTrue(r_fl["reset_chat"])
            self.assertIsNone(sess.history)
            self.assertIsNone(sess.measure)
            self.assertEqual(sess.events, [])
            # Multi-tag @plate @pin edit in _mech_turn
            edited = []
            fake_p = type("FP", (), {
                "path": staticmethod(lambda rel: os.path.join(self.dir, rel)),
                "edit_task": staticmethod(lambda tn, rq: edited.append((tn, rq)) or {"grade": {"passed": 2, "total": 2}}),
                "read": staticmethod(lambda rel, d="": d),
                "state": {"usd": 0.0, "calls": []},
            })()
            old_mp = sess._mech_project
            old_st = sess.mech_status
            sess._mech_project = lambda *a, **kw: fake_p
            sess.mech_status = lambda _ws: {"tasks": ["plate", "pin"], "has_step": True, "has_stl": False, "has_mp4": False}
            try:
                sess._mech_turn("@plate @pin tăng độ dày thêm 2mm", "off")
            finally:
                sess._mech_project = old_mp
                sess.mech_status = old_st
            self.assertEqual(edited, [("plate", "tăng độ dày thêm 2mm"), ("pin", "tăng độ dày thêm 2mm")])
        finally:
            cfg_mod.data_dir = old_dd
            shutil.rmtree(tmp_data)

    def test_per_model_effort_discovery_and_normalization(self):
        from cadfabric import advisors
        self.assertEqual(advisors.normalize_effort_for({"type": "api", "kind": "openai"}, "high"), "think")
        self.assertEqual(advisors.normalize_effort_for({"type": "api", "kind": "openai"}, "low"), "nothink")
        self.assertEqual(advisors.normalize_effort_for({"type": "api", "kind": "anthropic"}, "high"), "")
        # Mock agy models output with different supported efforts per model
        old_run = advisors.subprocess.run
        old_find = advisors.find_exe
        old_cache = dict(advisors._AGY_CACHE)
        advisors._AGY_CACHE.update({"models": [], "efforts": [], "catalog": []})
        advisors.find_exe = lambda n, cfg=None: "/usr/bin/agy" if n == "agy" else None
        fake_out = "\n".join([
            "  gemini-4-neon-low\tGemini 4 Neon (Low)",
            "  gemini-4-neon-medium\tGemini 4 Neon (Medium)",
            "  gemini-4-neon-high\tGemini 4 Neon (High)",
            "  gemini-4-neon-xhigh\tGemini 4 Neon (XHigh)",
            "  gemini-4-carbon-low\tGemini 4 Carbon (Low)",
            "  gemini-4-carbon-medium\tGemini 4 Carbon (Medium)",
            "  gemini-4-carbon-high\tGemini 4 Carbon (High)",
            "  gemini-pro-orchestrator\tOrchestrator",
        ])
        advisors.subprocess.run = lambda *a, **kw: type("R", (), {"returncode": 0, "stdout": fake_out, "stderr": ""})()
        try:
            ag = advisors.discover_agy_models(probe_cli=True)
            by_id = {c["id"]: c for c in ag["catalog"]}
            self.assertEqual(by_id["gemini-4-neon"]["efforts"], ["low", "medium", "high", "xhigh"])
            self.assertEqual(by_id["gemini-4-carbon"]["efforts"], ["low", "medium", "high"])
            self.assertTrue(by_id["gemini-pro-orchestrator"]["no_effort"])
            self.assertEqual(by_id["gemini-4-carbon-high"]["baked_effort"], "high")
            # Normalization/clamping per model:
            self.assertEqual(advisors.normalize_effort_for({"type": "cli", "preset": "agy", "model": "gemini-4-carbon"}, "max"), "high")
            self.assertEqual(advisors.normalize_effort_for({"type": "cli", "preset": "agy", "model": "gemini-4-neon"}, "think"), "high")
            self.assertEqual(advisors.normalize_effort_for({"type": "cli", "preset": "agy", "model": "gemini-4-neon"}, "xhigh"), "xhigh")
            self.assertEqual(advisors.normalize_effort_for({"type": "cli", "preset": "agy", "model": "gemini-pro-orchestrator"}, "high"), "")
        finally:
            advisors.subprocess.run = old_run
            advisors.find_exe = old_find
            advisors._AGY_CACHE.update(old_cache)



class SandboxStops(unittest.TestCase):
    def run_step(self, rc, took, limit=600, out="partial output\n"):
        from unittest import mock
        from cadfabric.mech import sandbox
        box = object.__new__(sandbox.Box); box.name = "x"
        clock = iter([100.0, 100.0 + took])
        with mock.patch.object(sandbox.Box, "_sh", staticmethod(lambda argv, data=None, timeout=600: (rc, out, b""))), \
             mock.patch.object(sandbox.time, "monotonic", lambda: next(clock)):
            return box.run(["python", "run_task.py", "arm"], limit)

    def test_a_step_stopped_by_the_clock_says_so_on_its_last_line(self):
        for rc in (124, 137):
            code, out = self.run_step(rc, 601.0)
            self.assertEqual(code, rc)
            self.assertTrue(out.startswith("partial output\n"))
            last = out.strip().splitlines()[-1]
            self.assertIn("TIME LIMIT 600 s", last); self.assertIn("Make it cheaper", last); self.assertLessEqual(len(last), 300)
        self.assertIn("TIME LIMIT 60 s", self.run_step(124, 90.0, 60, out="")[1])
        self.assertTrue(self.run_step(124, 601.0, out="cut off mid-li")[1].splitlines()[-1].startswith("QUÁ GIỜ"))

    def test_a_step_killed_early_is_reported_as_memory_not_time(self):
        code, out = self.run_step(137, 12.0)
        self.assertIn("out of memory", out); self.assertNotIn("TIME LIMIT", out)

    def test_ordinary_results_are_left_alone(self):
        for rc, took in ((0, 3.0), (1, 700.0), (124, 2.0)):          # 124 early: the program itself returned it
            self.assertEqual(self.run_step(rc, took)[1], "partial output\n")


class CadIsTheDefault(unittest.TestCase):
    def test_a_new_install_starts_in_cad_mode_and_a_saved_choice_is_kept(self):
        from cadfabric import cli, config
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        old = {k: os.environ.pop(k, None) for k in ("CADFABRIC_CONFIG", "CADFABRIC_URL", "CADFABRIC_MODEL", "CADFABRIC_KEY_FILE", "CADFABRIC_PLANNER", "CADFABRIC_WORKER", "XDG_CONFIG_HOME", "APPDATA")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])
        os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = d
        self.assertTrue(config.user_config_path().startswith(d), config.user_config_path())
        self.assertEqual(config.load()["design_mode"], "mech")
        base = {"url": "http://127.0.0.1:18080/v1/chat/completions", "model": "q", "planner": "nothink", "worker": "qwen"}
        self.assertEqual(config.validate_settings(dict(base))[0]["design_mode"], "mech")
        clean, err = config.validate_settings(dict(base, design_mode="scene", mech_auto_run=False, mech_budget_usd=3, followup_effort="low"))
        self.assertFalse(err); config.save_settings(clean)
        self.assertEqual(config.load()["design_mode"], "scene")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["configure", "--model", "other"]), 0)          # what the installers run: it must not reset choices
        got = config.load()
        self.assertEqual([got[k] for k in ("model", "design_mode", "mech_auto_run", "mech_budget_usd", "followup_effort")], ["other", "scene", False, 3.0, "low"])


class CadNeedsAnAdvisor(unittest.TestCase):
    def test_turning_the_advisor_off_says_what_to_change(self):
        from cadfabric import web, config
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        sess = web.Session(None, dict(config.DEFAULTS, workspace=d, data_dir=os.path.join(d, "data")), local=True); self.addCleanup(sess.close)
        with self.assertRaises(ValueError) as e:
            sess._mech_turn("thiết kế giá đỡ", "off")
        self.assertIn("cần có cố vấn", str(e.exception)); self.assertFalse(os.path.exists(os.path.join(d, "spec.md")))


class AutoBuild(unittest.TestCase):
    """In the app a new plan is approved and built without a click, unless that would build something other than what was asked."""
    def setUp(self):
        from cadfabric import config as cfg_mod, web
        self.cfg_mod, self.web = cfg_mod, web
        self.dir = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.dir, True)
        self.done = []

    def turn(self, setting=True, spec_changes=False, stop_while_planning=False, run_error=None):
        test = self
        sess = self.web.Session(None, dict(self.cfg_mod.DEFAULTS, workspace=self.dir, design_mode="mech", mech_auto_run=setting, data_dir=os.path.join(self.dir, "data")), local=True)

        class Proj(engine.Project):
            def plan(self, request=None, tries=3):
                if spec_changes or not os.path.isfile(self.path("spec.md")):
                    self.write("spec.md", "R1 " + request + "\n")
                self.write("plan.py", "# plan\n")
                if stop_while_planning:
                    sess.stop = True
                return [("plate", "p")]

            def approve(self):
                test.done.append("approve")

            def run(self):
                test.done.append("run")
                if run_error:
                    raise RuntimeError(run_error)
                return self.report(None, {"passed": 1, "total": 1, "results": []})

        sess._mech_project = lambda ws, *a, **kw: Proj(ws, None, None, None, log=lambda m: None)
        sess._mech_skills = lambda *a, **kw: None
        self.done.clear()
        try:
            sess._mech_turn("tam de", "qwen")
        except RuntimeError as e:
            self.done.append(str(e))
        finally:
            sess.close()
        ev = {k: [e for e in sess.events if e.get("kind") == k] for k in ("mech_plan", "mech_result", "final")}
        return ev

    def test_a_new_plan_is_built_at_once(self):
        ev = self.turn()
        self.assertEqual(self.done, ["approve", "run"]); self.assertTrue(ev["mech_plan"][0]["auto"])
        self.assertEqual((len(ev["mech_result"]), len(ev["final"])), (1, 1)); self.assertIn("tự duyệt", ev["final"][0]["text"])

    def test_the_setting_turns_it_off(self):
        ev = self.turn(setting=False)
        self.assertEqual(self.done, []); self.assertFalse(ev["mech_plan"][0]["auto"]); self.assertIn("Duyệt kế hoạch", ev["final"][0]["text"])
        self.assertNotIn("chưa được đưa vào", ev["final"][0]["text"])

    def test_an_unchanged_specification_waits_for_a_click_a_changed_one_does_not(self):
        self.turn()
        ev = self.turn()
        self.assertEqual(self.done, []); self.assertFalse(ev["mech_plan"][0]["auto"]); self.assertIn("chưa được đưa vào", ev["final"][0]["text"])
        self.turn(spec_changes=True); self.assertEqual(self.done, [])                       # same words, same specification
        open(os.path.join(self.dir, "spec.md"), "w").write("R1 old\n")
        self.turn(spec_changes=True); self.assertEqual(self.done, ["approve", "run"])

    def test_stop_during_planning_or_building_is_respected(self):
        ev = self.turn(stop_while_planning=True)
        self.assertEqual(self.done, []); self.assertFalse(ev["mech_plan"][0]["auto"])
        os.remove(os.path.join(self.dir, "plan.py"))
        ev = self.turn(run_error="stopped by user")
        self.assertEqual(self.done, ["approve", "run", "stopped by user"]); self.assertEqual(ev["mech_result"], [])

    def test_a_button_starts_the_clock_like_a_question(self):
        sess = self.web.Session(None, dict(self.cfg_mod.DEFAULTS, workspace=self.dir, design_mode="mech", data_dir=os.path.join(self.dir, "data")), local=True)
        sess._mech_project = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("no model in this test"))
        self.assertEqual(sess.mech_action("approve_run")[0], 200)
        for _ in range(200):
            if not sess.busy:
                break
            time.sleep(0.02)
        self.assertEqual([e["kind"] for e in sess.events][:2], ["ask", "error"]); self.assertTrue(all(e["t"] for e in sess.events)); sess.close()
        html = open(self.web.PAGE, encoding="utf-8").read()
        for word in ("function stamp(", 'ev.kind==="mark"', 'ev.kind==="ask"', "stamp(e);"):
            self.assertIn(word, html)

    def test_the_setting_is_kept_and_on_by_default(self):
        base = {"url": "http://127.0.0.1:18080/v1/chat/completions", "model": "q", "planner": "nothink"}
        self.assertTrue(self.cfg_mod.DEFAULTS["mech_auto_run"])
        self.assertTrue(self.cfg_mod.validate_settings(dict(base))[0]["mech_auto_run"])
        self.assertFalse(self.cfg_mod.validate_settings(dict(base, mech_auto_run=False))[0]["mech_auto_run"])
        self.assertFalse(self.web.public_settings(dict(self.cfg_mod.DEFAULTS, mech_auto_run=False))["mech_auto_run"])
        html = open(self.web.PAGE, encoding="utf-8").read()
        for word in ('id="s_mauto"', "mech_auto_run:$(", "s.mech_auto_run!==false", "ev.auto"):
            self.assertIn(word, html)


class Resume(unittest.TestCase):
    """An interrupted project is taken up again by typing "tiếp tục", and nothing that is built is thrown away by accident."""
    def setUp(self):
        from cadfabric import config as cfg_mod, web
        self.cfg_mod, self.web = cfg_mod, web
        self.dir = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.dir, True)
        self.asked = []

    def session(self, worker=(), strong=(), budget=None):
        worker, strong = list(worker), list(strong)
        sess = self.web.Session(None, dict(self.cfg_mod.DEFAULTS, workspace=self.dir, design_mode="mech", data_dir=os.path.join(self.dir, "data")), local=True)
        self.addCleanup(sess.close)

        def make(who, queue):
            def f(system, user, *a):
                self.asked.append((who, user))
                if not queue:
                    raise RuntimeError("no more %s answers in this test" % who)
                x = queue.pop(0)
                if isinstance(x, Exception):
                    raise x
                return x, {"usd": 0, "output": 1}
            return f
        sess._mech_project = lambda ws, *a, **kw: engine.Project(ws, make("worker", worker), make("strong", strong), FakeBox, log=lambda m: None,
                                                                 on_event=lambda kind, **kw: sess.emit(kind, **kw))
        sess._mech_skills = lambda *a, **kw: None
        return sess

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def finals(self, sess):
        return [e["text"] for e in sess.events if e.get("kind") == "final"]

    def interrupted_build(self):
        """spec -> plan -> the first part built, then the run is cut."""
        open(self.path("spec.md"), "w").write("a plate and a pin")
        sess = self.session(worker=[GOOD % "plate", RuntimeError("stopped by user")], strong=STEPS)
        with self.assertRaises(RuntimeError):
            sess._mech_turn("thiết kế tấm và chốt", "qwen")
        self.assertTrue(os.path.isfile(self.path("plan.py")) and os.path.isfile(self.path("work/tasks/plate.py")))
        self.asked.clear()

    def test_continue_builds_only_what_is_left_and_asks_no_new_plan(self):
        self.interrupted_build()
        for word in ("tiếp tục", "Tiếp tục nhé.", "dựng."):
            FakeBox.grades = [3]
            sess = self.session(worker=[GOOD % "pin"])
            sess._mech_turn(word, "qwen")
            self.assertEqual([w for w, _ in self.asked if w == "strong"], [], word)
            self.assertTrue(os.path.isfile(self.path("work/tasks/pin.py")), word)
            self.assertEqual([e["kind"] for e in sess.events if e["kind"] in ("mech_plan", "mech_result")], ["mech_result"], word)
        self.assertEqual(len([1 for w, _ in self.asked if w == "worker"]), 1)          # only the first of these had a part left to build

    def test_another_message_leaves_the_built_parts_alone_and_says_what_to_type(self):
        self.interrupted_build()
        sess = self.session()
        sess._mech_turn("làm cái tấm dày hơn", "qwen")
        self.assertEqual(self.asked, [])
        self.assertTrue(os.path.isfile(self.path("work/tasks/plate.py")))
        text = self.finals(sess)[-1]
        for needed in ("chưa được thực hiện", "1 chi tiết đã dựng", "`tiếp tục`", "`lập lại kế hoạch`"):
            self.assertIn(needed, text)

    def test_a_new_plan_is_made_when_asked_for_by_name_and_waits_for_a_click(self):
        self.interrupted_build()
        os.remove(self.path("work", [f for f in os.listdir(self.path("work")) if f.startswith("design-")][0]))
        sess = self.session(strong=STEPS)
        sess._mech_turn("Lập lại kế hoạch", "qwen")
        self.assertTrue(self.asked and all(w == "strong" for w, _ in self.asked))
        self.assertFalse(os.path.isfile(self.path("work/tasks/plate.py")))
        self.assertNotIn("chưa được đưa vào", self.finals(sess)[-1]); self.assertIn("Duyệt", self.finals(sess)[-1])

    def test_interrupted_while_writing_the_specification(self):
        sess = self.session(strong=[RuntimeError("stopped by user")])
        with self.assertRaises(RuntimeError):
            sess._mech_turn("thiết kế giá đỡ rộng 80", "qwen")
        self.assertFalse(os.path.isfile(self.path("spec.md")))
        self.asked.clear()
        sess = self.session(strong=["the spec"] + STEPS, worker=[GOOD % "plate", GOOD % "pin"])
        FakeBox.grades = [3]
        sess._mech_turn("tiếp tục", "qwen")
        self.assertIn("giá đỡ rộng 80", self.asked[0][1]); self.assertNotIn("tiếp tục", self.asked[0][1])
        self.assertTrue(os.path.isfile(self.path("work/tasks/pin.py")))

    def test_continue_in_an_empty_project_asks_for_a_request(self):
        sess = self.session()
        for word in ("tiếp tục", "dựng"):
            with self.assertRaisesRegex(ValueError, "Chưa có gì để tiếp tục"):
                sess._mech_turn(word, "qwen")
        self.assertEqual(self.asked, [])

    def test_stopping_during_an_advisor_call_is_reported_as_stopped(self):
        stop = []

        def strong(system, user):
            stop.append(1)
            raise RuntimeError("advisor agy: stopped by user (or any other failure)")
        p = engine.Project(self.dir, None, strong, FakeBox, log=lambda m: None, should_stop=lambda: bool(stop))
        with self.assertRaises(RuntimeError) as c:
            p.plan("a pin")
        self.assertEqual(str(c.exception), "stopped by user")
        self.assertIn("advisor agy", p.state["calls"][-1]["error"])

    def test_which_messages_are_commands(self):
        from cadfabric import docqa
        from cadfabric.mech import commands
        import unicodedata
        for text, want in (("tiếp tục", "continue"), ("  TIẾP TỤC  đi nhé!", "continue"), (unicodedata.normalize("NFD", "tiếp tục"), "continue"), ("dựng tiếp giúp tôi", "continue"),
                           ("dựng", "run"), ("Duyệt.", "run"), ("lập lại kế hoạch", "replan"), ("replan", "replan"),
                           ("tiếp tục nhưng đổi cửa", ""), ("dựng thêm một cái cửa", ""), ("lập kế hoạch cho kho 18m", ""), ("", ""), ("đi", "")):
            self.assertEqual(commands.command(text), want, text)
            if want:                                                       # never sent to the question answering instead
                kind = docqa.classify_turn(text, ask_fast=lambda s, u: '{"intent": "chat"}', has_part=False)[0]
                self.assertEqual(kind, "", text)


class AdvisorTimeLimit(unittest.TestCase):
    def test_two_hours_by_default_and_between_one_and_four(self):
        from cadfabric import config
        self.assertEqual(config.advisor_seconds(dict(config.DEFAULTS)), 7200)
        for raw, hours in ((None, 2), ("", 2), (1, 1), (3, 3), (9, 4), (0.2, 1), ("junk", 2)):
            self.assertEqual(config.advisor_seconds({"advisor_hours": raw}), hours * 3600, raw)
        base = {"url": "http://127.0.0.1:1/v1/chat/completions", "planner": "nothink"}
        for raw, want in ((None, 2), (3, 3), (99, 4), (-1, 1)):
            clean, err = config.validate_settings(dict(base, advisor_hours=raw))
            self.assertEqual((err, clean["advisor_hours"]), ("", want), raw)
        self.assertEqual(config.validate_settings(dict(base, advisor_hours="x"))[1], "invalid advisor_hours")

    def test_the_cad_advisor_gets_the_configured_limit(self):
        from unittest import mock
        from cadfabric import advisors, config
        from cadfabric.mech import models
        seen = []
        with mock.patch.object(advisors, "ask_metered", lambda adv, user, cfg, timeout, **kw: (seen.append(timeout), ("ok", "", {}))[1]):
            for cfg in (dict(config.DEFAULTS), dict(config.DEFAULTS, advisor_hours=4)):
                models.strong(cfg, "agy", "sys", "user", model="m")
        self.assertEqual(seen, [7200, 14400])


class MultiMaterialRenderingTests(unittest.TestCase):
    def test_stepmesh_and_blender_anim_semantics(self):
        from cadfabric import stepmesh
        self.assertEqual(stepmesh._part_color("pier_rc_A1", None), "#b9bec4")
        self.assertEqual(stepmesh._part_color("col_stage1_outer_A1", None), "#3b5d80")
        self.assertEqual(stepmesh._part_color("roof_skylight_ridge", None), "#73b8e8")
        self.assertEqual(stepmesh._part_color("floor_safety_curb_W", None), "#e27024")
        self.assertEqual(stepmesh._part_color("wear_pad_set_12_A1_1", None), "#c78e38")
        # Spider colors stay intact
        self.assertEqual(stepmesh._part_color("servo_L1", None), "#2f3542")
        self.assertEqual(stepmesh._part_color("pcb_main", None), "#216e4e")
        # Blender animation script supports custom META colors & list-style LOCKED joints
        src = open(os.path.join(os.path.dirname(stepmesh.__file__), "mech", "blender_anim.py"), encoding="utf-8").read()
        self.assertIn("fnmatchcase", src)
        self.assertIn('j.get("animate", True)', src)
        self.assertIn('mat_col_slate', src)
        self.assertIn('meta.get("ground_z")', src)
        self.assertIn('cam_cfg.get("az_start"', src)

    def test_studio_framing_ground_z_and_camera_overrides(self):
        import importlib
        import sys
        import types
        from unittest import mock
        fake_bpy = types.ModuleType("bpy")
        fake_mu = types.ModuleType("mathutils")
        fake_mu.Quaternion = object
        fake_mu.Vector = object
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mu}):
            ba_mod = importlib.import_module("cadfabric.mech.blender_anim")
            st = ba_mod._compute_studio_framing((-12.5, -7.5, -1.0), (12.5, 7.5, 20.5), {
                "ground_z": 0.0,
                "camera": {"az_start": -52.0, "el_deg": 21.0, "distance_scale": 1.38, "plinth_color": [0.94, 0.95, 0.97]},
            })
            self.assertAlmostEqual(st["center"][2], 10.25, places=3)
            self.assertAlmostEqual(st["plinth_z"], -0.041, places=4)
            self.assertEqual(st["plinth_color"], (0.94, 0.95, 0.97, 1.0))
            self.assertEqual(st["az_start"], -52.0)
            self.assertEqual(st["distance_scale"], 1.38)


if __name__ == "__main__":
    unittest.main()
