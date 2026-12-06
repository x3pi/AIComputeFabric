"""Tests for adaptive project-specific sandbox checks (`checklib.py` + `check_auto.py`)."""
import json, os, shutil, subprocess, tempfile, unittest

from cadfabric.mech import checklib, engine, reqcheck, sandbox

try:
    from tests.test_mech import FakeBox, GOOD, STEPS
except ImportError:
    from test_mech import FakeBox, GOOD, STEPS


REQ_JSON = json.dumps({
    "requirements": [
        {"id": "R1", "text": "Housing outer size 80x80x30 mm", "check": "bbox", "part": "housing", "size": [80, 80, 30]},
        {"id": "R2", "text": "Shaft coaxial with housing bore within 0.1 mm", "check": None, "why": "needs coaxiality check"},
        {"id": "R3", "text": "Flange 4xM4 bolt circle PCD 50 mm", "check": None, "why": "needs bolt circle check"},
        {"id": "R4", "text": "Anodize black cosmetic finish", "check": None, "why": "surface finish cannot be verified from geometry"},
    ]
})

AUTO_CHECK_VALID = '''import checklib

AUTO_CHECKS = [
    {"id": "R2", "text": "Shaft coaxial with housing bore within 0.1 mm", "how": "checklib.coaxial(housing, shaft) <= 0.1 mm"},
    {"id": "R3", "text": "Flange 4xM4 bolt circle PCD 50 mm", "how": "checklib.bolt_circle(housing, 4, 50, 4.5)"},
]
REQUIRED_PARTS = ["housing", "shaft", "arm"]
REQUIRED_META = {
    "LINKS": "dict {part_name: link_name}",
    "JOINTS": "dict {joint_id: {parent, child, origin, axis, range, type}}",
}

suite = checklib.Suite()
suite.check("R2", lambda: checklib.coaxial(suite.parts["housing"], suite.parts["shaft"], offset_tol=0.1, tol=0.5),
            text="Shaft coaxial with housing")
suite.check("R3", lambda: checklib.bolt_circle(suite.parts["housing"], count=4, pcd=50.0, hole_d=4.5, axis="z"),
            text="Flange 4xM4 bolt circle")
suite.emit()
'''


class InspectorValidationTests(unittest.TestCase):
    def test_ast_validator_rejects_unsafe_or_empty_scripts(self):
        bad_cases = (
            ("", "empty"),
            ("def broken(:", "SyntaxError"),
            ("import subprocess, checklib\ns = checklib.Suite()\ns.emit()\n", "disallowed import: subprocess"),
            ("from urllib.request import urlopen\nprint('GRADE {}')\n", "disallowed import from: urllib"),
            ("import checklib\neval('1')\nchecklib.Suite().emit()\n", "forbidden call: eval()"),
            ("import checklib\nx = 1\n", "emit"),
            ("import checklib\nAUTO_CHECKS = []\ns = checklib.Suite()\ns.emit()\n", "empty"),
        )
        for src, word in bad_cases:
            res = checklib.inspect_auto_checker(src)
            self.assertFalse(res["ok"], src)
            self.assertIn(word, res["error"], src)

    def test_extracts_checks_parts_meta_and_supports_call_fallback(self):
        res = checklib.inspect_auto_checker(AUTO_CHECK_VALID)
        self.assertTrue(res["ok"], res)
        self.assertEqual([c["id"] for c in res["checks"]], ["R2", "R3"])
        self.assertEqual(res["parts"], ["arm", "housing", "shaft"])
        self.assertIn("JOINTS", res["meta"])

        fallback_src = 'import checklib\ns = checklib.Suite()\ns.check("R9", lambda: (True, "ok"), text="custom fit")\ns.emit()\n'
        res2 = checklib.inspect_auto_checker(fallback_src)
        self.assertTrue(res2["ok"], res2)
        self.assertEqual(res2["checks"], [{"id": "R9", "text": "custom fit", "how": "custom fit"}])


