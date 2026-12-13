"""Change basket (one revision per meeting), sequential validation, compare two revisions, go back to an older one, the 3D file route."""
import copy
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch import change_set as C, chat_edit, engine, furnish
from tests.test_furnish import make_spec


def make_project(*specs):
    td = tempfile.mkdtemp()
    for i, sp in enumerate(specs or (make_spec(),), 1):
        os.makedirs(os.path.join(td, "revisions", "rev%d" % i))
        json.dump(sp, open(os.path.join(td, "revisions", "rev%d" % i, "design_spec.json"), "w"))
    return td


def add_tv(spec, x=2000, y=3800):
    return {"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [x, y], "rot_deg": 180}]}


class TestSequentialValidation(unittest.TestCase):
    def test_an_op_can_use_what_an_earlier_op_of_the_same_patch_made(self):
        spec = make_spec()
        patch = {"operations": add_tv(spec)["operations"] + [{"op": "move_element", "target_id": "FX-F1-ADD-1", "dx_mm": 100, "dy_mm": 0}]}
        self.assertEqual(chat_edit.validate_patch(spec, patch), [])
        self.assertIn("Dời FX-F1-ADD-1", chat_edit.describe_patch(spec, patch)[1])
        late = {"operations": [{"op": "move_element", "target_id": "FX-F1-ADD-1", "dx_mm": 100, "dy_mm": 0}] + add_tv(spec)["operations"]}
        self.assertTrue(chat_edit.validate_patch(spec, late))             # order matters: the item does not exist yet

    def test_two_moves_of_one_item_are_judged_from_where_the_first_left_it(self):
        spec = make_spec()
        spec["fixtures"].append({"id": "FX-WARD", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-WARDROBE-SWING-1600", "pos_mm": [3300, 2000, 0], "rot_deg": 90})
        step = {"op": "move_element", "target_id": "FX-BED", "dx_mm": 500, "dy_mm": 0}
        self.assertEqual(chat_edit.validate_patch(spec, {"operations": [step]}), [])
        soft = []
        self.assertEqual(chat_edit.validate_patch(spec, {"operations": [step, step, step]}, soft), [])
        self.assertTrue(any("đè lên" in m for m in soft), soft)    # 3 x 500 reaches the wardrobe only if the steps add up (noted, not refused)
        soft = []
        chat_edit.validate_patch(spec, {"operations": [step]}, soft)
        self.assertEqual(soft, [])


class TestBasket(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))

    def test_items_are_checked_against_the_design_the_basket_will_make(self):
        C.add(self.pd, "rev1", furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "Giường king", "Lan", 4500000)
        tv = furnish.propose_add(C.working_spec(self.pd, "rev1"), "SP-BED", "FURN-TV-55", self.pd)["patch"]
        with mock.patch.object(chat_edit, "preview", return_value={"ok": True, "new_failures": [], "errors": []}):
            C.add(self.pd, "rev1", tv, "Thêm tivi", "Lan", 11000000)
        self.assertEqual([x["label"] for x in C.load(self.pd)["items"]], ["Giường king", "Thêm tivi"])
        spot = tv["operations"][0]["pos_mm"]
        again = {"operations": [{"op": "add_fixture", "sku": "FURN-TV-65", "storey_id": "F1", "pos_mm": spot, "rot_deg": tv["operations"][0]["rot_deg"]}]}
        soft = []
        self.assertEqual(chat_edit.validate_patch(C.working_spec(self.pd, "rev1"), again, soft), [])   # judged against the basket's design; overlap is only noted
        self.assertTrue(any("đè lên" in m for m in soft), soft)

    def test_removing_an_item_that_a_later_one_needs_is_refused_and_an_independent_one_is_removable(self):
        C.add(self.pd, "rev1", add_tv(None), "Thêm tivi", "Lan")
        C.add(self.pd, "rev1", {"operations": [{"op": "move_element", "target_id": "FX-F1-ADD-1", "dx_mm": 100, "dy_mm": 0}]}, "Dời tivi", "Lan")
        C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), "Màu", "Lan")
        d = C.load(self.pd)
        with self.assertRaises(ValueError) as cm:
            C.remove_item(self.pd, d["items"][0]["id"])
        self.assertIn("cần mục vừa bỏ", str(cm.exception))
        self.assertEqual(len(C.remove_item(self.pd, d["items"][2]["id"])["items"]), 2)
        C.remove_item(self.pd, d["items"][1]["id"])
        self.assertEqual(len(C.remove_item(self.pd, d["items"][0]["id"])["items"]), 0)
        self.assertEqual(C.load(self.pd)["base_rev"], "")

    def test_basket_belongs_to_one_base_and_only_the_latest_revision_can_be_edited(self):
        shutil.rmtree(self.pd)
        self.pd = make_project(make_spec(), make_spec())
        with self.assertRaises(ValueError):
            C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), "x", "Lan")      # rev2 is the latest
        C.add(self.pd, "rev2", furnish.palette_patch("wall_hex", "#D9D9D6"), "x", "Lan")
        with self.assertRaises(ValueError):
            C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D7"), "y", "Lan")

    def test_guest_proposals_cannot_become_a_revision_until_the_architect_accepts_them(self):
        sw = furnish.swap_patch("FX-BED", "FURN-BED-KING-2000")
        C.add(self.pd, "rev1", sw, "Giường king", "Khách An", 4500000, guest=True)
        d = C.load(self.pd)
        self.assertTrue(d["items"][0]["guest"])
        self.assertEqual(len(C.pending_guest(d)), 1)
        with self.assertRaises(ValueError) as cm:
            C.commit(self.pd, "Đợt 1", "KTS Lan", build=False)
        self.assertIn("chưa được kiến trúc sư", str(cm.exception))
        self.assertEqual(C.approve(self.pd, None, "KTS Lan")["approved"], 1)
        item = C.load(self.pd)["items"][0]
        self.assertNotIn("guest", item)
        self.assertEqual(item["approved_by"], "KTS Lan")
        with mock.patch.object(chat_edit, "commit", return_value={"rev": "rev2"}):
            self.assertEqual(C.commit(self.pd, "Đợt 1", "KTS Lan", build=False)["rev"], "rev2")

    def test_the_basket_listing_tells_which_items_are_guest_proposals(self):
        C.add(self.pd, "rev1", furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "Giường king", "Khách An", 0, guest=True)
        with mock.patch.object(web_arch, "role_of", return_value="staff"), mock.patch.object(web_arch, "_any_editor_role", return_value=None), \
                mock.patch.object(web_arch, "_pd_or_err", return_value=(self.pd, None)):
            code, out = web_arch.basket_state(mock.Mock(), "", {})
        self.assertEqual((code, out["items"][0]["guest"]), (200, True))

    def test_an_item_dropped_outside_the_lot_is_accepted_while_editing_but_stops_the_save(self):
        out = {"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [-1400, 3000], "rot_deg": 0}]}
        soft = []
        self.assertEqual(chat_edit.validate_patch(make_spec(), out, soft), [])           # free while editing
        self.assertTrue(any("ngoài lô đất" in m for m in soft), soft)
        C.add(self.pd, "rev1", out, "Tivi ngoài lô", "Lan")
        stop = C.blockers(self.pd)
        self.assertEqual([b["kind"] for b in stop], ["outside_lot"])
        self.assertEqual(C.preview(self.pd)["blockers"], stop)
        with self.assertRaises(ValueError) as cm:
            C.commit(self.pd, "Đợt", "KTS Lan", build=False)
        self.assertIn("kéo vào trong lô đất hoặc xoá", str(cm.exception))
        C.remove_item(self.pd, C.load(self.pd)["items"][0]["id"])                        # removing it clears the blocker
        self.assertEqual(C.blockers(self.pd), [])

    def test_a_typo_sized_position_is_still_refused_at_once(self):
        far = {"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [-99999, 3000], "rot_deg": 0}]}
        self.assertTrue(chat_edit.validate_patch(make_spec(), far))

    def test_approving_only_some_ids_leaves_the_others_pending(self):
        C.add(self.pd, "rev1", furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "Giường king", "Khách An", 0, guest=True)
        C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#E8E4DA"), "Màu tường", "Khách An", 0, guest=True)
        C.approve(self.pd, {"c1"}, "KTS")
        self.assertEqual([x["id"] for x in C.pending_guest(C.load(self.pd))], ["c2"])

    def test_only_staff_may_approve_through_the_route(self):
        C.add(self.pd, "rev1", furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "Giường king", "Khách An", 0, guest=True)
        guest = mock.Mock(local=False)
        with mock.patch.object(web_arch, "role_of", return_value="guest"), mock.patch.object(web_arch, "_any_editor_role", return_value=None), \
                mock.patch.object(web_arch, "_pd_or_err", return_value=(self.pd, None)):
            self.assertEqual(web_arch.basket_approve(guest, "", {"by": "x"})[0], 403)
        self.assertEqual(len(C.pending_guest(C.load(self.pd))), 1)

    def test_commit_makes_one_revision_with_title_names_and_reasons_and_empties_the_basket(self):
        C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), "Màu tường", "Lan")
        C.add(self.pd, "rev1", furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "Giường king", "Lan")
        seen = {}

        def fake_commit(pd, from_rev, patch, **kw):
            seen.update(from_rev=from_rev, patch=patch, **kw)
            return {"rev": "rev2", "from": from_rev}
        with mock.patch.object(chat_edit, "commit", fake_commit):
            for bad in (dict(title="", by="Lan"), dict(title="Họp", by="")):
                with self.assertRaises(ValueError):
                    C.commit(self.pd, **bad)
            self.assertEqual(len(C.load(self.pd)["items"]), 2)                     # refused commits keep the basket
            res = C.commit(self.pd, "Họp chủ nhà 14/12", "Lan", "muốn sang hơn")
        self.assertEqual(res["items"], 2)
        self.assertEqual([o["op"] for o in seen["patch"]["operations"]], ["set_palette", "swap_sku"])
        self.assertIn("Họp chủ nhà 14/12", seen["request"])
        self.assertIn("Màu tường; Giường king", seen["request"])
        self.assertEqual(seen["by"], "Lan")
        self.assertEqual(C.load(self.pd)["items"], [])

    def test_commit_refuses_a_basket_based_on_an_older_revision(self):
        C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), "Màu", "Lan")
        os.makedirs(os.path.join(self.pd, "revisions", "rev2"))
        json.dump(make_spec(), open(os.path.join(self.pd, "revisions", "rev2", "design_spec.json"), "w"))
        with mock.patch.object(chat_edit, "commit") as m:
            with self.assertRaises(ValueError):
                C.commit(self.pd, "Họp", "Lan")
        m.assert_not_called()

    def test_a_failed_commit_keeps_the_basket(self):
        C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), "Màu", "Lan")
        with mock.patch.object(chat_edit, "commit", side_effect=ValueError("khóa")):
            with self.assertRaises(ValueError):
                C.commit(self.pd, "Họp", "Lan")
        self.assertEqual(len(C.load(self.pd)["items"]), 1)

    def test_preview_sums_prices_flags_stale_and_reports_items_that_no_longer_apply(self):
        C.add(self.pd, "rev1", furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "Giường", "Lan", 4500000)
        C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), "Màu", "Lan", 0)
        with mock.patch.object(chat_edit, "preview", return_value={"ok": True, "new_failures": [], "errors": [], "changes": ["a", "b"]}):
            pv = C.preview(self.pd)
        self.assertTrue(pv["ok"])
        self.assertEqual((pv["price_delta_vnd"], pv["items"], pv["stale"]), (4500000, 2, False))
        os.makedirs(os.path.join(self.pd, "revisions", "rev2"))
        json.dump(make_spec(), open(os.path.join(self.pd, "revisions", "rev2", "design_spec.json"), "w"))
        with mock.patch.object(chat_edit, "preview", return_value={"ok": True, "new_failures": [], "errors": [], "changes": []}):
            self.assertFalse(C.preview(self.pd)["ok"])                             # based on an old revision
        d = C.load(self.pd)
        d["items"][0]["patch"] = furnish.swap_patch("FX-GONE", "FURN-BED-KING-2000")
        C._save(self.pd, d)
        pv = C.preview(self.pd)
        self.assertEqual(pv["conflicts"][0]["item"], 1)


