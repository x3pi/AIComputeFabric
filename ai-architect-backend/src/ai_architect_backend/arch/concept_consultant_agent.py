"""LLM-First Interactive Concept Consultant (Exterior -> Interior) & 2D Technical Section Renderer.

Powers Track 1 (Ảnh đầu vào · Ý tưởng Ngoại thất & Nội thất) of the modular AI Architect workflow:
- Consults conversationally in Vietnamese via the configured model-agnostic LLM/VLM (`model_registry.py`),
  allowing users to freely customize materials, styles, roof types, colors, facade details, and interior
  finishes by prompt from reference images or text.
- Produces structured `conceptPatch` + `materialBoard` updates that synchronize immediately with the UI
  and persist into `inputs/concept_consultation.json` for downstream 2D drawings and 3D/OpenBIM builds.
- Renders a clean deterministic 2D Technical Section A-A (`render_2d_technical_section_png`) paired with
  the 2D floorplan in Track 2 (Bản vẽ 2D & Mặt cắt kỹ thuật).
"""
from __future__ import annotations

import base64
import datetime as _dt
import io
import json
import math
import os
import re
import shutil
import tempfile
import time
import unicodedata
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/croscore/Arimo-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/andika/Andika-Regular.ttf",
)
_FONT_CANDIDATES_REG = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/croscore/Arimo-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/andika/Andika-Regular.ttf",
)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (_FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REG):
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


_EXTERIOR_STYLES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("tan co dien", "neoclassical", "co dien"), "Tân cổ điển"),
    (("dia trung hai", "mediterranean"), "Địa Trung Hải"),
    (("indochine", "dong duong"), "Indochine"),
    (("wabi sabi", "wabi-sabi"), "Wabi-Sabi"),
    (("japandi", "nhat ban", "minimal japanese"), "Japandi"),
    (("nhiet doi", "tropical", "nghi duong", "resort"), "Nhiệt đới"),
    (("toi gian", "minimalist", "minimal"), "Tối giản"),
    (("mai nhat",), "Mái Nhật"),
    (("mai thai",), "Mái Thái"),
    (("hien dai", "modern", "contemporary"), "Hiện đại"),
)

_EXTERIOR_MATERIALS: tuple[tuple[tuple[str, ...], str, str, str], ...] = (
    (("marble", "da cam thach", "da trang"), "Đá", "Đá Marble sáng", "#F1EFEA"),
    (("travertine", "da ong", "op da", "da tu nhien", "da granite", "da mat tien"), "Đá", "Đá Travertine tự nhiên", "#D8CAB6"),
    (("oc cho", "walnut"), "Gỗ", "Gỗ óc chó trầm", "#6F4E37"),
    (("lam go", "go nhua", "op go", "go soi", "go tu nhien", "wood"), "Gỗ", "Lam gỗ ấm chống nắng", "#C29564"),
    (("gach bong gio", "gach tran", "gach the", "op gach", "brick"), "Gạch", "Gạch thẻ / Bông gió", "#B6745A"),
    (("be tong tran", "be tong mai", "concrete", "xi mang"), "Sơn", "Bê tông trần hiệu ứng", "#9A9EA3"),
    (("son hieu ung", "son trang", "son kem", "son ngoai that", "stucco"), "Sơn", "Sơn hiệu ứng ngoại thất", "#F4EFE6"),
)

_PAINT_SWATCHES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("trang ngoc", "mau trang", "tong trang", "white"), "Trắng ngọc", "#F7F5F0"),
    (("kem am", "mau kem", "cream", "champagne"), "Kem ấm", "#EDE0CE"),
    (("be cat", "mau be", "beige", "sand"), "Be cát", "#D4C2AD"),
    (("xam titan", "xam sang", "titanium", "mau xam"), "Xám titan", "#848D96"),
    (("ghi tram", "xam dam", "slate", "den nham", "charcoal"), "Ghi trầm", "#505860"),
    (("xanh olive", "xanh reu", "olive", "sage"), "Xanh Olive", "#7A8C78"),
    (("nau dat", "terracotta", "dat nung"), "Nâu đất nung", "#A76C52"),
)

_ROOF_TYPES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("mai nhat", "ngoi nhat"), "Mái Nhật dốc nhẹ", "#334155"),
    (("mai thai", "ngoi thai"), "Mái Thái", "#475569"),
    (("mansard", "mai phap"), "Mái Mansard tân cổ điển", "#3B4252"),
    (("mai lech", "mai doc"), "Mái lệch hiện đại", "#4A5568"),
    (("mai bang", "mai phang", "san thuong"), "Mái bằng hiện đại", "#56606A"),
)

_DOOR_MATERIALS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("cua go", "go tu nhien", "go lim", "go oc cho", "pivot go"), "Gỗ"),
    (("cua thep", "thep van go", "sat my thuat"), "Thép"),
    (("nhom kinh", "xingfa", "kinh tran", "cua kinh", "cua lua kinh"), "Nhôm kính"),
)

_RAILING_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("lan can kinh", "kinh cuong luc"), "Kính cường lực"),
    (("lan can lam go", "lam go thep"), "Lam gỗ kết hợp thép"),
    (("lan can sat", "sat toi gian", "sat my thuat"), "Sắt tối giản"),
)

_GARDEN_STYLES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("ho boi", "ho ca koi", "ho phan chieu", "be boi"), "Hồ phản chiếu / Hồ bơi cảnh quan"),
    (("san vuon", "tieu canh", "cay xanh", "vuon nhiet doi"), "Tiểu cảnh cây xanh & đá"),
)

_INTERIOR_TONES: tuple[tuple[tuple[str, ...], str, str, str, str], ...] = (
    (("japandi", "go soi", "sang am", "oak", "scandinavian"), "warm-oak", "Gỗ sồi sáng · Japandi", "#D8C0A2", "Gỗ sồi tự nhiên · Vải linen kem"),
    (("oc cho", "walnut", "sang trong", "luxury", "tram am", "toi mau"), "walnut-lux", "Gỗ óc chó · Luxury", "#6E4F3A", "Gỗ óc chó · Đá Marble vân mây"),
    (("indochine", "dong duong", "may tre", "gach bong"), "indochine", "Indochine Á Đông", "#8A6648", "Gỗ trầm · Mây tre đan · Gạch bông"),
    (("wabi sabi", "wabi-sabi", "tho moc", "xi mang", "dat set"), "wabi-sabi", "Wabi-Sabi thô mộc", "#B8AEA1", "Vữa hiệu ứng · Gỗ mộc · Vải thô"),
    (("toi gian", "minimal", "trang xam", "hien dai sang"), "modern-light", "Tối giản sáng hiện đại", "#E9E6E0", "Sơn trắng mịn · Gỗ sáng · Kim loại đen"),
)

_INTERIOR_LIGHTING: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("den am", "anh sang vang", "3000k", "am cung", "hoang hon"), "warm", "Ánh sáng ấm 3000K"),
    (("anh sang tu nhien", "chan hoa", "ban ngay", "daylight", "4000k"), "daylight", "Ánh sáng tự nhiên 4000K"),
    (("den hắt", "led am tran", "chieu diem", "spotlight", "ban dem"), "dramatic", "Chiếu điểm & LED hắt trần"),
)

_INTERIOR_KEYWORDS = (
    "noi that", "phong khach", "phong ngu", "phong bep", "nha bep", "dao bep", "tu bep",
    "sofa", "giuong", "tu ao", "ban an", "phong tam", "wc", "lavabo", "san go", "tran thach cao",
    "rem cua", "den tha", "japandi", "wabi sabi", "interior", "living room", "kitchen", "bedroom",
)

_EXTERIOR_KEYWORDS = (
    "ngoai that", "mat tien", "mai nhat", "mai thai", "mai bang", "ban cong", "lan can",
    "cong", "hang rao", "san vuon", "lam chan nang", "cua chinh", "exterior", "facade", "roof",
)


