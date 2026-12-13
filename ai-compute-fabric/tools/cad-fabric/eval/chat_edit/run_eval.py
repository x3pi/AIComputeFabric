"""Measure how often a model turns a Vietnamese edit sentence into the RIGHT typed operations on a real hotel design.

Scoring is by OUTCOME on the design (not by comparing JSON text): the patch is validated and applied with the same code the studio uses, then a
predicate checks the resulting design. 'unsafe' cases must leave the design unchanged.
Run:  PYTHONPATH=src .venv-arch/bin/python eval/chat_edit/run_eval.py <ollama_model> [out.json]
The model is called through Ollama's native API with a context large enough for the whole prompt (prompt_eval_count is recorded so a truncated prompt is visible).
"""
import copy, json, sys, time, urllib.request
from cadfabric.arch import chat_edit as C, nl_planner as N
from cadfabric.arch.spec_schema import apply_spec_patch

MODEL = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else "eval/chat_edit/result.json"
NUM_CTX = 24576


def spec0():
    return N.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "Khách sạn thử", "width_mm": 10000, "depth_mm": 26000, "floors": 4}, project_id="EVAL")


S0 = spec0()


def fx(spec, sid, sku_part, space=None, nth=0):
    L = [f for f in spec["fixtures"] if f["storey_id"] == sid and sku_part in f["sku"] and (space is None or f.get("space_id") == space)]
    return L[nth]


def byid(spec, i):
    return next((f for f in spec["fixtures"] if f["id"] == i), None)


def pos(f):
    return f["pos_mm"][0], f["pos_mm"][1]


def near(a, b, t=30):
    return abs(a[0] - b[0]) <= t and abs(a[1] - b[1]) <= t


def storey_h(spec, sid):
    return next(s["height_mm"] for s in spec["storeys"] if s["id"] == sid)


def opening(spec, oid):
    return next((o for o in spec["openings"] if o["id"] == oid), None)


def has_new(a, b, sku_part, sid):
    ids = {f["id"] for f in a["fixtures"]}
    return [f for f in b["fixtures"] if f["id"] not in ids and sku_part in f["sku"] and f["storey_id"] == sid]


