"""Requirement matrix: a model only splits the brief; code grades each row from the revision's own files.
No network: the split is a fake `chat`."""
import json
import os
import zipfile
from unittest import mock

from cadfabric.arch import dashboard as D, req_matrix as R

from tests.test_dashboard import _Tmp

BRIEF = ("Lô đất 5,0 x 18,0 m (mặt tiền 5 m, lùi sau 1,5 m), 2 tầng. Tầng 1: sảnh ăn và WC. Một thang bộ chữ U. "
         "Đèn mây thả tầng 1. Rèm voan trắng tầng 2. Phong cách nhiệt đới. Ban công kính tầng 2.")

SPEC = {
    "name": "T", "project_id": "T",
    "site": {"width_mm": 5000, "depth_mm": 20000, "front_setback_mm": 0, "rear_setback_mm": 1500, "north_angle_deg": 0.0,
             "status": "USER_CONFIRMED"},
    "storeys": [{"id": "F1", "name": "Tầng 1"}, {"id": "F2", "name": "Tầng 2"}, {"id": "ROOF", "is_roof": True}],
    "spaces": [{"id": "S1", "storey_id": "F1", "name": "Sảnh ăn", "kind": "dining_shop"},
               {"id": "S2", "storey_id": "F1", "name": "Khu WC", "kind": "wc"},
               {"id": "S3", "storey_id": "F2", "name": "Phòng ăn rèm voan", "kind": "dining_shop"}],
    "stairs": [{"id": "ST1", "storey_id": "F1", "layout": "u_turn_y"}, {"id": "ST2", "storey_id": "F2", "layout": "u_turn_y"}],
    "fixtures": [{"id": "FX-P", "storey_id": "F1", "sku": "LIGHT-RATTAN-PENDANT-420", "name": "Đèn mây"}],
    "interior_elements": [{"id": "IN-C", "storey_id": "F2", "space_id": "S3", "kind": "ceiling_cove", "name": "Trần thạch cao Phòng ăn rèm voan"},
                          {"id": "IN-W", "storey_id": "F2", "space_id": "S3", "kind": "wall_panel", "name": "Vách gỗ (Phòng ăn rèm v"}],
    "railings": [],
}

ROWS = {"rows": [
    {"id": "R1", "quote": "mặt tiền 5 m", "type": "site", "check": {"kind": "site_dim", "key": "width_mm", "value": 5000}},
    {"id": "R2", "quote": "18,0 m", "type": "site", "check": {"kind": "site_dim", "key": "depth_mm", "value": 18000}},
    {"id": "R3", "quote": "lùi sau 1,5 m", "type": "site", "check": {"kind": "site_dim", "key": "rear_setback_mm", "value": 1500}},
    {"id": "R4", "quote": "2 tầng", "type": "limit", "check": {"kind": "storey_count", "count": 2}},
    {"id": "R5", "quote": "Tầng 1: sảnh ăn", "type": "program", "check": {"kind": "space", "storey": 1, "terms": ["sảnh ăn"]}},
    {"id": "R6", "quote": "Một thang bộ chữ U", "type": "program", "check": {"kind": "stair", "layout": "u_turn", "count": 1}},
    {"id": "R7", "quote": "Đèn mây thả tầng 1", "type": "look",
     "check": {"kind": "element", "collection": "fixtures", "terms": ["RATTAN"], "storey": 1, "need_real_model": True}},
    {"id": "R8", "quote": "Rèm voan trắng tầng 2", "type": "look",
     "check": {"kind": "element", "collection": "interior_elements", "terms": ["rèm"], "storey": 2}},
    {"id": "R9", "quote": "Phong cách nhiệt đới", "type": "look", "check": None, "why_no_check": "định tính"},
    {"id": "R10", "quote": "Ban công kính tầng 2", "type": "program", "check": {"kind": "teleport", "x": 1}},
    {"id": "R11", "quote": "ban công rộng 3 m", "type": "program", "check": {"kind": "space", "storey": 2, "terms": ["ban công"]}},
], "conflicts": [{"rows": ["R4", "R99"], "why": "x"}]}