class TestCompareAndRevert(unittest.TestCase):
    def setUp(self):
        a = make_spec()
        a["palette"] = {"wall_hex": "#F5EEDF"}
        b = copy.deepcopy(a)
        b["palette"]["wall_hex"] = "#D9D9D6"
        b["fixtures"][0]["sku"] = "FURN-BED-KING-2000"
        b["fixtures"][0]["pos_mm"] = [1200, 2000, 0]
        b["fixtures"] = [f for f in b["fixtures"] if f["id"] != "FX-WC-T"]
        b["fixtures"].append({"id": "FX-NEW", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-TV-55", "pos_mm": [2000, 3800, 900], "rot_deg": 180})
        b["storeys"][0]["height_mm"] = 3600
        self.pd = make_project(a, b)
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))

    def test_compare_lists_added_removed_changed_palette_and_height(self):
        d = C.compare(self.pd, "rev1", "rev2")
        self.assertEqual(d["counts"], {"added": 1, "removed": 1, "changed": 3})
        text = "\n".join(l["text"] for l in d["lines"])
        for needle in ("Thêm FX-NEW", "Bỏ FX-WC-T", "Sửa FX-BED", "Giường king", "Màu tường ngoài: #F5EEDF → #D9D9D6", "cao 3300 → 3600"):
            self.assertIn(needle, text)
        self.assertEqual(C.compare(self.pd, "rev1", "rev1")["lines"], [])

    def test_compare_reads_gates_and_cost_and_the_revision_log_when_present(self):
        for rev, passed, cost in (("rev1", 14, 100), ("rev2", 13, 150)):
            os.makedirs(os.path.join(self.pd, "revisions", rev, "build"), exist_ok=True)
            os.makedirs(os.path.join(self.pd, "revisions", rev, "cost"), exist_ok=True)
            json.dump({"passed": passed, "total": 14, "results": [{"gate": "A1", "ok": True}, {"gate": "A2", "ok": passed == 14}]}, open(os.path.join(self.pd, "revisions", rev, "build", "check_report.json"), "w"))
            json.dump({"mode_2_detailed_boq_summary": {"known_combined_subtotal_vnd": cost}}, open(os.path.join(self.pd, "revisions", rev, "cost", "estimate.json"), "w"))
        json.dump({"from_rev": "rev1", "requested_by": "Lan", "reason": "Họp", "ts": "t"}, open(os.path.join(self.pd, "revisions", "rev2", "revision_log.json"), "w"))
        d = C.compare(self.pd, "rev1", "rev2")
        self.assertEqual((d["gates"]["a"], d["gates"]["b"], d["gates"]["now_failing"]), ("14/14", "13/14", ["A2"]))
        r2 = json.load(open(os.path.join(self.pd, "revisions", "rev2", "build", "check_report.json")))
        r2["results"].append({"gate": "X9_new", "ok": False})                       # a gate the older build never ran
        json.dump(r2, open(os.path.join(self.pd, "revisions", "rev2", "build", "check_report.json"), "w"))
        g = C.compare(self.pd, "rev1", "rev2")["gates"]
        self.assertEqual((g["now_failing"], g["new_checks_failing"]), (["A2"], ["X9_new"]))
        self.assertEqual(d["cost"]["delta"], 50)
        self.assertEqual(d["log"]["by"], "Lan")

    def test_revert_makes_the_next_revision_from_the_old_one_and_never_touches_history(self):
        called = {}

        def fake_restore(pd, from_rev, to_rev, target, meta, **kw):
            called.update(from_rev=from_rev, to_rev=to_rev, target=target, meta=meta)
            return {"diff_file": "d.json"}
        with mock.patch.object(engine, "restore_revision", fake_restore):
            res = C.revert(self.pd, "rev1", "Lan", "chủ nhà đổi ý", build=False)
        self.assertEqual((res["rev"], res["restored"]), ("rev3", "rev1"))
        self.assertEqual((called["from_rev"], called["to_rev"], called["target"]), ("rev2", "rev3", "rev1"))
        self.assertEqual(called["meta"]["requested_by"], "Lan")
        self.assertIn("rev1", called["meta"]["reason"])
        for bad in (("rev2", "Lan"), ("rev9", "Lan"), ("rev1", "")):
            with self.assertRaises(ValueError):
                with mock.patch.object(engine, "restore_revision", fake_restore):
                    C.revert(self.pd, bad[0], bad[1], build=False)

    def test_revert_is_refused_when_it_would_change_a_locked_element(self):
        os.makedirs(os.path.join(self.pd, "inputs"))
        json.dump({"locks": {"FX-BED": {"by": "KS"}}}, open(os.path.join(self.pd, "inputs", "locks.json"), "w"))
        with self.assertRaises(ValueError) as cm:
            C.revert(self.pd, "rev1", "Lan", build=False)
        self.assertIn("FX-BED", str(cm.exception))

    def test_engine_restore_writes_the_old_design_a_log_and_a_diff(self):
        with mock.patch.object(engine, "_run_in_sandbox", return_value={"delta_vnd": 0}):
            engine.restore_revision(self.pd, "rev2", "rev3", "rev1", {"requested_by": "Lan", "reason": "đổi ý", "source": "other"})
        got = json.load(open(os.path.join(self.pd, "revisions", "rev3", "design_spec.json")))
        want = json.load(open(os.path.join(self.pd, "revisions", "rev1", "design_spec.json")))
        view = lambda sp: ({f["id"]: (f["sku"], f["pos_mm"]) for f in sp["fixtures"]}, sp["palette"], sp["storeys"][0]["height_mm"])
        self.assertEqual(view(got), view(want))                          # same design (loading adds derived fields such as guids)
        self.assertNotEqual(view(got), view(json.load(open(os.path.join(self.pd, "revisions", "rev2", "design_spec.json")))))
        log = json.load(open(os.path.join(self.pd, "revisions", "rev3", "revision_log.json")))
        self.assertEqual((log["from_rev"], log["to_rev"], log["requested_by"], log["reason"]), ("rev2", "rev3", "Lan", "đổi ý"))
        self.assertTrue(os.path.isfile(os.path.join(self.pd, "diffs", "rev2_vs_rev3.json")))


