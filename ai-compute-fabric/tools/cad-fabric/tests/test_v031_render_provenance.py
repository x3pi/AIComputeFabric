"""Pictures delivered must provably show THIS revision's design (hash evidence), and design furniture in
ArchViz stills must keep design size (G13)."""
import hashlib
import json
import os
import tempfile
import unittest
import zipfile

from cadfabric.arch import engine
from cadfabric.arch.archviz import qa
from cadfabric.arch.archviz.pipeline import _collect_engineering_hashes


def _sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _w(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())


class _Rev:
    def __init__(self, root):
        self.proj = root
        self.r = os.path.join(root, "revisions", "rev1")
        _w(os.path.join(self.r, "design_spec.json"), '{"a": 1}')
        for rel in ("drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf", "drawings/A01_Mat_Bang_Cac_Tang.dxf",
                    "drawings/A02_Mat_Dung_Va_Mat_Cat_AA.dxf", "build/design.ifc", "build/building_visual_full.glb",
                    "build/architecture_studio.blend", "cost/boq.xlsx", "cost/bom_procurement.csv"):
            _w(os.path.join(self.r, rel), "x-" + rel)
        self.manifest()

    def manifest(self):
        _w(os.path.join(self.r, "manifest.json"), json.dumps(
            {"artifacts": [{"rel_path": "design_spec.json", "sha256": _sha(os.path.join(self.r, "design_spec.json"))}]}))

    def archviz(self, g14="PASS"):
        _w(os.path.join(self.r, "archviz/reports/qa_report.json"),
           json.dumps({"gates": {"gates": [{"gate": "G14_model_consistency", "status": g14}]}}))
        _w(os.path.join(self.r, "archviz/reports/baseline.json"),
           json.dumps({"engineering_sha256": _collect_engineering_hashes(self.r)}))
        _w(os.path.join(self.r, "archviz/renders/final/05_interior.png"), b"AV")

    def quick(self, mc_issues=()):
        _w(os.path.join(self.r, "renders/05_interior.png"), b"Q")
        _w(os.path.join(self.r, "renders/render_stamp.json"), json.dumps(
            {"design_spec_sha256": _sha(os.path.join(self.r, "design_spec.json")),
             "design_ifc_sha256": _sha(os.path.join(self.r, "build/design.ifc")), "files": ["05_interior.png"],
             "model_consistency_issues": list(mc_issues)}))


def _names(zp):
    with zipfile.ZipFile(zp) as z:
        return z.namelist(), json.loads(z.read("00_Nguon_Goc_Anh_Render.json"))


