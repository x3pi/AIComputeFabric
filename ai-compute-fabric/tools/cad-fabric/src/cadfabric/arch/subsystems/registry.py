"""Central Subsystem Registry, Cost Delta Estimator & Domain Verification Gates (`D1..D4`)."""
from decimal import Decimal, ROUND_HALF_UP
from ..lib_store import load_norms_and_prices
from ..typology_registry import resolve_typology
from . import backup_ats_ups, elv_network_cctv, fire_alarm_exit, grease_trap_booster, hvac_exhaust, lightning_earthing, universal_elderly_access

SUBSYSTEM_CATALOG: dict[str, dict] = {
    "power_lighting_core": {
        "id": "power_lighting_core",
        "name_vi": "Hệ thống Điện chiếu sáng, Ổ cắm & Tủ điện (MSB/DB)",
        "group": "electrical",
        "core": True,
        "viewer_category": "elec",
        "color_hex": "#16A34A",
        "codes_vn": ["TCVN 9206:2012", "TCVN 7114-1:2008"],
        "description": "Tủ tổng MSB, tủ tầng DB, chiếu sáng LED, ổ cắm RCBO 30mA, điều hòa & mạch động lực thiết bị.",
    },
    "plumbing_drain_core": {
        "id": "plumbing_drain_core",
        "name_vi": "Hệ thống Cấp nước PPR & Thoát nước dốc 2% uPVC",
        "group": "plumbing",
        "core": True,
        "viewer_category": "plumb",
        "color_hex": "#0284C7",
        "codes_vn": ["TCVN 4513:1988", "TCVN 4474:1987"],
        "description": "Trục đứng hộp kỹ thuật, mạng cấp nước PPR Steiner trần và thoát trọng lực A* dốc 2%.",
    },
    "fire_alarm_exit": {
        "id": "fire_alarm_exit",
        "name_vi": "Hệ thống Báo cháy tự động (Đầu báo nhiệt/khói) & Đèn EXIT thoát nạn",
        "group": "safety",
        "core": False,
        "viewer_category": "elec",
        "color_hex": "#E11D48",
        "codes_vn": ["QCVN 06:2022/BXD SĐ 1:2023", "TCVN 3890:2023"],
        "description": "Tủ báo cháy FACP, đầu báo nhiệt gia tăng cho bếp, đầu báo khói phòng/sảnh, chuông nút nhấn, đèn EXIT/sự cố 120p & bình chữa cháy.",
        "module": fire_alarm_exit,
    },
    "lightning_earthing": {
        "id": "lightning_earthing",
        "name_vi": "Hệ thống Chống sét trực tiếp & Bãi cọc Tiếp địa an toàn (R ≤ 4Ω)",
        "group": "safety",
        "core": False,
        "viewer_category": "elec",
        "color_hex": "#EAB308",
        "codes_vn": ["TCVN 9385:2012", "TCVN 9206:2012"],
        "description": "Kim thu sét mái (ESE), cáp thoát sét đồng M50 dọc thân nhà và bãi 6 cọc tiếp địa GEM kèm hộp kiểm tra điện trở.",
        "module": lightning_earthing,
    },
    "hvac_exhaust": {
        "id": "hvac_exhaust",
        "name_vi": "Hệ thống Chụp hút mùi bếp Inox, Ống gió lên mái & Quạt cấp gió tươi",
        "group": "hvac",
        "core": False,
        "viewer_category": "plumb",
        "color_hex": "#06B6D4",
        "codes_vn": ["TCVN 5687:2024"],
        "description": "Chụp hút mùi bếp Inox 304 có phin lọc mỡ, ống gió đứng thoát mái Ø300, quạt ly tâm mái và trục cấp gió tươi.",
        "module": hvac_exhaust,
    },
    "grease_trap_booster": {
        "id": "grease_trap_booster",
        "name_vi": "Bẫy tách mỡ 3 ngăn khu bếp & Bơm tăng áp biến tần lắp mái",
        "group": "plumbing",
        "core": False,
        "viewer_category": "plumb",
        "color_hex": "#0EA5E9",
        "codes_vn": ["QCVN 14:2008/BTNMT", "TCVN 4513:1988"],
        "description": "Bẫy mỡ Inox 304 ngăn tắc nghẽn dầu mỡ đường ống bếp và bơm tăng áp biến tần + phao điện tự động ổn định áp lực tầng trên.",
        "module": grease_trap_booster,
    },
    "elv_network_cctv": {
        "id": "elv_network_cctv",
        "name_vi": "Hệ thống Điện nhẹ ELV (Tủ Rack, Wi-Fi 6 từng tầng, Camera PoE & Loa BGM)",
        "group": "elv",
        "core": False,
        "viewer_category": "elec",
        "color_hex": "#8B5CF6",
        "codes_vn": ["TCVN 7189:2009", "TIA-568"],
        "description": "Tủ Rack 6U-9U + Switch PoE, Wi-Fi 6 ốp trần mỗi tầng, Camera IP PoE 4MP an ninh, loa âm trần BGM/PA và cáp đồng Cat6.",
        "module": elv_network_cctv,
    },
    "backup_ats_ups": {
        "id": "backup_ats_ups",
        "name_vi": "Hệ thống Nguồn dự phòng ATS / UPS Online cho tải ưu tiên",
        "group": "electrical",
        "core": False,
        "viewer_category": "elec",
        "color_hex": "#F97316",
        "codes_vn": ["TCVN 9206:2012", "IEC 60364-7-710"],
        "description": "Tủ chuyển nguồn tự động ATS & UPS Online duy trì điện liên tục cho PCCC, POS/Server, Camera, thiết bị y tế và chiếu sáng khẩn.",
        "module": backup_ats_ups,
    },
    "universal_elderly_access": {
        "id": "universal_elderly_access",
        "name_vi": "Hệ thống Tiếp cận Không Rào Cản & An toàn Người Cao Tuổi (Thanh vịn WC, Chuông SOS & Đèn dẫn hướng đêm)",
        "group": "accessibility",
        "core": False,
        "viewer_category": "elec",
        "color_hex": "#10B981",
        "codes_vn": ["QCVN 10:2014/BXD", "TCVN 9206:2012"],
        "description": "Thanh vịn Inox 304 chữ L + ghế tắm gập trong mọi WC, chuông dây giật khẩn cấp SOS IP65 đầu giường & WC, và đèn LED cảm biến chân tường ban đêm.",
        "module": universal_elderly_access,
    },
}


