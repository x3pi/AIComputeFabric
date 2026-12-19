"""Tests for actionable check findings, hard-blocker refusal, and spec-bound waivers."""
import json
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cadfabric import web_routes_arch  # noqa: E402
from cadfabric.arch import check_actions as CA  # noqa: E402
from cadfabric.arch import flow_pro as FP  # noqa: E402


BASE_SPEC = {
    "project_id": "T-CHK",
    "name": "Kiểm thử xử lý lỗi",
    "site": {"name": "lô thử", "width_mm": 6000, "depth_mm": 16000, "status": "ASSUMED"},
    "storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 3200}],
    "slabs": [{"id": "S1", "storey_id": "F1", "rect_mm": [0, 0, 6000, 12000]}],
    "spaces": [],
    "fixtures": [],
    "openings": [],
    "walls": [],
}


def _w(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


def _sess(pd, local=True):
    return types.SimpleNamespace(local=local, role="host", user="tester", cfg={"workspace": pd})


class _H:
    def __init__(self):
        self.sent = None

    def _send(self, code, body, ct="application/json", hdrs=()):
        self.sent = (code, body)


def _get(pd, path, query, local=True):
    h = _H()
    ok = web_routes_arch.dispatch_arch_get(h, _sess(pd, local=local), path, query)
    assert ok, f"route {path} not matched"
    return h.sent


def _post(pd, path, body, local=True):
    h = _H()
    ok = web_routes_arch.dispatch_arch_local_post(h, _sess(pd, local=local), path, body)
    assert ok, f"route {path} not matched"
    return h.sent


class TestCheckActions(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.pd = self.td.name
        self.rd = os.path.join(self.pd, "revisions", "rev1")
        _w(os.path.join(self.rd, "design_spec.json"), BASE_SPEC)

    def test_all_six_check_steps_emit_actions(self):
        _w(os.path.join(self.rd, "build", "codecheck.json"), {
            "schema": "cadfabric.codecheck.v1",
            "gates_total": 3,
            "gates_passed": 1,
            "rows": [
                {"gate": "A1", "title": "Chiều rộng lối thoát nạn", "ok": False, "issues": ["Lối ra F1 < 1200 mm"]},
                {"gate": "W1", "title": "Thông gió phòng phụ", "ok": False, "issues": ["WC tầng 1 thiếu ô thoáng"]},
                {"gate": "OK1", "title": "Độ dốc mái", "ok": True, "issues": []},
            ],
            "rules": {"unverified": ["stair_min_width_mm"]},
        })
        _w(os.path.join(self.rd, "build", "clash_triage.json"), {
            "categories": [
                {"id": "xuyen_dam_cot", "label": "Xuyên dầm/cột", "verdict": "loi_bo_tri_kha_nang_cao", "action": "Dời ống", "count": 2,
                 "examples": [{"a": "P-1", "b": "B-1", "depth_mm": 45}]},
                {"id": "can_xem_mep", "label": "Cần xem MEP", "verdict": "can_xem", "action": "Kiểm tra khoảng hở", "count": 3,
                 "examples": [{"a": "P-2", "b": "W-3", "depth_mm": 12}]},
            ]
        })
        _w(os.path.join(self.rd, "build", "sun_study.json"), {
            "west_sun_warnings": [{"opening": "WIN-W1", "bearing_deg": 265, "afternoon_sun_hours_max": 3.5, "msg": "Cửa WIN-W1 nắng chiều 3.5 giờ"}],
        })
        _w(os.path.join(self.rd, "build", "structure_check.json"), {
            "status": "co_lech",
            "message": "1 mô hình nhỏ hơn, 1 lệch tên",
            "counts": {"model_smaller": 1, "over_capacity": 0, "type_mismatch": 1, "only_in_engineer": 0, "only_in_model": 0},
            "rows": [{"member_id": "C-1", "result": "mo_hinh_nho_hon_ban_tinh"}],
        })
        _w(os.path.join(self.rd, "reports", "requirement_matrix.json"), {
            "rev": "rev1",
            "rows": [
                {"id": "R1", "status": "not_met", "requirement": "Có quầy bar tầng 1", "quote": "quầy bar", "evidence": "Chưa thấy quầy bar"},
                {"id": "R2", "status": "unchecked", "requirement": "Phong cách ấm áp", "quote": "ấm áp", "evidence": "Cần người kiểm"},
            ],
            "conflicts": [{"rows": ["R1", "R3"], "why": "Bếp kín đối lập bếp mở"}],
            "site_assumed": [{"label": "Khoảng lùi sau", "evidence": "2000 mm"}],
        })

        cc = CA.inspect_step_findings(self.pd, "rev1", "codecheck")
        by_id = {x["id"]: x for x in cc["findings"]}
        self.assertFalse(by_id["codecheck:A1"]["can_waive"])
        self.assertTrue(by_id["codecheck:W1"]["can_waive"])
        self.assertEqual([a["kind"] for a in by_id["codecheck:W1"]["actions"]], ["ai_fix", "manual_edit"])
        self.assertIn("codecheck:unverified_rules", by_id)

        co = CA.inspect_step_findings(self.pd, "rev1", "coordination")
        co_map = {x["id"]: x for x in co["findings"]}
        self.assertFalse(co_map["clash:xuyen_dam_cot"]["can_waive"])
        self.assertTrue(co_map["clash:can_xem_mep"]["can_waive"])

        su = CA.inspect_step_findings(self.pd, "rev1", "sun")
        self.assertTrue(any(x["id"] == "sun:west:WIN-W1" and x["can_waive"] for x in su["findings"]))

        st = CA.inspect_step_findings(self.pd, "rev1", "structure")
        st_map = {x["id"]: x for x in st["findings"]}
        self.assertFalse(st_map["structure:model_smaller"]["can_waive"])
        self.assertTrue(st_map["structure:mismatch"]["can_waive"])

        rq = CA.inspect_step_findings(self.pd, "rev1", "requirements")
        rq_ids = {x["id"] for x in rq["findings"]}
        self.assertTrue({"req:conflict:1", "req:R1", "req:R2", "req:site_assumed"}.issubset(rq_ids))

        dc = CA.inspect_step_findings(self.pd, "rev1", "decisions")
        dc_map = {x["id"]: x for x in dc["findings"]}
        self.assertFalse(dc_map["signer_architect"]["can_waive"])
        self.assertFalse(dc_map["codecheck:A1"]["can_waive"])

    def test_hard_blockers_rejected_by_api_and_core(self):
        hard_ids = [
            "A1", "A2", "A3", "A4", "A5", "A6", "codecheck:A3",
            "planning_coverage", "codecheck:planning_far",
            "xuyen_dam_cot", "clash:xuyen_dam_cot",
            "thiet_bi_trung_dam_cot", "kien_truc_trung_ket_cau",
            "xuyen_mong", "day_xuyen_cua",
            "signer_architect", "blocking_need_planning_cert",
            "structure:model_smaller", "structure:over_capacity",
        ]
        for fid in hard_ids:
            with self.subTest(fid=fid):
                with self.assertRaises(ValueError):
                    CA.set_waiver(self.pd, "rev1", fid, "An", "Cố tình bỏ qua để test")
                code, res = _post(
                    self.pd,
                    "/api/arch/waivers",
                    {"rev": "rev1", "id": fid, "by": "An", "note": "Cố tình bỏ qua để test"},
                )
                self.assertEqual(code, 400)
                self.assertIn("error", res)

    def test_waive_unwaive_and_staleness_affects_decisions(self):
        _w(os.path.join(self.rd, "build", "codecheck.json"), {
            "schema": "cadfabric.codecheck.v1",
            "gates_total": 1,
            "gates_passed": 0,
            "rows": [{"gate": "W1", "title": "Thông gió phòng phụ", "ok": False, "issues": ["Thiếu ô thoáng"]}],
            "rules": {"unverified": []},
        })
        with self.assertRaises(ValueError):
            CA.set_waiver(self.pd, "rev1", "codecheck:W1", "An", "ok")  # note < 4 chars

        out = CA.set_waiver(self.pd, "rev1", "codecheck:W1", "KTS An", "Đã lắp quạt hút cưỡng bức ống D150", step_id="codecheck", title="Cổng W1")
        self.assertEqual(out["waiver"]["by"], "KTS An")

        rep = CA.inspect_step_findings(self.pd, "rev1", "codecheck")
        self.assertEqual(rep["counts"]["waived"], 1)
        self.assertEqual(rep["counts"]["stale"], 0)
        self.assertEqual(rep["findings"][0]["waiver"]["note"], "Đã lắp quạt hút cưỡng bức ống D150")

        # Mutate design_spec.json -> waiver becomes stale and triggers a decisions blocker
        mutated = json.loads(json.dumps(BASE_SPEC))
        mutated["name"] = "Kiểm thử đã sửa spec"
        _w(os.path.join(self.rd, "design_spec.json"), mutated)

        rep2 = CA.inspect_step_findings(self.pd, "rev1", "codecheck")
        self.assertEqual(rep2["counts"]["stale"], 1)
        self.assertTrue(rep2["findings"][0]["waiver"]["stale"])

        dec = FP.build_decisions(self.pd, "rev1")
        self.assertFalse(dec["release_ready"])
        self.assertEqual(len(dec["stale_waivers"]), 1)
        self.assertTrue(any("ghi chú bỏ qua đã CŨ" in b for b in dec["blockers"]))

        # Remove via HTTP route
        code, rem = _post(
            self.pd,
            "/api/arch/waivers",
            {"rev": "rev1", "id": "codecheck:W1", "by": "KTS An", "remove": True},
        )
        self.assertEqual(code, 200)
        self.assertTrue(rem["removed"])
        self.assertEqual(CA.inspect_step_findings(self.pd, "rev1", "codecheck")["counts"]["waived"], 0)

    def test_remote_requests_are_forbidden(self):
        c1, _ = _get(self.pd, "/api/arch/check_actions", {"rev": ["rev1"], "step": ["codecheck"]}, local=False)
        c2, _ = _post(self.pd, "/api/arch/waivers", {"rev": "rev1", "id": "sun:west:W1", "by": "A", "note": "Ghi chú"}, local=False)
        self.assertEqual(c1, 403)
        self.assertEqual(c2, 403)


if __name__ == "__main__":
    unittest.main()
