"""Deterministic generator for compact multi-part PBR `.glb` models bundled in `arch_libraries/models/`.

Every generated `.glb` matches the exact glTF Y-up convention used by `viewer_bridge.py` and `viewer3d.js`:
  - Units: metres
  - Origin: bottom-center (`X in [-W/2, +W/2]`, `Y in [0, H]`, `Z in [-D/2, +D/2]`), matching `bbox_mm / 1000`
  - Front faces `-Z` (matching `viewer3d.js` preview orientation and `viewer_bridge.py` Y-up placement)
  - All parts live as separate PBR primitives inside `meshes[0]` so `viewer_bridge.py` embeds every material directly.
"""
from __future__ import annotations

import json
import math
import os
import struct
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent / "arch_libraries" / "models"
BASE_CATALOG_PATH = Path(__file__).resolve().parent.parent / "arch_libraries" / "catalog" / "base_catalog.json"

MATERIALS = {
    "oak": ([0.68, 0.50, 0.32, 1.0], 0.0, 0.58),
    "walnut": ([0.34, 0.22, 0.14, 1.0], 0.0, 0.52),
    "fabric_cream": ([0.88, 0.85, 0.79, 1.0], 0.0, 0.88),
    "fabric_taupe": ([0.58, 0.53, 0.48, 1.0], 0.0, 0.86),
    "fabric_charcoal": ([0.24, 0.26, 0.30, 1.0], 0.0, 0.85),
    "leather_cognac": ([0.52, 0.30, 0.16, 1.0], 0.04, 0.42),
    "stone_marble": ([0.91, 0.90, 0.87, 1.0], 0.0, 0.22),
    "dark_metal": ([0.14, 0.15, 0.18, 1.0], 0.85, 0.34),
    "chrome": ([0.84, 0.86, 0.89, 1.0], 0.96, 0.14),
    "brass": ([0.78, 0.62, 0.30, 1.0], 0.90, 0.28),
    "ceramic": ([0.96, 0.96, 0.95, 1.0], 0.02, 0.16),
    "white_matte": ([0.92, 0.92, 0.90, 1.0], 0.0, 0.65),
    "smoked_glass": ([0.18, 0.23, 0.28, 0.62], 0.10, 0.10),
    "screen_black": ([0.05, 0.06, 0.08, 1.0], 0.15, 0.18),
    "sage_pillow": ([0.49, 0.58, 0.52, 1.0], 0.0, 0.86),
}


def _add_box(parts: dict, mat_key: str, cx: float, y0: float, cz: float, sx: float, sy: float, sz: float) -> None:
    """Append an axis-aligned box `(cx, bottom_y, cz)` with size `(sx, sy, sz)` in metres."""
    hx, hz = sx * 0.5, sz * 0.5
    x0, x1 = cx - hx, cx + hx
    y1 = y0 + sy
    z0, z1 = cz - hz, cz + hz
    # 6 outward faces, 4 vertices each for flat crisp shading
    faces = [
        ((0.0, 0.0, 1.0), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0.0, 0.0, -1.0), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)]),
        ((1.0, 0.0, 0.0), [(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)]),
        ((-1.0, 0.0, 0.0), [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)]),
        ((0.0, 1.0, 0.0), [(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)]),
        ((0.0, -1.0, 0.0), [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]),
    ]
    bucket = parts.setdefault(mat_key, {"pos": [], "nrm": [], "idx": []})
    pos, nrm, idx = bucket["pos"], bucket["nrm"], bucket["idx"]
    for n, quad in faces:
        base = len(pos)
        for p in quad:
            pos.append(p)
            nrm.append(n)
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])


