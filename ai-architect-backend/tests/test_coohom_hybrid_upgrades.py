"""End-to-end verification tests for the 5 Coohom-Speed × OpenBIM Hybrid upgrades."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

import ezdxf
from PIL import Image, ImageDraw, ImageFont

REPO_BACKEND_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if REPO_BACKEND_SRC not in sys.path:
    sys.path.insert(0, REPO_BACKEND_SRC)

from ai_architect_backend.arch import (  # noqa: E402
    aa_blender_viz,
    cell_topology,
    dxf_floorplan_parser,
    engine as E,
    floorplan_raster_vectorizer,
    floorplan_sync,
    warm_blender_client,
)
from ai_architect_backend.arch.archviz import scene_manifest  # noqa: E402


def _build_synthetic_vn_townhouse_dxf(path: str) -> None:
    """Create a realistic messy AutoCAD DXF (double-line 220/110mm walls, noise layers, arcs, labels)."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # mm
    msp = doc.modelspace()

    for lname in ("WALL_EXT", "WALL_INT", "DIM", "HATCH", "FURN", "TEXT_ROOM", "WIN"):
        if lname not in doc.layers:
            doc.layers.add(lname)

    def add_wall_pair(x1, y1, x2, y2, thick, layer):
        import math
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        nx, ny = -dy / ln * (thick * 0.5), dx / ln * (thick * 0.5)
        msp.add_line((x1 + nx, y1 + ny), (x2 + nx, y2 + ny), dxfattribs={"layer": layer})
        msp.add_line((x1 - nx, y1 - ny), (x2 - nx, y2 - ny), dxfattribs={"layer": layer})

    # 5m x 12m shell (220mm exterior walls)
    add_wall_pair(0, 0, 5000, 0, 220, "WALL_EXT")
    add_wall_pair(5000, 0, 5000, 12000, 220, "WALL_EXT")
    add_wall_pair(0, 12000, 5000, 12000, 220, "WALL_EXT")
    add_wall_pair(0, 0, 0, 12000, 220, "WALL_EXT")

    # Interior 110mm partitions splitting into 4 rooms:
    # Rear: Bếp & Ăn (y=0..4000), Mid-left: WC (0..2000, 4000..7000), Mid-right: Phòng ngủ (2000..5000, 4000..7000),
    # Front: Phòng khách (0..5000, 7000..12000)
    add_wall_pair(0, 4000, 5000, 4000, 110, "WALL_INT")
    add_wall_pair(0, 7000, 5000, 7000, 110, "WALL_INT")
    add_wall_pair(2000, 4000, 2000, 7000, 110, "WALL_INT")

    # Noise layers that MUST be ignored (DIM, HATCH, FURN)
    msp.add_line((0, -600), (5000, -600), dxfattribs={"layer": "DIM"})
    msp.add_line((500, 500), (4500, 3500), dxfattribs={"layer": "HATCH"})
    msp.add_lwpolyline([(1000, 8000), (3200, 8000), (3200, 9000), (1000, 9000)], close=True, dxfattribs={"layer": "FURN"})

    # Door swing arcs (90 deg, R=900mm and R=750mm)
    msp.add_arc((2100, 12000), radius=900, start_angle=0, end_angle=90, dxfattribs={"layer": "WALL_EXT"})
    msp.add_arc((2000, 5500), radius=750, start_angle=90, end_angle=180, dxfattribs={"layer": "WALL_INT"})

    # Window on rear exterior wall (y=0)
    msp.add_line((1500, 0), (3100, 0), dxfattribs={"layer": "WIN"})

    # Room labels
    msp.add_text("Bep & An", dxfattribs={"layer": "TEXT_ROOM", "height": 220, "insert": (2400, 2000)})
    msp.add_text("WC", dxfattribs={"layer": "TEXT_ROOM", "height": 200, "insert": (1000, 5500)})
    msp.add_text("Phong ngu", dxfattribs={"layer": "TEXT_ROOM", "height": 220, "insert": (3500, 5500)})
    msp.add_text("Phong khach", dxfattribs={"layer": "TEXT_ROOM", "height": 240, "insert": (2500, 9500)})

    doc.saveas(path)


def _build_synthetic_floorplan_png(path: str) -> None:
    """Create a noisy/shaded 2D floorplan raster with thick walls, thin furniture lines, and room text."""
    w, h = 700, 1100
    img = Image.new("L", (w, h), 245)
    # Apply uneven lighting gradient across X to challenge global thresholding
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = max(165, min(252, int(248 - (x / w) * 65)))

    draw = ImageDraw.Draw(img)
    # Thick outer & inner structural walls (14px thick)
    draw.rectangle([70, 90, 630, 1010], outline=18, width=16)
    draw.line([70, 420, 630, 420], fill=18, width=14)
    draw.line([70, 720, 630, 720], fill=18, width=14)
    draw.line([310, 420, 310, 720], fill=18, width=14)

    # Thin 1px furniture & dimension clutter (should be suppressed by EDT)
    draw.rectangle([120, 140, 280, 260], outline=60, width=1)
    draw.line([70, 65, 630, 65], fill=65, width=1)

    # Crisp dark room labels & dim number for Tesseract OCR
    font = ImageFont.load_default(size=32) if hasattr(ImageFont, "load_default") else ImageFont.load_default()
    draw.text((290, 14), "5000", fill=10, font=font)
    draw.text((260, 230), "LIVING", fill=10, font=font)
    draw.text((140, 540), "WC", fill=10, font=font)
    draw.text((400, 540), "BEDROOM", fill=10, font=font)
    draw.text((250, 840), "KITCHEN", fill=10, font=font)
    img.save(path)


