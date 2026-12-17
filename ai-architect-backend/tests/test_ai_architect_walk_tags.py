"""Walkthrough semantics stamped into exported GLBs (arch/walk_tags.py)."""
import json
import os
import struct

import pytest

from ai_architect_backend.arch import walk_tags as wt

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FRONTEND_PROFILE = os.path.join(REPO, "ai-architect", "src", "data", "walkthroughProfile.json")


def _glb(nodes, scenes=None, bin_bytes=b"\x01\x02\x03\x04\x05\x06\x07\x08"):
    doc = {"asset": {"version": "2.0"}, "nodes": nodes, "scenes": scenes or [{"nodes": list(range(len(nodes)))}],
           "buffers": [{"byteLength": len(bin_bytes)}]}
    return wt._write_glb(doc, bin_bytes)


def _nodes_of(data):
    doc, binchunk, _ = wt._read_glb(data)
    return doc, binchunk


def test_classify_priority_ifc_then_catalog_then_part_then_name():
    prof = wt.load_profile()
    assert wt.classify("random_mesh", ifc_class="IfcDoor", profile=prof) == "door"
    assert wt.classify("random_mesh", ifc_class="IfcTransportElement", profile=prof) == "lift"
    assert wt.classify("FX-F1-XYZ_Box", category="elevator", profile=prof) == "lift"
    assert wt.classify("box", part_id="stairs", profile=prof) == "stair"
    assert wt.classify("BIM_StairTread_0_F1_3", profile=prof) == "stair"
    assert wt.classify("FX-F1-HOMELIFT_AutoDoorGlass_0", profile=prof) == "lift"  # lift beats door (tag_order)
    assert wt.classify("Int_InteriorDoorLeaves", profile=prof) == "door"
    assert wt.classify("Env_FloorSlab_F2", profile=prof) == "floor"
    assert wt.classify("Env_WallLeft_F1", profile=prof) == ""
    assert wt.classify("Int_SofaFrame", profile=prof) == ""


def test_annotate_stamps_nodes_and_profile_and_keeps_binary():
    data = _glb([
        {"name": "Env_WallLeft"},
        {"name": "FX-F1-HOMELIFT_Post_1"},
        {"name": "Grp", "children": [3]},
        {"name": "Leaf_Child"},  # child of Grp: no own match, ancestors used too
        {"name": "IfcThing", "extras": {"ifc_class": "IfcDoor", "ifc_guid": "g1"}},
    ])
    out, stats = wt.annotate_glb_bytes(data)
    doc, binchunk = _nodes_of(out)
    tags = [n.get("extras", {}).get("aicf_walk") for n in doc["nodes"]]
    assert tags == [None, "lift", None, "passable", "door"]
    assert doc["nodes"][4]["extras"]["ifc_guid"] == "g1"  # existing extras preserved
    assert binchunk == b"\x01\x02\x03\x04\x05\x06\x07\x08"
    prof = doc["scenes"][0]["extras"]["aicf_walk_profile"]
    assert prof["player"]["step_up_m"] > 0 and "_readme" not in prof
    assert stats["tagged"] == {"lift": 1, "passable": 1, "door": 1}
    # idempotent
    out2, _ = wt.annotate_glb_bytes(out)
    assert out2 == out
    # GLB framing valid: total length & 4-byte alignment
    assert struct.unpack_from("<I", out, 8)[0] == len(out) and len(out) % 4 == 0


def test_fixture_category_from_spec_and_catalog():
    cats = wt.fixture_categories({"fixtures": [{"id": "FX-F1-ODD", "sku": "S1"}]}, {"S1": {"category": "elevator"}})
    data = _glb([{"name": "FX-F1-ODD_CarBox"}])
    out, _ = wt.annotate_glb_bytes(data, fixture_cats=cats)
    doc, _ = _nodes_of(out)
    assert doc["nodes"][0]["extras"]["aicf_walk"] == "lift"


def test_spec_openings_kind_door_tags_glazed_shopfront_door():
    spec = {"openings": [{"id": "D-F1-FRONT", "kind": "door", "sku": "UNKNOWN-SKU"},
                         {"id": "W-F1-FRONT", "kind": "window"}]}
    cats = wt.fixture_categories(spec, {})
    data = _glb([{"name": "D-F1-FRONT_glass"}, {"name": "D-F1-FRONT_Lever"}, {"name": "W-F1-FRONT_seg0"},
                 {"name": "D-F1-FRONTX_glass"}])
    out, _ = wt.annotate_glb_bytes(data, fixture_cats=cats)
    doc, _ = _nodes_of(out)
    tags = [n.get("extras", {}).get("aicf_walk") for n in doc["nodes"]]
    assert tags == ["door", "door", None, None]  # strict id match: D-F1-FRONTX is a different element


def test_dumbwaiter_is_not_a_passenger_lift():
    prof = wt.load_profile()
    assert wt.classify("FX-F2-DUMBWAITER_Box", category="elevator", profile=prof) == ""
    assert wt.classify("FX-F1-LIFT-PASS1_Car", category="elevator", profile=prof) == "lift"


def test_project_override_via_spec(tmp_path):
    p = tmp_path / "b.glb"
    p.write_bytes(_glb([{"name": "MyCustomEscalatorUnit"}]))
    spec = {"walkthrough": {"player": {"step_up_m": 0.2},
                            "tags": {"stair": {"name_patterns": ["STAIR", "ESCALATOR"]}}}}
    res = wt.annotate_glb_file(str(p), spec=spec)
    assert res["ok"]
    doc, _ = _nodes_of(p.read_bytes())
    assert doc["nodes"][0]["extras"]["aicf_walk"] == "stair"
    assert doc["scenes"][0]["extras"]["aicf_walk_profile"]["player"]["step_up_m"] == 0.2


def test_annotate_file_never_raises_on_bad_input(tmp_path):
    p = tmp_path / "bad.glb"
    p.write_bytes(b"not a glb at all")
    assert wt.annotate_glb_file(str(p))["ok"] is False
    assert wt.annotate_glb_file(str(tmp_path / "missing.glb"))["ok"] is False


@pytest.mark.skipif(not os.path.isfile(FRONTEND_PROFILE), reason="frontend checkout not present")
def test_frontend_default_profile_matches_backend():
    with open(wt.PROFILE_PATH, encoding="utf-8") as f:
        back = json.load(f)
    with open(FRONTEND_PROFILE, encoding="utf-8") as f:
        front = json.load(f)
    assert front == back, "copy arch_libraries/tunables/walkthrough_profile.json to ai-architect/src/data/walkthroughProfile.json"
