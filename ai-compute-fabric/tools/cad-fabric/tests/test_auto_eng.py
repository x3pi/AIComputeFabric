"""Tests for CadFabric 0.13.0 autonomous engineering research, sandbox calc loop, and Smart-Diff revision."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cadfabric import __version__, advisors, config, docqa, web
from cadfabric.mech import cad_diag, cadlib, commands, engine, englib, models, prompts, reqcheck, sandbox


class _FakeBox:
    """Minimal local tempdir sandbox running pure-Python scripts (`python calc.py`, `list_tasks.py`)."""

    def __init__(self, tag="test"):
        self.tag = tag
        self._dir = tempfile.TemporaryDirectory(prefix="cf-ae-box-")
        self.cwd = self._dir.name
        self.put("build123d.py", "Compound = object\nPos = lambda *a: None\nBox = lambda *a: None\n")

    def put(self, rel, text):
        p = os.path.join(self.cwd, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def run(self, argv, timeout=60):
        cmd = [sys.executable if a == "python" else a for a in argv]
        r = subprocess.run(cmd, cwd=self.cwd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def close(self):
        self._dir.cleanup()


class EnglibTests(unittest.TestCase):
    def test_structural_and_kinematic_helpers(self):
        s = englib.shs(500, 16)
        self.assertGreater(s["I_mm4"], 1.0e9)
        self.assertGreater(s["kg_m"], 200.0)
        b = englib.ec3_buckling(s["A_mm2"], s["I_mm4"], 18000, fy_MPa=355, curve="a")
        self.assertGreater(b["N_b_Rd_kN"], 5000.0)
        self.assertGreater(b["chi"], 0.4)

        r = englib.wire_rope_6x36(16, safety_factor=3.0)
        self.assertAlmostEqual(r["mbf_kN"], 173.0)
        self.assertAlmostEqual(r["wll_kN"], 173.0 / 3.0)

        h = englib.hbeam("H300")
        self.assertGreater(h["Ix_mm4"], h["Iy_mm4"])
        self.assertGreater(englib.rhs(400, 200, 12)["Ix_mm4"], englib.rhs(400, 200, 12)["Iy_mm4"])
        self.assertGreater(englib.chs(400, 12)["I_mm4"], 1.0e8)

        bt = englib.bolt_iso(24, "8.8", shear_planes=2)
        pn = englib.pin_ec3(50, 20)
        self.assertGreater(bt["Fv_Rd_kN"], 200.0)
        self.assertGreater(pn["Rd_kN"], 300.0)

        sc = englib.stepped_column_flex([(6000, 1.2e9, 50000), (6000, 7.0e8, 40000), (6000, 4.0e8, 0)],
                                        P_axial_kN=250.0, H_top_kN=12.0, q_wind_kN_per_m=1.2)
        self.assertAlmostEqual(sc["total_height_mm"], 18000.0)
        self.assertGreater(sc["tip_deflection_mm"], 0.0)
        self.assertGreater(englib.p_delta_factor(250.0, sc["min_N_cr_kN"])["alpha_cr"], 1.0)

        tk = englib.tilt_up_kinematics(18000, -14000, -1500, 6000, attach_s_mm=4500, mass_kg=4500, theta_deg=5.0)
        self.assertGreater(tk["T_cable_kN"], 0.0)
        self.assertGreater(englib.hydraulic_thrust_kN(160, 90, 210, extend=True), 300.0)
        self.assertGreater(englib.concrete_cone_ec2(400, 30)["N_Rd_c_kN"], 80.0)
        self.assertGreater(englib.pier_stability(600, 4000, 50, 2000)["SF_overturn"], 5.0)

    def test_ast_guard_and_calc_suite(self):
        self.assertEqual(englib.inspect_calc_script("import englib\ns = englib.CalcSuite()\ns.check('C1', True)\ns.emit()\n"), "")
        self.assertIn("forbidden", englib.inspect_calc_script("import subprocess\n"))
        self.assertIn("forbidden", englib.inspect_calc_script("open('/etc/passwd')\n"))
        self.assertIn("SyntaxError", englib.inspect_calc_script("def x(: pass"))

        suite = englib.CalcSuite()
        suite.set_param("col_b_mm", 500)
        suite.check("C1", lambda: (True, "margin ok"), text="buckling")
        suite.check("C2", lambda: 1 / 0, text="div0")
        s = suite.summary()
        self.assertEqual((s["passed"], s["total"]), (1, 2))
        self.assertIn("ZeroDivisionError", s["results"][1]["detail"])


class AdvisorsAndModelsTests(unittest.TestCase):
    def test_agy_cli_web_allows_search_web_and_read_url(self):
        with mock.patch("cadfabric.advisors.find_exe", return_value="/usr/bin/agy"):
            argv, _ = advisors.cli_argv({"id": "agy", "type": "cli", "preset": "agy", "web": True}, config.DEFAULTS, "/tmp")
        perms = json.loads(argv[argv.index("--settings") + 1])["permissions"]["allow"]
        self.assertIn("read_url(*)", perms)
        self.assertIn("search_web(*)", perms)

    def test_public_web_search_strips_html_and_handles_offline(self):
        html = (
            b'<a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fec3">EC3 <b>SHS</b></a>'
            b'<a class="result__snippet">Buckling curve a for hot-finished hollow sections.</a>'
        )
        fake_resp = mock.MagicMock()
        fake_resp.read.return_value = html
        fake_cm = mock.MagicMock()
        fake_cm.__enter__.return_value = fake_resp
        with mock.patch("urllib.request.urlopen", return_value=fake_cm):
            hits = advisors.public_web_search(["EN 1993-1-1 SHS buckling"])
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["url"], "https://example.org/ec3")
        self.assertIn("EC3 SHS", hits[0]["title"])

        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertEqual(advisors.public_web_search(["offline query"]), [])

    def test_stage_effort_keeps_spec_low_and_auto_eng_high(self):
        self.assertEqual(models.stage_effort("spec", "high", "auto"), "low")
        for st in ("spec-research", "spec-calc", "spec-revise", "plan-revise"):
            self.assertEqual(models.stage_effort(st, "high", "auto"), "high", st)

        with mock.patch("cadfabric.advisors.ask_metered", return_value=("OK", "", {"usd": 0.01})) as m_ask:
            models.strong(config.DEFAULTS, "agy", "sys", "usr", stage="spec-research", web=True)
        self.assertTrue(m_ask.call_args[0][0].get("web"))


class SmartDiffAndAutoEngPipelineTests(unittest.TestCase):
    def test_strip_private_blocks(self):
        raw = "Design mast for user@acme.com /home/pi/secret/plan.pdf\n\nATTACHED FILES:\nsecret contents"
        cleaned = engine.strip_private_blocks(raw)
        self.assertNotIn("user@acme.com", cleaned)
        self.assertNotIn("/home/pi", cleaned)
        self.assertNotIn("secret contents", cleaned)

    def test_unchanged_tasks_keeps_unaffected_solid_definitions(self):
        old_plan = """COL_W = 400
ROOF_W = 25000
def check_col(s):
    assert COL_W >= 400
def check_roof(s):
    assert ROOF_W >= 20000
TASKS = [("col", "Build column using COL_W"), ("roof", "Build roof using ROOF_W")]
def assemble(P):
    return P, {}
"""
        new_plan = """COL_W = 500
ROOF_W = 25000
def check_col(s):
    assert COL_W >= 500
def check_roof(s):
    assert ROOF_W >= 20000
TASKS = [("col", "Build column using COL_W"), ("roof", "Build roof using ROOF_W")]
def assemble(P):
    return P, {}
