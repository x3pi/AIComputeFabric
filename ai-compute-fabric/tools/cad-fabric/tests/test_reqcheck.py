"""The reusable checks: reading the list (host), and measuring real solids in the Docker sandbox (skipped without Docker)."""
import json, os, shutil, subprocess, tarfile, tempfile, unittest

from cadfabric.mech import engine, reqcheck, sandbox

try:
    from tests.test_mech import FakeBox, GOOD, STEPS
except ImportError:                                    # run with tests/ itself on the path (discover -s tests)
    from test_mech import FakeBox, GOOD, STEPS

REQ = lambda *items: json.dumps({"requirements": list(items)})


class Reading(unittest.TestCase):
    def test_nothing_is_dropped_silently(self):
        text = REQ({"id": "R1", "text": "plate", "check": "bbox", "part": "plate", "size": [80, 50, 6]},
                   {"id": "R2", "text": "holds 50 kg", "check": None, "why": "needs a strength calculation"},
                   {"id": "R3", "text": "x", "check": "wall_thickness", "part": "plate"},
                   {"id": "R4", "text": "x", "check": "hole", "part": "plate", "diameter": -1},
                   {"id": "R5a", "text": "x", "check": "hole", "part": "plate", "diameter": 4, "positions": [[0, 0]]}, "rubbish")
        run, skipped = reqcheck.load(text, spec="R1 plate\nR2 load\nR3\nR4\nR5\n- R6 the surface is smooth\n")
        self.assertEqual([r["id"] for r in run], ["R1"])
        self.assertEqual([s["id"] for s in skipped], ["R2", "R3", "R4", "R5a", "#6", "R6"])
        why = {s["id"]: s["why"] for s in skipped}
        self.assertEqual(why["R2"], "needs a strength calculation"); self.assertIn("không có phép kiểm", why["R3"]); self.assertIn("diameter", why["R4"]); self.assertIn("axis", why["R5a"])
        self.assertIn("spec.md", why["R6"]); self.assertIn("surface is smooth", skipped[-1]["text"])

    def test_added_checks_are_validated_before_anything_runs(self):
        bad = {
            "wall_no_limit": dict(check="wall", part="p"), "wall_bad_box": dict(check="wall", part="p", min=1, within=[[0, 0, 0], [0, 1, 1]]),
            "bound_empty": dict(check="bound", part="p"), "bound_reversed": dict(check="bound", part="p", zmax=[10, 5]),
            "probe_both": dict(check="probe", part="p", axis="z", at=[0, 0], hit=[0, 1], miss=True), "probe_side": dict(check="probe", part="p", axis="z", at=[0, 0], hit=[0, 1], **{"from": "up"}),
            "probe_at": dict(check="probe", part="p", axis="z", at=[0], hit=[0, 1]), "sym_plane": dict(check="symmetric", a="p", plane="q"),
            "sym_swap": dict(check="symmetric", a="p", plane="y", swap=["_L"]), "sym_both": dict(check="symmetric", a="p", plane="y", b="q", swap=["_L", "_R"]),
            "com_none": dict(check="com", part="p"), "valid_solids": dict(check="valid", part="p", solids=0), "near_zero": dict(check="distance", a="p", b="q", max=1, near=0),
        }
        for name, r in bad.items():
            self.assertTrue(reqcheck.problem(r), name)
        good = [dict(check="wall", part="p", nominal=[2, None]), dict(check="bound", part="p", group=True, dy=[None, 850]), dict(check="com", part="@all", z=[None, 70]),
                dict(check="probe", part="p", axis="x", at=[0, 0], miss=True), dict(check="symmetric", a="*_L", plane="y", swap=["_L", "_R"]),
                dict(check="connected", part="*", to="frame"), dict(check="valid", part="*", solids=2), dict(check="distance", a="p*", b="p*", near=5, min=1.5, max=2)]
        for r in good:
            self.assertEqual(reqcheck.problem(r), "", r)
            self.assertTrue(reqcheck.describe(r))
        self.assertIn("frame", reqcheck.labels([good[5]]))

    def test_only_a_number_that_opens_a_line_counts_as_a_requirement(self):
        spec = "Legs L1..L4 (left) and R1..R4 (right)\nR1..R4 are right legs\nbo góc R5 cho mọi cạnh\nR2: a\n- **R3** b\n| R4 | c |\n### R6\n3. R7 d\nR10) e\n"
        self.assertEqual(sorted(reqcheck.numbered(spec)), ["R10", "R2", "R3", "R4", "R6", "R7"])
        self.assertEqual([s["id"] for s in reqcheck.load(REQ(), spec)[1]], ["R2", "R3", "R4", "R6", "R7", "R10"])

    def test_loose_or_wrong_fields_are_refused(self):
        for bad in ({"check": "bbox", "part": "p", "size": [None, None, None]}, {"check": "mass", "part": "p", "density": 1}, {"check": "distance", "a": "p", "b": "q"},
                    {"check": "distance", "a": "p", "b": "q", "min": 0}, {"check": "mass", "part": "p", "density": 1, "min": 0}, {"check": "no_overlap", "a": "p"},
                    {"check": "bbox", "part": "p", "size": [1, 2, 3], "tolerance": 99}, {"check": "hole", "part": "p", "diameter": 3, "count": 1.5},
                    {"check": "hole", "part": "p", "diameter": 3, "through": "yes"}, {"check": "extent", "part": "p"}, {"check": "fits", "part": "p", "box": [1, 2, 0]}):
            self.assertTrue(reqcheck.problem(dict(bad, id="R1")), bad)

    def test_unreadable_list_is_an_error_not_an_empty_list(self):
        with self.assertRaises(ValueError):
            reqcheck.load("{not json")

    def test_description_shows_what_will_be_measured(self):
        d = reqcheck.describe({"check": "hole", "part": "plate", "diameter": 4.2, "axis": "z", "count": 4, "through": True})
        for word in ("Ø4.2", "±0.2", "plate", "trục z", "đúng 4", "xuyên suốt"):
            self.assertIn(word, d)
        self.assertEqual(reqcheck.labels([{"part": "b"}, {"a": "pin", "b": "b"}, {"part": reqcheck.WHOLE}]), ["b", "pin"])