def detect_consultation_phase(user_message: str, requested_phase: str = "auto", current_phase: str = "exterior") -> str:
    req = str(requested_phase or "auto").strip().lower()
    if req in ("exterior", "interior"):
        return req
    n = _norm(user_message)
    if not n:
        return current_phase if current_phase in ("exterior", "interior") else "exterior"
    int_hits = sum(1 for k in _INTERIOR_KEYWORDS if k in n)
    ext_hits = sum(1 for k in _EXTERIOR_KEYWORDS if k in n)
    if int_hits > ext_hits and int_hits > 0:
        return "interior"
    if ext_hits > int_hits and ext_hits > 0:
        return "exterior"
    return current_phase if current_phase in ("exterior", "interior") else "exterior"


def extract_concept_patch_from_prompt(
    user_message: str,
    *,
    phase: str = "exterior",
    requirements: dict[str, Any] | None = None,
    exterior: dict[str, Any] | None = None,
    interior: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Deterministic Vietnamese/English concept parameter extractor for reliable live UI sync."""
    req_in = dict(requirements or {})
    ext_in = dict(exterior or {})
    intr_in = dict(interior or {})

    req_patch: dict[str, Any] = {}
    ext_patch: dict[str, Any] = {}
    intr_patch: dict[str, Any] = {}
    changes_vi: list[str] = []

    raw = str(user_message or "").strip()
    n = _norm(raw)
    if not n:
        return {"requirements": req_patch, "exterior": ext_patch, "interior": intr_patch}, changes_vi

    # Dimensions & storeys
    m_wl = re.search(r"(?:ngang|rong|mat tien)\s*(\d+(?:[.,]\d+)?)\s*m?.*?(?:dai|sau)\s*(\d+(?:[.,]\d+)?)\s*m?", n)
    m_cross = re.search(r"(\d+(?:[.,]\d+)?)\s*m?\s*[x*]\s*(\d+(?:[.,]\d+)?)\s*m?", n)
    if m_wl:
        w = max(3.0, min(40.0, float(m_wl.group(1).replace(",", "."))))
        l = max(5.0, min(60.0, float(m_wl.group(2).replace(",", "."))))
        req_patch["landWidth"] = w
        req_patch["landLength"] = l
        changes_vi.append(f"Kích thước khu đất {w:g} × {l:g}m")
    elif m_cross:
        w = max(3.0, min(40.0, float(m_cross.group(1).replace(",", "."))))
        l = max(5.0, min(60.0, float(m_cross.group(2).replace(",", "."))))
        req_patch["landWidth"] = w
        req_patch["landLength"] = l
        changes_vi.append(f"Kích thước khu đất {w:g} × {l:g}m")

    m_tret = re.search(r"1\s*tret\s*(\d+)\s*lau", n)
    m_fl = re.search(r"(\d+)\s*(?:tang|tam)\b", n)
    if m_tret:
        fl = max(1, min(6, 1 + int(m_tret.group(1))))
        req_patch["floors"] = fl
        changes_vi.append(f"Quy mô {fl} tầng")
    elif m_fl:
        fl = max(1, min(6, int(m_fl.group(1))))
        req_patch["floors"] = fl
        changes_vi.append(f"Quy mô {fl} tầng")
    elif any(k in n for k in ("cap 4", "1 tang", "nha tret", "bungalow")):
        req_patch["floors"] = 1
        changes_vi.append("Quy mô 1 tầng")

    m_bed = re.search(r"(\d+)\s*(?:phong ngu|pn)\b", n)
    if m_bed:
        beds = max(1, min(8, int(m_bed.group(1))))
        req_patch["bedrooms"] = beds
        changes_vi.append(f"{beds} phòng ngủ")

    # Style
    for keys, style_label in _EXTERIOR_STYLES:
        if any(k in n for k in keys):
            if phase == "interior":
                intr_patch["style"] = style_label
                changes_vi.append(f"Phong cách nội thất: {style_label}")
            else:
                req_patch["style"] = style_label
                ext_patch["style"] = style_label
                changes_vi.append(f"Phong cách ngoại thất: {style_label}")
            break

    # Exterior material & paint & roof & doors & railings & garden
    for keys, mat_group, mat_label, mat_hex in _EXTERIOR_MATERIALS:
        if any(k in n for k in keys):
            if phase == "interior" and not any(ek in n for ek in _EXTERIOR_KEYWORDS):
                intr_patch["primaryMaterial"] = mat_label
                intr_patch["accentHex"] = mat_hex
                changes_vi.append(f"Vật liệu nội thất chủ đạo: {mat_label}")
            else:
                ext_patch["facadeMaterial"] = mat_group
                ext_patch["facadeMaterialLabel"] = mat_label
                ext_patch["facadeAccentHex"] = mat_hex
                changes_vi.append(f"Chất liệu mặt tiền: {mat_label}")
            break

    for keys, sw_label, sw_hex in _PAINT_SWATCHES:
        if any(k in n for k in keys):
            if phase == "interior" and not any(ek in n for ek in _EXTERIOR_KEYWORDS):
                intr_patch["wallColorLabel"] = sw_label
                intr_patch["wallColorHex"] = sw_hex
                changes_vi.append(f"Tông màu tường nội thất: {sw_label}")
            else:
                ext_patch["paintColorLabel"] = sw_label
                ext_patch["paintColorHex"] = sw_hex
                changes_vi.append(f"Tông màu sơn ngoại thất: {sw_label}")
            break

    for keys, roof_label, roof_hex in _ROOF_TYPES:
        if any(k in n for k in keys):
            ext_patch["roofType"] = roof_label
            if "xanh than" in n or "navy" in n or "xanh" in n:
                ext_patch["roofColorHex"] = "#1E3A5F"
                ext_patch["roofColorLabel"] = "Ngói xanh than"
                changes_vi.append(f"Kiểu mái: {roof_label} (ngói xanh than)")
            elif "do" in n or "ngoi do" in n:
                ext_patch["roofColorHex"] = "#A8382B"
                ext_patch["roofColorLabel"] = "Ngói đỏ truyền thống"
                changes_vi.append(f"Kiểu mái: {roof_label} (ngói đỏ)")
            else:
                ext_patch["roofColorHex"] = roof_hex
                changes_vi.append(f"Kiểu mái: {roof_label}")
            break

    for keys, door_mat in _DOOR_MATERIALS:
        if any(k in n for k in keys):
            ext_patch["doorMaterial"] = door_mat
            changes_vi.append(f"Hệ cửa chính: {door_mat}")
            break

    if "cua vom" in n or "bo cong" in n or "vom cong" in n:
        ext_patch["doorStyle"] = "arched"
        ext_patch["balconyStyle"] = "curved"
        changes_vi.append("Chi tiết vòm cong / bo mềm mặt tiền")

    for keys, rail_lbl in _RAILING_TYPES:
        if any(k in n for k in keys):
            ext_patch["railingType"] = rail_lbl
            changes_vi.append(f"Lan can: {rail_lbl}")
            break

    for keys, g_lbl in _GARDEN_STYLES:
        if any(k in n for k in keys):
            ext_patch["gardenStyle"] = g_lbl
            changes_vi.append(f"Cảnh quan: {g_lbl}")
            break

    # Interior tone, lighting & specific room items
    for keys, tid, tlabel, thex, tmat in _INTERIOR_TONES:
        if any(k in n for k in keys):
            intr_patch["toneId"] = tid
            intr_patch["toneLabel"] = tlabel
            intr_patch["toneHex"] = thex
            intr_patch["materialSummary"] = tmat
            changes_vi.append(f"Bảng vật liệu nội thất: {tlabel}")
            break

    for keys, lid, llabel in _INTERIOR_LIGHTING:
        if any(k in n for k in keys):
            intr_patch["lightingId"] = lid
            intr_patch["lightingLabel"] = llabel
            changes_vi.append(f"Ánh sáng nội thất: {llabel}")
            break

    if any(k in n for k in ("dao bep", "bep chu l", "bep chu u", "bep mo")):
        intr_patch["kitchenLayout"] = "Đảo bếp kết hợp bếp mở" if "dao bep" in n else ("Bếp chữ U" if "chu u" in n else "Bếp chữ L thoáng")
        changes_vi.append(f"Bố cục bếp: {intr_patch['kitchenLayout']}")

    if any(k in n for k in ("sofa", "linen", "da bo", "nhung")):
        intr_patch["sofaFinish"] = "Sofa da bò cao cấp" if "da bo" in n else ("Sofa vải linen sáng" if "linen" in n else "Sofa bọc vải hiện đại")
        changes_vi.append(f"Nội thất phòng khách: {intr_patch['sofaFinish']}")

    if raw:
        if phase == "interior":
            prev_notes = list(intr_in.get("customNotes") or [])
            if raw not in prev_notes:
                prev_notes.append(raw[:160])
            intr_patch["customNotes"] = prev_notes[-6:]
        else:
            prev_notes = list(ext_in.get("customNotes") or [])
            if raw not in prev_notes:
                prev_notes.append(raw[:160])
            ext_patch["customNotes"] = prev_notes[-6:]

    return {"requirements": req_patch, "exterior": ext_patch, "interior": intr_patch}, changes_vi


def _build_material_board(requirements: dict[str, Any], exterior: dict[str, Any], interior: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    ext_items = [
        {
            "part": "Phong cách",
            "material": str(exterior.get("style") or requirements.get("style") or "Hiện đại"),
            "hex": str(exterior.get("paintColorHex") or "#F7F5F0"),
        },
        {
            "part": "Mặt tiền",
            "material": str(exterior.get("facadeMaterialLabel") or exterior.get("facadeMaterial") or "Sơn ngoại thất kết hợp lam gỗ"),
            "hex": str(exterior.get("facadeAccentHex") or "#C59A6C"),
        },
        {
            "part": "Tông sơn",
            "material": str(exterior.get("paintColorLabel") or "Trắng ngọc / Kem ấm"),
            "hex": str(exterior.get("paintColorHex") or "#EDE0CE"),
        },
        {
            "part": "Hệ mái",
            "material": str(exterior.get("roofType") or "Mái bằng hiện đại"),
            "hex": str(exterior.get("roofColorHex") or "#475569"),
        },
        {
            "part": "Hệ cửa & Lan can",
            "material": f"{exterior.get('doorMaterial') or 'Nhôm kính'} · {exterior.get('railingType') or 'Kính cường lực'}",
            "hex": "#94A3B8",
        },
    ]
    intr_items = [
        {
            "part": "Phong cách nội thất",
            "material": str(interior.get("style") or interior.get("toneLabel") or f"{requirements.get('style') or 'Hiện đại'} ấm áp"),
            "hex": str(interior.get("toneHex") or "#D8C0A2"),
        },
        {
            "part": "Vật liệu chủ đạo",
            "material": str(interior.get("primaryMaterial") or interior.get("materialSummary") or "Gỗ sồi tự nhiên · Đá sáng"),
            "hex": str(interior.get("accentHex") or "#C8A67D"),
        },
        {
            "part": "Tường & Ánh sáng",
            "material": f"{interior.get('wallColorLabel') or 'Trắng kem'} · {interior.get('lightingLabel') or 'Ánh sáng ấm 3000K'}",
            "hex": str(interior.get("wallColorHex") or "#F5EFE6"),
        },
        {
            "part": "Không gian chính",
            "material": str(interior.get("kitchenLayout") or interior.get("sofaFinish") or "Phòng khách mở liên thông bếp & bàn ăn"),
            "hex": "#BFA58A",
        },
    ]
    return {"exterior": ext_items, "interior": intr_items}


def _try_llm_concept_consult(
    *,
    phase: str,
    user_message: str,
    requirements: dict[str, Any],
    exterior: dict[str, Any],
    interior: dict[str, Any],
    reference_images: list[dict[str, Any]],
    chat_history: list[dict[str, Any]],
    timeout_s: int = 45,
) -> tuple[dict[str, Any] | None, str]:
    """Call configured model-agnostic LLM/VLM (OpenAI-compatible provider or CLI advisor)."""
    if os.environ.get("CONCEPT_CONSULT_SKIP_LLM", "0") == "1":
        return None, "skipped_by_env"

    from .. import advisors, model_registry

    try:
        base_cfg, mc = model_registry.build_runtime_cfg_with_models()
    except Exception:
        return None, "registry_unavailable"

    roles = mc.get("roles") or {}
    role_key = "vision" if reference_images else "chat_fast"
    role_cfg = roles.get(role_key) or roles.get("planner") or {}
    provider = str(role_cfg.get("provider") or "").strip()
    model = str(role_cfg.get("model") or "").strip()

    if not provider or provider in ("nlp_rules", "cv_only", "off"):
        # Try planner role before falling back
        planner_cfg = roles.get("planner") or {}
        p2 = str(planner_cfg.get("provider") or "").strip()
        if p2 and p2 not in ("nlp_rules", "cv_only", "off"):
            provider = p2
            model = str(planner_cfg.get("model") or "").strip()
        else:
            return None, "deterministic_mode"

    hist_txt = "\n".join(
        f"- {str(h.get('role') or 'user').upper()}: {str(h.get('text') or '')[:320]}"
        for h in (chat_history or [])[-8:]
        if isinstance(h, dict)
    )
    ref_summary = ", ".join(
        f"{str(im.get('role') or 'reference')} ({str(im.get('name') or 'image')})"
        for im in (reference_images or [])[:4]
        if isinstance(im, dict)
    ) or "Chưa có ảnh tải lên"

    system_prompt = (
        "Bạn là Kiến trúc sư Trưởng AI Architect đang tư vấn ý tưởng ban đầu (Ngoại thất → Nội thất) "
        "bằng tiếng Việt tự nhiên, chuyên nghiệp và súc tích. Người dùng có thể tải ảnh ý tưởng và "
        "tự do yêu cầu đổi chất liệu, kiểu dáng, màu sắc, mái, mặt tiền, phong cách ngoại thất lẫn nội thất.\n"
        "Trả về DUY NHẤT 1 JSON object hợp lệ (không bọc markdown ```):\n"
        "{\n"
        '  "reply_vi": "<Phản hồi tư vấn rõ ràng, xác nhận các điểm vừa đổi và gợi ý tinh chỉnh hoặc bước tiếp theo>",\n'
        '  "phase": "exterior" | "interior",\n'
        '  "concept_patch": {\n'
        '    "requirements": {"landWidth"?: number, "landLength"?: number, "floors"?: number, "bedrooms"?: number, "style"?: string},\n'
        '    "exterior": {"style"?: string, "facadeMaterial"?: "Sơn"|"Đá"|"Gỗ"|"Gạch", "facadeMaterialLabel"?: string, "paintColorLabel"?: string, "paintColorHex"?: "#RRGGBB", "roofType"?: string, "doorMaterial"?: string, "railingType"?: string, "gardenStyle"?: string},\n'
        '    "interior": {"style"?: string, "toneLabel"?: string, "primaryMaterial"?: string, "wallColorLabel"?: string, "lightingLabel"?: string, "kitchenLayout"?: string, "sofaFinish"?: string}\n'
        "  },\n"
        '  "applied_changes_vi": ["<Các thay đổi chất liệu/kiểu dáng vừa áp dụng>"],\n'
        '  "suggested_quick_replies": ["<2-3 gợi ý prompt ngắn để người dùng đổi thêm chất liệu/kiểu dáng>"],\n'
        '  "next_recommended_track": "interior" | "drawing_2d" | "build_3d"\n'
        "}"
    )

    user_prompt = (
        f"Giai đoạn tư vấn hiện tại: {phase.upper()} ({'Ngoại thất' if phase == 'exterior' else 'Nội thất'})\n"
        f"Thông số công trình hiện có: {json.dumps(requirements, ensure_ascii=False)}\n"
        f"Cấu hình Ngoại thất hiện có: {json.dumps(exterior, ensure_ascii=False)}\n"
        f"Cấu hình Nội thất hiện có: {json.dumps(interior, ensure_ascii=False)}\n"
        f"Ảnh tham khảo đính kèm: {ref_summary}\n"
        + (f"Lịch sử trao đổi gần nhất:\n{hist_txt}\n" if hist_txt else "")
        + f"\nTin nhắn mới nhất của khách hàng: \"{user_message or 'Hãy phân tích ảnh/ý tưởng hiện tại và tư vấn vật liệu, kiểu dáng phù hợp.'}\""
    )

    # Path A: OpenAI-compatible provider configured in Admin
    if provider.startswith("openai:"):
        img_payload: list[dict[str, str]] = []
        for im in (reference_images or [])[:3]:
            durl = str(im.get("dataUrl") or "").strip()
            if durl.startswith("data:image/") and "," in durl:
                hdr, b64 = durl.split(",", 1)
                mime = hdr.split(";")[0].replace("data:", "") or "image/jpeg"
                img_payload.append({"mime": mime, "data": b64})
        try:
            raw_txt, _usage = model_registry.chat_openai_provider(
                provider,
                system_prompt,
                user_prompt,
                model=model,
                images=img_payload or None,
                vision=bool(img_payload),
                timeout=float(timeout_s),
                max_tokens=1100,
                temperature=0.35,
            )
            m = re.search(r"\{[\s\S]*\}", raw_txt or "")
            if m:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, dict) and parsed.get("reply_vi"):
                    return parsed, f"{provider}:{model or 'default'}"
        except Exception as exc:
            return None, f"openai_err:{str(exc)[:80]}"

    # Path B: Local CLI LLM/VLM (claude / agy / codex) if executable is installed
    if provider in ("claude", "agy", "codex") and advisors.find_exe(provider, base_cfg):
        from . import gauntlet_visual_pilot

        tmp_obj = None
        add_dirs: list[str] = []
        ref_lines: list[str] = []
        try:
            for idx, im in enumerate((reference_images or [])[:3]):
                fpath = str(im.get("path") or "").strip()
                durl = str(im.get("dataUrl") or "").strip()
                role_lbl = str(im.get("role") or "reference").upper()
                if fpath and os.path.isfile(fpath):
                    ap = os.path.abspath(fpath)
                    ref_lines.append(f"- [{role_lbl}]: `{ap}`")
                    add_dirs.append(os.path.dirname(ap))
                elif durl.startswith("data:image/") and "," in durl:
                    if tmp_obj is None:
                        tmp_obj = tempfile.TemporaryDirectory(prefix="aa_concept_refs_")
                        add_dirs.append(tmp_obj.name)
                    hdr, b64 = durl.split(",", 1)
                    ext = ".png" if "png" in hdr.lower() else ".jpg"
                    out_p = os.path.join(tmp_obj.name, f"ref_{idx:02d}{ext}")
                    with open(out_p, "wb") as rf:
                        rf.write(base64.b64decode(b64))
                    ref_lines.append(f"- [{role_lbl}]: `{out_p}`")
            full_prompt = system_prompt + "\n\n" + user_prompt
            if ref_lines:
                full_prompt += "\n\nẢnh tham khảo đính kèm (đọc kỹ ảnh nếu hỗ trợ vision):\n" + "\n".join(ref_lines)
            ok, raw_out, _dt = gauntlet_visual_pilot._run_vlm_cli(
                full_prompt,
                provider=provider,
                model=model or "auto",
                add_dirs=list(dict.fromkeys(add_dirs)),
                timeout_s=int(timeout_s),
            )
            if ok and raw_out:
                m = re.search(r"\{[\s\S]*\}", raw_out)
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, dict) and parsed.get("reply_vi"):
                        return parsed, f"{provider}:{model or 'auto'}"
        except Exception as exc:
            return None, f"cli_err:{str(exc)[:80]}"
        finally:
            if tmp_obj is not None:
                try:
                    tmp_obj.cleanup()
                except Exception:
                    pass

    return None, "fallback_local"


_INTERIOR_ROOMS: dict[str, dict[str, str]] = {
    "living": {"id": "living", "label": "Phòng khách", "en": "living room"},
    "kitchen": {"id": "kitchen", "label": "Bếp & Phòng ăn", "en": "kitchen and dining area"},
    "bedroom": {"id": "bedroom", "label": "Phòng ngủ Master", "en": "master bedroom"},
    "bathroom": {"id": "bathroom", "label": "Phòng tắm & WC", "en": "modern bathroom"},
}


def detect_interior_room(user_message: str, requested_room: str = "living") -> str:
    req = str(requested_room or "living").strip().lower()
    fallback = req if req in _INTERIOR_ROOMS else "living"
    n = _norm(user_message)
    if not n:
        return fallback
    if any(k in n for k in ("bep", "phong an", "dao bep", "tu bep", "ban an", "kitchen", "dining")):
        return "kitchen"
    if any(k in n for k in ("phong ngu", "master", "giuong", "tu ao", "bedroom")):
        return "bedroom"
    if any(k in n for k in ("phong tam", "wc", "toilet", "lavabo", "nha ve sinh", "bathroom")):
        return "bathroom"
    if any(k in n for k in ("phong khach", "sofa", "ban tra", "living")):
        return "living"
    return fallback


def _hex_to_rgb(hex_str: str, fallback: tuple[int, int, int] = (232, 220, 202)) -> tuple[int, int, int]:
    s = str(hex_str or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except Exception:
            pass
    return fallback


def _pil_image_to_data_url(im: Image.Image, fmt: str = "JPEG", quality: int = 86) -> str:
    buf = io.BytesIO()
    if fmt.upper() == "JPEG":
        im.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
        mime = "image/jpeg"
    else:
        im.convert("RGB").save(buf, format="PNG")
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def _generate_or_edit_concept_preview(
    *,
    phase: str,
    room_id: str,
    user_message: str,
    merged_req: dict[str, Any],
    merged_ext: dict[str, Any],
    merged_intr: dict[str, Any],
    reference_images: list[dict[str, Any]],
    base_image_data_url: str | None = None,
    project_dir: str | None = None,
    applied_changes: list[str] | None = None,
) -> dict[str, Any]:
    """Auto-resolve concept image generation/editing via `model_registry` (Gemini Image API -> agy_cli -> local material grade)."""
    room_meta = _INTERIOR_ROOMS.get(room_id) or _INTERIOR_ROOMS["living"]
    style_str = str(
        (merged_intr.get("style") or merged_intr.get("toneLabel") if phase == "interior" else merged_ext.get("style"))
        or merged_req.get("style")
        or "Modern Vietnamese"
    )
    mat_str = str(
        (merged_intr.get("primaryMaterial") or merged_intr.get("materialSummary") or "Warm oak wood, linen, travertine")
        if phase == "interior"
        else (
            f"facade: {merged_ext.get('facadeMaterialLabel') or merged_ext.get('facadeMaterial') or 'stucco and wood louvers'}, "
            f"paint: {merged_ext.get('paintColorLabel') or 'warm pearl'}, "
            f"roof: {merged_ext.get('roofType') or 'modern flat roof'}, "
            f"doors: {merged_ext.get('doorMaterial') or 'aluminum glass'}"
        )
    )
    edit_prompt_en = (
        f"Photorealistic architectural photograph of a "
        f"{room_meta['en'] + ' interior' if phase == 'interior' else 'Vietnamese residential building exterior facade'}. "
        f"Style: {style_str}. Materials & finishes: {mat_str}. "
        f"User refinement request: {user_message or 'harmonized architectural finishes'}. "
        f"Preserve overall geometry and perspective from reference image if provided, crisp realistic PBR materials, natural architectural lighting, 16:9 composition."
    )

    # Extract source image (base_image_data_url first, then matching role reference image)
    src_bytes: bytes | None = None
    src_path: str | None = None
    cand_durl = str(base_image_data_url or "").strip()
    if not cand_durl and reference_images:
        role_match = next(
            (r for r in reference_images if str(r.get("role") or "").lower() in ((phase, room_id) if phase == "interior" else ("exterior", "facade", "auto"))),
            reference_images[0],
        )
        if isinstance(role_match, dict):
            if role_match.get("path") and os.path.isfile(str(role_match["path"])):
                src_path = os.path.abspath(str(role_match["path"]))
            cand_durl = str(role_match.get("dataUrl") or "").strip()

    if not src_path and cand_durl.startswith("data:image/") and "," in cand_durl:
        try:
            src_bytes = base64.b64decode(cand_durl.split(",", 1)[1])
        except Exception:
            src_bytes = None

    skip_ext_img = (
        os.environ.get("CONCEPT_CONSULT_SKIP_IMAGE_API", "0") == "1"
        or os.environ.get("CONCEPT_CONSULT_SKIP_LLM", "0") == "1"
    )

    out_im: Image.Image | None = None
    provider_used = "none"

    if not skip_ext_img and (user_message.strip() or src_bytes or src_path):
        # Tier 1: Gemini Image API via google-genai (when key configured)
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        if api_key:
            try:
                from google import genai  # type: ignore
                from google.genai import types as gtypes  # type: ignore

                client = genai.Client(api_key=api_key)
                contents: list[Any] = [edit_prompt_en]
                if src_path and os.path.isfile(src_path):
                    contents.append(Image.open(src_path))
                elif src_bytes:
                    contents.append(Image.open(io.BytesIO(src_bytes)))
                img_model = os.environ.get("AI_ARCHITECT_IMAGE_MODEL", "gemini-2.5-flash-image-preview")
                resp = client.models.generate_content(
                    model=img_model,
                    contents=contents,
                    config=gtypes.GenerateContentConfig(response_modalities=["IMAGE"]),
                )
                for cand in getattr(resp, "candidates", None) or []:
                    for part in getattr(getattr(cand, "content", None), "parts", None) or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            out_im = Image.open(io.BytesIO(inline.data)).convert("RGB")
                            provider_used = "gemini_image_api"
                            break
                    if out_im is not None:
                        break
            except Exception:
                out_im = None

        # Tier 2: agy_cli Nano Banana subagent (auto-resolved via model_registry)
        if out_im is None and shutil.which("agy"):
            tmp_obj = None
            try:
                from .. import model_registry
                from . import gauntlet_backend

                _prov, model_id = model_registry.resolve_sovereign_model("auto", role="critic")
                tmp_obj = tempfile.TemporaryDirectory(prefix="aa_concept_img_")
                add_dirs = [tmp_obj.name]
                ref_clause = ""
                if src_path and os.path.isfile(src_path):
                    add_dirs.append(os.path.dirname(src_path))
                    ref_clause = f"Reference image to edit: `{src_path}`.\n"
                elif src_bytes:
                    ref_tmp = os.path.join(tmp_obj.name, "ref_base.jpg")
                    with open(ref_tmp, "wb") as rf:
                        rf.write(src_bytes)
                    ref_clause = f"Reference image to edit: `{ref_tmp}`.\n"
                agy_prompt = (
                    "Use your `image-generator` subagent (Nano Banana) to generate 1 crisp 16:9 architectural concept photo.\n"
                    f"{ref_clause}"
                    f"Prompt: {edit_prompt_en}\n"
                    'Reply ONLY with one JSON object on its own line: {"concept_image":"/abs/path/to/image.png"}.'
                )
                ok_agy, out_agy = gauntlet_backend._run_agy_prompt(
                    agy_prompt,
                    model=model_id,
                    add_dirs=list(dict.fromkeys(add_dirs)),
                    timeout_s=70,
                )
                gen_path = None
                if ok_agy and out_agy:
                    m = re.search(r"\{[^{}]{8,1000}\}", out_agy, flags=re.S)
                    if m:
                        try:
                            parsed = json.loads(m.group(0))
                            cand = str(parsed.get("concept_image") or parsed.get("path") or "").strip()
                            if cand and os.path.isfile(cand):
                                gen_path = cand
                        except Exception:
                            pass
                    if not gen_path:
                        pmap = gauntlet_backend.parse_agy_generated_image_paths(out_agy)
                        gen_path = next((v for v in pmap.values() if v and os.path.isfile(v)), None)
                if gen_path and os.path.isfile(gen_path):
                    with Image.open(gen_path) as gim:
                        out_im = gim.convert("RGB").copy()
                    provider_used = "agy_cli_nano_banana"
            except Exception:
                out_im = None
            finally:
                if tmp_obj is not None:
                    try:
                        tmp_obj.cleanup()
                    except Exception:
                        pass

    # Tier 3: Deterministic high-craft material/lighting tone preview on the user's base image
    if out_im is None and (src_path or src_bytes) and (applied_changes or user_message.strip()):
        try:
            with (Image.open(src_path) if src_path else Image.open(io.BytesIO(src_bytes or b""))) as raw_im:
                im = ImageOps.exif_transpose(raw_im).convert("RGB")
                im.thumbnail((1280, 900), Image.Resampling.LANCZOS)
                accent_hex = (
                    merged_intr.get("toneHex") or merged_intr.get("accentHex")
                    if phase == "interior"
                    else merged_ext.get("facadeAccentHex") or merged_ext.get("paintColorHex")
                ) or "#EDE0CE"
                tint_rgb = _hex_to_rgb(str(accent_hex))
                lum = (0.299 * tint_rgb[0] + 0.587 * tint_rgb[1] + 0.114 * tint_rgb[2]) / 255.0
                im = ImageEnhance.Contrast(im).enhance(1.08 if lum < 0.5 else 1.05)
                im = ImageEnhance.Color(im).enhance(0.95 if lum > 0.8 else 1.06)
                im = ImageEnhance.Brightness(im).enhance(0.96 if lum < 0.4 else 1.03)
                overlay = Image.new("RGB", im.size, tint_rgb)
                im = Image.blend(im, overlay, 0.15)
                out_im = im.filter(ImageFilter.UnsharpMask(radius=1.1, percent=115, threshold=3))
                provider_used = "local_material_preview"
        except Exception:
            out_im = None

    preview_rel: str | None = None
    preview_durl: str | None = None
    if out_im is not None:
        preview_durl = _pil_image_to_data_url(out_im, fmt="JPEG", quality=86)
        if project_dir and os.path.isdir(project_dir):
            try:
                in_dir = os.path.join(os.path.abspath(project_dir), "inputs")
                os.makedirs(in_dir, exist_ok=True)
                stamp = int(time.time())
                fname = f"concept_{phase}_{room_id}_{stamp}.jpg" if phase == "interior" else f"concept_exterior_{stamp}.jpg"
                out_abs = os.path.join(in_dir, fname)
                out_im.save(out_abs, "JPEG", quality=88)
                preview_rel = f"inputs/{fname}"
            except Exception:
                preview_rel = None

    return {
        "previewImageDataUrl": preview_durl,
        "previewImageRelPath": preview_rel,
        "imageProvider": provider_used,
        "imageEditPromptEn": edit_prompt_en,
    }


def consult_concept_with_llm(
    *,
    user_message: str = "",
    phase: str = "auto",
    current_phase: str = "exterior",
    room_id: str = "living",
    requirements: dict[str, Any] | None = None,
    exterior: dict[str, Any] | None = None,
    interior: dict[str, Any] | None = None,
    reference_images: list[dict[str, Any]] | None = None,
    base_image_data_url: str | None = None,
    chat_history: list[dict[str, Any]] | None = None,
    project_dir: str | None = None,
    generate_visual: bool = True,
    timeout_s: int = 45,
) -> dict[str, Any]:
    """Interactive LLM concept consultant for Exterior -> Interior customization."""
    req = dict(requirements or {})
    ext = dict(exterior or {})
    intr = dict(interior or {})
    refs = [r for r in (reference_images or []) if isinstance(r, dict)]

    resolved_phase = detect_consultation_phase(user_message, phase, current_phase)
    det_patch, det_changes = extract_concept_patch_from_prompt(
        user_message,
        phase=resolved_phase,
        requirements=req,
        exterior=ext,
        interior=intr,
    )

    # Merge deterministic baseline first so LLM sees updated state or enriches it
    merged_req = {**req, **det_patch["requirements"]}
    merged_ext = {**ext, **det_patch["exterior"]}
    merged_intr = {**intr, **det_patch["interior"]}

    llm_obj, provider_note = _try_llm_concept_consult(
        phase=resolved_phase,
        user_message=user_message,
        requirements=merged_req,
        exterior=merged_ext,
        interior=merged_intr,
        reference_images=refs,
        chat_history=chat_history or [],
        timeout_s=timeout_s,
    )

    used_llm = bool(llm_obj)
    applied_changes = list(det_changes)

    if llm_obj:
        llm_phase = str(llm_obj.get("phase") or "").strip().lower()
        if llm_phase in ("exterior", "interior") and phase == "auto":
            resolved_phase = llm_phase
        lp = llm_obj.get("concept_patch") if isinstance(llm_obj.get("concept_patch"), dict) else {}
        if isinstance(lp.get("requirements"), dict):
            for k, v in lp["requirements"].items():
                if v is not None and v != "":
                    merged_req[k] = v
                    det_patch["requirements"][k] = v
        if isinstance(lp.get("exterior"), dict):
            for k, v in lp["exterior"].items():
                if v is not None and v != "":
                    merged_ext[k] = v
                    det_patch["exterior"][k] = v
        if isinstance(lp.get("interior"), dict):
            for k, v in lp["interior"].items():
                if v is not None and v != "":
                    merged_intr[k] = v
                    det_patch["interior"][k] = v
        for ch in (llm_obj.get("applied_changes_vi") or []):
            s = str(ch).strip()
            if s and s not in applied_changes:
                applied_changes.append(s)

    material_board = _build_material_board(merged_req, merged_ext, merged_intr)

    if llm_obj and str(llm_obj.get("reply_vi") or "").strip():
        reply_vi = str(llm_obj["reply_vi"]).strip()
        quick_replies = [str(x).strip() for x in (llm_obj.get("suggested_quick_replies") or []) if str(x).strip()][:3]
        next_track = str(llm_obj.get("next_recommended_track") or ("interior" if resolved_phase == "exterior" else "drawing_2d"))
    else:
        w = merged_req.get("landWidth") or 5
        l = merged_req.get("landLength") or 18
        fl = merged_req.get("floors") or 3
        st = merged_req.get("style") or "Hiện đại"
        if resolved_phase == "exterior":
            if applied_changes:
                bullet_txt = "\n".join(f"• {c}" for c in applied_changes[:5])
                reply_vi = (
                    f"Tôi đã cập nhật phương án **Ngoại thất** ({w}×{l}m · {fl} tầng · {st}) theo yêu cầu của bạn:\n"
                    f"{bullet_txt}\n\n"
                    f"Bạn có thể nhắn tiếp để đổi bất kỳ chất liệu, màu sơn, kiểu mái, hệ cửa hay phong cách nào khác — "
                    f"hoặc chuyển sang **Tư vấn Nội thất**, sang **Bản vẽ 2D & Mặt cắt kỹ thuật**, hoặc **Dựng 3D đầy đủ ngay**."
                )
            else:
                ref_note = f" từ {len(refs)} ảnh tham khảo bạn gửi" if refs else ""
                reply_vi = (
                    f"Tôi đã tiếp nhận ý tưởng **Ngoại thất**{ref_note} ({w}×{l}m · {fl} tầng · phong cách **{st}**).\n"
                    f"• Mặt tiền hiện tại: **{merged_ext.get('facadeMaterialLabel') or merged_ext.get('facadeMaterial') or 'Sơn + Lam gỗ'}**\n"
                    f"• Hệ mái: **{merged_ext.get('roofType') or 'Mái bằng hiện đại'}** · Cửa: **{merged_ext.get('doorMaterial') or 'Nhôm kính'}**\n\n"
                    f"Bạn muốn đổi chất liệu (đá travertine, gỗ óc chó, gạch bông gió...), đổi kiểu mái/màu sắc, "
                    f"hay chốt ngoại thất để chuyển sang **tư vấn Nội thất**?"
                )
            quick_replies = [
                "Đổi mặt tiền ốp đá Travertine + lam gỗ ấm",
                "Đổi sang Mái Nhật ngói xanh than, phong cách nhiệt đới",
                "Tông sơn kem ấm, cửa vòm bo cong mềm mại",
            ]
            next_track = "interior"
        else:
            if applied_changes:
                bullet_txt = "\n".join(f"• {c}" for c in applied_changes[:5])
                reply_vi = (
                    f"Tôi đã cập nhật phương án **Nội thất** đồng bộ với ngoại thất {st}:\n"
                    f"{bullet_txt}\n\n"
                    f"Bạn có thể chỉnh tiếp vật liệu gỗ, đá bếp, sofa, ánh sáng từng phòng — hoặc chuyển sang "
                    f"**Bản vẽ 2D & Mặt cắt kỹ thuật** hoặc **Dựng 3D & Đầy đủ hồ sơ thiết kế** ngay."
                )
            else:
                reply_vi = (
                    f"Bắt đầu tư vấn **Nội thất** đồng bộ với ngoại thất **{st}** ({fl} tầng · {w}×{l}m):\n"
                    f"• Tông vật liệu đề xuất: **{merged_intr.get('toneLabel') or 'Gỗ sồi sáng · Japandi'}**\n"
                    f"• Ánh sáng: **{merged_intr.get('lightingLabel') or 'Ánh sáng ấm 3000K'}**\n\n"
                    f"Bạn muốn đổi chất liệu gỗ óc chó trầm sang trọng, đá marble trắng, thêm đảo bếp hay đổi phong cách Wabi-Sabi / Indochine?"
                )
            quick_replies = [
                "Nội thất Japandi gỗ sồi sáng, sofa vải linen kem",
                "Đổi sang gỗ óc chó sang trọng, đảo bếp đá Marble trắng",
                "Phong cách Indochine ấm cúng, đèn ánh sáng vàng 3000K",
            ]
            next_track = "drawing_2d"

    if next_track not in ("interior", "drawing_2d", "build_3d"):
        next_track = "interior" if resolved_phase == "exterior" else "drawing_2d"

    resolved_room_id = detect_interior_room(user_message, room_id)
    room_label = (_INTERIOR_ROOMS.get(resolved_room_id) or _INTERIOR_ROOMS["living"])["label"]

    visual_res: dict[str, Any] = {
        "previewImageDataUrl": None,
        "previewImageRelPath": None,
        "imageProvider": "none",
        "imageEditPromptEn": "",
    }
    if generate_visual:
        visual_res = _generate_or_edit_concept_preview(
            phase=resolved_phase,
            room_id=resolved_room_id,
            user_message=user_message,
            merged_req=merged_req,
            merged_ext=merged_ext,
            merged_intr=merged_intr,
            reference_images=refs,
            base_image_data_url=base_image_data_url,
            project_dir=project_dir,
            applied_changes=applied_changes,
        )

    concept_version = {
        "id": f"cv_{resolved_phase}_{resolved_room_id if resolved_phase == 'interior' else 'ext'}_{int(time.time() * 1000)}",
        "phase": resolved_phase,
        "roomId": resolved_room_id if resolved_phase == "interior" else None,
        "roomLabel": room_label if resolved_phase == "interior" else "Ngoại thất",
        "prompt": str(user_message or "").strip()[:160],
        "summary": " · ".join(applied_changes[:2]) if applied_changes else (
            merged_intr.get("toneLabel") if resolved_phase == "interior" else merged_ext.get("facadeMaterialLabel") or merged_req.get("style") or "Phương án chuẩn"
        ),
        "imageProvider": visual_res.get("imageProvider") or "none",
        "previewImageRelPath": visual_res.get("previewImageRelPath"),
        "createdAt": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }

    if project_dir and os.path.isdir(project_dir):
        try:
            in_dir = os.path.join(os.path.abspath(project_dir), "inputs")
            os.makedirs(in_dir, exist_ok=True)
            out_json = os.path.join(in_dir, "concept_consultation.json")
            prev_doc: dict[str, Any] = {}
            if os.path.isfile(out_json):
                try:
                    with open(out_json, "r", encoding="utf-8") as rf:
                        prev_doc = json.load(rf) or {}
                except Exception:
                    prev_doc = {}
            versions_hist = list(prev_doc.get("versions") or [])
            if visual_res.get("previewImageRelPath") or applied_changes:
                versions_hist.append(concept_version)
                versions_hist = versions_hist[-12:]
            with open(out_json, "w", encoding="utf-8") as cf:
                json.dump(
                    {
                        "phase": resolved_phase,
                        "roomId": resolved_room_id,
                        "requirements": merged_req,
                        "exterior": merged_ext,
                        "interior": merged_intr,
                        "materialBoard": material_board,
                        "appliedChangesVi": applied_changes,
                        "usedLlm": used_llm,
                        "latestPreviewRelPath": visual_res.get("previewImageRelPath") or prev_doc.get("latestPreviewRelPath"),
                        "versions": versions_hist,
                    },
                    cf,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception:
            pass

    return {
        "ok": True,
        "phase": resolved_phase,
        "roomId": resolved_room_id,
        "roomLabel": room_label,
        "replyVi": reply_vi,
        "conceptPatch": {
            "requirements": det_patch["requirements"],
            "exterior": det_patch["exterior"],
            "interior": det_patch["interior"],
        },
        "mergedConcept": {
            "requirements": merged_req,
            "exterior": merged_ext,
            "interior": merged_intr,
        },
        "materialBoard": material_board,
        "appliedChangesVi": applied_changes,
        "suggestedQuickReplies": quick_replies,
        "nextRecommendedTrack": next_track,
        "usedLlm": used_llm,
        "providerInfo": provider_note,
        "previewImageDataUrl": visual_res.get("previewImageDataUrl"),
        "previewImageRelPath": visual_res.get("previewImageRelPath"),
        "imageProvider": visual_res.get("imageProvider") or "none",
        "imageEditPromptEn": visual_res.get("imageEditPromptEn") or "",
        "conceptVersion": concept_version,
    }


def render_2d_technical_section_png(
    contract: dict[str, Any] | None,
    site_width_m: float,
    site_length_m: float,
    floors: int,
    out_path: str,
    *,
    storey_height_m: float = 3.5,
    roof_type: str = "Mái bằng hiện đại",
    title: str = "Mặt cắt kỹ thuật A-A (2D Technical Section)",
) -> str:
    """Render a crisp 2D longitudinal architectural Technical Section A-A PNG with elevation markers."""
    w_m = max(3.5, float(site_width_m or 5.0))
    l_m = max(4.5, float(site_length_m or 16.0))
    fl_n = max(1, min(6, int(floors or 1)))
    sh_m = max(2.8, min(4.5, float(storey_height_m or 3.5)))
    roof_l = _norm(roof_type)
    is_sloped = any(k in roof_l for k in ("nhat", "thai", "doc", "mansard"))
    roof_h_m = 2.1 if "thai" in roof_l else (1.55 if is_sloped else 0.95)
    found_depth_m = 1.25
    total_h_m = fl_n * sh_m + roof_h_m

    W, H = 1200, 760
    img = Image.new("RGB", (W, H), (250, 248, 243))
    draw = ImageDraw.Draw(img)
    f_title = _load_font(22, bold=True)
    f_sub = _load_font(14, bold=False)
    f_lbl = _load_font(13, bold=True)
    f_dim = _load_font(12, bold=False)

    # Border & title header
    draw.rectangle([18, 18, W - 18, H - 18], outline=(48, 56, 68), width=2)
    draw.rectangle([18, 18, W - 18, 74], fill=(24, 31, 42))
    draw.text((34, 28), title, fill=(244, 217, 174), font=f_title)
    draw.text(
        (34, 54),
        f"Chiều sâu cắt dọc: {l_m:g}m · Mặt tiền: {w_m:g}m · {fl_n} tầng · Cao độ đỉnh mái: +{total_h_m:.2f}m",
        fill=(210, 218, 228),
        font=f_sub,
    )

    # Coordinate mapping: X along building depth (0 = Rear/Hậu .. l_m = Front/Mặt tiền)
    pad_l, pad_r, pad_t, pad_b = 205, 110, 115, 125
    plot_w = W - pad_l - pad_r
    plot_h = H - pad_t - pad_b
    span_z = total_h_m + found_depth_m + 0.8
    scale = min(plot_w / max(l_m, 1.0), plot_h / max(span_z, 1.0))

    draw_w = l_m * scale
    x0 = pad_l + (plot_w - draw_w) * 0.5
    ground_y = H - pad_b - (found_depth_m + 0.2) * scale

    def mx(dist_m: float) -> float:
        return x0 + dist_m * scale

    def mz(elev_m: float) -> float:
        return ground_y - elev_m * scale

    def rect(ax: float, ay: float, bx: float, by: float) -> list[float]:
        return [min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)]

    # Soil hatch band below ground line
    soil_l = mx(0) - 42
    soil_r = mx(l_m) + 56
    draw.rectangle(rect(soil_l, ground_y, soil_r, mz(-found_depth_m - 0.15)), fill=(235, 228, 215))
    for hx in range(int(soil_l + 8), int(soil_r - 4), 22):
        draw.line([(hx, ground_y + 2), (hx - 14, ground_y + 18)], fill=(192, 180, 162), width=1)
    draw.line([(soil_l - 6, ground_y), (soil_r + 6, ground_y)], fill=(45, 52, 62), width=3)

    # Foundation footings & tie beam
    foot_y_bot = mz(-found_depth_m)
    foot_y_top = mz(-0.45)
    n_cols = max(3, min(6, int(round(l_m / 4.2)) + 1))
    col_xs = [l_m * i / (n_cols - 1) for i in range(n_cols)]
    draw.rectangle(rect(mx(0), ground_y, mx(l_m), mz(-0.35)), fill=(165, 172, 180), outline=(55, 62, 72), width=2)
    for cx_m in col_xs:
        cx_px = mx(cx_m)
        fw = max(18, 0.55 * scale)
        cw = max(8, 0.16 * scale)
        draw.rectangle(rect(cx_px - cw, ground_y, cx_px + cw, foot_y_top), fill=(142, 150, 160), outline=(45, 52, 62), width=1)
        draw.polygon(
            [
                (cx_px - fw, foot_y_bot),
                (cx_px + fw, foot_y_bot),
                (cx_px + cw * 1.4, foot_y_top),
                (cx_px - cw * 1.4, foot_y_top),
            ],
            fill=(152, 160, 170),
            outline=(45, 52, 62),
        )

    # Rooms grouped by storey (from contract if available)
    rooms_all = [r for r in ((contract or {}).get("rooms") or []) if isinstance(r, dict)]
    storeys_map = (contract or {}).get("storeys") if isinstance((contract or {}).get("storeys"), dict) else {}

    def _rooms_for_floor(f_idx: int) -> list[dict[str, Any]]:
        sid = f"F{f_idx}"
        if sid in storeys_map and isinstance(storeys_map[sid], dict) and storeys_map[sid].get("rooms"):
            return [r for r in storeys_map[sid]["rooms"] if isinstance(r, dict)]
        matched = [r for r in rooms_all if str(r.get("storey_id") or "F1").upper() == sid]
        if matched:
            return matched
        if f_idx == 1:
            return [
                {"name": "Bếp & Ăn", "y_norm": 0.05, "h_norm": 0.35},
                {"name": "Cầu thang" if fl_n > 1 else "Sảnh giữa", "y_norm": 0.40, "h_norm": 0.20},
                {"name": "Phòng khách", "y_norm": 0.60, "h_norm": 0.35},
            ]
        return [
            {"name": f"Phòng ngủ sau (T{f_idx})", "y_norm": 0.05, "h_norm": 0.38},
            {"name": "Hành lang / Thang", "y_norm": 0.43, "h_norm": 0.18},
            {"name": f"Phòng ngủ trước (T{f_idx})", "y_norm": 0.61, "h_norm": 0.34},
        ]

    slab_thk = 0.18
    wall_px = max(6, int(round(0.22 * scale)))

    # Draw each floor volume, room partitions, glazing, and stair flights
    for f_idx in range(1, fl_n + 1):
        z_bot = (f_idx - 1) * sh_m
        z_top = f_idx * sh_m
        y_bot = mz(z_bot)
        y_top = mz(z_top)

        # Interior background fill
        draw.rectangle([mx(0), y_top, mx(l_m), y_bot], fill=(246, 242, 234), outline=(58, 66, 78), width=2)

        # Floor / ceiling slab (concrete dark tone)
        slab_px = max(5, int(round(slab_thk * scale)))
        draw.rectangle([mx(0) - 2, y_top, mx(l_m) + 2, y_top + slab_px], fill=(120, 128, 138), outline=(40, 48, 58), width=1)

        # Cut exterior walls (left = Rear, right = Front)
        draw.rectangle([mx(0), y_top, mx(0) + wall_px, y_bot], fill=(95, 102, 112), outline=(35, 42, 52), width=1)
        draw.rectangle([mx(l_m) - wall_px, y_top, mx(l_m), y_bot], fill=(95, 102, 112), outline=(35, 42, 52), width=1)

        # Front facade glazing opening cutout
        win_y0 = mz(z_bot + 0.45 if f_idx == 1 else z_bot + 0.75)
        win_y1 = mz(z_top - 0.55)
        draw.rectangle([mx(l_m) - wall_px - 1, win_y1, mx(l_m) + 1, win_y0], fill=(186, 219, 235), outline=(42, 92, 128), width=2)

        # Balcony cantilever on upper storeys
        if f_idx >= 2:
            balc_ext = min(1.3, l_m * 0.12)
            draw.rectangle([mx(l_m), y_bot - slab_px, mx(l_m + balc_ext), y_bot], fill=(132, 140, 150), outline=(45, 52, 62), width=1)
            draw.rectangle([mx(l_m + balc_ext) - 4, mz(z_bot + 1.05), mx(l_m + balc_ext), y_bot - slab_px], fill=(150, 200, 224), outline=(42, 92, 128), width=1)

        # Room divisions + labels
        fl_rooms = _rooms_for_floor(f_idx)
        seen_xs: list[float] = []
        for rm in fl_rooms[:5]:
            yn = max(0.0, min(0.95, float(rm.get("y_norm") or 0.0)))
            hn = max(0.08, min(1.0 - yn, float(rm.get("h_norm") or 0.25)))
            rx0 = mx(yn * l_m)
            rx1 = mx((yn + hn) * l_m)
            if rx0 > mx(0.4) and all(abs(rx0 - sx) > 22 for sx in seen_xs):
                draw.line([(rx0, y_top + slab_px), (rx0, y_bot)], fill=(120, 126, 134), width=2)
                seen_xs.append(rx0)
            lbl = str(rm.get("name") or "").strip()[:22]
            if lbl and (rx1 - rx0) > 48:
                draw.text((0.5 * (rx0 + rx1) - min(len(lbl) * 3.2, (rx1 - rx0) * 0.42), 0.5 * (y_top + y_bot) - 7), lbl, fill=(44, 52, 64), font=f_dim)

        # Staircase zig-zag cut when multi-storey
        if fl_n > 1 and f_idx < fl_n:
            st_x0 = mx(l_m * 0.42)
            st_x1 = mx(l_m * 0.58)
            steps = 8
            pts = []
            for k in range(steps):
                sx_a = st_x0 + (st_x1 - st_x0) * (k / steps)
                sx_b = st_x0 + (st_x1 - st_x0) * ((k + 1) / steps)
                sy_a = y_bot - (y_bot - y_top) * (k / steps)
                sy_b = y_bot - (y_bot - y_top) * ((k + 1) / steps)
                pts.extend([(sx_a, sy_a), (sx_a, sy_b), (sx_b, sy_b)])
            if len(pts) >= 2:
                draw.line(pts, fill=(148, 102, 54), width=2)

    # Roof profile
    roof_base_y = mz(fl_n * sh_m)
    roof_peak_y = mz(total_h_m)
    if is_sloped:
        eave = min(0.75, l_m * 0.08) * scale
        draw.polygon(
            [
                (mx(0) - eave, roof_base_y),
                (mx(l_m * 0.5), roof_peak_y),
                (mx(l_m) + eave, roof_base_y),
            ],
            fill=(88, 100, 116),
            outline=(38, 46, 58),
        )
    else:
        draw.rectangle([mx(0), roof_peak_y, mx(0) + wall_px, roof_base_y], fill=(110, 118, 128), outline=(42, 50, 60), width=1)
        draw.rectangle([mx(l_m) - wall_px, roof_peak_y, mx(l_m), roof_base_y], fill=(110, 118, 128), outline=(42, 50, 60), width=1)
        draw.line([(mx(0), roof_peak_y), (mx(l_m), roof_peak_y)], fill=(70, 78, 90), width=2)

    # Elevation markers on the left
    dim_x = pad_l - 22
    draw.line([(dim_x, mz(-found_depth_m)), (dim_x, roof_peak_y)], fill=(72, 86, 106), width=1)
    levels = [(-found_depth_m, f"-{found_depth_m:.2f}m (Móng)"), (0.0, "±0.00m (Cốt nền)")]
    for f_idx in range(1, fl_n + 1):
        z_v = f_idx * sh_m
        levels.append((z_v, f"+{z_v:.2f}m (Sàn T{f_idx + 1})" if f_idx < fl_n else f"+{z_v:.2f}m (Sàn mái)"))
    levels.append((total_h_m, f"+{total_h_m:.2f}m (Đỉnh mái)"))

    for z_val, z_lbl in levels:
        py = mz(z_val)
        draw.line([(dim_x - 8, py), (mx(0) - 6, py)], fill=(140, 152, 168), width=1)
        draw.polygon([(dim_x - 6, py - 5), (dim_x + 4, py - 5), (dim_x - 1, py)], fill=(42, 92, 138))
        draw.text((30, py - 8), z_lbl, fill=(36, 46, 60), font=f_dim)

    # Horizontal overall dimension at bottom
    by = H - 56
    draw.line([(mx(0), by), (mx(l_m), by)], fill=(42, 92, 138), width=2)
    draw.line([(mx(0), by - 8), (mx(0), by + 8)], fill=(42, 92, 138), width=2)
    draw.line([(mx(l_m), by - 8), (mx(l_m), by + 8)], fill=(42, 92, 138), width=2)
    draw.text((mx(0) + 4, by - 22), "HẬU (0.0m)", fill=(90, 96, 106), font=f_dim)
    draw.text((mx(l_m) - 96, by - 22), f"MẶT TIỀN ({l_m:g}m)", fill=(90, 96, 106), font=f_dim)
    draw.text((mx(l_m * 0.5) - 68, by + 6), f"TỔNG CHIỀU SÂU = {l_m:.2f} m", fill=(32, 74, 112), font=f_lbl)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path, "PNG")
    return os.path.abspath(out_path)