def _add_chair(parts: dict, cx: float, cz: float, facing: str, w: float = 0.44, d: float = 0.46, seat_h: float = 0.45, back_h: float = 0.84, frame_mat: str = "oak", seat_mat: str = "fabric_cream") -> None:
    """Append a 4-legged dining/task chair centered at `(cx, cz)` facing `+Z`, `-Z`, `+X`, or `-X`."""
    lw = 0.036
    for dx in (-w * 0.44, w * 0.44):
        for dz in (-d * 0.44, d * 0.44):
            _add_box(parts, frame_mat, cx + dx, 0.0, cz + dz, lw, seat_h - 0.04, lw)
    _add_box(parts, frame_mat, cx, seat_h - 0.055, cz, w, 0.035, d)
    _add_box(parts, seat_mat, cx, seat_h - 0.02, cz, w * 0.94, 0.045, d * 0.92)
    bt = 0.045
    bh = back_h - seat_h
    if facing == "-Z":
        _add_box(parts, frame_mat, cx, seat_h, cz + d * 0.44, w * 0.94, bh, bt)
        _add_box(parts, seat_mat, cx, seat_h + 0.08, cz + d * 0.41, w * 0.86, bh * 0.72, 0.028)
    elif facing == "+Z":
        _add_box(parts, frame_mat, cx, seat_h, cz - d * 0.44, w * 0.94, bh, bt)
        _add_box(parts, seat_mat, cx, seat_h + 0.08, cz - d * 0.41, w * 0.86, bh * 0.72, 0.028)
    elif facing == "-X":
        _add_box(parts, frame_mat, cx + w * 0.44, seat_h, cz, bt, bh, d * 0.94)
        _add_box(parts, seat_mat, cx + w * 0.41, seat_h + 0.08, cz, 0.028, bh * 0.72, d * 0.86)
    else:  # +X
        _add_box(parts, frame_mat, cx - w * 0.44, seat_h, cz, bt, bh, d * 0.94)
        _add_box(parts, seat_mat, cx - w * 0.41, seat_h + 0.08, cz, 0.028, bh * 0.72, d * 0.86)


def _parts_to_glb(parts: dict, node_name: str, out_path: Path) -> bytes:
    import pygltflib

    gltf = pygltflib.GLTF2(
        scene=0,
        scenes=[pygltflib.Scene(nodes=[0])],
        nodes=[pygltflib.Node(name=node_name, mesh=0)],
        meshes=[pygltflib.Mesh(name=node_name, primitives=[])],
        materials=[],
        accessors=[],
        bufferViews=[],
        buffers=[],
    )
    blob = bytearray()
    for mat_idx, (mat_key, geom) in enumerate(parts.items()):
        rgba, met, rough = MATERIALS[mat_key]
        is_blend = rgba[3] < 0.99
        gltf.materials.append(pygltflib.Material(
            name=mat_key,
            doubleSided=True,
            alphaMode=pygltflib.BLEND if is_blend else pygltflib.OPAQUE,
            pbrMetallicRoughness=pygltflib.PbrMetallicRoughness(
                baseColorFactor=rgba,
                metallicFactor=met,
                roughnessFactor=rough,
            ),
        ))
        pts = geom["pos"]
        nrms = geom["nrm"]
        idxs = geom["idx"]

        def _append_vec3(vecs):
            while len(blob) % 4:
                blob.append(0)
            off = len(blob)
            pmin = [min(v[k] for v in vecs) for k in range(3)]
            pmax = [max(v[k] for v in vecs) for k in range(3)]
            for v in vecs:
                blob.extend(struct.pack("<3f", *v))
            bv = len(gltf.bufferViews)
            gltf.bufferViews.append(pygltflib.BufferView(buffer=0, byteOffset=off, byteLength=len(blob) - off, target=pygltflib.ARRAY_BUFFER))
            acc = len(gltf.accessors)
            gltf.accessors.append(pygltflib.Accessor(bufferView=bv, byteOffset=0, componentType=pygltflib.FLOAT, count=len(vecs), type=pygltflib.VEC3, min=pmin, max=pmax))
            return acc

        pos_acc = _append_vec3(pts)
        nrm_acc = _append_vec3(nrms)
        while len(blob) % 4:
            blob.append(0)
        i_off = len(blob)
        for iv in idxs:
            blob.extend(struct.pack("<I", iv))
        i_bv = len(gltf.bufferViews)
        gltf.bufferViews.append(pygltflib.BufferView(buffer=0, byteOffset=i_off, byteLength=len(blob) - i_off, target=pygltflib.ELEMENT_ARRAY_BUFFER))
        i_acc = len(gltf.accessors)
        gltf.accessors.append(pygltflib.Accessor(bufferView=i_bv, byteOffset=0, componentType=pygltflib.UNSIGNED_INT, count=len(idxs), type=pygltflib.SCALAR))
        gltf.meshes[0].primitives.append(pygltflib.Primitive(
            attributes=pygltflib.Attributes(POSITION=pos_acc, NORMAL=nrm_acc),
            indices=i_acc,
            material=mat_idx,
        ))
    gltf.buffers.append(pygltflib.Buffer(byteLength=len(blob)))
    gltf.set_binary_blob(bytes(blob))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gltf.save_binary(str(out_path))
    return out_path.read_bytes()