LIST = [{"id": "R1", "text": "plate 80x50x6", "check": "bbox", "part": "plate", "size": [80, 50, 6]},
        {"id": "R2", "text": "carries 5 kg", "check": None, "why": "needs a strength analysis"}]
REPLY = "```json\n%s\n```" % REQ(*LIST)


class ReqBox(FakeBox):
    ok = True                                     # what the fake requirement checker says
    put_files = {}

    def put(self, name, text):
        super().put(name, text); ReqBox.put_files[(self.tag, name)] = text

    def __init__(self, tag):
        super().__init__(tag); self.tag = tag

    def run(self, args, timeout=600):
        if "check_requirements.py" in args:
            items = reqcheck.load(self.files["requirements.json"])[0]
            res = [{"check": "%s %s" % (r["id"], reqcheck.describe(r)), "id": r["id"], "ok": ReqBox.ok, "detail": "plate: 80 x 50 x 8"} for r in items]
            return 0, "GRADE " + json.dumps({"passed": sum(x["ok"] for x in res), "total": len(res), "results": res})
        return super().run(args, timeout)


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.dir)
        open(os.path.join(self.dir, "spec.md"), "w").write("R1 plate 80x50x6\nR2 carries 5 kg\nR3 looks nice\n")
        self.calls, ReqBox.ok, ReqBox.put_files = [], True, {}
        FakeBox.grades = []

    def project(self, strong, worker=(), **opt):
        strong, worker = list(strong), list(worker)

        def make(who, queue):
            def f(system, user):
                self.calls.append((who, system, user))
                return queue.pop(0), {"usd": 0, "output": 1}
            return f
        return engine.Project(self.dir, make("worker", worker), make("strong", strong), ReqBox, log=lambda m: None, requirements=True,
                              **dict({"triage": False}, **opt))     # the review of what keeps failing: tests/test_triage.py

    def test_the_list_is_made_from_the_specification_before_the_design_and_gives_the_part_names(self):
        p = self.project([REPLY] + STEPS); p.plan()
        first, design, assembly = self.calls
        self.assertIn("independent inspector", first[1]); self.assertNotIn("def ", first[2])
        self.assertNotIn("PART LABELS", design[2]); self.assertIn("PART LABELS", assembly[2]); self.assertIn("plate", assembly[2].split("PART LABELS")[1].split("\n")[0])
        self.assertNotIn("80, 50, 6", assembly[2])                                     # the designer is told the names, not the test
        md = p.read("plan.md")
        for word in ("đo: kích thước bao chi tiết plate = 80 × 50 × 6", "CHƯA KIỂM (2)", "needs a strength analysis", "R3"):
            self.assertIn(word, md)

    def test_an_unusable_answer_is_asked_again_and_an_existing_list_or_checker_is_kept(self):
        p = self.project(["no json here", REPLY] + STEPS); p.plan()
        self.assertIn("COULD NOT BE USED", self.calls[1][2]); self.assertEqual(len(self.calls), 4)
        self.calls.clear(); q = self.project([STEPS[1]]); q.plan()                      # list and design already there
        self.assertEqual(len(self.calls), 1)
        os.remove(os.path.join(self.dir, "requirements.json")); open(os.path.join(self.dir, "check.py"), "w").write("print()")
        self.calls.clear(); self.project([STEPS[1]]).plan()
        self.assertEqual(len(self.calls), 1); self.assertFalse(os.path.exists(os.path.join(self.dir, "requirements.json")))

    def test_changing_the_list_needs_a_new_approval_and_a_broken_list_cannot_be_approved(self):
        p = self.project([REPLY] + STEPS); p.plan(); p.approve()
        open(os.path.join(self.dir, "requirements.json"), "w").write(REQ(LIST[1]))
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            p.run()
        open(os.path.join(self.dir, "requirements.json"), "w").write("{broken")
        with self.assertRaisesRegex(RuntimeError, "không đọc được"):
            p.approve()

    def test_a_failed_requirement_reaches_the_advisor_and_the_report_names_what_was_not_checked(self):
        p = self.project([REPLY] + STEPS + ["```python\nX = 1\n```"], worker=[GOOD % "plate", GOOD % "pin"], fix_rounds=1); p.plan(); p.approve()
        FakeBox.grades = [3, 3]; ReqBox.ok = False
        r = p.run()
        self.assertEqual((r["grade"]["passed"], r["grade"]["total"], r["measured"], r["basic_only"]), (3, 4, 1, False))
        self.assertIn("80 x 50 x 8", self.calls[-1][2])                                # the failing measurement was sent to be fixed
        self.assertEqual(ReqBox.put_files[("judge", "requirements.json")], p.read("requirements.json"))
        self.assertNotIn(("work", "requirements.json"), ReqBox.put_files)               # model-written code never sits next to the list
        rep = p.read("out/report.md")
        for word in ("checks NOT all passing", "R1 FAIL", "NOT checked (2)", "carries 5 kg", "looks nice"):
            self.assertIn(word, rep)

    def test_all_passing_is_still_qualified(self):
        p = self.project([REPLY] + STEPS, worker=[GOOD % "plate", GOOD % "pin"]); p.plan(); p.approve(); FakeBox.grades = [3]
        r = p.run()
        self.assertIn("ALL 4 CHECKS PASS — 2 requirement(s) NOT checked", p.read("out/report.md")); self.assertEqual(len(r["unchecked"]), 2)

    def test_a_list_added_after_a_build_is_measured_even_when_the_fix_rounds_were_used_up(self):
        p = self.project(STEPS + ["```python\nX = 1\n```"], worker=[GOOD % "plate", GOOD % "pin"], fix_rounds=1)
        p.opt["requirements"] = False; p.plan(); p.approve(); FakeBox.grades = [2, 2]; p.run()
        self.assertEqual(len(p.state["assembly"]), 2)
        FakeBox.grades = [3]; self.assertEqual(p.run()["grade"]["total"], 3)              # nothing left to fix: measured once more, no crash
        with tarfile.open(os.path.join(self.dir, "out", "stl.tar"), "w") as t:
            t.addfile(tarfile.TarInfo("stl/base_plate.stl"))
        q = self.project([REPLY]); q.make_requirements()
        self.assertIn("base_plate", self.calls[-1][2])
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            q.run()
        q.approve(); self.assertEqual(q.state["assembly"], []); FakeBox.grades = [3]
        self.assertEqual(q.run()["grade"]["total"], 4)
        q.approve(); self.assertEqual(len(q.state["assembly"]), 1)                        # same list again: the history stays

    def test_a_changed_specification_remakes_an_untouched_list_but_never_an_edited_one(self):
        self.project([REPLY] + STEPS).plan()
        spec, listfile = os.path.join(self.dir, "spec.md"), os.path.join(self.dir, "requirements.json")
        open(spec, "a").write("R4 new\n"); self.calls.clear()
        self.project([REPLY] + STEPS).plan()                        # a changed spec also redoes the design
        self.assertIn("R4 new", self.calls[0][2]); self.assertIn("independent inspector", self.calls[0][1])
        open(listfile, "w").write(REQ(LIST[0])); open(spec, "a").write("R5 newer\n"); self.calls.clear()
        p = self.project(STEPS); p.plan()
        self.assertEqual(len(self.calls), 2); self.assertEqual(open(listfile).read(), REQ(LIST[0]))
        self.assertIn("đã đổi sau khi lập", p.read("plan.md")); self.assertIn("đã đổi", p.checks_summary()["notes"][0])

    def test_a_check_that_cannot_fail_is_sent_back_once_then_listed_as_not_checked(self):
        loose = REQ(LIST[0], {"id": "R2", "text": "apart", "check": "distance", "a": "pin", "b": "plate", "min": 0})
        p = self.project(["```json\n%s\n```" % loose] * 2)
        run, skipped = p.make_requirements()
        self.assertIn("R2: cần max", self.calls[1][2]); self.assertEqual(len(self.calls), 2)
        self.assertEqual([r["id"] for r in run], ["R1"]); self.assertIn("R2", [s["id"] for s in skipped])

    def test_an_unnumbered_specification_is_flagged(self):
        open(os.path.join(self.dir, "spec.md"), "w").write("a plate 80x50x6\n")
        p = self.project([REPLY] + STEPS, worker=[GOOD % "plate", GOOD % "pin"]); p.plan(); p.approve(); FakeBox.grades = [3]; p.run()
        for name in ("plan.md", "out/report.md"):
            self.assertIn("không đánh số yêu cầu", p.read(name))

    def test_without_a_list_the_report_says_basic_only(self):
        p = engine.Project(self.dir, lambda s, u: (GOOD % ("plate" if "TASK `plate`" in u else "pin"), {}),
                           lambda s, u: (STEPS["STEP 2" in s], {}), ReqBox, log=lambda m: None)
        p.plan(); p.approve(); FakeBox.grades = [3]
        r = p.run()
        self.assertTrue(r["basic_only"]); self.assertIn("ALL 3 CHECKS PASS — BASIC CHECKS ONLY", p.read("out/report.md"))