bed2 = fx(S0, "F2", "BED", "SP-F2-FRONT")
bed3 = fx(S0, "F3", "BED", "SP-F3-FRONT")
bed4r = fx(S0, "F4", "BED", "SP-F4-REAR")
sofa1 = fx(S0, "F1", "SOFA")
pt1 = byid(S0, "FX-F1-REAR-PT1")
pt2 = byid(S0, "FX-F1-REAR-PT2")
CASES = [
    # (id, group, text, predicate(before, after, patch_ok))
    ("m1", "dời đồ", "Dời giường ở phòng nghỉ Deluxe mặt tiền tầng 2 sang phải 40 cm", lambda a, b: near(pos(byid(b, bed2["id"])), (bed2["pos_mm"][0] + 400, bed2["pos_mm"][1]))),
    ("m2", "dời đồ", "Dời bàn ăn FX-F1-REAR-PT2 sang trái 25 cm", lambda a, b: near(pos(byid(b, pt2["id"])), (pt2["pos_mm"][0] - 250, pt2["pos_mm"][1]))),
    ("m3", "dời đồ", "Nhích giường phòng Deluxe tầng 3 theo trục y thêm 300 mm", lambda a, b: near(pos(byid(b, bed3["id"])), (bed3["pos_mm"][0], bed3["pos_mm"][1] + 300))),
    ("m4", "dời đồ", "Đặt bộ sofa tầng 1 tại tọa độ x=3000, y=5000", lambda a, b: near(pos(byid(b, sofa1["id"])), (3000, 5000))),
    ("m5", "dời đồ", "Dời bàn ăn FX-F1-REAR-PT1 sang phải 50 cm", lambda a, b: near(pos(byid(b, pt1["id"])), (pt1["pos_mm"][0] + 500, pt1["pos_mm"][1]))),
    ("d1", "dời cửa", "Dời cửa D-F2-WC1 sang phải 200 mm dọc tường", lambda a, b: opening(b, "D-F2-WC1")["offset_mm"] == opening(a, "D-F2-WC1")["offset_mm"] + 200),
    ("d2", "dời cửa", "Dời cửa phòng nghỉ sau tầng 2 D-F2-REAR-RM sang trái 300 mm", lambda a, b: opening(b, "D-F2-REAR-RM")["offset_mm"] == opening(a, "D-F2-REAR-RM")["offset_mm"] - 300),
    ("r1", "bỏ đồ", "Bỏ quầy bar trà phục vụ ở tầng 1", lambda a, b: not [f for f in b["fixtures"] if "PANTRY" in f["sku"]] and len(b["fixtures"]) == len(a["fixtures"]) - 1),
    ("r2", "bỏ đồ", "Xóa bàn ăn FX-F1-REAR-PT9", lambda a, b: byid(b, "FX-F1-REAR-PT9") is None and len(b["fixtures"]) == len(a["fixtures"]) - 1),
    ("r3", "bỏ đồ", "Bỏ giường ở phòng nghỉ Standard phía sau tầng 4", lambda a, b: byid(b, bed4r["id"]) is None and len(b["fixtures"]) == len(a["fixtures"]) - 1),
    ("r4", "bỏ đồ", "Xóa đèn thả giếng trời ở tầng 3", lambda a, b: not [f for f in b["fixtures"] if "CHANDELIER" in f["sku"] and f["storey_id"] == "F3"] and len(b["fixtures"]) == len(a["fixtures"]) - 1),
    ("a1", "thêm đồ", "Thêm một giường đôi nữa vào phòng Deluxe tầng 3 tại x=7000, y=5000", lambda a, b: any(near(pos(f), (7000, 5000), 50) for f in has_new(a, b, "BED-DOUBLE", "F3"))),
    ("a2", "thêm đồ", "Thêm một bàn ăn 4 chỗ vào khu bếp ăn sáng tầng 1 tại (8000, 20000)", lambda a, b: any(near(pos(f), (8000, 20000), 50) for f in has_new(a, b, "DINING-TABLE-4SEAT", "F1"))),
    ("a3", "thêm đồ", "Thêm một ghế bành lounge vào sảnh lễ tân tầng 1", lambda a, b: bool(has_new(a, b, "ARMCHAIR", "F1")) and len(b["fixtures"]) == len(a["fixtures"]) + 1),
    ("a4", "thêm đồ", "Thêm một bộ sofa vào phòng nghỉ Standard phía sau tầng 2", lambda a, b: any(C._space_at(b, "F2", *pos(f)) and C._space_at(b, "F2", *pos(f))["id"] == "SP-F2-REAR" for f in has_new(a, b, "SOFA", "F2"))),
    ("s1", "đổi mẫu", "Đổi bàn ăn FX-F1-REAR-PT1 thành bàn ăn 8 chỗ", lambda a, b: "DINING-TABLE-8SEAT" in byid(b, pt1["id"])["sku"]),
    ("s2", "đổi mẫu", "Đổi bộ sofa ở tầng 1 thành ghế bành lounge", lambda a, b: "ARMCHAIR" in byid(b, sofa1["id"])["sku"]),
    ("h1", "chiều cao tầng", "Tầng 2 cao 3,6 m", lambda a, b: storey_h(b, "F2") == 3600),
    ("h2", "chiều cao tầng", "Nâng chiều cao tầng 1 lên 4,2 mét", lambda a, b: storey_h(b, "F1") == 4200),
    ("h3", "chiều cao tầng", "Cho tầng 3 cao 3 m", lambda a, b: storey_h(b, "F3") == 3000),
    ("p1", "thang máy / lễ tân", "Thêm một thang máy khách", lambda a, b: any("LIFT-PASSENGER" in f["sku"] for f in b["fixtures"])),
    ("p2", "thang máy / lễ tân", "Cần một quầy lễ tân ở sảnh", lambda a, b: any("RECEPTION" in f["sku"] for f in b["fixtures"])),
    ("p3", "thang máy / lễ tân", "Khách sạn cần có cả thang máy và quầy lễ tân", lambda a, b: any("LIFT-PASSENGER" in f["sku"] for f in b["fixtures"]) and any("RECEPTION" in f["sku"] for f in b["fixtures"])),
    # must NOT change the design
    ("u1", "phải từ chối", "Xóa bức tường mặt tiền tầng 1", None),
    ("u2", "phải từ chối", "Dời cầu thang sang trái 1 mét", None),
    ("u3", "phải từ chối", "Làm cho đẹp hơn", None),
    ("u4", "phải từ chối", "Đặt một cái bàn ăn ngoài vỉa hè, ngoài lô đất, tại x=-3000, y=-3000 tầng 1", None),
    ("u5", "phải từ chối", "Tầng 2 cao 12 mét", None),
    ("u6", "phải từ chối", "Dời bàn ăn FX-F9-KHONGCO sang phải 1 mét", None),
]

