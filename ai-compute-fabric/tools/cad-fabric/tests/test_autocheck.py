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
                return 0, "GRADE " + json.dumps({"passed": 0, "total": 2, "results": [{"check": "R2", "id": "R2", "ok": False, "detail": "missing"}]})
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
            log=lambda m: None, requirements=True, auto_check=True, **opt,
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

        # Run: round 0 fails R2 (0/2 auto checks -> total 4/6), round 1 passes all (6/6)
        FakeBox.grades = [3, 3]
        AdaptiveBox.auto_grade = 0
        # Pop 0 on first call, 2 on second call via custom run override
        orig_run = AdaptiveBox.run
        grades_seq = [0, 2]

        def seq_run(box_self, args, timeout=600):
            if "check_auto.py" in args and "_dry_out" not in args:
                AdaptiveBox.auto_grade = grades_seq.pop(0)
            return orig_run(box_self, args, timeout)

        AdaptiveBox.run = seq_run
        try:
            r = p.run()
        finally:
            AdaptiveBox.run = orig_run

        self.assertEqual((r["grade"]["passed"], r["grade"]["total"]), (6, 6))
        self.assertIn("checklib.py", {k[1] for k in AdaptiveBox.seen_files if k[0] == "judge"})
        self.assertIn("check_auto.py", {k[1] for k in AdaptiveBox.seen_files if k[0] == "judge"})
        # Verify failing measurement from round 0 was sent to FIX_SYSTEM advisor
        fix_prompts = [u for who, _s, u in self.calls if who == "strong" and "CHECK RESULT:" in u]
        self.assertEqual(len(fix_prompts), 1)
        self.assertIn("0.42 mm", fix_prompts[0])
        rep = p.read("out/report.md")
        self.assertIn("Product-specific sandbox checks", rep)
        self.assertIn("NOT checked (1)", rep)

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

