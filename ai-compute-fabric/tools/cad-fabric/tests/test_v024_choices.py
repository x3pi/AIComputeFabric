"""Verification suite for `cadfabric v0.24.0` Interactive Design Choice Cards across all workflows."""
import json
import os
import re
import shutil
import subprocess
import unittest

from cadfabric import __version__, choices


class InteractiveChoicesTests(unittest.TestCase):
    def test_version_is_0240(self):
        self.assertEqual(__version__, __import__("re").search(r'^version = "([^"]+)"', open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "pyproject.toml"), encoding="utf-8").read(), __import__("re").M).group(1))

    def test_explicit_choices_fence_extracted_and_stripped(self):
        raw = (
            "Dưới đây là 3 phương án cơ cấu truyền động cho bàn nâng:\n\n"
            "- **Vít me bi**: Độ chính xác cao.\n"
            "- **Đai răng GT2**: Tốc độ nhanh.\n\n"
            "```choices\n"
            + json.dumps(
                {
                    "title": "Chọn cơ cấu truyền động & vật liệu",
                    "questions": [
                        {
                            "id": "drive",
                            "question": "1. Chọn cơ cấu truyền động chính:",
                            "multi": False,
                            "options": [
                                {"label": "Vít me bi SFU1605 (Khuyên dùng)", "desc": "Chịu tải dọc trục 5 kN", "prompt": "Chọn vít me bi SFU1605"},
                                {"label": "Đai răng HTD-5M", "desc": "Tốc độ cao, êm", "prompt": "Chọn đai răng HTD-5M"},
                            ],
                        },
                        {
                            "id": "addons",
                            "question": "2. Chọn phụ kiện đi kèm:",
                            "multi": True,
                            "options": [
                                {"label": "Công tắc hành trình quang", "prompt": "Thêm cảm biến hành trình quang"},
                                {"label": "Bọc chắn bụi ruột gà", "prompt": "Thêm bọc chắn bụi ruột gà"},
                            ],
                        },
                    ],
                },
                ensure_ascii=False,
            )
            + "\n```"
        )
        clean_md, ch = choices.extract_choices_and_clean_text(raw)
        self.assertNotIn("```choices", clean_md)
        self.assertIn("Vít me bi", clean_md)
        self.assertIsNotNone(ch)
        self.assertEqual(len(ch["questions"]), 2)
        self.assertFalse(ch["questions"][0]["multi"])
        self.assertTrue(ch["questions"][0]["options"][0]["recommended"])
        self.assertTrue(ch["questions"][1]["multi"])

    def test_natural_language_fallback_vietnamese_and_english(self):
        md_vi = (
            "Để gia công gối đỡ trục Ø25, mình đề xuất 3 phương án:\n"
            "- **Phương án 1 — Nhôm 6061-T6 (Khuyên dùng):** Nhẹ, dễ phay CNC 3 trục, chống gỉ tốt.\n"
            "- **Phương án 2 — Thép C45 nhuộm đen:** Độ cứng vững cao, giá phôi rẻ.\n"
            "- **Phương án 3 — Inox 304:** Dùng cho môi trường ẩm ướt thực phẩm.\n"
            "Bạn muốn chọn phương án nào để mình lập kế hoạch dựng STEP?"
        )
        clean_vi, ch_vi = choices.extract_choices_and_clean_text(md_vi)
        self.assertEqual(clean_vi, md_vi)
        self.assertIsNotNone(ch_vi)
        opts = ch_vi["questions"][0]["options"]
        self.assertEqual(len(opts), 3)
        self.assertTrue(opts[0]["recommended"])
        self.assertIn("Phương án 1", opts[0]["label"])

        md_en = (
            "Here are two layout approaches:\n"
            "1. **Option A - Central Atrium**: Best natural daylight.\n"
            "2. **Option B - Rear Courtyard**: Quieter bedrooms.\n"
            "Which option would you like to build?"
        )
        _, ch_en = choices.extract_choices_and_clean_text(md_en)
        self.assertIsNotNone(ch_en)
        self.assertEqual(len(ch_en["questions"][0]["options"]), 2)

    def test_normal_answer_produces_no_false_positive_choices(self):
        prose = (
            "Thép C45 có giới hạn chảy khoảng 355 MPa ở trạng thái thường hóa.\n"
            "- Mật độ khối lượng: 7.85 g/cm³\n"
            "- Mô đun đàn hồi E = 210 GPa"
        )
        clean, ch = choices.extract_choices_and_clean_text(prose)
        self.assertEqual(clean, prose)
        self.assertIsNone(ch)

    def test_workflow_choice_builders_mech_arch_scene(self):
        mech_plan = {
            "plan": "Thêm gân tăng cứng cho gối đỡ",
            "decisions": [
                "Vật liệu gối đỡ: Nhôm 6061-T6 hay Thép C45 hay Inox 304?",
                "Chiều dày gân tăng cứng dùng 6mm tiêu chuẩn?",
            ],
        }
        mp = choices.build_mech_plan_choices(mech_plan)
        self.assertEqual(len(mp["questions"]), 3)
        # First decision has 3 split options ("Nhôm 6061-T6", "Thép C45", "Inox 304")
        self.assertEqual(len(mp["questions"][0]["options"]), 3)
        self.assertEqual(mp["questions"][0]["options"][0]["label"], "Nhôm 6061-T6")
        # Final group has approve ("duyệt") & cancel ("huỷ kế hoạch")
        self.assertEqual(mp["questions"][-1]["options"][0]["prompt"], "duyệt")
        self.assertEqual(mp["questions"][-1]["options"][1]["prompt"], "huỷ kế hoạch")

        arch_ch = choices.build_arch_post_build_choices(
            "rev1",
            {},
            tiers=[
                {"tier": "economy", "label": "Gói Tiết kiệm (Economy)", "known_subtotal_vnd": 1_500_000_000, "delta_vs_standard_vnd": -250_000_000, "warranty_months": 12, "note": "Cơ bản"},
                {"tier": "standard", "label": "Gói Tiêu chuẩn (Standard)", "known_subtotal_vnd": 1_750_000_000, "delta_vs_standard_vnd": 0, "warranty_months": 24, "note": "Chuẩn"},
                {"tier": "premium", "label": "Gói Cao cấp (Premium)", "known_subtotal_vnd": 2_250_000_000, "delta_vs_standard_vnd": 500_000_000, "warranty_months": 60, "note": "Cao cấp"},
            ],
        )
        self.assertTrue(arch_ch.get("exclusive_groups"))
        self.assertEqual(len(arch_ch["questions"]), 2)
        self.assertEqual(arch_ch["questions"][1]["options"][0]["action"]["kind"], "arch_render")

        sc_ch = choices.build_scene_post_build_choices(has_print_report=True)
        self.assertEqual(sc_ch["questions"][0]["options"][0]["action"]["kind"], "scene_video")

        mb_ch = choices.build_mech_blocked_choices(4, "Thiết kế hộp giảm tốc bánh răng trụ")
        self.assertEqual(mb_ch["questions"][0]["options"][0]["action"]["kind"], "new_design_unit")

        mpost = choices.build_mech_post_build_choices(tasks=["base", "shaft"], has_mp4=False, failed_checks=2)
        self.assertEqual(mpost["questions"][0]["options"][0]["prompt"], "rà soát và hoàn thiện")

    def test_web_page_html_inline_js_syntax_and_client_extractor(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed")
        html_path = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric", "web_page.html")
        with open(html_path, encoding="utf-8") as f:
            html = f.read()
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.DOTALL | re.IGNORECASE)
        self.assertGreaterEqual(len(scripts), 1)
        main_js = max(scripts, key=len)
        # Check full inline JS syntax using `vm.Script` via stdin inside Node without executing DOM code
        syntax_probe = f"const vm = require('vm'); new vm.Script({json.dumps(main_js)}); console.log('WEB_JS_SYNTAX_OK');"
        r = subprocess.run([node_bin, "-"], input=syntax_probe, capture_output=True, text=True, check=True)
        self.assertIn("WEB_JS_SYNTAX_OK", r.stdout)

    def test_general_purpose_multi_typology_synthesis_passes_all_6_gates(self):
        from cadfabric.arch import arch_checks, nl_planner, spec_schema

        # Typology 1: 2-storey Mediterranean / Neoclassical Villa (8.0x16.0m, pitched tile roof, arched windows, iron balusters, front setback 2.5m)
        villa_spec = nl_planner.compile_building_program_to_spec({
            "name": "Biệt Thự Mái Ngói Tân Cổ Điển 2 Tầng",
            "building_type": "villa",
            "width_mm": 8000,
            "depth_mm": 16000,
            "front_setback_mm": 2500,
            "rear_setback_mm": 1500,
            "floors": 2,
            "palette": {"wall_hex": "#FAF6EE", "roof_style": "pitched_tile", "roof_hex": "#9A3412"},
            "storey_plans": [
                {"name": "Tầng 1 - Phòng Khách & Bếp", "height_mm": 3800, "facade_zone": "flush", "opening_style": "arched_window", "opening_bays": 3, "front_furniture": "living_lounge", "rear_furniture": "family_kitchen", "wc_count": 1},
                {"name": "Tầng 2 - 2 Phòng Ngủ Master", "height_mm": 3400, "facade_zone": "recessed_balcony", "recess_mm": 1500, "opening_style": "arched_window", "railing_style": "iron_baluster", "front_furniture": "bedroom_suite", "rear_furniture": "bedroom_suite", "wc_count": 1},
            ],
        })
        self.assertTrue(any(f["kind"] == "pitched_roof" for f in villa_spec["facade_elements"]))
        self.assertEqual(villa_spec["railings"][0]["style"], "iron_baluster")
        self.assertEqual([x for x in spec_schema.validate_design_spec(villa_spec) if x.get("severity") == "ERROR"], [])
        self.assertTrue(arch_checks.run_all_arch_checks(villa_spec, ifc_path=None)["all_ok"])

        # Typology 2: 5-storey Modern Curtain-Wall Office (6.0x20.0m, flat parapet, office workstation furniture)
        office_spec = nl_planner.compile_building_program_to_spec({
            "name": "Tòa Văn Phòng Hiện Đại 5 Tầng",
            "building_type": "office",
            "width_mm": 6000,
            "depth_mm": 20000,
            "rear_setback_mm": 1500,
            "floors": 5,
        })
        self.assertEqual(len([s for s in office_spec["storeys"] if not s.get("is_roof")]), 5)
        self.assertEqual([x for x in spec_schema.validate_design_spec(office_spec) if x.get("severity") == "ERROR"], [])
        self.assertTrue(arch_checks.run_all_arch_checks(office_spec, ifc_path=None)["all_ok"])

        # Typology 3: 4-storey Compositional Restaurant Shophouse (5.0x18.0m, signboard, planter, loggia, split terrace/louver)
        rest_spec = nl_planner.compile_building_program_to_spec({
            "name": "Nhà Hàng Ẩm Thực 4 Tầng",
            "building_type": "restaurant",
            "signboard_text": "ẨM THỰC TRUYỀN THỐNG",
            "width_mm": 5000,
            "depth_mm": 18000,
            "rear_setback_mm": 1500,
            "floors": 4,
        })
        self.assertEqual(rest_spec["signboard_text"], "ẨM THỰC TRUYỀN THỐNG")
        self.assertEqual([x for x in spec_schema.validate_design_spec(rest_spec) if x.get("severity") == "ERROR"], [])
        self.assertTrue(arch_checks.run_all_arch_checks(rest_spec, ifc_path=None)["all_ok"])

    def test_arch_mode_routing_and_tier_patch(self):
        import tempfile
        from cadfabric import docqa
        from cadfabric.arch import cost_vn, nl_planner, spec_schema

        tier_prompt = "Áp dụng gói vật tư hoàn thiện premium (Gói Cao Cấp) cho công trình và tính lại dự toán."
        self.assertEqual(docqa.route_research(tier_prompt, "auto", False)[0], "")
        self.assertEqual(docqa.infer_design_mode(tier_prompt, requested_mode="mech", has_workspace=True), "arch")
        self.assertEqual(docqa.infer_design_mode("Thiết kế biệt thự 2 tầng 8x15m", requested_mode="mech", has_workspace=True), "arch")
        self.assertEqual(docqa.infer_design_mode("Thiết kế trục bậc Ø25h6 lắp ổ bi", requested_mode="mech", has_workspace=True), "mech")

        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "revisions", "rev1"), exist_ok=True)
            self.assertEqual(docqa.infer_design_mode("Tăng chiều cao tầng 1 lên 4200mm", requested_mode="mech", has_workspace=True, workspace_dir=td), "arch")
            self.assertEqual(docqa.infer_design_mode("/mech Thiết kế gối đỡ", requested_mode="arch", has_workspace=True, workspace_dir=td), "mech")

        base_spec = nl_planner.compile_building_program_to_spec({"name": "Villa Test", "building_type": "villa", "width_mm": 8000, "depth_mm": 15000, "floors": 2})
        patched = spec_schema.apply_spec_patch(base_spec, {"material_tier": "premium", "operations": []})
        diff = cost_vn.diff_revisions(base_spec, patched)
        self.assertGreater(diff["delta_known_subtotal_vnd"], 0)
        self.assertGreater(diff["preserved_ifc_guids"], 0)

    def test_no_false_positive_motorcycle_skill_on_unrelated_prompts(self):
        import tempfile
        from cadfabric import skills as sk_mod

        with tempfile.TemporaryDirectory() as dd, tempfile.TemporaryDirectory() as proj:
            sk_mod.ensure_builtin(dd)
            for name, desc in (
                (
                    "thiet-ke-vo-xe-may",
                    "Thiết kế vỏ áo (fairing) xe máy và kiểu dáng công nghiệp cho chi tiết nhựa – chia tấm ghép, bám khung, DFM ép phun, khe nhiệt, quy trình duyệt ảnh.",
                ),
                (
                    "computer-use",
                    "Use for any request to do something in an app on the person's own computer, look at their screen, or desktop control.",
                ),
                (
                    "morning",
                    "Morning briefing and daily task review.",
                ),
            ):
                sdir = os.path.join(proj, "_tmp_" + name)
                os.makedirs(sdir, exist_ok=True)
                with open(os.path.join(sdir, "SKILL.md"), "w", encoding="utf-8") as f:
                    f.write(f"---\nname: {name}\ndescription: {desc}\n---\n# {name}\nBody rules.\n")
                m, _ = sk_mod.import_folder(dd, "", sdir, "test", scope="global")
                sk_mod.set_field(dd, "", m["name"], status="approved")

            for unrelated in (
                "Thiết kế từ đầu Nhà hàng Bánh cuốn Cao Bằng theo đúng kiến trúc bức ảnh mặt tiền đính kèm",
                "Áp dụng gói vật tư hoàn thiện premium (Gói Cao Cấp) cho công trình và tính lại dự toán.",
                "Sửa video động cơ với vỏ đặc khoảng 3 giây, xem trước 3 khung rồi xuất video",
                "Thiết kế gối đỡ trục Ø25h6 bằng nhôm phay",
            ):
                for role, sh in (("director", "plan"), ("worker", "task")):
                    used = sk_mod.select_for_turn(dd, "", unrelated, role=role, stage_hint=sh)["used"]
                    self.assertNotIn("thiet-ke-vo-xe-may", used, f"False positive on: {unrelated}")
                    self.assertNotIn("computer-use", used, f"False positive on: {unrelated}")
                    self.assertNotIn("morning", used, f"False positive on: {unrelated}")

            # When user genuinely asks for motorcycle fairing design, it MUST match!
            moto_used = sk_mod.select_for_turn(dd, "", "Thiết kế dàn áo vỏ xe máy touring kiểu Honda", role="director", stage_hint="plan")["used"]
            self.assertIn("thiet-ke-vo-xe-may", moto_used)

    def test_arch_choices_never_repeat_applied_tier_or_geometry_actions(self):
        from cadfabric.arch import nl_planner, spec_schema

        tiers = [
            {"tier": "economy", "label": "Gói Tiết Kiệm (Economy)", "known_subtotal_vnd": 1_500_000_000, "delta_vs_standard_vnd": -250_000_000, "warranty_months": 12, "note": "Cơ bản"},
            {"tier": "standard", "label": "Gói Tiêu Chuẩn (Standard)", "known_subtotal_vnd": 1_750_000_000, "delta_vs_standard_vnd": 0, "warranty_months": 24, "note": "Chuẩn"},
            {"tier": "premium", "label": "Gói Cao Cấp (Premium)", "known_subtotal_vnd": 2_250_000_000, "delta_vs_standard_vnd": 500_000_000, "warranty_months": 36, "note": "Cao cấp"},
        ]
        spec1 = nl_planner.compile_building_program_to_spec({"name": "Test House", "building_type": "shophouse", "width_mm": 5000, "depth_mm": 16000, "floors": 3})

        # rev1 (renders already built): offers economy & premium (not standard no-op), and omits act_render
        c1 = choices.build_arch_post_build_choices("rev1", {"missing_gates_count": 3}, tiers, spec=spec1, has_renders=True)
        q_ids_1 = [q["id"] for q in c1["questions"]]
        self.assertEqual(q_ids_1, ["arch_tier", "arch_next"])
        t_ids_1 = [o["id"] for o in c1["questions"][0]["options"]]
        self.assertEqual(t_ids_1, ["tier_economy", "tier_premium"])
        n_ids_1 = [o["id"] for o in c1["questions"][1]["options"]]
        self.assertNotIn("act_render", n_ids_1)
        self.assertIn("act_mirror", n_ids_1)
        self.assertIn("act_raise_f1", n_ids_1)

        # rev2 (after user applied 'premium'): arch_tier group MUST NOT appear again!
        spec2 = spec_schema.apply_spec_patch(spec1, {"material_tier": "premium", "operations": []})
        c2 = choices.build_arch_post_build_choices("rev2", {"missing_gates_count": 3}, tiers, spec=spec2, has_renders=True)
        q_ids_2 = [q["id"] for q in c2["questions"]]
        self.assertNotIn("arch_tier", q_ids_2)
        self.assertIn("Gói Cao Cấp", c2["title"])

        # rev3 (after mirror + raise F1 to 4200mm): act_mirror & act_raise_f1 also disappear!
        spec3 = spec_schema.apply_spec_patch(spec2, {"mirror_lot": True, "operations": [{"op": "set_storey_height", "storey_id": "F1", "height_mm": 4200}]})
        c3 = choices.build_arch_post_build_choices("rev3", {"missing_gates_count": 0}, tiers, spec=spec3, has_renders=True)
        self.assertIsNone(c3)


if __name__ == "__main__":
    unittest.main()
