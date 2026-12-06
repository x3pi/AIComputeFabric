"""Pure-Python stdlib SVG Technical Preview & Blueprint Generator for Materials & Standard Parts.

Produces crisp, self-contained 320x200 CAD blueprint SVGs (`xmlns="http://www.w3.org/2000/svg"`)
with 16px CAD grid, color-shaded gradients derived from `item["color_hex"]`, blue dimension
callouts, and dedicated technical vector drawings per standard-part family.
"""
from __future__ import annotations

import math
import re
from xml.sax.saxutils import escape as _xml_esc

PREVIEW_TYPES = (
    "shcs_bolt",
    "hex_bolt",
    "csunk_screw",
    "hex_nut",
    "washer",
    "dowel_pin",
    "heat_insert",
    "t_nut",
    "anchor_bolt",
    "bearing",
    "bushing",
    "linear_rail",
    "linear_shaft",
    "stepper_motor",
    "gear_pulley",
    "coupling",
    "spring",
    "structural_hollow",
    "structural_beam",
    "tslot_extrusion",
    "corner_bracket",
    "pneumatic_cyl",
    "fitting_coupling",
    "oring_seal",
    "wire_rope",
    "din_rail",
    "sensor_cyl",
    "limit_switch",
    "cooling_fan",
    "electrical_conn",
    "pcb_board",
    "enclosure_hw",
    "material_swatch",
)


def _esc(text) -> str:
    return _xml_esc(str(text or ""), {'"': "&quot;", "'": "&apos;"})


def _hex_rgb(color_hex: str, default=(110, 124, 138)):
    c = str(color_hex or "").strip()
    if re.match(r"^#[0-9a-fA-F]{6}$", c):
        return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    return default


