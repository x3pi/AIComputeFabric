"""Standalone Blender 4.2 template scripts executed in Sovereign Agent Studio workspaces."""
from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).resolve().parent

_SCENE_CORE_SRC = (_DIR / "scene_core.py").read_text(encoding="utf-8")
_MOD_01_SRC = (_DIR / "mod_01_structure.py").read_text(encoding="utf-8")
_MOD_02_SRC = (_DIR / "mod_02_facade.py").read_text(encoding="utf-8")
_MOD_03_SRC = (_DIR / "mod_03_materials.py").read_text(encoding="utf-8")
_MOD_04_SRC = (_DIR / "mod_04_landscape_legacy.py").read_text(encoding="utf-8")
_MOD_04A_INTERIOR_SRC = (_DIR / "mod_04a_interior.py").read_text(encoding="utf-8")
_MOD_04B_LANDSCAPE_SRC = (_DIR / "mod_04b_landscape.py").read_text(encoding="utf-8")
_RENDER_SCENE_SRC = (_DIR / "render_scene.py").read_text(encoding="utf-8")

__all__ = [
    "_SCENE_CORE_SRC",
    "_MOD_01_SRC",
    "_MOD_02_SRC",
    "_MOD_03_SRC",
    "_MOD_04_SRC",
    "_MOD_04A_INTERIOR_SRC",
    "_MOD_04B_LANDSCAPE_SRC",
    "_RENDER_SCENE_SRC",
]
