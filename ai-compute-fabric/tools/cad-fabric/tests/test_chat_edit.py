"""Edit-by-sentence core: typed operations only, every one validated against the design, preview writes nothing, commit makes the next revision."""
import copy, json, os, shutil, tempfile, unittest

from cadfabric import web_arch
from cadfabric.arch import chat_edit as C, nl_planner as N

try:
    from cadfabric.arch import arch_checks  # noqa: F401
    HAVE_GATES = True
except ImportError:
    HAVE_GATES = False

_SPEC = None


def spec():
    global _SPEC
    if _SPEC is None:
        _SPEC = N.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "h", "width_mm": 10000, "depth_mm": 26000, "floors": 4}, project_id="T")
    return copy.deepcopy(_SPEC)


def P(*ops):
    return {"operations": list(ops)}


class Validate(unittest.TestCase):
    def setUp(self):
        self.s = spec()
        self.fx = next(f for f in self.s["fixtures"] if f["storey_id"] == "F1" and "DINING-TABLE" in f["sku"])
        self.op = next(o for o in self.s["openings"] if o["kind"] == "door")

    def errs(self, *ops):
        return [e["error"] for e in C.validate_patch(self.s, P(*ops))]

    def test_good_operations_have_no_errors(self):
        self.assertEqual(self.errs({"op": "move_element", "target_id": self.fx["id"], "dx_mm": 100},
                                   {"op": "swap_sku", "target_id": self.fx["id"], "new_sku": "FURN-TEA-LOWTABLE-6SEAT"}, {"op": "remove_element", "target_id": self.fx["id"]},
                                   {"op": "set_storey_height", "storey_id": "F1", "height_mm": 3600},
                                   {"op": "provide_lift"}, {"op": "provide_reception"}), [])

    def test_using_an_element_after_an_earlier_op_removed_it_is_an_error(self):
        self.assertTrue(self.errs({"op": "remove_element", "target_id": self.fx["id"]}, {"op": "move_element", "target_id": self.fx["id"], "dx_mm": 100}))

    def test_each_kind_of_mistake_is_named(self):
        e = self.errs({"op": "fly"}, {"op": "remove_element", "target_id": "NOPE"}, {"op": "remove_element", "target_id": "W-F1-FRONT"},
                      {"op": "add_fixture", "storey_id": "F9", "sku": "FURN-SOFA-LIVING-SET", "pos_mm": [1000, 1000]},
                      {"op": "add_fixture", "storey_id": "F1", "sku": "NOT-A-SKU", "pos_mm": [1000, 1000]},
                      {"op": "add_fixture", "storey_id": "F1", "sku": "FURN-SOFA-LIVING-SET", "pos_mm": [99999, 99999]},
                      {"op": "move_element", "target_id": self.op["id"], "offset_mm": 99999},
                      {"op": "set_storey_height", "storey_id": "F1", "height_mm": 50},
                      {"op": "swap_sku", "target_id": self.fx["id"], "new_sku": "NOT-A-SKU"})
        self.assertEqual(len(e), 9, e)
        # the zone is a label computed from the position, never a limit: a point in no room is accepted and gets the nearest room as its label
        add0 = P({"op": "add_fixture", "storey_id": "F1", "sku": "FURN-SOFA-LIVING-SET", "pos_mm": [0, 0]})
        self.assertEqual(C.validate_patch(self.s, add0), [])
        far = P({"op": "move_element", "target_id": self.fx["id"], "pos_mm": [-50000, 100]})
        self.assertEqual([x["error"] for x in C.validate_patch(self.s, far) if "quá xa" in x["error"] or "ra ngoài phòng" in x["error"]], [])
        self.assertTrue(any("không có trong danh sách" in x for x in e) and any("không tìm thấy" in x for x in e) and any("không xóa tường" in x for x in e))
        self.assertTrue(any("quá xa" in x for x in e) and any("vượt khỏi tường" in x for x in e) and any("chiều cao tầng" in x for x in e))

    def test_empty_patch_is_an_error_not_a_pass(self):
        self.assertTrue(C.validate_patch(self.s, {"operations": []}))
        self.assertTrue(C.validate_patch(self.s, {}))

    def test_model_cannot_smuggle_unlisted_ops(self):
        for bad in ({"op": "delete_everything"}, {"op": "update_element", "target_id": "NOPE", "fields": {"a": 1}}, {"op": "update_element", "target_id": self.fx["id"], "fields": {}}):
            self.assertTrue(C.validate_patch(self.s, P(bad)), bad)


