---
name: bpy-bmesh-recipes
description: Tested Blender 4.2 pure-bmesh geometry recipes (annulus/rings, bevelled boxes, tapered cones, lofted shells, polar spoke/hole arrays, and axis transforms) for worker parts without bpy.ops.
license: MIT
metadata:
  audience: worker
---

# Tested `bmesh` Recipes (Blender 4.2)

All helpers use pure `bmesh` (never `bpy.ops`) in world metres (`mm / 1000.0`). Place imports (`math`, `from mathutils import Matrix`) and helper functions inside `build()`, finish with a manifold `Mesh`, free `bm`, and return the placed object in world coordinates:

```python
me = bpy.data.meshes.new(ID)
bm.to_mesh(me)
bm.free()
obj = bpy.data.objects.new(ID, me)
```

## 1. Annulus / Ring Along Z (`ro > ri > 0`)

```python
import math

def ring(bm, ro, ri, h, seg=64):
    to, ti, bo, bi = [], [], [], []
    for k in range(seg):
        a = 2.0 * math.pi * k / seg
        c, s = math.cos(a), math.sin(a)
        to.append(bm.verts.new((ro * c, ro * s, h * 0.5)))
        ti.append(bm.verts.new((ri * c, ri * s, h * 0.5)))
        bo.append(bm.verts.new((ro * c, ro * s, -h * 0.5)))
        bi.append(bm.verts.new((ri * c, ri * s, -h * 0.5)))
    for k in range(seg):
        n = (k + 1) % seg
        bm.faces.new((to[k], to[n], ti[n], ti[k]))
        bm.faces.new((bo[k], bi[k], bi[n], bo[n]))
        bm.faces.new((to[k], bo[k], bo[n], to[n]))
        bm.faces.new((ti[k], ti[n], bi[n], bi[k]))
```

## 2. Bevelled Box, Tapered Tube & Polar Array

- **Bevelled box**:
  ```python
  bmesh.ops.create_cube(bm, size=1.0)
  bmesh.ops.scale(bm, vec=(L, W, H), verts=bm.verts)
  bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(L, W, H) * 0.10, segments=2, affect="EDGES")
  ```
- **Tapered tube / boss**:
  ```python
  bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=r_bot, radius2=r_top, depth=h)
  ```
- **Rotate & translate vertices to world target**:
  ```python
  from mathutils import Matrix
  bmesh.ops.rotate(bm, cent=(0.0, 0.0, 0.0), matrix=Matrix.Rotation(angle_rad, 3, "X"), verts=bm.verts)
  bmesh.ops.translate(bm, vec=(wx, wy, wz), verts=bm.verts)
  ```
- **Polar array of radial ribs/spokes**: Build one spoke along `+X` with `create_cube`, duplicate via `bmesh.ops.spin` or loop over `k in range(count)` rotating each copy around Z by `2 * pi * k / count`.