def _docker_ready():
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", sandbox.IMAGE], capture_output=True, timeout=60).returncode == 0


# a plate with 4 through holes, one blind hole with a drill point, a slot and filleted corners; a pin that sits in a hole with 0.1 mm play
MODEL = '''
import json, build123d as bd
from OCP.BRepTools import BRepTools
cyl = lambda r, z0, z1, x=0, y=0: bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)
plate = bd.Pos(0, 0, 3) * bd.Box(80, 50, 6)
plate = bd.fillet(plate.edges().filter_by(bd.Axis.Z), 5)
for x in (-30, 30):
    for y in (-18, 18):
        plate -= cyl(2.1, -1, 7, x, y)
plate -= cyl(3, 2, 7, 0, 15)
plate -= bd.Pos(0, 15, 2 - 0.9) * bd.Cone(0.001, 3, 1.8)
slot = bd.Pos(0, -15, 3) * bd.Box(10, 6, 8) + cyl(3, -1, 7, -5, -15) + cyl(3, -1, 7, 5, -15)
plate -= slot
plate -= cyl(4.1, -1, 7)
pin = cyl(4, -4, 14)
BRepTools.Write_s(cyl(5, -4, 14).solids()[0].wrapped, "out/fat.brep")
for name, s in (("plate", plate.solids()[0]), ("pin", pin.solids()[0])):
    BRepTools.Write_s(s.wrapped, "out/%s.brep" % name)
'''