def _build_bed_double(parts: dict, W: float, D: float, H: float) -> None:
    # Oak plinth + frame + headboard + mattress + duvet + 2 pillows + 2 bedside tables
    _add_box(parts, "oak", 0.0, 0.0, 0.04, W * 0.92, 0.14, D * 0.90)
    _add_box(parts, "oak", 0.0, 0.14, 0.04, W * 0.98, 0.16, D * 0.92)
    _add_box(parts, "oak", 0.0, 0.14, -D * 0.45, W, H - 0.14, 0.08)
    _add_box(parts, "fabric_taupe", 0.0, 0.34, -D * 0.40, W * 0.94, H - 0.38, 0.06)
    _add_box(parts, "fabric_cream", 0.0, 0.30, 0.05, W * 0.88, 0.22, D * 0.84)
    _add_box(parts, "sage_pillow", 0.0, 0.32, 0.18, W * 0.90, 0.23, D * 0.58)
    for sx in (-W * 0.22, W * 0.22):
        _add_box(parts, "fabric_cream", sx, 0.52, -D * 0.26, 0.56, 0.11, 0.34)
    # Recessed brass kick strip
    _add_box(parts, "brass", 0.0, 0.01, D * 0.49, W * 0.86, 0.03, 0.02)


def _build_sofa_living_set(parts: dict, W: float, D: float, H: float) -> None:
    # L-shaped modular sofa along +Z/-X plus stone marble coffee table in front (-Z)
    sofa_d = D * 0.54
    sofa_z = D * 0.5 - sofa_d * 0.5
    # Legs
    for lx in (-W * 0.46, W * 0.0, W * 0.46):
        for lz in (sofa_z - sofa_d * 0.42, sofa_z + sofa_d * 0.42):
            _add_box(parts, "oak", lx, 0.0, lz, 0.05, 0.13, 0.05)
    # Main seat frame + 3 cushions + backrest + 2 armrests
    _add_box(parts, "oak", 0.0, 0.13, sofa_z, W, 0.11, sofa_d)
    for i, cx in enumerate((-W * 0.30, 0.0, W * 0.30)):
        _add_box(parts, "fabric_cream", cx, 0.24, sofa_z - 0.04, W * 0.29, 0.19, sofa_d * 0.78)
        _add_box(parts, "fabric_taupe", cx, 0.43, sofa_z + sofa_d * 0.26, W * 0.28, H - 0.45, 0.16)
    _add_box(parts, "fabric_cream", 0.0, 0.24, sofa_z + sofa_d * 0.42, W, H - 0.24, 0.15)
    for sx in (-W * 0.465, W * 0.465):
        _add_box(parts, "fabric_cream", sx, 0.24, sofa_z, 0.16, 0.40, sofa_d)
    # Chaise extension on left (-X, -Z)
    ch_w = W * 0.33
    ch_d = D * 0.44
    _add_box(parts, "oak", -W * 0.5 + ch_w * 0.5, 0.13, sofa_z - sofa_d * 0.5 - ch_d * 0.45, ch_w, 0.11, ch_d)
    _add_box(parts, "fabric_cream", -W * 0.5 + ch_w * 0.5, 0.24, sofa_z - sofa_d * 0.5 - ch_d * 0.45, ch_w * 0.94, 0.19, ch_d * 0.94)
    # Accent throw pillows
    _add_box(parts, "sage_pillow", -W * 0.36, 0.44, sofa_z + 0.12, 0.36, 0.32, 0.12)
    _add_box(parts, "leather_cognac", W * 0.36, 0.44, sofa_z + 0.12, 0.36, 0.32, 0.12)
    # Coffee table in front of main bay
    ct_x, ct_z = W * 0.16, -D * 0.28
    _add_box(parts, "dark_metal", ct_x, 0.0, ct_z, 0.88, 0.03, 0.48)
    _add_box(parts, "dark_metal", ct_x - 0.40, 0.03, ct_z, 0.03, 0.32, 0.46)
    _add_box(parts, "dark_metal", ct_x + 0.40, 0.03, ct_z, 0.03, 0.32, 0.46)
    _add_box(parts, "stone_marble", ct_x, 0.35, ct_z, 1.05, 0.04, 0.62)


