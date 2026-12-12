"""Structure-results import and permit pack, on a tiny synthetic project with known answers."""
import json
import os
import tempfile
import unittest

from cadfabric.arch import struct_import as SI, permit_pack as PP, flow_pro as FP
from cadfabric.arch.lib_store import load_engineering_rules, load_permit_requirements

SPEC = {"project_id": "t", "columns": [{"id": "C-1", "size_mm": [200, 300]}, {"id": "C-2", "size_mm": [300, 300]}, {"id": "C-3", "size_mm": [200, 200]}],
        "beams": [{"id": "BM-1", "size_mm": [200, 400]}, {"id": "BM-2", "size_mm": [200, 350]}],
        "footings": [{"id": "FTG-1", "thickness_mm": 600, "rect_mm": [0, 0, 1000, 1000]}]}


def _proj(td):
    pd = os.path.join(td, "p"); rd = os.path.join(pd, "revisions", "rev1")
    os.makedirs(os.path.join(rd, "drawings")); os.makedirs(os.path.join(pd, "inputs", "data", "structure_calc"))
    json.dump(SPEC, open(os.path.join(rd, "design_spec.json"), "w"))
    return pd, rd


CSV = """member_id;type;b_mm;h_mm;thickness_mm;utilization;rebar
C-1;cột;200;300;;0.82;4D16
C-2;column;300;400;;0.95;4D18
C-3;column;200;200;;1.15;4D14
BM-1;dầm;200;400;;0.70;3D16
BM-9;beam;200;300;;0.5;2D14
FTG-1;móng;;;700;0.9;D12a150
"""