@unittest.skipUnless(_docker_ready(), "needs Docker and the cadfabric-mech image")
class RealSolids(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box = sandbox.Box("reqtest")
        cls.box.put("model.py", MODEL)
        rc, out = cls.box.run(["sh", "-c", "mkdir -p out && python model.py"], 600)
        assert rc == 0, out
        with open(reqcheck.__file__, encoding="utf-8") as f:
            cls.box.put("check_requirements.py", f.read())

    @classmethod
    def tearDownClass(cls):
        cls.box.close()

    def grade(self, items):
        self.box.put("requirements.json", REQ(*[dict(r, id="T%d" % i) for i, (r, _) in enumerate(items)]))
        rc, out = self.box.run(["python", "check_requirements.py", "out"], 600)
        line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
        self.assertIsNotNone(line, out)
        g = json.loads(line[6:])
        self.assertEqual(g["total"], len(items), g)
        wrong = [(r, x["ok"], x["detail"]) for (r, want), x in zip(items, g["results"]) if x["ok"] != want]
        self.assertEqual(wrong, [])

    def test_right_values_pass_and_wrong_values_fail(self):
        P, four = {"part": "plate"}, [[-30, -18], [-30, 18], [30, -18], [30, 18]]
        H = lambda **kw: dict(P, check="hole", **kw)
        self.grade([
            (dict(check="parts", part="p*", count=2), True), (dict(check="parts", part="p*", count=3), False),
            (dict(check="no_overlap", a="pin", b="plate"), True), (dict(check="no_overlap", a="fat", b="plate"), False),
            (dict(check="distance", a="fat", b="plate", min=0.01), False), (dict(check="no_overlap", a="pin", b="pin"), False),
            (dict(P, check="bbox", size=[80, 50, 6]), True), (dict(P, check="bbox", size=[80, 50, 8]), False),
            (dict(P, check="bbox", size=[6, 80, 50], any_order=True), True), (dict(P, check="bbox", size=[6, 80, 50]), False),
            (dict(P, check="extent", z=[0, 6]), True), (dict(P, check="extent", z=[-3, 3]), False),
            (dict(P, check="extent", z=[None, 10]), True), (dict(P, check="extent", z=[None, 3]), False),     # one end null: a side, not an edge
            (dict(P, check="extent", z=[-5, None]), True), (dict(P, check="extent", z=[1, None]), False),
            (H(diameter=4.2, axis="z", count=4, positions=four, through=True), True),
            (H(diameter=4.2, count=3), False), (H(diameter=5.0), False), (H(diameter=4.2, axis="x"), False),
            (H(diameter=4.2, axis="z", positions=[[-30, -18], [31, 18]]), False), (H(diameter=4.2, through=False), False),
            (H(diameter=6, axis="z", count=1, through=False, depth=4), True), (H(diameter=6, through=True), False), (H(diameter=6, depth=6), False),
            (H(diameter=10, count=0), True),                                   # the filleted corners are quarter rounds, not holes
            (H(diameter=8.2, count=1, positions=[[0, 0]], axis="z", through=True), True),
            (dict(check="cylinder", part="pin", diameter=8, axis="z", count=1, length=18), True), (dict(check="cylinder", part="pin", diameter=8.5), False),
            (dict(check="cylinder", part="plate", diameter=8.2), False),       # a hole is not an outer cylinder
            (dict(check="distance", a="pin", b="plate", min=0.09, max=0.11), True), (dict(check="distance", a="pin", b="plate", min=0.2), False),
            (dict(P, check="mass", density=1.27, min=20, max=30), True), (dict(P, check="mass", density=1.27, max=10), False),
            (dict(P, check="fits", box=[6, 100, 60]), True), (dict(P, check="fits", box=[70, 60, 7]), False),
            (dict(check="bbox", part="@all", size=[80, 50, 18]), True), (dict(check="bbox", part="lever", size=[1, 1, 1]), False),
        ])


# an open-top cup with 2 mm walls; a left/right pair of ears (ear_L tied to the cup by an arm, ear_R floating), a pair shifted 1 mm,
# two panels with a 1.5 mm seam and a part made of two solids
MODEL2 = """
import build123d as bd
from OCP.BRepTools import BRepTools
cup = bd.Pos(0, 0, 20) * bd.Box(40, 40, 40) - bd.Pos(0, 0, 22) * bd.Box(36, 36, 40)
parts = {"cup": cup, "ear_L": bd.Pos(10, 30, 5) * bd.Box(8, 6, 10), "ear_R": bd.Pos(10, -30, 5) * bd.Box(8, 6, 10),
         "skew": bd.Pos(10, -31, 5) * bd.Box(8, 6, 10), "arm": bd.Pos(10, 23.5, 5) * bd.Box(4, 7, 4),
         "panel_a": bd.Pos(0, 60, 1) * bd.Box(20, 10, 2), "panel_b": bd.Pos(21.5, 60, 1) * bd.Box(20, 10, 2),
         "ear_LID_L": bd.Pos(-10, 30, 5) * bd.Box(8, 6, 10), "ear_LID_R": bd.Pos(-10, -30, 5) * bd.Box(8, 6, 10),
         "hoop": bd.Pos(0, 0, 32) * (bd.Box(60, 60, 4) - bd.Box(50, 50, 4))}       # around the cup, 5 mm away: boxes overlap, solids do not touch
for name, s in parts.items():
    BRepTools.Write_s(s.solids()[0].wrapped, "out/%s.brep" % name)
two = bd.Compound([bd.Pos(0, 100, 0) * bd.Box(2, 2, 2), bd.Pos(5, 100, 0) * bd.Box(2, 2, 2)])
BRepTools.Write_s(two.wrapped, "out/twin.brep")
"""


@unittest.skipUnless(_docker_ready(), "needs Docker and the cadfabric-mech image")
class RealSolidsAddedChecks(RealSolids):
    """valid, bound, wall, symmetric, com, probe, connected and distance "near": the right value passes, a wrong one fails."""
    @classmethod
    def setUpClass(cls):
        cls.box = sandbox.Box("reqtest2")
        cls.box.put("model.py", MODEL2)
        rc, out = cls.box.run(["sh", "-c", "mkdir -p out && python model.py"], 600)
        assert rc == 0, out
        with open(reqcheck.__file__, encoding="utf-8") as f:
            cls.box.put("check_requirements.py", f.read())

    def test_right_values_pass_and_wrong_values_fail(self):
        C = {"part": "cup"}
        self.grade([
            (dict(C, check="valid"), True), (dict(check="valid", part="twin"), False), (dict(check="valid", part="twin", solids=2), True),
            (dict(C, check="bound", zmax=[39.9, 40.1]), True), (dict(C, check="bound", zmax=[41, 45]), False),
            (dict(C, check="bound", zmin=[None, 0]), True), (dict(C, check="bound", dx=[None, 39]), False),
            (dict(check="bound", part="ear_[LR]", group=True, dy=[66, 66]), True), (dict(check="bound", part="ear_[LR]", group=True, dy=[None, 60]), False),
            (dict(check="bound", part="ear_[LR]", dy=[6, 6]), True),
            (dict(C, check="wall", min=1.8), True), (dict(C, check="wall", min=2.5), False),
            (dict(C, check="wall", nominal=[1.9, 2.1]), True), (dict(C, check="wall", nominal=[3, 4]), False),
            (dict(C, check="wall", min=1.9, within=[[-30, -30, 30], [30, 30, 41]]), True),
            (dict(C, check="wall", min=1, within=[[100, 100, 100], [101, 101, 101]]), False),      # no sample point there: never a pass
            (dict(check="symmetric", a="ear_L", b="ear_R", plane="y"), True), (dict(check="symmetric", a="ear_L", b="skew", plane="y"), False),
            (dict(check="symmetric", a="cup", plane="x"), True), (dict(check="symmetric", a="ear_L", plane="x"), False),
            (dict(check="symmetric", a="ear_*", swap=["_L", "_R"], plane="y"), True), (dict(check="symmetric", a="ear_*", swap=["_R", "_L"], plane="y"), True),
            (dict(check="symmetric", a="*", swap=["ear_R", "skew"], plane="y"), False), (dict(check="symmetric", a="ear_*", swap=["_L", "_X"], plane="y"), False),
            (dict(C, check="com", x=[-0.1, 0.1], z=[16.5, 16.8]), True), (dict(C, check="com", z=[20, None]), False),
            (dict(C, check="probe", axis="z", at=[0, 0], hit=[0, 0]), True), (dict(C, check="probe", axis="z", at=[0, 0], **{"from": "+"}, hit=[2, 2]), True),
            (dict(C, check="probe", axis="z", at=[0, 0], **{"from": "+"}, hit=[0, 0]), False),
            (dict(C, check="probe", axis="z", at=[100, 100], miss=True), True), (dict(C, check="probe", axis="z", at=[0, 0], miss=True), False),
            (dict(check="connected", part="ear_L", to="cup"), True), (dict(check="connected", part="ear_R", to="cup"), False),
            (dict(check="connected", part="ear_*"), False), (dict(check="connected", part="panel_*", max_gap=2), True),
            (dict(check="connected", part="panel_*"), False), (dict(check="connected", part="hoop", to="cup"), False),
            (dict(check="distance", a="panel_*", b="panel_*", near=5, min=1.4, max=2.0), True),
            (dict(check="distance", a="panel_*", b="panel_*", near=5, min=1.6), False), (dict(check="distance", a="panel_*", b="panel_*", near=1, max=2), False),
        ])


if __name__ == "__main__":
    unittest.main()