def _shade(rgb, factor: float) -> str:
    r, g, b = (max(0, min(255, int(round(v * factor)))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _tint(rgb, mix_white: float) -> str:
    r, g, b = (max(0, min(255, int(round(v + (255 - v) * mix_white)))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def infer_preview_type(item: dict) -> str:
    """Resolve the technical drawing type for a material or standard part."""
    explicit = str((item or {}).get("preview_type") or "").strip().lower()
    if explicit in PREVIEW_TYPES:
        return explicit

    if (item or {}).get("kind") != "standard_part":
        return "material_swatch"

    hay = " ".join([
        str(item.get("id") or ""),
        str(item.get("name") or ""),
        str(item.get("standard") or ""),
        str(item.get("category") or ""),
        " ".join(item.get("equivalents") or ()),
    ]).lower()

    rules = (
        ("shcs_bolt", ("4762", "din 912", "shcs", "chìm đầu trụ", "socket head")),
        ("csunk_screw", ("10642", "din 7991", "countersunk", "đầu côn", "lục giác chìm côn")),
        ("hex_bolt", ("4017", "4014", "din 933", "din 931", "hex bolt", "lục giác ngoài")),
        ("heat_insert", ("heat-set", "heat insert", "knurl", "cấy nhiệt", "ốc cấy")),
        ("t_nut", ("t-nut", "t nut", "hammer nut", "đai ốc rãnh", "con trượt rãnh")),
        ("hex_nut", ("4032", "din 934", "din 985", "nyloc", "hex nut", "đai ốc")),
        ("washer", ("7089", "din 125", "din 127", "long đen", "vòng đệm", "washer")),
        ("dowel_pin", ("2338", "din 7", "din 471", "dowel", "circlip", "chốt định vị", "phanh hãm")),
        ("anchor_bolt", ("hilti", "has-u", "anchor", "neo bê tông", "eta-20")),
        ("bearing", ("bearing", "608", "620", "ucp", "pillow", "vòng bi", "gối đỡ", "bạc đạn")),
        ("bushing", ("bushing", "1494", "3547", "cusn8", "mbz-b09", "bạc lót", "bạc đồng")),
        ("linear_rail", ("mgn", "hgr", "hiwin", "linear rail", "ray trượt", "con trượt")),
        ("linear_shaft", ("sfu", "ballscrew", "leadscrew", "tr8", "lm8uu", "lmuu", "vít me", "trục trượt")),
        ("stepper_motor", ("nema", "stepper", "servo", "động cơ bước")),
        ("gear_pulley", ("gt2", "pulley", "spur gear", "puly", "bánh răng")),
        ("coupling", ("jaw", "plum", "coupler", "khớp nối mềm", "khớp nối trục")),
        ("spring", ("spring", "2095", "lò xo")),
        ("tslot_extrusion", ("t-slot", "2020", "3030", "4040", "nhôm định hình", "extrusion")),
        ("corner_bracket", ("corner bracket", "gusset", "ke góc")),
        ("structural_hollow", ("shs", "rhs", "10219", "thép hộp")),
        ("structural_beam", ("h-beam", "10034", "10056", "ipe", "hea", "angle", "chữ h", "thép góc")),
        ("pneumatic_cyl", ("15552", "sda", "pneumatic cyl", "xi-lanh", "xilanh")),
        ("fitting_coupling", ("esafe", "4414", "dry-break", "push-in", "fitting", "cút nối", "khớp nối nhanh")),
        ("oring_seal", ("3601", "o-ring", "oring", "oil seal", "phớt", "gioăng")),
        ("wire_rope", ("12385", "wire rope", "iwrc", "cáp thép")),
        ("din_rail", ("ts35", "din rail", "din-rail", "ray din")),
        ("sensor_cyl", ("sensor", "inductive", "tiệm cận", "m12")),
        ("limit_switch", ("limit switch", "microswitch", "công tắc hành trình")),
        ("cooling_fan", ("fan", "quạt")),
        ("electrical_conn", ("gst18", "61535", "gx16", "psu", "meanwell", "nguồn", "giắc", "đầu nối điện")),
        ("pcb_board", ("rpi", "raspberry", "esp32", "arduino", "pcb", "bo mạch")),
        ("enclosure_hw", ("hinge", "leveling", "caster", "handle", "bản lề", "chân tăng", "bánh xe", "tay nắm")),
    )
    for ptype, keys in rules:
        if any(k in hay for k in keys):
            return ptype
    return "material_swatch"


def _dim_h(x1, x2, y, label, ext_from=None):
    parts = []
    if ext_from is not None:
        parts.append(f'<line x1="{x1}" y1="{ext_from}" x2="{x1}" y2="{y + (4 if y > ext_from else -4)}" stroke="#93c5fd" stroke-width="0.9"/>')
        parts.append(f'<line x1="{x2}" y1="{ext_from}" x2="{x2}" y2="{y + (4 if y > ext_from else -4)}" stroke="#93c5fd" stroke-width="0.9"/>')
    parts.append(
        f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="#2563eb" stroke-width="1.1" '
        f'marker-start="url(#arrS)" marker-end="url(#arrE)"/>'
    )
    if label:
        mx = (x1 + x2) * 0.5
        ty = y - 4
        parts.append(f'<text x="{mx:.1f}" y="{ty:.1f}" fill="#1d4ed8" font-size="9.5" font-weight="600" text-anchor="middle" font-family="ui-monospace,Consolas,monospace">{_esc(label)}</text>')
    return "".join(parts)


def _dim_v(x, y1, y2, label, ext_from=None, side=1):
    parts = []
    if ext_from is not None:
        parts.append(f'<line x1="{ext_from}" y1="{y1}" x2="{x + 4 * side}" y2="{y1}" stroke="#93c5fd" stroke-width="0.9"/>')
        parts.append(f'<line x1="{ext_from}" y1="{y2}" x2="{x + 4 * side}" y2="{y2}" stroke="#93c5fd" stroke-width="0.9"/>')
    parts.append(
        f'<line x1="{x}" y1="{y1}" x2="{x}" y2="{y2}" stroke="#2563eb" stroke-width="1.1" '
        f'marker-start="url(#arrS)" marker-end="url(#arrE)"/>'
    )
    if label:
        my = (y1 + y2) * 0.5 + 3.5
        tx = x + (6 if side >= 0 else -6)
        anc = "start" if side >= 0 else "end"
        parts.append(f'<text x="{tx:.1f}" y="{my:.1f}" fill="#1d4ed8" font-size="9.5" font-weight="600" text-anchor="{anc}" font-family="ui-monospace,Consolas,monospace">{_esc(label)}</text>')
    return "".join(parts)


def _draw_shcs_bolt():
    # Centerline y=104; Head x=68..100, Shank x=100..226
    s = ['<line x1="52" y1="104" x2="246" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="68" y="68" width="32" height="72" rx="3" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<line x1="68" y1="74" x2="100" y2="74" stroke="#475569" stroke-width="0.9"/>')
    s.append('<line x1="68" y1="134" x2="100" y2="134" stroke="#475569" stroke-width="0.9"/>')
    s.append('<rect x="100" y="88" width="124" height="32" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for tx in range(148, 222, 6):
        s.append(f'<line x1="{tx}" y1="88" x2="{tx + 3}" y2="120" stroke="#64748b" stroke-width="0.9"/>')
    s.append('<line x1="146" y1="92" x2="224" y2="92" stroke="#475569" stroke-width="0.9" stroke-dasharray="3,2"/>')
    s.append('<line x1="146" y1="116" x2="224" y2="116" stroke="#475569" stroke-width="0.9" stroke-dasharray="3,2"/>')
    # Top view socket circle on right
    s.append('<circle cx="268" cy="104" r="24" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    pts = " ".join(f"{268 + 12 * math.cos(a):.1f},{104 + 12 * math.sin(a):.1f}" for a in [i * math.pi / 3 for i in range(6)])
    s.append(f'<polygon points="{pts}" fill="#334155" stroke="#1e293b" stroke-width="1.4"/>')
    s.append(_dim_v(50, 68, 140, "dk", 68, -1))
    s.append(_dim_h(100, 224, 152, "L", 120))
    s.append(_dim_h(68, 100, 56, "k", 68))
    return "".join(s)


def _draw_hex_bolt():
    s = ['<line x1="50" y1="104" x2="236" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="72" y="70" width="28" height="68" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<line x1="72" y1="86" x2="100" y2="86" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<line x1="72" y1="122" x2="100" y2="122" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<rect x="100" y="89" width="122" height="30" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for tx in range(112, 218, 6):
        s.append(f'<line x1="{tx}" y1="89" x2="{tx + 3}" y2="119" stroke="#64748b" stroke-width="0.9"/>')
    pts = " ".join(f"{268 + 25 * math.cos(a):.1f},{104 + 25 * math.sin(a):.1f}" for a in [i * math.pi / 3 + math.pi / 6 for i in range(6)])
    s.append(f'<polygon points="{pts}" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<circle cx="268" cy="104" r="20" fill="none" stroke="#475569" stroke-width="1"/>')
    s.append(_dim_v(298, 79, 129, "s", 268, 1))
    s.append(_dim_h(100, 222, 152, "L (Full Thread)", 119))
    return "".join(s)


def _draw_csunk_screw():
    s = ['<line x1="52" y1="104" x2="244" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<polygon points="74,64 74,144 102,120 102,88" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="102" y="88" width="118" height="32" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for tx in range(112, 216, 6):
        s.append(f'<line x1="{tx}" y1="88" x2="{tx + 3}" y2="120" stroke="#64748b" stroke-width="0.9"/>')
    s.append('<circle cx="268" cy="104" r="24" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    pts = " ".join(f"{268 + 10 * math.cos(a):.1f},{104 + 10 * math.sin(a):.1f}" for a in [i * math.pi / 3 for i in range(6)])
    s.append(f'<polygon points="{pts}" fill="#334155" stroke="#1e293b" stroke-width="1.3"/>')
    s.append('<text x="92" y="57" fill="#1d4ed8" font-size="9.5" font-weight="600" text-anchor="middle" font-family="ui-monospace,Consolas,monospace">90°</text>')
    s.append(_dim_h(74, 220, 156, "L", 144))
    return "".join(s)


def _draw_hex_nut(item):
    is_nyloc = "nyloc" in str(item.get("id", "")).lower() or "985" in str(item.get("standard", ""))
    pts = " ".join(f"{108 + 38 * math.cos(a):.1f},{104 + 38 * math.sin(a):.1f}" for a in [i * math.pi / 3 + math.pi / 6 for i in range(6)])
    s = [f'<polygon points="{pts}" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<circle cx="108" cy="104" r="29" fill="none" stroke="#475569" stroke-width="1"/>')
    s.append('<circle cx="108" cy="104" r="18" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<circle cx="108" cy="104" r="21" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="14,4"/>')
    # Side elevation
    s.append('<rect x="188" y="68" width="38" height="72" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    if is_nyloc:
        s.append('<rect x="226" y="76" width="12" height="56" rx="5" fill="#2563eb" fill-opacity="0.35" stroke="#1d4ed8" stroke-width="1.5"/>')
    s.append('<line x1="188" y1="86" x2="226" y2="86" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<line x1="188" y1="122" x2="226" y2="122" stroke="#1e293b" stroke-width="1.2"/>')
    s.append(_dim_v(54, 71, 137, "s", 108, -1))
    s.append(_dim_h(188, 238 if is_nyloc else 226, 155, "m" + ("+nylon" if is_nyloc else ""), 140))
    return "".join(s)


def _draw_washer(item):
    is_split = "127" in str(item.get("standard", "")) or "vênh" in str(item.get("name", "")).lower()
    s = []
    if is_split:
        s.append('<circle cx="116" cy="104" r="40" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<circle cx="116" cy="104" r="21" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<line x1="126" y1="85" x2="146" y2="75" stroke="#f8fafc" stroke-width="4.5"/>')
        s.append('<line x1="124" y1="84" x2="145" y2="73" stroke="#1e293b" stroke-width="1.6"/>')
        s.append('<polygon points="205,64 218,64 226,144 213,144" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    else:
        s.append('<circle cx="116" cy="104" r="42" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<circle cx="116" cy="104" r="20" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<rect x="206" y="62" width="14" height="84" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append(_dim_v(58, 62, 146, "OD", 116, -1))
    s.append(_dim_h(206, 222, 160, "h", 146))
    return "".join(s)


def _draw_dowel_pin(item):
    is_clip = "471" in str(item.get("standard", "")) or "circlip" in str(item.get("id", ""))
    if is_clip:
        s = [
            '<path d="M138,60 A46,46 0 1,0 182,60 L176,72 A33,33 0 1,1 144,72 Z" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
            '<circle cx="136" cy="68" r="4.5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.5"/>',
            '<circle cx="184" cy="68" r="4.5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.5"/>',
            _dim_v(84, 58, 150, "d_shaft", 160, -1),
        ]
        return "".join(s)
    s = ['<line x1="60" y1="104" x2="260" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<polygon points="82,84 90,78 230,78 238,84 238,124 230,130 90,130 82,124" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<line x1="90" y1="78" x2="90" y2="130" stroke="#475569" stroke-width="1"/>')
    s.append('<line x1="230" y1="78" x2="230" y2="130" stroke="#475569" stroke-width="1"/>')
    s.append(_dim_v(58, 78, 130, "d (m6)", 90, -1))
    s.append(_dim_h(82, 238, 148, "L", 130))
    return "".join(s)


def _draw_heat_insert():
    s = ['<rect x="108" y="64" width="104" height="58" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<rect x="114" y="122" width="92" height="22" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for kx in range(114, 208, 9):
        s.append(f'<line x1="{kx}" y1="66" x2="{kx + 6}" y2="90" stroke="#78350f" stroke-width="1.2"/>')
        s.append(f'<line x1="{kx + 6}" y1="66" x2="{kx}" y2="90" stroke="#78350f" stroke-width="1.2"/>')
        s.append(f'<line x1="{kx}" y1="96" x2="{kx + 6}" y2="120" stroke="#78350f" stroke-width="1.2"/>')
    s.append('<line x1="138" y1="64" x2="138" y2="144" stroke="#1e293b" stroke-width="1.3" stroke-dasharray="4,2"/>')
    s.append('<line x1="182" y1="64" x2="182" y2="144" stroke="#1e293b" stroke-width="1.3" stroke-dasharray="4,2"/>')
    s.append(_dim_v(84, 64, 144, "L", 114, -1))
    s.append(_dim_h(108, 212, 48, "OD_knurl", 64))
    return "".join(s)


def _draw_t_nut():
    s = ['<polygon points="74,90 246,90 246,112 204,112 204,136 116,136 116,112 74,112" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<rect x="142" y="90" width="36" height="46" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4" stroke-dasharray="3,2"/>')
    s.append(_dim_h(74, 246, 72, "W (Slot 6/8/10)", 90))
    s.append(_dim_v(262, 90, 136, "H", 246, 1))
    return "".join(s)


def _draw_anchor_bolt():
    s = ['<rect x="64" y="106" width="192" height="62" fill="#e2e8f0" stroke="#475569" stroke-width="1.5"/>']
    for hx in range(70, 250, 14):
        s.append(f'<line x1="{hx}" y1="108" x2="{hx - 10}" y2="166" stroke="#94a3b8" stroke-width="0.9"/>')
    s.append('<rect x="150" y="50" width="20" height="106" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="138" y="88" width="44" height="14" rx="1" fill="#475569" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<rect x="143" y="66" width="34" height="14" rx="1" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<rect x="146" y="106" width="28" height="52" fill="#ef4444" fill-opacity="0.28" stroke="#b91c1c" stroke-width="1.2" stroke-dasharray="3,2"/>')
    s.append(_dim_v(270, 106, 158, "h_ef", 256, 1))
    return "".join(s)


def _draw_bearing(item):
    hay = str(item.get("id", "")).lower()
    if "ucp" in hay or "pillow" in hay:
        s = ['<path d="M58,144 L58,128 L94,128 C96,86 122,56 160,56 C198,56 224,86 226,128 L262,128 L262,144 Z" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
        s.append('<circle cx="160" cy="100" r="30" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.6"/>')
        s.append('<circle cx="160" cy="100" r="18" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<rect x="70" y="128" width="12" height="16" fill="#f8fafc" stroke="#1e293b" stroke-width="1.2"/>')
        s.append('<rect x="238" y="128" width="12" height="16" fill="#f8fafc" stroke="#1e293b" stroke-width="1.2"/>')
        s.append(_dim_h(76, 244, 162, "J (Bolt Pitch)", 144))
        return "".join(s)

    s = [
        '<circle cx="114" cy="104" r="48" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
        '<circle cx="114" cy="104" r="36" fill="#e2e8f0" stroke="#1e293b" stroke-width="1.2"/>',
        '<circle cx="114" cy="104" r="24" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.4"/>',
        '<circle cx="114" cy="104" r="15" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>',
    ]
    for i in range(8):
        a = i * math.pi / 4
        bx, by = 114 + 30 * math.cos(a), 104 + 30 * math.sin(a)
        s.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="5.5" fill="#ffffff" stroke="#1e293b" stroke-width="1.2"/>')
    # Cross section on right
    s.append('<rect x="212" y="56" width="36" height="22" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<rect x="212" y="130" width="36" height="22" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<rect x="212" y="84" width="36" height="14" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<rect x="212" y="110" width="36" height="14" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<circle cx="230" cy="80" r="6" fill="#ffffff" stroke="#1e293b" stroke-width="1.3"/>')
    s.append('<circle cx="230" cy="128" r="6" fill="#ffffff" stroke="#1e293b" stroke-width="1.3"/>')
    s.append(_dim_v(50, 56, 152, "OD", 114, -1))
    s.append(_dim_h(212, 248, 44, "B", 56))
    return "".join(s)


def _draw_bushing():
    s = [
        '<circle cx="108" cy="104" r="40" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
        '<circle cx="108" cy="104" r="28" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>',
        '<rect x="184" y="64" width="76" height="80" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
    ]
    for dx in range(198, 250, 14):
        for dy in (80, 104, 128):
            s.append(f'<circle cx="{dx}" cy="{dy}" r="2.2" fill="#78350f"/>')
    s.append(_dim_h(184, 260, 160, "L (Width)", 144))
    s.append(_dim_v(52, 64, 144, "OD", 108, -1))
    return "".join(s)


def _draw_linear_rail():
    # Rail + carriage cross-section
    s = ['<path d="M126,146 L194,146 L194,128 L184,122 L184,108 L194,102 L194,94 L126,94 L126,102 L136,108 L136,122 L126,128 Z" fill="#94a3b8" stroke="#1e293b" stroke-width="1.7"/>']
    s.append('<path d="M88,120 L88,62 L232,62 L232,120 L204,120 L204,90 L116,90 L116,120 Z" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for hx in (102, 218):
        s.append(f'<circle cx="{hx}" cy="76" r="4.5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>')
    s.append(_dim_h(88, 232, 46, "W (Block)", 62))
    s.append(_dim_v(252, 62, 146, "H", 232, 1))
    return "".join(s)


def _draw_linear_shaft(item):
    hay = str(item.get("id", "")).lower()
    is_screw = "sfu" in hay or "tr8" in hay or "screw" in hay
    s = ['<line x1="56" y1="104" x2="264" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="66" y="92" width="188" height="24" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.6"/>')
    if is_screw:
        for sx in range(72, 250, 7):
            s.append(f'<line x1="{sx}" y1="92" x2="{sx + 4}" y2="116" stroke="#475569" stroke-width="1.1"/>')
        s.append('<rect x="132" y="64" width="16" height="80" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<rect x="148" y="76" width="46" height="56" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
        s.append(_dim_v(208, 64, 144, "D_flange", 148, 1))
    else:
        s.append('<rect x="122" y="74" width="76" height="60" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
        s.append('<line x1="132" y1="74" x2="132" y2="134" stroke="#475569" stroke-width="1.1"/>')
        s.append('<line x1="188" y1="74" x2="188" y2="134" stroke="#475569" stroke-width="1.1"/>')
        s.append(_dim_h(122, 198, 152, "L_lm", 134))
    return "".join(s)


def _draw_stepper_motor():
    # Front faceplate on left + side motor profile on right
    s = ['<rect x="58" y="58" width="88" height="88" rx="7" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    for cx, cy in ((70, 70), (134, 70), (70, 134), (134, 134)):
        s.append(f'<circle cx="{cx}" cy="{cy}" r="4.2" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<circle cx="102" cy="102" r="24" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<circle cx="102" cy="102" r="7" fill="#334155" stroke="#1e293b" stroke-width="1.4"/>')
    # Side view
    s.append('<rect x="176" y="64" width="78" height="76" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="192" y="64" width="44" height="76" fill="#334155" fill-opacity="0.22" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<rect x="254" y="88" width="8" height="28" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.5"/>')
    s.append('<rect x="262" y="96" width="28" height="12" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.5"/>')
    s.append(_dim_v(42, 58, 146, "Frame", 58, -1))
    s.append(_dim_h(176, 254, 156, "L_body", 140))
    return "".join(s)


def _draw_gear_pulley(item):
    n_teeth = 20 if "gt2" in str(item.get("id", "")).lower() else 16
    cx, cy, r_out, r_in = 114, 104, 46, 39
    pts = []
    for i in range(n_teeth * 2):
        r = r_out if i % 2 == 0 else r_in
        a = i * math.pi / n_teeth
        pts.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    s = [f'<polygon points="{" ".join(pts)}" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.5"/>']
    s.append('<circle cx="114" cy="104" r="24" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<circle cx="114" cy="104" r="10" fill="#f8fafc" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<rect x="202" y="64" width="30" height="80" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="232" y="82" width="22" height="44" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append(_dim_v(48, 58, 150, "OD", 114, -1))
    s.append(_dim_h(202, 254, 160, "W", 144))
    return "".join(s)


def _draw_coupling():
    s = ['<line x1="56" y1="104" x2="264" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="86" y="70" width="52" height="68" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="138" y="74" width="24" height="60" rx="3" fill="#dc2626" fill-opacity="0.72" stroke="#1e293b" stroke-width="1.5"/>')
    s.append('<rect x="162" y="70" width="52" height="68" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append(_dim_h(86, 214, 156, "L", 138))
    s.append(_dim_v(68, 70, 138, "OD", 86, -1))
    return "".join(s)


def _draw_spring():
    s = ['<line x1="70" y1="68" x2="250" y2="68" stroke="#1e293b" stroke-width="2.2"/>']
    s.append('<line x1="70" y1="140" x2="250" y2="140" stroke="#1e293b" stroke-width="2.2"/>')
    xs = [76, 98, 120, 142, 164, 186, 208, 230]
    for x in xs:
        s.append(f'<line x1="{x}" y1="68" x2="{x + 14}" y2="140" stroke="#64748b" stroke-width="5.5" stroke-linecap="round"/>')
        s.append(f'<line x1="{x + 14}" y1="68" x2="{x + 22}" y2="140" stroke="#1e293b" stroke-width="2.2" stroke-linecap="round"/>')
    s.append(_dim_v(52, 68, 140, "OD", 76, -1))
    s.append(_dim_h(70, 250, 158, "L0 (Free Length)", 140))
    return "".join(s)


def _draw_structural_hollow(item):
    is_rect = "rhs" in str(item.get("id", "")).lower()
    w, h = (120, 74) if is_rect else (90, 90)
    x0, y0 = 160 - w * 0.5, 104 - h * 0.5
    t = 13
    s = [
        f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="10" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
        f'<rect x="{x0 + t}" y="{y0 + t}" width="{w - 2 * t}" height="{h - 2 * t}" rx="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.6"/>',
        _dim_h(x0, x0 + w, y0 - 14, "B", y0),
        _dim_v(x0 + w + 18, y0, y0 + h, "H", x0 + w, 1),
    ]
    return "".join(s)


def _draw_structural_beam(item):
    is_angle = "angle" in str(item.get("id", "")).lower() or "10056" in str(item.get("standard", ""))
    if is_angle:
        s = ['<polygon points="104,56 124,56 124,126 204,126 204,146 104,146" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
        s.append(_dim_v(84, 56, 146, "A", 104, -1))
        s.append(_dim_h(104, 204, 162, "B", 146))
        return "".join(s)
    s = ['<polygon points="112,56 208,56 208,72 168,72 168,132 208,132 208,148 112,148 112,132 152,132 152,72 112,72" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append(_dim_h(112, 208, 44, "b", 56))
    s.append(_dim_v(228, 56, 148, "h", 208, 1))
    return "".join(s)


def _draw_tslot_extrusion():
    s = ['<rect x="112" y="56" width="96" height="96" rx="7" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    # 4 T-slots + center bore
    for rot in (0, 90, 180, 270):
        s.append(
            f'<g transform="rotate({rot} 160 104)">'
            f'<rect x="150" y="56" width="20" height="13" fill="#f8fafc" stroke="#1e293b" stroke-width="1.3"/>'
            f'<rect x="142" y="67" width="36" height="12" fill="#f8fafc" stroke="#1e293b" stroke-width="1.3"/>'
            f'</g>'
        )
    s.append('<circle cx="160" cy="104" r="11" fill="#f8fafc" stroke="#1e293b" stroke-width="1.6"/>')
    s.append(_dim_h(112, 208, 44, "20 / 30 / 40", 56))
    return "".join(s)


def _draw_corner_bracket():
    s = ['<polygon points="104,56 124,56 204,136 204,152 104,152" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<polygon points="124,88 124,132 168,132" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<rect x="109" y="64" width="10" height="18" rx="4" fill="#f8fafc" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<rect x="176" y="138" width="18" height="9" rx="4" fill="#f8fafc" stroke="#1e293b" stroke-width="1.2"/>')
    s.append(_dim_v(84, 56, 152, "H", 104, -1))
    s.append(_dim_h(104, 204, 166, "L", 152))
    return "".join(s)


def _draw_pneumatic_cyl():
    s = ['<line x1="48" y1="104" x2="282" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="68" y="68" width="136" height="72" rx="3" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="86" y="76" width="100" height="56" fill="#f8fafc" stroke="#475569" stroke-width="1.2"/>')
    s.append('<rect x="116" y="76" width="18" height="56" fill="#334155" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<rect x="134" y="96" width="136" height="16" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.6"/>')
    # Air ports
    s.append('<rect x="76" y="58" width="14" height="10" fill="#2563eb" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<rect x="182" y="58" width="14" height="10" fill="#2563eb" stroke="#1e293b" stroke-width="1.2"/>')
    s.append(_dim_h(204, 270, 152, "Stroke", 112))
    s.append(_dim_v(50, 68, 140, "Bore", 68, -1))
    return "".join(s)


def _draw_fitting_coupling():
    s = ['<line x1="56" y1="104" x2="264" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="76" y="88" width="38" height="32" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.7"/>')
    s.append('<rect x="114" y="70" width="26" height="68" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="140" y="78" width="58" height="52" rx="3" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    s.append('<rect x="198" y="84" width="32" height="40" rx="2" fill="#2563eb" fill-opacity="0.72" stroke="#1e293b" stroke-width="1.6"/>')
    s.append(_dim_h(76, 230, 156, "Port / Tube OD", 138))
    return "".join(s)


def _draw_oring_seal():
    s = [
        '<circle cx="116" cy="104" r="44" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
        '<circle cx="116" cy="104" r="24" fill="#f8fafc" stroke="#1e293b" stroke-width="1.8"/>',
        '<circle cx="228" cy="104" r="14" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
        _dim_v(54, 60, 148, "ID / OD", 116, -1),
        _dim_h(214, 242, 136, "CS", 104),
    ]
    return "".join(s)


def _draw_wire_rope():
    s = ['<circle cx="160" cy="104" r="46" fill="none" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3,2"/>']
    s.append('<circle cx="160" cy="104" r="14" fill="#64748b" stroke="#1e293b" stroke-width="1.5"/>')
    for i in range(6):
        a = i * math.pi / 3
        sx, sy = 160 + 29 * math.cos(a), 104 + 29 * math.sin(a)
        s.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="14" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.5"/>')
        s.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.5" fill="#cbd5e1" stroke="#1e293b" stroke-width="1"/>')
    s.append(_dim_h(114, 206, 162, "Ø (6x36 IWRC)", 148))
    return "".join(s)


def _draw_din_rail():
    s = ['<polyline points="78,76 112,76 112,126 208,126 208,76 242,76" fill="none" stroke="#1e293b" stroke-width="6" stroke-linecap="square"/>']
    s.append('<polyline points="78,76 112,76 112,126 208,126 208,76 242,76" fill="none" stroke="#cbd5e1" stroke-width="2.5" stroke-linecap="square"/>')
    s.append(_dim_h(78, 242, 58, "35 mm", 76))
    s.append(_dim_v(258, 76, 126, "7.5/15 mm", 242, 1))
    return "".join(s)


def _draw_sensor_cyl():
    s = ['<line x1="56" y1="104" x2="264" y2="104" stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="6,3,1.5,3"/>']
    s.append('<rect x="74" y="88" width="16" height="32" rx="2" fill="#2563eb" stroke="#1e293b" stroke-width="1.6"/>')
    s.append('<rect x="90" y="88" width="112" height="32" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for tx in range(96, 198, 6):
        s.append(f'<line x1="{tx}" y1="88" x2="{tx + 2}" y2="120" stroke="#475569" stroke-width="0.9"/>')
    s.append('<rect x="134" y="76" width="10" height="56" fill="#64748b" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<rect x="202" y="92" width="24" height="24" fill="#f59e0b" fill-opacity="0.7" stroke="#1e293b" stroke-width="1.5"/>')
    s.append('<path d="M226,104 C244,104 248,128 268,128" fill="none" stroke="#1e293b" stroke-width="3.2"/>')
    s.append(_dim_h(74, 202, 146, "M12 / Sn=4mm", 120))
    return "".join(s)


def _draw_limit_switch():
    s = ['<rect x="98" y="84" width="118" height="56" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<circle cx="114" cy="100" r="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<circle cx="200" cy="126" r="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>')
    s.append('<line x1="112" y1="84" x2="196" y2="58" stroke="#475569" stroke-width="3"/>')
    s.append('<circle cx="200" cy="58" r="8" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.5"/>')
    for tx in (118, 156, 194):
        s.append(f'<rect x="{tx}" y="140" width="8" height="16" fill="#d97706" stroke="#1e293b" stroke-width="1.3"/>')
    s.append(_dim_h(98, 216, 168, "Mounting Pitch", 140))
    return "".join(s)


def _draw_cooling_fan():
    s = ['<rect x="108" y="54" width="104" height="104" rx="8" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<circle cx="160" cy="106" r="44" fill="#f8fafc" stroke="#1e293b" stroke-width="1.5"/>')
    for i in range(7):
        a = i * 2 * math.pi / 7
        s.append(f'<path d="M160,106 Q{160 + 26 * math.cos(a + 0.5):.1f},{106 + 26 * math.sin(a + 0.5):.1f} {160 + 40 * math.cos(a):.1f},{106 + 40 * math.sin(a):.1f}" fill="none" stroke="#334155" stroke-width="5.5" stroke-linecap="round"/>')
    s.append('<circle cx="160" cy="106" r="14" fill="#334155" stroke="#1e293b" stroke-width="1.5"/>')
    for hx, hy in ((118, 64), (202, 64), (118, 148), (202, 148)):
        s.append(f'<circle cx="{hx}" cy="{hy}" r="3.5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.3"/>')
    s.append(_dim_h(108, 212, 42, "40/60/80/120 mm", 54))
    return "".join(s)


def _draw_electrical_conn(item):
    hay = str(item.get("id", "")).lower()
    if "psu" in hay or "meanwell" in hay:
        s = ['<rect x="78" y="64" width="164" height="84" rx="3" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
        for hx in range(92, 186, 16):
            for hy in (78, 96, 114):
                s.append(f'<circle cx="{hx}" cy="{hy}" r="4" fill="#475569" fill-opacity="0.35" stroke="#64748b" stroke-width="0.8"/>')
        s.append('<rect x="218" y="72" width="20" height="68" fill="#1e293b" rx="2"/>')
        s.append(_dim_h(78, 242, 162, "L x W x H (PSU)", 148))
        return "".join(s)
    s = ['<rect x="88" y="80" width="90" height="48" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    s.append('<circle cx="236" cy="104" r="24" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>')
    for a in (0.4, 2.5, 4.5):
        s.append(f'<circle cx="{236 + 10 * math.cos(a):.1f}" cy="{104 + 10 * math.sin(a):.1f}" r="3" fill="#f59e0b" stroke="#1e293b" stroke-width="1.2"/>')
    return "".join(s)


def _draw_pcb_board():
    s = ['<rect x="86" y="62" width="148" height="88" rx="5" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>']
    for hx, hy in ((96, 72), (224, 72), (96, 140), (224, 140)):
        s.append(f'<circle cx="{hx}" cy="{hy}" r="4.5" fill="#f8fafc" stroke="#d97706" stroke-width="1.8"/>')
    s.append('<rect x="132" y="90" width="34" height="34" rx="2" fill="#1e293b"/>')
    s.append('<rect x="184" y="80" width="38" height="18" rx="1" fill="#94a3b8" stroke="#1e293b" stroke-width="1.2"/>')
    s.append('<rect x="92" y="130" width="110" height="10" fill="#334155"/>')
    s.append(_dim_h(96, 224, 48, "Hole Pitch X", 72))
    return "".join(s)


def _draw_enclosure_hw(item):
    hay = str(item.get("id", "")).lower()
    if "hinge" in hay or "bản lề" in str(item.get("name", "")).lower():
        s = [
            '<rect x="86" y="64" width="66" height="80" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
            '<rect x="168" y="64" width="66" height="80" rx="4" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
            '<rect x="150" y="58" width="20" height="92" rx="4" fill="#475569" stroke="#1e293b" stroke-width="1.8"/>',
            '<circle cx="112" cy="84" r="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>',
            '<circle cx="112" cy="124" r="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>',
            '<circle cx="208" cy="84" r="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>',
            '<circle cx="208" cy="124" r="5" fill="#f8fafc" stroke="#1e293b" stroke-width="1.4"/>',
        ]
        return "".join(s)
    if "caster" in hay or "bánh xe" in str(item.get("name", "")).lower():
        s = [
            '<rect x="98" y="54" width="96" height="14" rx="2" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
            '<polygon points="122,68 172,68 194,116 154,116" fill="#94a3b8" stroke="#1e293b" stroke-width="1.6"/>',
            '<circle cx="174" cy="122" r="34" fill="#334155" stroke="#1e293b" stroke-width="1.8"/>',
            '<circle cx="174" cy="122" r="16" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.4"/>',
            _dim_v(72, 54, 156, "H_total", 98, -1),
        ]
        return "".join(s)
    if "handle" in hay or "tay nắm" in str(item.get("name", "")).lower():
        s = [
            '<path d="M84,136 L84,88 C84,74 96,68 112,68 L208,68 C224,68 236,74 236,88 L236,136" fill="none" stroke="#1e293b" stroke-width="14" stroke-linecap="round"/>',
            '<path d="M84,136 L84,88 C84,74 96,68 112,68 L208,68 C224,68 236,74 236,88 L236,136" fill="none" stroke="#cbd5e1" stroke-width="8" stroke-linecap="round"/>',
            _dim_h(84, 236, 156, "L_cc", 136),
        ]
        return "".join(s)
    # Default: leveling foot
    s = [
        '<rect x="150" y="54" width="20" height="72" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.6"/>',
        '<rect x="142" y="76" width="36" height="12" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.5"/>',
        '<path d="M110,146 C110,128 210,128 210,146 L210,156 L110,156 Z" fill="url(#pgrad)" stroke="#1e293b" stroke-width="1.8"/>',
        '<rect x="106" y="156" width="108" height="8" rx="2" fill="#1e293b"/>',
        _dim_v(232, 54, 164, "H_adj", 210, 1),
    ]
    return "".join(s)


def _draw_material_swatch(item):
    rgb = _hex_rgb(item.get("color_hex"), (100, 116, 139))
    c_top = _tint(rgb, 0.35)
    c_front = _tint(rgb, 0.08)
    c_side = _shade(rgb, 0.72)
    s = [
        f'<polygon points="62,76 114,52 162,72 110,96" fill="{c_top}" stroke="#1e293b" stroke-width="1.6"/>',
        f'<polygon points="62,76 110,96 110,152 62,132" fill="{c_front}" stroke="#1e293b" stroke-width="1.6"/>',
        f'<polygon points="110,96 162,72 162,128 110,152" fill="{c_side}" stroke="#1e293b" stroke-width="1.6"/>',
    ]
    rho = item.get("density_g_cm3")
    sy = item.get("yield_MPa")
    e = item.get("E_GPa")
    bars = [
        ("ρ", f"{rho} g/cm³" if rho is not None else "—", min(1.0, (float(rho or 0) / 10.0))),
        ("σy", f"{sy} MPa" if sy is not None else "—", min(1.0, (float(sy or 0) / 1000.0))),
        ("E", f"{e} GPa" if e is not None else "—", min(1.0, (float(e or 0) / 250.0))),
    ]
    for idx, (k, val, frac) in enumerate(bars):
        by = 68 + idx * 30
        bw = max(6.0, 96.0 * max(0.0, frac))
        s.append(f'<text x="180" y="{by}" fill="#334155" font-size="9.5" font-weight="600" font-family="ui-monospace,Consolas,monospace">{_esc(k)}: {_esc(val)}</text>')
        s.append(f'<rect x="180" y="{by + 4}" width="96" height="7" rx="3.5" fill="#e2e8f0"/>')
        s.append(f'<rect x="180" y="{by + 4}" width="{bw:.1f}" height="7" rx="3.5" fill="{c_front}"/>')
    return "".join(s)


_DRAWERS = {
    "shcs_bolt": lambda it: _draw_shcs_bolt(),
    "hex_bolt": lambda it: _draw_hex_bolt(),
    "csunk_screw": lambda it: _draw_csunk_screw(),
    "hex_nut": _draw_hex_nut,
    "washer": _draw_washer,
    "dowel_pin": _draw_dowel_pin,
    "heat_insert": lambda it: _draw_heat_insert(),
    "t_nut": lambda it: _draw_t_nut(),
    "anchor_bolt": lambda it: _draw_anchor_bolt(),
    "bearing": _draw_bearing,
    "bushing": lambda it: _draw_bushing(),
    "linear_rail": lambda it: _draw_linear_rail(),
    "linear_shaft": _draw_linear_shaft,
    "stepper_motor": lambda it: _draw_stepper_motor(),
    "gear_pulley": _draw_gear_pulley,
    "coupling": lambda it: _draw_coupling(),
    "spring": lambda it: _draw_spring(),
    "structural_hollow": _draw_structural_hollow,
    "structural_beam": _draw_structural_beam,
    "tslot_extrusion": lambda it: _draw_tslot_extrusion(),
    "corner_bracket": lambda it: _draw_corner_bracket(),
    "pneumatic_cyl": lambda it: _draw_pneumatic_cyl(),
    "fitting_coupling": lambda it: _draw_fitting_coupling(),
    "oring_seal": lambda it: _draw_oring_seal(),
    "wire_rope": lambda it: _draw_wire_rope(),
    "din_rail": lambda it: _draw_din_rail(),
    "sensor_cyl": lambda it: _draw_sensor_cyl(),
    "limit_switch": lambda it: _draw_limit_switch(),
    "cooling_fan": lambda it: _draw_cooling_fan(),
    "electrical_conn": _draw_electrical_conn,
    "pcb_board": lambda it: _draw_pcb_board(),
    "enclosure_hw": _draw_enclosure_hw,
    "material_swatch": _draw_material_swatch,
}


def render_preview_svg(item: dict) -> str:
    """Render a deterministic, XML-valid 320x200 CAD blueprint preview SVG for any library item."""
    it = dict(item or {})
    ptype = infer_preview_type(it)
    rgb = _hex_rgb(it.get("color_hex"), (120, 134, 148))
    c_hi = _tint(rgb, 0.58)
    c_mid = _tint(rgb, 0.22)
    c_lo = _shade(rgb, 0.78)

    badge = (it.get("standard") or it.get("grade") or it.get("category") or ptype)[:28]
    if it.get("kind") == "standard_part":
        sizes = it.get("sizes") or []
        foot = ", ".join(str(x) for x in sizes[:3]) if sizes else (it.get("category") or "")
    else:
        foot = it.get("grade") or it.get("name") or ""
    foot = str(foot)[:34]

    drawer = _DRAWERS.get(ptype, _draw_material_swatch)
    body = drawer(it)

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200">'
        '<defs>'
        '<pattern id="cadgrid" width="16" height="16" patternUnits="userSpaceOnUse">'
        '<path d="M 16 0 L 0 0 0 16" fill="none" stroke="#e2e8f0" stroke-width="0.8"/>'
        '</pattern>'
        '<linearGradient id="pgrad" x1="0%" y1="0%" x2="100%" y2="100%">'
        f'<stop offset="0%" stop-color="{c_hi}"/>'
        f'<stop offset="55%" stop-color="{c_mid}"/>'
        f'<stop offset="100%" stop-color="{c_lo}"/>'
        '</linearGradient>'
        '<marker id="arrS" markerWidth="6" markerHeight="6" refX="1" refY="3" orient="auto">'
        '<path d="M6,0 L0,3 L6,6 Z" fill="#2563eb"/>'
        '</marker>'
        '<marker id="arrE" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
        '<path d="M0,0 L6,3 L0,6 Z" fill="#2563eb"/>'
        '</marker>'
        '</defs>'
        '<rect width="320" height="200" fill="#f8fafc"/>'
        '<rect width="320" height="200" fill="url(#cadgrid)"/>'
        '<rect x="1.5" y="1.5" width="317" height="197" rx="6" fill="none" stroke="#cbd5e1" stroke-width="1"/>'
        f'{body}'
        '<rect x="10" y="9" width="168" height="18" rx="4" fill="#ffffff" fill-opacity="0.88" stroke="#cbd5e1" stroke-width="0.8"/>'
        f'<text x="16" y="21.5" fill="#0f172a" font-size="9.5" font-weight="600" font-family="ui-monospace,Consolas,monospace">{_esc(badge)}</text>'
        f'<text x="308" y="189" fill="#475569" font-size="9" text-anchor="end" font-family="ui-monospace,Consolas,monospace">{_esc(foot)}</text>'
        '</svg>'
    )

