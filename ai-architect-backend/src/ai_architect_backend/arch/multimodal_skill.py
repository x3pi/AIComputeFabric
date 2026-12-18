"""Multimodal Text/Image-to-BIM & 3D Skill loader & prompt snippet for AI Architect orchestrator."""
from __future__ import annotations

import os
from functools import lru_cache

MULTIMODAL_BIM_3D_SKILL_PROMPT = (
    "[TEXT & IMAGE TO BIM / 3D SKILL]\n"
    "- Use Track 1 (Parametric OpenBIM + OpenCASCADE B-Rep + Native IFC4) for buildings, floorplans, structural/facade features (`bim_text_to_project`, `bim_facade_image_to_project`, `bim_floorplan_image_to_bim`, `bim_text_to_3d_brep`).\n"
    "- For arbitrary user facade photos, never hardcode templates: use Compositional `FacadeGrammarIR` (`bim_extract_facade_grammar` -> `bim_compile_facade_grammar` -> `bim_refine_3d_to_match_image` closed-loop visual fidelity critic).\n"
    "- Use Track 2 (`bim_image_to_3d_asset`) for sculptural furniture/decor meshes (`local_procedural` offline or localhost-only TRELLIS.2/Hunyuan3D endpoint) and register them into `bim_families.py` (`bim_list_families`) with exact `bbox_mm` + 2D footprint parity.\n"
    "- Use Vietnamese Parametric Kit tools for climate, roof, gate/fence & kitchen engineering: `bim_add_louver_system` / `bim_remove_louver_system` (Auto Lam `md` BOQ), `bim_build_vn_smart_roof` (trusses `kg` + tiles `viên` + ridge `md`), `bim_build_vn_gate_fence` (gate `m2` + fence `md`), and `bim_build_vn_kitchen_cabinet` (upper/lower/stone/island `md`).\n"
    "- Privacy invariant: NEVER upload user images to external cloud servers (`use_vlm=False` by default, local file paths & loopback-only 3D endpoints).\n"
    "- Always enforce the 3-Gate verification loop (`bim_validate_spatial_layout`, `bim_audit_3d_scene`, `bim_visual_qa_critic`) on generated BIM outputs."
)


@lru_cache(maxsize=1)
def load_multimodal_skill_markdown() -> str:
    """Locate and return `.agents/skills/text-image-to-bim-3d/SKILL.md` if present."""
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(7):
        cand = os.path.join(cur, ".agents", "skills", "text-image-to-bim-3d", "SKILL.md")
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8") as fh:
                return fh.read()
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return MULTIMODAL_BIM_3D_SKILL_PROMPT


@lru_cache(maxsize=1)
def load_universal_image_skill_markdown() -> str:
    """Locate and return `.agents/skills/universal-image-to-3d-bim/SKILL.md` if present."""
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(7):
        cand = os.path.join(cur, ".agents", "skills", "universal-image-to-3d-bim", "SKILL.md")
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8") as fh:
                return fh.read()
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return MULTIMODAL_BIM_3D_SKILL_PROMPT
