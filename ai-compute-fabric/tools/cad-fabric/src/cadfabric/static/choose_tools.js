// Modular 3D editor helpers for /choose: wall-constrained opening drag, multi-select group move/align, cross-storey copy/paste.

export function openingAxis(op) {
  if (!op || !Array.isArray(op.wall_p1) || !Array.isArray(op.wall_p2)) return null;
  const x1 = Number(op.wall_p1[0]) || 0, y1 = Number(op.wall_p1[1]) || 0;
  const x2 = Number(op.wall_p2[0]) || 0, y2 = Number(op.wall_p2[1]) || 0;
  const len = Number(op.wall_len_mm) || Math.hypot(x2 - x1, y2 - y1);
  if (!(len > 1)) return null;
  return { x1, y1, x2, y2, len, ux: (x2 - x1) / len, uy: (y2 - y1) / len };
}

export function canSlideOpening(op) {
  const ax = openingAxis(op);
  if (!ax) return false;
  const w = Number(op.width_mm) || 900;
  return ax.len > w + 200;
}

export function resolveOpeningSlide(op, rawDx, rawDy, floorZ, snapOn = true) {
  const ax = openingAxis(op);
  if (!ax) return { dx: 0, dy: 0, dz: 0, drot: 0, newOffset: Number(op && op.offset_mm) || 0, guides: [] };
  const w = Number(op.width_mm) || 900;
  const curOff = Number(op.offset_mm) || 0;
  const proj = rawDx * ax.ux + rawDy * ax.uy;
  const lo = 100;
  const hi = Math.max(lo, Math.round(ax.len - w - 100));
  const step = snapOn ? 10 : 1;
  const snapped = Math.round((curOff + proj) / step) * step;
  const newOffset = Math.min(hi, Math.max(lo, snapped));
  const deltaOff = newOffset - curOff;
  const dx = Math.round(deltaOff * ax.ux);
  const dy = Math.round(deltaOff * ax.uy);
  const z = (Number(floorZ) || 0) + 120;
  return {
    dx,
    dy,
    dz: 0,
    drot: 0,
    newOffset,
    distEnd: Math.max(0, Math.round(ax.len - w - newOffset)),
    guides: [{ x1: ax.x1, y1: ax.y1, x2: ax.x2, y2: ax.y2, z, color: "#10b981" }],
  };
}

export function openingOffsetDelta(op) {
  if (!op || op.base_offset_mm === undefined) return null;
  const ax = openingAxis(op);
  if (!ax) return null;
  const delta = Number(op.offset_mm || 0) - Number(op.base_offset_mm || 0);
  if (!delta) return null;
  return { dx: Math.round(delta * ax.ux), dy: Math.round(delta * ax.uy), dz: 0, drot: 0 };
}

export function clampToLot(lotMm, x, y) {
  const lx = Array.isArray(lotMm) ? Number(lotMm[0]) || 0 : 0;
  const ly = Array.isArray(lotMm) ? Number(lotMm[1]) || 0 : 0;
  return [
    lx > 400 ? Math.min(lx - 200, Math.max(200, Math.round(x))) : Math.round(x),
    ly > 400 ? Math.min(ly - 200, Math.max(200, Math.round(y))) : Math.round(y),
  ];
}

export async function applyCombinedProposals(api, rev, by, specs, label, findAny) {
  if (!specs.length) return { ok: false, error: "không có thao tác nào" };
  const proposals = await Promise.all(specs.map((b) => api("/api/arch/furnish/propose", Object.assign({ rev, quick: true }, b))));
  const ops = [];
  let deltaVnd = 0;
  const warnings = [];
  for (const r of proposals) {
    const d = r && r.d;
    const pv = (d && d.preview) || {};
    if (!r || !r.ok || !d || d.ok === false || (pv.errors && pv.errors.length)) {
      const err = (d && d.error) || (pv.errors && pv.errors.map((e) => e.error).join("; ")) || "thay đổi không hợp lệ";
      return { ok: false, error: err };
    }
    for (const op of (d.patch && d.patch.operations) || []) ops.push(op);
    deltaVnd += Number(d.price_delta_vnd || 0);
    for (const w of pv.warnings || []) warnings.push(w.text || w);
  }
  if (!ops.length) return { ok: false, error: "không có thay đổi nào" };
  const addRes = await api("/api/arch/basket/add", {
    rev,
    patch: { operations: ops, note: label },
    label,
    by,
    price_delta_vnd: Math.round(deltaVnd),
  });
  if (!addRes.ok || (addRes.d && addRes.d.error)) {
    return { ok: false, error: (addRes.d && addRes.d.error) || "không lưu được bản nháp" };
  }
  return { ok: true, last: addRes.d && addRes.d.last, warnings, count: ops.length };
}

export function multiBarHtml(multiIds, clipItems, activeStoreyName, esc) {
  const n = multiIds.length;
  const hasClip = Array.isArray(clipItems) && clipItems.length > 0;
  if (n < 2 && !hasClip) return "";
  const clipNote = hasClip ? `<button id="mpaste" title="Dán ${clipItems.length} món sang ${esc(activeStoreyName || "tầng này")} (Ctrl+V)">📌 Dán ${clipItems.length} món sang ${esc(activeStoreyName || "tầng này")}</button>` : "";
  if (n < 2) {
    return `<div class="selbar" id="mbar"><b>📋 Đã chép ${clipItems.length} món</b>${clipNote}</div>`;
  }
  return `<div class="selbar" id="mbar"><b>☑️ Đã chọn ${n} món</b>` +
    `<button id="malx" title="Căn thẳng hàng theo trục X">⇔ Căn X</button>` +
    `<button id="maly" title="Căn thẳng hàng theo trục Y">⇕ Căn Y</button>` +
    `<button id="mcopy" title="Sao chép nhóm món (Ctrl+C)">📋 Chép</button>` +
    clipNote +
    `<button id="mclear" title="Bỏ chọn nhóm">✕</button></div>`;
}
