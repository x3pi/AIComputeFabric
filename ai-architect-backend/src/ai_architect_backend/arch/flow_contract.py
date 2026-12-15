"""Input/output contract of every flow step, as data (arch_libraries/studio/flow_contract.json).

Before this module the inputs of a step were implicit: a step read whatever files earlier steps had left (ordering was only
guessed from mtimes), and a step that "finished" without writing its outputs still showed as done until the next status read.
Now each step declares:
  requires  files that must exist before it runs   -> `preflight` refuses to start, and names the step that makes the file
  uses      files it reads but copes without      -> `preflight` reports them as warnings (the result is less trustworthy)
  produces  files it must leave behind            -> `postcheck` turns "step said ok but wrote nothing" into an error
All three are pure (they only look at the disk); `dashboard.run_flow` applies them, `render_markdown` documents them.
Mode (flow document key "contract"): "enforce" (default) | "warn" (report, never stop) | "off".
"""
import glob
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "studio", "flow_contract.json")
MODES = ("enforce", "warn", "off")


class ContractError(ValueError):
    """A step's required input is missing, or its declared output was not written."""


def load(path: str = None) -> dict:
    with open(path or _PATH, encoding="utf-8") as f:
        doc = json.load(f)
    if doc.get("schema") != "cadfabric.flow_contract.v1" or not isinstance(doc.get("steps"), dict):
        raise ValueError("flow_contract.json: schema không đúng")
    return doc["steps"]


def validate(contract: dict, step_ids: list) -> list:
    """Problems in the contract itself: unknown steps, a `requires` nobody produces (and no human supplies), bad types."""
    errs, producers = [], {}
    for sid, c in contract.items():
        for k in ("requires", "uses", "produces"):
            if not isinstance(c.get(k), list) or not all(isinstance(x, str) and x for x in c[k]):
                errs.append(f"{sid}.{k}: phải là danh sách chuỗi")
        for p in c.get("produces") or []:
            producers.setdefault(p, []).append(sid)
    for sid in step_ids:
        if sid not in contract:
            errs.append(f"bước {sid} chưa có hợp đồng")
    for sid in contract:
        if sid not in step_ids:
            errs.append(f"hợp đồng của bước lạ {sid}")
    order = {s: i for i, s in enumerate(step_ids)}
    for sid, c in contract.items():
        for p in c.get("requires") or []:
            if p == "design_spec.json":
                continue                                        # the one input a person (or the planner) supplies
            by = [s for s in producers.get(p, []) if order.get(s, 99) < order.get(sid, -1)]
            if not by:
                errs.append(f"{sid} cần {p} nhưng không bước nào TRƯỚC nó tạo ra tệp này")
    return errs


def producers_of(contract: dict, rel: str) -> list:
    return [sid for sid, c in contract.items() if rel in (c.get("produces") or [])]


def _present(project_dir: str, rev: str, rel: str) -> bool:
    from . import engine as E
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    if rel == "@studio_round":
        return bool(glob.glob(os.path.join(project_dir, "studio", rev, "round_*", "markups.json")))
    if rel == "@package_zip":
        return os.path.isfile(os.path.join(project_dir, f"Ho_So_Ban_Giao_{rev}_Full.zip"))
    p = os.path.join(rdir, rel)
    if os.path.isdir(p):
        return any(os.path.isfile(f) for f in glob.glob(os.path.join(p, "*")))
    return os.path.isfile(p)


def preflight(contract: dict, step_id: str, project_dir: str, rev: str) -> dict:
    """-> {"missing": [{path, made_by}], "warnings": [{path, made_by}]}  (empty lists = good to run)."""
    c = contract.get(step_id) or {}
    out = {"missing": [], "warnings": []}
    for key, bucket in (("requires", "missing"), ("uses", "warnings")):
        for rel in c.get(key) or []:
            if not _present(project_dir, rev, rel):
                out[bucket].append({"path": rel, "made_by": [s for s in producers_of(contract, rel) if s != step_id]})
    return out


def postcheck(contract: dict, step_id: str, project_dir: str, rev: str) -> list:
    """Declared outputs the step did not leave behind (empty = contract kept)."""
    return [rel for rel in (contract.get(step_id) or {}).get("produces") or [] if not _present(project_dir, rev, rel)]


def io_status(contract: dict, step_id: str, project_dir: str, rev: str) -> list:
    """Every declared input/output of a step with whether it exists now: [{kind: requires|uses|produces, path, present}]."""
    c = contract.get(step_id) or {}
    return [{"kind": k, "path": rel, "present": _present(project_dir, rev, rel)} for k in ("requires", "uses", "produces") for rel in c.get(k) or []]


def describe_missing(step_id: str, pre: dict) -> str:
    parts = []
    for m in pre["missing"]:
        who = ", ".join(m["made_by"])
        parts.append(f"{m['path']}" + (f" (do bước {who} tạo ra — chạy bước đó trước)" if who else " (cần người cung cấp)"))
    return f"bước {step_id} thiếu đầu vào bắt buộc: " + "; ".join(parts)


def render_markdown(contract: dict, step_names: dict) -> str:
    """The flow table for docs/LUONG-XU-LY.md, generated from the contract so the document cannot drift from the code."""
    lines = ["| # | Bước | Bắt buộc có trước | Đọc nếu có | Phải tạo ra |", "|---|---|---|---|---|"]
    for i, sid in enumerate(step_names, 1):
        c = contract.get(sid) or {}
        cell = lambda k: "<br>".join(f"`{x}`" for x in c.get(k) or []) or "—"  # noqa: E731
        lines.append(f"| {i} | **{sid}** — {step_names[sid]} | {cell('requires')} | {cell('uses')} | {cell('produces')} |")
    return "\n".join(lines) + "\n"


_BEGIN, _END = "<!-- contract:begin -->", "<!-- contract:end -->"


def write_doc(doc_path: str) -> bool:
    """Replace the table between the markers of the flow document with the one generated from the contract."""
    from . import dashboard as D
    names = {s["id"]: s.get("short_vi") or s["id"] for s in D.load_flow(None)[0]["steps"]}
    with open(doc_path, encoding="utf-8") as f:
        txt = f.read()
    a, b = txt.index(_BEGIN) + len(_BEGIN), txt.index(_END)
    new = txt[:a] + "\n" + render_markdown(load(), names) + txt[b:]
    if new != txt:
        with open(doc_path, "w", encoding="utf-8") as f:
            f.write(new)
    return new != txt


if __name__ == "__main__":
    import sys
    if "--write-doc" in sys.argv:
        print("đã cập nhật" if write_doc(os.path.join(os.path.dirname(_PATH), "..", "..", "..", "..", "docs", "LUONG-XU-LY.md")) else "đã đồng bộ")