def get_subsystem_meta(subsystem_id: str) -> dict | None:
    return SUBSYSTEM_CATALOG.get(str(subsystem_id or "").strip().lower())


def enabled_subsystem_ids(spec: dict) -> set[str]:
    """Return the set of active subsystem IDs configured on `spec` (always including core electrical/plumbing unless disabled)."""
    out = set()
    if spec.get("auto_elec", True) is not False:
        out.add("power_lighting_core")
    if spec.get("auto_mep", True) is not False:
        out.add("plumbing_drain_core")
    for entry in spec.get("subsystems") or []:
        if isinstance(entry, str):
            sid = entry.strip().lower()
            if sid in SUBSYSTEM_CATALOG:
                out.add(sid)
        elif isinstance(entry, dict):
            sid = str(entry.get("id") or "").strip().lower()
            if sid in SUBSYSTEM_CATALOG:
                if entry.get("enabled", True):
                    out.add(sid)
                else:
                    out.discard(sid)
    return out


def _subsystem_params_map(spec: dict) -> dict[str, dict]:
    pmap: dict[str, dict] = {}
    for entry in spec.get("subsystems") or []:
        if isinstance(entry, dict):
            sid = str(entry.get("id") or "").strip().lower()
            if sid:
                pmap[sid] = dict(entry.get("params") or {})
    return pmap


def synthesize_all_subsystems(spec: dict) -> dict:
    """Synthesize all enabled modular subsystems onto `spec['subsystem_devices']`, `spec['subsystem_runs']`, `spec['subsystem_summary']`."""
    if spec.get("auto_subsystems") is False:
        return spec

    active = enabled_subsystem_ids(spec)
    pmap = _subsystem_params_map(spec)
    all_devs = []
    all_runs = []
    summaries = {}

    for sid, meta in SUBSYSTEM_CATALOG.items():
        if meta.get("core") or sid not in active:
            continue
        mod = meta.get("module")
        if mod is None:
            continue
        res = mod.synthesize(spec, pmap.get(sid, {}))
        all_devs.extend(res.get("devices") or [])
        all_runs.extend(res.get("runs") or [])
        summaries[sid] = res.get("summary") or {}

    spec["subsystem_devices"] = all_devs
    spec["subsystem_runs"] = all_runs
    spec["subsystem_summary"] = summaries
    return spec