class TestStructImport(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(); self.pd, self.rd = _proj(self.td.name)
        self.R = load_engineering_rules()["structure_import"]

    def tearDown(self):
        self.td.cleanup()

    def _put(self, name, txt):
        open(os.path.join(self.pd, "inputs", "data", "structure_calc", name), "w", encoding="utf-8").write(txt)

    def test_no_file_waits_and_never_certifies(self):
        r = SI.build_report(self.pd, "rev1", SPEC, self.R)
        self.assertEqual(r["status"], "cho_du_lieu"); self.assertIn("KHÔNG", r["disclaimer"])

    def test_csv_known_answers(self):
        self._put("structure_results.csv", CSV)
        r = SI.build_report(self.pd, "rev1", SPEC, self.R)
        by = {x["member_id"]: x for x in r["rows"]}
        self.assertEqual(by["C-1"]["result"], "mo_hinh_khong_nho_hon")                    # equal
        self.assertEqual(by["C-2"]["result"], "mo_hinh_nho_hon_ban_tinh")                  # 300x300 < 300x400
        self.assertEqual(by["C-3"]["result"], "mo_hinh_khong_nho_hon")
        self.assertTrue(by["C-3"].get("over_capacity")); self.assertNotIn("over_capacity", by["C-1"])
        self.assertEqual(by["BM-9"]["result"], "chi_co_trong_ban_tinh")
        self.assertEqual(by["FTG-1"]["result"], "mo_hinh_nho_hon_ban_tinh")               # 600 < 700
        self.assertEqual(r["only_in_model"], ["BM-2"])
        c = r["counts"]
        self.assertEqual((c["model_adequate"], c["model_smaller"], c["over_capacity"], c["only_in_engineer"], c["only_in_model"]), (3, 2, 1, 1, 1))
        self.assertEqual(r["status"], "co_lech")

    def test_json_and_all_ok(self):
        self._put("structure_results.json", json.dumps({"engineer": {"name": "KS A"}, "members": [
            {"member_id": "C-1", "type": "column", "b_mm": 200, "h_mm": 300, "utilization": 0.9}, {"id": "BM-1", "type": "beam", "b": 200, "h": 400}]}))
        r = SI.build_report(self.pd, "rev1", SPEC, self.R)
        self.assertEqual(r["status"], "khop"); self.assertEqual(r["engineer"]["name"], "KS A"); self.assertEqual(r["counts"]["model_adequate"], 2)

    def test_bad_input_is_reported_not_crash(self):
        self._put("structure_results.csv", "member_id,type,b_mm,h_mm\nX,wat,1,2\n,column,1,2\nC-1,column,,\n")
        r = SI.build_report(self.pd, "rev1", SPEC, self.R)
        self.assertEqual(r["status"], "loi_du_lieu"); self.assertEqual(len(r["parse_errors"]), 3)

    def test_step_writes_file(self):
        self._put("structure_results.csv", CSV)
        out = FP.step_structure(self.pd, "rev1", {}, lambda *_: None)
        self.assertEqual(out["status"], "co_lech")
        self.assertTrue(os.path.isfile(os.path.join(self.rd, "build", "structure_check.json")))


class TestPermit(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(); self.pd, self.rd = _proj(self.td.name)
        self.rules = load_permit_requirements()

    def tearDown(self):
        self.td.cleanup()

    def _touch(self, rel, txt="x", base=None):
        p = os.path.join(base or self.rd, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(txt); return p

    def test_statuses_and_pack(self):
        self._touch("drawings/A01_Mat_Bang.dxf"); self._touch("drawings/A02_Mat_Dung.dxf")
        self._touch("documents/thuyet_minh.md")
        self._touch("build/structure_check.json", json.dumps({"status": "co_lech"}))
        needs = [{"id": "structure_calc", "status": "thieu", "detail": "chưa có"}]
        ap = {"architect": {"spec_sha256": "S", "approver_name": "KTS B"}}
        rep = PP.assess(self.pd, "rev1", self.rules, needs, ap, "S", {})
        st = {i["id"]: i for i in rep["items"]}
        self.assertEqual(st["mat_bang_tang"]["status"], "co_san")
        self.assertEqual(st["mat_dung_cat"]["status"], "co_san")
        self.assertEqual(st["thuyet_minh"]["status"], "co_san"); self.assertEqual(st["thuyet_minh"]["signer"], "KTS B")      # signed on this exact design
        self.assertEqual(st["mong"]["status"], "thieu")
        self._touch("drawings/S01_Mong.dxf")                                                                                    # a drawing resting on a missing survey is not "co_san"
        st2 = {i["id"]: i for i in PP.assess(self.pd, "rev1", self.rules, [{"id": "site_survey", "status": "thieu", "detail": "x"}], ap, "S", {})["items"]}
        self.assertEqual(st2["mong"]["status"], "co_san_gia_dinh")
        st3 = {i["id"]: i for i in PP.assess(self.pd, "rev1", self.rules, [{"id": "site_survey", "status": "du"}], ap, "S", {})["items"]}
        self.assertEqual(st3["mong"]["status"], "co_san")
        self.assertEqual(st["tinh_ket_cau"]["status"], "cho_nguoi_dung")                                                        # mismatch report is not enough
        self.assertEqual(st["don_de_nghi"]["status"], "cho_nguoi_dung")
        self.assertFalse(rep["ready_to_submit"])
        # a signature for another design hash goes stale -> cho_ky
        rep2 = PP.assess(self.pd, "rev1", self.rules, needs, {"architect": {"spec_sha256": "OLD", "approver_name": "KTS B"}}, "S", {})
        self.assertEqual({i["id"]: i for i in rep2["items"]}["thuyet_minh"]["status"], "cho_ky")
        out = os.path.join(self.td.name, "pack"); b = PP.build(self.pd, "rev1", rep, out)
        self.assertGreaterEqual(b["copied"], 4)
        self.assertFalse(PP.assess(self.pd, "rev1", {**self.rules, "items": [i for i in self.rules["items"] if i["id"] == "mong"]}, [{"id": "site_survey", "status": "thieu"}], ap, "S", {})["ready_to_submit"])
        idx = open(os.path.join(out, "INDEX.md"), encoding="utf-8").read()
        self.assertIn("BẢN NHÁP", idx); self.assertIn("Sẵn sàng nộp: **CHƯA**", idx)

    def test_everything_present_and_signed_is_ready_and_override_works(self):
        rules = {"user_docs_dir": "inputs/data/permit_docs", "status": "T", "items": [
            {"id": "a", "label": "A", "kind": "drawing", "files": ["drawings/A*"]}, {"id": "u", "label": "U", "kind": "user_form", "user_files": ["u*"]}]}
        self._touch("drawings/A1.dxf")
        rep = PP.assess(self.pd, "rev1", rules, [], {}, "S", {})
        self.assertEqual(rep["counts"], {"co_san": 1, "cho_nguoi_dung": 1}); self.assertFalse(rep["ready_to_submit"])
        self._touch("u_don.pdf", base=os.path.join(self.pd, "inputs", "data", "permit_docs"))
        self.assertFalse(PP.assess(self.pd, "rev1", rules, [], {}, "S", {})["ready_to_submit"])     # all files there, local procedure not matched
        matched = [{"id": "permit_local", "status": "du", "detail": "đã đối chiếu"}]
        self.assertTrue(PP.assess(self.pd, "rev1", rules, matched, {}, "S", {})["ready_to_submit"])
        o = load_permit_requirements(spec={"permit_overrides": {"items": rules["items"]}})
        self.assertEqual([i["id"] for i in o["items"]], ["a", "u"])                    # lists replace


if __name__ == "__main__":
    unittest.main()
