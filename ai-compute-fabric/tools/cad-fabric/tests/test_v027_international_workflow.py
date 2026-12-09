"""v0.27.0 International Architect Workflow: high-rise core, computational optioneering,
LOD 350 CAD sheets and the 8-stage (S1..S8) scorecard.

Each positive check is paired with a mutation check so a gate that always passes is caught.
"""
import copy
import json
import os
import re
import tempfile
import unittest

from cadfabric.arch import nl_planner
from cadfabric.arch.arch_checks import run_all_arch_checks
from cadfabric.arch.cost_vn import estimate_project_cost
from cadfabric.arch.drawings_2d import generate_pdf_and_png_sheets, generate_smart_svg_floorplans
from cadfabric.arch.optioneering import (
    WORKFLOW_PROFILES,
    evaluate_design_option,
    resolve_workflow_profile,
    run_computational_optioneering,
)
from cadfabric.arch.qto_engine import compute_project_qto
from cadfabric.arch.stage_scorecard import write_stage_scorecard
from cadfabric.visual_judge import check_drawing_sheet_margins

TOWER_PARAMS = {
    "name": "Tòa nhà Văn phòng Quốc tế 12 tầng",
    "building_type": "office",
    "typology_id": "high_rise_tower",
    "width_mm": 20000,
    "depth_mm": 28000,
    "floors": 12,
}
FNB_PARAMS = {
    "name": "Nhà hàng Bánh Cuốn 4 tầng",
    "building_type": "restaurant",
    "width_mm": 5000,
    "depth_mm": 18000,
    "floors": 4,
}
ALL_GATES = {
    "A1_topology_and_circulation", "A2_clearance_and_door_swing", "A3_stair_and_headroom",
    "A4_site_envelope", "A5_tropical_climate", "A6_ifc_ids_and_mep_ports", "A8_structural_presize",
    "D1_fire_safety_egress", "D2_lightning_and_earthing", "D3_hvac_ventilation",
    "D4_plumbing_grease_pressure", "C1_cross_discipline_coordination", "H1_life_safety_occupancy", "P1_space_program", "X4_glazing_divisions",
}

_CACHE = {}


def _tower_spec():
    if "tower" not in _CACHE:
        _CACHE["tower"] = nl_planner.compile_building_program_to_spec(dict(TOWER_PARAMS))
    return copy.deepcopy(_CACHE["tower"])


def _fnb_optioneering():
    if "fnb_opt" not in _CACHE:
        _CACHE["fnb_opt"] = run_computational_optioneering(
            dict(FNB_PARAMS),
            compile_fn=nl_planner.compile_building_program_to_spec,
            profile=WORKFLOW_PROFILES["studio_pro"],
        )
    return _CACHE["fnb_opt"]


def _gates(chk):
    return {g["gate"]: g["ok"] for g in chk["results"]}