class Apply(unittest.TestCase):
    def test_add_move_remove_land_where_said_and_keep_guid_and_space(self):
        s = spec()
        fx = next(f for f in s["fixtures"] if f["storey_id"] == "F1" and "DINING-TABLE" in f["sku"])
        sp = next(x for x in s["spaces"] if x["id"] == "SP-F1-FRONT")
        x, y = sp["rect_mm"][0] + 500, sp["rect_mm"][1] + 1500
        from cadfabric.arch.spec_schema import apply_spec_patch
        out = apply_spec_patch(s, P({"op": "add_fixture", "storey_id": "F1", "sku": "FURN-SOFA-LIVING-SET", "pos_mm": [x, y], "rot_deg": 90},
                                    {"op": "move_element", "target_id": fx["id"], "dx_mm": 250, "dy_mm": -100},
                                    {"op": "remove_element", "target_id": next(f for f in s["fixtures"] if "PANTRY" in f["sku"])["id"]}))
        new = [f for f in out["fixtures"] if "-ADD-" in f["id"]][0]
        self.assertEqual((new["pos_mm"][:2], new["rot_deg"], new["space_id"], len(new["ifc_guid"])), ([int(x), int(y)], 90, "SP-F1-FRONT", 22))
        mv = next(f for f in out["fixtures"] if f["id"] == fx["id"])
        self.assertEqual(mv["pos_mm"][:2], [fx["pos_mm"][0] + 250, fx["pos_mm"][1] - 100])
        self.assertFalse([f for f in out["fixtures"] if "PANTRY" in f["sku"]])
        self.assertEqual(len(s["fixtures"]), len(spec()["fixtures"]))          # the original spec object is not touched

    def test_move_door_and_describe(self):
        s = spec()
        op = next(o for o in s["openings"] if o["kind"] == "door" and o["offset_mm"] > 600)
        patch = P({"op": "move_element", "target_id": op["id"], "offset_mm": op["offset_mm"] - 300})
        self.assertEqual(C.validate_patch(s, patch), [])
        self.assertIn("Dời cửa " + op["id"], C.describe_patch(s, patch)[0])
        from cadfabric.arch.spec_schema import apply_spec_patch
        self.assertEqual(next(o for o in apply_spec_patch(s, patch)["openings"] if o["id"] == op["id"])["offset_mm"], op["offset_mm"] - 300)


@unittest.skipUnless(HAVE_GATES, "needs shapely for the gates")
class Preview(unittest.TestCase):
    def test_writes_nothing_and_reports_gates(self):
        s = spec()
        before = json.dumps(s, sort_keys=True)
        r = C.preview(s, P({"op": "provide_reception"}))
        self.assertEqual(json.dumps(s, sort_keys=True), before)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["gates"]["status"], "da_kiem")
        self.assertIn("reception_provision", r["provisions"])

    def test_a_lift_that_does_not_fit_blocks_the_patch(self):
        s = N.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "h", "width_mm": 8000, "depth_mm": 26000, "floors": 4}, project_id="T")
        r = C.preview(s, P({"op": "provide_lift"}))
        self.assertFalse(r["ok"])
        self.assertTrue(any("không có chỗ" in e["error"] for e in r["errors"]))

    def test_validation_errors_stop_before_any_gate_run(self):
        r = C.preview(spec(), P({"op": "remove_element", "target_id": "NOPE"}))
        self.assertFalse(r["ok"])
        self.assertNotIn("gates", r)


