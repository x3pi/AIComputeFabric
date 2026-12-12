"""The mechanical pipeline: request -> spec & plan -> checks -> (person approves) -> build -> verify -> audit -> export -> render -> animate.

A mechanical project has no revisions: its files sit in the project folder (spec.md, plan.py, out/...), so its one version is "main"
and `engine.rev_dir()` resolves to the project folder itself.
"""
import os

from .base import Profile, data_path

MARKERS = ("spec.md", "plan.py", "part.py", "request.md", "out/model.py")


def _funcs():
    from . import mech_steps
    return mech_steps.FUNCS


def make() -> Profile:
    return Profile(
        id="mech", name_vi="Cơ khí (CadQuery)", domain="mech",
        desc_vi="Từ yêu cầu: bản đặc tả, kế hoạch chi tiết, phép kiểm đo được, người duyệt, dựng cụm lắp ráp, kiểm tra, xuất BOM/bản vẽ, render, hoạt ảnh.",
        flow_file="flow_steps.mech.json", base_steps=data_path("mech", "steps.json"), contract=data_path("mech", "contract.json"), funcs=_funcs,
        detect=lambda pd: any(os.path.exists(os.path.join(pd, m)) for m in MARKERS),
        versions=lambda pd: ["main"], valid_version=lambda v: str(v or "") == "main",
        anchor="spec.md", unchained=(), caps=(), inputs=("request.md",), resume=True)
