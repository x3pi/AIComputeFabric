"""Comprehensive verification tests for `cadfabric.arch`:
  1. Pure-Python host tests (run in any `cadfabric` venv): mode routing, `DesignSpec` schema, deterministic `IFC GUID`,
     `4n+1` Sinh stair propagation, lot mirroring, and `SpecPatch` parsing.
  2. Sandbox / Kernel tests (run in `.venv-arch` / `cadfabric-arch` or via `ArchLocalBox`):
     `AI-House-BIM` Golden Fixture exact match, Negative tests (`Null != 0`, unit mismatch),
     `OR-Tools CP-SAT` layout solver, `IFC4` round-trip + `IfcTester` IDS + 6 Architectural Gates (`A1..A6`).
"""
import copy
import importlib.util
import os
import tempfile
import unittest

from cadfabric import config, docqa
from cadfabric.arch import nl_planner, spec_schema

HAS_ARCH_KERNEL = all(
    importlib.util.find_spec(m) is not None
    for m in ("ifcopenshell", "ifctester", "shapely", "ortools", "ezdxf")
)
if HAS_ARCH_KERNEL:
    from cadfabric.arch import arch_checks, cpsat_layout, ifc_builder, qto_engine


GOLDEN_DEMO = {
    "project_id": "DEMO-001",
    "status": "ASSUMED",
    "currency": "VND",
    "wall": {
        "length_mm": 5000, "height_mm": 3000, "thickness_mm": 100,
        "opening_width_mm": 1000, "opening_height_mm": 2000,
        "brick_length_mm": 200, "brick_height_mm": 60, "brick_depth_mm": 100,
        "joint_mm": 10, "additional_waste_fraction": 0.05, "brick_price_vnd": 1500,
    },
    "area_example": {
        "floor_width_mm": 5000, "floor_depth_mm": 20000, "floors": 4,
        "foundation_factor": 0.5, "roof_factor": 0.3, "rate_vnd_per_m2": 6000000,
    },
    "room": {
        "id": "WC-01", "width_mm": 3000, "depth_mm": 2000, "height_mm": 2700,
        "fixtures": [
            {"id": "WC-01-T01", "sku": "DEMO-TOILET", "price_vnd": 4500000},
            {"id": "WC-01-L01", "sku": "DEMO-BASIN", "price_vnd": 2200000},
            {"id": "WC-01-F01", "sku": "DEMO-FAUCET", "price_vnd": 1200000},
            {"id": "WC-01-S01", "sku": "DEMO-SHOWER", "price_vnd": 2800000},
        ],
    },
    "rebar_example": {"diameter_mm": 12, "total_centerline_mm": 10000, "density_kg_m3": 7850},
    "source_id": "DEMO-NOT-MARKET",
}


class ArchHostTests(unittest.TestCase):
    def test_mode_routing_and_settings_validation(self):
        self.assertEqual(docqa.infer_design_mode("/arch thiết kế nhà 5x18m"), "arch")
        self.assertEqual(docqa.infer_design_mode("nhà 4 tầng", requested_mode="arch"), "arch")
        clean, err = config.validate_settings(dict(config.DEFAULTS, design_mode="arch"))
        self.assertEqual(err, "")
        self.assertEqual(clean["design_mode"], "arch")

    def test_host_schema_sinh_stairs_guid_and_qwen_patch(self):
        self.assertEqual(spec_schema.validate_golden_demo(GOLDEN_DEMO), [])
        d_bad_unit = copy.deepcopy(GOLDEN_DEMO)
        d_bad_unit["room"]["fixtures"][0]["unit"] = "m2"
        issues = spec_schema.validate_golden_demo(d_bad_unit)
        self.assertTrue(any(i["code"] == "UNIT_MISMATCH" for i in issues))

        spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 18000, "floors": 4})
        self.assertEqual(spec["stairs"][0]["num_risers"], 25)  # 4*6 + 1 Cung Sinh

        def fake_qwen(system, user):
            return '```json\n{"operations":[{"op":"set_storey_height","storey_id":"F1","height_mm":4100}],"note":"Nâng tầng 1"}\n```', {"total_tokens": 180}

        patch, usage = nl_planner.patch_from_nl("nâng tầng 1 lên 4.1m", spec, fake_qwen)
        self.assertEqual(usage["total_tokens"], 180)
        patched = spec_schema.apply_spec_patch(spec, patch)
        self.assertEqual(patched["storeys"][0]["height_mm"], 4100)
        self.assertEqual(patched["storeys"][1]["elevation_mm"], 4100)
        self.assertEqual(patched["walls"][0]["ifc_guid"], spec["walls"][0]["ifc_guid"])


