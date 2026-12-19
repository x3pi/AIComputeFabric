"""Phase 4 QA Tests: Core Architectural Dossier (`KT-01..KT-N`, Groups 0-3)."""
from __future__ import annotations

import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, engine as E
from ai_architect_backend.arch.dossier.arch_sheets import (
    generate_arch_dossier_pdf,
    hydrate_arch_finishes,
    plan_arch_sheets,
)
from ai_architect_backend.arch.dossier.master_assembler import (
    audit_arch_dossier_semantics,
    render_single_sheet,
)
from tests.test_dossier_quality_gates import assert_ledger_clean, assert_pdf_a3_landscape


class TestArchDossierSheets(unittest.TestCase):
    def _make_spec(self, tmp_dir: str, floors: int = 3):
        created = aa_intake.create_project_intake(
            tmp_dir,
            {
                "name": f"Nhà phố {floors} tầng QA KT",
                "houseType": "nha-pho",
                "landWidth": 5.0,
                "landLength": 16.0,
                "floors": floors,
                "bedrooms": 3,
                "roofType": "Mái bằng",
            },
        )
        spec, _ = E.load_spec(created["projectDir"], "rev1")
        return spec

    def test_dynamic_sheet_planner_and_auto_hydration(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec3 = self._make_spec(tmp, floors=3)
            spec1 = self._make_spec(tmp, floors=1)
            hyd = hydrate_arch_finishes(spec3)
            self.assertTrue(len(hyd.get("floor_finishes") or []) >= 4)
            self.assertTrue(len(hyd.get("ceiling_zones") or []) >= 3)

            plan_full = plan_arch_sheets(hyd, mode="full")
            plan_compact = plan_arch_sheets(hyd, mode="compact")
            plan_permit = plan_arch_sheets(hyd, mode="permit")
            plan_1fl = plan_arch_sheets(spec1, mode="full")

            # Entity-driven dynamic scaling: 3 storeys produces more Group 2 sheets than 1 storey
            g2_3 = [p for p in plan_full if p.get("group") == "G2"]
            g2_1 = [p for p in plan_1fl if p.get("group") == "G2"]
            self.assertGreater(len(g2_3), len(g2_1))
            self.assertGreater(len(plan_full), len(plan_permit))
            self.assertGreaterEqual(len(plan_full), len(plan_compact))

    def test_arch_dossier_100pct_coverage_pure_kt_and_zero_ledger_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = self._make_spec(tmp, floors=3)
            res = generate_arch_dossier_pdf(spec, {}, {}, {}, os.path.join(tmp, "out"))
            assert_pdf_a3_landscape(self, res["pdf_path"])
            assert_ledger_clean(self, res["ledger_audit"], "KT-CORE")

            txt = "\n".join((p.extract_text() or "") for p in PdfReader(res["pdf_path"]).pages)
            for tok in (
                "KT-01", "KT-02", "KT-07", "MẶT BẰNG MÁI",
                "MẶT ĐỨNG CHÍNH", "MẶT ĐỨNG BÊN PHẢI", "MẶT ĐỨNG SAU", "MẶT ĐỨNG BÊN TRÁI",
                "KHAI TRIỂN MẶT CẮT TƯỜNG",
                "MẶT BẰNG KIẾN TRÚC", "MẶT BẰNG ĐỊNH VỊ TƯỜNG XÂY", "MẶT BẰNG LÁT SÀN",
                "MẶT BẰNG ĐỊNH VỊ CỬA", "MẶT BẰNG TRẦN THẠCH CAO",
                "BẢNG THỐNG KÊ NỘI THẤT",
            ):
                self.assertIn(tok, txt, f"Missing arch sheet section: {tok}")
            scale_log_sheets = {s["sheet"] for s in (res.get("sheet_scale_log") or [])}
            for legacy_req in ("KT-02B", "KT-05", "KT-06"):
                self.assertIn(legacy_req, scale_log_sheets)

            # Pure Architecture invariant (no Struct/MEP pages mixed inside KT PDF)
            for forbidden in ("PHẦN KẾT CẤU", "SƠ ĐỒ ĐƠN TUYẾN", "P-00-03"):
                self.assertNotIn(forbidden, txt)

            # 100% occupied storeys covered in thematic Group 2
            occ = [s for s in spec["storeys"] if not str(s["id"]).upper().startswith("R")]
            g2_arch = [s for s in res["sheet_plan"] if s.get("kind") == "ARCH"]
            self.assertEqual({s["storey_id"] for s in g2_arch}, {s["id"] for s in occ})

            # Group 4 & Group 5 coverage (Phase 5)
            from ai_architect_backend.arch.dossier.arch_details import cluster_unique_stairs, cluster_unique_wcs
            from ai_architect_backend.arch.drawings_2d import opening_schedule_rows
            from ai_architect_backend.arch.lib_store import load_catalog

            plan = res["sheet_plan"]
            n_wc = len(cluster_unique_wcs(spec))
            n_st = len(cluster_unique_stairs(spec))
            self.assertGreaterEqual(len([p for p in plan if str(p.get("kind") or "").startswith("WC_")]), 2 * n_wc)
            self.assertGreaterEqual(len([p for p in plan if str(p.get("kind") or "").startswith("STAIR_")]), 4 * n_st)
            self.assertEqual(len([p for p in plan if str(p.get("kind") or "").startswith("WP_")]), 4)
            self.assertTrue(any(p.get("kind") == "CEIL_DETAIL" for p in plan))
            self.assertTrue(any(p.get("kind") == "RAILING_STEPS" for p in plan))

            cat_items = (load_catalog() or {}).get("items") or {}
            op_marks = {r["mark"] for r in opening_schedule_rows(spec, cat_items)}
            g5_detail_marks = {p["row"]["mark"] for p in plan if p.get("kind") == "OPENING_DETAIL"}
            self.assertEqual(g5_detail_marks, op_marks)
            self.assertIn("BẢNG THỐNG KÊ HỆ THỐNG CỬA ĐI", txt)
            for mk in op_marks:
                self.assertIn(f"CHI TIẾT CỬA {mk}", txt)

    def test_kt_geometry_numbering_crossref_and_single_sheet_sla(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nhà phố 3 tầng Red-First Geometry QA",
                    "houseType": "nha-pho",
                    "landWidth": 5.2,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]
            spec, _ = E.load_spec(pdir, "rev1")

            # 1. Cold-start single-sheet SLA (< 2.0s) across G0..G5 BEFORE any full dossier build exists
            plan = plan_arch_sheets(hydrate_arch_finishes(spec), mode="full")
            rep_codes: list[str] = []
            for pred in (
                lambda p: p.get("group") == "G0" and p.get("code") == "KT-01",
                lambda p: p.get("group") == "G0" and "KÝ HIỆU" in str(p.get("title", "")).upper(),
                lambda p: p.get("group") == "G1",
                lambda p: p.get("group") == "G2" and p.get("kind") == "ARCH",
                lambda p: p.get("group") == "G2" and p.get("kind") == "FURN_SCHED",
                lambda p: p.get("group") == "G2" and p.get("kind") == "ROOF",
                lambda p: p.get("group") == "G3" and p.get("kind") == "ELEV",
                lambda p: p.get("group") == "G3" and p.get("kind") == "WALL_SEC",
                lambda p: p.get("group") == "G3" and p.get("kind") == "SECTION",
                lambda p: p.get("group") == "G4" and p.get("kind") == "WC_WALLS",
                lambda p: p.get("group") == "G5" and p.get("kind") == "OPENING_DETAIL",
            ):
                hit = next((p["code"] for p in plan if pred(p)), None)
                if hit and hit not in rep_codes:
                    rep_codes.append(hit)

            cold_issues: list[str] = []
            for sc in rep_codes:
                cold = render_single_sheet(pdir, "rev1", sc, render_png=False)
                self.assertTrue(cold["ok"], f"Cold single-sheet failed for {sc}")
                self.assertEqual(cold["source"], "direct_render", f"Expected cold direct_render for {sc}")
                if cold["elapsed_s"] >= 2.0:
                    cold_issues.append(f"{sc} cold elapsed {cold['elapsed_s']}s >= 2.0s")
                pg_txt = (PdfReader(cold["pdf_path"]).pages[0].extract_text() or "").upper()
                if "CHẾ ĐỘ XEM NHANH" in pg_txt or "TRÍCH XUẤT NHANH TỪ DESIGN SPEC" in pg_txt:
                    cold_issues.append(f"{sc} fell back to stub page 'CHẾ ĐỘ XEM NHANH'")

            # 2. Full Architectural Dossier 6-Gate Geometry & Semantic Audit
            res = generate_arch_dossier_pdf(spec, {}, {}, {}, os.path.join(tmp, "out_kt"))
            assert_pdf_a3_landscape(self, res["pdf_path"])
            assert_ledger_clean(self, res["ledger_audit"], "KT-GEOM-QA")
            sem = audit_arch_dossier_semantics(res["hydrated_spec"], res)

            combined_failures: list[str] = []
            if cold_issues:
                combined_failures.append(f"Cold single-sheet issues ({len(cold_issues)}): {cold_issues}")
            if not sem["ok"]:
                combined_failures.append(
                    f"Arch Dossier 6-Gate QA violations ({sem['violation_count']}) across "
                    f"{ {k: len(v) for k, v in sem['gates'].items() if v} }:\n  - "
                    + "\n  - ".join(sem["violations"][:24])
                )
            self.assertEqual(combined_failures, [], msg="\n".join(combined_failures))

    def test_json_opening_rules_5_systems_ct3_distinctness_and_lod350_family_svgs(self):
        from reportlab.pdfgen import canvas as pdf_canvas

        from ai_architect_backend.arch.cad_symbols_2d import draw_family_svg_pdf
        from ai_architect_backend.arch.dossier import opening_details as _od, sheet_kit as _sk
        from ai_architect_backend.arch.drawings_2d import load_door_profiles_catalog, opening_schedule_rows

        cat_db = load_door_profiles_catalog()
        self.assertIn("design_rules", cat_db)
        self.assertIn("systems", cat_db)
        self.assertGreaterEqual(len(cat_db["systems"]), 5)
        for sys_k, sys_v in cat_db["systems"].items():
            self.assertTrue(sys_v.get("catalog_reference"), f"Missing catalog_reference on {sys_k}")
            self.assertTrue(sys_v.get("weight_disclaimer"), f"Missing weight_disclaimer on {sys_k}")
            self.assertTrue(sys_v.get("section_dims_mm"), f"Missing section_dims_mm on {sys_k}")

        # Verify wall-thickness non-explosion & configurable grouping_dim_tol_mm
        synthetic_spec = {
            "site": {"width_mm": 5000, "depth_mm": 12000},
            "storeys": [{"id": "F1", "short_name": "T1"}],
            "spaces": [],
            "walls": [
                {"id": "W1", "storey_id": "F1", "start_mm": [0, 3000], "end_mm": [5000, 3000], "thickness_mm": 200, "is_exterior": False},
                {"id": "W2", "storey_id": "F1", "start_mm": [0, 6000], "end_mm": [5000, 6000], "thickness_mm": 100, "is_exterior": False},
            ],
            "openings": [
                {"id": "D1", "storey_id": "F1", "host_wall_id": "W1", "kind": "door", "sku": "DOOR-WOOD-900", "width_mm": 900, "height_mm": 2200, "offset_mm": 500},
                {"id": "D2", "storey_id": "F1", "host_wall_id": "W2", "kind": "door", "sku": "DOOR-WOOD-900", "width_mm": 900, "height_mm": 2200, "offset_mm": 500},
                {"id": "D3", "storey_id": "F1", "host_wall_id": "W2", "kind": "door", "sku": "DOOR-WOOD-900", "width_mm": 912, "height_mm": 2200, "offset_mm": 2000},
            ],
        }
        rows_exact = opening_schedule_rows(synthetic_spec, {})
        self.assertEqual(len(rows_exact), 2)
        row_900 = next(r for r in rows_exact if r["width_mm"] == 900)
        self.assertEqual(row_900["wall_thicknesses_mm"], [100, 200])

        rows_tol = opening_schedule_rows({**synthetic_spec, "opening_design_rules": {"grouping_dim_tol_mm": 15}}, {})
        self.assertEqual(len(rows_tol), 1)
        self.assertEqual(rows_tol[0]["count"], 3)

        # Verify all 5 opening profile systems produce pairwise distinct CT3 SHA-1 geometry hashes AND LOD-350 SVGs >= 8 ops
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "five_sys_and_svg.pdf")
            c = pdf_canvas.Canvas(p, pagesize=_sk.A3_LANDSCAPE)
            led = _sk.attach_ledger(c)
            five_rows = [
                {"mark": "Đ1", "kind": "door", "sku": "DOOR-ALU-4P", "name": "Cửa nhôm kính", "width_mm": 2600, "height_mm": 2700, "count": 1, "storeys": ["T1"], "is_exterior": True},
                {"mark": "Đ2", "kind": "door", "sku": "DOOR-SLIDING-93", "name": "Cửa lùa hệ 93", "width_mm": 1800, "height_mm": 2400, "count": 1, "storeys": ["T2"]},
                {"mark": "Đ3", "kind": "door", "sku": "DOOR-WOOD-900", "name": "Cửa gỗ phòng ngủ", "width_mm": 900, "height_mm": 2200, "count": 3, "storeys": ["T2"]},
                {"mark": "Đ4", "kind": "door", "sku": "DOOR-WPC-WC", "name": "Cửa WPC vệ sinh", "width_mm": 780, "height_mm": 2200, "count": 3, "storeys": ["T1", "T2"], "is_wet_room": True},
                {"mark": "S1", "kind": "window", "sku": "WIN-ALU-1400", "name": "Cửa sổ nhôm kính", "width_mm": 1400, "height_mm": 1400, "sill_mm": 900, "count": 4, "storeys": ["T2"]},
            ]
            ct3_hashes = {}
            for idx_r, r_it in enumerate(five_rows):
                led.set_page_code(f"TEST-{idx_r + 1}")
                _od.render_opening_detail_sheet(c, synthetic_spec, {"row": r_it}, "Helvetica", "Helvetica-Bold")
                sig1 = led.region_geometry_signature(idx_r, led.named_regions[(idx_r, "CT1")])
                sig2 = led.region_geometry_signature(idx_r, led.named_regions[(idx_r, "CT2")])
                sig3 = led.region_geometry_signature(idx_r, led.named_regions[(idx_r, "CT3")])
                self.assertEqual(len({sig1["sha1"], sig2["sha1"], sig3["sha1"]}), 3)
                sys_k = _od.select_opening_system_key(r_it)
                ct3_hashes[sys_k] = sig3["sha1"]
                c.showPage()
            self.assertEqual(len(ct3_hashes), 5)
            self.assertEqual(len(set(ct3_hashes.values())), 5, f"CT3 hashes collided across systems: {ct3_hashes}")

            # Verify Single-Source LOD-350 Family Front SVGs each emit >= 7 vector ops (not 2-op placeholder boxes)
            svg_pidx = led.current_page
            for si_f, f_sku in enumerate(("SAN-TOILET-1PC-305", "SAN-LAVABO-CAB", "SAN-SHOWER-GLASS", "DR-SINGLE-900")):
                bx = 60.0 + si_f * 180.0
                ok_svg = draw_family_svg_pdf(c, f_sku, "front", bx + 60.0, 120.0, 120.0, 160.0)
                self.assertTrue(ok_svg, f"draw_family_svg_pdf failed for {f_sku}")
                sig_svg = led.region_geometry_signature(svg_pidx, (bx, 110.0, bx + 120.0, 290.0))
                self.assertGreaterEqual(sig_svg["op_count"], 7, f"{f_sku} front SVG still stub ({sig_svg['op_count']} ops)")
            c.showPage()
            c.save()

    def test_arch_iso3d_exploded_zero_overlap_and_typology_generalization(self):
        import json

        from reportlab.pdfgen import canvas as pdf_canvas

        from ai_architect_backend.arch.dossier import arch_iso3d, sheet_kit as _sk
        from ai_architect_backend.arch.dossier.master_assembler import _render_single_direct_pdf
        from ai_architect_backend.arch.mep_drawings.iso3d_vector import _iso_project
        from ai_architect_backend.arch.nl_planner import compile_building_program_to_spec

        # 1. Verify _iso_project painter's depth sign (near/high > far/low)
        _, _, d_near_high = _iso_project(200.0, 200.0, 3000.0)
        _, _, d_far_low = _iso_project(5000.0, 14000.0, 0.0)
        self.assertGreater(d_near_high, d_far_low)

        # 2. Verify exploded 3D across 1F, 2F, and 3F typologies produces strictly increasing Z spacing & zero ledger errors
        with tempfile.TemporaryDirectory() as tmp:
            pdf_out = os.path.join(tmp, "iso3d_multi.pdf")
            c = pdf_canvas.Canvas(pdf_out, pagesize=_sk.A3_LANDSCAPE)
            led = _sk.attach_ledger(c)
            for idx_t, (tag, prog) in enumerate((
                ("t1_garden", {"name": "Nha Vuon 1F", "width_m": 12.0, "depth_m": 10.0, "floors": 1, "roof_type": "nhat", "bedrooms": 3}),
                ("t2_townhouse", {"name": "Nha Pho 2F", "width_m": 5.0, "depth_m": 15.5, "floors": 2, "roof_type": "flat", "bedrooms": 3}),
                ("t3_villa", {"name": "Biet Thu 3F", "width_m": 9.0, "depth_m": 16.0, "floors": 3, "roof_type": "thai", "bedrooms": 4}),
            )):
                sp = compile_building_program_to_spec(prog, project_id=tag)
                led.set_page_code(f"ISO-{idx_t}")
                res = arch_iso3d.draw_architectural_axonometric(
                    c, sp, _sk.WORK_X0, _sk.WORK_Y0 + 38.0, _sk.WORK_W, _sk.WORK_H - 42.0,
                    view_name="exploded_storeys", f_reg="Helvetica", f_bld="Helvetica-Bold",
                )
                self.assertTrue(res["ok"])
                self.assertGreaterEqual(len(res["storeys"]), 2)
                self.assertGreater(res["prism_count"], 10)
                zd = res["z_draws"]
                for k in range(1, len(zd)):
                    self.assertGreater(zd[k] - zd[k - 1], 4500.0, f"{tag} exploded storeys too close: {zd}")
                c.showPage()
            c.save()

            # 3. Verify KT-03/04/05/11 render cleanly via single-sheet direct PDF with 0 overlaps & 0 overflows
            pdir = os.path.join(tmp, "proj_2f")
            rdir = os.path.join(pdir, "revisions", "rev1")
            os.makedirs(os.path.join(rdir, "drawings"), exist_ok=True)
            sp2 = compile_building_program_to_spec({"name": "Nha Pho 2F", "width_m": 5.0, "depth_m": 15.5, "floors": 2, "roof_type": "flat", "bedrooms": 3}, project_id="P2F")
            with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(sp2, f, ensure_ascii=False)
            for code in ("KT-03", "KT-04", "KT-05", "KT-11"):
                sr = _render_single_direct_pdf(pdir, "rev1", code, os.path.join(tmp, f"{code}.pdf"))
                la = sr.get("ledger_audit") or {}
                self.assertTrue(la.get("ok"), f"{code} ledger failed: {la}")
                self.assertEqual(la.get("overlap_count"), 0, f"{code} overlaps: {la.get('overlaps')}")
                self.assertEqual(la.get("overflow_count"), 0, f"{code} overflows: {la.get('overflows')}")

    def test_interior_persp_sheet_kt06_png_legend_and_pitched_iso_roof(self):
        import json
        from PIL import Image
        from pypdf import PdfReader
        from ai_architect_backend.arch import interior_studio
        from ai_architect_backend.arch.dossier import arch_iso3d, render_bridge as _rb
        from ai_architect_backend.arch.dossier.master_assembler import _render_single_direct_pdf
        from ai_architect_backend.arch.dossier import sheet_kit as _sk
        from ai_architect_backend.arch.nl_planner import compile_building_program_to_spec
        from reportlab.pdfgen import canvas as _canvas

        with tempfile.TemporaryDirectory() as tmp:
            pdir = os.path.join(tmp, "proj_int_1f")
            rdir = os.path.join(pdir, "revisions", "rev1")
            os.makedirs(os.path.join(rdir, "drawings"), exist_ok=True)
            sp = compile_building_program_to_spec(
                {"name": "Nha Vuon 1F", "width_m": 12.0, "depth_m": 10.0, "floors": 1, "roof_type": "nhat", "bedrooms": 3},
                project_id="PINT1",
            )
            sp = interior_studio.synthesize_interior_studio(sp)
            with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(sp, f, ensure_ascii=False)

            # 1. Verify INTERIOR_PERSP sheet exists & renders cleanly with 0 overlaps/overflows
            plan = plan_arch_sheets(sp, mode="full")
            int_items = [it for it in plan if it.get("kind") == "INTERIOR_PERSP"]
            self.assertEqual(len(int_items), 1)
            int_code = int_items[0]["code"]
            sr_int = _render_single_direct_pdf(pdir, "rev1", int_code, os.path.join(tmp, "int_persp.pdf"))
            la_int = sr_int.get("ledger_audit") or {}
            self.assertTrue(la_int.get("ok"), f"{int_code} failed: {la_int}")
            self.assertEqual(la_int.get("overlap_count"), 0, f"{int_code} overlaps: {la_int.get('overlaps')}")
            self.assertEqual(la_int.get("overflow_count"), 0, f"{int_code} overflows: {la_int.get('overflows')}")

            # 2. Verify KT-06 keeps color legend & area table even when plan_color_F1.png exists in cache
            h = _rb.spec_render_hash(sp)
            cache_dir = os.path.join(rdir, "dossier_renders", h)
            os.makedirs(cache_dir, exist_ok=True)
            Image.new("RGB", (600, 800), (230, 238, 245)).save(os.path.join(cache_dir, "plan_color_F1.png"))
            prev_fast = os.environ.get("DOSSIER_FAST_VECTOR_3D")
            os.environ["DOSSIER_FAST_VECTOR_3D"] = "0"
            try:
                kt06_pdf = os.path.join(tmp, "kt06_cached.pdf")
                from ai_architect_backend.arch.dossier import arch_sheets as _as
                from ai_architect_backend.arch.drawings_2d import _register_pdf_fonts
                f_reg, f_bld = _register_pdf_fonts()
                plan_by_code = {str(it["code"]): it for it in plan}
                c = _canvas.Canvas(kt06_pdf, pagesize=_sk.A3_LANDSCAPE)
                _as.render_single_arch_sheet_item(c, sp, plan_by_code["KT-06"], plan, {}, f_reg, f_bld, rev_dir=rdir)
                c.save()
                txt = (PdfReader(kt06_pdf).pages[0].extract_text() or "").upper()
                self.assertIn("CHÚ GIẢI MÀU CÔNG NĂNG", txt)
                self.assertIn("THỐNG KÊ DIỆN TÍCH CÔNG NĂNG", txt)
            finally:
                if prev_fast is None:
                    os.environ.pop("DOSSIER_FAST_VECTOR_3D", None)
                else:
                    os.environ["DOSSIER_FAST_VECTOR_3D"] = prev_fast

            # 3. Verify arch_iso3d renders pitched roof cleanly for pitched_tile house
            pdf_iso = os.path.join(tmp, "iso_pitched.pdf")
            c2 = _canvas.Canvas(pdf_iso, pagesize=_sk.A3_LANDSCAPE)
            res_iso = arch_iso3d.draw_architectural_axonometric(
                c2, sp, _sk.WORK_X0, _sk.WORK_Y0 + 38.0, _sk.WORK_W, _sk.WORK_H - 42.0,
                view_name="exploded_storeys", f_reg="Helvetica", f_bld="Helvetica-Bold",
            )
            c2.save()
            self.assertTrue(res_iso["ok"])
            self.assertGreater(res_iso["prism_count"], 20)

    def test_wc_stair_vector_cutaways_and_blender_fastops_present(self):
        from reportlab.pdfgen import canvas as _canvas
        from ai_architect_backend.arch.dossier import render_bridge as _rb, sheet_kit as _sk
        from ai_architect_backend.arch.mep_drawings.iso3d_vector import draw_building_plumbing_iso3d, draw_wc_iso3d
        from ai_architect_backend.arch.nl_planner import compile_building_program_to_spec

        # 1. Confirm blender_fastops.py exists in backend arch package for headless Blender --build-from-spec
        arch_dir = os.path.dirname(_rb.__file__)
        fastops_path = os.path.join(os.path.dirname(arch_dir), "blender_fastops.py")
        self.assertTrue(os.path.isfile(fastops_path), f"Missing {fastops_path}")

        sp = compile_building_program_to_spec(
            {"name": "WC Cutaway Test 2F", "width_m": 5.0, "depth_m": 15.5, "floors": 2, "roof_type": "flat", "bedrooms": 3},
            project_id="TEST-WC-CUT",
        )
        wc_space = next(s for s in (sp.get("spaces") or []) if "wc" in str(s.get("kind") or "").lower())
        stair_it = (sp.get("stairs") or [None])[0]

        with tempfile.TemporaryDirectory() as tmp:
            pdf_out = os.path.join(tmp, "wc_stair_mep_vec.pdf")
            c = _canvas.Canvas(pdf_out, pagesize=_sk.A3_LANDSCAPE)
            led = _sk.attach_ledger(c)
            led.set_page_code("VEC-WC-ST")
            _rb._draw_wc_cutaway_vector(c, sp, wc_space, 30.0, 260.0, 320.0, 260.0)
            _rb._draw_stair_cutaway_vector(c, stair_it, 370.0, 260.0, 320.0, 260.0, mirror_x=False)
            _rb._draw_stair_cutaway_vector(c, stair_it, 710.0, 260.0, 320.0, 260.0, mirror_x=True)
            draw_wc_iso3d(c, sp, wc_space, "drainage", 30.0, 20.0, 320.0, 220.0, "Helvetica", "Helvetica-Bold", "3D DRAIN")
            draw_wc_iso3d(c, sp, wc_space, "supply", 370.0, 20.0, 320.0, 220.0, "Helvetica", "Helvetica-Bold", "3D SUPPLY")
            draw_building_plumbing_iso3d(c, sp, "supply", 710.0, 20.0, 320.0, 220.0, "Helvetica", "Helvetica-Bold")
            c.showPage()
            c.save()
            self.assertGreater(os.path.getsize(pdf_out), 2500)

    def test_universal_shower_enclosure_solver_all_typologies(self):
        from ai_architect_backend.arch.enclosure_solver import solve_shower_enclosure

        def _base_room(walls, openings=None, fixtures=None, rect=None):
            return {
                "storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 3400}],
                "spaces": [{"id": "WC1", "storey_id": "F1", "kind": "wc", "rect_mm": rect or [0, 0, 2200, 2400]}],
                "walls": walls,
                "openings": openings or [],
                "fixtures": fixtures or [],
            }

        def _room_walls():
            return [
                {"id": "W_W", "storey_id": "F1", "start_mm": [-50, 0], "end_mm": [-50, 2400], "thickness_mm": 100},
                {"id": "W_E", "storey_id": "F1", "start_mm": [2250, 0], "end_mm": [2250, 2400], "thickness_mm": 100},
                {"id": "W_S", "storey_id": "F1", "start_mm": [0, -50], "end_mm": [2200, -50], "thickness_mm": 100},
                {"id": "W_N", "storey_id": "F1", "start_mm": [0, 2450], "end_mm": [2200, 2450], "thickness_mm": 100},
            ]

        def _check_invariants(sol):
            # Zero glass panels placed against masonry walls
            open_set = set(sol["open_sides"])
            for gp in sol["glass_panels"]:
                nm = gp["name"].lower()
                for sd in ("west", "east", "south", "north"):
                    if sd in nm:
                        self.assertIn(sd, open_set, f"Glass on wall side {sd}: {sol}")
            # Disjoint stone curbs
            curbs = sol["curbs"]
            for i in range(len(curbs)):
                for j in range(i + 1, len(curbs)):
                    a, b = curbs[i], curbs[j]
                    ox = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
                    oy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
                    self.assertFalse(ox > 1.0 and oy > 1.0, f"Overlapping curbs: {a} vs {b}")
            # Plumbing strictly on a wall side when walls exist
            if sol["wall_sides"]:
                self.assertIn(sol["plumbing_wall"], sol["wall_sides"])
                self.assertEqual(sol["plan_2d"]["plumbing_wall"], sol["plumbing_wall"])

        # 1. NE corner with toilet to the West -> open W+S, door S, plumbing N
        fx_ne = {"id": "SH", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-SHOWER-RAIN-900", "pos_mm": [1740, 1940, 0], "size_mm": [900, 900, 2100]}
        tt_w = {"id": "T", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [750, 1950, 0], "size_mm": [390, 700, 730]}
        s_ne = solve_shower_enclosure(fx_ne, _base_room(_room_walls(), fixtures=[fx_ne, tt_w]))
        self.assertEqual(s_ne["enclosure_type"], "corner_L")
        self.assertEqual(set(s_ne["open_sides"]), {"west", "south"})
        self.assertEqual(s_ne["door_side"], "south")
        self.assertEqual(s_ne["plumbing_wall"], "north")
        self.assertGreaterEqual(len(s_ne["glass_panels"]), 2)
        self.assertTrue(any(h["role"] == "corner_clamp" for h in s_ne["hardware"]))
        _check_invariants(s_ne)

        # 2. NW corner with toilet to the East -> open E+S, door S, plumbing N
        fx_nw = {"id": "SH", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-SHOWER-RAIN-900", "pos_mm": [460, 1940, 0], "size_mm": [900, 900, 2100]}
        tt_e = {"id": "T", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [1450, 1950, 0], "size_mm": [390, 700, 730]}
        s_nw = solve_shower_enclosure(fx_nw, _base_room(_room_walls(), fixtures=[fx_nw, tt_e]))
        self.assertEqual(s_nw["enclosure_type"], "corner_L")
        self.assertEqual(set(s_nw["open_sides"]), {"east", "south"})
        self.assertEqual(s_nw["door_side"], "south")
        self.assertEqual(s_nw["plumbing_wall"], "north")
        _check_invariants(s_nw)

        # 3. SW corner with toilet to the North -> open N+E, door E, plumbing W (directly opposite entry door)
        fx_sw = {"id": "SH", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-SHOWER-RAIN-900", "pos_mm": [460, 460, 0], "size_mm": [900, 900, 2100]}
        tt_n = {"id": "T", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [460, 1500, 0], "size_mm": [390, 700, 730]}
        s_sw = solve_shower_enclosure(fx_sw, _base_room(_room_walls(), fixtures=[fx_sw, tt_n]))
        self.assertEqual(s_sw["enclosure_type"], "corner_L")
        self.assertEqual(set(s_sw["open_sides"]), {"north", "east"})
        self.assertEqual(s_sw["door_side"], "east")
        self.assertEqual(s_sw["plumbing_wall"], "west")
        _check_invariants(s_sw)

        # 4. NE corner WITH WINDOW on North wall -> plumbing automatically avoids window & picks East solid wall!
        ops_win = [{"id": "WIN1", "storey_id": "F1", "host_wall_id": "W_N", "kind": "window", "offset_mm": 1350, "width_mm": 600}]
        s_win = solve_shower_enclosure(fx_ne, _base_room(_room_walls(), openings=ops_win, fixtures=[fx_ne, tt_w]))
        self.assertTrue(s_win["has_window"]["north"])
        self.assertEqual(s_win["plumbing_wall"], "east")
        _check_invariants(s_win)

        # 5. 3-wall Alcove (narrow 960mm room) -> 1 open side, alcove type
        sp_alc = _base_room([
            {"id": "W_W", "storey_id": "F1", "start_mm": [-50, 0], "end_mm": [-50, 2400], "thickness_mm": 100},
            {"id": "W_E", "storey_id": "F1", "start_mm": [1010, 0], "end_mm": [1010, 2400], "thickness_mm": 100},
            {"id": "W_N", "storey_id": "F1", "start_mm": [0, 2450], "end_mm": [960, 2450], "thickness_mm": 100},
        ], rect=[0, 0, 960, 2400])
        fx_alc = {"id": "SH", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-SHOWER-RAIN-900", "pos_mm": [480, 1940, 0], "size_mm": [900, 900, 2100]}
        s_alc = solve_shower_enclosure(fx_alc, sp_alc)
        self.assertEqual(s_alc["enclosure_type"], "alcove")
        self.assertEqual(s_alc["open_sides"], ["south"])
        _check_invariants(s_alc)

        # 6. 1-wall Peninsula (wide room, against North wall only) -> 3 open sides, peninsula_U
        sp_pen = _base_room([
            {"id": "W_N", "storey_id": "F1", "start_mm": [0, 2450], "end_mm": [4000, 2450], "thickness_mm": 100},
        ], rect=[0, 0, 4000, 2400])
        fx_pen = {"id": "SH", "storey_id": "F1", "space_id": "WC1", "sku": "SAN-SHOWER-RAIN-900", "pos_mm": [2000, 1940, 0], "size_mm": [900, 900, 2100]}
        s_pen = solve_shower_enclosure(fx_pen, sp_pen)
        self.assertEqual(s_pen["enclosure_type"], "peninsula_U")
        self.assertEqual(len(s_pen["open_sides"]), 3)
        self.assertEqual(s_pen["plumbing_wall"], "north")
        _check_invariants(s_pen)


if __name__ == "__main__":
    unittest.main()