def _build_dining_4seat(parts: dict, W: float, D: float, H: float) -> None:
    tw, td = W * 0.88, D * 0.78
    for lx in (-tw * 0.42, tw * 0.42):
        for lz in (-td * 0.40, td * 0.40):
            _add_box(parts, "oak", lx, 0.0, lz, 0.055, H - 0.045, 0.055)
    _add_box(parts, "oak", 0.0, H - 0.045, 0.0, tw, 0.045, td)
    _add_box(parts, "oak", 0.0, H - 0.09, 0.0, tw * 0.88, 0.045, td * 0.82)
    for cx in (-tw * 0.25, tw * 0.25):
        _add_chair(parts, cx, -td * 0.46, "+Z", w=0.38, d=0.36, seat_h=0.44, back_h=0.80, frame_mat="oak", seat_mat="fabric_taupe")
        _add_chair(parts, cx, td * 0.46, "-Z", w=0.38, d=0.36, seat_h=0.44, back_h=0.80, frame_mat="oak", seat_mat="fabric_taupe")


def _build_dining_8seat(parts: dict, W: float, D: float, H: float) -> None:
    tw, td = W * 0.86, D * 0.72
    _add_box(parts, "walnut", -tw * 0.28, 0.0, 0.0, 0.14, H - 0.05, td * 0.56)
    _add_box(parts, "walnut", tw * 0.28, 0.0, 0.0, 0.14, H - 0.05, td * 0.56)
    _add_box(parts, "walnut", 0.0, H - 0.05, 0.0, tw, 0.05, td)
    _add_box(parts, "brass", 0.0, 0.06, 0.0, tw * 0.60, 0.04, 0.05)
    for cx in (-tw * 0.30, 0.0, tw * 0.30):
        _add_chair(parts, cx, -td * 0.52, "+Z", w=0.42, d=0.38, seat_h=0.45, back_h=0.82, frame_mat="walnut", seat_mat="leather_cognac")
        _add_chair(parts, cx, td * 0.52, "-Z", w=0.42, d=0.38, seat_h=0.45, back_h=0.82, frame_mat="walnut", seat_mat="leather_cognac")
    _add_chair(parts, -tw * 0.53, 0.0, "+X", w=0.38, d=0.42, seat_h=0.45, back_h=0.82, frame_mat="walnut", seat_mat="leather_cognac")
    _add_chair(parts, tw * 0.53, 0.0, "-X", w=0.38, d=0.42, seat_h=0.45, back_h=0.82, frame_mat="walnut", seat_mat="leather_cognac")


