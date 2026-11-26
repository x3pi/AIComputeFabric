"""Run a model file (it must define build()) and write each labelled child as <label>.brep. Separate process from the grader."""
import os, runpy, sys
from OCP.BRepTools import BRepTools

ns = runpy.run_path(sys.argv[1], run_name="candidate")
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
for c in ns["build"]().children:
    name = "".join(ch for ch in str(c.label) if ch.isalnum() or ch == "_")[:40] or "unnamed"
    BRepTools.Write_s(c.wrapped, os.path.join(out, name + ".brep"))