class Commit(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "revisions", "rev1"))
        json.dump(spec(), open(os.path.join(self.d, "revisions", "rev1", "design_spec.json"), "w"), ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_next_rev_and_commit(self):
        self.assertEqual(C.next_rev(self.d), "rev2")
        fx = next(f for f in spec()["fixtures"] if "DINING-TABLE" in f["sku"])
        r = C.commit(self.d, "rev1", P({"op": "move_element", "target_id": fx["id"], "dx_mm": 200}), build=False)
        self.assertEqual((r["rev"], r["from"]), ("rev2", "rev1"))
        new = json.load(open(os.path.join(self.d, "revisions", "rev2", "design_spec.json")))
        self.assertEqual(next(f for f in new["fixtures"] if f["id"] == fx["id"])["pos_mm"][0], fx["pos_mm"][0] + 200)
        old = json.load(open(os.path.join(self.d, "revisions", "rev1", "design_spec.json")))
        self.assertEqual(next(f for f in old["fixtures"] if f["id"] == fx["id"])["pos_mm"][0], fx["pos_mm"][0])     # rev1 untouched
        self.assertEqual(C.next_rev(self.d), "rev3")

    def test_commit_revalidates_and_refuses(self):
        with self.assertRaises(ValueError):
            C.commit(self.d, "rev1", P({"op": "remove_element", "target_id": "NOPE"}), build=False)
        self.assertFalse(os.path.isdir(os.path.join(self.d, "revisions", "rev2")))

    def test_locked_element_blocks_commit(self):
        from cadfabric.arch import flow_locks
        fx = next(f for f in spec()["fixtures"] if "DINING-TABLE" in f["sku"])
        flow_locks.set_lock(self.d, fx["id"], "KTS A", "đã chốt")
        r = C.preview(spec(), P({"op": "remove_element", "target_id": fx["id"]}), self.d)
        self.assertFalse(r["ok"])
        self.assertTrue(r["locked"])
        with self.assertRaises(ValueError):
            C.commit(self.d, "rev1", P({"op": "remove_element", "target_id": fx["id"]}), build=False)


class Web(unittest.TestCase):
    class S:
        local = True
        cfg = {}
        llm = None

    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "revisions", "rev1"))
        json.dump(spec(), open(os.path.join(self.d, "revisions", "rev1", "design_spec.json"), "w"), ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_propose_with_direct_patch_needs_no_model_and_apply_makes_rev2(self):
        fx = next(f for f in spec()["fixtures"] if "DINING-TABLE" in f["sku"])
        patch = P({"op": "move_element", "target_id": fx["id"], "dx_mm": 200})
        code, r = web_arch.edit_propose(self.S, self.d, {"patch": patch})
        self.assertEqual((code, r["rev"], r["patch"]), (200, "rev1", patch))
        self.assertTrue(r["preview"]["changes"])
        code, a = web_arch.edit_apply(self.S, self.d, {"rev": "rev1", "patch": patch, "build": False, "by": "A"})
        self.assertEqual((code, a["rev"]), (200, "rev2"))

    def test_model_request_uses_configured_worker_model_and_effort(self):
        from unittest import mock
        fx = next(f for f in spec()["fixtures"] if "DINING-TABLE" in f["sku"])
        seen = {}

        def fake(cfg, mode, llm, system, user, **kw):
            seen.update(mode=mode, **{k: kw.get(k) for k in ("submodel", "effort")})
            return json.dumps({"operations": [{"op": "move_element", "target_id": fx["id"], "dx_mm": 100}]}), {"usd": 0.001}
        s = self.S()
        s.cfg = {"worker": "claude", "worker_model": "haiku", "worker_effort": "low"}
        with mock.patch("cadfabric.advisors.chat_model", fake):
            code, r = web_arch.edit_propose(s, self.d, {"request": "dời bàn sang phải 10 cm"})
        self.assertEqual(code, 200, r)
        self.assertEqual((seen["mode"], seen["submodel"], seen["effort"]), ("claude", "haiku", "low"))
        self.assertEqual(r["patch"]["operations"][0]["target_id"], fx["id"])

    def test_apply_records_who_and_why_in_the_revision_log(self):
        fx = next(f for f in spec()["fixtures"] if "DINING-TABLE" in f["sku"])
        patch = P({"op": "move_element", "target_id": fx["id"], "dx_mm": 200})
        self.assertEqual(web_arch.edit_apply(self.S, self.d, {"rev": "rev1", "patch": patch, "build": False})[0], 400)       # no name -> refused
        self.assertFalse(os.path.isdir(os.path.join(self.d, "revisions", "rev2")))
        code, r = web_arch.edit_apply(self.S, self.d, {"rev": "rev1", "patch": patch, "build": False, "by": "Nguyễn A", "request": "dời bàn sang phải 20 cm"})
        self.assertEqual(code, 200, r)
        log = json.load(open(os.path.join(self.d, "revisions", "rev2", "revision_log.json")))
        self.assertEqual((log["requested_by"], log["reason"], log["reason_recorded"]), ("Nguyễn A", "dời bàn sang phải 20 cm", True))

    def test_bad_requests(self):
        self.assertEqual(web_arch.edit_propose(self.S, self.d, {})[0], 400)
        self.assertEqual(web_arch.edit_propose(self.S, self.d, {"request": "x" * 1300})[0], 400)
        self.assertEqual(web_arch.edit_propose(self.S, self.d, {"patch": P({"op": "remove_element", "target_id": "NOPE"})})[1]["preview"]["ok"], False)
        self.assertEqual(web_arch.edit_apply(self.S, self.d, {"rev": "../x", "patch": P({"op": "provide_lift"}), "by": "A"})[0], 400)
        self.assertEqual(web_arch.edit_apply(self.S, self.d, {"rev": "rev1", "patch": P({"op": "remove_element", "target_id": "NOPE"}), "build": False, "by": "A"})[0], 400)
        s = self.S()
        s.local = False
        self.assertEqual(web_arch.edit_propose(s, self.d, {"patch": P({"op": "provide_lift"})})[0], 403)
        self.assertEqual(web_arch.edit_apply(s, self.d, {"rev": "rev1", "patch": P({"op": "provide_lift"}), "by": "A"})[0], 403)


class Guards(unittest.TestCase):
    def setUp(self):
        self.s = spec()
        self.stair_win = next(o for o in self.s["openings"] if "STAIR" in o["id"])
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "revisions", "rev1"))
        json.dump(self.s, open(os.path.join(self.d, "revisions", "rev1", "design_spec.json"), "w"), ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_stair_window_move_warns_and_commit_needs_ack(self):
        patch = P({"op": "move_element", "target_id": self.stair_win["id"], "offset_mm": self.stair_win["offset_mm"] - 100})
        w = C.warnings_for(self.s, patch)
        self.assertEqual(len(w), 1)
        self.assertIn("KHÔNG làm dời", w[0]["text"])
        with self.assertRaises(ValueError):
            C.commit(self.d, "rev1", patch, build=False)
        self.assertFalse(os.path.isdir(os.path.join(self.d, "revisions", "rev2")))
        self.assertEqual(C.commit(self.d, "rev1", patch, build=False, ack_warnings=True)["rev"], "rev2")

    def test_ordinary_edit_has_no_warning(self):
        fx = next(f for f in self.s["fixtures"] if "DINING-TABLE" in f["sku"])
        self.assertEqual(C.warnings_for(self.s, P({"op": "move_element", "target_id": fx["id"], "dx_mm": 50})), [])

    def test_many_elements_at_once_warns(self):
        ids = [f["id"] for f in self.s["fixtures"] if "DINING-TABLE" in f["sku"]][:4]
        self.assertEqual(len(C.warnings_for(self.s, P(*[{"op": "remove_element", "target_id": i} for i in ids]))), 1)
        self.assertEqual(C.warnings_for(self.s, P(*[{"op": "remove_element", "target_id": i} for i in ids[:3]])), [])

    def test_web_apply_requires_ack_flag_to_be_exactly_true(self):
        patch = P({"op": "move_element", "target_id": self.stair_win["id"], "offset_mm": self.stair_win["offset_mm"] - 100})
        S = Web.S
        self.assertEqual(web_arch.edit_apply(S, self.d, {"rev": "rev1", "patch": patch, "build": False, "by": "A"})[0], 400)
        self.assertEqual(web_arch.edit_apply(S, self.d, {"rev": "rev1", "patch": patch, "build": False, "ack_warnings": "yes", "by": "A"})[0], 400)
        r = web_arch.edit_apply(S, self.d, {"rev": "rev1", "patch": patch, "build": False, "ack_warnings": True, "by": "A"})
        self.assertEqual(r[0], 200, r)

    def test_ambiguous_request_returns_the_question_and_writes_nothing(self):
        from unittest import mock

        def fake(cfg, mode, llm, system, user, **kw):
            return json.dumps({"operations": [], "clarify": "Ý bạn là tăng thêm 1,5 m hay đặt chiều cao còn 1,5 m?"}), {}
        s = Web.S()
        with mock.patch("cadfabric.advisors.chat_model", fake):
            code, r = web_arch.edit_propose(s, self.d, {"request": "Nâng tầng 1 lên 1,5 m"})
        self.assertEqual(code, 200)
        self.assertIn("1,5 m", r["clarify"])
        self.assertNotIn("preview", r)
        self.assertFalse(os.path.isdir(os.path.join(self.d, "revisions", "rev2")))


class GatesWithoutShapelyHere(unittest.TestCase):
    """A machine with only the mechanical install has no shapely in the app process: the gates must still be judged, in the architecture environment."""

    def test_gates_run_in_the_sandbox_when_shapely_is_not_importable(self):
        from unittest import mock
        seen = {}

        def fake_sandbox(code, payload, backend="auto", timeout=600):
            seen["code"], seen["has_spec"] = code, "spec" in payload
            return {"results": [{"gate": "G1", "ok": True, "issues": []}, {"gate": "G2", "ok": False, "issues": ["x"]}]}
        with mock.patch("importlib.util.find_spec", lambda name, *a, **k: None if name == "shapely" else object()), \
                mock.patch("cadfabric.arch.engine._run_in_sandbox", fake_sandbox):
            m = C._gate_map(spec())
        self.assertEqual(m, {"G1": {"ok": True, "issues": []}, "G2": {"ok": False, "issues": ["x"]}})
        self.assertIn("run_all_arch_checks", seen["code"])
        self.assertTrue(seen["has_spec"])

    @unittest.skipUnless(HAVE_GATES, "needs shapely in-process")
    def test_with_shapely_nothing_leaves_the_process(self):
        from unittest import mock
        with mock.patch("cadfabric.arch.engine._run_in_sandbox", side_effect=AssertionError("must not use the sandbox")):
            self.assertTrue(C._gate_map(spec()))


if __name__ == "__main__":
    unittest.main()


class TestQuickPreview(unittest.TestCase):
    def test_quick_preview_skips_the_gates_but_still_validates(self):
        from tests.test_furnish import make_spec
        spec = make_spec()
        ok = {"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [2000, 3800], "rot_deg": 180}]}
        q = C.preview(spec, ok, quick=True)
        self.assertTrue(q["ok"])
        self.assertEqual(q["gates"]["status"], "chua_kiem")
        self.assertEqual(q["new_failures"], [])
        bad = {"operations": [{"op": "add_fixture", "sku": "NOT-A-SKU", "storey_id": "F1", "pos_mm": [2000, 3800]}]}
        self.assertFalse(C.preview(spec, bad, quick=True)["ok"])