class PackageImagesProvenance(unittest.TestCase):
    def test_archviz_wins_and_folder_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            rv = _Rev(d); rv.quick(); rv.archviz()
            res = engine.package_handover_zip(d, "rev1")
            names, prov = _names(res["zip_path"])
            self.assertIn("06_Anh_Dien_Hoa_ArchViz/05_interior.png", names)
            self.assertFalse(any("Dung_Nhanh" in n for n in names))
            self.assertEqual(prov["images_kind"], "archviz")

    def test_stale_archviz_falls_back_to_labelled_quick_renders(self):
        with tempfile.TemporaryDirectory() as d:
            rv = _Rev(d); rv.archviz()
            _w(os.path.join(rv.r, "build/design.ifc"), "rebuilt-different")   # build changed after archviz
            rv.quick()
            res = engine.package_handover_zip(d, "rev1")
            names, prov = _names(res["zip_path"])
            self.assertIn("06_Anh_Dung_Nhanh_Kiem_Tra_KHONG_PHAI_DIEN_HOA/05_interior.png", names)
            self.assertFalse(any("ArchViz" in n for n in names))
            self.assertIn("design.ifc", prov["archviz_stale_files"])

    def test_archviz_whose_model_differs_from_the_design_geometry_is_not_delivered(self):
        # 0.32 G14: the ArchViz scene must be measured equal to the built geometry (stairs, real chairs)
        with tempfile.TemporaryDirectory() as d:
            rv = _Rev(d); rv.quick(); rv.archviz(g14="FAIL")
            names, prov = _names(engine.package_handover_zip(d, "rev1")["zip_path"])
            self.assertFalse(any("ArchViz" in n for n in names))
            self.assertIn("06_Anh_Dung_Nhanh_Kiem_Tra_KHONG_PHAI_DIEN_HOA/05_interior.png", names)

    def test_quick_renders_from_a_model_that_differs_are_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            rv = _Rev(d); rv.quick(mc_issues=["[mô hình 3D] STAIR-F1: treads = 22, hình học dựng = 23"])
            res = engine.package_handover_zip(d, "rev1")
            names, prov = _names(res["zip_path"])
            self.assertFalse(any(n.endswith(".png") for n in names))
            self.assertTrue(any("mô hình 3D lệch" in r for r in res["images_not_included_reasons"]), res)

    def test_unstamped_or_stale_pictures_are_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            rv = _Rev(d); rv.quick()
            _w(os.path.join(rv.r, "renders/render_stamp.json"), json.dumps({"design_spec_sha256": "old", "files": ["05_interior.png"]}))
            res = engine.package_handover_zip(d, "rev1")
            names, prov = _names(res["zip_path"])
            self.assertFalse(any(n.endswith(".png") for n in names))
            self.assertIsNone(prov["images_kind"])
            self.assertTrue(res["images_not_included_reasons"])

    def test_quick_stamp_must_match_both_spec_and_ifc(self):
        for bad in ("design_spec_sha256", "design_ifc_sha256"):
            with tempfile.TemporaryDirectory() as d:
                rv = _Rev(d); rv.quick()
                sp = os.path.join(rv.r, "renders/render_stamp.json")
                st = json.load(open(sp)); st[bad] = "0" * 64
                _w(sp, json.dumps(st))
                res = engine.package_handover_zip(d, "rev1")
                self.assertEqual(res["images_count"], 0, bad)

    def test_spec_edited_after_build_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            rv = _Rev(d); rv.archviz()
            _w(os.path.join(rv.r, "design_spec.json"), '{"a": 2}')
            with self.assertRaises(RuntimeError):
                engine.package_handover_zip(d, "rev1")


class DesignFurnitureFidelity(unittest.TestCase):
    RULES = {"gates": {"design_furniture_fidelity": {"footprint_ratio_max": 1.1, "height_ratio_max": 1.15}}}

    def _r(self, fp, h, role="APPROVED_PRODUCT"):
        return {"status": "REPLACED", "role": role, "object_id": "o", "asset_id": "a", "slot_m": [0.42, 0.4, 0.79],
                "footprint_ratio": fp, "real_height_m": h}

    def test_oversized_design_chair_fails(self):
        g = qa.evaluate_g13_design_furniture([self._r(1.438, 1.034)], self.RULES)
        self.assertEqual(g["status"], "FAIL")

    def test_wide_chair_fails_even_if_height_fits(self):
        self.assertEqual(qa.evaluate_g13_design_furniture([self._r(1.3, 0.8)], self.RULES)["status"], "FAIL")

    def test_tall_chair_fails_even_if_footprint_fits(self):
        self.assertEqual(qa.evaluate_g13_design_furniture([self._r(1.05, 0.95)], self.RULES)["status"], "FAIL")

    def test_close_fit_passes_and_dressing_is_skipped(self):
        self.assertEqual(qa.evaluate_g13_design_furniture([self._r(1.08, 0.85)], self.RULES)["status"], "PASS")
        g = qa.evaluate_g13_design_furniture([self._r(2.0, 2.0, role="VISUAL_ONLY")], self.RULES)
        self.assertEqual((g["status"], g["rows"]), ("PASS", []))

    def test_warn_mode_from_data(self):
        rules = {"gates": {"design_furniture_fidelity": {"enforce": "warn"}}}
        g = qa.evaluate_g13_design_furniture([self._r(1.438, 1.034)], rules)
        self.assertEqual(g["status"], "PASS")
        self.assertTrue(g["warnings"])


if __name__ == "__main__":
    unittest.main()
