"""CadFabric ArchViz Engine (`cadfabric.arch.archviz`).

Bridges deterministic OpenBIM (`DesignSpec -> IFC4 / DXF / BOQ`) with studio-grade photorealistic
architectural visualization while enforcing strict `G01..G10` engineering & epistemic immutability:
  - `registry.py`: Content-addressed SQLite + file cache for verified CC0 PBR textures, 3D glTF assets & HDRIs
  - `director.py`: `Qwen` Local Worker (`$0`) Art Direction & Semantic Slot Composer + `usage.json` token ledger
  - `blender_archviz.py`: Real-scale Box/Triplanar PBR shaders, instanced 3D botanicals/props, 4 Lighting Presets
    (`daylight`, `golden_hour`, `blue_hour`, `interior_soft`), `360°` Equirectangular Panorama & `MP4` Walkthrough
  - `qa.py`: Quantitative `G01..G10` Hard Gates, Before/After A/B Contact Sheet & 100-pt External Visual Critic
"""

