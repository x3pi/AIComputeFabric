import sys, time
from cadfabric.arch import dashboard as D
t = time.time()
r = D.STEP_FUNCS["archviz"](sys.argv[1], "rev1", {"mode": "hero", "sync_assets": False, "samples": 48}, lambda m: print("   ", m, flush=True))
print("DONE", round(time.time() - t), "s", r, flush=True)