class TestCoohomHybridUpgrades(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(prefix="test-coohom-hybrid-")

    def tearDown(self) -> None:
        warm_blender_client.shutdown_warm_blender()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_dxf_wall_pair_parser_and_bim_ifc_compile(self) -> None:
        dxf_path = os.path.join(self.tmpdir, "townhouse.dxf")
        _build_synthetic_vn_townhouse_dxf(dxf_path)

        planar = dxf_floorplan_parser.parse_dxf_to_planar_graph(dxf_path)
        self.assertTrue(planar["ok"])
        self.assertEqual(planar["site_width_mm"], 5000)
        self.assertEqual(planar["site_depth_mm"], 12000)
        self.assertGreaterEqual(planar["stats"]["wall_pairs_found"], 7)
        self.assertLess(planar["stats"]["payload_bytes"], 20000)

        thicknesses = {w["thickness_mm"] for w in planar["walls"]}
        self.assertIn(220, thicknesses)
        self.assertIn(110, thicknesses)

        op_kinds = {op["kind"] for op in planar["openings"]}
        self.assertIn("door", op_kinds)
        self.assertIn("window", op_kinds)

        self.assertEqual(len(planar["rooms"]), 4)
        room_kinds = {r["kind"] for r in planar["rooms"]}
        self.assertEqual(room_kinds, {"living", "kitchen_dining", "bedroom", "wc"})

        proj_root = os.path.join(self.tmpdir, "projects")
        res = dxf_floorplan_parser.dxf_floorplan_to_bim(
            proj_root,
            dxf_path,
            floors=1,
            project_code="DXF-TEST01",
            build_ifc=True,
            build_glb=True,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(os.path.isfile(res["outputs"]["ifc_path"]))
        self.assertTrue(os.path.isfile(res["outputs"]["glb_path"]))

    def test_02_decoupled_manifest_instancing_and_transform_patch(self) -> None:
        fixtures = []
        skus = ["FURN-SOFA-LIVING-SET", "FURN-DINING-TABLE-4SEAT", "FURN-BED-DOUBLE-1800", "SAN-TOILET-1PC-305"]
        for i in range(120):
            sku = skus[i % len(skus)]
            fixtures.append({
                "id": f"FX-{i+1}",
                "sku": sku,
                "storey_id": "F1",
                "space_id": "SP-1",
                "pos_mm": [1000 + (i % 10) * 300, 2000 + (i // 10) * 500, 0],
                "rot_deg": (i * 90) % 360,
                "license_id": "STUDIO_PROPRIETARY" if i % 4 == 0 else "CC0-1.0",
            })
        spec = {
            "project_id": "MANI-TEST",
            "site": {"width_mm": 5000, "depth_mm": 18000},
            "storeys": [{"id": "F1", "name": "Tầng 1", "elevation_mm": 0, "height_mm": 3400}],
            "walls": [{"id": "W1"}],
            "openings": [],
            "slabs": [],
            "fixtures": fixtures,
        }
        manifest = scene_manifest.build_decoupled_scene_manifest(spec, self.tmpdir)
        self.assertEqual(manifest["stats"]["unique_assets"], 4)
        self.assertEqual(manifest["stats"]["total_instances"], 120)
        self.assertEqual(manifest["stats"]["instanced_groups"], 4)
        self.assertLess(manifest["stats"]["manifest_bytes"], 50000)
        self.assertTrue(manifest["asset_catalog"]["FURN-SOFA-LIVING-SET"]["hero_server_only"])

        patched = scene_manifest.apply_manifest_transform_patch(
            spec,
            [{"id": "FX-1", "position_m": [2.5, 0.0, 6.2], "rotation_rad": [0.0, 1.5708, 0.0], "scale": [1.0, 1.0, 1.0]}],
        )
        self.assertEqual(patched["fixtures"][0]["pos_mm"], [2500, 6200, 0])
        self.assertEqual(patched["fixtures"][0]["rot_deg"], 90)

    def test_03_floorplan_raster_vectorizer_adaptive_and_ocr(self) -> None:
        img_path = os.path.join(self.tmpdir, "plan_noisy.png")
        _build_synthetic_floorplan_png(img_path)

        res = floorplan_raster_vectorizer.vectorize_floorplan_image(img_path, 5000, 12000)
        self.assertEqual(res["extraction_confidence"], "high")
        self.assertGreaterEqual(res["detected_rooms_count"], 4)
        self.assertGreaterEqual(len(res["walls_mm"]), 6)
        self.assertIn(5000, res["ocr_dims_mm"])
        detected_kinds = {r["kind"] for r in res["rooms_program"]}
        self.assertTrue({"living", "wc", "bedroom", "kitchen_dining"}.issubset(detected_kinds))

    def test_04_floorplan_sync_l_shape_polygon_mm(self) -> None:
        # Build minimal project spec
        proj_root = os.path.join(self.tmpdir, "projs")
        dxf_path = os.path.join(self.tmpdir, "base.dxf")
        _build_synthetic_vn_townhouse_dxf(dxf_path)
        res = dxf_floorplan_parser.dxf_floorplan_to_bim(
            proj_root, dxf_path, floors=1, project_code="POLY-SYNC", build_ifc=False, build_glb=False
        )
        pdir = res["project_dir"]
        rev = res["rev"]

        # Send L-shaped room polygon from 2D frontend (5m x 12m building)
        l_poly_m = [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0], [2.5, 4.0], [2.5, 7.0], [0.0, 7.0]]
        sync_res = floorplan_sync.sync_floorplan_2d_to_spec(
            pdir,
            rev,
            {
                "source": "cadfabric",
                "buildingWidth": 5.0,
                "buildingLength": 12.0,
                "floors": [
                    {
                        "floorNumber": 1,
                        "rooms": [
                            {
                                "id": "SP-L-SHAPE",
                                "name": "Phòng khách chữ L",
                                "kind": "living",
                                "x": 0.0,
                                "y": 0.0,
                                "w": 5.0,
                                "h": 7.0,
                                "polygon": l_poly_m,
                            }
                        ],
                        "walls": [
                            {"id": "W1", "x1": 0, "y1": 0, "x2": 5, "y2": 0, "isExterior": True, "thickness": 0.22},
                            {"id": "W2", "x1": 5, "y1": 0, "x2": 5, "y2": 12, "isExterior": True, "thickness": 0.22},
                            {"id": "W3", "x1": 0, "y1": 12, "x2": 5, "y2": 12, "isExterior": True, "thickness": 0.22},
                            {"id": "W4", "x1": 0, "y1": 0, "x2": 0, "y2": 12, "isExterior": True, "thickness": 0.22},
                        ],
                        "openings": [],
                    }
                ],
            },
            freeze_architecture=False,
        )
        self.assertTrue(sync_res.get("ok"))
        spec_after, _ = E.load_spec(pdir, rev)
        sp_l = next(s for s in spec_after["spaces"] if s["id"] == "SP-L-SHAPE")
        self.assertIn("polygon_mm", sp_l)
        # True L-shape area = 5*4 + 2.5*3 = 27.5 m2 (vs 35.0 m2 bounding rect)
        poly = cell_topology.space_polygon(sp_l)
        self.assertAlmostEqual(poly.area * 1e-6, 27.5, places=2)

    def test_05_warm_blender_optix_fast_preview_and_delta_reuse(self) -> None:
        sample_proj = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "ai-architect", ".data", "projects", "aa-arc-villa2f")
        )
        if not os.path.isfile(os.path.join(sample_proj, "revisions", "rev1", "design_spec.json")):
            self.skipTest("Sample project aa-arc-villa2f not present")

        # Copy spec into tmpdir so we don't mutate sample project outputs
        tmp_proj = os.path.join(self.tmpdir, "villa_tmp")
        rev_dir = os.path.join(tmp_proj, "revisions", "rev1")
        os.makedirs(rev_dir, exist_ok=True)
        shutil.copyfile(
            os.path.join(sample_proj, "revisions", "rev1", "design_spec.json"),
            os.path.join(rev_dir, "design_spec.json"),
        )

        r1 = aa_blender_viz.render_blueprint_archviz(
            tmp_proj, "rev1", samples=16, shots=["01_"], mode="fast_preview", upscale_2x=True
        )
        self.assertTrue(r1["ok"], r1.get("error"))
        self.assertTrue(r1["warm_hit"])
        self.assertEqual(r1["device"], "GPU")
        self.assertEqual(r1["backend"], "OPTIX")
        self.assertTrue(os.path.isfile(r1["renders"][0]))

        # Verify 2x upscale produced > 960px width (0.67 * 960 * 2 ≈ 1286px)
        with Image.open(r1["renders"][0]) as im:
            self.assertGreaterEqual(im.size[0], 1200)

        r2 = aa_blender_viz.render_blueprint_archviz(
            tmp_proj,
            "rev1",
            samples=16,
            shots=["01_"],
            mode="fast_preview",
            upscale_2x=True,
            delta_ops=[{"op": "set_lighting", "mode": "sunset"}],
        )
        self.assertTrue(r2["ok"], r2.get("error"))
        self.assertTrue(r2["warm_hit"])
        self.assertTrue(r2["scene_reused"])
        self.assertEqual(r2["applied_deltas"], 1)


if __name__ == "__main__":
    unittest.main()