class TestHighRiseTower(unittest.TestCase):
    def test_profile_resolution(self):
        self.assertEqual(resolve_workflow_profile(TOWER_PARAMS, {"id": "high_rise_tower"})["id"], "international_highrise")
        self.assertEqual(resolve_workflow_profile(FNB_PARAMS, {"id": "fnb_shophouse"})["id"], "studio_pro")
        self.assertEqual(resolve_workflow_profile(FNB_PARAMS, {}, requested_profile="express")["id"], "express")

    def test_plan_compile_uses_sandbox_when_host_lacks_bim_stack(self):
        # Regression: `cadfabric arch plan` imported ifcopenshell in the CLI venv after the LLM step and crashed.
        import importlib.util
        from unittest import mock
        from cadfabric.arch import engine
        fake = {"spec": {"core_strategy": "central_highrise_core"}, "opt": {"winner_strategy": "central_highrise_core"}}
        real_find = importlib.util.find_spec
        with mock.patch.object(importlib.util, "find_spec", side_effect=lambda m, *a: None if m in ("ifcopenshell", "shapely") else real_find(m, *a)), \
                mock.patch.object(engine, "_run_in_sandbox", return_value=fake) as sb:
            spec, opt = nl_planner._compile_program_for_profile(dict(TOWER_PARAMS), None, WORKFLOW_PROFILES["international_highrise"])
        sb.assert_called_once()
        self.assertEqual(spec["core_strategy"], "central_highrise_core")
        self.assertEqual(opt["winner_strategy"], "central_highrise_core")

    def test_twelve_storey_office_from_llm_is_compiled_as_tower(self):
        # The LLM planner returned building_type "office" with no typology_id for the 12-storey brief
        plans = [{"name": f"Tầng {i}"} for i in range(1, 13)]
        spec = nl_planner.compile_building_program_to_spec(
            {"name": "Tòa nhà Văn phòng 12 tầng", "building_type": "office", "width_mm": 20000, "depth_mm": 28000, "storey_plans": plans})
        self.assertEqual(spec["typology_id"], "high_rise_tower")
        self.assertEqual(set(_gates(run_all_arch_checks(spec))), ALL_GATES)
        # Explicit typology is respected; a 6-storey office stays an office
        explicit = nl_planner.compile_building_program_to_spec(dict(TOWER_PARAMS, typology_id="office"))
        self.assertEqual(explicit["typology_id"], "office")
        low = nl_planner.compile_building_program_to_spec({"name": "VP 6 tầng", "building_type": "office", "width_mm": 8000, "depth_mm": 20000, "floors": 6})
        self.assertEqual(low["typology_id"], "office")

    def test_typology_keyword_needs_highrise_signal(self):
        from cadfabric.arch.typology_registry import resolve_typology
        tower_req = "Thiết kế tòa nhà văn phòng thương mại quốc tế 12 tầng hiện đại mặt kính Curtain Wall kích thước 20x28m"
        self.assertEqual(resolve_typology("", tower_req)["id"], "high_rise_tower")
        self.assertEqual(resolve_typology("", "Cao ốc văn phòng hạng A")["id"], "high_rise_tower")
        self.assertEqual(resolve_typology("", "Tòa nhà văn phòng công ty 6 tầng")["id"], "office")
        self.assertEqual(resolve_typology("", "Nhà hàng bánh cuốn 4 tầng 5x18m")["id"], "fnb_shophouse")

    def test_central_core_stairs_lifts_vestibule_shafts(self):
        spec = _tower_spec()
        self.assertEqual(spec["typology_id"], "high_rise_tower")
        self.assertEqual(spec["core_strategy"], "central_highrise_core")
        self.assertEqual(spec["workflow_profile"], "international_highrise")
        occ = [s["id"] for s in spec["storeys"] if not s.get("is_roof")]
        self.assertEqual(len(occ), 12)

        stairs_by = {}
        for st in spec["stairs"]:
            stairs_by.setdefault(st["storey_id"], set()).add(st["id"])
        # Stairs run Fn -> Fn+1 (same convention as every typology); the top floor is the landing.
        for sid in occ[:-1]:
            self.assertEqual(stairs_by.get(sid), {f"STAIR-{sid}-A", f"STAIR-{sid}-B"}, sid)

        lifts_by = {}
        for fx in spec["fixtures"]:
            lifts_by.setdefault(fx["storey_id"], set()).add(str(fx.get("sku")))
        space_ids = {sp["id"] for sp in spec["spaces"]}
        for sid in occ:
            self.assertIn("LIFT-PASSENGER-1000KG", lifts_by.get(sid, set()), sid)
            self.assertIn("LIFT-SERVICE-FIRE-1350KG", lifts_by.get(sid, set()), sid)
            self.assertIn(f"SP-{sid}-WC-VEST", space_ids, sid)

        shaft_ids = {sh["id"] for sh in spec["mep_shafts"]}
        self.assertTrue({"SHAFT-WET-01", "SHAFT-HVAC-01"}.issubset(shaft_ids))

    def test_all_gates_pass_and_nla_gfa(self):
        spec = _tower_spec()
        chk = run_all_arch_checks(spec)
        gates = _gates(chk)
        self.assertEqual(set(gates), ALL_GATES)
        self.assertTrue(all(gates.values()), [g for g, ok in gates.items() if not ok])
        self.assertTrue(chk["all_ok"])
        self.assertEqual(chk["passed"], chk["total"])
        ev = evaluate_design_option(spec, "Option_A", "central_highrise_core")
        self.assertGreaterEqual(ev["nla_gfa_ratio_pct"], 70.0)

    def test_mutation_tower_stair_without_floor_landing_fails_a2(self):
        spec = _tower_spec()
        for st in spec["stairs"]:
            x, y, w, d = st["rect_mm"]
            st["rect_mm"] = [x, y - 1000, w, d + 1000]  # pre-fix geometry: first tread 250mm from the door wall
        a2 = next(g for g in run_all_arch_checks(spec)["results"] if g["gate"].startswith("A2"))
        self.assertFalse(a2["ok"])

    def test_net_area_never_exceeds_gross_on_tower(self):
        # Regression: stair-well openings were deducted from GFA but still counted in NFA (100.7% on the tower)
        areas = compute_project_qto(_tower_spec())["areas"]
        self.assertLess(areas["net_usable_indoor_m2"], areas["gross_floor_area_m2"])

    def test_tower_mep_sheets_fit_the_paper(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = _tower_spec()
            chk = run_all_arch_checks(spec)
            qto = compute_project_qto(spec)
            pdf = generate_pdf_and_png_sheets(spec, qto, estimate_project_cost(spec, qto), chk, tmp)
            self.assertEqual(check_drawing_sheet_margins(pdf["sheet_pngs"]), [])

    def test_mutation_missing_booster_fails_d4(self):
        spec = _tower_spec()
        spec["subsystem_devices"] = [d for d in spec["subsystem_devices"] if d["kind"] != "BOOSTER_PUMP"]
        gates = _gates(run_all_arch_checks(spec))
        self.assertFalse(gates["D4_plumbing_grease_pressure"])

    def test_mutation_missing_fire_panel_fails_d1(self):
        spec = _tower_spec()
        spec["subsystem_devices"] = [d for d in spec["subsystem_devices"] if d["kind"] != "FACP_PANEL"]
        gates = _gates(run_all_arch_checks(spec))
        self.assertFalse(gates["D1_fire_safety_egress"])


class TestFnbOptioneering(unittest.TestCase):
    def test_three_core_strategies_with_cpsat(self):
        res = _fnb_optioneering()
        strategies = [c["core_strategy"] for c in res["candidates"]]
        self.assertEqual(strategies, ["split_core", "side_core", "rear_core"])
        for c in res["candidates"]:
            self.assertNotIn("error", c, c.get("error"))
            self.assertTrue(c["cpsat_verification"]["cpsat_feasible"], c["core_strategy"])
            self.assertIn("pareto_total_100", c["scores"])
        self.assertIn(res["winner_strategy"], strategies)

    def test_winner_spec_fnb_domain_gates(self):
        res = _fnb_optioneering()
        spec = res["winner_spec"]
        gates = _gates(run_all_arch_checks(spec))
        for g in ("D1_fire_safety_egress", "D3_hvac_ventilation", "D4_plumbing_grease_pressure"):
            self.assertTrue(gates.get(g), f"{g} missing or failed: {gates}")
        self.assertTrue(any(fx.get("sku") == "LIFT-DUMBWAITER-50KG" for fx in spec["fixtures"]))
        self.assertTrue(spec.get("has_wc_vestibule"))
        self.assertEqual(spec["optioneering_summary"]["candidates_tested"], 3)

    def test_front_room_doors_do_not_swing_over_stair_flights(self):
        spec = _fnb_optioneering()["winner_spec"]
        a2 = next(g for g in run_all_arch_checks(spec)["results"] if g["gate"].startswith("A2"))
        self.assertTrue(a2["ok"], a2["issues"])
        fronts = [o for o in spec["openings"] if o["id"].endswith(("-FRONT-DOOR", "-FRONT-RM"))]
        self.assertTrue(fronts)
        # Mutation: swing the front-room doors into the stair hall AND drop the floor-level landing (first tread
        # against the front partition) -> A2 must flag the stair flight
        bad = copy.deepcopy(spec)
        for o in bad["openings"]:
            if o["id"].endswith(("-FRONT-DOOR", "-FRONT-RM")):
                o["swing_dir"] = "in_pos"
        y_front = {w["storey_id"]: w["start_mm"][1] for w in bad["walls"] if w["id"].endswith("-FRONT-DIV")}
        for st in bad["stairs"]:
            if st["storey_id"] in y_front:
                st["rect_mm"][1] = y_front[st["storey_id"]] + 50
        a2_bad = next(g for g in run_all_arch_checks(bad)["results"] if g["gate"].startswith("A2"))
        self.assertFalse(a2_bad["ok"])
        self.assertTrue(any("vế bậc thang" in i for i in a2_bad["issues"]), a2_bad["issues"])

    def test_mutation_missing_grease_trap_fails_d4(self):
        spec = copy.deepcopy(_fnb_optioneering()["winner_spec"])
        spec["subsystem_devices"] = [d for d in spec["subsystem_devices"] if d["kind"] != "GREASE_TRAP"]
        self.assertFalse(_gates(run_all_arch_checks(spec))["D4_plumbing_grease_pressure"])


class TestLod350SheetsAndScorecard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rdir = os.path.join(cls.tmp.name, "rev1")
        cls.draw_dir = os.path.join(cls.rdir, "drawings")
        spec = copy.deepcopy(_fnb_optioneering()["winner_spec"])
        spec["revision"] = "rev1"
        cls.spec = spec
        cls.chk = run_all_arch_checks(spec)
        cls.qto = compute_project_qto(spec)
        cls.est = estimate_project_cost(spec, cls.qto)
        cls.svgs = generate_smart_svg_floorplans(spec, cls.draw_dir)
        cls.pdf = generate_pdf_and_png_sheets(spec, cls.qto, cls.est, cls.chk, cls.draw_dir)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_svg_floorplans_have_lod350_symbols(self):
        self.assertTrue(self.svgs)
        txt = ""
        for p in self.svgs:
            with open(p, encoding="utf-8") as f:
                txt += f.read()
        # Door swing arcs and fixture blocks are drawn as SVG paths / groups with element ids
        self.assertIn("<path", txt)
        self.assertRegex(txt, r"DINING|TABLE|dining", "no dining table blocks in floor plans")

    def test_sheets_have_no_margin_bleed(self):
        pngs = self.pdf["sheet_pngs"]
        self.assertGreaterEqual(len(pngs), 3)
        self.assertTrue(os.path.isfile(self.pdf["pdf_path"]))
        self.assertEqual(check_drawing_sheet_margins(pngs), [])

    def test_mutation_margin_checker_catches_bleed(self):
        from PIL import Image, ImageDraw
        bad = os.path.join(self.tmp.name, "bleed.png")
        img = Image.open(self.pdf["sheet_pngs"][0]).convert("RGB")
        ImageDraw.Draw(img).line([(0, 2), (300, 2)], fill=(0, 0, 0), width=3)
        img.save(bad)
        self.assertEqual(len(check_drawing_sheet_margins([bad])), 1)

    def test_stage_scorecard_files_and_eight_stages(self):
        res = write_stage_scorecard(self.rdir, self.spec, self.chk, self.qto, self.est, revision="rev1")
        jp = os.path.join(self.rdir, "build", "stage_scorecard.json")
        mp = os.path.join(self.rdir, "build", "Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md")
        self.assertEqual(res["json_path"], jp)
        self.assertEqual(res["markdown_path"], mp)
        with open(jp, encoding="utf-8") as f:
            sc = json.load(f)
        ids = [re.match(r"S\d", st["stage_name"]).group(0) for st in sc["stages"]]
        self.assertEqual(ids, [f"S{i}" for i in range(1, 9)])
        for st in sc["stages"]:
            self.assertTrue(0.0 <= float(st["score_100"]) <= 100.0, st)
        with open(mp, encoding="utf-8") as f:
            md = f.read()
        for i in range(1, 9):
            self.assertIn(f"S{i}", md)
        self.assertTrue(0.0 < float(sc["overall_score_100"]) <= 100.0)
        s5 = next(st for st in sc["stages"] if st["stage_name"].startswith("S5"))
        dom = [g["gate"][:2] for g in self.chk["results"] if g["gate"].startswith("D")]
        self.assertIn(f"{len(dom)} cổng chuyên ngành {', '.join(dom)}", s5["evidence"])

    def test_scorecard_command_runs_in_arch_sandbox_after_build(self):
        # Regression: with check_report.json present, the CLI used to import qto_engine in the host
        # venv (no shapely) and crash. It must always go through the arch sandbox.
        from unittest import mock
        from cadfabric.arch import engine
        proj = os.path.join(self.tmp.name, "proj")
        rdir = os.path.join(proj, "revisions", "rev1")
        os.makedirs(os.path.join(rdir, "build"))
        os.makedirs(os.path.join(rdir, "cost"))
        with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump(self.spec, f)
        with open(os.path.join(rdir, "build", "check_report.json"), "w", encoding="utf-8") as f:
            json.dump(self.chk, f)
        with open(os.path.join(rdir, "cost", "estimate.json"), "w", encoding="utf-8") as f:
            json.dump(self.est, f, default=str)
        with mock.patch.object(engine, "_run_in_sandbox", return_value={"ok": True}) as sb:
            self.assertEqual(engine.generate_project_scorecard(proj, rev="rev1"), {"ok": True})
        sb.assert_called_once()
        job = sb.call_args[0][1]
        self.assertEqual(job["chk"]["passed"], self.chk["passed"])


class TestStructuralPresize(unittest.TestCase):
    """Item 1: members are sized from loads (A = k*N/Rb, h >= L/12), and gate A8 re-checks them."""

    def test_tower_columns_grow_with_load_and_pass_a8(self):
        from cadfabric.arch.struct_presize import column_demands, verify_structural_presize
        spec = _tower_spec()
        dem = column_demands(spec)
        f1 = [c for c in spec["columns"] if c["storey_id"] == "F1"]
        f12 = [c for c in spec["columns"] if c["storey_id"] == "F12"]
        big = max(f1, key=lambda c: dem[c["id"]]["N_kN"])
        self.assertGreater(dem[big["id"]]["N_kN"], 4000.0)          # 12 storeys on ~42 m2 of floor each
        self.assertGreaterEqual(big["size_mm"][0] * big["size_mm"][1], dem[big["id"]]["A_req_mm2"])
        self.assertGreater(max(c["size_mm"][0] * c["size_mm"][1] for c in f1),
                           max(c["size_mm"][0] * c["size_mm"][1] for c in f12))  # tapers with height
        self.assertTrue(verify_structural_presize(spec)["ok"], verify_structural_presize(spec)["issues"][:3])
        long_beams = [b for b in spec["beams"] if abs(b["end_mm"][1] - b["start_mm"][1]) > 10000]
        self.assertTrue(long_beams)
        for b in long_beams:
            self.assertGreaterEqual(b["size_mm"][1], abs(b["end_mm"][1] - b["start_mm"][1]) / 12.0 - 1)  # h >= L/12
        self.assertTrue(all(c["center_mm"][0] - c["size_mm"][0] / 2 >= -1 and c["center_mm"][0] + c["size_mm"][0] / 2 <= 20001 for c in spec["columns"]))

    def test_tower_foundation_is_piled_and_reported(self):
        spec = _tower_spec()
        from cadfabric.arch.struct_builder import ensure_structural_framing
        from cadfabric.arch.struct_presize import presize_structure
        spec = presize_structure(ensure_structural_framing(spec))
        self.assertTrue(spec["footings"])
        self.assertTrue(all(f["foundation_type"] == "pile_cap" for f in spec["footings"]))
        self.assertTrue(all(f["piles"]["status"] == "REQUIRES_GEOTECH_AND_PILE_TEST" for f in spec["footings"]))
        rep = spec["structural_presize"]
        self.assertEqual(rep["assumptions"]["concrete"], "B30")
        self.assertIn("ASSUMED", rep["assumptions"]["status"])

    def test_presize_is_idempotent_and_reload_adds_no_duplicates(self):
        from collections import Counter
        from cadfabric.arch.struct_builder import ensure_structural_framing
        from cadfabric.arch.struct_presize import presize_structure
        once = presize_structure(ensure_structural_framing(_tower_spec()))
        twice = presize_structure(ensure_structural_framing(copy.deepcopy(once)))
        self.assertEqual([(c["id"], c["center_mm"], c["size_mm"]) for c in once["columns"]],
                         [(c["id"], c["center_mm"], c["size_mm"]) for c in twice["columns"]])
        self.assertEqual(max(Counter(c["id"] for c in twice["columns"]).values()), 1)
        self.assertEqual(max(Counter(b["id"] for b in twice["beams"]).values()), 1)
        estimate_project_cost(twice, compute_project_qto(twice))   # raised "duplicate charge" before the fix

    def test_engineer_sized_members_are_not_touched(self):
        from cadfabric.arch.struct_presize import presize_structure
        spec = _tower_spec()
        c0 = next(c for c in spec["columns"] if c["storey_id"] == "F1")
        c0["status"], c0["size_mm"] = "ENGINEER_VERIFIED", [800, 800]
        presize_structure(spec)
        self.assertEqual(c0["size_mm"], [800, 800])

    def test_mutation_undersized_column_fails_a8(self):
        from cadfabric.arch.struct_presize import verify_structural_presize
        spec = _tower_spec()
        col = next(c for c in spec["columns"] if c["storey_id"] == "F1" and c["size_mm"][0] >= 550)
        col["size_mm"] = [200, 300]
        g = verify_structural_presize(spec)
        self.assertFalse(g["ok"])
        self.assertTrue(any(col["id"] in i for i in g["issues"]))

    def test_mutation_shallow_long_beam_fails_a8(self):
        from cadfabric.arch.struct_presize import verify_structural_presize
        spec = _tower_spec()
        b = next(b for b in spec["beams"] if abs(b["end_mm"][1] - b["start_mm"][1]) > 10000)
        b["size_mm"] = [200, 450]
        g = verify_structural_presize(spec)
        self.assertFalse(g["ok"])
        self.assertTrue(any(b["id"] in i for i in g["issues"]))

    def test_narrow_lot_uses_piles_when_pads_would_touch(self):
        from cadfabric.arch.struct_builder import ensure_structural_framing
        from cadfabric.arch.struct_presize import presize_structure
        spec = presize_structure(ensure_structural_framing(nl_planner.compile_building_program_to_spec(dict(FNB_PARAMS))))
        rects = [f["rect_mm"] for f in spec["footings"]]
        self.assertTrue(all(f["foundation_type"] == "pile_cap" for f in spec["footings"]))
        self.assertEqual({f["piles"]["type"] for f in spec["footings"]}, {"pressed_250"})
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                gap_x = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]))
                gap_y = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]))
                self.assertTrue(gap_x > 0 or gap_y > 0, (a, b))