"""
        kept = engine.unchanged_tasks(old_plan, new_plan, {"col": "w = COL_W", "roof": "w = ROOF_W"})
        self.assertEqual(kept, {"roof"})

    def test_plan_auto_eng_calc_iteration_and_smart_diff_revise(self):
        with tempfile.TemporaryDirectory() as td:
            events = []
            calls = []

            def fake_strong(sys_p, usr_p, stage=None, web=False):
                calls.append((stage, web))
                if stage == "spec-research":
                    if "queries" in sys_p:
                        return '```json\n{"queries": ["EN 10219 SHS buckling"]}\n```', {"usd": 0.01}
                    return "# Research\nUse SHS 500x16 per EN 1993-1-1.", {"usd": 0.02}
                if stage == "spec-calc":
                    calc_n = sum(1 for st, _ in calls if st == "spec-calc")
                    if calc_n == 1:
                        return (
                            "```python\nimport englib\ns = englib.CalcSuite()\ns.set_param('col_b_mm', 300)\n"
                            "s.check('B1', lambda: (False, '300mm buckled'), text='buckling')\ns.emit()\n```",
                            {"usd": 0.01},
                        )
                    return (
                        "```python\nimport englib\ns = englib.CalcSuite()\ns.set_param('col_b_mm', 500)\n"
                        "s.check('B1', lambda: (englib.shs(500, 16)['I_mm4'] > 1e9, 'SHS500 OK'), text='buckling')\ns.emit()\n```",
                        {"usd": 0.01},
                    )
                if stage == "spec":
                    self.assertIn("col_b_mm", usr_p)
                    return "# Test Machine\n- R1: column width 500 mm\n", {"usd": 0.01}
                if stage == "plan-design":
                    return (
                        "```python\nCOL_W = 500\nROOF_W = 25000\n"
                        "TASKS = [('col', 'Column COL_W'), ('roof', 'Roof ROOF_W')]\n```",
                        {"usd": 0.01},
                    )
                if stage == "plan-assembly":
                    return "```python\ndef assemble(P):\n    return P, {}\n```", {"usd": 0.01}
                if stage == "spec-revise":
                    return "# Test Machine\n- R1: column width 550 mm\n", {"usd": 0.01}
                if stage == "plan-revise":
                    return (
                        "```python\nCOL_W = 550\nTASKS = [('col', 'Column COL_W'), ('roof', 'Roof ROOF_W')]\n"
                        "def assemble(P):\n    return P, {}\n```",
                        {"usd": 0.01},
                    )
                raise AssertionError("unexpected stage %r" % stage)

            p = engine.Project(
                td,
                worker=lambda s, u: ("", {}),
                strong=fake_strong,
                box=lambda tag: _FakeBox(tag),
                log=lambda m: None,
                on_event=lambda k, **kw: events.append((k, kw)),
                auto_eng=True,
                web_search=True,
                spec_crosscheck=False,     # its own test: tests/test_triage.py
            )
            with mock.patch("cadfabric.advisors.public_web_search", return_value=[
                {"query": "EN 10219 SHS buckling", "title": "EC3", "url": "https://example.org", "snippet": "SHS buckling"}
            ]):
                tasks = p.plan("Thiet ke khung nha kho SHS 18m")
            self.assertEqual([t[0] for t in tasks], ["col", "roof"])
            self.assertTrue(os.path.isfile(p.path("research.md")))
            self.assertTrue(os.path.isfile(p.path("calc.py")))
            self.assertTrue(os.path.isfile(p.path("calc_report.md")))
            cj = json.loads(p.read("work/calc.json"))
            self.assertEqual((cj["passed"], cj["total"], cj["params"]["col_b_mm"]), (1, 1, 500))
            eng_evs = [kw for k, kw in events if k == "mech_engineering"]
            self.assertEqual(len(eng_evs), 1)
            self.assertEqual(eng_evs[0]["passed"], 1)

            # Simulate finished tasks before Smart-Diff revision
            p.write("work/tasks/col.py", "def task_col():\n    return COL_W\n")
            p.write("work/tasks/roof.py", "def task_roof():\n    return ROOF_W\n")
            p.state["tasks"] = {"col": {"by": "worker"}, "roof": {"by": "worker"}}
            p.save()

            with mock.patch("cadfabric.advisors.public_web_search", return_value=[]):
                rev = p.revise("Nang cap cot len 550mm")
            self.assertEqual(rev["kept"], ["roof"])
            self.assertEqual(rev["rebuilt"], ["col"])
            self.assertTrue(os.path.isfile(p.path("work/tasks/roof.py")))
            self.assertFalse(os.path.isfile(p.path("work/tasks/col.py")))


class RoutingAndWebRevisionTests(unittest.TestCase):
    def test_version_and_commands_and_routing(self):
        self.assertEqual(__version__, __import__("re").search(r'^version = "([^"]+)"', open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "pyproject.toml"), encoding="utf-8").read(), __import__("re").M).group(1))
        self.assertFalse(commands.is_revision_request("làm cái tấm dày hơn"))
        self.assertTrue(commands.is_revision_request("nâng cấp cột sang SHS 500 và tính lại"))
        self.assertTrue(commands.is_revision_request("cải thiện kết cấu cột khung thép"))
        self.assertTrue(docqa.is_greeting("Hello"))
        self.assertTrue(docqa.is_greeting("helo"))
        self.assertTrue(docqa.is_greeting("xin chào!"))
        self.assertFalse(docqa.is_greeting("tóm tắt"))
        self.assertEqual(docqa.classify_turn("Hello", auto_eng=True), ("search", "Hello", []))
        self.assertEqual(docqa.classify_turn("helo", auto_eng=True), ("search", "helo", []))
        self.assertEqual(docqa.route_research("so sánh thép hộp vuông và ống tròn cho nhà kho", auto_eng=True)[0], "search")
        self.assertEqual(docqa.route_research("thiết kế nhà kho 18m bằng thép hộp vuông", auto_eng=True)[0], "")
        self.assertTrue(advisors.foreign_to_gateway("gemini-4-carbon-high"))
        self.assertFalse(advisors.foreign_to_gateway("qwen3-coder"))
        seen_kw = []
        fake_llm = mock.MagicMock()
        fake_llm.chat.side_effect = lambda msgs, **kw: (seen_kw.append(kw) or {"content": "Chào bạn!", "_usage": {}})
        ans, _ = advisors.chat_model(config.DEFAULTS, "nothink", fake_llm, "sys", "Hello", submodel="gemini-4-carbon-high")
        self.assertEqual(ans, "Chào bạn!")
        self.assertNotIn("model", seen_kw[0])
        self.assertEqual(docqa.infer_design_mode("thiết kế khung giàn"), "mech")
        self.assertEqual(docqa.route_research("nghiên cứu tiêu chuẩn và thiết kế cột nâng 18m", auto_eng=True)[0], "")
        self.assertEqual(
            docqa.route_research("bạn cải thiện bản nhà kho trước đó sao giải quyết yêu cầu 3 bài toán và tham chiếu patent tính toán sức bền", auto_eng=True)[0],
            "",
        )
        self.assertEqual(docqa.route_research("khoan thiết kế, phân tích phương án trước", auto_eng=True)[0], "search")
        self.assertEqual(docqa.route_research("Thiết kế cơ sở dữ liệu SQL quản lý kho", auto_eng=True)[0], "search")
        self.assertEqual(docqa.route_research("/autoeng thiết kế dầm chịu gió", auto_eng=False)[0], "")

    def test_mech_default_mode_and_model_priority(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            with open(os.path.join(td, "plan.py"), "w") as f:
                f.write("TASKS = []\n")
            with open(os.path.join(td, "out", "assembly.step"), "w") as f:
                f.write("ISO-10303-21;")
            with open(os.path.join(td, "out", "assembly_xem.glb"), "w") as f:
                f.write("glb")
            # Even if auxiliary GLB has newer mtime, assembly.step is active first in mech mode
            os.utime(os.path.join(td, "out", "assembly.step"), (1000, 1000))
            os.utime(os.path.join(td, "out", "assembly_xem.glb"), (2000, 2000))
            sess = web.Session(None, dict(config.DEFAULTS, workspace=td))
            self.assertEqual(sess.state(0)["design_mode"], "mech")
            self.assertEqual(web.public_settings(dict(config.DEFAULTS))["design_mode"], "mech")
            listed = sess.list_project_models()
            self.assertEqual(listed["active"], "mech:out/assembly.step")
            sess.close()

    def test_mech_turn_interrupted_build_guard_and_revise_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = dict(config.DEFAULTS, workspace=td, design_mode="mech", planner="nothink", mech_auto_run=False)
            sess = web.Session(None, cfg)
            # Interrupted build: plan.py + built plate.py, NO out/assembly.step
            with open(os.path.join(td, "spec.md"), "w") as f:
                f.write("# Plate\n")
            with open(os.path.join(td, "plan.py"), "w") as f:
                f.write("TASKS = [('plate', 'p')]\n")
            os.makedirs(os.path.join(td, "work", "tasks"), exist_ok=True)
            with open(os.path.join(td, "work", "tasks", "plate.py"), "w") as f:
                f.write("def task_plate(): return None\n")
            with open(os.path.join(td, "work", "state.json"), "w") as f:
                json.dump({"calls": [], "tasks": {"plate": {"by": "worker"}}, "usd": 0.0, "assembly": []}, f)

            sess._mech_turn("làm cái tấm dày hơn", "nothink")
            self.assertIn("chưa được thực hiện", sess.events[-1]["text"])

            # Completed build + revision intent calls p.revise instead of blocking
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            with open(os.path.join(td, "out", "assembly.step"), "w") as f:
                f.write("ISO-10303-21;")
            fake_proj = mock.MagicMock()
            fake_proj.path.side_effect = lambda rel: os.path.join(td, rel)
            fake_proj.built.return_value = ["plate"]
            fake_proj.read.return_value = "# revised"
            fake_proj.state = {"usd": 0.12}
            fake_proj.opt = {"auto_eng": True}
            fake_proj.revise.return_value = {"tasks": [("plate", "p2")], "kept": [], "rebuilt": ["plate"], "eng": None}
            fake_proj.checks_summary.return_value = {}
            with mock.patch.object(sess, "_mech_project", return_value=fake_proj):
                sess._mech_turn("sửa thiết kế tấm dày hơn", "nothink")
            fake_proj.revise.assert_called_once()
            sess.close()

    def test_server_settings_while_busy_and_stepmesh_cache(self):
        import http.client, threading
        self.assertGreaterEqual(web.Server.request_queue_size, 64)
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as xdg:
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            step_path = os.path.join(td, "out", "assembly.step")
            with open(step_path, "w") as f:
                f.write("ISO-10303-21;")
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}):
                cfg = dict(config.DEFAULTS, workspace=td, url="http://127.0.0.1:18080/v1/chat/completions")
                fake_be = mock.MagicMock()
                fake_be.measure.return_value = None
                fake_be.history = []
                srv = web.serve(None, cfg, "127.0.0.1", 0, token="tok", backend=fake_be, quiet=True)
                srv.hosts.add("127.0.0.1:%d" % srv.port)
                srv.hosts.add("localhost:%d" % srv.port)
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                try:
                    hdr = {"Cookie": "%s=tok" % web.cookie_name(srv.port), "X-Requested-With": "cadfabric", "Content-Type": "application/json"}

                    def post_json(path, body):
                        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                        c.request("POST", path, json.dumps(body), hdr)
                        r = c.getresponse()
                        data = json.loads(r.read())
                        c.close()
                        return r.status, data

                    def get_raw(path):
                        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                        c.request("GET", path, headers={"Cookie": "%s=tok" % web.cookie_name(srv.port)})
                        r = c.getresponse()
                        data = r.read()
                        c.close()
                        return r.status, data

                    srv.sess.busy = True
                    st_same, _ = post_json("/api/settings", {"url": cfg["url"], "model": "", "planner": "nothink", "worker": "qwen", "workspace": td})
                    self.assertEqual(st_same, 200)
                    with tempfile.TemporaryDirectory() as td2:
                        st_diff, _ = post_json("/api/settings", {"url": cfg["url"], "model": "", "planner": "nothink", "worker": "qwen", "workspace": td2})
                        self.assertEqual(st_diff, 409)
                    srv.sess.busy = False

                    payload = b'{"size":[1,1,1],"faces":[],"parts":[]}'
                    calls = []

                    def fake_run(cmd, **kw):
                        calls.append(cmd)
                        return mock.MagicMock(returncode=0, stdout=payload, stderr=b"")

                    with mock.patch("cadfabric.web.subprocess.run", side_effect=fake_run):
                        s1, d1 = get_raw("/api/stepmesh?path=out/assembly.step")
                        s2, d2 = get_raw("/api/stepmesh?path=out/assembly.step")
                    self.assertEqual((s1, d1), (200, payload))
                    self.assertEqual((s2, d2), (200, payload))
                    self.assertEqual(len(calls), 1)
                finally:
                    srv.shutdown()
                    srv.sess.close()

    def test_greeting_routing_and_model_sizes(self):
        import http.client, http.server, threading, time
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as xdg:
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            with open(os.path.join(td, "plan.py"), "w") as f:
                f.write("TASKS = []\n")
            with open(os.path.join(td, "out", "assembly.step"), "w") as f:
                f.write("ISO-10303-21;STEP_DATA;")

            class Fake503(http.server.BaseHTTPRequestHandler):
                def log_message(self, *a):
                    pass

                def do_POST(self):
                    self.rfile.read(int(self.headers.get("Content-Length") or 0))
                    self.send_response(503)
                    self.send_header("Content-Length", "3")
                    self.end_headers()
                    self.wfile.write(b"503")

            gw = http.server.HTTPServer(("127.0.0.1", 0), Fake503)
            threading.Thread(target=gw.serve_forever, daemon=True).start()
            try:
                with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}):
                    cfg = dict(
                        config.DEFAULTS,
                        workspace=td,
                        url="http://127.0.0.1:%d/v1/chat/completions" % gw.server_address[1],
                        planner="agy",
                        ask_external=True,
                    )
                    fake_be = mock.MagicMock()
                    fake_be.measure.return_value = None
                    fake_be.history = []
                    srv = web.serve(None, cfg, "127.0.0.1", 0, token="tok", backend=fake_be, quiet=True)
                    srv.hosts.add("127.0.0.1:%d" % srv.port)
                    srv.hosts.add("localhost:%d" % srv.port)
                    t = threading.Thread(target=srv.serve_forever, daemon=True)
                    t.start()
                    try:
                        listed = srv.sess.list_project_models()
                        self.assertGreater(listed["models"][0]["size"], 0)
                        hdr = {"Cookie": "%s=tok" % web.cookie_name(srv.port), "X-Requested-With": "cadfabric", "Content-Type": "application/json"}

                        def post_json(path, body):
                            c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                            c.request("POST", path, json.dumps(body), hdr)
                            r = c.getresponse()
                            data = json.loads(r.read())
                            c.close()
                            return r.status, data

                        dc_st, dc_d = post_json("/api/docs_check", {"text": "hello", "docs": "auto", "planner": "agy"})
                        self.assertEqual(dc_st, 200)
                        self.assertTrue(dc_d["research"])
                        self.assertTrue(dc_d["greeting"])

                        t0 = time.time()
                        st, sd = post_json("/api/send", {"text": "hello", "docs": "auto", "planner": "agy"})
                        self.assertEqual((st, sd.get("ok")), (200, True))
                        for _ in range(30):
                            if not srv.sess.busy:
                                break
                            time.sleep(0.05)
                        elapsed = time.time() - t0
                        self.assertLess(elapsed, 1.5)
                        self.assertFalse(srv.sess.busy)
                        evs = srv.sess.events
                        user_ev = next(e for e in evs if e.get("kind") == "user")
                        self.assertEqual(user_ev.get("research"), "Qwen")
                        self.assertFalse(any(e.get("kind") == "skill_blocked" for e in evs))
                        ans_ev = next(e for e in evs if e.get("kind") == "research_answer")
                        self.assertTrue(ans_ev.get("text"))
                    finally:
                        srv.shutdown()
                        srv.sess.close()
            finally:
                gw.shutdown()

    def test_localstorage_guarded_in_web_page_and_general_chat_phase(self):
        import http.client
        import pathlib
        import re
        import threading
        import time

        html_path = pathlib.Path(web.__file__).with_name("web_page.html")
        src = html_path.read_text(encoding="utf-8")
        self.assertIn("function ensurePollLoop()", src)
        script = src.split("<script>", 1)[1].rsplit("</script>", 1)[0]
        for line in script.splitlines():
            if "localStorage" in line:
                self.assertRegex(line, r"try\s*\{.*localStorage.*\}\s*catch", f"Unwrapped localStorage line: {line!r}")

        with tempfile.TemporaryDirectory(prefix="cf-chat-") as tmp, tempfile.TemporaryDirectory() as xdg:
            ws_dir = os.path.join(tmp, "ws")
            os.makedirs(ws_dir)
            with open(os.path.join(ws_dir, "notes.md"), "w", encoding="utf-8") as fh:
                fh.write("# Python vs JavaScript notes\nSecret warehouse spec: C45 steel.\n")
            fake_be = mock.MagicMock()
            fake_be.measure.return_value = None
            fake_be.history = []
            seen = {}

            def _fake_chat(c, model, llm, sys_p, prompt, **kw):
                seen["model"] = model
                seen["sys_p"] = sys_p
                seen["prompt"] = prompt
                seen["web"] = kw.get("web")
                return ("Python mạnh về AI/backend còn JavaScript chạy trực tiếp trên trình duyệt.", {"input": 10, "output": 12, "usd": 0})

            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}), \
                    mock.patch("cadfabric.advisors.chat_model", side_effect=_fake_chat):
                cfg = dict(config.DEFAULTS, workspace=ws_dir, planner="qwen")
                srv = web.serve(None, cfg, "127.0.0.1", 0, token="tok", backend=fake_be, quiet=True)
                srv.hosts.add("127.0.0.1:%d" % srv.port)
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                try:
                    hdr = {"Cookie": "%s=tok" % web.cookie_name(srv.port), "X-Requested-With": "cadfabric", "Content-Type": "application/json"}
                    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                    c.request("POST", "/api/send", json.dumps({"text": "Python khác gì JavaScript?", "docs": "auto", "planner": "qwen"}), hdr)
                    r = c.getresponse()
                    self.assertEqual(r.status, 200)
                    c.close()
                    for _ in range(40):
                        if not srv.sess.busy:
                            break
                        time.sleep(0.05)
                    self.assertFalse(srv.sess.busy)
                    evs = srv.sess.events
                    phases = [e.get("what") for e in evs if e.get("kind") == "phase"]
                    self.assertIn("chat", phases)
                    self.assertNotIn("research-ask", phases)
                    ans_ev = next(e for e in evs if e.get("kind") == "research_answer")
                    self.assertTrue(ans_ev.get("chat"))
                    self.assertEqual(ans_ev.get("read_files"), [])
                    self.assertEqual(seen["model"], "nothink")
                    self.assertFalse(seen["web"])
                    self.assertNotIn("C45 steel", seen["prompt"])
                finally:
                    srv.shutdown()
                    srv.sess.close()

    def test_multi_design_subfolders_and_version_forking(self):
        import http.client
        import threading

        self.assertFalse(commands.is_new_design_request("làm cái tấm dày hơn"))
        self.assertTrue(commands.is_new_design_request("dựng một bình trà mới"))
        self.assertTrue(commands.is_new_design_request("/new bình trà"))

        with tempfile.TemporaryDirectory(prefix="cf-multi-") as tmp, tempfile.TemporaryDirectory() as xdg:
            ws = os.path.join(tmp, "nha-kho")
            os.makedirs(os.path.join(ws, "work", "tasks"), exist_ok=True)
            os.makedirs(os.path.join(ws, "out"), exist_ok=True)
            with open(os.path.join(ws, "spec.md"), "w", encoding="utf-8") as f:
                f.write("# Root Warehouse v1\n")
            with open(os.path.join(ws, "plan.py"), "w", encoding="utf-8") as f:
                f.write("TASKS = [('plate', 'root plate')]\n")
            with open(os.path.join(ws, "work", "tasks", "plate.py"), "w", encoding="utf-8") as f:
                f.write("# root-v1-plate\ndef task_plate(): return None\n")
            with open(os.path.join(ws, "work", "state.json"), "w", encoding="utf-8") as f:
                json.dump({"calls": [], "tasks": {"plate": {"by": "worker"}}, "usd": 0.0, "assembly": []}, f)
            with open(os.path.join(ws, "out", "assembly.step"), "w", encoding="utf-8") as f:
                f.write("ISO-10303-21;ROOT_V1;")

            # Also seed a Blender scene: teapot
            sc_dir = os.path.join(ws, "teapot.scene")
            os.makedirs(os.path.join(sc_dir, "parts"), exist_ok=True)
            with open(os.path.join(ws, "teapot.blend"), "wb") as f:
                f.write(b"BLENDER_TEAPOT")
            with open(os.path.join(sc_dir, "plan.json"), "w", encoding="utf-8") as f:
                json.dump({"parts": [{"id": "body", "spec": "teapot body"}]}, f)
            with open(os.path.join(sc_dir, "parts", "body.py"), "w", encoding="utf-8") as f:
                f.write("# teapot body\n")

            fake_be = mock.MagicMock()
            fake_be.measure.return_value = None
            fake_be.history = []

            seen_dirs = []
            seen_edits = []

            def _make_fake_proj(mech_dir, *a, **kw):
                seen_dirs.append(mech_dir)
                fp = mock.MagicMock()
                fp.path.side_effect = lambda rel: os.path.join(mech_dir, *rel.split("/"))
                fp.read.side_effect = lambda rel, default="": (open(os.path.join(mech_dir, *rel.split("/")), encoding="utf-8").read()
                                                               if os.path.isfile(os.path.join(mech_dir, *rel.split("/"))) else default)
                fp.built.side_effect = lambda: (
                    [n[:-3] for n in os.listdir(os.path.join(mech_dir, "work", "tasks")) if n.endswith(".py")]
                    if os.path.isdir(os.path.join(mech_dir, "work", "tasks")) else []
                )
                fp.state = {"usd": 0.05, "calls": [{"who": "worker"}]}
                fp.opt = {"auto_eng": False}
                fp.checks_summary.return_value = {}

                def _plan(req):
                    os.makedirs(os.path.join(mech_dir, "work", "tasks"), exist_ok=True)
                    os.makedirs(os.path.join(mech_dir, "out"), exist_ok=True)
                    with open(os.path.join(mech_dir, "spec.md"), "w", encoding="utf-8") as sf:
                        sf.write(req)
                    with open(os.path.join(mech_dir, "plan.py"), "w", encoding="utf-8") as pf:
                        pf.write("TASKS = [('body', 'teapot body')]\n")
                    with open(os.path.join(mech_dir, "work", "tasks", "body.py"), "w", encoding="utf-8") as tf:
                        tf.write("def task_body(): return None\n")
                    with open(os.path.join(mech_dir, "out", "assembly.step"), "w", encoding="utf-8") as stp:
                        stp.write("ISO-10303-21;NEW_OBJ;")
                    return [("body", "teapot body")]

                def _edit(tn, req):
                    seen_edits.append((mech_dir, tn, req))
                    return {"grade": {"passed": 1, "total": 1}}

                fp.plan.side_effect = _plan
                fp.run.return_value = {"grade": {"passed": 1, "total": 1}}
                fp.edit_task.side_effect = _edit
                return fp

            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}):
                cfg = dict(config.DEFAULTS, workspace=ws, planner="nothink", design_mode="mech")
                srv = web.serve(None, cfg, "127.0.0.1", 0, token="tok", backend=fake_be, quiet=True)
                srv.hosts.add("127.0.0.1:%d" % srv.port)
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                try:
                    hdr = {"Cookie": "%s=tok" % web.cookie_name(srv.port), "X-Requested-With": "cadfabric", "Content-Type": "application/json"}

                    def req_json(method, path, body=None):
                        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                        c.request(method, path, json.dumps(body) if body is not None else None, hdr)
                        r = c.getresponse()
                        d = json.loads(r.read())
                        c.close()
                        return r.status, d

                    with mock.patch.object(srv.sess, "_mech_project", side_effect=_make_fake_proj):
                        # 1) Comparative untagged edit still triggers overwrite guard with blocked_prompt
                        srv.sess._mech_turn("làm cái tấm dày hơn", "nothink")
                        fin_ev = srv.sess.events[-1]
                        self.assertIn("chưa được thực hiện", fin_ev["text"])
                        self.assertEqual(fin_ev.get("blocked_prompt"), "làm cái tấm dày hơn")

                        # 2) Explicit new object request creates designs/binh-tra without overwriting root
                        srv.sess._mech_turn("dựng một bình trà mới", "nothink")
                        self.assertEqual(srv.sess._mech_unit, "designs/binh-tra")
                        self.assertTrue(os.path.isfile(os.path.join(ws, "designs", "binh-tra", "out", "assembly.step")))
                        with open(os.path.join(ws, "spec.md"), encoding="utf-8") as rf:
                            self.assertEqual(rf.read(), "# Root Warehouse v1\n")

                    # 3) Pin & fork root mech model -> pins root and clones to designs/nha-kho-v2
                    st_f, d_f = req_json("POST", "/api/design_unit", {"op": "fork", "model_id": "mech:out/assembly.step"})
                    self.assertEqual((st_f, d_f.get("ok"), d_f.get("unit")), (200, True, "designs/nha-kho-v2"))
                    self.assertTrue(web._is_pinned_dir(ws))
                    self.assertTrue(os.path.isfile(os.path.join(ws, "designs", "nha-kho-v2", "work", "tasks", "plate.py")))
                    self.assertFalse(web._is_pinned_dir(os.path.join(ws, "designs", "nha-kho-v2")))

                    _st_m, d_m = req_json("GET", "/api/models")
                    ids = {m["id"]: m for m in d_m["models"]}
                    self.assertTrue(ids["mech:out/assembly.step"]["pinned"])
                    self.assertFalse(ids["mech:designs/nha-kho-v2/out/assembly.step"]["pinned"])
                    self.assertIn("mech:designs/binh-tra/out/assembly.step", ids)

                    # 4) Selecting pinned root & sending @plate edit auto-forks into -v3 instead of overwriting root
                    st_sel, _ = req_json("POST", "/api/select_model", {"id": "mech:out/assembly.step"})
                    self.assertEqual(st_sel, 200)
                    with mock.patch.object(srv.sess, "_mech_project", side_effect=_make_fake_proj):
                        srv.sess._mech_turn("@plate cho dày lên 5mm", "nothink")
                    self.assertEqual(srv.sess._mech_unit, "designs/nha-kho-v3")
                    self.assertTrue(seen_edits and seen_edits[-1][0].endswith(os.path.join("designs", "nha-kho-v3")))
                    self.assertEqual(seen_edits[-1][1], "plate")

                    # 5) Forking Blender scene creates teapot-v2 and pins teapot.scene
                    st_sf, d_sf = req_json("POST", "/api/design_unit", {"op": "fork", "model_id": "scene:teapot"})
                    self.assertEqual((st_sf, d_sf.get("ok"), d_sf.get("new_id")), (200, True, "scene:teapot-v2"))
                    self.assertTrue(web._is_pinned_dir(os.path.join(ws, "teapot.scene")))
                    self.assertTrue(os.path.isfile(os.path.join(ws, "teapot-v2.blend")))
                    self.assertTrue(os.path.isfile(os.path.join(ws, "teapot-v2.scene", "plan.json")))
                finally:
                    srv.shutdown()
                    srv.sess.close()

    def test_qwen_strong_streams_nothink_and_autoresumes_502(self):
        import http.server
        import threading

        seen_bodies = []

        class MockSSEGateway(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                ln = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(ln) or b"{}")
                seen_bodies.append(body)
                if len(seen_bodies) == 1:
                    msg = json.dumps({"error": {"code": 502, "message": "workers failed the request"}}).encode()
                    self.send_response(502)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(msg)))
                    self.end_headers()
                    self.wfile.write(msg)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunks = [
                    {"choices": [{"delta": {"content": "def assemble("}, "finish_reason": None}]},
                    {"choices": [{"delta": {"content": "P): return P"}, "finish_reason": "stop"}],
                     "usage": {"prompt_tokens": 50, "completion_tokens": 9}},
                ]
                for c in chunks:
                    self.wfile.write(("data: " + json.dumps(c) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")

        gw = http.server.HTTPServer(("127.0.0.1", 0), MockSSEGateway)
        threading.Thread(target=gw.serve_forever, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"CADFABRIC_FAST_AUTORESUME_TEST": "1"}):
                cfg = dict(config.DEFAULTS, url="http://127.0.0.1:%d/v1/chat/completions" % gw.server_address[1],
                           model="Qwen3.8", planner="nothink", worker="qwen", followup_effort="auto")
                txt, usage = models.strong(cfg, "nothink", "SYS", "USR", stage="plan-assembly")
            self.assertEqual(txt, "def assemble(P): return P")
            self.assertEqual((usage["input"], usage["output"]), (50, 9))
            self.assertEqual(len(seen_bodies), 2)
            # plan-assembly must NOT escalate nothink into enable_thinking=True
            self.assertIs(seen_bodies[0]["chat_template_kwargs"]["enable_thinking"], False)
            self.assertTrue(seen_bodies[0]["stream"])
            self.assertEqual(seen_bodies[0]["max_tokens"], 16384)
            # Adaptive step-down after 502 halves max_tokens
            self.assertEqual(seen_bodies[1]["max_tokens"], 8192)
            self.assertIs(seen_bodies[1]["chat_template_kwargs"]["enable_thinking"], False)
        finally:
            gw.shutdown()

        # Verify Session._mech_turn automatically resumes from checkpoint after transient 502 without error
        with tempfile.TemporaryDirectory(prefix="cf-res502-") as tmp, tempfile.TemporaryDirectory() as xdg:
            os.makedirs(os.path.join(tmp, "work", "tasks"), exist_ok=True)
            with open(os.path.join(tmp, "spec.md"), "w", encoding="utf-8") as f:
                f.write("# Tee\n")
            plan_calls = [0]

            def _make_proj(mech_dir, *a, **kw):
                fp = mock.MagicMock()
                fp.path.side_effect = lambda rel: os.path.join(mech_dir, *rel.split("/"))
                fp.read.side_effect = lambda rel, default="": (open(os.path.join(mech_dir, *rel.split("/")), encoding="utf-8").read()
                                                               if os.path.isfile(os.path.join(mech_dir, *rel.split("/"))) else default)
                fp.built.return_value = []
                fp.state = {"usd": 0.0, "calls": [{"who": "worker"}]}
                fp.checks_summary.return_value = {}

                def _plan(req):
                    plan_calls[0] += 1
                    if plan_calls[0] == 1:
                        raise RuntimeError('advisor nothink: HTTP 502 from 192.168.1.40:18080: {"error":{"code":502,"message":"workers failed the request"}}')
                    with open(os.path.join(mech_dir, "plan.py"), "w", encoding="utf-8") as pf:
                        pf.write("TASKS = [('tee', 'tee')]\n")
                    return [("tee", "tee")]

                fp.plan.side_effect = _plan
                fp.run.return_value = {"grade": {"passed": 1, "total": 1}}
                return fp

            fake_be = mock.MagicMock()
            fake_be.measure.return_value = None
            fake_be.history = []
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg, "CADFABRIC_FAST_AUTORESUME_TEST": "1"}):
                cfg = dict(config.DEFAULTS, workspace=tmp, planner="nothink", design_mode="mech", mech_auto_run=True)
                sess = web.Session(mock.MagicMock(), cfg, backend=fake_be, local=True)
                try:
                    with mock.patch.object(sess, "_mech_project", side_effect=_make_proj):
                        sess._mech_turn("thiết kế chạc 3", "nothink")
                    self.assertEqual(plan_calls[0], 2)
                    kinds = [e.get("kind") for e in sess.events]
                    self.assertNotIn("error", kinds)
                    self.assertIn("mech_result", kinds)
                    self.assertTrue(any(e.get("kind") == "phase" and e.get("what") == "mech-retry" for e in sess.events))
                finally:
                    sess.close()


class AutonomousRepairTests(unittest.TestCase):
    def test_diagnose_and_strong_repair_think_escalation(self):
        d1 = engine.diagnose_cad_error("ValueError: Line requires two pts")
        self.assertIn("TWO endpoints", d1)
        d2 = engine.diagnose_cad_error("AttributeError: 'BoundBox' object has no attribute 'xmax'")
        self.assertIn("bb.max.X", d2)
        d3 = engine.diagnose_cad_error("AttributeError: 'Solid' object has no attribute 'translate'")
        self.assertIn("bd.Pos", d3)
        d4 = engine.diagnose_cad_error("OCP.StdFail.StdFail_NotDone: BRep_API: command not done")
        self.assertIn("fillet", d4.lower())

        seen = []

        def fake_ask(a, prompt, cfg=None, timeout=600, system=None, images=None, max_tokens=None, temperature=0.2):
            seen.append((a.get("think"), temperature, max_tokens))
            return "```python\ndef task_body(): pass\n```", None, {"input": 5, "output": 5}

        cfg = dict(config.DEFAULTS, advisors={"qwen": {"type": "api", "kind": "openai", "preset": "nothink", "base_url": "http://127.0.0.1:1/v1", "model": "q"}})
        with mock.patch("cadfabric.advisors.ask_metered", side_effect=fake_ask):
            models.strong(cfg, "nothink", "SYS", "USR", stage="plan-assembly")
            models.strong(cfg, "nothink", "SYS", "USR", stage="repair-body")
            models.strong(cfg, "think", "SYS", "USR", stage="repair-body")
            models.strong(cfg, "qwen", "SYS", "USR", stage="rescue-assembly")
        self.assertEqual(seen[0], (False, 0.2, 16384))
        self.assertEqual(seen[1], (False, 0.35, 16384))
        self.assertEqual(seen[2], (True, 0.35, 32768))
        self.assertEqual(seen[3], (True, 0.35, 32768))

    def test_autonomous_task_self_repair_and_assembly_rescue(self):
        bd_stub = (
            "class _Axis:\n"
            "    def __init__(self, x, y, z): self.X, self.Y, self.Z = x, y, z\n"
            "class BoundBox:\n"
            "    def __init__(self, sz=10): self.min = _Axis(0, 0, 0); self.max = _Axis(sz, sz, sz); self.size = _Axis(sz, sz, sz)\n"
            "class Solid:\n"
            "    is_valid = True\n"
            "    volume = 1000.0\n"
            "    def __init__(self, sz=10): self._sz = sz\n"
            "    def solids(self): return [self]\n"
            "    def bounding_box(self): return BoundBox(self._sz)\n"
            "class Compound(Solid):\n"
            "    def __init__(self, children=None): super().__init__(10); self.children = children or []\n"
            "class Line:\n"
            "    def __init__(self, *pts):\n"
            "        if len(pts) < 2: raise ValueError('Line requires two pts')\n"
            "class Pos:\n"
            "    def __init__(self, x=0, y=0, z=0): pass\n"
            "    def __mul__(self, other): return other\n"
            "def Box(x=10, y=10, z=10): return Solid(x)\n"
        )
        plan_py = (
            "import build123d as bd\n"
            "TASKS = [('body', 'Make body solid >= 50mm')]\n"
            "def check_body(s):\n"
            "    assert s.bounding_box().size.X >= 50.0\n"
            "def assemble(P):\n"
            "    return {'P01': P['body']}, {}\n"
        )
        with tempfile.TemporaryDirectory(prefix="cf-repair-") as d:
            os.makedirs(os.path.join(d, "work"), exist_ok=True)
            with open(os.path.join(d, "spec.md"), "w", encoding="utf-8") as f:
                f.write("# Test\n")
            with open(os.path.join(d, "plan.py"), "w", encoding="utf-8") as f:
                f.write(plan_py)
            with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
                f.write("# Plan\n")

            stages_seen = []
            prompts_seen = []

            class RepairBox(_FakeBox):
                def __init__(self, tag="test"):
                    super().__init__(tag)
                    self.put("build123d.py", bd_stub)

                def grab(self, rel, dst):
                    p = os.path.join(self.cwd, rel)
                    if os.path.isfile(p):
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        with open(p, "rb") as s, open(dst, "wb") as out:
                            out.write(s.read())

            def fake_worker(sys_p, user_p):
                prompts_seen.append(("worker", user_p))
                return "```python\ndef task_body():\n    bd.Line((0, 0, 10))\n    return bd.Box(10, 10, 10)\n```", {"input": 10, "output": 10}

            def fake_strong(sys_p, user_p, stage=None, web=False):
                stages_seen.append(stage)
                prompts_seen.append((stage, user_p))
                if stage == "advice-body":
                    return "Fix bd.Line two pts and bb.max.X.", {"input": 10, "output": 10, "cost_usd": 0.0}
                if stage == "body":
                    return "```python\ndef task_body():\n    return bd.Box(10, 10, 10)\n```", {"input": 10, "output": 10, "cost_usd": 0.0}
                if stage == "repair-body":
                    return (
                        "```python\n"
                        "def task_body():\n"
                        "    return bd.Box(60, 60, 60)\n"
                        "```",
                        {"input": 10, "output": 10, "cost_usd": 0.0},
                    )
                if stage == "fix":
                    return "```python\ndef assemble(P):\n    return P['body'].translate((0, 0, 1))\n```", {"input": 10, "output": 10, "cost_usd": 0.0}
                if stage == "rescue-assembly":
                    return "```python\ndef assemble(P):\n    return bd.Compound(children=[bd.Pos(0, 0, 10) * P['body']])\n```", {"input": 10, "output": 10, "cost_usd": 0.0}
                raise AssertionError("unexpected stage %r" % stage)

            proj = engine.Project(
                d, fake_worker, fake_strong, lambda tag="box": RepairBox(tag),
                log=lambda *a: None, worker_tries=1, worker_tries_after_advice=0, strong_tries=1,
                fix_rounds=1, self_repair_rounds=2, plan_redesign_rounds=0,
            )
            proj.approve()
            with mock.patch.object(proj, "grade", side_effect=[
                {"error": "AttributeError: 'Solid' object has no attribute 'translate'"},
                {"error": "AttributeError: 'Solid' object has no attribute 'translate'"},
                {"passed": 1, "total": 1, "checks": []},
            ]), mock.patch.object(proj, "advisory", return_value={}), mock.patch.object(proj, "finish", return_value=None):
                rep = proj.run()
            self.assertIsNone(rep.get("stopped"))
            self.assertTrue(proj.state["tasks"]["body"]["repaired"])
            self.assertIn("repair-body", stages_seen)
            self.assertIn("rescue-assembly", stages_seen)
            repair_prompt = next(u for st, u in prompts_seen if st == "repair-body")
            self.assertTrue("SANDBOX API DIAGNOSTIC" in repair_prompt or "DIAGNOSTIC HINTS" in repair_prompt)
            self.assertIn("FAILED HISTORY", repair_prompt)


def _docker_mech_ready():
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", sandbox.IMAGE], capture_output=True, timeout=30).returncode == 0


class HolisticCadEngineTests(unittest.TestCase):
    def test_reqcheck_rejects_zero_span_extent(self):
        err = reqcheck.problem({"id": "R24", "check": "extent", "part": "P04", "z": [20.0, 20.0]})
        self.assertIn("max > min", err)
        run, skipped = reqcheck.load(json.dumps({
            "requirements": [
                {"id": "R1", "text": "OD 80", "check": "bbox", "part": "P01", "size": [80, 80, None]},
                {"id": "R24", "text": "port Z 20", "check": "extent", "part": "P04", "z": [20.0, 20.0]},
            ]
        }))
        self.assertEqual([r["id"] for r in run], ["R1"])
        self.assertEqual([s["id"] for s in skipped], ["R24"])
        self.assertIn("max > min", skipped[0]["why"])

    def test_preflight_plan_dryrun_catches_and_repairs_legacy_plan(self):
        legacy_plan = (
            "TASKS = [('body', 'Make body')]\n"
            "def check_body(s):\n"
            "    bb = s.bounding_box()\n"
            "    assert bb.xmax > 0\n"
            "def assemble(P):\n"
            "    return {'P01': P['body'].rotate((0, 1, 0), 0.3)}, {}\n"
        )
        with tempfile.TemporaryDirectory(prefix="cf-preflight-") as d:
            os.makedirs(os.path.join(d, "work"), exist_ok=True)
            with open(os.path.join(d, "spec.md"), "w", encoding="utf-8") as f:
                f.write("# Test assembly\n")
            with open(os.path.join(d, "plan.py"), "w", encoding="utf-8") as f:
                f.write(legacy_plan)
            with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
                f.write("# Plan\n")

            stages_seen = []

            class DryRunBox(_FakeBox):
                def run(self, argv, timeout=60):
                    if "list_tasks.py" in argv:
                        mod = open(os.path.join(self.cwd, "module.py"), encoding="utf-8").read()
                        if "bb.xmax" in mod or ".rotate((0, 1, 0)" in mod:
                            return 1, "AttributeError: 'BoundBox' object has no attribute 'xmax'\nSANDBOX API DIAGNOSTIC:\n- Use bb.max.X and cadlib.rotate_axis"
                        return 0, 'TASKS [["body", "Make body"]]\n'
                    if "run_task.py" in argv:
                        return 0, "TASK OK\n"
                    return super().run(argv, timeout)

            def fake_worker(sys_p, user_p):
                return "```python\ndef task_body():\n    return cadlib.box(10, 10, 10)\n```", {"input": 5, "output": 5}

            def fake_strong(sys_p, user_p, stage=None, web=False):
                stages_seen.append(stage)
                if stage == "repair-plan-preflight":
                    return (
                        "```python\n"
                        "def check_body(s):\n"
                        "    assert cadlib.bbox_info(s).dx > 0\n"
                        "def assemble(P):\n"
                        "    return {'P01': cadlib.place(P['body'], rot=(0, 17, 0))}, {}\n"
                        "```",
                        {"input": 10, "output": 10, "cost_usd": 0.0},
                    )
                raise AssertionError("unexpected stage %r" % stage)

            proj = engine.Project(d, fake_worker, fake_strong, DryRunBox, log=lambda *a: None)
            proj.approve()
            with mock.patch.object(proj, "grade", return_value={"passed": 1, "total": 1, "checks": []}), \
                 mock.patch.object(proj, "advisory", return_value={}), \
                 mock.patch.object(proj, "finish", return_value=None):
                rep = proj.run()
            self.assertIsNone(rep.get("stopped"))
            self.assertIn("repair-plan-preflight", stages_seen)
            self.assertEqual(proj.state["approved"], proj.fingerprint())
            healed = proj.read("plan.py")
            self.assertIn("cadlib.place", healed)
            self.assertNotIn(".rotate((0, 1, 0)", healed)

    @unittest.skipUnless(_docker_mech_ready(), "needs Docker and cadfabric-mech image")
    def test_real_docker_cadlib_and_cad_diag(self):
        box = sandbox.Box("cadlib-verify")
        try:
            with open(cadlib.__file__, encoding="utf-8") as f:
                box.put("cadlib.py", f.read())
            with open(cad_diag.__file__, encoding="utf-8") as f:
                box.put("cad_diag.py", f.read())

            geom_test = (
                "import build123d as bd, cadlib\n"
                "shell = cadlib.revolve_shell([(20, 0), (35, 10), (40, 30), (35, 50), (18, 60)], wall=3.0, open_top=True, smooth=True)\n"
                "bi = cadlib.bbox_info(shell)\n"
                "assert 79.0 < bi.dx < 81.0 and 59.5 < bi.dz < 60.5\n"
                "spout = cadlib.sweep_tube([(0, 0, 0), (20, 0, 3), (43, 0, -14)], outer_d=12, inner_d=7, end_outer_d=8, end_inner_d=5)\n"
                "assert len(spout.solids()) == 1 and spout.solids()[0].is_valid and spout.volume > 500\n"
                "handle = cadlib.sweep_profile([(0, 0, -10), (0, 14, -7), (0, 20, 0), (0, 14, 7), (0, 0, 10)], 10, 8, section='ellipse')\n"
                "assert len(handle.solids()) == 1 and handle.solids()[0].is_valid\n"
                "c = cadlib.cyl(12, 15, at=(38, 0, 20), axis='x')\n"
                "assert len(c.solids()) == 1 and cadlib.bbox_info(c).dx > 14.5\n"
                "print('CADLIB OK')\n"
            )
            box.put("verify_cadlib.py", geom_test)
            rc, out = box.run(["python", "verify_cadlib.py"], 120)
            self.assertEqual(rc, 0, out)
            self.assertIn("CADLIB OK", out)

            bad_plan = (
                "import build123d as bd, cadlib\n"
                "TASKS = [('body', 'Make body')]\n"
                "def check_body(s):\n"
                "    bb = s.bounding_box()\n"
                "    return bb.xmax > 0\n"
                "def helper_bad():\n"
                "    return bd.Cylinder(5, 10, pos=(0, 0, 0)), bd.Z\n"
                "def assemble(P):\n"
                "    return {'P01': P['body']}, {}\n"
            )
            box.put("module.py", bad_plan)
            box.put("list_tasks.py", prompts.LIST_TASKS)
            rc2, out2 = box.run(["python", "list_tasks.py"], 120)
            self.assertNotEqual(rc2, 0)
            self.assertIn("SANDBOX API DIAGNOSTIC", out2)
            self.assertIn("Axis.Z", out2)
            self.assertIn("Cylinder", out2)
        finally:
            box.close()

    def test_followup_edits_on_mech_project_route_to_revise_and_empty_think_falls_back(self):
        import http.client
        import http.server
        import threading

        # 1. Partial-exclusion distance requirement is rejected cleanly by reqcheck
        d_err = reqcheck.problem({"id": "R26", "text": "The clearance between Spout and Body (excluding the port) shall be >= 1.0 mm.",
                                  "check": "distance", "a": "P04", "b": "P01", "min": 1.0})
        self.assertIn("check: null", d_err)

        # 2. Think overflow returning empty content retries immediately with enable_thinking=False
        seen_think = []

        class _MockThinkServer(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode())
                th = bool((body.get("chat_template_kwargs") or {}).get("enable_thinking"))
                seen_think.append(th)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if th:
                    self.wfile.write(b'data: {"choices":[{"delta":{"reasoning_content":"thinking..."}}]}\n\n')
                    self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"length"}],"usage":{"prompt_tokens":10,"completion_tokens":16384}}\n\n')
                else:
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"```python\\nX=1\\n```"}}]}\n\n')
                    self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":8}}\n\n')
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

            def log_message(self, *a):
                pass

        gw = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockThinkServer)
        gt = threading.Thread(target=gw.serve_forever, daemon=True)
        gt.start()
        try:
            adv = {"id": "gw", "type": "api", "kind": "openai", "url": "http://127.0.0.1:%d/v1/chat/completions" % gw.server_address[1],
                   "model": "qwen", "think": True, "stream": True}
            with mock.patch.dict(os.environ, {"CADFABRIC_FAST_AUTORESUME_TEST": "1"}):
                txt, err, _u = advisors.ask_metered(adv, "hello", timeout=10, max_tokens=16384)
            self.assertEqual(err, "")
            self.assertIn("X=1", txt)
            self.assertEqual(seen_think, [True, False])
        finally:
            gw.shutdown()
            gw.server_close()

        # 3. Completed mech project routes follow-up edits directly to revise (never plain chat)
        with tempfile.TemporaryDirectory(prefix="cf-fu-mech-") as td, tempfile.TemporaryDirectory() as xdg:
            os.makedirs(os.path.join(td, "work", "tasks"), exist_ok=True)
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            open(os.path.join(td, "spec.md"), "w", encoding="utf-8").write("# Teapot\n")
            open(os.path.join(td, "plan.py"), "w", encoding="utf-8").write("TASKS = [('body', 'b')]\n")
            open(os.path.join(td, "work", "tasks", "body.py"), "w", encoding="utf-8").write("def task_body(): pass\n")
            open(os.path.join(td, "work", "state.json"), "w", encoding="utf-8").write(json.dumps({"calls": [], "tasks": {"body": {"by": "worker"}}, "usd": 0.0, "assembly": []}))
            open(os.path.join(td, "out", "assembly.step"), "w", encoding="utf-8").write("ISO-10303-21;")

            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}):
                cfg = dict(config.DEFAULTS, workspace=td, design_mode="mech", planner="nothink", mech_auto_run=False)
                fake_be = mock.MagicMock()
                fake_be.measure.return_value = None
                fake_be.history = None
                srv = web.serve(None, cfg, "127.0.0.1", 0, token="tok", backend=fake_be, quiet=True)
                srv.hosts.add("127.0.0.1:%d" % srv.port)
                st_thr = threading.Thread(target=srv.serve_forever, daemon=True)
                st_thr.start()
                try:
                    self.assertTrue(srv.sess.has_active_part())
                    hdr = {"Cookie": "%s=tok" % web.cookie_name(srv.port), "X-Requested-With": "cadfabric", "Content-Type": "application/json"}
                    for msg in (
                        "vòi và quai phải đối diện và khớp với body chứ",
                        "sửa đi nhé",
                        "teapot_body = cq.Workplane('YZ').circle(1.1).extrude(10)\nsửa trực tiếp trên file luôn nhé",
                    ):
                        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                        c.request("POST", "/api/docs_check", json.dumps({"text": msg, "docs": "auto", "design_mode": "mech", "planner": "nothink"}), hdr)
                        r = c.getresponse()
                        d = json.loads(r.read().decode())
                        c.close()
                        self.assertEqual(r.status, 200)
                        self.assertFalse(d["research"], "Expected CAD route, got research for %r" % msg)
                        self.assertFalse(d["docs"], "Expected CAD route, got docs for %r" % msg)

                    fake_proj = mock.MagicMock()
                    fake_proj.path.side_effect = lambda rel: os.path.join(td, rel)
                    fake_proj.built.return_value = ["body"]
                    fake_proj.read.return_value = "# revised"
                    fake_proj.state = {"usd": 0.0}
                    fake_proj.opt = {"auto_eng": True}
                    fake_proj.revise.return_value = {"tasks": [("body", "b2")], "kept": [], "rebuilt": ["body"], "eng": None}
                    fake_proj.checks_summary.return_value = {}
                    with mock.patch.object(srv.sess, "_mech_project", return_value=fake_proj):
                        srv.sess._mech_turn("vòi và quai phải đối diện và khớp với body chứ", "nothink")
                        srv.sess._mech_turn("sửa đi nhé", "nothink")
                    self.assertEqual(fake_proj.revise.call_count, 2)
                finally:
                    srv.shutdown()
                    srv.sess.close()

    def test_part_label_provenance_and_scoped_multipart_edit(self):
        plan_src = (
            "TASKS = [('body', 'Build body (P01)'), ('lid', 'Build lid (P02)'), ('spout', 'Build spout (P04)'), ('handle', 'Build handle (P05)')]\n"
            "SPOUT_EXIT_ANGLE = 18.0\n"
            "def _place_body(P): return P['body']\n"
            "def _place_lid(P): return P['lid']\n"
            "def _place_spout(P): return P['spout']\n"
            "def assemble(P):\n"
            "    parts = {}\n"
            "    parts['P01'] = _place_body(P)\n"
            "    parts['P02'] = _place_lid(P)\n"
            "    parts['P04'] = _place_spout(P)\n"
            "    parts['P05'] = P['handle']\n"
            "    return parts, {}\n"
        )
        pmap = engine.map_part_labels_to_tasks(plan_src)
        self.assertEqual(pmap["P01"], "body")
        self.assertEqual(pmap["P02"], "lid")
        self.assertEqual(pmap["P04"], "spout")
        self.assertEqual(pmap["P05"], "handle")
        tasks = engine._extract_tasks_ast(plan_src)
        self.assertEqual(engine.resolve_task_target("P04", tasks, plan_src)[0], "spout")
        self.assertEqual(engine.resolve_task_target("p04", tasks, plan_src)[0], "spout")
        self.assertEqual(engine.resolve_task_target("P01", tasks, plan_src)[0], "body")

        class ScopedBox(_FakeBox):
            def run(self, argv, timeout=60):
                if "list_tasks.py" in argv:
                    mod = open(os.path.join(self.cwd, "module.py"), encoding="utf-8").read()
                    ts = engine._extract_tasks_ast(mod)
                    return 0, "TASKS " + json.dumps([list(t) for t in ts]) + "\n"
                if "run_task.py" in argv:
                    return 0, "TASK OK\n"
                return super().run(argv, timeout)

        with tempfile.TemporaryDirectory(prefix="cf-scoped-") as td, tempfile.TemporaryDirectory() as xdg:
            os.makedirs(os.path.join(td, "work", "tasks"), exist_ok=True)
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            open(os.path.join(td, "spec.md"), "w", encoding="utf-8").write("# Teapot\n")
            open(os.path.join(td, "plan.py"), "w", encoding="utf-8").write(plan_src)
            open(os.path.join(td, "work", "tasks", "body.py"), "w", encoding="utf-8").write("def task_body(): pass\n")
            open(os.path.join(td, "work", "tasks", "lid.py"), "w", encoding="utf-8").write("# keep-lid-intact\ndef task_lid(): pass\n")
            open(os.path.join(td, "work", "tasks", "spout.py"), "w", encoding="utf-8").write("def task_spout(): pass\n")
            open(os.path.join(td, "work", "tasks", "handle.py"), "w", encoding="utf-8").write("def task_handle(): pass\n")
            open(os.path.join(td, "work", "state.json"), "w", encoding="utf-8").write(json.dumps({
                "calls": [],
                "tasks": {"body": {"by": "worker"}, "lid": {"by": "worker"}, "spout": {"by": "worker"}, "handle": {"by": "worker"}},
                "usd": 0.0,
                "assembly": [],
            }))
            open(os.path.join(td, "out", "assembly.step"), "w", encoding="utf-8").write("ISO-10303-21;")

            seen_workers = []
            seen_strong = []

            def fake_worker(sys_p, user_p):
                seen_workers.append(user_p)
                return "```python\ndef task_spout():\n    return cadlib.box(10, 10, 20)\n```", {"input": 5, "output": 5}

            def fake_strong(sys_p, user_p, stage=None, web=False):
                seen_strong.append((stage, user_p))
                if stage == "plan-edit":
                    return (
                        "```python\n"
                        "SPOUT_EXIT_ANGLE = -25.0\n"
                        "TASKS = [('body', 'Build body (P01)'), ('lid', 'Build lid (P02)'), ('spout', 'Build upward spout attached flush to body (P04)'), ('handle', 'Build handle (P05)')]\n"
                        "def _place_spout(P): return P['spout']\n"
                        "def assemble(P):\n"
                        "    return {'P01': _place_body(P), 'P02': _place_lid(P), 'P04': _place_spout(P), 'P05': P['handle']}, {}\n"
                        "```",
                        {"input": 10, "output": 10, "usd": 0.0},
                    )
                raise AssertionError("unexpected stage %r" % stage)

            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}):
                # Single local @P04 edit resolves to task_spout without error
                p = engine.Project(td, fake_worker, fake_strong, ScopedBox, log=lambda *a: None)
                with mock.patch.object(p, "grade", return_value={"passed": 1, "total": 1, "checks": []}), \
                     mock.patch.object(p, "advisory", return_value={}), \
                     mock.patch.object(p, "finish", return_value=None):
                    r1 = p.edit_task("P04", "tăng đường kính vòi thêm 2mm")
                self.assertIsNone(r1.get("stopped"))
                self.assertIn("TASK `spout`", seen_workers[-1])

                # Multi-part @P04 @P01 interface edit dispatches via _mech_turn -> edit_parts, preserving lid!
                cfg = dict(config.DEFAULTS, workspace=td, design_mode="mech", planner="nothink", worker="qwen")
                sess = web.Session(None, cfg)
                try:
                    self.assertEqual(sess.mech_status(td)["part_map"]["P04"], "spout")
                    p2 = engine.Project(td, fake_worker, fake_strong, ScopedBox, log=lambda *a: None)
                    with mock.patch.object(sess, "_mech_project", return_value=p2), \
                         mock.patch.object(p2, "grade", return_value={"passed": 1, "total": 1, "checks": []}), \
                         mock.patch.object(p2, "advisory", return_value={}), \
                         mock.patch.object(p2, "finish", return_value=None):
                        sess._mech_turn("@P04 @P01 hai chi tiết nên gắn nhau vòi nên hướng lên trên", "nothink")
                finally:
                    sess.close()
                self.assertTrue(any(st == "plan-edit" for st, _ in seen_strong))
                self.assertIn("keep-lid-intact", open(os.path.join(td, "work", "tasks", "lid.py"), encoding="utf-8").read())
                self.assertIn("-25.0", open(os.path.join(td, "plan.py"), encoding="utf-8").read())

    def test_viewer3d_perf_worker_bvh_and_gzip(self):
        import gzip as gzip_mod
        import http.client
        import pathlib
        import threading

        static_dir = pathlib.Path(web.__file__).with_name("static")
        worker_url = (static_dir / "mesh_worker.js").resolve().as_uri()
        viewer_url = (static_dir / "viewer3d.js").resolve().as_uri()

        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as xdg:
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            with open(os.path.join(td, "out", "assembly.step"), "w", encoding="utf-8") as f:
                f.write("ISO-10303-21;")
            big_mesh = ("{\"size\":[10,10,10],\"faces\":[{\"p\":[0,0,0,10,0,0,0,10,0],\"i\":[0,1,2],\"part\":0}],\"parts\":[{\"id\":\"p0\",\"color\":\"#8d9db0\",\"size\":[10,10,1],\"pad\":\"" + ("x" * 5000) + "\"}]}").encode("utf-8")
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg, "XDG_DATA_HOME": xdg}):
                cfg = dict(config.DEFAULTS, workspace=td)
                fake_be = mock.MagicMock()
                fake_be.measure.return_value = None
                fake_be.history = []
                srv = web.serve(None, cfg, "127.0.0.1", 0, token="tok", backend=fake_be, quiet=True)
                srv.sess.cfg["require_token"] = True          # these tests are about the access token: switch it on (the local default is off)
                srv.hosts.add("127.0.0.1:%d" % srv.port)
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                try:
                    ck = "%s=tok" % web.cookie_name(srv.port)
                    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                    c.request("GET", "/static/mesh_worker.js")
                    r_noauth = c.getresponse(); r_noauth.read()
                    self.assertIn(r_noauth.status, (401, 403))

                    c.request("GET", "/static/mesh_worker.js", headers={"Cookie": ck})
                    r_w = c.getresponse(); w_bytes = r_w.read()
                    self.assertEqual(r_w.status, 200)
                    self.assertIn("text/javascript", r_w.getheader("Content-Type") or "")
                    self.assertGreater(len(w_bytes), 500)

                    c.request("GET", "/static/viewer3d.js", headers={"Cookie": ck, "Accept-Encoding": "gzip"})
                    r_v = c.getresponse(); v_gz = r_v.read()
                    self.assertEqual(r_v.status, 200)
                    self.assertEqual(r_v.getheader("Content-Encoding"), "gzip")
                    self.assertEqual(gzip_mod.decompress(v_gz), (static_dir / "viewer3d.js").read_bytes())

                    with mock.patch("cadfabric.web.subprocess.run", return_value=mock.MagicMock(returncode=0, stdout=big_mesh, stderr=b"")):
                        c.request("GET", "/api/stepmesh?path=out/assembly.step", headers={"Cookie": ck})
                        r_raw = c.getresponse(); raw_body = r_raw.read()
                        self.assertEqual(r_raw.status, 200)
                        self.assertIsNone(r_raw.getheader("Content-Encoding"))
                        self.assertEqual(raw_body, big_mesh)

                        c.request("GET", "/api/stepmesh?path=out/assembly.step", headers={"Cookie": ck, "Accept-Encoding": "gzip"})
                        r_gz = c.getresponse(); gz_body = r_gz.read()
                        self.assertEqual(r_gz.status, 200)
                        self.assertEqual(r_gz.getheader("Content-Encoding"), "gzip")
                        self.assertEqual(gzip_mod.decompress(gz_body), big_mesh)
                    c.close()
                finally:
                    srv.shutdown()
                    srv.sess.close()

        node_bin = shutil.which("node")
        if node_bin:
            js_test = """
