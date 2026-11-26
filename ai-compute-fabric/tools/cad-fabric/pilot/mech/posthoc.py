#!/usr/bin/env python3
"""Diagnostic only (not a run score): grade saved rounds with the model's own asserts disabled (python -O), to see how close a non-building file was."""
import glob, sys
import pilot as P

work, judge = P.Box("cfm_post_work"), P.Box("cfm_post_judge")
try:
    work.put("/home/cad/work/export.py", P.read("export.py")); judge.put("/home/cad/work/check.py", P.read("check.py"))
    for f in sorted(glob.glob(sys.argv[1] + "/round-*.py")):
        work.put("/home/cad/work/model.py", open(f).read())
        rc, out, _ = work.run("sh -c 'rm -rf out && python -O export.py model.py out'", 400)
        if rc:
            print(f, "does not run:", out.strip().splitlines()[-1][:160]); continue
        rc, out, tar = P.sh(["docker", "exec", work.name, "tar", "-C", "/home/cad/work", "-cf", "-", "out"])
        judge.run("rm -rf out"); P.sh(["docker", "exec", "-i", judge.name, "tar", "-C", "/home/cad/work", "-xf", "-"], tar)
        rc, out, _ = judge.run("python check.py out", 900)
        g = P.json.loads([x for x in out.splitlines() if x.startswith("GRADE ")][-1][6:])
        print(f, "%d/%d" % (g["passed"], g["total"]))
        for r in g["results"]:
            if not r["ok"]:
                print("    FAIL", r["check"], "|", r["detail"][:150])
finally:
    work.close(); judge.close()