class AdaptiveBox(FakeBox):
    auto_grade = None
    dry_rc = 0
    seen_files = {}

    def __init__(self, tag):
        super().__init__(tag)
        self.tag = tag

    def put(self, name, text):
        super().put(name, text)
        AdaptiveBox.seen_files[(self.tag, name)] = text

    def run(self, args, timeout=600):
        if "dry_prep.py" in args:
            return 0, ""
        if "check_requirements.py" in args:
            return 0, "GRADE " + json.dumps({"passed": 1, "total": 1, "results": [{"check": "R1 Housing", "id": "R1", "ok": True, "detail": "ok"}]})
        if "check_auto.py" in args:
            if "_dry_out" in args:
                if AdaptiveBox.dry_rc != 0:
                    return AdaptiveBox.dry_rc, "NameError during dry run"
                return 0, "GRADE " + json.dumps({"passed": 0, "total": 2, "results": [{"check": i, "id": i, "ok": False, "detail": "missing"} for i in ("R2", "R3")]})
            g = AdaptiveBox.auto_grade if AdaptiveBox.auto_grade is not None else 2
            return 0, "GRADE " + json.dumps({
                "passed": g,
                "total": 2,
                "results": [
                    {"check": "R2 Shaft coaxial", "id": "R2", "ok": g >= 1, "detail": "lệch trục 0.42 mm (> 0.1 mm)" if g < 1 else "ok"},
                    {"check": "R3 Bolt circle", "id": "R3", "ok": g >= 2, "detail": "3/4 lỗ PCD 50" if g < 2 else "ok"},
                ],
            })
        return super().run(args, timeout)


class AdaptivePipelineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        with open(os.path.join(self.dir, "spec.md"), "w", encoding="utf-8") as f:
            f.write(
                "R1 Housing outer size 80x80x30 mm\n"
                "R2 Shaft coaxial with housing bore within 0.1 mm\n"
                "R3 Flange 4xM4 bolt circle PCD 50 mm\n"
                "R4 Anodize black cosmetic finish\n"
            )
        self.calls = []
        AdaptiveBox.auto_grade = 2
        AdaptiveBox.dry_rc = 0
        AdaptiveBox.seen_files = {}
        FakeBox.grades = []

    def project(self, strong, worker=(), **opt):
        strong, worker = list(strong), list(worker)

        def make(who, queue):
            def fn(system, user):
                self.calls.append((who, system, user))
                return queue.pop(0), {"usd": 0.5 if who == "strong" else 0.0, "output": 10}
            return fn

        return engine.Project(
            self.dir, make("worker", worker), make("strong", strong), AdaptiveBox,
            log=lambda m: None, requirements=True, auto_check=True, **dict({"triage": False}, **opt),
        )

    def test_auto_check_retry_reconcile_contract_grade_fix_and_invalidate(self):
        bad_import = "```python\nimport subprocess, checklib\nchecklib.Suite().emit()\n```"
        strong_q = [
            "```json\n%s\n```" % REQ_JSON,
            bad_import,
            "```python\n%s\n```" % AUTO_CHECK_VALID,
            STEPS[0],
            STEPS[1],
            "```python\nFIXED_COAX = 1\n```",
        ]
        p = self.project(strong_q, worker=[GOOD % "plate", GOOD % "pin"], fix_rounds=1)
        p.plan()

        # Retry happened after AST rejection of bad_import
        self.assertIn("AST check rejected", self.calls[2][2])
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "check_auto.py")))

        # R2 & R3 reconciled out of unchecked; only R4 stays unchecked
        summ = p.checks_summary()
        self.assertTrue(summ["auto_file"])
        self.assertEqual([c["id"] for c in summ["auto_checks"]], ["R2", "R3"])
        self.assertEqual([u["id"] for u in summ["unchecked"]], ["R4"])

        # Designer assembly prompt gets part labels and META schema, NOT internal tolerances/impl
        asm_call = [u for who, _s, u in self.calls if who == "strong" and "YOUR MODULE FROM STEP 1" in u][0]
        self.assertIn("housing", asm_call)
        self.assertIn("JOINTS", asm_call)
        self.assertNotIn("0.42", asm_call)
        self.assertNotIn("bolt_circle", asm_call)

        md = p.read("plan.md")
        self.assertIn("check_auto.py", md)
        self.assertIn("R2:", md)
        self.assertIn("CHƯA KIỂM (1)", md)

        # Approval invalidates when check_auto.py changes
        p.approve()
        with open(os.path.join(self.dir, "check_auto.py"), "a", encoding="utf-8") as f:
            f.write("# user edit\n")
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            p.run()
        p.approve()

        # Run: both AI checks fail, the counted checks pass -> no fix round, nothing sent to the advisor, the failures are only reported
        FakeBox.grades = [3]
        AdaptiveBox.auto_grade = 0
        marks, asked = [], len(self.calls)
        p.on_event = lambda kind, **kw: marks.append(kw["text"]) if kind == "mark" else None
        r = p.run()
        self.assertEqual((r["grade"]["passed"], r["grade"]["total"], r["measured"]), (4, 4, 1))
        self.assertEqual((r["advisory"]["passed"], r["advisory"]["total"]), (0, 2))
        self.assertEqual([c[0] for c in self.calls[asked:]], ["worker", "worker"])
        self.assertIn("check_auto.py", {k[1] for k in AdaptiveBox.seen_files if k[0] == "advisory"})
        self.assertNotIn("check_auto.py", {k[1] for k in AdaptiveBox.seen_files if k[0] in ("judge", "work")})     # it cannot touch the counted checkers
        self.assertIn("Kiểm tham khảo bằng mã AI (không tính đạt/trượt): 0/2 đạt", marks)
        rep = p.read("out/report.md")
        for word in ("ALL 4 CHECKS PASS — 2 requirement(s) looked at only by AI-written code", "2 advisory AI check(s) failed (not counted)",
                     "advisory: not counted in pass/fail", "R2 FAIL", "0.42 mm", "NOT checked (1)"):
            self.assertIn(word, rep)

    def test_a_broken_ai_checker_neither_fails_the_build_nor_starts_a_fix(self):
        p = self.project(["```json\n%s\n```" % REQ_JSON, "```python\n%s\n```" % AUTO_CHECK_VALID] + STEPS, worker=[GOOD % "plate", GOOD % "pin"])
        p.plan(); p.approve(); FakeBox.grades = [3]
        orig = AdaptiveBox.run
        AdaptiveBox.run = lambda box, args, timeout=600: (1, "Traceback: boom") if "check_auto.py" in args else orig(box, args, timeout)
        try:
            r = p.run()
        finally:
            AdaptiveBox.run = orig
        self.assertEqual((r["grade"]["passed"], r["grade"]["total"]), (4, 4)); self.assertIn("boom", r["advisory"]["error"])
        self.assertIn("The checker did not run", p.read("out/report.md")); self.assertEqual(len(p.state["assembly"]), 1)

    def test_with_only_ai_checks_the_build_is_still_basic_only(self):
        open(os.path.join(self.dir, "check_auto.py"), "w", encoding="utf-8").write(AUTO_CHECK_VALID)
        p = self.project([])
        r = p.report(None, {"passed": 3, "total": 3, "results": []}, {"passed": 2, "total": 2, "results": []})
        self.assertTrue(r["basic_only"]); self.assertEqual(r["measured"], 0)
        self.assertIn("BASIC CHECKS ONLY", p.read("out/report.md")); self.assertIn("chỉ kiểm cơ bản", p._checks_markdown().lower())

    def test_skips_auto_check_when_simple_or_custom_checker_present(self):
        simple_spec = os.path.join(self.dir, "spec.md")
        open(simple_spec, "w", encoding="utf-8").write("R1 plate 80x50x6 mm\n")
        simple_req = json.dumps({"requirements": [{"id": "R1", "text": "plate 80x50x6", "check": "bbox", "part": "plate", "size": [80, 50, 6]}]})
        p = self.project(["```json\n%s\n```" % simple_req] + STEPS)
        p.plan()
        self.assertEqual(len(self.calls), 3)  # requirements + design + assembly only (no spec-autocheck)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "check_auto.py")))

        # Custom check.py also skips auto generation
        open(os.path.join(self.dir, "check.py"), "w", encoding="utf-8").write("print('GRADE {\"passed\":1,\"total\":1,\"results\":[]}')\n")
        self.calls.clear()
        p2 = self.project([STEPS[1]])
        p2.plan()
        self.assertFalse(any("spec-autocheck" in str(c) for c in self.calls))


def _grade(**ok):
    """A dry-run answer of the fake sandbox: {id: passed}."""
    return {"passed": sum(ok.values()), "total": len(ok), "results": [{"check": i, "id": i, "ok": v, "detail": "d"} for i, v in ok.items()]}


class DryBox(AdaptiveBox):
    dry = []                                  # answers of the dry runs, in order

    def run(self, args, timeout=600):
        if "_dry_out" in args:
            return 0, "GRADE " + json.dumps(DryBox.dry.pop(0))
        return super().run(args, timeout)


class CodeErrorWording(unittest.TestCase):
    def test_programming_errors_are_told_apart_from_missing_data(self):
        for bad in ("cannot measure: AttributeError: 'Solid' object has no attribute 'Faces'", "Error: name 'x' is not defined", "f() got an unexpected keyword argument 'y'"):
            self.assertTrue(engine.CODE_ERROR.search(bad), bad)
        for fine in ("cannot measure: AttributeError: 'NoneType' object has no attribute 'items'", "cannot measure: KeyError: 'JOINTS'", "no hole of 4.2 mm", "list index out of range"):
            self.assertFalse(engine.CODE_ERROR.search(fine), fine)


class NothingTurnsGreenByItself(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.write("spec.md", "R2 holds 0.4 Nm\nR3a plate 6 mm\nR3b Ra 3.2\nR3 flat\n")
        self.write("requirements.json", json.dumps({"requirements": [{"id": i, "text": "t " + i, "check": None, "why": "w"} for i in ("R2", "R3a", "R3b", "R3")]}))
        self.prompts = []

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as f:
            f.write(text)

    def project(self, *replies, box=DryBox):
        queue = list(replies)

        def strong(system, user):
            self.prompts.append(user)
            return queue.pop(0), {}
        return engine.Project(self.dir, None, strong, box, log=lambda m: None, requirements=True, auto_check=True)

    def checker(self, *ids):
        return "import checklib\nAUTO_CHECKS = %r\ns = checklib.Suite()\ns.emit()\n" % [{"id": i, "text": i, "how": "claims " + i} for i in ids]

    def test_a_check_that_passes_without_the_parts_or_never_runs_is_refused(self):
        code = "```python\n%s```" % self.checker("R2", "R3a")
        DryBox.dry = [_grade(R2=True, R3a=False), _grade(R2=False)]
        p = self.project(code, code)
        self.assertIsNone(p.make_auto_checks())
        self.assertIn("PASS although none", self.prompts[1]); self.assertIn("R2", self.prompts[1].split("PASS although")[1])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "check_auto.py")))
        s = p.checks_summary()
        self.assertEqual([u["id"] for u in s["unchecked"]], ["R2", "R3a", "R3b", "R3"]); self.assertEqual(s["ai_checked"], [])
        self.assertIn("never run through suite.check(): R3a", s["notes"][-1]); self.assertIn("bị từ chối", p._checks_markdown())
        DryBox.dry = [_grade(R2=False, R3a=False)]                                       # a good one later clears the note
        self.assertTrue(self.project(code).make_auto_checks()); self.assertFalse(any("bị từ chối" in n for n in p.__class__(self.dir, None, None, DryBox).checks_summary()["notes"]))

    def test_a_hand_printed_pass_count_is_refused_too(self):
        code = "```python\n%s```" % self.checker("R2")
        DryBox.dry = [{"passed": 1, "total": 1, "results": [{"id": "R2", "ok": False}]}, {"passed": 0, "total": 1}]
        self.assertIsNone(self.project(code, code).make_auto_checks())

    def test_only_the_same_number_counts_and_it_stays_visible(self):
        self.write("check_auto.py", self.checker("R3a", "R2-geom"))
        p = self.project()
        s = p.checks_summary()
        self.assertEqual([u["id"] for u in s["ai_checked"]], ["R3a"])
        self.assertEqual([u["id"] for u in s["unchecked"]], ["R2", "R3b", "R3"])
        md = p._checks_markdown()
        for word in ("CHỈ KIỂM BẰNG MÃ DO AI VIẾT (1)", "CHƯA KIỂM (3)", "đọc tệp này"):
            self.assertIn(word, md)
        r = p.report(None, {"passed": 2, "total": 2, "results": []})
        rep = p.read("out/report.md")
        self.assertIn("ALL 2 CHECKS PASS — BASIC CHECKS ONLY", rep) if r["basic_only"] else self.fail("only AI checks: must be basic only")
        self.assertIn("1 requirement(s) looked at only by AI-written code", rep)
        self.assertIn("requirement list: w — the code says it measures: claims R3a", rep); self.assertIn("danh sách kiểm ghi: w", md); self.assertEqual([u["id"] for u in r["ai_checked"]], ["R3a"])

    def test_without_a_list_the_numbers_of_the_specification_are_still_accounted_for(self):
        os.remove(os.path.join(self.dir, "requirements.json")); self.write("check_auto.py", self.checker("R2"))
        s = self.project().checks_summary()
        self.assertEqual([u["id"] for u in s["ai_checked"]], ["R2"])
        self.assertEqual(sorted(u["id"] for u in s["unchecked"]), ["R3"])

    def test_an_unreadable_checker_is_reported_not_hidden(self):
        self.write("check_auto.py", "def broken(:")
        p = self.project()
        with self.assertRaisesRegex(RuntimeError, "check_auto.py"):
            p.approve()
        p.report("stopped", None)
        self.assertIn("check_auto.py không hợp lệ", p.read("out/report.md"))

    def test_the_app_says_which_results_rest_on_ai_code(self):
        from cadfabric import config as cfg_mod, web
        self.write("check_auto.py", self.checker("R2"))
        p = self.project(); res = p.report(None, {"passed": 1, "total": 1, "results": []})
        sess = web.Session(None, dict(cfg_mod.DEFAULTS, workspace=self.dir, design_mode="mech", data_dir=os.path.join(self.dir, "data")), local=True)
        sess._emit_mech_finish(self.dir, p, res, 1.0)
        card = [e for e in sess.events if e.get("kind") == "mech_result"][0]
        final = [e for e in sess.events if e.get("kind") == "final"][0]["text"]
        self.assertEqual([u["id"] for u in card["ai_checked"]], ["R2"])
        self.assertIn("1 yêu cầu chỉ được kiểm bằng mã do AI viết", final); self.assertIn("Chỉ kiểm cơ bản", final)
        res = p.report(None, {"passed": 1, "total": 1, "results": []}, {"passed": 0, "total": 1, "results": [{"id": "R2", "ok": False, "detail": "x"}]})
        sess.events.clear(); sess._emit_mech_finish(self.dir, p, res, 1.0)
        self.assertEqual([e for e in sess.events if e["kind"] == "mech_result"][0]["advisory"]["total"], 1)
        self.assertIn("0/1 đạt (không tính", sess.events[-1]["text"]); self.assertEqual(sess.events[-1]["warnings"], 0)
        html = open(web.PAGE, encoding="utf-8").read()
        for word in ("ev.ai_checked", "byAi>0", "check_auto.py"):
            self.assertIn(word, html)

    def test_cutoff_continuation_syntax_line_retry_and_clean_spec_markdown(self):
        # 1) SyntaxError reports exact offending line and passes YOUR PREVIOUS CODE on retry
        bad_syntax = "```python\nimport checklib\nAUTO_CHECKS = [{'id': 'R2', 'text': 'coax', 'how': 'h'}]\ndef _ validate(m):\n    return False, 'x'\ns = checklib.Suite()\ns.emit()\n```"
        err_info = checklib.inspect_auto_checker(bad_syntax.strip("`python\n"))
        self.assertIn("def _ validate(m):", err_info["error"])
        good = "```python\nimport checklib\nAUTO_CHECKS = [{'id': 'R2', 'text': 'coax', 'how': 'h'}]\nREQUIRED_PARTS = ['p']\ns = checklib.Suite()\ns.check('R2', lambda: (False, 'miss') if 'p' not in s.parts else (True, 'ok'))\ns.emit()\n```"
        DryBox.dry = [_grade(R2=False)]
        p = self.project(bad_syntax, good)
        info = p.make_auto_checks()
        self.assertIsNotNone(info)
        self.assertIn("YOUR PREVIOUS CODE:", self.prompts[1])
        self.assertIn("def _ validate(m):", self.prompts[1])

        # 2) Cut-off code block without closing ``` continues seamlessly via salvage_code + latest
        cut_part1 = (
            "```python\nimport checklib\n"
            "AUTO_CHECKS = [{'id': 'R2', 'text': 'coax', 'how': 'h'}]\n"
            "REQUIRED_PARTS = ['p']\n"
            "def _helper(parts):\n    return 'p' in parts\n"
            "def _cut_half("
        )
        cut_part2 = (
            "```python\ns = checklib.Suite()\n"
            "s.check('R2', lambda: (False, 'miss') if not _helper(s.parts) else (True, 'ok'))\n"
            "s.emit()\n```"
        )
        DryBox.dry = [_grade(R2=False)]
        p2 = self.project(cut_part1, cut_part2)
        info2 = p2.make_auto_checks()
        self.assertIsNotNone(info2)
        saved = p2.read("check_auto.py")
        self.assertIn("def _helper(parts):", saved)
        self.assertIn("s.emit()", saved)

        # 3) clean_spec_markdown strips CLI agent preamble before # heading but preserves headingless specs
        noisy = (
            "Let's first check if there are any files in `/tmp/x`.\n"
            'Wait—the user says: "Turn into Markdown."\n\n'
            "# Mechanical Engineering Specification\nR1 plate 80x50x6\n"
        )
        self.assertEqual(engine.clean_spec_markdown(noisy), "# Mechanical Engineering Specification\nR1 plate 80x50x6")
        fenced = "```markdown\n# Spec Title\nR1 box\n```"
        self.assertEqual(engine.clean_spec_markdown(fenced), "# Spec Title\nR1 box")
        no_head = "R1 plate 80x50x6\n## Notes\nok"
        self.assertEqual(engine.clean_spec_markdown(no_head), no_head)