import assert from "node:assert/strict";
import { buildStepPartsData, buildStlData, buildCreaseEdges, buildMeshBvh, raycastBvh } from %s;
import { parseStepMesh, parseStl } from %s;

// Multi-quad grid (>256 tris) to exercise BVH build + raycast + crease edges
const N = 16; // 16x16 quads = 512 tris
const vp = [];
const fi = [];
for (let y = 0; y <= N; y++) {
  for (let x = 0; x <= N; x++) {
    vp.push(x, y, 0);
  }
}
for (let y = 0; y < N; y++) {
  for (let x = 0; x < N; x++) {
    const a = y * (N + 1) + x, b = a + 1, c = a + (N + 1), d = c + 1;
    fi.push(a, b, c, b, d, c);
  }
}
const mesh = {
  size: [16, 16, 10],
  parts: [
    { id: "plate", color: "#4f7cac", size: [16, 16, 1] },
    { id: "box_back", color: "#d97757", size: [4, 4, 4] }
  ],
  faces: [
    { p: vp, i: fi, part: 0 },
    { p: [2, 2, -5, 6, 2, -5, 2, 6, -5, 6, 6, -5], i: [0, 1, 2, 1, 3, 2], part: 1 }
  ]
};
const built = buildStepPartsData(mesh);
assert.equal(built.partsData.length, 2);
assert.equal(built.totalTris, 514);
const p0 = built.partsData[0];
assert.ok(p0.bvh !== null, "expected BVH for >= 256 tris");
assert.ok(p0.edgeArr && p0.edgeArr.length > 0, "expected perimeter crease edges");
const tHit = raycastBvh(p0.bvh, p0.posArr, p0.idxArr, 4.5, 4.5, 10, 0, 0, -1);
assert.ok(Math.abs(tHit - 10) < 1e-4, "expected hit distance 10, got " + tHit);
const tMiss = raycastBvh(p0.bvh, p0.posArr, p0.idxArr, 50, 50, 10, 0, 0, -1);
assert.equal(tMiss, Infinity);

const parsedStep = parseStepMesh(mesh);
assert.equal(parsedStep.partCount, 2);
assert.equal(parsedStep.totalTris, 514);

const stlTxt = "solid s\\nfacet normal 0 0 1\\nouter loop\\nvertex 0 0 0\\nvertex 1 0 0\\nvertex 0 1 0\\nendloop\\nendfacet\\nendsolid s\\n";
const stlBuf = new TextEncoder().encode(stlTxt).buffer;
const stlData = buildStlData(stlBuf);
assert.equal(stlData.triangles, 1);
const parsedStl = parseStl(stlBuf);
assert.equal(parsedStl.triangles, 1);

const creaseZero = buildCreaseEdges(new Float32Array([0,0,0, 1,0,0, 0,1,0]), null, null, 30);
assert.equal(creaseZero.length, 18); // 3 boundary edges * 6 floats
console.log("NODE_VIEWER3D_OK");
""" % (json.dumps(worker_url), json.dumps(viewer_url))
            res = subprocess.run([node_bin, "--input-type=module", "-"], input=js_test, capture_output=True, text=True, check=True)
            self.assertIn("NODE_VIEWER3D_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()

