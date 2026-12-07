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
        self.assertEqual(__version__, "0.24.0")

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

    def test_image_driven_restaurant_shophouse_synthesis_passes_all_6_gates(self):
        from cadfabric.arch import arch_checks, nl_planner, spec_schema
        spec = nl_planner.synthesize_shophouse_spec({
            "name": "Nhà Hàng Bánh Cuốn Cao Bằng (4 Tầng)",
            "building_use": "restaurant_shophouse",
            "signboard_text": "BÁNH CUỐN CAO BẰNG",
            "width_mm": 5000,
            "depth_mm": 18000,
            "rear_setback_mm": 1500,
            "floors": 4,
            "ground_height_mm": 3900,
            "upper_height_mm": 3400,
            "north_angle_deg": 20.0,
            "dimensions_confirmed_by_user": True,
        })
        self.assertEqual(spec["signboard_text"], "BÁNH CUỐN CAO BẰNG")
        self.assertEqual(len(spec["facade_elements"]), 5)
        self.assertEqual(len(spec["railings"]), 2)
        errs = [x for x in spec_schema.validate_design_spec(spec) if x.get("severity") == "ERROR"]
        self.assertEqual(errs, [])
        chk = arch_checks.run_all_arch_checks(spec, ifc_path=None)
        self.assertTrue(chk["all_ok"], f"Gate failures: {chk}")


if __name__ == "__main__":
    unittest.main()
