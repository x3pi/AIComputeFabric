"""Professional-grade steps (12-12): site intake, code check, drawing register + narrative, decisions, data needs, seating fix."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cadfabric.arch import data_needs as DN  # noqa: E402
from cadfabric.arch import dashboard as D  # noqa: E402
from cadfabric.arch import flow_pro as FP  # noqa: E402

SPEC = {"project_id": "T-1", "name": "Thử", "site": {"name": "d", "width_mm": 10000, "depth_mm": 20000, "status": "ASSUMED"},
        "storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 3000}, {"id": "F2", "elevation_mm": 3000, "height_mm": 3000},
                    {"id": "ROOF", "elevation_mm": 6000, "height_mm": 900}],
        "slabs": [{"id": "S1", "storey_id": "F1", "rect_mm": [0, 4000, 8000, 10000]},
                  {"id": "S2", "storey_id": "F2", "rect_mm": [0, 4000, 8000, 7500]},
                  {"id": "SR", "storey_id": "ROOF", "rect_mm": [0, 4000, 8000, 10000]}],
        "spaces": [], "fixtures": [], "openings": [], "walls": []}


def _j(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


class _P(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.pd = self.td.name
        self.rd = os.path.join(self.pd, "revisions", "rev1")
        _j(os.path.join(self.rd, "design_spec.json"), SPEC)


class TestSite(_P):
    def test_metrics_ignore_roof_and_use_lowest_storey(self):
        m = FP.site_metrics(SPEC)
        self.assertEqual((m["site_area_m2"], m["footprint_m2"], m["gfa_m2"], m["floors"]), (200.0, 80.0, 140.0, 2))
        self.assertEqual((m["coverage_pct"], m["far"]), (40.0, 0.7))
        self.assertEqual((m["front_setback_mm"], m["rear_setback_mm"]), (4000, 6000))

    def test_without_planning_numbers_nothing_is_claimed(self):
        doc = FP.build_site_intake(self.pd, "rev1")
        self.assertEqual({r["result"] for r in doc["checks"]}, {"chua_co_chi_tieu"})
        self.assertIn("chưa đối chiếu", doc["verdict"])
        self.assertIn("CHƯA CÓ", doc["provenance"]["planning"])

    def test_limits_are_compared_both_directions(self):
        DN.save_planning(self.pd, {"mat_do_xd_max_pct": 35, "he_so_su_dung_max": 1, "tang_cao_max": 1,
                                   "khoang_lui_truoc_mm": 4500, "khoang_lui_sau_mm": 2000, "nguon": "GCN QH số 1"})
        doc = FP.build_site_intake(self.pd, "rev1")
        res = {r["key"]: r["result"] for r in doc["checks"]}
        self.assertEqual(res, {"mat_do": "vuot", "he_so_sd": "dat", "tang_cao": "vuot", "lui_truoc": "vuot", "lui_sau": "dat"})
        self.assertEqual(doc["violations"], ["mat_do", "tang_cao", "lui_truoc"])
        self.assertIn("VƯỢT", doc["verdict"])

    def test_step_writes_report_and_reports_open_needs(self):
        logs = []
        r = D.STEP_FUNCS["site"](self.pd, "rev1", {}, logs.append)
        self.assertTrue(os.path.isfile(os.path.join(self.rd, "site", "site_intake.json")))
        self.assertEqual(set(r["needs_open"]), {"planning_cert", "site_survey"})
        self.assertTrue(any("cần dữ liệu" in x for x in logs))


class TestNeeds(_P):
    def test_planning_validation(self):
        for bad in ({"mat_do_xd_max_pct": -1}, {"khong_co": 1}, {"nguon": " "}, {"tang_cao_max": "abc"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                DN.save_planning(self.pd, bad)
        self.assertEqual(DN.load_planning(self.pd), {})

    def test_planning_complete_becomes_du(self):
        DN.save_planning(self.pd, {"mat_do_xd_max_pct": 60, "he_so_su_dung_max": 3, "tang_cao_max": 3, "khoang_lui_truoc_mm": 3000,
                                   "khoang_lui_sau_mm": 1500, "nguon": "CCQH 12/2026"})
        n = {x["id"]: x for x in DN.needs(self.pd, "rev1")}
        self.assertEqual(n["planning_cert"]["status"], "du")

    def test_pricebook_states(self):
        st = lambda: {x["id"]: x["status"] for x in DN.needs(self.pd, "rev1")}["unit_prices"]  # noqa: E731
        self.assertEqual(st(), "thieu")
        pb = os.path.join(self.pd, "pricebook.json")
        _j(pb, {"work_rates_vnd": {"A": {"price_vnd": 100}}})
        self.assertEqual(st(), "loi")                                     # no source / date
        _j(pb, {"source_id": "DEMO-X", "effective_from": "2026-01-01", "work_rates_vnd": {"A": {"price_vnd": 100}}})
        self.assertEqual(st(), "gia_dinh")
        _j(pb, {"source_id": "SXD-HCM-2026-Q4", "effective_from": "2026-10-01", "work_rates_vnd": {"A": {"price_vnd": 100}}})
        self.assertEqual(st(), "du")
        _j(pb, {"source_id": "SXD", "effective_from": "2026-10-01", "work_rates_vnd": {"A": {"price_vnd": None}}})
        self.assertEqual(st(), "thieu")                                   # a blank template row is not a price

    def test_attachments_are_confined_to_their_folder(self):
        for name in ("../x.pdf", "a/b.pdf", ".hid.pdf", "x.exe", ""):
            with self.assertRaises(ValueError, msg=name):
                DN.save_attachment(self.pd, "site_survey", name, b"x")
        with self.assertRaises(ValueError):
            DN.save_attachment(self.pd, "unit_prices", "a.pdf", b"x")
        DN.save_planning(self.pd, {"nguon": "x"})
        with self.assertRaises(ValueError):                                # the form's own file is not an attachment
            DN.save_attachment(self.pd, "planning_cert", "planning.json", b"{}")
        with self.assertRaises(ValueError):
            DN.remove_attachment(self.pd, "planning_cert", "planning.json")
        self.assertEqual({x["id"]: x["files"] for x in DN.needs(self.pd, "rev1")}["planning_cert"], [])
        DN.save_attachment(self.pd, "site_survey", "dia_chat.pdf", b"%PDF")
        n = {x["id"]: x for x in DN.needs(self.pd, "rev1")}
        self.assertEqual((n["site_survey"]["status"], n["site_survey"]["files"]), ("du", ["dia_chat.pdf"]))
        DN.remove_attachment(self.pd, "site_survey", "dia_chat.pdf")
        self.assertEqual({x["id"]: x["status"] for x in DN.needs(self.pd, "rev1")}["site_survey"], "thieu")

    def test_signers_need_name_and_licence_together(self):
        with self.assertRaises(ValueError):
            DN.save_signers(self.pd, {"architect": {"name": "Nguyễn Văn A", "cert_no": ""}})
        DN.save_signers(self.pd, {r: {"name": "Người %s" % r, "cert_no": "CC-1"} for r in DN.SIGNER_ROLES})
        self.assertEqual({x["id"]: x["status"] for x in DN.needs(self.pd, "rev1")}["signers"], "du")

    def test_summary_lists_blocking_open(self):
        s = DN.summary(DN.needs(self.pd, "rev1"))
        self.assertFalse(s["professional_grade"])
        self.assertIn("planning_cert", s["blocking_open"])


class TestNeedsW1(_P):
    """W1 (13-12): permit_local, site_context, peer_package, assumed structure load, fingerprints."""
    def _st(self, i, **kw):
        return {x["id"]: x for x in DN.needs(self.pd, "rev1", **kw)}[i]

    def test_permit_local_needs_all_fields_and_named_person(self):
        self.assertEqual(self._st("permit_local")["status"], "thieu")
        with self.assertRaises(ValueError):
            DN.save_local(self.pd, {"dia_phuong": "Hà Nội", "nguon_danh_muc": " "})
        DN.save_local(self.pd, {"dia_phuong": "Hà Nội", "nguon_danh_muc": "QĐ 1/2026"})
        self.assertEqual(self._st("permit_local")["status"], "thieu")            # partial is not enough
        DN.save_local(self.pd, {"nguoi_doi_chieu": "Người A", "chung_chi": "CC-9"})
        n = self._st("permit_local")
        self.assertEqual(n["status"], "du")
        self.assertTrue(n["blocking"])
        self.assertIn("Người A", n["detail"])

    def test_permit_never_ready_without_local_match(self):
        from cadfabric.arch import permit_pack as PP
        rules = {"items": [], "user_docs_dir": "inputs/data/permit_docs"}   # empty checklist: everything else trivially complete
        rep = PP.assess(self.pd, "rev1", rules, DN.needs(self.pd, "rev1"), {}, "x", {})
        self.assertFalse(rep["ready_to_submit"])
        self.assertFalse(rep["local_procedure_matched"])
        DN.save_local(self.pd, {k: "v" for k in DN.LOCAL_KEYS})
        rep = PP.assess(self.pd, "rev1", rules, DN.needs(self.pd, "rev1"), {}, "x", {})
        self.assertTrue(rep["ready_to_submit"])
        self.assertFalse(PP.assess(self.pd, "rev1", rules, [], {}, "x", {})["ready_to_submit"])   # need list without the item = not matched

    def test_site_context_validation_and_states(self):
        self.assertEqual(self._st("site_context")["status"], "thieu")
        for bad in ({"nguon": "", "none": True}, {"nguon": "x"}, {"nguon": "x", "blocks": [{"rect_mm": [0, 0, -5, 5], "height_mm": 9}]},
                    {"nguon": "x", "none": True, "blocks": [{"rect_mm": [0, 0, 5, 5], "height_mm": 9}]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                DN.save_context(self.pd, bad)
        DN.save_context(self.pd, {"nguon": "khảo sát", "none": True})
        self.assertEqual(self._st("site_context")["status"], "du")
        DN.save_context(self.pd, {"nguon": "khảo sát", "blocks": [{"rect_mm": [0, -9000, 10000, -6000], "height_mm": 12000}]})
        n = self._st("site_context")
        self.assertEqual((n["status"], len(n["blocks"])), ("du", 1))
        self.assertFalse(n["blocking"])
        with open(DN.context_path(self.pd), "w") as f:
            f.write("{")
        self.assertEqual(self._st("site_context")["status"], "loi")

    def test_neighbour_by_side_gap_height(self):
        site = {"width_mm": 10000, "depth_mm": 20000}
        self.assertEqual(DN.neighbour_rect("front", 6000, 8000, 10000, 20000), [0.0, -14000.0, 10000.0, -6000.0])
        self.assertEqual(DN.neighbour_rect("rear", 1000, 5000, 10000, 20000), [0.0, 21000.0, 10000.0, 26000.0])
        self.assertEqual(DN.neighbour_rect("left", 0, 5000, 10000, 20000), [-5000.0, 0.0, 0.0, 20000.0])
        self.assertEqual(DN.neighbour_rect("right", 0, 5000, 10000, 20000), [10000.0, 0.0, 15000.0, 20000.0])
        DN.save_context(self.pd, {"nguon": "khảo sát", "blocks": [{"side": "front", "gap_m": "6", "height_m": "9", "depth_m": "8"}]}, site)
        b = DN.load_context(self.pd)["blocks"][0]
        self.assertEqual((b["rect_mm"], b["height_mm"]), ([0.0, -14000.0, 10000.0, -6000.0], 9000.0))
        for bad in ({"side": "up", "gap_m": 1, "height_m": 3}, {"side": "front", "gap_m": -1, "height_m": 3}, {"side": "front", "gap_m": "abc", "height_m": 3}, {"side": "front", "gap_m": 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                DN.save_context(self.pd, {"nguon": "x", "blocks": [bad]}, site)
        with self.assertRaises(ValueError):                                    # no lot size known -> refuse, never guess
            DN.save_context(self.pd, {"nguon": "x", "blocks": [{"side": "front", "gap_m": 1, "height_m": 3}]}, {})

    def test_peer_package_only_in_compare_mode(self):
        self.assertNotIn("peer_package", {x["id"] for x in DN.needs(self.pd, "rev1")})
        n = self._st("peer_package", compare=True)
        self.assertEqual((n["status"], n["blocking"], n["optional"]), ("thieu", False, True))
        self.assertNotIn("peer_package", DN.summary(DN.needs(self.pd, "rev1", compare=True))["blocking_open"])

    def test_assumed_structure_load_is_visible_and_hashes_recorded(self):
        n = self._st("structure_calc")
        self.assertIn("GIẢ ĐỊNH tải sàn", n["detail"])
        DN.save_attachment(self.pd, "structure_calc", "tinh.pdf", b"%PDF-1")
        n = self._st("structure_calc")
        self.assertEqual(n["status"], "du")
        self.assertEqual(len(n["file_hashes"]["tinh.pdf"]), 8)
        DN.save_attachment(self.pd, "structure_calc", "tinh.pdf", b"%PDF-2")
        self.assertNotEqual(self._st("structure_calc")["file_hashes"]["tinh.pdf"], n["file_hashes"]["tinh.pdf"])

    def test_release_blocked_by_open_permit_local(self):
        self.assertIn("Thiếu dữ liệu: Thủ tục hồ sơ của địa phương nộp", FP.build_decisions(self.pd, "rev1")["blockers"])


class TestCoordinatesPaste(unittest.TestCase):
    def test_common_pastes(self):
        for txt, exp in (("21.03, 105.85", (21.03, 105.85)), ("21,03 105,85", (21.03, 105.85)), ("21.03N 105.85E", (21.03, 105.85)),
                         ("https://www.google.com/maps/place/x/@21.0285,105.8542,17z/data=!3m1", (21.0285, 105.8542)),
                         ("https://maps.google.com/?q=10.7769,106.7009", (10.7769, 106.7009)),
                         ("21°1'48\"N 105°51'12\"E", (21.03, 105.853333)), ("10.5 S 120.25 W", (-10.5, -120.25))):
            r = DN.parse_coordinates(txt)
            self.assertAlmostEqual(r["latitude_deg"], exp[0], places=4, msg=txt)
            self.assertAlmostEqual(r["longitude_deg"], exp[1], places=4, msg=txt)

    def test_refuses_instead_of_guessing(self):
        for bad in ("", "Hà Nội", "21.03", "1 2 3", "95.0, 105.0", "21.03, 205.85"):
            with self.assertRaises(ValueError, msg=bad):
                DN.parse_coordinates(bad)


class TestCodecheck(_P):
    def _report(self, ok2=True):
        _j(os.path.join(self.rd, "build", "check_report.json"), {"results": [
            {"gate": "D1", "title": "Báo cháy (TCVN 3890:2023 / QCVN 06:2022/BXD)", "ok": True},
            {"gate": "A2", "title": "Cung mở cửa", "ok": ok2, "issues": [] if ok2 else ["ghế chắn cửa"]}]})

    def test_failed_gate_is_named_and_standards_are_extracted(self):
        self._report(False)
        doc = FP.build_codecheck(self.pd, "rev1")
        self.assertIn("A2", doc["verdict"])
        self.assertIn("TCVN 3890:2023", doc["rows"][0]["standards"])
        self.assertEqual((doc["gates_passed"], doc["gates_total"]), (1, 2))

    def test_pass_with_unverified_thresholds_is_not_called_compliant(self):
        self._report(True)
        doc = FP.build_codecheck(self.pd, "rev1")
        self.assertIn("CHƯA XÁC NHẬN", doc["verdict"])
        self.assertTrue(doc["rules"]["unverified"])

    def test_every_pass_line_carries_threshold_ratio(self):
        self._report(True)
        doc = FP.build_codecheck(self.pd, "rev1")
        self.assertIn("ngưỡng xác nhận 0/", doc["threshold_verification"])
        for row in FP._codecheck_md(doc).splitlines():
            if "| đạt" in row:
                self.assertIn("ngưỡng xác nhận", row)                  # no bare 'đạt' in the table
        logs = []
        _j(os.path.join(self.rd, "build", "check_report.json"), json.load(open(os.path.join(self.rd, "build", "check_report.json"))))
        FP.step_codecheck(self.pd, "rev1", {}, logs.append)
        self.assertTrue(any("ngưỡng xác nhận" in x for x in logs))
        self.assertIn("ngưỡng xác nhận", FP.build_narrative(self.pd, "rev1"))

    def test_confirm_rule_needs_named_person_clause_and_changes_ratio(self):
        from cadfabric.arch import design_rules as R
        with tempfile.TemporaryDirectory() as off:
            name = sorted(R.load_design_rules(off)["_sources"])[0]
            for args in (("", "x", "y"), ("A", "", "y"), ("A", "x", "")):
                with self.assertRaises(ValueError):
                    R.confirm_rule(name, "VERIFIED", args[0], args[1], args[2], company_dir=off)
            with self.assertRaises(ValueError):
                R.confirm_rule("khong_co", "VERIFIED", "A", "1", "c", company_dir=off)
            with self.assertRaises(ValueError):
                R.confirm_rule(name, "VERIFIED", "A", "1", "", company_dir=off)
            self.assertEqual(R.verification_ratio(off)["verified"], 0)
            R.confirm_rule(name, "VERIFIED", "Người A", "CC-1", "QCVN 06 điều 3.2", company_dir=off)
            self.assertEqual(R.verification_ratio(off)["verified"], 1)
            R.confirm_rule(name, "REJECTED", "Người A", "CC-1", "", company_dir=off)
            self.assertEqual(R.verification_ratio(off)["verified"], 0)

    def test_confirm_rules_batch_is_all_or_nothing_and_needs_person(self):
        from cadfabric.arch import design_rules as R
        with tempfile.TemporaryDirectory() as off:
            names = sorted(R.load_design_rules(off)["_sources"])[:3]
            for args in (([], "A", "1", "c"), (names, "", "1", "c"), (names, "A", "", "c"), (names, "A", "1", ""), (names + ["khong_co"], "A", "1", "c")):
                with self.assertRaises(ValueError, msg=str(args)):
                    R.confirm_rules(args[0], "VERIFIED", args[1], args[2], args[3], company_dir=off)
                self.assertEqual(R.verification_ratio(off)["verified"], 0, "nothing may be written on a refused batch")
            r = R.confirm_rules(names, "VERIFIED", "Người A", "CC-1", "QCVN 06 Bảng 5", company_dir=off)
            self.assertEqual((r["confirmed"], r["verified"]), (3, 3))

    def test_office_signer_directory(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as off, mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": off}):
            self.assertEqual(DN.office_signers(), {})
            DN.remember_signers({"architect": {"name": "Nguyễn A", "cert_no": "HAN-1"}, "mep": {"name": "Chỉ tên", "cert_no": ""}, "bogus": {"name": "x", "cert_no": "y"}})
            DN.remember_signers({"architect": {"name": "Nguyễn A", "cert_no": "HAN-1"}})          # duplicate ignored
            self.assertEqual(DN.office_signers(), {"architect": [{"name": "Nguyễn A", "cert_no": "HAN-1"}]})
            n = {x["id"]: x for x in DN.needs(self.pd, "rev1")}["signers"]
            self.assertEqual(n["directory"]["architect"][0]["cert_no"], "HAN-1")
            self.assertEqual(n["status"], "thieu")                                                # a directory never signs for a project

    def test_missing_report_is_an_error_not_a_pass(self):
        with self.assertRaises(ValueError):
            FP.build_codecheck(self.pd, "rev1")


class TestDocuments(_P):
    def test_register_numbers_and_hashes(self):
        os.makedirs(os.path.join(self.rd, "drawings"))
        for n in ("A01_Mat_Bang.dxf", "Ho_So.pdf", ".hid"):
            with open(os.path.join(self.rd, "drawings", n), "wb") as f:
                f.write(b"abc")
        rows = {r["tep"]: r for r in FP.drawing_register(self.pd, "rev1")}
        self.assertEqual(set(rows), {"drawings/A01_Mat_Bang.dxf", "drawings/Ho_So.pdf"})
        self.assertEqual((rows["drawings/A01_Mat_Bang.dxf"]["so_hieu"], rows["drawings/Ho_So.pdf"]["so_hieu"]), ("A01", ""))
        self.assertEqual(rows["drawings/Ho_So.pdf"]["sha256_8"], "ba7816bf")        # sha256("abc")[:8]

    def test_narrative_flags_demo_prices_and_open_data(self):
        _j(os.path.join(self.rd, "cost", "estimate.json"), {"pricebook_status": "DEMO", "pricebook_source_id": "DEMO-1", "estimate_status": "X"})
        md = FP.build_narrative(self.pd, "rev1")
        self.assertIn("không dùng để chào giá", md)
        self.assertIn("Dữ liệu còn thiếu", md)
        self.assertIn("kỹ sư kết cấu", md)


class TestDecisions(_P):
    def test_stale_signature_and_missing_licence_block(self):
        sha = FP.spec_sha(SPEC)
        _j(os.path.join(self.rd, "approvals.json"), {"approvals": {
            "architect": {"approver_name": "Nguyễn Văn A", "license_id": "CC-1", "spec_sha256": sha},
            "structural": {"approver_name": "Trần B", "license_id": "CC-2", "spec_sha256": "old"},
            "mep": {"approver_name": "Lê C", "license_id": "", "spec_sha256": sha}}})
        doc = FP.build_decisions(self.pd, "rev1")
        r = doc["roles"]
        self.assertTrue(r["architect"]["signed_current_design"])
        self.assertTrue(r["structural"]["stale_signature"])
        self.assertFalse(r["qs"]["signed_current_design"])
        text = "\n".join(doc["blockers"])
        self.assertIn("structural chưa ký đúng bản thiết kế hiện tại (chữ ký cũ lệch bản)", text)
        self.assertIn("mep đã ký nhưng thiếu số chứng chỉ", text)
        self.assertFalse(doc["release_ready"])

    def test_step_never_signs(self):
        D.STEP_FUNCS["decisions"](self.pd, "rev1", {}, lambda *_: None)
        self.assertFalse(os.path.exists(os.path.join(self.rd, "approvals.json")))


class TestSeatingEarlyReturn(unittest.TestCase):
    def test_single_storey_building_still_clears_chairs_from_doors(self):
        from cadfabric.arch import seating, stair_studio as ST
        from cadfabric.arch.design_rules import load_design_rules
        from cadfabric.arch.lib_store import load_catalog
        spec = {"project_id": "S", "site": {"width_mm": 8000, "depth_mm": 8000}, "storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 3000}],
                "stairs": [], "spaces": [{"id": "SP", "storey_id": "F1", "rect_mm": [0, 0, 8000, 8000]}],
                "walls": [{"id": "W", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [8000, 0], "thickness_mm": 200}],
                "openings": [{"id": "D", "storey_id": "F1", "host_wall_id": "W", "kind": "door", "offset_mm": 2000, "width_mm": 1200, "height_mm": 2100}],
                "fixtures": [{"id": "T", "storey_id": "F1", "space_id": "SP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [2600, 500, 0], "rot_deg": 0}]}
        items, rules = load_catalog()["items"], load_design_rules()
        zones = seating.door_zones(spec, float(rules.get("stair_door_approach_mm", 600)))
        before = seating.set_conflicts(spec, spec["fixtures"][0], items, zones, float(rules.get("door_swing_overlap_max_mm2", 1500)))
        self.assertTrue(any(x.startswith("door:") for x in before), "premise: the set blocks the door")
        out = ST.upgrade_spec_vertical_circulation(spec)
        after = [seating.set_conflicts(out, f, items, zones, float(rules.get("door_swing_overlap_max_mm2", 1500))) for f in out["fixtures"]]
        self.assertEqual(after, [[]] * len(after))
        self.assertTrue(out["interior_layout_summary"]["seating_adjusted"])


if __name__ == "__main__":
    unittest.main()


class TestWebApi(_P):
    class _S:
        local = True

    def test_new_forms_via_api(self):
        from unittest import mock
        from cadfabric import web_arch as W
        S = self._S()
        code, d = W.data_needs_save(S, self.pd, {"local": {"dia_phuong": "HN", "nguon_danh_muc": "QĐ", "nguoi_doi_chieu": "A", "chung_chi": ""}})
        self.assertEqual(code, 400)
        code, d = W.data_needs_save(S, self.pd, {"local": {k: "v" for k in DN.LOCAL_KEYS}})
        self.assertEqual(code, 200)
        code, d = W.data_needs_save(S, self.pd, {"context": {"nguon": "kh", "none": True, "blocks": []}})
        self.assertEqual(code, 200)
        by = {x["id"]: x["status"] for x in W.data_needs_state(S, self.pd, {})[1]["needs"]}
        self.assertEqual((by["permit_local"], by["site_context"]), ("du", "du"))
        self.assertIn("peer_package", {x["id"] for x in W.data_needs_state(S, self.pd, {"compare": ["1"]})[1]["needs"]})
        with tempfile.TemporaryDirectory() as off, mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": off}):
            nv = {x["id"]: x for x in W.data_needs_state(S, self.pd, {})[1]["needs"]}["norm_verification"]
            name = nv["rules"][0]["name"]
            self.assertEqual(W.data_needs_save(S, self.pd, {"rule": {"name": name, "status": "VERIFIED", "person": "A", "cert_no": "1", "clause": ""}})[0], 400)
            self.assertEqual(W.data_needs_save(S, self.pd, {"rule": {"name": name, "status": "VERIFIED", "person": "A", "cert_no": "1", "clause": "điều 3"}})[0], 200)
            nv = {x["id"]: x for x in W.data_needs_state(S, self.pd, {})[1]["needs"]}["norm_verification"]
            self.assertEqual(nv["detail"], "1/%d ngưỡng đã xác nhận" % len(nv["rules"]))

    def test_state_save_and_refuse_remote(self):
        from cadfabric import web_arch as W
        code, d = W.data_needs_state(self._S(), self.pd, {})
        self.assertEqual((code, d["rev"], d["summary"]["professional_grade"]), (200, "rev1", False))
        code, d = W.data_needs_save(self._S(), self.pd, {"planning": {"tang_cao_max": "-2"}})
        self.assertEqual(code, 400)
        code, d = W.data_needs_save(self._S(), self.pd, {"planning": {"tang_cao_max": "5", "nguon": "GP 1"}})
        self.assertEqual(code, 200)
        import base64
        code, d = W.data_needs_save(self._S(), self.pd, {"need": "site_survey", "name": "kq.pdf", "b64": base64.b64encode(b"%PDF").decode()})
        self.assertEqual((code, d["saved"]), (200, "kq.pdf"))
        self.assertEqual(W.data_needs_save(self._S(), self.pd, {"need": "site_survey", "name": "x.pdf", "b64": "!!!"})[0], 400)
        remote = type("R", (), {"local": False})()
        self.assertEqual(W.data_needs_state(remote, self.pd, {})[0], 403)
        self.assertEqual(W.data_needs_save(remote, self.pd, {"planning": {}})[0], 403)

    def test_real_runner_runs_the_new_steps_under_the_contract(self):
        _j(os.path.join(self.rd, "build", "check_report.json"), {"results": [{"gate": "A1", "title": "x", "ok": True}]})
        r = D.run_flow(self.pd, "rev1", only=["site", "codecheck", "documents", "decisions"])
        self.assertEqual((r["outcome"], r["ran"]), ("done", ["site", "codecheck", "documents", "decisions"]), r)
        for rel in ("site/site_intake.json", "build/codecheck.json", "documents/thuyet_minh.md", "decisions.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.rd, rel)), rel)


class TestWarehouseUse(unittest.TestCase):
    def test_warehouse_not_residential(self):
        from cadfabric.arch import struct_presize as SP
        for nm in ("Nhà kho logistics A", "Warehouse 2", "nhà xưởng may"):
            self.assertEqual(SP.floor_use({"name": nm}), "warehouse", nm)
        self.assertEqual(SP.floor_use({"name": "Nhà phố 4 tầng"}), "residential")
        self.assertTrue(SP.floor_use_matched({"name": "Nhà phố 4 tầng"}))
        self.assertFalse(SP.floor_use_matched({"name": "Công trình X"}))
        S = SP._S({})
        self.assertGreater(SP._q_floor(S, "warehouse"), SP._q_floor(S, "residential"))


class TestRunFlowBadStepNames(unittest.TestCase):
    def test_only_unknown_step_is_an_error(self):
        import json, os, tempfile
        from cadfabric.arch import dashboard as D
        with tempfile.TemporaryDirectory() as t:
            rd = os.path.join(t, "revisions", "rev1"); os.makedirs(rd)
            json.dump({"project_id": "x"}, open(os.path.join(rd, "design_spec.json"), "w"))
            with self.assertRaises(ValueError) as c:
                D.run_flow(t, "rev1", only=["khongco"])
            self.assertIn("khongco", str(c.exception))
            with self.assertRaises(ValueError):
                D.run_flow(t, "rev1", skip=["khongco"])


class TestAttachmentNames(unittest.TestCase):
    def test_vietnamese_names_ok_paths_rejected(self):
        import tempfile
        from cadfabric.arch import data_needs as DN
        with tempfile.TemporaryDirectory() as t:
            r = DN.save_attachment(t, "site_survey", "ảnh khảo sát số 1.pdf", b"%PDF-1.4")
            self.assertEqual(r["saved"], "ảnh khảo sát số 1.pdf")
            for bad in ("../x.pdf", "/etc/x.pdf", "a\\b.pdf", ".hidden.pdf", " lead.pdf", "x.exe", "a/b.pdf", "x\x00.pdf", "_x.pdf"):
                with self.assertRaises(ValueError, msg=bad):
                    DN.save_attachment(t, "site_survey", bad, b"x")


class TestDataNeedsRobust(unittest.TestCase):
    def test_corrupt_json_is_error_and_backed_up(self):
        import os, tempfile, glob
        from cadfabric.arch import data_needs as DN
        with tempfile.TemporaryDirectory() as t:
            for p in (DN.planning_path(t), DN.signers_path(t)):
                os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, "w").write("{broken")
            st = {n["id"]: n["status"] for n in DN.needs(t)}
            self.assertEqual(st["planning_cert"], "loi")
            self.assertEqual(st["signers"], "loi")
            DN.save_planning(t, {"nguon": "GP 12/2026"})
            self.assertTrue(glob.glob(DN.planning_path(t) + ".corrupt-*"))
            self.assertEqual(DN.load_planning(t)["nguon"], "GP 12/2026")

    def test_concurrent_saves_keep_valid_json(self):
        import json, tempfile, threading
        from cadfabric.arch import data_needs as DN
        with tempfile.TemporaryDirectory() as t:
            keys = [k for k in DN.PLANNING_KEYS if k != "nguon"]
            errs = []

            def w(k, i):
                try:
                    DN.save_planning(t, {k: i})
                except Exception as e:   # noqa
                    errs.append(e)
            th = [threading.Thread(target=w, args=(k, i + 1)) for i, k in enumerate(keys * 3)]
            [x.start() for x in th]; [x.join() for x in th]
            self.assertEqual(errs, [])
            d = json.load(open(DN.planning_path(t)))
            for k in keys:
                self.assertIn(k, d)        # no tab's field was lost