class TestTrueSheetScale(unittest.TestCase):
    """Item 2: every sheet prints the scale it really drew with, from the standard series."""

    @staticmethod
    def _assert_log_consistent(tc, log):
        from cadfabric.arch.sheet_scale import STD_DENOMS
        tc.assertTrue(log)
        for it in log:
            printed = {int(x) for x in re.findall(r"1:(\d+)", it["label"])}
            for den in it["drawn_denoms"]:
                tc.assertAlmostEqual(den, round(den), places=6, msg=it)
                tc.assertIn(int(round(den)), STD_DENOMS, it)
                tc.assertIn(int(round(den)), printed, f"{it['sheet']} prints {it['label']} but draws 1:{den}")

    def test_tower_sheets_true_scale_and_readable(self):
        spec = _tower_spec()
        spec["revision"] = "rev1"
        chk = run_all_arch_checks(spec)
        qto = compute_project_qto(spec)
        est = estimate_project_cost(spec, qto)
        with tempfile.TemporaryDirectory() as td:
            pdf = generate_pdf_and_png_sheets(spec, qto, est, chk, td)
            self._assert_log_consistent(self, pdf["sheet_scale_log"])
            by = {it["sheet"]: it for it in pdf["sheet_scale_log"]}
            self.assertLessEqual(max(by["KT-01"]["drawn_denoms"]), 200)   # was ~1:390 labelled "1:100"
            self.assertTrue(all(max(it["drawn_denoms"]) <= 200 for k, it in by.items() if k.startswith("KT-02")))
            self.assertEqual(check_drawing_sheet_margins(pdf["sheet_pngs"]), [])
            self.assertEqual(len(pdf["sheet_pngs"]), len(pdf["sheet_scale_log"]))   # no stale images

    def test_mutation_hardcoded_label_is_caught(self):
        log = [{"sheet": "KT-01", "label": "1:100", "drawn_denoms": [200.0]}]
        with self.assertRaises(AssertionError):
            self._assert_log_consistent(self, log)

    def test_snap_scale_never_enlarges(self):
        from cadfabric.arch.sheet_scale import PT_PER_MM, snap_scale
        for fit in (0.05, 0.0336, 0.01075, 0.0059, 0.0011):
            sc, den = snap_scale(fit)
            self.assertLessEqual(sc, fit + 1e-12)
            self.assertAlmostEqual(sc * den, PT_PER_MM)