def _build_wardrobe(parts: dict, W: float, D: float, H: float) -> None:
    # Carcass, top cornice, plinth, inner partitions, 4 dark metal glazed doors + brass pulls
    _add_box(parts, "walnut", 0.0, 0.0, 0.0, W, 0.09, D * 0.94)
    _add_box(parts, "walnut", 0.0, H - 0.06, 0.0, W, 0.06, D)
    _add_box(parts, "oak", 0.0, 0.09, 0.03, W - 0.05, H - 0.15, D - 0.08)
    for sx in (-W * 0.49, 0.0, W * 0.49):
        _add_box(parts, "walnut", sx, 0.09, 0.0, 0.03, H - 0.15, D)
    # 4 doors facing -Z
    door_w = (W - 0.04) / 4.0
    dz = -D * 0.47
    dh = H - 0.16
    for i in range(4):
        dx = -W * 0.5 + 0.02 + door_w * (i + 0.5)
        _add_box(parts, "dark_metal", dx, 0.10, dz, door_w - 0.015, 0.04, 0.03)
        _add_box(parts, "dark_metal", dx, 0.10 + dh - 0.04, dz, door_w - 0.015, 0.04, 0.03)
        _add_box(parts, "dark_metal", dx - door_w * 0.47, 0.10, dz, 0.03, dh, 0.03)
        _add_box(parts, "dark_metal", dx + door_w * 0.47, 0.10, dz, 0.03, dh, 0.03)
        _add_box(parts, "smoked_glass", dx, 0.14, dz, door_w - 0.07, dh - 0.08, 0.014)
        hx = dx + (door_w * 0.36 if i % 2 == 0 else -door_w * 0.36)
        _add_box(parts, "brass", hx, 0.95, dz - 0.02, 0.018, 0.45, 0.025)


def _build_bedroom_desk(parts: dict, W: float, D: float, H: float) -> None:
    for lx in (-W * 0.45, -W * 0.25):
        for lz in (-D * 0.40, D * 0.40):
            _add_box(parts, "oak", lx, 0.0, lz, 0.045, H - 0.04, 0.045)
    # Right-side drawer pedestal
    _add_box(parts, "oak", W * 0.33, 0.08, 0.0, W * 0.32, H - 0.12, D * 0.90)
    _add_box(parts, "brass", W * 0.33, 0.28, -D * 0.46, 0.14, 0.018, 0.02)
    _add_box(parts, "brass", W * 0.33, 0.52, -D * 0.46, 0.14, 0.018, 0.02)
    _add_box(parts, "oak", 0.0, H - 0.04, 0.0, W, 0.04, D * 0.92)
    _add_chair(parts, -W * 0.16, D * 0.18, "-Z", w=0.42, d=0.40, seat_h=0.44, back_h=0.78, frame_mat="oak", seat_mat="fabric_cream")


def _build_office_workstation(parts: dict, W: float, D: float, H: float) -> None:
    # Twin back-to-back workstation with steel frame, acoustic divider & dual monitors
    for lx in (-W * 0.47, 0.0, W * 0.47):
        for lz in (-D * 0.44, D * 0.44):
            _add_box(parts, "dark_metal", lx, 0.0, lz, 0.05, H - 0.035, 0.05)
        _add_box(parts, "dark_metal", lx, H - 0.08, 0.0, 0.04, 0.04, D * 0.88)
    _add_box(parts, "oak", 0.0, H - 0.035, -D * 0.25, W, 0.035, D * 0.46)
    _add_box(parts, "oak", 0.0, H - 0.035, D * 0.25, W, 0.035, D * 0.46)
    # Acoustic center divider panel
    _add_box(parts, "fabric_charcoal", 0.0, H - 0.02, 0.0, W * 0.96, 0.36, 0.03)
    # Twin monitors on each bay
    for mx in (-W * 0.26, W * 0.26):
        for side in (-1.0, 1.0):
            _add_box(parts, "dark_metal", mx, H, side * 0.14, 0.14, 0.12, 0.05)
            _add_box(parts, "screen_black", mx, H + 0.10, side * 0.14, 0.56, 0.32, 0.025)