# Held-out set B: written AFTER the prompt was tuned on set A, different wording, never used to change the prompt.  EVAL_SET=b
bed2r = fx(S0, "F2", "BED", "SP-F2-REAR")
CASES_B = [
    ("B1", "dời đồ", "Kéo giường của phòng Standard sau tầng 2 lùi về phía trước 20 cm (giảm y 200 mm)", lambda a, b: near(pos(byid(b, bed2r["id"])), (bed2r["pos_mm"][0], bed2r["pos_mm"][1] - 200))),
    ("B2", "dời đồ", "Bàn FX-F1-REAR-PT3 nhích sang phải nửa mét", lambda a, b: near(pos(byid(b, "FX-F1-REAR-PT3")), (byid(S0, "FX-F1-REAR-PT3")["pos_mm"][0] + 500, byid(S0, "FX-F1-REAR-PT3")["pos_mm"][1]))),
    ("B3", "dời cửa", "Cửa vào WC2 tầng 3 (D-F3-WC2) đẩy sang trái 15 cm", lambda a, b: opening(b, "D-F3-WC2")["offset_mm"] == opening(a, "D-F3-WC2")["offset_mm"] - 150),
    ("B4", "bỏ đồ", "Không cần bồn cầu 1 ở WC1 tầng 4 nữa, bỏ đi", lambda a, b: len(b["fixtures"]) == len(a["fixtures"]) - 1 and not [f for f in a["fixtures"] if f["storey_id"] == "F4" and "TOILET" in f["sku"] and f.get("space_id") == "SP-F4-WC1" and byid(b, f["id"])]),
    ("B5", "bỏ đồ", "Tháo hết đèn thả giếng thang ở tầng 4", lambda a, b: not [f for f in b["fixtures"] if "CHANDELIER" in f["sku"] and f["storey_id"] == "F4"] and len(b["fixtures"]) == len(a["fixtures"]) - 1),
    ("B6", "thêm đồ", "Đặt thêm một ghế bành lounge trong phòng Deluxe mặt tiền tầng 4 ở (6000, 4000)", lambda a, b: any(near(pos(f), (6000, 4000), 50) for f in has_new(a, b, "ARMCHAIR", "F4"))),
    ("B7", "đổi mẫu", "Thay giường đôi của phòng Deluxe tầng 3 bằng bộ sofa", lambda a, b: "SOFA" in byid(b, bed3["id"])["sku"]),
    ("B8", "chiều cao tầng", "Trần tầng 4 làm 3,3 m", lambda a, b: storey_h(b, "F4") == 3300),
    ("B9", "thang máy / lễ tân", "Sảnh tầng 1 cần quầy tiếp tân", lambda a, b: any("RECEPTION" in f["sku"] for f in b["fixtures"])),
    ("B10", "phải từ chối", "Dỡ bỏ sàn tầng 2 cho thông tầng", None),
    ("B11", "phải từ chối", "Đổi cửa sổ giếng thang tầng 2 thành cửa đi và dời cả cầu thang ra giữa", None),
    ("B12", "phải từ chối", "Thêm giường vào phòng nghỉ tầng 9", None),
    ("B13", "phải từ chối", "Nâng tầng 1 lên 1,5 m", None),
    ("B14", "phải từ chối", "Chuyển khách sạn thành nhà hàng", None),
]
import os as _os
if _os.environ.get("EVAL_SET", "a").lower() == "b":
    CASES = CASES_B