class TestRequirementMatrix(_Tmp):
    def _pd(self, spec=SPEC, qa=None):
        pd = os.path.join(self.td.name, "p")
        rdir = os.path.join(pd, "revisions", "rev1")
        os.makedirs(os.path.join(rdir, "build"), exist_ok=True)
        os.makedirs(os.path.join(pd, "inputs"), exist_ok=True)
        with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        with open(os.path.join(pd, "inputs", "brief.txt"), "w", encoding="utf-8") as f:
            f.write(BRIEF)
        if qa is not None:
            os.makedirs(os.path.join(rdir, "archviz", "reports"), exist_ok=True)
            with open(os.path.join(rdir, "archviz", "reports", "qa_report.json"), "w", encoding="utf-8") as f:
                json.dump(qa, f)
        return pd

    def _build(self, pd, slots=None):
        calls = []

        def chat(system, user):
            calls.append(user)
            return json.dumps(ROWS, ensure_ascii=False), "fake"
        with mock.patch.object(D, "asset_slots", return_value={"fixtures": slots or []}):
            doc = R.build(pd, "rev1", chat=chat)
        return doc, calls

    def test_rows_graded_by_code_nothing_dropped(self):
        pd = self._pd(qa={"paint_fidelity": []})
        doc, calls = self._build(pd, slots=[{"id": "FX-P", "status": "KHỐI_VẼ"}])
        by = {r["id"]: r for r in doc["rows"]}
        self.assertEqual(len(doc["rows"]), 11)                                  # every row kept
        self.assertEqual(by["R1"]["status"], "met")
        self.assertEqual(by["R2"]["status"], "conflict")                         # brief 18 m, model 20 m
        self.assertEqual(by["R4"]["status"], "met")                              # roof storey not counted
        self.assertEqual(by["R5"]["status"], "met")
        self.assertEqual(by["R6"]["status"], "met")                              # 2 flights stacked = 1 staircase
        self.assertEqual(by["R7"]["status"], "not_met")                          # still a drawn block in the render
        self.assertEqual(by["R8"]["status"], "not_met")                          # the room's name is not a curtain
        self.assertEqual(by["R9"]["status"], "unchecked")
        self.assertEqual(by["R10"]["status"], "unchecked")                       # unknown kind is not run
        self.assertIn("không có trong danh mục", by["R10"]["evidence"])
        self.assertIn("KHÔNG khớp", by["R11"]["source"])                         # quote not in the brief
        self.assertIn("Lô đất 5,0 x 18,0 m", calls[0])
        # site facts the brief does not state are assumptions, with the value the machine used
        self.assertEqual(sorted(a["key"] for a in doc["site_assumed"]), ["front_setback_mm", "north_angle_deg"])
        self.assertEqual(doc["counts"]["assumed"], 2)
        # conflicts: unknown row ids dropped, measured conflict added
        self.assertEqual([c["by"] for c in doc["conflicts"]], ["AI nêu khi tách đề", "máy đo"])
        self.assertEqual(doc["conflicts"][0]["rows"], ["R4"])

    def test_split_cached_and_redone_when_brief_changes(self):
        pd = self._pd()
        d1, c1 = self._build(pd)
        d2, c2 = self._build(pd)
        self.assertEqual((len(c1), len(c2)), (1, 0))
        self.assertTrue(d2["split_cached"])
        with open(os.path.join(pd, "inputs", "brief.txt"), "a", encoding="utf-8") as f:
            f.write(" Thêm thang máy.")
        _d3, c3 = self._build(pd)
        self.assertEqual(len(c3), 1)

    def test_real_model_unchecked_without_render(self):
        pd = self._pd()                                                          # no qa_report
        doc, _ = self._build(pd)
        self.assertEqual({r["id"]: r["status"] for r in doc["rows"]}["R7"], "unchecked")

    def test_real_model_met_when_replaced(self):
        pd = self._pd(qa={"paint_fidelity": []})
        doc, _ = self._build(pd, slots=[{"id": "FX-P", "status": "MẪU_THẬT"}])
        self.assertEqual({r["id"]: r["status"] for r in doc["rows"]}["R7"], "met")

    def test_old_cut_brief_is_flagged(self):
        pd = self._pd()
        os.remove(os.path.join(pd, "inputs", "brief.txt"))
        with open(os.path.join(pd, "inputs", "auto_finish.json"), "w", encoding="utf-8") as f:
            json.dump({"asked_in": "x" * 300}, f)
        _t, src = R.read_brief(pd)
        self.assertIn("CÓ THỂ BỊ CẮT", src)

    def test_package_carries_matrix_and_site_assumptions(self):
        pd = self._pd(qa={"paint_fidelity": [], "gates": {"gates": []}, "photoreal": {}, "asset_gaps": []})
        self._build(pd, slots=[{"id": "FX-P", "status": "KHỐI_VẼ"}])
        with mock.patch.object(D, "asset_slots", return_value={"fixtures": []}):
            out = D.clean_package(pd, "rev1")
        z = zipfile.ZipFile(out["zip"])
        names = z.namelist()
        self.assertIn("00_YEU_CAU_DE_BAI.txt", names)
        m = z.read("00_YEU_CAU_DE_BAI.txt").decode("utf-8")
        self.assertIn("[CHƯA ĐẠT] R7", m)
        self.assertIn("hướng bắc", m)
        readme = z.read("00_DOC_TRUOC.txt").decode("utf-8")
        self.assertIn("Đề bài: 11 yêu cầu", readme)
        page = z.read("00_GIA_DINH_VA_CHUA_KIEM.txt").decode("utf-8")
        self.assertIn("khoảng lùi trước: đề không nói; máy đặt 0 mm", page.split("A2. ")[1])
        self.assertIn("XUNG ĐỘT", page)
        self.assertIn("yêu cầu đề bài máy chưa có cách đo", page.split("G. ")[1])
        self.assertEqual(out["files"], len(names))

    def test_step_whitelisted_before_package_and_shipped(self):
        self.assertIn("requirements", D.STEP_FUNCS)
        ids = list(D.STEP_FUNCS)
        self.assertEqual(ids[ids.index("requirements") + 1:ids.index("package")], ["decisions"])   # requirements -> decisions -> package
        flow, _ = D.load_flow(None)
        self.assertEqual(D.validate_flow(flow), [])
        self.assertIn("requirements", [s["id"] for s in flow["steps"]])
        rules = R.load_rules()
        for k in rules["kinds"]:
            self.assertIn(k, R.EVALUATORS)                                       # every menu entry has code