class TestTwoPeopleAtOnce(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))

    def test_second_writer_is_told_at_once_while_the_first_is_still_building(self):
        with chat_edit.project_lock(self.pd):
            self.assertTrue(chat_edit.is_busy(self.pd) is False)            # same process re-enters
            import subprocess, sys, textwrap
            code = textwrap.dedent("""
                import sys
                from cadfabric.arch import chat_edit
                sys.exit(7 if chat_edit.is_busy(sys.argv[1]) else 0)""")
            r = subprocess.run([sys.executable, "-c", code, self.pd], env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
            self.assertEqual(r.returncode, 7)                                   # another process sees it busy
        r = subprocess.run([sys.executable, "-c", code, self.pd], env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
        self.assertEqual(r.returncode, 0)                                       # released afterwards

    def test_commit_from_a_revision_that_is_no_longer_the_latest_is_refused(self):
        shutil.rmtree(self.pd)
        self.pd = make_project(make_spec(), make_spec())
        with self.assertRaises(ValueError) as cm:
            chat_edit.commit(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D6"), build=False, by="Lan")
        self.assertIn("không còn là bản mới nhất", str(cm.exception))
        self.assertFalse(os.path.isdir(os.path.join(self.pd, "revisions", "rev3")))

    def test_basket_survives_many_simultaneous_adds(self):
        import threading
        errs = []

        def worker(i):
            try:
                C.add(self.pd, "rev1", furnish.palette_patch("wall_hex", "#D9D9D%d" % i), "m%d" % i, "Lan")
            except Exception as e:  # noqa: BLE001
                errs.append(e)
        ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual((errs, len(C.load(self.pd)["items"])), ([], 8))
        self.assertEqual(len({x["id"] for x in C.load(self.pd)["items"]}), 8)


class TestImpact(unittest.TestCase):
    def test_what_has_to_be_re_issued_follows_the_kind_of_change(self):
        a = make_spec()
        b = copy.deepcopy(a)
        b["palette"] = {"wall_hex": "#D9D9D6"}
        b["fixtures"][0]["pos_mm"] = [1200, 2000, 0]
        pd = make_project(a, b)
        self.addCleanup(lambda: shutil.rmtree(pd, ignore_errors=True))
        d = C.compare(pd, "rev1", "rev2")["impact"]
        self.assertEqual(d["storeys"], ["F1"])
        text = " | ".join(d["needs"])
        for needle in ("F1", "Phối cảnh", "Dự toán"):
            self.assertIn(needle, text)
        self.assertNotIn("cơ điện", text)
        self.assertEqual(C.compare(pd, "rev1", "rev1")["impact"]["needs"], [])


class TestWebRoutes(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        p = mock.patch.object(web_arch, "_arch_project", lambda x: self.pd)
        p.start()
        self.addCleanup(p.stop)
        self.sess = mock.Mock(local=True)

    def test_basket_routes_add_list_remove_clear_and_refuse_remote_sessions(self):
        patch = furnish.palette_patch("wall_hex", "#D9D9D6")
        self.assertEqual(web_arch.basket_add(mock.Mock(local=False), "x", {"rev": "rev1", "patch": patch})[0], 403)
        c, r = web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": patch, "label": "Màu", "by": "Lan"})
        self.assertEqual((c, r["items"]), (200, 1))
        self.assertTrue(r["last"].startswith("c"))                      # the page uses it for "Hoàn tác"
        c, r = web_arch.basket_state(self.sess, "x", {})
        self.assertEqual(r["items"][0]["ops"][0]["op"], "set_palette")
        self.assertEqual(web_arch.basket_add(self.sess, "x", {"rev": "rev1"})[0], 400)
        c, r = web_arch.basket_remove(self.sess, "x", {"id": r["items"][0]["id"]})
        self.assertEqual(r["items"], 0)
        web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": patch, "label": "Màu"})
        self.assertEqual(web_arch.basket_clear(self.sess, "x", {})[1]["items"], 0)

    def test_commit_route_passes_title_by_and_why_and_reports_errors(self):
        web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": furnish.palette_patch("wall_hex", "#D9D9D6"), "label": "Màu"})
        self.assertEqual(web_arch.basket_commit(self.sess, "x", {"title": "", "by": "Lan"})[0], 400)
        with mock.patch.object(chat_edit, "commit", return_value={"rev": "rev2"}) as m:
            c, r = web_arch.basket_commit(self.sess, "x", {"title": "Họp", "by": "Lan", "why": "vì"})
        self.assertEqual((c, r["rev"]), (200, "rev2"))
        self.assertEqual(m.call_args.kwargs["by"], "Lan")

    def test_revisions_compare_and_glb_routes(self):
        c, r = web_arch.revisions_state(self.sess, "x", {})
        self.assertEqual((r["latest"], [v["rev"] for v in r["revisions"]]), ("rev1", ["rev1"]))
        self.assertEqual(web_arch.compare_state(self.sess, "x", {"a": ["rev1"], "b": ["../x"]})[0], 400)
        self.assertEqual(web_arch.compare_state(self.sess, "x", {"a": ["rev1"], "b": ["rev1"]})[0], 200)
        self.assertEqual(web_arch.glb_file(self.sess, "x", {"rev": ["rev1"]})[0], 404)
        self.assertEqual(web_arch.glb_file(self.sess, "x", {"rev": ["../../etc"]})[0], 400)
        os.makedirs(os.path.join(self.pd, "revisions", "rev1", "build"))
        open(os.path.join(self.pd, "revisions", "rev1", "build", "building.glb"), "wb").write(b"glTF")
        code, body, ct = web_arch.glb_file(self.sess, "x", {"rev": ["rev1"]})
        self.assertEqual((code, body, ct), (200, b"glTF", "model/gltf-binary"))

    def test_furnish_state_reflects_the_basket_so_the_next_proposal_sees_it(self):
        web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"), "label": "k"})
        c, st = web_arch.furnish_state(self.sess, "x", {})
        bed = [i for s in st["storeys"] for r in s["rooms"] for i in r["items"] if i["id"] == "FX-BED"][0]
        self.assertEqual(bed["sku"], "FURN-BED-KING-2000")
        self.assertEqual((st["basket"], st["latest"]), (1, "rev1"))


if __name__ == "__main__":
    unittest.main()