class TestBlenderSceneBuildScales(unittest.TestCase):
    """The tower scene (~5k objects) hung >900 s because every `bpy.ops` primitive/light call re-evaluates the
    whole view layer (quadratic). Scene scripts must build through `blender_fastops` / `bpy.data` instead."""

    SCRIPTS = ("blender_arch.py", "blender_interior.py", os.path.join("archviz", "blender_archviz.py"))
    SLOW_OPS = re.compile(r"bpy\.ops\.(mesh\.primitive_\w+_add|object\.(light_add|shade_smooth|transform_apply))\s*\(")

    def test_scene_scripts_do_not_call_quadratic_bpy_ops(self):
        arch_dir = os.path.dirname(nl_planner.__file__)
        for rel in self.SCRIPTS:
            with open(os.path.join(arch_dir, rel), encoding="utf-8") as f:
                code = "\n".join(ln for ln in f.read().splitlines() if not ln.lstrip().startswith(("#", "`")))
            self.assertEqual(self.SLOW_OPS.findall(code), [], rel)

    def test_guard_regex_catches_a_reintroduced_operator(self):
        self.assertTrue(self.SLOW_OPS.search("    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))"))
        self.assertTrue(self.SLOW_OPS.search("bpy.ops.object.light_add(type='POINT')"))
        self.assertFalse(self.SLOW_OPS.search("_fops.primitive_cube_add(size=1.0)"))


if __name__ == "__main__":
    unittest.main()


class TestCrossDisciplineCoordination(unittest.TestCase):
    """Round 1: columns never run through glazing/doors; clear height under the deepest beam is checked."""

    def test_tower_columns_set_back_behind_glazing(self):
        from cadfabric.arch.coordination import column_opening_clashes
        spec = _tower_spec()
        self.assertEqual(column_opening_clashes(spec), [])
        self.assertTrue(spec["structural_presize"]["facade_setbacks"])  # the fix really ran on the tower
        self.assertTrue(_gates(run_all_arch_checks(spec))["C1_cross_discipline_coordination"])

    def test_mutation_column_back_in_window_fails_c1(self):
        spec = _tower_spec()
        col = next(c for c in spec["columns"] if c.get("set_back_behind", "").startswith("W-"))
        op = next(o for o in spec["openings"] if o["id"] == col["set_back_behind"] and o["storey_id"] == col["storey_id"])
        wall = next(w for w in spec["walls"] if w["id"] == op["host_wall_id"])
        from cadfabric.arch.coordination import opening_rect
        x0, y0, x1, y1 = opening_rect(op, wall)
        col["center_mm"] = [int((x0 + x1) / 2), int((y0 + y1) / 2)]
        g = next(r for r in run_all_arch_checks(spec)["results"] if r["gate"] == "C1_cross_discipline_coordination")
        self.assertFalse(g["ok"])
        self.assertTrue(any(col["id"] in i for i in g["issues"]))

    def test_mutation_low_storey_under_deep_beam_fails_c1(self):
        from cadfabric.arch.coordination import verify_coordination
        spec = _tower_spec()
        st = next(s for s in spec["storeys"] if s["id"] == "F5")
        st["height_mm"] = 3000 - 400  # 2.6 m storey with ~900 deep beams -> < 2.4 m clear
        self.assertFalse(verify_coordination(spec)["ok"])


