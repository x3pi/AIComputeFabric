#!/bin/sh
# The grader must pass the reference and fail every planted fault.  sh validate_grader.sh [fault ...]
set -e
D=$(dirname "$(readlink -f "$0")")
FAULTS=${*:-"reference ratio bending life torsion loose_key short_key no_spacer blocked phase tight_cavity no_shoulder shaft_rub short_shaft five_bolts thin_wall"}
C=${CONTAINER:-cfm_v2}
docker rm -f $C >/dev/null 2>&1 || true
docker run -d --name $C --network none --memory 6g --cpus 4 --pids-limit 512 cadfabric-mech-pilot sleep 7200 >/dev/null
for f in reference.py export.py check.py; do docker exec -i $C sh -c "cat > /home/cad/work/$f" < "$D/$f"; done
for fault in $FAULTS; do
  docker exec -e FAULT="$fault" $C sh -c 'cd /home/cad/work && rm -rf out && timeout 600 python export.py reference.py out && timeout 900 python check.py out' | FAULT="$fault" python3 -I -c '
import json,os,sys
t=[l for l in sys.stdin.read().splitlines() if l.startswith("GRADE ")][-1]
g=json.loads(t[6:]); bad=[r for r in g["results"] if not r["ok"]]
print("%-13s %d/%d  failed: %s" % (os.environ["FAULT"], g["passed"], g["total"], "; ".join("%s [%s]" % (r["check"], r["detail"][:110]) for r in bad[:6]) or "-"), flush=True)'
done
docker rm -f $C >/dev/null