def _docker_ready():
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", sandbox.IMAGE], capture_output=True, timeout=60).returncode == 0


GOOD_MODEL = r'''
import json, math, os, build123d as bd
from OCP.BRepTools import BRepTools

# Housing: outer 70x70x16 centered at z=8, bore Ø20.2 along Z, 4xM4 holes (Ø4.5) on PCD 50
housing = bd.Pos(0, 0, 8) * bd.Box(70, 70, 16)
housing -= bd.Pos(0, 0, 8) * bd.Cylinder(10.1, 20)
for ang in (0, 90, 180, 270):
    x = 25.0 * math.cos(math.radians(ang))
    y = 25.0 * math.sin(math.radians(ang))
    housing -= bd.Pos(x, y, 8) * bd.Cylinder(2.25, 20)

# Shaft: coaxial stepped Ø20.0 journal z=-2..18 (clearance = 0.20 mm)
shaft = bd.Pos(0, 0, 8) * bd.Cylinder(10.0, 20)

# Pivoted arm attached to frame side (x=45..75, y=-4..4, z=4..12)
arm = bd.Pos(60, 0, 8) * bd.Box(30, 8, 8)

# M3x10 screw seated at z=16 pointing -Z into housing
screw_m3 = bd.Pos(20, 20, 16 - 5) * bd.Cylinder(1.5, 10)

meta = {
    "LINKS": {"housing": "body", "shaft": "body", "screw_m3": "body", "arm": "arm_link"},
    "JOINTS": {"j_arm": {"parent": "body", "child": "arm_link", "origin": [45, 0, 8], "axis": [0, 0, 1], "range": [-45, 45], "type": "revolute"}},
    "SCREWS": {"screw_m3": {"d": 3, "L": 10, "origin": [20, 20, 16], "dir": [0, 0, -1]}},
}
os.makedirs("out_good", exist_ok=True)
for n, s in (("housing", housing), ("shaft", shaft), ("arm", arm), ("screw_m3", screw_m3)):
    BRepTools.Write_s(s.solids()[0].wrapped, "out_good/%s.brep" % n)
with open("out_good/meta.json", "w") as f:
    json.dump(meta, f)

# Bad model: shaft offset +0.8mm, missing 1 bolt hole, arm shifted into housing on rotation
housing_bad = bd.Pos(0, 0, 8) * bd.Box(70, 70, 16) - (bd.Pos(0, 0, 8) * bd.Cylinder(10.1, 20))
for ang in (0, 90, 180):
    housing_bad -= bd.Pos(25.0 * math.cos(math.radians(ang)), 25.0 * math.sin(math.radians(ang)), 8) * bd.Cylinder(2.25, 20)
shaft_bad = bd.Pos(0.8, 0, 8) * bd.Cylinder(10.0, 20)
arm_bad = bd.Pos(38, 0, 8) * bd.Box(26, 8, 8)  # pivots at x=45, so overlaps housing when rotated 90 deg
screw_bad = bd.Pos(200, 200, 16 - 5) * bd.Cylinder(1.5, 10)
meta_bad = {
    "LINKS": meta["LINKS"],
    "JOINTS": {"j_arm": {"parent": "body", "child": "arm_link", "origin": [45, 0, 8], "axis": [0, 0, 1], "range": [-90, 90], "type": "revolute"}},
    "SCREWS": {"screw_m3": {"d": 3, "L": 10, "origin": [200, 200, 16], "dir": [0, 0, -1]}},
}
os.makedirs("out_bad", exist_ok=True)
for n, s in (("housing", housing_bad), ("shaft", shaft_bad), ("arm", arm_bad), ("screw_m3", screw_bad)):
    BRepTools.Write_s(s.solids()[0].wrapped, "out_bad/%s.brep" % n)
with open("out_bad/meta.json", "w") as f:
    json.dump(meta_bad, f)
'''

