"""Kit of parts: parametric architectural components for the 3D scene (`arch.kit`).

Ideas learned from building_tools (MIT) and Infinigen 2 (BSD-3), rewritten here (see
reference_dossiers/OSS_GEOMETRY_STUDY_2026-12-16.md). Every component:
  - is a pure-Python *plan* (vertices + faces + a material group per face) that runs and is tested
    without Blender; `blender_io` turns a plan into a mesh object inside Blender;
  - takes its numbers from `arch_libraries/kit/kit_rules.json` <- office override <- spec["kit_overrides"]
    (`rules.load_kit_rules`), never from constants in code;
  - is deterministic for given parameters (no hidden randomness).

Modules:
  meshplan     - MeshPlan container (shared vertices, oriented faces, groups)
  mesh_qa      - pre-render mesh checks (zero-area, non-manifold, flipped, open, non-finite)
  wall_opening - wall slab with real openings: reveals, frame, mullions, glass, sill
  profiles     - profile library + mitred sweep around an opening (casing / trim)
  rules        - kit rules loader
  blender_io   - plan -> bpy object (Blender only)
"""