class TestLifeSafety(unittest.TestCase):
    """Round 1: high-rise (fire height > 28 m) provisions and WC count by occupant load."""

    def test_tower_provisions_and_gate(self):
        from cadfabric.arch import life_safety as L
        spec = _tower_spec()
        self.assertGreater(L.fire_height_m(spec), 28.0)
        self.assertEqual(spec["life_safety_strategy"]["status"], "REQUIRES_FIRE_ENGINEER")
        self.assertTrue(L.verify_life_safety(spec)["ok"], L.verify_life_safety(spec)["issues"])
        loads = L.occupant_load(spec)
        toilets = {}
        for f in spec["fixtures"]:
            if "TOILET" in f["sku"]:
                toilets[f["storey_id"]] = toilets.get(f["storey_id"], 0) + 1
        for sid, people in loads.items():
            self.assertGreaterEqual(toilets.get(sid, 0), L.wc_required(people), sid)
        a2 = next(r for r in run_all_arch_checks(spec)["results"] if r["gate"] == "A2_clearance_and_door_swing")
        self.assertTrue(a2["ok"], a2["issues"][:3])  # added pans stay out of door swings

    def test_mutations_fail_h1(self):
        from cadfabric.arch import life_safety as L
        base = _tower_spec()
        m1 = copy.deepcopy(base)
        m1["stairs"][0].pop("smoke_protection")
        m2 = copy.deepcopy(base)
        for f in m2["fixtures"]:
            f.pop("fire_fighting_lift", None)
        m3 = copy.deepcopy(base)
        m3["fixtures"] = [f for f in m3["fixtures"] if not (f["storey_id"] == "F5" and "TOILET" in f["sku"] and f["id"] != "FX-F5-WC-T")]
        m4 = copy.deepcopy(base)
        m4["life_safety_strategy"].pop("sprinklers")
        for m in (m1, m2, m3, m4):
            self.assertFalse(L.verify_life_safety(m)["ok"])

    def test_idempotent_and_low_rise_untouched(self):
        from cadfabric.arch import life_safety as L
        spec = _tower_spec()
        n = len(spec["fixtures"])
        L.apply_life_safety_provisions(spec)
        self.assertEqual(len(spec["fixtures"]), n)
        fnb = nl_planner.compile_building_program_to_spec(dict(FNB_PARAMS))
        self.assertNotIn("life_safety_strategy", fnb)
        self.assertNotIn("H1_life_safety_occupancy", _gates(run_all_arch_checks(fnb)))


class TestDesignProcessRaci(unittest.TestCase):
    """Round 1: professional process with roles; status only from evidence, humans sign."""

    def _proc(self, td, approvals=None, options=None):
        from cadfabric.arch.design_process import evaluate_design_process
        spec = _tower_spec()
        os.makedirs(os.path.join(td, "cost"), exist_ok=True)
        with open(os.path.join(td, "design_spec.json"), "w") as f:
            json.dump({"x": 1}, f)
        with open(os.path.join(td, "cost", "estimate.json"), "w") as f:
            json.dump({}, f)
        if options is not None:
            with open(os.path.join(td, "options_comparison.json"), "w") as f:
                json.dump(options, f)
        return evaluate_design_process(td, spec, run_all_arch_checks(spec), approvals=approvals)

    def test_every_step_has_roles_and_humans_are_accountable(self):
        from cadfabric.arch.design_process import ROLES, STEPS
        for st in STEPS:
            self.assertIn(st[3], ROLES)
            self.assertEqual(ROLES[st[4]][2], "human", st[0])  # accountable is always a person

    def test_unsigned_never_complete_and_missing_geotech_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._proc(td)
            by = {s["id"]: s for s in p["steps"]}
            self.assertEqual(by["S0.2"]["status"], "THIẾU_DỮ_LIỆU")
            self.assertEqual(by["S2.2"]["status"], "MÁY_XONG_CHỜ_KÝ")
            self.assertEqual(by["S4.2"]["status"], "CHỜ_NGƯỜI")
            self.assertEqual(p["current_stage"], "G0")
            self.assertTrue(all(s["status"] != "HOÀN THÀNH" for s in p["stages"]))

    def test_signature_only_counts_for_current_hash(self):
        ok = {"current_spec_sha256": "abc", "approvals": {"structural": {"spec_sha256": "abc"}}}
        stale = {"current_spec_sha256": "abc", "approvals": {"structural": {"spec_sha256": "old"}}}
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual({s["id"]: s for s in self._proc(td, ok)["steps"]}["S2.2"]["status"], "ĐÃ_KÝ")
            self.assertEqual({s["id"]: s for s in self._proc(td, stale)["steps"]}["S2.2"]["status"], "MÁY_XONG_CHỜ_KÝ")

    def test_relabelled_identical_options_are_not_options(self):
        same = {"gfa_m2": 6720, "nla_m2": 4869.9, "front_hall_f1_m2": 208.7, "dining_seat_capacity": 128}
        with tempfile.TemporaryDirectory() as td:
            p = self._proc(td, options={"candidates": [dict(same, option_id=k) for k in "ABC"]})
            self.assertEqual({s["id"]: s for s in p["steps"]}["S1.2"]["status"], "THIẾU_ĐẦU_RA")
        with tempfile.TemporaryDirectory() as td:
            p = self._proc(td, options={"candidates": [dict(same, option_id="A"), dict(same, option_id="B", nla_m2=4500)]})
            self.assertNotEqual({s["id"]: s for s in p["steps"]}["S1.2"]["status"], "THIẾU_ĐẦU_RA")


class TestKcScheduleFromModel(unittest.TestCase):
    def test_schedule_reports_presized_members(self):
        from cadfabric.arch.drawings_mep_struct import kc_schedule_rows
        spec = _tower_spec()
        txt = " ".join(" ".join(r) for r in kc_schedule_rows(spec))
        big = max(spec["columns"], key=lambda c: c["size_mm"][0] * c["size_mm"][1])["size_mm"]
        deep = max(b["size_mm"][1] for b in spec["beams"])
        self.assertIn(f"{big[0]}×{big[1]}", txt)
        self.assertIn(f"×{deep}", txt)
        self.assertNotIn("[ĐÃ ĐO]", txt)  # sizes are presized assumptions, never "measured"


class TestStructuralGridOptions(unittest.TestCase):
    """Round 2: tower options differ for real (grid), not by label."""

    def test_short_span_is_a_real_alternative(self):
        from cadfabric.arch.coordination import storey_clear_heights
        long_ = _tower_spec()
        short = nl_planner.compile_building_program_to_spec(dict(TOWER_PARAMS, structural_grid="short_span"))
        self.assertEqual(len(short["grids"]["y_axes"]), len(long_["grids"]["y_axes"]) + 2)
        deep = lambda s: max(b["size_mm"][1] for b in s["beams"])
        self.assertLess(deep(short), deep(long_))
        clear = lambda s: min(h["clear_under_beam_mm"] for h in storey_clear_heights(s) if h["deepest_beam_mm"])
        self.assertGreater(clear(short), clear(long_))
        gates = _gates(run_all_arch_checks(short))
        self.assertTrue(all(gates.values()), [g for g, ok in gates.items() if not ok])