REAL_CHECK_AUTO = r'''import checklib

AUTO_CHECKS = [
    {"id": "R2", "text": "Shaft coaxial with housing bore", "how": "coaxial <= 0.1 mm"},
    {"id": "R3", "text": "Shaft journal clearance fit 0.1..0.3 mm", "how": "radial_fit 0.1..0.3 mm"},
    {"id": "R4", "text": "4xM4 flange bolt circle PCD 50", "how": "bolt_circle count=4 pcd=50 hole_d=4.5"},
    {"id": "R5", "text": "M3 screw engaged in housing", "how": "screw_engagement"},
    {"id": "R6", "text": "Arm pivot free of collision at +-45 deg", "how": "pose_interferences"},
    {"id": "R7", "text": "System CoM inside support base", "how": "center_of_mass + support_polygon_margin"},
]
REQUIRED_PARTS = ["housing", "shaft", "arm", "screw_m3"]
REQUIRED_META = {"LINKS": "map part->link", "JOINTS": "map joint->chain", "SCREWS": "map screw->spec"}

suite = checklib.Suite()
suite.check("R2", lambda: checklib.coaxial(suite.parts["housing"], suite.parts["shaft"], diameter_a=20.2, diameter_b=20.0, offset_tol=0.1, tol=0.5),
            text="Coaxial bore/shaft")
suite.check("R3", lambda: checklib.radial_fit(suite.parts["housing"], suite.parts["shaft"], nominal_d=20.0, min_clearance=0.1, max_clearance=0.3, offset_tol=0.15),
            text="Radial clearance fit")
suite.check("R4", lambda: checklib.bolt_circle(suite.parts["housing"], count=4, pcd=50.0, hole_d=4.5, axis="z"),
            text="Flange bolt circle")
suite.check("R5", lambda: checklib.screw_engagement(suite.parts, "screw_m3", suite.meta["SCREWS"]["screw_m3"]),
            text="Fastener engagement")
suite.check("R6", lambda: checklib.pose_interferences(suite.parts, suite.meta["LINKS"], suite.meta["JOINTS"], {"j_arm": 45.0}),
            text="Motion clearance +45 deg")

def c_com():
    mass, (cx, cy, _cz) = checklib.center_of_mass(suite.parts)
    m = checklib.support_polygon_margin((cx, cy), [(-35, -35), (75, -35), (75, 35), (-35, 35)])
    return mass > 10 and m >= 5.0, "mass %.1f g, margin %.1f mm" % (mass, m)

suite.check("R7", c_com, text="CoM stability")
suite.emit()
'''