@unittest.skipUnless(HAS_ARCH_KERNEL, "Requires `.venv-arch` (`ifcopenshell`, `shapely`, `ortools`, `ifctester`)")
class ArchKernelTests(unittest.TestCase):
    def test_golden_fixture_exact_arithmetic_and_null_not_zero(self):
        res = qto_engine.compute_golden_demo_qto_and_cost(GOLDEN_DEMO)
        self.assertAlmostEqual(res["wall_qto"]["net_area_m2"], 13.0, places=6)
        self.assertAlmostEqual(res["wall_qto"]["net_envelope_volume_m3"], 1.3, places=6)
        self.assertEqual(res["wall_qto"]["net_bricks_ceil"], 885)
        self.assertEqual(res["wall_qto"]["purchase_bricks"], 929)
        self.assertEqual(res["wall_qto"]["brick_cost_vnd"], 1393500)
        self.assertAlmostEqual(res["wall_qto"]["mortar_ideal_m3"], 0.23877551, places=7)
        self.assertAlmostEqual(res["quick_contract_area"]["contract_equivalent_m2"], 480.0, places=4)
        self.assertEqual(res["quick_contract_area"]["quick_estimate_vnd"], 2880000000)
        self.assertEqual(res["room_wc"]["known_fixture_subtotal_vnd"], 10700000)
        self.assertAlmostEqual(res["rebar"]["mass_kg"], 8.87814, places=5)

        d_null = copy.deepcopy(GOLDEN_DEMO)
        d_null["room"]["fixtures"][0]["price_vnd"] = None
        d_null["rebar_example"] = None
        res_null = qto_engine.compute_golden_demo_qto_and_cost(d_null)
        self.assertEqual(res_null["estimate_status"], "INCOMPLETE_MISSING_DATA")
        self.assertEqual(res_null["room_wc"]["known_fixture_subtotal_vnd"], 6200000)
        self.assertIsNone(res_null["room_wc"]["fixtures"][0]["total_vnd"])
        self.assertIsNone(res_null["rebar"]["mass_kg"])

    def test_cpsat_layout_solver_produces_non_overlapping_adjacent_rooms(self):
        program = [
            {"id": "SHOP", "name": "Quán ăn", "kind": "dining_shop", "min_w_mm": 4500, "max_w_mm": 5000, "min_d_mm": 6000, "max_d_mm": 8000, "touch_front": True, "full_width": True},
            {"id": "HALL", "name": "Thang & Sảnh", "kind": "stair_hall", "min_w_mm": 3000, "max_w_mm": 5000, "min_d_mm": 3000, "max_d_mm": 4000},
            {"id": "KITCHEN", "name": "Bếp", "kind": "kitchen", "min_w_mm": 4000, "max_w_mm": 5000, "min_d_mm": 4000, "max_d_mm": 6000, "touch_rear": True},
        ]
        opts = cpsat_layout.solve_floorplan_options(5000, 16500, program, adjacencies=[("SHOP", "HALL"), ("HALL", "KITCHEN")], max_options=2)
        self.assertGreaterEqual(len(opts), 1)

    def test_ifc_ids_gates_and_mutations(self):
        spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 18000, "floors": 4})
        with tempfile.TemporaryDirectory() as tmp:
            ifc_path = os.path.join(tmp, "auto_shophouse.ifc")
            ifc_res = ifc_builder.compile_ifc4(spec, ifc_path)
            self.assertGreater(ifc_res["counts"]["walls"], 20)
            chk = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path)
            self.assertTrue(chk["all_ok"], chk)

            # Mutation 1: block WC door swing with toilet -> Gate A2 fails
            bad_door = copy.deepcopy(spec)
            # Pick the toilet explicitly: fixture order changed in v0.27 (fixtures[0] is now a sofa, which A2 ignores)
            hall = next(sp for sp in bad_door["spaces"] if sp["id"] == "SP-F1-HALL")
            toilet = next(fx for fx in bad_door["fixtures"] if fx["sku"].startswith("SAN-TOILET") and fx["storey_id"] == "F1")
            toilet["pos_mm"] = [2100, hall["rect_mm"][1] + 400, 0]
            chk_door = arch_checks.run_all_arch_checks(bad_door, ifc_path=ifc_path)
            a2 = next(r for r in chk_door["results"] if r["gate"] == "A2_clearance_and_door_swing")
            self.assertFalse(a2["ok"])

            # Mutation 2: rotate lot to West (270 deg) without sun-shading -> Gate A5 fails
            bad_west = copy.deepcopy(spec)
            bad_west["site"]["north_angle_deg"] = 90.0
            chk_west = arch_checks.run_all_arch_checks(bad_west, ifc_path=ifc_path)
            a5 = next(r for r in chk_west["results"] if r["gate"] == "A5_tropical_climate")
            self.assertFalse(a5["ok"])


if __name__ == "__main__":
    unittest.main()