def _build_office_meeting(parts: dict, W: float, D: float, H: float) -> None:
    tw, td = W * 0.88, D * 0.72
    _add_box(parts, "dark_metal", -tw * 0.28, 0.0, 0.0, 0.22, H - 0.05, td * 0.50)
    _add_box(parts, "dark_metal", tw * 0.28, 0.0, 0.0, 0.22, H - 0.05, td * 0.50)
    _add_box(parts, "walnut", 0.0, H - 0.05, 0.0, tw, 0.05, td)
    _add_box(parts, "chrome", 0.0, H - 0.005, 0.0, tw * 0.45, 0.012, 0.12)
    for cx in (-tw * 0.32, 0.0, tw * 0.32):
        _add_chair(parts, cx, -td * 0.53, "+Z", w=0.45, d=0.40, seat_h=0.45, back_h=0.86, frame_mat="dark_metal", seat_mat="fabric_charcoal")
        _add_chair(parts, cx, td * 0.53, "-Z", w=0.45, d=0.40, seat_h=0.45, back_h=0.86, frame_mat="dark_metal", seat_mat="fabric_charcoal")
    _add_chair(parts, -tw * 0.53, 0.0, "+X", w=0.40, d=0.45, seat_h=0.45, back_h=0.86, frame_mat="dark_metal", seat_mat="fabric_charcoal")
    _add_chair(parts, tw * 0.53, 0.0, "-X", w=0.40, d=0.45, seat_h=0.45, back_h=0.86, frame_mat="dark_metal", seat_mat="fabric_charcoal")


def _build_armchair_lounge(parts: dict, W: float, D: float, H: float) -> None:
    for lx in (-W * 0.38, W * 0.38):
        for lz in (-D * 0.36, D * 0.34):
            _add_box(parts, "walnut", lx, 0.0, lz, 0.05, 0.22, 0.05)
    _add_box(parts, "walnut", 0.0, 0.22, 0.0, W * 0.88, 0.06, D * 0.82)
    _add_box(parts, "fabric_cream", 0.0, 0.28, -0.04, W * 0.78, 0.16, D * 0.68)
    _add_box(parts, "walnut", 0.0, 0.28, D * 0.35, W * 0.86, H - 0.30, 0.06)
    _add_box(parts, "fabric_cream", 0.0, 0.42, D * 0.24, W * 0.74, H - 0.44, 0.15)
    for sx in (-W * 0.42, W * 0.42):
        _add_box(parts, "walnut", sx, 0.26, -0.02, 0.06, 0.34, D * 0.74)
    _add_box(parts, "sage_pillow", 0.0, 0.44, D * 0.10, W * 0.44, 0.24, 0.11)


def _build_tv_console(parts: dict, W: float, D: float, H: float) -> None:
    _add_box(parts, "dark_metal", 0.0, 0.0, 0.0, W * 0.92, 0.11, D * 0.82)
    _add_box(parts, "walnut", 0.0, 0.11, 0.0, W, H - 0.15, D)
    _add_box(parts, "stone_marble", 0.0, H - 0.04, 0.0, W, 0.04, D)
    bay_w = (W - 0.08) / 4.0
    for i in range(4):
        bx = -W * 0.5 + 0.04 + bay_w * (i + 0.5)
        _add_box(parts, "oak", bx, 0.14, -D * 0.51, bay_w - 0.025, H - 0.21, 0.02)
        _add_box(parts, "brass", bx, H * 0.62, -D * 0.525, 0.12, 0.015, 0.015)


def _build_toilet(parts: dict, W: float, D: float, H: float) -> None:
    # Pedestal foot, sculpted porcelain bowl, closed seat cover, cistern tank, chrome flush button
    _add_box(parts, "ceramic", 0.0, 0.0, -0.04, W * 0.76, 0.24, D * 0.72)
    _add_box(parts, "ceramic", 0.0, 0.24, -0.07, W * 0.96, 0.15, D * 0.64)
    _add_box(parts, "white_matte", 0.0, 0.39, -0.07, W * 0.90, 0.035, D * 0.58)
    _add_box(parts, "ceramic", 0.0, 0.24, D * 0.33, W * 0.98, H - 0.24, D * 0.30)
    _add_box(parts, "chrome", 0.0, H - 0.01, D * 0.33, 0.055, 0.018, 0.04)


