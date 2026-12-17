"""MeshPlan -> Blender object (Blender only: imports bpy lazily so the package stays importable on the host).

Faces keep their kit group as material slot (group -> material via `materials`) and as an integer face
attribute `kit_group` (index into obj["kit_groups"]), so later steps (look-target, weathering, gates) can
select reveals / sills / frames on one object without name matching.
"""
from __future__ import annotations

import math
from typing import Callable


def wall_to_world(p1_xy: tuple[float, float], p2_xy: tuple[float, float], z0: float, inward_xy: tuple[float, float] | None = None) -> Callable:
    """Map local wall coords (x along p1->p2, y through the wall toward `inward_xy`, z up) to world metres.
    `inward_xy` is any vector pointing into the building; default = left of p1->p2."""
    dx, dy = p2_xy[0] - p1_xy[0], p2_xy[1] - p1_xy[1]
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux                       # left normal
    if inward_xy is not None and nx * inward_xy[0] + ny * inward_xy[1] < 0.0:
        nx, ny = -nx, -ny
    # (u, n, up) must be right-handed to keep face winding: u x n = +z when n is the left normal
    mirrored = (ux * ny - uy * nx) < 0.0

    def fn(v):
        x, y, z = v
        return (p1_xy[0] + x * ux + y * nx, p1_xy[1] + x * uy + y * ny, z0 + z)

    fn.mirrored = mirrored  # type: ignore[attr-defined]
    return fn


def plan_to_object(plan, name: str, materials: dict, collection=None, transform: Callable | None = None, smooth: bool = False):
    """Create a mesh object from `plan`. `materials` maps kit group -> bpy.types.Material (missing groups get
    no material). `transform` maps local -> world vertices; mirrored transforms flip face winding back."""
    import bpy

    verts = [transform(v) for v in plan.verts] if transform else list(plan.verts)
    faces = list(plan.faces)
    if transform is not None and getattr(transform, "mirrored", False):
        faces = [tuple(reversed(f)) for f in faces]

    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate(clean_customdata=False)
    if len(me.polygons) != len(plan.faces):
        raise ValueError(f"{name}: Blender dropped {len(plan.faces) - len(me.polygons)} invalid faces; run mesh_qa.plan_defects first")
    groups = sorted(set(plan.groups))
    slot = {}
    for g in groups:
        mat = materials.get(g)
        if mat is not None and mat.name not in [m.name for m in me.materials if m]:
            me.materials.append(mat)
        if mat is not None:
            slot[g] = [m.name for m in me.materials].index(mat.name)
    me.polygons.foreach_set("material_index", [slot.get(g, 0) for g in plan.groups])
    attr = me.attributes.new("kit_group", "INT", "FACE")
    attr.data.foreach_set("value", [groups.index(g) for g in plan.groups])
    me.polygons.foreach_set("use_smooth", [smooth] * len(plan.faces))
    me.update()
    obj = bpy.data.objects.new(name, me)
    obj["kit_groups"] = groups
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj
