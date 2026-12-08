"""Drop-in, O(1)-per-object replacements for the `bpy.ops` primitive/light operators used by the arch scenes.

Every `bpy.ops.*` call runs a full view-layer update before and after the operator, so a scene built from
thousands of operator calls takes quadratic time: the 12-storey tower (~5k objects) did not finish building
inside the 900 s render timeout. These helpers build the same meshes/lights through `bpy.data` + `bmesh`,
link them to the active collection and make them the active object, so existing call sites that read
`bpy.context.active_object` afterwards keep working unchanged. Defaults mirror the Blender 4.2 operators
(measured: SUN energy 1.0, AREA size 1.0; cube/sphere UVs on a "UVMap" layer; torus 48x12 segments).
"""
import math

import bmesh
import bpy
from mathutils import Euler, Matrix


def _finish(name: str, bm, location, rotation):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    obj.location = location
    obj.rotation_euler = Euler(rotation or (0.0, 0.0, 0.0), "XYZ")
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    return obj


def _bm_uv():
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    return bm


def primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    bm = _bm_uv()
    bmesh.ops.create_cube(bm, size=size, calc_uvs=True)
    return _finish("Cube", bm, location, rotation)


def primitive_cylinder_add(vertices=32, radius=1.0, depth=2.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    bm = _bm_uv()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=vertices, radius1=radius, radius2=radius, depth=depth, calc_uvs=True)
    return _finish("Cylinder", bm, location, rotation)


def primitive_cone_add(vertices=32, radius1=1.0, radius2=0.0, depth=2.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    bm = _bm_uv()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=vertices, radius1=radius1, radius2=radius2, depth=depth, calc_uvs=True)
    return _finish("Cone", bm, location, rotation)


def primitive_uv_sphere_add(segments=32, ring_count=16, radius=1.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    bm = _bm_uv()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=ring_count, radius=radius, calc_uvs=True)
    return _finish("Sphere", bm, location, rotation)


def primitive_ico_sphere_add(subdivisions=2, radius=1.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    bm = _bm_uv()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius, calc_uvs=True)
    return _finish("Icosphere", bm, location, rotation)


def primitive_torus_add(major_radius=1.0, minor_radius=0.25, major_segments=48, minor_segments=12, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    rings = []
    for i in range(major_segments):
        a = 2.0 * math.pi * i / major_segments
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(minor_segments):
            b = 2.0 * math.pi * j / minor_segments
            r = major_radius + minor_radius * math.cos(b)
            ring.append(bm.verts.new((r * ca, r * sa, minor_radius * math.sin(b))))
        rings.append(ring)
    for i in range(major_segments):
        r0, r1 = rings[i], rings[(i + 1) % major_segments]
        for j in range(minor_segments):
            j1 = (j + 1) % minor_segments
            f = bm.faces.new((r0[j], r1[j], r1[j1], r0[j1]))
            for loop, (u, v) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                loop[uv].uv = (u / major_segments, v / minor_segments)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _finish("Torus", bm, location, rotation)


def light_add(type="POINT", location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), **_kw):
    ld = bpy.data.lights.new(type.title(), type)
    if type == "SUN":
        ld.energy = 1.0
    if type == "AREA":
        ld.size = 1.0
    obj = bpy.data.objects.new(type.title(), ld)
    obj.location = location
    obj.rotation_euler = Euler(rotation or (0.0, 0.0, 0.0), "XYZ")
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    return obj


def shade_smooth(**_kw):
    """Smooth-shade the active mesh object (the call sites only smooth the object they just added)."""
    obj = bpy.context.view_layer.objects.active
    if obj is not None and obj.type == "MESH":
        obj.data.shade_smooth()


def transform_apply(location=False, rotation=False, scale=True, **_kw):
    """Bake the active object's scale (and optionally rotation/location) into its mesh, like the operator."""
    obj = bpy.context.view_layer.objects.active
    if obj is None or obj.type != "MESH":
        return
    mat = Matrix.Identity(4)
    if scale:
        mat = Matrix.Diagonal((*obj.scale, 1.0)) @ mat
        obj.scale = (1.0, 1.0, 1.0)
    if rotation:
        mat = obj.rotation_euler.to_matrix().to_4x4() @ mat
        obj.rotation_euler = (0.0, 0.0, 0.0)
    if location:
        mat = Matrix.Translation(obj.location) @ mat
        obj.location = (0.0, 0.0, 0.0)
    obj.data.transform(mat)