def _build_basin_cabinet(parts: dict, W: float, D: float, H: float) -> None:
    # Wall-hung vanity cabinet, ceramic vanity top, recessed basin surround, chrome tap + drain
    _add_box(parts, "oak", 0.0, 0.28, 0.02, W * 0.94, H - 0.40, D * 0.90)
    _add_box(parts, "brass", -W * 0.18, 0.56, -D * 0.45, 0.12, 0.018, 0.02)
    _add_box(parts, "brass", W * 0.18, 0.56, -D * 0.45, 0.12, 0.018, 0.02)
    _add_box(parts, "ceramic", 0.0, H - 0.12, 0.0, W, 0.10, D)
    _add_box(parts, "ceramic", 0.0, H - 0.02, 0.0, W * 0.86, 0.02, D * 0.82)
    _add_box(parts, "chrome", 0.0, H, D * 0.32, 0.04, 0.14, 0.04)
    _add_box(parts, "chrome", 0.0, H + 0.12, D * 0.19, 0.032, 0.028, 0.24)


MODEL_BUILDERS = {
    "FURN-BED-DOUBLE-1800": ("furn_bed_double_1800.glb", _build_bed_double),
    "FURN-SOFA-LIVING-SET": ("furn_sofa_living_set.glb", _build_sofa_living_set),
    "FURN-DINING-TABLE-4SEAT": ("furn_dining_table_4seat.glb", _build_dining_4seat),
    "FURN-DINING-TABLE-8SEAT": ("furn_dining_table_8seat.glb", _build_dining_8seat),
    "FURN-WARDROBE-GLASS-2400": ("furn_wardrobe_glass_2400.glb", _build_wardrobe),
    "FURN-BEDROOM-DESK-1200": ("furn_bedroom_desk_1200.glb", _build_bedroom_desk),
    "FURN-OFFICE-DESK-WORKSTATION": ("furn_office_desk_workstation.glb", _build_office_workstation),
    "FURN-OFFICE-MEETING-8SEAT": ("furn_office_meeting_8seat.glb", _build_office_meeting),
    "FURN-ARMCHAIR-LOUNGE": ("furn_armchair_lounge.glb", _build_armchair_lounge),
    "FURN-TV-WALL-CONSOLE-2800": ("furn_tv_wall_console_2800.glb", _build_tv_console),
    "SAN-TOILET-1PC-305": ("san_toilet_1pc_305.glb", _build_toilet),
    "SAN-BASIN-CABINET-600": ("san_basin_cabinet_600.glb", _build_basin_cabinet),
}


def build_all_bundled_models(update_catalog: bool = True) -> list[dict]:
    """Generate all 12 core furniture/sanitary multi-part `.glb` assets and wire `bundled_glb` in `base_catalog.json`."""
    cat = json.loads(BASE_CATALOG_PATH.read_text(encoding="utf-8"))
    items = cat.get("items") or {}
    results = []
    for sku, (fname, fn) in MODEL_BUILDERS.items():
        it = items.get(sku)
        if not it or not it.get("bbox_mm"):
            raise KeyError(f"Missing catalog SKU or bbox_mm for {sku}")
        w_m, d_m, h_m = [float(v) / 1000.0 for v in it["bbox_mm"][:3]]
        parts: dict = {}
        fn(parts, w_m, d_m, h_m)
        out_p = MODELS_DIR / fname
        raw = _parts_to_glb(parts, sku.replace("-", "_"), out_p)
        if update_catalog:
            it["bundled_glb"] = fname
        results.append({"sku": sku, "file": fname, "bytes": len(raw), "materials": len(parts)})
    if update_catalog:
        BASE_CATALOG_PATH.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return results


if __name__ == "__main__":
    for row in build_all_bundled_models(update_catalog=True):
        print(row)