class TestHonestScorecard(unittest.TestCase):
    """Round 2: the machine's self-score never claims to beat an architect and never hides missing sign-off."""

    def _sc(self, options=None, approvals=None):
        from cadfabric.arch.stage_scorecard import evaluate_8_stage_scorecard
        spec = _tower_spec()
        chk = run_all_arch_checks(spec)
        qto = compute_project_qto(spec)
        return evaluate_8_stage_scorecard(spec, chk, qto, estimate_project_cost(spec, qto), options_data=options, approvals=approvals)

    def test_labels_neutral_and_unsigned_is_draft(self):
        sc = self._sc()
        txt = json.dumps(sc, ensure_ascii=False)
        self.assertNotIn("VƯỢT KTS", txt)
        self.assertIn("CHƯA KÝ", sc["overall_status"])
        signed = {"is_construction_released": True, "current_spec_sha256": "x"}
        self.assertNotIn("CHƯA KÝ", self._sc(approvals=signed)["overall_status"])

    def test_s4_credits_only_distinct_options(self):
        same = {"gfa_m2": 6720, "nla_m2": 4869.9, "front_hall_f1_m2": 208.7, "dining_seat_capacity": 128, "scores": {"pareto_total_100": 93}}
        s4 = lambda sc: next(s for s in sc["stages"] if s["stage_id"].startswith("S4"))["score_100"]
        relabel = {"winner_option_id": "A", "candidates": [dict(same, option_id=k) for k in "ABC"]}
        real = {"winner_option_id": "A", "candidates": [dict(same, option_id="A", structure={"columns_per_typical_floor": 20, "frame_concrete_m3": 714}),
                                                         dict(same, option_id="B", structure={"columns_per_typical_floor": 30, "frame_concrete_m3": 470})]}
        self.assertLess(s4(self._sc(relabel)), 60)
        self.assertGreater(s4(self._sc(real)), s4(self._sc(relabel)))


def _routed(spec):
    from cadfabric.arch.elec_router import route_building_electrical
    return route_building_electrical(spec)


class TestMepDesignLoads(unittest.TestCase):
    """Round 3: lighting/cooling/feeders sized from the rule library, for any typology (no per-project numbers)."""

    def test_tower_office_lit_and_cooled_to_rules(self):
        from cadfabric.arch.mep_loads import verify_mep_loads
        spec = _routed(_tower_spec())
        g = verify_mep_loads(spec)
        self.assertTrue(g["ok"], g["issues"][:3])
        self.assertTrue(_gates(run_all_arch_checks(spec))["M1_mep_design_loads"])
        msb = spec["elec_schedule"]
        self.assertGreater(msb["design_current_3p_a"], 160)  # the old ladder capped at 160 A
        self.assertTrue(msb["msb_main_breaker"].startswith(("MCCB", "ACB")))

    def test_rules_not_code_drive_the_design(self):
        base = _routed(_tower_spec())
        hi = _tower_spec()
        hi["mep_design_overrides"] = {"uses": {"office": {"lux": 750}}}
        hi = _routed(hi)
        n = lambda s: sum(1 for d in s["elec_devices"] if d["kind"] == "LED_DOWNLIGHT")
        self.assertGreater(n(hi), n(base))
        cold = _tower_spec()
        cold["mep_design_overrides"] = {"uses": {"office": {"cooling_w_m2": 0}}}
        cold = _routed(cold)
        ac = lambda s: sum(1 for d in s["elec_devices"] if d["kind"] == "AC_INVERTER")
        self.assertLess(ac(cold), ac(base))

    def test_mutations_fail_m1(self):
        from cadfabric.arch.mep_loads import verify_mep_loads
        spec = _routed(_tower_spec())
        sid = next(sp["id"] for sp in spec["spaces"] if sp["id"].endswith("F5-FRONT"))
        m1 = copy.deepcopy(spec)
        lights = [d for d in m1["elec_devices"] if d["space_id"] == sid and d["kind"] == "LED_DOWNLIGHT"]
        drop = {d["id"] for d in lights[: len(lights) // 2]}
        m1["elec_devices"] = [d for d in m1["elec_devices"] if d["id"] not in drop]
        m2 = copy.deepcopy(spec)
        m2["elec_devices"] = [d for d in m2["elec_devices"] if not (d["space_id"] == sid and d["kind"] == "AC_INVERTER")][:]
        acs = [d for d in spec["elec_devices"] if d["space_id"] == sid and d["kind"] == "AC_INVERTER"]
        m2["elec_devices"].append(acs[0])  # one unit left for a ~200 m² office zone
        for m in (m1, m2):
            self.assertFalse(verify_mep_loads(m)["ok"])

    def test_classification_leading_word_and_locked_kinds(self):
        from cadfabric.arch.lib_store import load_mep_design_loads
        from cadfabric.arch.mep_loads import classify_use
        R = load_mep_design_loads()
        sp = lambda name, kind="living": {"name": name, "kind": kind}
        s = {"typology_id": "villa"}
        self.assertEqual(classify_use(sp("Phòng khách liên thông Bếp ăn, mở ra sảnh đón"), s, R), "living")
        self.assertEqual(classify_use(sp("Bếp & Phòng ăn gia đình", "kitchen_dining"), s, R), "dining")
        self.assertEqual(classify_use(sp("Sảnh thang T1", "stair_hall"), s, R), "circulation")
        self.assertEqual(classify_use(sp("Khối văn phòng doanh nghiệp FDI"), s, R), "office")
        self.assertEqual(classify_use(dict(sp("Pantry nhân viên"), use="office"), s, R), "office")

    def test_feeder_sizing_from_tables(self):
        from cadfabric.arch.lib_store import load_mep_design_loads
        from cadfabric.arch.mep_loads import size_feeder
        R = load_mep_design_loads()
        small = size_feeder(5.0, R)
        self.assertEqual(small["phases"], 1)
        self.assertTrue(small["breaker"].startswith("MCB"))
        big = size_feeder(450.0, R, force_3p=True)
        self.assertTrue(big["breaker"].startswith("ACB"))
        self.assertGreater(big["parallel_runs"], 1)
        amp = {float(k): float(v) for k, v in R["electrical_distribution"]["cable_cu_xlpe_ampacity_a"].items()}
        for fd in (small, big, size_feeder(60.0, R), size_feeder(180.0, R)):
            sec = float(re.search(r"x([\d.]+)\+E", fd["cable"]).group(1))
            self.assertGreaterEqual(fd["parallel_runs"] * amp[sec], fd["breaker_a"], fd)  # cable protected by breaker
            smaller = [k for k in amp if k < sec]
            if smaller:
                self.assertLess(fd["parallel_runs"] * amp[max(smaller)], fd["breaker_a"], fd)  # and not oversized
        std = {float(k) for k in R["electrical_distribution"]["cable_cu_xlpe_ampacity_a"]}
        pe = float(re.search(r"\+E([\d.]+)", big["cable"]).group(1))
        self.assertIn(pe, std)

    def test_exhaust_fan_not_billed_as_downlight(self):
        spec = _routed(_tower_spec())
        fans = [d for d in spec["elec_devices"] if d["kind"] == "EXHAUST_FAN"]
        self.assertTrue(fans)
        self.assertTrue(all(d["work_code"] != "ELEC_LED_DOWNLIGHT_PC" for d in fans))


class TestSpaceProgram(unittest.TestCase):
    def test_oversized_pantry_is_caught_and_use_override_resolves(self):
        from cadfabric.arch.mep_loads import verify_space_program
        spec = _tower_spec()
        rear = next(sp for sp in spec["spaces"] if sp["id"].endswith("F5-REAR"))
        rear["name"] = "Pantry nhân viên & Kho hồ sơ"
        rear.pop("use", None)
        self.assertFalse(verify_space_program(spec)["ok"])
        rear["use"] = "office"
        self.assertTrue(verify_space_program(spec)["ok"])

    def test_fnb_kitchen_exempt(self):
        from cadfabric.arch.mep_loads import verify_space_program
        fnb = nl_planner.compile_building_program_to_spec(dict(FNB_PARAMS))
        self.assertTrue(verify_space_program(fnb)["ok"], verify_space_program(fnb)["issues"])


    def test_scope_is_data_residential_kitchen_is_a_main_room(self):
        from cadfabric.arch.mep_loads import verify_space_program
        villa = nl_planner.compile_building_program_to_spec({
            "name": "Biệt thự", "building_type": "villa", "width_mm": 8000, "depth_mm": 16000, "floors": 2,
            "storey_plans": [{"name": "Tầng 1 - Phòng Khách & Bếp", "height_mm": 3800, "facade_zone": "flush",
                              "front_furniture": "living_lounge", "rear_furniture": "family_kitchen", "wc_count": 1}]})
        self.assertTrue(verify_space_program(villa)["ok"])
        villa["mep_design_overrides"] = {"program_checks": {"applies_to_typologies": ["villa"]}}
        self.assertFalse(verify_space_program(villa)["ok"])  # a company can widen the scope without code


class TestEngineeringRulesAreData(unittest.TestCase):
    """Presize / life-safety / coordination numbers come from engineering_presize_vn.json, overridable per project."""

    def test_overrides_change_the_design(self):
        from cadfabric.arch import life_safety as L
        from cadfabric.arch.coordination import verify_coordination
        from cadfabric.arch.struct_presize import presize_structure
        from cadfabric.arch.struct_builder import ensure_structural_framing
        params = dict(TOWER_PARAMS)
        base = nl_planner.compile_building_program_to_spec(params)
        heavy_src = nl_planner.compile_building_program_to_spec(params)
        heavy_src["engineering_overrides"] = {"structure": {"q_floor_kN_m2_by_use": {"office": 18.0}}}
        for c in heavy_src["columns"]:
            c["size_mm"] = [200, 300]
        heavy = presize_structure(ensure_structural_framing(heavy_src))
        area = lambda s: sum(c["size_mm"][0] * c["size_mm"][1] for c in s["columns"])
        self.assertGreater(area(heavy), area(base))
        self.assertEqual(heavy["structural_presize"]["assumptions"]["q_floor_kN_m2"], 18.0)

        wc = copy.deepcopy(base)
        wc["engineering_overrides"] = {"life_safety": {"people_per_wc": 10}}
        self.assertFalse(L.verify_life_safety(wc)["ok"])  # stricter company rule -> current WCs not enough
        n0 = sum(1 for f in wc["fixtures"] if "TOILET" in f["sku"])
        L.apply_life_safety_provisions(wc)
        self.assertGreater(sum(1 for f in wc["fixtures"] if "TOILET" in f["sku"]), n0)  # room filled further
        # the 2.75 m WC room cannot hold 5 pans clear of the door swing: reported, never faked
        self.assertTrue(wc["life_safety_strategy"]["wc_shortfall"])
        self.assertFalse(L.verify_life_safety(wc)["ok"])

        tall = copy.deepcopy(base)
        tall["engineering_overrides"] = {"coordination": {"min_clear_under_beam_mm": 3600}}
        self.assertFalse(verify_coordination(tall)["ok"])
        self.assertTrue(verify_coordination(base)["ok"])


class TestMainInteriorView(unittest.TestCase):
    """Main interior shot follows the building's programme; names and numbers are data."""

    def test_view_follows_programme_and_overrides(self):
        from cadfabric.arch.render_views import main_interior_view
        tower = _tower_spec()
        v = main_interior_view(tower)
        self.assertEqual(v["use"], "office")
        self.assertEqual(v["id"], "05_interior_office_floor.png")
        sp = next(s for s in tower["spaces"] if s["id"] == v["space_id"])
        self.assertTrue(sp["rect_mm"][0] <= v["location_mm"][0] <= sp["rect_mm"][0] + sp["rect_mm"][2])  # camera inside the room
        fnb = nl_planner.compile_building_program_to_spec(dict(FNB_PARAMS))
        self.assertEqual(main_interior_view(fnb)["id"], "05_interior_restaurant_hall.png")  # legacy name kept for F&B
        tower["render_view_overrides"] = {"main_interior": {"main_use_by_typology": {"high_rise_tower": "meeting"}}}
        self.assertEqual(main_interior_view(tower)["use"], "meeting")

    def test_consumers_find_any_use_based_name(self):
        from cadfabric.arch.render_views import find_main_interior_render
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "05_interior_office_floor.png"), "wb").close()
            self.assertTrue(find_main_interior_render(d).endswith("05_interior_office_floor.png"))


