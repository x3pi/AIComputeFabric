import glob, json, os, sys
from cadfabric.arch import clash3d, clash_triage
from cadfabric.arch.lib_store import load_clash_rules
OUT = sys.argv[1]
res = {}
for ifc in sorted(glob.glob(OUT + "/*/revisions/rev1/build/design.ifc")):
    t = ifc.split("/")[-5]
    rules = dict(load_clash_rules(), max_reported=10**6)
    d = clash3d.detect(ifc, rules)
    tr = clash_triage.triage(d["clashes"])
    import collections
    pc = collections.Counter()
    for c in d["clashes"]:
        r = clash_triage.classify(c, clash_triage.load_rules()) if c["severity"] != "soft" else {"id": "tiep_xuc_cho_phep"}
        pc[("%s-%s" % tuple(sorted((c["a_discipline"], c["b_discipline"]))), c["severity"], r["id"])] += 1
    res[t] = {"counts": d["counts"], "triage": tr, "pair_cat": {"|".join(k): v for k, v in pc.items()}}
    print(t, d["counts"]["total"], d["counts"]["hard"], tr["by_verdict"], flush=True)
json.dump(res, open(OUT + "/triage.json", "w"), ensure_ascii=False, indent=1)
