import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from ai_architect_backend.arch import aa_blender_viz, aa_glb_standalone, aa_house_types, aa_template_3d


class TestAiArchitectTemplate3D(unittest.TestCase):
    def test_safe_asset_path_resolution_blocks_user_urls_and_traversal(self):
        # Privacy & security guardrails (AGENTS.md Rule 1)
        self.assertIsNone(aa_template_3d.resolve_builtin_web_asset_path("data:image/png;base64,AAA"))
        self.assertIsNone(aa_template_3d.resolve_builtin_web_asset_path("blob:http://localhost:3000/123"))
        self.assertIsNone(aa_template_3d.resolve_builtin_web_asset_path("https://example.com/house.png"))
        self.assertIsNone(aa_template_3d.resolve_builtin_web_asset_path("/assets/../../etc/passwd"))
        # Valid built-in web template asset resolves on disk
        valid = aa_template_3d.resolve_builtin_web_asset_path("/assets/houses/biet_thu.png")
        self.assertIsNotNone(valid)
        self.assertTrue(os.path.isfile(valid))

    def test_cv_and_vlm_image_prep_on_builtin_png(self):
        path = aa_template_3d.resolve_builtin_web_asset_path("/assets/houses/biet_thu.png")
        self.assertIsNotNone(path)
        cv = aa_template_3d.analyze_reference_image_cv(path)
        self.assertTrue(isinstance(cv, dict) and cv.get("width", 0) > 100)
        vlm = aa_template_3d.load_reference_image_for_vlm(path)
        self.assertIsNotNone(vlm)
        self.assertIn(vlm["mime"], ("image/jpeg", "image/png"))
        self.assertTrue(len(vlm["data"]) > 100)

    def test_distinct_archetypes_produce_matching_3d_geometry(self):
        cases = [
            (
                "tp-biet-thu-mai-nhat",
                "biet_thu",
                "/assets/aistudio/Glowing_Modern_Villa_Architectural_Model-3_a372f95f.png",
                "Mái Nhật dốc nhẹ",
                "villa_multi_hip_portico",
                {"has_hip": True, "min_hip": 5},
            ),
            (
                "tp-biet-thu-ho-boi",
                "biet_thu",
                "/assets/houses/biet_thu.png",
                "Mái bằng hiện đại",
                "villa_pool_l_cantilever",
                {"has_water": True},
            ),
            (
                "tp-bo-cong-lam-go",
                "nha_pho",
                "/assets/aistudio/Modern_Four-Story_Townhouse_Facade_041d6283.png",
                "Mái bằng hiện đại",
                "townhouse_curved_c_louver",
                {"has_curved": True, "has_louvers": True},
            ),
            (
                "tp-nha-cap-4-mai-ngoi",
                "nha_cap_4",
                "/assets/houses/nha_cap_4.png",
                "Mái ngói dốc",
                "bungalow_transverse_gable_veranda",
                {"has_gable": True},
            ),
            (
                "tp-nha-vuon-xanh-mat",
                "nha_vuon",
                "/assets/houses/nha_vuon.png",
                "Mái bằng hiện đại",
                "garden_flat_pavilion_pond",
                {"has_water": True, "has_pergola": True},
            ),
            (
                "tp-nha-container-modular",
                "nha_container",
                "/assets/houses/nha_container.png",
                "Mái bằng hiện đại",
                "container_corrugated_deck",
                {"has_container": True},
            ),
            (
                "tp-nha-tro-cho-thue",
                "nha_tro",
                "/assets/houses/nha_tro.png",
                "Mái ngói dốc",
                "boarding_corridor_5bay_tank",
                {"has_tank": True},
            ),
        ]
        for tid, hid, img_url, roof_label, expected_arch, checks in cases:
            spec = {
                "house_type_id": hid,
                "floors": 3 if hid == "nha_pho" else (1 if hid in ("nha_cap_4", "nha_vuon", "nha_container") else 2),
                "floor_height": 3.4,
                "site": {"width": 10.0 if hid in ("biet_thu", "nha_vuon") else 5.2, "depth": 14.0},
                "exterior": {
                    "previewTemplateId": tid,
                    "previewImageUrl": img_url,
                    "roofType": roof_label,
                },
            }
            bp = aa_template_3d.compile_template_3d_blueprint(
                spec,
                {"template_id": tid, "house_type_id": hid, "image_url": img_url},
            )
            self.assertEqual(bp["archetypeId"], expected_arch)
            elems = bp["elements"]
            self.assertGreater(len(elems), 8)
            if checks.get("has_hip"):
                hips = [e for e in elems if e.get("kind") == "hip_roof"]
                self.assertGreaterEqual(len(hips), checks.get("min_hip", 1))
            if checks.get("has_gable"):
                self.assertTrue(any(e.get("kind") == "gable_roof" for e in elems))
            if checks.get("has_water"):
                self.assertTrue(any(e.get("partId") == "water" for e in elems))
            if checks.get("has_curved"):
                self.assertTrue(any(e.get("kind") == "curved_corner_slab" for e in elems))
            if checks.get("has_louvers"):
                self.assertTrue(any(e.get("partId") == "louvers" for e in elems))
            if checks.get("has_pergola"):
                self.assertTrue(any(e.get("partId") == "pergola" for e in elems))
            if checks.get("has_container"):
                self.assertTrue(any(e.get("matKind") == "container" for e in elems))
            if checks.get("has_tank"):
                self.assertTrue(any(e.get("partId") == "tank" for e in elems))

    def test_upsert_project_and_glb_export_include_blueprint3d(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = aa_house_types.upsert_ui_design_project(
                tmpdir,
                {
                    "projectCode": "TEST-BT-NHAT",
                    "projectTitle": "Biệt thự mái Nhật 2 tầng",
                    "houseTypeId": "biet-thu",
                    "requirements": {"houseTypeId": "biet-thu", "landWidth": 12, "landLength": 16, "floors": 2, "bedrooms": 4},
                    "exterior": {
                        "previewTemplateId": "tp-biet-thu-mai-nhat",
                        "previewImageUrl": "/assets/aistudio/Glowing_Modern_Villa_Architectural_Model-3_a372f95f.png",
                        "roofType": "Mái Nhật dốc nhẹ",
                    },
                },
                build_3d=True,
                use_ai=False,
            )
            self.assertTrue(res["ok"])
            rdir = os.path.join(res["projectDir"], "revisions", res["rev"])
            spec_path = os.path.join(rdir, "design_spec.json")
            glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
            self.assertTrue(os.path.isfile(spec_path))
            self.assertTrue(os.path.isfile(glb_path))
            import json
            with open(spec_path, "r", encoding="utf-8") as f:
                spec = json.load(f)
            bp = spec.get("blueprint_3d")
            self.assertIsInstance(bp, dict)
            self.assertEqual(bp.get("archetypeId"), "villa_multi_hip_portico")
            self.assertTrue(bp.get("hollowOpenBim"))
            self.assertTrue(any(e.get("partId") == "stairs" for e in bp.get("elements", [])))
            self.assertTrue(any(e.get("partId") == "interior" for e in bp.get("elements", [])))
            self.assertIsInstance(bp.get("bimTransform"), dict)
            self.assertIsInstance(bp.get("wingStructure"), dict)
            self.assertTrue(isinstance(bp.get("floorplanZones"), list) and len(bp.get("floorplanZones")) >= 1)
            self.assertGreater(len(spec.get("elec_runs", [])), 50)
            self.assertGreater(len(spec.get("mep_runs", [])), 5)
            self.assertGreater(len(spec.get("subsystem_runs", [])), 10)
            self.assertGreater(len(spec.get("columns", [])), 8)
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "design.ifc")))
            self.assertGreaterEqual(len([e for e in bp.get("elements", []) if e.get("kind") == "hip_roof"]), 5)
            # Also confirm refresh_spec_blueprint_3d reacts when user changes roofType to flat
            spec["exterior"]["roofType"] = "Mái bằng hiện đại"
            spec["exterior"]["roofKind"] = "flat"
            aa_template_3d.refresh_spec_blueprint_3d(spec)
            self.assertFalse(any(e.get("kind") == "hip_roof" for e in spec["blueprint_3d"]["elements"]))
            glb_out = os.path.join(tmpdir, "refresh_test.glb")
            glb_info = aa_glb_standalone.export_fast_standalone_glb(spec, glb_out)
            self.assertGreater(glb_info["bytes"], 500)

    def test_custom_uploaded_facade_and_blender_cycles_archviz(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = aa_house_types.upsert_ui_design_project(
                tmpdir,
                {
                    "projectCode": "CUSTOM-CV-3D",
                    "houseTypeId": "nha-pho",
                    "requirements": {"houseTypeId": "nha-pho", "landWidth": 6.0, "landLength": 14.0, "floors": 3, "bedrooms": 3},
                    "selectedDesignTemplate": {
                        "templateId": "custom-tpl-local01",
                        "name": "Mẫu tải lên riêng",
                        "houseType": "nha-pho",
                        "customFacadeSpec": {
                            "observedFloors": 3,
                            "roofKind": "flat",
                            "wingLayout": "standard",
                            "bayCount": 1,
                            "hasWoodLouvers": True,
                            "louverSide": "left",
                            "hasPool": True,
                            "hasPergola": True,
                            "wallHex": "#EDE8E0",
                            "roofHex": "#333A42",
                            "woodHex": "#BA824E",
                        },
                    },
                },
                build_3d=True,
                use_ai=False,
            )
            self.assertTrue(res["ok"])
            rdir = os.path.join(res["projectDir"], "revisions", res["rev"])
            import json
            spec = json.load(open(os.path.join(rdir, "design_spec.json"), "r", encoding="utf-8"))
            bp = spec["blueprint_3d"]
            self.assertEqual(bp["archetypeId"], "custom_uploaded_facade")
            self.assertTrue(bp.get("hollowOpenBim"))
            self.assertTrue(any(e.get("partId") == "louvers" for e in bp["elements"]))
            self.assertTrue(any(e.get("partId") == "water" for e in bp["elements"]))

            viz = aa_blender_viz.render_blueprint_archviz(
                res["projectDir"],
                rev=res["rev"],
                samples=14,
                shots=("01_", "05_"),
            )
            self.assertTrue(viz.get("ok"), msg=str(viz.get("error")))
            p1 = os.path.join(rdir, "ai_architect", "01_facade_standalone.png")
            p5 = os.path.join(rdir, "ai_architect", "05_interior_rerender.png")
            self.assertTrue(os.path.isfile(p1) and os.path.getsize(p1) > 5000)
            self.assertTrue(os.path.isfile(p5) and os.path.getsize(p5) > 5000)

    def test_lod400_drawings_mep_zero_clash_and_chat_revisions(self):
        from ai_architect_backend.arch import aa_blueprint_drawings, aa_chat_nlp, aa_rpc_worker, mep_clash_fix

        with tempfile.TemporaryDirectory() as tmpdir:
            res = aa_house_types.upsert_ui_design_project(
                tmpdir,
                {
                    "projectCode": "LOD400-E2E",
                    "houseTypeId": "biet-thu",
                    "requirements": {"houseTypeId": "biet-thu", "landWidth": 10.0, "landLength": 20.0, "floors": 2, "bedrooms": 3},
                    "selectedDesignTemplate": {
                        "templateId": "tp-biet-thu-mai-nhat",
                        "name": "Biệt thự Mái Nhật 10x20m",
                        "houseType": "biet-thu",
                    },
                },
                build_3d=True,
                use_ai=False,
            )
            pdir = res["projectDir"]
            rev1 = res["rev"]
            rdir = os.path.join(pdir, "revisions", rev1)

            import json
            with open(os.path.join(rdir, "design_spec.json"), "r", encoding="utf-8") as f:
                spec = json.load(f)
            tags = {e.get("tag") for e in (spec.get("blueprint_3d") or {}).get("elements") or []}
            for expected_tag in ("sofa_seat", "dining_top", "kitchen_upper", "bed_mattress", "wardrobe_body", "wc_toilet_bowl"):
                self.assertIn(expected_tag, tags)

            # Verify 1:1 multi-volume CAD drawings generated cleanly
            drw = aa_blueprint_drawings.export_blueprint_technical_drawings(pdir, rev1)
            self.assertTrue(drw.get("ok"))
            for rel in (
                "drawings/MD01_Mat_Dung_Truoc.svg",
                "drawings/MC01_Mat_Cat_BB.svg",
                "drawings/sheets/KT_Sheet-1.png",
                "drawings/sheets/KT_Sheet-2.png",
                "drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf",
                "drawings/A03_Bon_Mat_Dung.dxf",
            ):
                self.assertTrue(os.path.isfile(os.path.join(rdir, rel)), msg=f"Missing {rel}")

            # Verify Stage 08 clash resolution achieves 0 hard & total clashes persistently
            resolved = mep_clash_fix.resolve_mep_clashes(pdir, rev1)
            self.assertTrue(resolved.get("ok"))
            self.assertEqual(resolved.get("total_count"), 0)
            rechecked = mep_clash_fix.check_mep_clashes(pdir, rev1, force_detect=True)
            self.assertEqual(rechecked.get("total_count"), 0)

            # Verify Direction 7 Vietnamese chat command + auto-revision compare
            chat_res = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                rev1,
                "thêm hồ bơi và đổi mái bằng tạo phương án 2",
                stage_id=2,
            )
            self.assertTrue(chat_res.get("ok"))
            self.assertTrue(chat_res.get("createdRevision"))
            self.assertEqual(chat_res.get("rev"), "rev2")

            cmp_res = aa_rpc_worker._handle({
                "cmd": "compare_revisions",
                "args": {"project_dir": pdir, "revA": "rev1", "revB": "rev2"},
            })
            self.assertTrue(cmp_res.get("ok"))
            bd = cmp_res.get("blueprintDiff") or {}
            self.assertEqual(bd.get("hasPoolBefore"), False)
            self.assertEqual(bd.get("hasPoolAfter"), True)
            self.assertEqual(bd.get("roofAfter"), "flat")

    def test_end_to_end_workflow_sync_boq_sliders_and_approvals(self) -> None:
        from ai_architect_backend.arch import aa_house_types, aa_rpc_worker, bim_params, chat_edit

        with tempfile.TemporaryDirectory() as tmp:
            res = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "ARC-WF-E2E",
                    "name": "Nhà phố Đồng bộ Toàn trình",
                    "houseTypeId": "nha-pho",
                    "requirements": {
                        "landWidth": 5.0,
                        "landLength": 18.0,
                        "floors": 3,
                        "bedrooms": 3,
                        "houseTypeId": "nha-pho",
                        "style": "Hiện đại",
                    },
                    "exterior": {"roofType": "Mái bằng", "extras": []},
                    "selectedDesignTemplate": {
                        "id": "tp-nha-pho-hien-dai",
                        "imageUrl": "/assets/houses/nha_pho.png",
                        "houseType": "nha-pho",
                    },
                },
                build_3d=True,
                use_ai=False,
            )
            pdir = res["projectDir"]
            rev1 = res["rev"]

            # 1. Mutate rev1 -> rev2 with exterior extras (pool, pergola, skylight) + pitched roof
            mut = chat_edit.mutate_spec_for_ai_architect(
                pdir,
                rev1,
                [
                    {"op": "set_exterior_extras", "extras": ["pool", "pergola", "skylight"]},
                    {"op": "set_roof_type", "roof_type": "Mái Nhật"},
                ],
                create_revision=True,
            )
            self.assertTrue(mut.get("ok"))
            rev2 = mut.get("rev")
            self.assertEqual(rev2, "rev2")

            cmp_res = aa_rpc_worker._handle({
                "cmd": "compare_revisions",
                "args": {"project_dir": pdir, "revA": rev1, "revB": rev2},
            })
            self.assertTrue(cmp_res.get("ok"))
            self.assertNotEqual(cmp_res.get("boqDeltaVnd", 0), 0)

            # 2. Apply all 10 Stage 05 BIM sliders and verify Stair m->mm + wall thickness + skylight QTO
            slider_res = bim_params.apply_bim_parametric_sliders(
                pdir,
                rev2,
                {
                    "floorHeight": 3.9,
                    "ceilingHeight": 3.3,
                    "mainDoorWidth": 2.8,
                    "mainDoorHeight": 2.7,
                    "windowRatio": 60,
                    "extWallThickness": 250,
                    "stairWidth": 1.15,
                    "balconyDepth": 1.4,
                    "roofSlope": 18,
                    "skylightArea": 4.5,
                },
                rebuild_ifc=False,
            )
            self.assertTrue(slider_res.get("ok"))
            with open(os.path.join(pdir, "revisions", rev2, "design_spec.json"), "r", encoding="utf-8") as f:
                spec2 = json.load(f)
            self.assertEqual(spec2.get("ext_wall_thickness_mm"), 250)
            self.assertTrue(any(st.get("rect_mm", [0, 0, 0])[2] == 2400 for st in (spec2.get("stairs") or [])))
            ls_map = {it["id"]: it for it in (spec2.get("landscape_elements") or [])}
            self.assertIn("BP3D-SKYLIGHT", ls_map)
            self.assertGreaterEqual(float(ls_map["BP3D-SKYLIGHT"]["qty"]), 4.5)

            # 3. Run real backend sync_all_stages across exterior, structure, interior, mep, boq, drawings
            sync_res = aa_rpc_worker._handle({
                "cmd": "sync_all_stages",
                "args": {"project_dir": pdir, "rev": rev2},
            })
            self.assertTrue(sync_res.get("ok"))
            self.assertEqual(
                sync_res.get("synced"),
                ["exterior", "structure", "interior", "mep", "boq", "drawings"],
            )

    def test_web_ui_payload_updates_backend_project_in_place(self) -> None:
        from ai_architect_backend.arch import aa_house_types, aa_rpc_worker

        with tempfile.TemporaryDirectory() as tmp:
            res = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "ARC-UISYNC",
                    "name": "Nhà phố 3 tầng Ban đầu",
                    "houseTypeId": "nha-pho",
                    "requirements": {
                        "landWidth": 5.0,
                        "landLength": 18.0,
                        "floors": 3,
                        "bedrooms": 3,
                        "houseTypeId": "nha-pho",
                        "style": "Hiện đại",
                    },
                    "exterior": {"roofType": "Mái bằng", "extras": []},
                    "selectedDesignTemplate": {
                        "id": "tp-nha-pho-hien-dai",
                        "imageUrl": "/assets/houses/nha_pho.png",
                        "houseType": "nha-pho",
                    },
                },
                build_3d=True,
                use_ai=False,
            )
            pdir = res["projectDir"]
            rev1 = res["rev"]

            sync_res = aa_rpc_worker._handle({
                "cmd": "sync_all_stages",
                "args": {
                    "project_dir": pdir,
                    "rev": rev1,
                    "uiPayload": {
                        "projectCode": "ARC-UISYNC",
                        "projectTitle": "Nhà phố 4 tầng Đã nâng cấp",
                        "houseTypeId": "nha-pho",
                        "requirements": {
                            "landWidth": 6.0,
                            "landLength": 18.0,
                            "floors": 4,
                            "bedrooms": 4,
                            "houseTypeId": "nha-pho",
                            "style": "Hiện đại",
                            "targetBudgetM": 2600,
                        },
                        "exterior": {"roofType": "Mái Nhật", "extras": ["pool"]},
                        "structure": {"foundationType": "coc", "concreteGrade": "M300", "steelGrade": "CB400"},
                        "interior": {"activeRoomId": "living", "toneId": "warm", "lightingId": "day"},
                    },
                },
            })
            self.assertTrue(sync_res.get("ok"))
            self.assertTrue(sync_res.get("recompiledProgram"))

            with open(os.path.join(pdir, "inputs", "ui_design_context.json"), "r", encoding="utf-8") as cf:
                ui_ctx = json.load(cf)
            self.assertEqual(ui_ctx.get("projectTitle"), "Nhà phố 4 tầng Đã nâng cấp")

            with open(os.path.join(pdir, "revisions", rev1, "design_spec.json"), "r", encoding="utf-8") as sf:
                spec = json.load(sf)
            non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
            self.assertEqual(spec.get("name"), "Nhà phố 4 tầng Đã nâng cấp")
            self.assertEqual(round(float((spec.get("site") or {}).get("width_mm") or 0)), 6000)
            self.assertEqual(len(non_roof), 4)
            self.assertEqual(
                ((spec.get("engineering_overrides") or {}).get("structure") or {}).get("foundation_type"),
                "coc",
            )
            self.assertEqual((spec.get("ui_interior") or {}).get("toneId"), "warm")
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", rev1, "cost", "estimate.json")))
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", rev1, "ai_architect", "building_standalone.glb")))

    def test_3floor_upgrade_zero_mep_clashes_and_a1_a6_pass(self) -> None:
        from ai_architect_backend.arch import aa_house_types, aa_rpc_worker, arch_checks, bim_params, engine as E, floorplan_sync, mep_clash_fix

        with tempfile.TemporaryDirectory() as tmp:
            res = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "ARC-A16-MEP",
                    "name": "Biệt thự 2 tầng -> 3 tầng",
                    "houseTypeId": "biet-thu",
                    "requirements": {"landWidth": 8.0, "landLength": 16.0, "floors": 2, "bedrooms": 3, "houseTypeId": "biet-thu"},
                    "exterior": {"roofType": "Mái Nhật", "extras": []},
                },
                build_3d=True,
                use_ai=False,
            )
            pd = res["projectDir"]
            rev = res["rev"]

            # Upgrade 2 -> 3 floors via sync_all_stages
            aa_rpc_worker._handle({
                "cmd": "sync_all_stages",
                "args": {
                    "project_dir": pd,
                    "rev": rev,
                    "uiPayload": {
                        "projectCode": "ARC-A16-MEP",
                        "houseTypeId": "biet-thu",
                        "requirements": {"landWidth": 8.0, "landLength": 16.0, "floors": 3, "bedrooms": 4, "houseTypeId": "biet-thu"},
                    },
                },
            })

            # Apply Stage 05 slider (3.8m) & verify A1-A6 passes 100% including stair 2h+b on all floors
            bim_params.apply_bim_parametric_sliders(pd, rev, {"floorHeight": 3.8}, rebuild_ifc=True)
            spec, _ = E.load_spec(pd, rev)
            chk = arch_checks.run_all_arch_checks(spec, ifc_path=os.path.join(pd, "revisions", rev, "build", "design.ifc"))
            self.assertTrue(chk["all_ok"], msg=f"A1-A6 failed: {[r for r in chk['results'] if not r['ok']]}")

            # Non-CadFabric procedural payload must never overwrite CadFabric A1-A6 rooms
            fp_res = floorplan_sync.sync_floorplan_2d_to_spec(
                pd,
                rev,
                {"version": 3, "buildingWidth": 8.0, "buildingLength": 16.0, "floors": [{"floorNumber": 1, "rooms": [{"id": "rm-f1-x", "x": 0, "y": 0, "w": 8, "h": 16}], "walls": [], "openings": []}]},
                freeze_architecture=True,
            )
            self.assertTrue(fp_res["all_ok"])

            # Resolve MEP clashes and verify 0 hard + 0 soft clashes persistently
            resolved = mep_clash_fix.resolve_mep_clashes(pd, rev)
            self.assertEqual(resolved["total_count"], 0)
            rechecked = mep_clash_fix.check_mep_clashes(pd, rev, force_detect=True)
            self.assertEqual(rechecked["total_count"], 0)

    def test_exterior_trees_strictly_outside_house_footprint(self):
        for arch_id, builder in aa_template_3d._ARCHETYPE_BUILDERS.items():
            for roof_label in ("Mái bằng hiện đại", "Mái Nhật dốc nhẹ"):
                spec = {
                    "house_type_id": "nha_vuon" if "garden" in arch_id else "nha_pho",
                    "floors": 1 if ("garden" in arch_id or "bungalow" in arch_id or "container" in arch_id) else 3,
                    "floor_height": 3.4,
                    "site": {"width": 10.0 if ("garden" in arch_id or "villa" in arch_id) else 5.2, "depth": 16.0},
                    "exterior": {"roofType": roof_label},
                }
                bp = aa_template_3d.compile_template_3d_blueprint(
                    spec,
                    {"template_id": "tp-nha-pho-phan-loai", "house_type_id": spec["house_type_id"], "archetype_id": arch_id},
                )
                elems = bp["elements"]
                f1_boxes = [
                    e for e in elems
                    if int(e.get("floor") or 1) == 1
                    and e.get("partId") in ("wall", "column", "interior", "stairs")
                    and e.get("tag") not in ("party_wall", "front_wall")
                    and e.get("pos") and e.get("size")
                ]
                self.assertTrue(f1_boxes, f"{arch_id} missing F1 boxes")
                min_x = min(e["pos"][0] - e["size"][0] * 0.5 for e in f1_boxes)
                max_x = max(e["pos"][0] + e["size"][0] * 0.5 for e in f1_boxes)
                min_z = min(e["pos"][2] - e["size"][2] * 0.5 for e in f1_boxes)
                max_z = max(e["pos"][2] + e["size"][2] * 0.5 for e in f1_boxes)
                for e in elems:
                    if e.get("partId") == "greenery" and e.get("matKind") == "wood" and int(e.get("floor") or 0) <= 1:
                        tx, _, tz = e["pos"]
                        inside = (min_x - 0.85) < tx < (max_x + 0.85) and (min_z - 0.85) < tz < (max_z + 0.85)
                        self.assertFalse(inside, f"{arch_id} ({roof_label}) tree trunk inside house bounds: {e['pos']} vs X[{min_x},{max_x}] Z[{min_z},{max_z}]")

        # Explicit inward custom trees must be pushed outside house walls
        custom_spec = {
            "house_type_id": "nha_vuon",
            "floors": 1,
            "floor_height": 3.4,
            "site": {"width": 10.0, "depth": 16.0},
            "exterior": {
                "roofType": "Mái Nhật dốc nhẹ",
                "_trees_user_modified": True,
                "trees": [{"x": 0.0, "z": 0.0, "scale": 1.0}, {"x": 0.1, "z": -0.08, "scale": 1.1}],
            },
        }
        bp_custom = aa_template_3d.compile_template_3d_blueprint(custom_spec, {"house_type_id": "nha_vuon"})
        f1_boxes = [
            e for e in bp_custom["elements"]
            if int(e.get("floor") or 1) == 1
            and e.get("partId") in ("wall", "column", "interior", "stairs")
            and e.get("pos") and e.get("size")
        ]
        min_x = min(e["pos"][0] - e["size"][0] * 0.5 for e in f1_boxes)
        max_x = max(e["pos"][0] + e["size"][0] * 0.5 for e in f1_boxes)
        min_z = min(e["pos"][2] - e["size"][2] * 0.5 for e in f1_boxes)
        max_z = max(e["pos"][2] + e["size"][2] * 0.5 for e in f1_boxes)
        trunks = [e for e in bp_custom["elements"] if e.get("partId") == "greenery" and e.get("matKind") == "wood"]
        self.assertEqual(len(trunks), 2)
        for tr in trunks:
            tx, _, tz = tr["pos"]
            self.assertFalse((min_x - 0.9) < tx < (max_x + 0.9) and (min_z - 0.9) < tz < (max_z + 0.9))

        # Pitched/hipped townhouse_curved_c_louver must have no rooftop tree clipping through roof
        curved_bp = aa_template_3d.compile_template_3d_blueprint(
            {"house_type_id": "nha_pho", "floors": 4, "floor_height": 3.4, "site": {"width": 5.2, "depth": 14.0}, "exterior": {"roofType": "Mái Nhật dốc nhẹ"}},
            {"template_id": "tp-bo-cong-lam-go", "house_type_id": "nha_pho"},
        )
        self.assertFalse(any(e.get("partId") == "greenery" and int(e.get("floor") or 0) >= 99 and e.get("matKind") == "wood" for e in curved_bp["elements"]))

    def test_enriched_facade_details_and_two_phase_plan_fidelity(self):
        # 1) Raised windows get projecting sills + drip caps; wide windows get multi-panel mullions;
        # glass railings get shoe + posts; Floor 1 entrance gets warm sconces
        bp_std = aa_template_3d.compile_template_3d_blueprint(
            {
                "house_type_id": "nha_pho",
                "floors": 3,
                "floor_height": 3.4,
                "site": {"width": 5.5, "depth": 15.0},
                "exterior": {"roofType": "Mái Nhật dốc nhẹ", "railingType": "glass"},
            },
            {"template_id": "tp-bo-cong-lam-go", "house_type_id": "nha_pho"},
        )
        tags_std = {str(e.get("tag") or "") for e in bp_std["elements"]}
        self.assertIn("window_drip_cap", tags_std)
        self.assertIn("railing_shoe", tags_std)
        self.assertIn("railing_post", tags_std)
        self.assertTrue(any(e.get("partId") == "light" and int(e.get("floor") or 1) == 1 for e in bp_std["elements"]))

        # 2) 2-phase custom build_plan honors has_canopy, has_cornices (2-step), roof.slope_deg & overhang_m, and panoramic window_style
        custom_bp = aa_template_3d.compile_template_3d_blueprint(
            {
                "house_type_id": "nha_pho",
                "floors": 3,
                "floor_height": 3.5,
                "site": {"width": 6.0, "depth": 14.0},
            },
            {
                "house_type_id": "nha_pho",
                "build_plan": {
                    "use_custom_facade": True,
                    "selected_archetype": "custom_uploaded_facade",
                    "style_id": "tan_co_dien",
                    "massing": {"pattern": "flush", "floors": 3, "bay_count": 1, "symmetry": True},
                    "roof": {"roof_kind": "gable", "slope_deg": 32, "overhang_m": 0.85},
                    "facade_components": {
                        "portico_columns": "none",
                        "has_arches": True,
                        "has_cornices": True,
                        "has_pilasters": True,
                        "has_canopy": True,
                        "window_style": "panoramic",
                        "railing_style": "balustrade",
                        "gate_style": "modern-slat",
                    },
                    "landscape": {"has_pool": False, "greenery_density": "lush"},
                },
            },
        )
        ctags = {str(e.get("tag") or "") for e in custom_bp["elements"]}
        self.assertIn("floor_cornice", ctags)
        self.assertIn("arch_trim", ctags)
        self.assertIn("facade_pilaster", ctags)
        self.assertIn("cantilever_slab", ctags)
        self.assertIn("balustrade_railing", ctags)
        self.assertIn("gate_pillar", ctags)
        gables = [e for e in custom_bp["elements"] if e.get("kind") == "gable_roof"]
        self.assertTrue(gables and abs(float(gables[0].get("overhang") or 0) - 0.85) < 0.02)

    def test_zero_vertical_air_gaps_across_archetypes(self):
        ignore_tags = {"yard_turf", "front_court", "driveway", "veranda_awning", "sloped_awning", "left_blade_fin", "party_wall"}
        orig_res = aa_template_3d.resolve_archetype_id
        for aid in sorted(aa_template_3d._ARCHETYPE_BUILDERS.keys()):
            for fls in (1, 2, 3):
                for rk in ("japanese", "gable", "flat"):
                    aa_template_3d.resolve_archetype_id = lambda *a, _aid=aid, **kw: _aid
                    try:
                        bp = aa_template_3d.compile_template_3d_blueprint(
                            {"site": {"width_m": 10.0, "depth_m": 16.0}, "floors": fls, "floor_height_m": 3.4, "roof_type": rk},
                            {"floors": fls, "landWidth": 10.0, "landLength": 16.0, "roofType": rk},
                        )
                    finally:
                        aa_template_3d.resolve_archetype_id = orig_res
                    ivs = []
                    for e in bp["elements"]:
                        if e.get("partId") not in ("plinth", "slab", "wall", "cornice", "roof") or e.get("tag") in ignore_tags:
                            continue
                        pos, sz = e.get("pos") or [0, 0, 0], e.get("size") or [0, 0, 0]
                        ymin, ymax = (pos[1], pos[1] + sz[1]) if e.get("kind") in ("hip_roof", "gable_roof") else (pos[1] - sz[1] * 0.5, pos[1] + sz[1] * 0.5)
                        if ymax > ymin + 0.01:
                            ivs.append((ymin, ymax))
                    ivs.sort()
                    cur_lo, cur_hi = ivs[0]
                    for a, b in ivs[1:]:
                        self.assertLessEqual(a, cur_hi + 0.015, f"Vertical air gap in {aid} {fls}F {rk}: {cur_hi:.3f} -> {a:.3f}")
                        cur_hi = max(cur_hi, b)


if __name__ == "__main__":
    unittest.main()