class TestWcCoreExpansionProposal(unittest.TestCase):
    """Too-small WC core -> a checked SpecPatch proposal (lead architect applies it), never stairs, never auto-applied."""

    def test_proposal_fixes_shortfall_without_touching_stairs(self):
        from cadfabric.arch import life_safety as L
        from cadfabric.arch.spec_schema import apply_spec_patch
        spec = _tower_spec()
        spec["engineering_overrides"] = {"life_safety": {"people_per_wc": 10}}
        L.apply_life_safety_provisions(spec)
        self.assertTrue(spec["life_safety_strategy"]["wc_shortfall"])
        before = json.dumps(spec["spaces"], sort_keys=True)
        prop = L.propose_wc_core_expansion(spec)
        self.assertEqual(json.dumps(spec["spaces"], sort_keys=True), before)  # proposal only
        self.assertTrue(prop["operations"])
        self.assertTrue(all(v["result"] == "PROPOSED" for v in prop["storeys"].values()), prop["storeys"])
        stair_space_ids = {sp["id"] for sp in spec["spaces"] for st in spec.get("stairs") or []
                           if st["storey_id"] == sp["storey_id"] and L._overlap(L._rect_box(sp["rect_mm"]), L._rect_box(st["rect_mm"]))}
        touched = {op["target_id"] for op in prop["operations"]}
        self.assertFalse(touched & stair_space_ids)
        self.assertEqual(prop["checks_after_trial_failed"], [])
        applied = apply_spec_patch(copy.deepcopy(spec), {"operations": prop["operations"]})
        L.apply_life_safety_provisions(applied)
        self.assertTrue(L.verify_life_safety(applied)["ok"], L.verify_life_safety(applied)["issues"][:3])
        for sp in applied["spaces"]:  # every space is still a valid rectangle
            self.assertGreater(sp["rect_mm"][2], 0)
            self.assertGreater(sp["rect_mm"][3], 0)

    def test_never_takes_a_stair_core_or_breaks_a_rectangle(self):
        from cadfabric.arch import life_safety as L
        spec = _tower_spec()
        # lifts keep the lift hall clear -> the only other neighbours are the escape stair and the 19.6 m office
        spec["engineering_overrides"] = {"life_safety": {"people_per_wc": 10, "wc_expansion": {"keep_clear_margin_mm": 99999}}}
        L.apply_life_safety_provisions(spec)
        prop = L.propose_wc_core_expansion(spec)
        self.assertFalse(prop["operations"])
        for v in prop["storeys"].values():
            txt = " | ".join(v["reasons"])
            self.assertIn("thang bộ", txt)
            self.assertIn("không còn chữ nhật", txt)

    def test_no_rectangular_option_is_reported_not_faked(self):
        from cadfabric.arch import life_safety as L
        spec = _tower_spec()
        spec["engineering_overrides"] = {"life_safety": {"people_per_wc": 10, "wc_expansion": {"max_take_mm": 100}}}
        L.apply_life_safety_provisions(spec)
        prop = L.propose_wc_core_expansion(spec)
        self.assertFalse(prop["operations"])
        self.assertTrue(all(v["result"] == "NO_RECTANGULAR_OPTION" and v["reasons"] for v in prop["storeys"].values()))


class TestHumanDataIntake(unittest.TestCase):
    """Company prices and the geotech report: templates from real gaps, provenance required, never guessed."""

    def _est(self, spec, pricebook=None):
        qto = compute_project_qto(spec, pricebook_path=pricebook)
        return estimate_project_cost(spec, qto, pricebook_path=pricebook)

    def test_price_template_then_company_prices_close_the_gaps(self):
        from cadfabric.arch.inputs_intake import price_template_from_estimate
        spec = _routed(_tower_spec())
        est = self._est(spec)
        tpl = price_template_from_estimate(est)
        missing = {m["work_code"] for m in est["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]}
        self.assertEqual(set(tpl["work_rates_vnd"]) | set(tpl["_cho_ky_su_khong_phai_gia"]), missing)
        self.assertIn("STRUCTURAL_REBAR_UNSPECIFIED", tpl["_cho_ky_su_khong_phai_gia"])  # engineer item, not a price
        self.assertTrue(all(r["price_vnd"] is None for r in tpl["work_rates_vnd"].values()))
        self.assertFalse(any("tầng" in r["name"] for r in tpl["work_rates_vnd"].values()))
        codes = sorted(tpl["work_rates_vnd"])
        self.assertGreaterEqual(len(codes), 2)
        self.assertIn("HVAC_AC_CASSETTE_48K_SET", codes)  # one code per AC size: sizes are priced separately
        with tempfile.TemporaryDirectory() as d:
            pb = os.path.join(d, "pricebook.json")
            filled = copy.deepcopy(tpl)
            filled["work_rates_vnd"][codes[0]]["price_vnd"] = 1000000
            with open(pb, "w", encoding="utf-8") as f:
                json.dump(filled, f, ensure_ascii=False)
            with self.assertRaises(ValueError):  # a price without source / date is refused
                self._est(spec, pb)
            filled["source_id"], filled["effective_from"] = "TEST-QUOTE-001", "2026-12-08"
            filled["work_rates_vnd"]["ELEC_LED_DOWNLIGHT_PC"] = {"unit": "bộ", "price_vnd": None, "scope": "work_installed", "name": "x"}
            with open(pb, "w", encoding="utf-8") as f:
                json.dump(filled, f, ensure_ascii=False)
            est2 = self._est(spec, pb)
            miss2 = {m["work_code"] for m in est2["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]}
            self.assertNotIn(codes[0], miss2)              # priced row closed
            self.assertTrue(set(codes[1:]) <= miss2)        # blank rows stay Null
            self.assertNotIn("ELEC_LED_DOWNLIGHT_PC", miss2)  # a blank row never erases a base price
            from cadfabric.arch.engine import project_pricebook
            self.assertEqual(project_pricebook(d), pb)
            self.assertEqual(project_pricebook(d, "/x.json"), "/x.json")

    def test_geotech_report_enters_as_revision_and_drives_foundations(self):
        from cadfabric.arch.design_process import evaluate_design_process
        from cadfabric.arch.spec_schema import apply_spec_patch
        from cadfabric.arch.struct_presize import presize_structure
        spec = nl_planner.compile_building_program_to_spec(dict(FNB_PARAMS))
        with self.assertRaises(ValueError):
            apply_spec_patch(copy.deepcopy(spec), {"operations": [{"op": "set_geotech", "geotech": {"soil_allowable_kPa": 150}}]})
        with self.assertRaises(ValueError):
            apply_spec_patch(copy.deepcopy(spec), {"operations": [{"op": "set_geotech", "geotech": {
                "report_id": "R", "issued_by": "X", "issue_date": "2026-12-08", "soil_allowable_kPa": 5000}}]})
        g = {"report_id": "TEST-ONLY", "issued_by": "test", "issue_date": "2026-12-08", "soil_allowable_kPa": 150,
             "pile_working_load_kN": {"pressed_250": 200, "bored_D500": 900}}
        new = presize_structure(apply_spec_patch(copy.deepcopy(spec), {"operations": [{"op": "set_geotech", "geotech": g}]}))
        piles = lambda s: sum((f.get("piles") or {}).get("count", 0) for f in s["footings"])
        self.assertGreater(piles(new), piles(spec))  # weaker piles from the report -> more piles
        self.assertEqual(new["structural_presize"]["assumptions"]["soil_allowable_kPa"], 150.0)
        villa = nl_planner.compile_building_program_to_spec({"name": "Biệt thự", "building_type": "villa", "width_mm": 16000, "depth_mm": 14000, "floors": 2})
        soft = presize_structure(apply_spec_patch(copy.deepcopy(villa), {"operations": [{"op": "set_geotech", "geotech": dict(g, soil_allowable_kPa=60)}]}))
        foot = lambda s: [(f.get("foundation_type"), f["rect_mm"][2], f["rect_mm"][3]) for f in s["footings"]]
        self.assertNotEqual(foot(soft), foot(villa))  # soft soil from the report changes the foundations
        self.assertEqual(soft["structural_presize"]["assumptions"]["soil_allowable_kPa"], 60.0)
        with tempfile.TemporaryDirectory() as td:
            st = lambda s: next(x["status"] for x in evaluate_design_process(td, s, run_all_arch_checks(s), approvals={})["steps"] if x["id"] == "S0.2")
            self.assertEqual(st(spec), "THIẾU_DỮ_LIỆU")
            self.assertNotEqual(st(new), "THIẾU_DỮ_LIỆU")