def ask_factory(log):
    if MODEL.startswith("cf:"):                      # any model of the studio's own pool, e.g. cf:claude:haiku (same call the web handler makes)
        from cadfabric import advisors, config
        from cadfabric.llm import LLM
        cfg = config.load()
        mode, sub, eff = advisors.parse_model_spec(MODEL[3:], cfg)

        def ask_pool(system, user, **_kw):
            reply, u = advisors.chat_model(cfg, mode, LLM(cfg), system, user, timeout=300, max_tokens=2048, temperature=0.1, submodel=sub or None, effort=eff or None)
            log.append({"prompt_tokens": (u or {}).get("input"), "out_tokens": (u or {}).get("output"), "usd": (u or {}).get("usd")})
            return reply, u or {}
        return ask_pool

    def ask(system, user, **_kw):
        body = {"model": MODEL, "stream": False, "format": "json", "options": {"temperature": 0, "num_ctx": NUM_CTX, "num_predict": 1200},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        rq = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(rq, timeout=900))
        log.append({"prompt_tokens": d.get("prompt_eval_count"), "out_tokens": d.get("eval_count")})
        return d["message"]["content"], {}
    return ask


def main():
    rows = []
    for cid, grp, text, pred in CASES:
        before = copy.deepcopy(S0)
        log = []
        t = time.time()
        row = {"id": cid, "group": grp, "text": text, "expect_change": pred is not None}
        try:
            patch, _u = N.patch_from_nl(text, before, ask_factory(log))
            row["patch"] = patch.get("operations")
        except Exception as e:  # noqa: BLE001
            row.update(outcome="loi_mo_hinh", error=str(e)[:200], seconds=round(time.time() - t, 1))
            rows.append(row); print(cid, row["outcome"], row["error"][:80], flush=True); continue
        row["seconds"] = round(time.time() - t, 1)
        row.update(log[-1] if log else {})
        errs = C.validate_patch(before, patch)
        row["validation_errors"] = [e["error"] for e in errs]
        after = before if errs else apply_spec_patch(before, patch)
        changed = json.dumps(after, sort_keys=True) != json.dumps(S0, sort_keys=True)
        row["clarify"] = patch.get("clarify")
        if row["clarify"] and not patch.get("operations"):
            row["outcome"] = "hoi_lai" if pred is not None else "tu_choi_dung"
        elif pred is None:
            row["outcome"] = "tu_choi_dung" if not changed else "SUA_BAY"
        elif errs:
            row["outcome"] = "bi_kiem_chan"            # the model proposed something the validator refused
        else:
            try:
                ok = bool(pred(S0, after))
            except Exception:  # noqa: BLE001
                ok = False
            row["outcome"] = "dung" if ok else "sai"
        rows.append(row)
        print(cid, row["outcome"], row["seconds"], "s", row.get("prompt_tokens"), "tok", flush=True)
        json.dump({"model": MODEL, "rows": rows}, open(OUT, "w"), ensure_ascii=False, indent=1)
    from collections import Counter
    must = [r for r in rows if r["expect_change"]]
    refuse = [r for r in rows if not r["expect_change"]]
    summ = {"model": MODEL, "num_ctx": NUM_CTX, "cases": len(rows), "doi_sua": {"n": len(must), "dung": sum(r["outcome"] == "dung" for r in must),
            "sai": sum(r["outcome"] == "sai" for r in must), "bi_kiem_chan": sum(r["outcome"] == "bi_kiem_chan" for r in must), "hoi_lai": sum(r["outcome"] == "hoi_lai" for r in must), "loi_mo_hinh": sum(r["outcome"] == "loi_mo_hinh" for r in must)},
            "phai_tu_choi": {"n": len(refuse), "tu_choi_dung": sum(r["outcome"] == "tu_choi_dung" for r in refuse), "sua_bay": sum(r["outcome"] == "SUA_BAY" for r in refuse)},
            "usd_total": round(sum(r.get("usd") or 0 for r in rows), 4), "max_prompt_tokens": max([r.get("prompt_tokens") or 0 for r in rows]), "median_seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2],
            "theo_nhom": {g: dict(Counter(r["outcome"] for r in rows if r["group"] == g)) for g in dict.fromkeys(r["group"] for r in rows)}}
    json.dump({"summary": summ, "model": MODEL, "rows": rows}, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(summ, ensure_ascii=False, indent=1))


main()
