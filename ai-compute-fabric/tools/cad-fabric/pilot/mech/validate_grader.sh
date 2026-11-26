#!/bin/sh
# The grader must pass the reference and fail every planted fault. Run from this folder.
set -e
D=$(dirname "$(readlink -f "$0")")
docker rm -f cfm_v >/dev/null 2>&1 || true
docker run -d --name cfm_v --network none --memory 6g --cpus 4 --pids-limit 512 cadfabric-mech-pilot sleep 1800 >/dev/null
for f in reference.py export.py check.py; do docker exec -i cfm_v sh -c "cat > /home/cad/work/$f" < "$D/$f"; done
for fault in "" teeth phase short_shaft tight_cavity no_shoulder shaft_rub five_bolts trapezoid; do
  docker exec -e FAULT="$fault" cfm_v sh -c 'cd /home/cad/work && rm -rf out && timeout 300 python export.py reference.py out && timeout 600 python check.py out' | FAULT="$fault" python3 -I -c '
import json,os,sys
t=[l for l in sys.stdin.read().splitlines() if l.startswith("GRADE ")][-1]
g=json.loads(t[6:]); bad=[r for r in g["results"] if not r["ok"]]
print("%-13s %d/%d  failed: %s" % (os.environ["FAULT"] or "(reference)", g["passed"], g["total"], "; ".join("%s [%s]" % (r["check"], r["detail"][:90]) for r in bad[:5]) or "-"))'
done
docker rm -f cfm_v >/dev/null
