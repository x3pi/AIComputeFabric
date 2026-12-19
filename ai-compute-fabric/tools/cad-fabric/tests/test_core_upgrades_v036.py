"""Tests for core CadFabric upgrades: mixed-use F&B+residential shophouses, zero-slab/beam/door MEP routing, and multi-view UV atlas baking."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

from cadfabric.arch import arch_checks, clash3d, clash_triage, elec_router, ifc_builder, lib_store, mep_router, model_gen, nl_planner


def _untextured_box_glb(path: Path) -> None:
    """Create a minimal valid untextured Y-up GLB cube with POSITION + NORMAL + indices (mode=4 triangles)."""
    verts = [
        # front (+Z)
        (-0.4, 0.0, 0.4), (0.4, 0.0, 0.4), (0.4, 0.8, 0.4), (-0.4, 0.8, 0.4),
        # back (-Z)
        (0.4, 0.0, -0.4), (-0.4, 0.0, -0.4), (-0.4, 0.8, -0.4), (0.4, 0.8, -0.4),
        # right (+X)
        (0.4, 0.0, 0.4), (0.4, 0.0, -0.4), (0.4, 0.8, -0.4), (0.4, 0.8, 0.4),
        # left (-X)
        (-0.4, 0.0, -0.4), (-0.4, 0.0, 0.4), (-0.4, 0.8, 0.4), (-0.4, 0.8, -0.4),
        # top (+Y)
        (-0.4, 0.8, 0.4), (0.4, 0.8, 0.4), (0.4, 0.8, -0.4), (-0.4, 0.8, -0.4),
        # bottom (-Y)
        (-0.4, 0.0, -0.4), (0.4, 0.0, -0.4), (0.4, 0.0, 0.4), (-0.4, 0.0, 0.4),
    ]
    tris = []
    for f in range(6):
        b = f * 4
        tris.extend([b, b + 1, b + 2, b, b + 2, b + 3])
    pos_b = b"".join(struct.pack("<3f", *p) for p in verts)
    idx_b = b"".join(struct.pack("<H", i) for i in tris)
    while len(idx_b) % 4:
        idx_b += b"\x00"
    bin_b = pos_b + idx_b
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
        "buffers": [{"byteLength": len(bin_b)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b), "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_b), "byteLength": len(tris) * 2, "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(verts), "type": "VEC3", "min": [-0.4, 0.0, -0.4], "max": [0.4, 0.8, 0.4]},
            {"bufferView": 1, "componentType": 5123, "count": len(tris), "type": "SCALAR"},
        ],
    }
    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(bin_b)
    out = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bin_b), 0x004E4942) + bin_b
    path.write_bytes(out)


def _read_glb_json(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes()
    assert raw[:4] == b"glTF"
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    assert jtype == 0x4E4F534A
    doc = json.loads(raw[20:20 + jlen].decode("utf-8"))
    off = 20 + jlen
    blen, btype = struct.unpack_from("<II", raw, off)
    assert btype == 0x004E4942
    return doc, raw[off + 8:off + 8 + blen]


class CoreUpgradesV036Tests(unittest.TestCase):
    def test_mixed_use_fnb_shophouse_supports_living_bedrooms_counter_and_skylight(self):
        spec = nl_planner.compile_building_program_to_spec(
            {
                "name": "Nhà hàng Bánh Cuốn Cao Bằng kết hợp ở gia đình",
                "building_type": "restaurant",
                "mixed_use": True,
                "want_skylight": True,
                "has_service_counter": True,
                "width_mm": 5000,
                "depth_mm": 18000,
                "floors": 4,
            },
            project_id="TEST-MIXED",
        )
        by_id = {sp["id"]: sp for sp in spec["spaces"]}
        self.assertEqual(by_id["SP-F1-FRONT"]["kind"], "dining_shop")
        self.assertEqual(by_id["SP-F1-REAR"]["kind"], "kitchen_dining")
        self.assertIn("FX-F1-COUNTER", {fx["id"] for fx in spec["fixtures"]})
        self.assertEqual(by_id["SP-F2-FRONT"]["kind"], "dining_shop")
        self.assertEqual(by_id["SP-F2-REAR"]["kind"], "living")
        self.assertEqual(by_id["SP-F2-VOID"]["kind"], "void")
        self.assertEqual(by_id["SP-F3-FRONT"]["kind"], "bedroom")
        self.assertEqual(by_id["SP-F3-REAR"]["kind"], "bedroom")
        self.assertTrue(any(fe.get("kind") == "skylight" for fe in spec["facade_elements"]))
        chk = arch_checks.run_all_arch_checks(spec)
        self.assertTrue(chk["all_ok"], [g for g in chk["results"] if not g["ok"]])

    def test_mep_slab_voids_and_clearances_eliminate_critical_clashes(self):
        spec = nl_planner.compile_building_program_to_spec(
            {
                "name": "Nhà hàng Bánh Cuốn Cao Bằng kết hợp ở gia đình",
                "building_type": "restaurant",
                "mixed_use": True,
                "want_skylight": True,
                "has_service_counter": True,
                "interior_studio": True,
                "width_mm": 5000,
                "depth_mm": 18000,
                "floors": 4,
            },
            project_id="TEST-CLASH",
        )
        mep_router.route_building_mep(spec)
        elec_router.route_building_electrical(spec)
        with tempfile.TemporaryDirectory() as td:
            ifc_p = os.path.join(td, "design.ifc")
            ifc_builder.compile_ifc4(spec, ifc_p)
            rules = lib_store.load_clash_rules(spec=spec)
            rules["max_reported"] = 5000
            rep = clash3d.detect(ifc_p, rules=rules, exact=True)
            hard = [c for c in (rep.get("clashes") or []) if c.get("severity") == "hard"]
            forbidden = {
                frozenset(("IfcSlab", "IfcPipeSegment")),
                frozenset(("IfcSlab", "IfcPipeFitting")),
                frozenset(("IfcSlab", "IfcDuctSegment")),
                frozenset(("IfcSlab", "IfcUnitaryEquipment")),
                frozenset(("IfcBeam", "IfcPipeSegment")),
                frozenset(("IfcBeam", "IfcCableCarrierSegment")),
                frozenset(("IfcDoor", "IfcCableCarrierSegment")),
            }
            for c in hard:
                pair = frozenset((c["a_class"], c["b_class"]))
                self.assertNotIn(pair, forbidden, f"Unexpected critical hard clash: {c}")
            tri = clash_triage.triage(rep.get("clashes") or [])
            self.assertEqual(0, tri["by_verdict"].get("loi_bo_tri_kha_nang_cao", 0), tri)

    def test_multiview_uv_texture_atlas_baking(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            src = p / "box.glb"
            dst = p / "box_textured.glb"
            _untextured_box_glb(src)
            views = {
                "front": Image.new("RGBA", (64, 64), (210, 40, 40, 255)),
                "back": Image.new("RGBA", (64, 64), (40, 180, 50, 255)),
                "left": Image.new("RGBA", (64, 64), (40, 80, 220, 255)),
                "right": Image.new("RGBA", (64, 64), (230, 190, 30, 255)),
                "top": Image.new("RGBA", (64, 64), (170, 50, 200, 255)),
            }
            ok = model_gen.bake_multiview_uv_texture_to_glb(src, dst, views, tile_px=64)
            self.assertTrue(ok)
            doc, bin_b = _read_glb_json(dst)
            prim = doc["meshes"][0]["primitives"][0]
            self.assertIn("TEXCOORD_0", prim["attributes"])
            self.assertIn("NORMAL", prim["attributes"])
            self.assertEqual(len(doc["images"]), 1)
            self.assertEqual(doc["images"][0]["mimeType"], "image/png")
            self.assertEqual(len(doc["textures"]), 1)
            mat = doc["materials"][prim["material"]]
            self.assertEqual(mat["pbrMetallicRoughness"]["baseColorTexture"]["index"], 0)
            bv = doc["bufferViews"][doc["images"][0]["bufferView"]]
            self.assertEqual(bin_b[bv["byteOffset"]:bv["byteOffset"] + 8], b"\x89PNG\r\n\x1a\n")

            # Verify UV coordinates map to distinct tiles across the 6 faces
            uv_acc = doc["accessors"][prim["attributes"]["TEXCOORD_0"]]
            uv_bv = doc["bufferViews"][uv_acc["bufferView"]]
            uv_off = uv_bv.get("byteOffset", 0) + uv_acc.get("byteOffset", 0)
            uvs = [struct.unpack_from("<2f", bin_b, uv_off + i * 8) for i in range(uv_acc["count"])]
            u_buckets = {int(u * 3.0) for u, _ in uvs}
            v_buckets = {int(v * 2.0) for _, v in uvs}
            self.assertEqual(u_buckets, {0, 1, 2})
            self.assertEqual(v_buckets, {0, 1})

            # Already-textured GLB must remain untouched and return False
            dst2 = p / "noop.glb"
            self.assertFalse(model_gen.bake_multiview_uv_texture_to_glb(dst, dst2, views, tile_px=64))
            self.assertEqual(dst.read_bytes(), dst2.read_bytes())


if __name__ == "__main__":
    unittest.main()