def estimate_subsystem_delta_vnd(spec: dict, subsystem_id: str, pricebook_path: str = None) -> int:
    """Deterministically estimate the exact incremental VND cost of enabling `subsystem_id` on `spec` (using `base_norms_vn.json`)."""
    meta = get_subsystem_meta(subsystem_id)
    if not meta or meta.get("core") or not meta.get("module"):
        return 0
    res = meta["module"].synthesize(spec, {})
    norms = load_norms_and_prices(pricebook_path)
    wr = norms.get("work_rates_vnd") or {}
    total = Decimal("0")
    for dv in res.get("devices") or []:
        p = (wr.get(dv["work_code"]) or {}).get("price_vnd")
        if p is not None:
            total += Decimal(str(p))
    for rn in res.get("runs") or []:
        p = (wr.get(rn["work_code"]) or {}).get("price_vnd")
        if p is not None:
            L_m = Decimal(str(rn.get("length_mm", 0))) / Decimal("1000")
            total += L_m * Decimal(str(p))
    return int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def verify_domain_gates(spec: dict, company_dir: str = None) -> list[dict]:
    """Run domain-specific verification gates (`D1..D4`) for enabled subsystems & typology safety compliance.
    Only emits gates when `spec` declares `subsystems` or `typology_id` (100% backward compatible with legacy specs).
    """
    if not (spec.get("subsystems") or spec.get("typology_id") or spec.get("subsystem_devices")):
        return []

    active = enabled_subsystem_ids(spec)
    typ = resolve_typology(spec.get("typology_id") or spec.get("building_type") or "", spec.get("name", ""), company_dir)
    sdevs = spec.get("subsystem_devices") or []
    sruns = spec.get("subsystem_runs") or []
    gates = []

    # D1: Fire Alarm & Egress Lighting Gate (when enabled)
    if "fire_alarm_exit" in active:
        d1_err = []
        has_facp = any(d["kind"] == "FACP_PANEL" for d in sdevs)
        exits = [d for d in sdevs if d["kind"] in ("EXIT_LIGHT", "EMERG_LIGHT")]
        kitchens = [sp for sp in (spec.get("spaces") or []) if sp.get("kind") == "kitchen_dining" or "bếp" in str(sp.get("name", "")).lower()]
        heat_dets = [d for d in sdevs if d["kind"] == "HEAT_DETECTOR"]
        if not has_facp:
            d1_err.append("Thiếu tủ trung tâm báo cháy FACP.")
        if not exits:
            d1_err.append("Thiếu đèn chỉ dẫn EXIT / chiếu sáng sự cố dọc lối thoát nạn.")
        if kitchens and not heat_dets:
            d1_err.append("Khu bếp bắt buộc bố trí đầu báo nhiệt gia tăng (không dùng đầu báo khói gây báo giả).")
        gates.append({
            "gate": "D1_fire_safety_egress",
            "title": "Hệ thống Báo cháy tự động & Chiếu sáng thoát nạn (TCVN 3890:2023 / QCVN 06)",
            "ok": len(d1_err) == 0,
            "issues": d1_err,
            "summary": (
                f"FACP + {len(heat_dets)} đầu báo nhiệt bếp + {sum(1 for d in sdevs if d['kind']=='SMOKE_DETECTOR')} đầu báo khói + {len(exits)} đèn EXIT/sự cố."
                if not d1_err else "; ".join(d1_err)
            ),
        })

    # D2: Lightning & Earthing Protection Gate (when enabled)
    if "lightning_earthing" in active:
        d2_err = []
        has_rod = any(d["kind"] == "LIGHTNING_ROD" for d in sdevs)
        has_pit = any(d["kind"] == "EARTHING_PIT" for d in sdevs)
        down_m = sum(r["length_mm"] for r in sruns if r.get("system") == "LIGHTNING") / 1000.0
        if not has_rod:
            d2_err.append("Thiếu kim thu sét trên mái.")
        if not has_pit:
            d2_err.append("Thiếu bãi cọc tiếp địa & hộp kiểm tra điện trở R <= 4 Ohm.")
        if down_m < 3.0:
            d2_err.append("Chưa có tuyến dây thoát sét liên tục từ mái xuống bãi tiếp địa.")
        gates.append({
            "gate": "D2_lightning_and_earthing",
            "title": "Chống sét trực tiếp & Tiếp địa an toàn R ≤ 4Ω (TCVN 9385:2012)",
            "ok": len(d2_err) == 0,
            "issues": d2_err,
            "summary": f"Kim thu sét mái + {down_m:.1f}m cáp thoát sét M50 + bãi cọc tiếp địa R≤4Ω." if not d2_err else "; ".join(d2_err),
        })

    # D3: Kitchen Exhaust / Fresh Air Ventilation Gate (when enabled)
    if "hvac_exhaust" in active:
        d3_err = []
        duct_m = sum(r["length_mm"] for r in sruns if r.get("system") == "HVAC_DUCT") / 1000.0
        fans = [d for d in sdevs if "FAN" in d["kind"]]
        if not fans or duct_m < 1.0:
            d3_err.append("Hệ thống hút mùi / cấp gió tươi thiếu quạt mái hoặc tuyến ống gió đứng.")
        gates.append({
            "gate": "D3_hvac_ventilation",
            "title": "Thông gió, Hút mùi bếp lên mái & Cấp gió tươi (TCVN 5687:2024)",
            "ok": len(d3_err) == 0,
            "issues": d3_err,
            "summary": f"{len(fans)} quạt mái + {duct_m:.1f}m ống gió đứng hút mùi/gió tươi ({typ.get('name_vi', '')})." if not d3_err else "; ".join(d3_err),
        })

    # D4: Grease Trap & Booster Pump Gate (when enabled)
    if "grease_trap_booster" in active:
        d4_err = []
        has_booster = any(d["kind"] == "BOOSTER_PUMP" for d in sdevs)
        has_gt = any(d["kind"] == "GREASE_TRAP" for d in sdevs)
        if not has_booster:
            d4_err.append("Thiếu bơm tăng áp biến tần & phao điện tự động mái.")
        if typ["id"] == "fnb_shophouse" and not has_gt:
            d4_err.append("Công trình F&B bắt buộc có bẫy tách mỡ 3 ngăn khu bếp.")
        gates.append({
            "gate": "D4_plumbing_grease_pressure",
            "title": "Bẫy tách mỡ khu bếp & Ổn định áp lực cấp nước (TCVN 4513 / QCVN 14)",
            "ok": len(d4_err) == 0,
            "issues": d4_err,
            "summary": (
                ("Bẫy tách mỡ 3 ngăn Inox + " if has_gt else "") + "Bơm tăng áp biến tần mái & phao điện tự động."
                if not d4_err else "; ".join(d4_err)
            ),
        })

    # D5: Universal Elderly Accessibility & Assisted Safety Gate (`QCVN 10:2014/BXD`, when enabled)
    if "universal_elderly_access" in active:
        d5_err = []
        grabs = [d for d in sdevs if d["kind"] == "WC_GRAB_BAR_SET"]
        sos_btns = [d for d in sdevs if "SOS_" in d["kind"]]
        night_leds = [d for d in sdevs if d["kind"] == "NIGHT_GUIDE_LED"]
        wcs = [sp for sp in (spec.get("spaces") or []) if sp.get("kind") == "wc"]
        f1_bedrooms = [sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == "F1" and sp.get("kind") == "bedroom"]
        if wcs and len(grabs) < len(wcs):
            d5_err.append("Mọi phòng WC phải trang bị thanh vịn Inox 304 chống trượt & ghế tắm gập.")
        if not sos_btns:
            d5_err.append("Thiếu nút nhấn / dây giật khẩn cấp SOS tại đầu giường và phòng tắm.")
        if typ["id"] == "villa" and not f1_bedrooms:
            d5_err.append("Biệt thự cho người cao tuổi bắt buộc có ít nhất 01 Phòng ngủ Master ở Tầng 1 (không phải leo cầu thang).")
        gates.append({
            "gate": "D5_elderly_accessibility",
            "title": "Tiếp cận không rào cản & An toàn người cao tuổi (QCVN 10:2014/BXD)",
            "ok": len(d5_err) == 0,
            "issues": d5_err,
            "summary": (
                f"{len(f1_bedrooms)} phòng ngủ T1 không leo thang + {len(grabs)} bộ thanh vịn/ghế tắm WC + {len(sos_btns)} nút SOS + {len(night_leds)} đèn cảm biến đêm."
                if not d5_err else "; ".join(d5_err)
            ),
        })

    return gates
