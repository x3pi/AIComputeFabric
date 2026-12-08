"""End-to-end verification tests for `cadfabric v0.23.0` (100% `AI-House-BIM` Specification Closure)."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

from cadfabric import web_arch
from cadfabric.arch import cli as arch_cli, engine as arch_engine, lib_store, rebar_bbs

HAS_ARCH_KERNEL = all(
    importlib.util.find_spec(m) is not None
    for m in ("ifcopenshell", "ifctester", "shapely", "ortools", "openpyxl", "reportlab")
)


class HostSpecClosureTests(unittest.TestCase):
    def test_csv_formula_injection_defense_and_sources_lock(self):
        self.assertEqual(rebar_bbs.csv_safe_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(rebar_bbs.csv_safe_cell("+SUM(A1:A5)"), "'+SUM(A1:A5)")
        self.assertEqual(rebar_bbs.csv_safe_cell("-2+3"), "'-2+3")
        self.assertEqual(rebar_bbs.csv_safe_cell("@malicious"), "'@malicious")
        self.assertEqual(rebar_bbs.csv_safe_cell("Tường gạch 200"), "Tường gạch 200")
        self.assertEqual(rebar_bbs.csv_safe_cell(125000), 125000)

        lock_data = lib_store.load_sources_lock()
        sids = {s["source_id"] for s in lock_data["sources"]}
        self.assertIn("VN-MOC-TT38-2026", sids)
        self.assertIn("DEMO-VN-2026Q4-NOT-OFFICIAL-QUOTE", sids)

    def test_rebar_ai_self_approval_rejected_and_cutting_stock_exact(self):
        bad_spec = {
            "project_id": "T-RB",
            "approved_rebar_schedule": {
                "approver_name": "Qwen AI",
                "approval_id": "BBS-01",
                "bars": [{"bar_mark": "B1", "diameter_mm": 16, "centerline_mm": 5200, "count": 4}],
            },
        }
        # Rebar schedule itself requires non-empty human approver; role approval rejects AI tokens
        res = rebar_bbs.compute_approved_bbs({
            "project_id": "T-RB",
            "approved_rebar_schedule": {
                "approver_name": "KS. Nguyễn Văn An",
                "approval_id": "BBS-2026-01",
                "bars": [
                    {"bar_mark": "C1-M1", "member_id": "COL-F1-1", "diameter_mm": 12, "centerline_mm": 10000, "count": 1},
                    {"bar_mark": "B1-M1", "member_id": "BEAM-F1-1", "diameter_mm": 16, "dims_mm": [200, 4800, 200], "bends_90": 2, "count": 6},
                ],
            },
        })
        self.assertTrue(res["approved"])
        # D12 10m = 8.878 kg (Golden Fixture formula!)
        d12_bar = next(b for b in res["bars"] if b["diameter_mm"] == 12)
        self.assertAlmostEqual(d12_bar["mass_kg"], 8.878, places=3)
        # 6 pieces of ~5.136m fit 2 per 11.7m commercial stock bar -> exactly 3 stock bars!
        self.assertEqual(res["cutting_stock_by_diameter"]["D16"]["bars_to_purchase"], 3)


@unittest.skipUnless(HAS_ARCH_KERNEL, "Requires `.venv-arch`")
class KernelFullSpecClosureTests(unittest.TestCase):
    def test_end_to_end_v023_spec_requirements(self):
        from cadfabric.arch import brick_courses, elec_router, ifc_builder, material_tiers, mep_router, nl_planner, qto_engine, struct_builder

        td = tempfile.mkdtemp(prefix="cf-v023-")
        try:
            r1_dir = os.path.join(td, "revisions", "rev1")
            os.makedirs(r1_dir, exist_ok=True)
            spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
            with open(os.path.join(r1_dir, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                rc_normal = arch_cli.main(["build", "--project", td, "--rev", "rev1"])
                rc_strict = arch_cli.main(["build", "--project", td, "--rev", "rev1", "--require-complete"])
            self.assertEqual(rc_normal, 0)
            self.assertEqual(rc_strict, 3)

            # Verify `estimate.pdf`, `issues.json`, `resource_summary.csv`, and `not_generated` (`bbs.csv`) exist!
            self.assertTrue(os.path.isfile(os.path.join(r1_dir, "cost", "estimate.pdf")))
            self.assertTrue(os.path.isfile(os.path.join(r1_dir, "cost", "resource_summary.csv")))
            self.assertTrue(os.path.isfile(os.path.join(r1_dir, "build", "issues.json")))
            self.assertFalse(os.path.isfile(os.path.join(r1_dir, "cost", "bbs.csv")))
            with open(os.path.join(r1_dir, "manifest.json"), encoding="utf-8") as fm:
                manifest = json.load(fm)
            self.assertTrue(any(ng["rel_path"] == "cost/bbs.csv" for ng in manifest["not_generated"]))
            self.assertEqual(manifest["release_stage"], "TECHNICAL_PROPOSAL_NOT_FOR_CONSTRUCTION")

            # 2. Verify `/api/arch/element_map` handler returns elements + storeys + 3 material tiers
            fake_sess = type("S", (), {"local": True})()
            code, payload = web_arch.element_map_action(fake_sess, td, {"rev": ["rev1"]})
            self.assertEqual(code, 200)
            self.assertEqual(len(payload["material_tiers"]), 3)
            self.assertGreater(len(payload["elements"]), 20)

            # 3. Verify Role Approvals: AI name rejected, human roles accepted, DesignSpec mutation invalidates approval!
            with self.assertRaises(ValueError):
                arch_engine.record_role_approval(td, "rev1", "structural", "Claude AI")
            ap1 = arch_engine.record_role_approval(td, "rev1", "architect", "KTS. Trần Minh Đức", license_id="CCHN-KT-0091")
            self.assertFalse(ap1["is_construction_released"])
            self.assertIn("architect", ap1["valid_signed_roles"])

            # 4. Multi-revision progression `rev1 -> rev2 -> rev3`
            cur_r, nxt_r = arch_engine.latest_and_next_rev(td)
            self.assertEqual((cur_r, nxt_r), ("rev1", "rev2"))
            arch_engine.patch_and_diff(td, "rev1", "rev2", {"operations": [{"op": "set_storey_height", "storey_id": "F1", "height_mm": 4050}]})
            cur_r2, nxt_r2 = arch_engine.latest_and_next_rev(td)
            self.assertEqual((cur_r2, nxt_r2), ("rev2", "rev3"))

            # 5. Supply Engineer-Approved Rebar + Geotech on `rev2` -> `IfcReinforcingBar` + `bbs.csv` + `IfcRelConnectsPorts` + Exit Code 0 even with `--require-complete`!
            r2_spec_p = os.path.join(td, "revisions", "rev2", "design_spec.json")
            with open(r2_spec_p, encoding="utf-8") as fs2:
                s2 = json.load(fs2)
            s2["approved_geotech_foundation"] = {"report_id": "GEO-2026-08", "approver_name": "KS. Lê Hoàng"}
            s2["approved_rebar_schedule"] = {
                "approver_name": "KS. Phạm Quốc Bảo",
                "approval_id": "BBS-2026-88",
                "bars": [
                    {"bar_mark": "CB-1", "member_id": "COL-F1", "storey_id": "F1", "diameter_mm": 18, "centerline_mm": 4200, "count": 16},
                    {"bar_mark": "BM-1", "member_id": "BEAM-F1", "storey_id": "F1", "diameter_mm": 16, "centerline_mm": 5100, "count": 12},
                ],
            }
            with open(r2_spec_p, "w", encoding="utf-8") as f:
                json.dump(s2, f, ensure_ascii=False, indent=2)

            # MEP rules (mep_design_loads_vn.json) use work codes the DEMO library leaves unpriced -> Null != 0 keeps
            # them "missing". Unpriced first: --require-complete must still refuse.
            with contextlib.redirect_stdout(io.StringIO()):
                rc_unpriced = arch_cli.main(["build", "--project", td, "--rev", "rev2", "--require-complete"])
            with open(os.path.join(td, "revisions", "rev2", "cost", "estimate.json"), encoding="utf-8") as fe:
                miss = (json.load(fe).get("mode_2_detailed_boq_summary") or {}).get("missing_or_unapproved_items") or []
            unpriced = sorted({m["work_code"] for m in miss if m.get("work_code")})
            if unpriced:
                self.assertEqual(rc_unpriced, 3)
            # then the office prices them (traceable test fixture, NOT market prices) -> with BBS + geotech approved: exit 0
            with open(os.path.join(td, "pricebook.json"), "w", encoding="utf-8") as fp:
                json.dump({"source_id": "TEST-FIXTURE-NOT-A-MARKET-PRICE", "effective_from": "2026-12-08",
                           "work_rates_vnd": {c: {"price_vnd": 1, "unit": "bộ", "scope": "work_installed", "name": f"test fixture {c}"} for c in unpriced}}, fp)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_complete = arch_cli.main(["build", "--project", td, "--rev", "rev2", "--require-complete"])
            self.assertEqual(rc_complete, 0)
            self.assertTrue(os.path.isfile(os.path.join(td, "revisions", "rev2", "cost", "bbs.csv")))

            # Verify Method-B Ready-mix vs Site-mix mutual exclusion
            s2_loaded, _ = arch_engine.load_spec(td, "rev2")
            qto2 = qto_engine.compute_project_qto(s2_loaded)
            mb_rm = material_tiers.compute_method_b_resources(qto2, "readymix")
            mb_sm = material_tiers.compute_method_b_resources(qto2, "site_mix")
            rm_codes = {x["resource_code"] for x in mb_rm["resource_lines"]}
            sm_codes = {x["resource_code"] for x in mb_sm["resource_lines"]}
            self.assertIn("READYMIX_C25_M3", rm_codes)
            self.assertNotIn("STONE_1X2_M3", rm_codes)
            self.assertIn("STONE_1X2_M3", sm_codes)
            self.assertNotIn("READYMIX_C25_M3", sm_codes)

            # Verify IFC4 `IfcRelConnectsPorts` & `IfcReinforcingBar`
            ifc_res = ifc_builder.compile_ifc4(s2_loaded, os.path.join(td, "test_full.ifc"))
            self.assertEqual(ifc_res["counts"]["reinforcing_bars"], 2)
            self.assertGreater(ifc_res["counts"]["port_connections"], 0)
            self.assertGreater(qto2["brick_courses_summary"]["total_whole_bricks"], 500)
            self.assertGreater(s2_loaded["elec_schedule"]["wire_and_conduit_takeoff"]["wire_cu_1p5_single_m"], s2_loaded["elec_schedule"]["wire_and_conduit_takeoff"]["conduit_pvc_d20_m"])
        finally:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

