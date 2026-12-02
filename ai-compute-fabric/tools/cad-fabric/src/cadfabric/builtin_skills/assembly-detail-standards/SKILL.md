---
name: assembly-detail-standards
description: Domain-neutral decomposition, naming, clearance, and kinematic joint standards for detailed multi-part 3D Blender assemblies so moving subassemblies animate cleanly without collisions.
license: MIT
metadata:
  audience: director
---

# Multi-Part Assembly Detail & Rigging Standards (Blender)

Use this skill for detailed multi-part Blender scenes (consumer products, articulated mechanisms, vehicles, enclosures, or props with moving hinges/slides/rotors).

## 1. Subassembly Breakdown & Naming

- Decompose assemblies into real physical subparts rather than coarse single blocks: separate housings (top/bottom shells), structural frame members, covers/lids, hinges, fasteners/pins, actuators/motors, interfaces/buttons, and trim/pads.
- Use short, consistent ASCII part IDs (`base_frame`, `cover_top`, `hinge_pin_L`) and use `_L` / `_R` suffixes for left/right symmetric pairs (`y = 0` symmetry plane when symmetric). One logical part ID per solid mesh.

## 2. Contact vs Clearance Rules

- **Non-moving adjacent panels/covers**: Leave an explicit `0.15–0.50 mm` visual seam or mating clearance (`print_mode` rules tighten or match printer tolerances when 3D printing).
- **Physical contacts & fasteners**: List genuinely touching attached pairs (hinge pin inside knuckle, wheel on axle, cover seated on lip) in `allowed_contacts` so overlap checks distinguish intentional joints from collisions. Never allow moving children to interpenetrate non-parent parts during motion.

## 3. Kinematic Joints & Geometric Polish

- Define one joint record per independent moving group: set `origin` at the true physical pivot center, `axis` as a unit vector, `children` listing every part that moves rigidly with that group, and `coaxial: true` for parts spinning about their own symmetry axis (`span_rad` signed, e.g. `2 * pi` per full turn).
- Specify exact world dimensions, positions, and orientations in `mm`; chamfer/bevel sharp exterior edges for realistic studio highlights and clean silhouette definition.