@unittest.skipUnless(_docker_ready(), "needs Docker and the cadfabric-mech image")
class RealDockerChecklibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box = sandbox.Box("autocheck")
        with open(reqcheck.__file__, encoding="utf-8") as f:
            cls.box.put("reqcheck.py", f.read())
        with open(checklib.__file__, encoding="utf-8") as f:
            cls.box.put("checklib.py", f.read())
        cls.box.put("build_models.py", GOOD_MODEL)
        cls.box.put("check_auto.py", REAL_CHECK_AUTO)
        rc, out = cls.box.run(["python", "build_models.py"], 600)
        assert rc == 0, out

    @classmethod
    def tearDownClass(cls):
        cls.box.close()

    def test_the_gate_accepts_a_real_checker_and_refuses_empty_ones_in_the_sandbox(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        open(os.path.join(d, "spec.md"), "w").write("R2 coaxial\n")
        empty = ('import checklib\ns = checklib.Suite()\ns.check("R2", lambda: (True, "ok"))\ns.emit()\n',
                 'import checklib\ns = checklib.Suite()\ns.check("R2", lambda: (not [n for n in s.select("pin*") if s.parts[n].volume > 1], "no bad pin"))\ns.emit()\n')

        def advisor(code):                        # a closure: the engine passes the stage as a third argument to functions that take one
            return lambda system, user: ("```python\n%s```" % code, {})
        for code in empty:
            p = engine.Project(d, None, advisor(code), sandbox.Box, log=lambda m: None)
            self.assertIsNone(p.make_auto_checks(tries=1), code)
            self.assertIn("PASS although none", p.state["auto_rejected"])
        wrong = ('import checklib\nREQUIRED_PARTS = ["plate", "pin_*"]\ns = checklib.Suite()\n'
                 'def a():\n    try:\n        return s.parts["plate"].common(s.parts["pin_1"]).Volume < 1, "ok"\n    except Exception as e:\n        return False, "Error: %s" % e\n'
                 's.check("R2", a)\ns.check("R3", lambda: (len(s.parts["plate"].Faces()) > 0, "ok"))\ns.emit()\n')
        p = engine.Project(d, None, advisor(wrong), sandbox.Box, log=lambda m: None)
        self.assertIsNone(p.make_auto_checks(tries=1))
        for word in ("do not exist", "R2: Error: 'Solid' object has no attribute 'common'", "R3: cannot measure: AttributeError"):
            self.assertIn(word, p.state["auto_rejected"])
        p = engine.Project(d, None, advisor(REAL_CHECK_AUTO), sandbox.Box, log=lambda m: None)
        self.assertEqual(len(p.make_auto_checks(tries=1)["checks"]), 6, p.state.get("auto_rejected"))

    def test_real_opencascade_good_and_bad_assemblies_and_dryrun(self):
        # 1) AST check passes on host
        info = checklib.inspect_auto_checker(REAL_CHECK_AUTO)
        self.assertTrue(info["ok"], info)

        # 2) Dry-run prep succeeds cleanly without crashing
        from cadfabric.mech import prompts as mprompts
        self.box.put("dry_prep.py", mprompts.DRYRUN_PREP)
        rc0, out0 = self.box.run(["python", "dry_prep.py"], 120)
        self.assertEqual(rc0, 0, out0)
        rcd, outd = self.box.run(["python", "check_auto.py", "_dry_out"], 120)
        self.assertEqual(rcd, 0, outd)
        dry_line = next(x for x in reversed(outd.splitlines()) if x.startswith("GRADE "))
        self.assertEqual(json.loads(dry_line[6:])["total"], 6)

        # 3) Good assembly passes all 6 checks in Docker
        rc1, out1 = self.box.run(["python", "check_auto.py", "out_good"], 600)
        self.assertEqual(rc1, 0, out1)
        g_good = json.loads(next(x for x in reversed(out1.splitlines()) if x.startswith("GRADE "))[6:])
        self.assertEqual((g_good["passed"], g_good["total"]), (6, 6), g_good)

        # 4) Bad assembly catches coaxiality, radial fit, missing bolt hole, unseated screw, and collision
        rc2, out2 = self.box.run(["python", "check_auto.py", "out_bad"], 600)
        self.assertEqual(rc2, 0, out2)
        g_bad = json.loads(next(x for x in reversed(out2.splitlines()) if x.startswith("GRADE "))[6:])
        res_map = {r["id"]: r for r in g_bad["results"]}
        for rid in ("R2", "R3", "R4", "R5", "R6"):
            self.assertFalse(res_map[rid]["ok"], res_map[rid])


if __name__ == "__main__":
    unittest.main()

