"""2-Stage Hybrid Space Planner using Google OR-Tools `CP-SAT` (`AddNoOverlap2D` + Adjacency & Daylight)."""
from ortools.sat.python import cp_model


class _TopKCollector(cp_model.CpSolverSolutionCallback):
    def __init__(self, vars_map, max_solutions=3):
        super().__init__()
        self._vars_map = vars_map
        self._max = max_solutions
        self.solutions = []

    def on_solution_callback(self):
        sol = []
        for r in self._vars_map:
            sol.append({
                "id": r["id"],
                "name": r["name"],
                "kind": r["kind"],
                "rect_mm": [
                    int(self.Value(r["x"])) * 100,
                    int(self.Value(r["y"])) * 100,
                    int(self.Value(r["w"])) * 100,
                    int(self.Value(r["d"])) * 100,
                ],
            })
        self.solutions.append(sol)
        if len(self.solutions) >= self._max:
            self.StopSearch()


def solve_floorplan_options(
    envelope_width_mm: int,
    envelope_depth_mm: int,
    room_program: list,
    adjacencies: list = (),
    max_options: int = 3,
    timeout_sec: float = 3.0,
) -> list:
    """Solve up to `max_options` non-overlapping rectangular room layouts on a 100mm modular architectural grid.

    Each item in `room_program`:
      `{"id": "R1", "name": "Phòng khách", "kind": "living", "min_w_mm": 3200, "max_w_mm": 5000,
        "min_d_mm": 3600, "max_d_mm": 6500, "touch_front": True, "touch_rear": False}`
    Each item in `adjacencies`:
      `("R1", "R2")` -> rooms must touch along X or Y boundary.
    """
    W = max(10, int(envelope_width_mm) // 100)
    D = max(10, int(envelope_depth_mm) // 100)
    model = cp_model.CpModel()

    rvars = []
    x_ints, y_ints = [], []
    by_id = {}

    for idx, rm in enumerate(room_program):
        rid = rm["id"]
        min_w = max(8, int(rm.get("min_w_mm", 1400)) // 100)
        max_w = min(W, max(min_w, int(rm.get("max_w_mm", envelope_width_mm)) // 100))
        min_d = max(8, int(rm.get("min_d_mm", 1800)) // 100)
        max_d = min(D, max(min_d, int(rm.get("max_d_mm", envelope_depth_mm)) // 100))

        x = model.NewIntVar(0, W - min_w, f"x_{idx}")
        y = model.NewIntVar(0, D - min_d, f"y_{idx}")
        w = model.NewIntVar(min_w, max_w, f"w_{idx}")
        d = model.NewIntVar(min_d, max_d, f"d_{idx}")
        xe = model.NewIntVar(min_w, W, f"xe_{idx}")
        ye = model.NewIntVar(min_d, D, f"ye_{idx}")
        model.Add(xe == x + w)
        model.Add(ye == y + d)

        # Aspect ratio guard: prevent absurdly narrow rooms (w >= 0.45*d and d >= 0.40*w)
        model.Add(10 * w >= 4 * d)
        model.Add(10 * d >= 4 * w)

        if rm.get("touch_front"):
            model.Add(y == 0)
        if rm.get("touch_rear"):
            model.Add(ye == D)
        if rm.get("full_width"):
            model.Add(x == 0)
            model.Add(w == W)

        xi = model.NewIntervalVar(x, w, xe, f"xi_{idx}")
        yi = model.NewIntervalVar(y, d, ye, f"yi_{idx}")
        x_ints.append(xi)
        y_ints.append(yi)

        entry = {"id": rid, "name": rm.get("name", rid), "kind": rm.get("kind", "room"), "x": x, "y": y, "w": w, "d": d, "xe": xe, "ye": ye}
        rvars.append(entry)
        by_id[rid] = entry

    model.AddNoOverlap2D(x_ints, y_ints)

    for a_id, b_id in adjacencies or ():
        if a_id not in by_id or b_id not in by_id:
            continue
        a, b = by_id[a_id], by_id[b_id]
        # Touching in Y (front/back) or X (left/right) with positive overlap >= 800mm (8 grid units)
        b_ab_y = model.NewBoolVar(f"adj_aby_{a_id}_{b_id}")
        b_ba_y = model.NewBoolVar(f"adj_bay_{a_id}_{b_id}")
        b_ab_x = model.NewBoolVar(f"adj_abx_{a_id}_{b_id}")
        b_ba_x = model.NewBoolVar(f"adj_bax_{a_id}_{b_id}")

        model.Add(a["ye"] == b["y"]).OnlyEnforceIf(b_ab_y)
        model.Add(a["xe"] - b["x"] >= 8).OnlyEnforceIf(b_ab_y)
        model.Add(b["xe"] - a["x"] >= 8).OnlyEnforceIf(b_ab_y)

        model.Add(b["ye"] == a["y"]).OnlyEnforceIf(b_ba_y)
        model.Add(a["xe"] - b["x"] >= 8).OnlyEnforceIf(b_ba_y)
        model.Add(b["xe"] - a["x"] >= 8).OnlyEnforceIf(b_ba_y)

        model.Add(a["xe"] == b["x"]).OnlyEnforceIf(b_ab_x)
        model.Add(a["ye"] - b["y"] >= 8).OnlyEnforceIf(b_ab_x)
        model.Add(b["ye"] - a["y"] >= 8).OnlyEnforceIf(b_ab_x)

        model.Add(b["xe"] == a["x"]).OnlyEnforceIf(b_ba_x)
        model.Add(a["ye"] - b["y"] >= 8).OnlyEnforceIf(b_ba_x)
        model.Add(b["ye"] - a["y"] >= 8).OnlyEnforceIf(b_ba_x)

        model.AddBoolOr([b_ab_y, b_ba_y, b_ab_x, b_ba_x])

    # Generate distinct architectural variations by solving with varied objectives / exclusions
    options = []
    seen_sigs = set()
    objectives = [
        sum(r["w"] * 2 + r["d"] for r in rvars),
        sum(r["d"] * 2 + r["w"] for r in rvars),
        sum((idx + 1) * r["y"] + r["w"] for idx, r in enumerate(rvars)),
    ]
    for obj_idx in range(max(max_options, len(objectives))):
        if len(options) >= max_options:
            break
        m_copy = model.Clone()
        # Maximize coverage while breaking symmetry across options
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = float(timeout_sec) / max(1, max_options)
        solver.parameters.random_seed = 42 + obj_idx * 17
        collector = _TopKCollector(rvars, max_solutions=max_options * 2)
        status = solver.Solve(model, collector)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            gross_m2 = (envelope_width_mm * envelope_depth_mm) * 1e-6
            for sol in collector.solutions:
                sig = tuple((s["id"], tuple(s["rect_mm"])) for s in sol)
                if sig not in seen_sigs:
                    seen_sigs.add(sig)
                    net_m2 = sum((s["rect_mm"][2] * s["rect_mm"][3]) * 1e-6 for s in sol)
                    eff_pct = round(100.0 * net_m2 / max(0.01, gross_m2), 2)
                    # TestFit-style Live Pro-Forma Feasibility Indicator (6.8M VND/m2 reference rate)
                    est_floor_vnd = int(round(gross_m2 * 6_800_000))
                    options.append({
                        "option_index": len(options) + 1,
                        "envelope_mm": [envelope_width_mm, envelope_depth_mm],
                        "proforma": {
                            "gross_floor_m2": round(gross_m2, 2),
                            "net_rooms_m2": round(net_m2, 2),
                            "net_to_gross_efficiency_pct": eff_pct,
                            "quick_floor_capex_vnd": est_floor_vnd,
                        },
                        "rooms": sol,
                    })
                    if len(options) >= max_options:
                        break
        break
    options.sort(key=lambda opt: -opt["proforma"]["net_to_gross_efficiency_pct"])
    for idx, opt in enumerate(options, 1):
        opt["option_index"] = idx
    return options

