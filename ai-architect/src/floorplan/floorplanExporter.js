/**
 * Stage 04 — Architectural CAD Export Engine (SVG, PDF, DXF)
 *
 * Pure client-side real format exporters operating directly on floorplanModel geometry:
 *  - SVG: Standalone white-paper CAD vector drawing with title block, scale & dimensions
 *  - DXF: Real AutoCAD R12 ASCII DXF with architectural layers (WALLS, DOORS, WINDOWS, STAIRS, etc.)
 *  - PDF: Real PDF 1.4 binary embedding high-DPI rasterized CAD sheet (preserves full Vietnamese Unicode!)
 *
 * NOTE: Intentionally does NOT fake .dwg files by renaming extensions.
 */

import { computeFloorplanMetrics, getOpeningGeometry, round2 } from './floorplanModel.js';

function escapeXml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 2500);
}

/**
 * Generates a pristine standalone white-sheet architectural CAD SVG string for export (SVG / PDF).
 */
export function buildStandaloneCadSvg(fp, floorNumber, { projectTitle = 'AI Architect', projectCode = 'ARC-001', innerSvgMarkup = '' } = {}) {
  const W = fp?.buildingWidth || 5;
  const L = fp?.buildingLength || 15;
  const PX_PER_M = 46;
  const Wpx = W * PX_PER_M;
  const Lpx = L * PX_PER_M;
  const padL = 96;
  const padR = 96;
  const padT = 84;
  const padB = 112;
  const totalW = Math.round(Wpx + padL + padR);
  const totalH = Math.round(Lpx + padT + padB);
  const floor = fp?.floors?.find((f) => f.floorNumber === floorNumber) || fp?.floors?.[0];
  const metrics = computeFloorplanMetrics(fp);

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${totalW}" height="${totalH}" viewBox="${-padL} ${-padT} ${totalW} ${totalH}">
  <style>
    text { font-family: 'Manrope', 'Inter', 'Helvetica Neue', Arial, sans-serif; }
  </style>
  <rect x="${-padL}" y="${-padT}" width="${totalW}" height="${totalH}" fill="#FFFFFF"/>
  <rect x="${-padL + 10}" y="${-padT + 10}" width="${totalW - 20}" height="${totalH - 20}" fill="none" stroke="#1F242B" stroke-width="1.2"/>
  <rect x="${-padL + 14}" y="${-padT + 14}" width="${totalW - 28}" height="${totalH - 28}" fill="none" stroke="#CBD5E1" stroke-width="0.7"/>
  ${innerSvgMarkup}
  <!-- Architectural Title Block -->
  <g transform="translate(${-padL + 18}, ${Lpx + padB - 66})">
    <rect x="0" y="0" width="${totalW - 36}" height="46" fill="#F8FAFC" stroke="#1F242B" stroke-width="1"/>
    <text x="12" y="18" fill="#111827" font-size="11.5" font-weight="700">MẶT BẰNG KIẾN TRÚC · ${escapeXml(floor?.name || `Tầng ${floorNumber}`)} — ${escapeXml(projectTitle)}</text>
    <text x="12" y="34" fill="#475569" font-size="9.5" font-weight="500">Khu đất: ${W.toFixed(2)}m × ${L.toFixed(2)}m · Diện tích tầng: ${round2(W * L)} m² · Tổng sàn ${fp?.floors?.length || 1} tầng: ${metrics.totalGFA} m² · Mã HS: ${escapeXml(projectCode)} · Tỷ lệ 1:100</text>
  </g>
</svg>`;
}

/**
 * Exports clean architectural 2D CAD SVG file.
 */
export function exportFloorplanSvg(fp, floorNumber, meta = {}) {
  const svgText = buildStandaloneCadSvg(fp, floorNumber, meta);
  const blob = new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' });
  const code = (meta.projectCode || 'ARC').replace(/[^a-zA-Z0-9_-]/g, '');
  triggerBlobDownload(blob, `MatBang2D_Tang${floorNumber}_${code}.svg`);
  return { ok: true, format: 'SVG', bytes: blob.size };
}

/**
 * Generates a real, valid AutoCAD R12 ASCII DXF file directly from floorplan geometric primitives.
 * Coordinates are exported in millimeters (1m = 1000mm) with Y flipped to standard CAD Cartesian (+Y up).
 */
export function generateFloorplanDxfString(fp, floorNumber) {
  const floor = fp?.floors?.find((f) => f.floorNumber === floorNumber) || fp?.floors?.[0];
  if (!floor) return '';
  const W = fp.buildingWidth || 5;
  const L = fp.buildingLength || 15;
  const toX = (m) => round2(m * 1000);
  const toY = (m) => round2((L - m) * 1000);

  const lines = [
    '0', 'SECTION',
    '2', 'HEADER',
    '9', '$ACADVER', '1', 'AC1009',
    '9', '$INSUNITS', '70', '4',
    '0', 'ENDSEC',
    '0', 'SECTION',
    '2', 'TABLES',
    '0', 'TABLE', '2', 'LAYER', '70', '9',
  ];

  const dxfLayers = [
    ['BOUNDARY', 8],
    ['WALLS', 7],
    ['ROOMS', 252],
    ['DOORS', 30],
    ['WINDOWS', 4],
    ['STAIRS', 3],
    ['SKYLIGHT', 5],
    ['FURNITURE', 9],
    ['DIMENSIONS', 1],
    ['NOTES', 7],
  ];
  dxfLayers.forEach(([name, color]) => {
    lines.push('0', 'LAYER', '2', name, '70', '0', '62', String(color), '6', 'CONTINUOUS');
  });
  lines.push('0', 'ENDTAB', '0', 'ENDSEC');

  lines.push('0', 'SECTION', '2', 'ENTITIES');

  const addLine = (layer, x1, y1, x2, y2) => {
    lines.push(
      '0', 'LINE',
      '8', layer,
      '10', String(toX(x1)),
      '20', String(toY(y1)),
      '30', '0',
      '11', String(toX(x2)),
      '21', String(toY(y2)),
      '31', '0'
    );
  };

  const addRect = (layer, x, y, w, h) => {
    addLine(layer, x, y, x + w, y);
    addLine(layer, x + w, y, x + w, y + h);
    addLine(layer, x + w, y + h, x, y + h);
    addLine(layer, x, y + h, x, y);
  };

  const addCircle = (layer, cx, cy, r) => {
    lines.push(
      '0', 'CIRCLE',
      '8', layer,
      '10', String(toX(cx)),
      '20', String(toY(cy)),
      '30', '0',
      '40', String(round2(r * 1000))
    );
  };

  const addText = (layer, x, y, heightMm, text) => {
    // Strip diacritics slightly only if needed for R12 ASCII safety, keep readable label
    const safe = String(text || '').replace(/[\r\n]+/g, ' ');
    lines.push(
      '0', 'TEXT',
      '8', layer,
      '10', String(toX(x)),
      '20', String(toY(y)),
      '30', '0',
      '40', String(heightMm),
      '1', safe
    );
  };

  // 1. Site Boundary
  addRect('BOUNDARY', 0, 0, W, L);

  // 2. Walls (double-line architectural thickness)
  (floor.walls || []).forEach((w) => {
    const dx = w.x2 - w.x1;
    const dy = w.y2 - w.y1;
    const len = Math.hypot(dx, dy);
    if (len < 0.05) return;
    const nx = (-dy / len) * (w.thickness / 2);
    const ny = (dx / len) * (w.thickness / 2);
    addLine('WALLS', w.x1 + nx, w.y1 + ny, w.x2 + nx, w.y2 + ny);
    addLine('WALLS', w.x1 - nx, w.y1 - ny, w.x2 - nx, w.y2 - ny);
    addLine('WALLS', w.x1 + nx, w.y1 + ny, w.x1 - nx, w.y1 - ny);
    addLine('WALLS', w.x2 + nx, w.y2 + ny, w.x2 - nx, w.y2 - ny);
  });

  // 3. Rooms + area labels
  (floor.rooms || []).forEach((r) => {
    addRect('ROOMS', r.x, r.y, r.w, r.h);
    const area = round2(r.w * r.h);
    addText('NOTES', r.x + r.w * 0.15, r.y + r.h * 0.48, 180, `${r.name} (${area} m2)`);
  });

  // 4. Doors & Windows
  (floor.openings || []).forEach((op) => {
    const g = getOpeningGeometry(op, floor.walls || []);
    if (!g) return;
    const layer = op.kind === 'window' ? 'WINDOWS' : 'DOORS';
    addLine(layer, g.x1, g.y1, g.x2, g.y2);
    if (op.kind === 'door') {
      const leafX = g.x1 + g.nx * op.width * ((op.swingSide || 1) >= 0 ? 1 : -1);
      const leafY = g.y1 + g.ny * op.width * ((op.swingSide || 1) >= 0 ? 1 : -1);
      addLine('DOORS', g.x1, g.y1, leafX, leafY);
    }
  });

  // 5. Stairs
  (floor.stairs || []).forEach((st) => {
    addRect('STAIRS', st.x, st.y, st.w, st.h);
    const steps = 9;
    for (let i = 1; i < steps; i += 1) {
      const sy = st.y + (st.h / steps) * i;
      addLine('STAIRS', st.x, sy, st.x + st.w, sy);
    }
  });

  // 6. Skylights (Giếng trời)
  (floor.skylights || []).forEach((sk) => {
    addRect('SKYLIGHT', sk.x, sk.y, sk.w, sk.h);
    addLine('SKYLIGHT', sk.x, sk.y, sk.x + sk.w, sk.y + sk.h);
    addLine('SKYLIGHT', sk.x + sk.w, sk.y, sk.x, sk.y + sk.h);
  });

  // 7. Furniture & Plants
  (floor.furniture || []).forEach((item) => {
    addRect('FURNITURE', item.x, item.y, item.w, item.h);
  });
  (floor.plants || []).forEach((pl) => {
    addCircle('FURNITURE', pl.x, pl.y, pl.r);
  });

  // 8. Overall Dimensions
  addLine('DIMENSIONS', 0, -0.6, W, -0.6);
  addText('DIMENSIONS', W * 0.42, -0.85, 180, `${W.toFixed(2)} m`);
  addLine('DIMENSIONS', -0.6, 0, -0.6, L);
  addText('DIMENSIONS', -1.4, L * 0.5, 180, `${L.toFixed(2)} m`);

  (floor.dimensions || []).forEach((d) => {
    addLine('DIMENSIONS', d.x1, d.y1, d.x2, d.y2);
    const dist = round2(Math.hypot(d.x2 - d.x1, d.y2 - d.y1));
    addText('DIMENSIONS', (d.x1 + d.x2) / 2, (d.y1 + d.y2) / 2, 160, `${dist} m`);
  });

  lines.push('0', 'ENDSEC', '0', 'EOF');
  return lines.join('\r\n');
}

export function exportFloorplanDxf(fp, floorNumber, meta = {}) {
  const dxf = generateFloorplanDxfString(fp, floorNumber);
  const blob = new Blob([dxf], { type: 'application/dxf;charset=utf-8' });
  const code = (meta.projectCode || 'ARC').replace(/[^a-zA-Z0-9_-]/g, '');
  triggerBlobDownload(blob, `MatBang2D_Tang${floorNumber}_${code}.dxf`);
  return { ok: true, format: 'DXF', bytes: blob.size };
}

/**
 * Wraps raw JPEG bytes into a genuine single-page PDF 1.4 binary (A4 Landscape/Portrait auto-fit).
 */
function buildPdfFromJpegBytes(jpegBytes, imgW, imgH) {
  const isLandscape = imgW >= imgH;
  const pageW = isLandscape ? 842 : 595;
  const pageH = isLandscape ? 595 : 842;
  const margin = 24;
  const scale = Math.min((pageW - margin * 2) / imgW, (pageH - margin * 2) / imgH);
  const drawW = round2(imgW * scale);
  const drawH = round2(imgH * scale);
  const drawX = round2((pageW - drawW) / 2);
  const drawY = round2((pageH - drawH) / 2);

  const enc = new TextEncoder();
  const chunks = [];
  const offsets = [0];
  let byteLen = 0;

  const pushStr = (s) => {
    const b = enc.encode(s);
    chunks.push(b);
    byteLen += b.length;
  };
  const pushBytes = (b) => {
    chunks.push(b);
    byteLen += b.length;
  };
  const startObj = (num) => {
    offsets[num] = byteLen;
    pushStr(`${num} 0 obj\n`);
  };

  pushStr('%PDF-1.4\n%\xFF\xFF\xFF\xFF\n');

  startObj(1);
  pushStr('<< /Type /Catalog /Pages 2 0 R >>\nendobj\n');

  startObj(2);
  pushStr('<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n');

  startObj(3);
  pushStr(
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n`
  );

  startObj(4);
  pushStr(
    `<< /Type /XObject /Subtype /Image /Width ${imgW} /Height ${imgH} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpegBytes.length} >>\nstream\n`
  );
  pushBytes(jpegBytes);
  pushStr('\nendstream\nendobj\n');

  const contentStream = `q\n${drawW} 0 0 ${drawH} ${drawX} ${drawY} cm\n/Im0 Do\nQ\n`;
  startObj(5);
  pushStr(`<< /Length ${contentStream.length} >>\nstream\n${contentStream}endstream\nendobj\n`);

  const xrefPos = byteLen;
  pushStr('xref\n0 6\n0000000000 65535 f \n');
  for (let i = 1; i <= 5; i += 1) {
    pushStr(`${String(offsets[i]).padStart(10, '0')} 00000 n \n`);
  }
  pushStr(`trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF`);

  return new Blob(chunks, { type: 'application/pdf' });
}

/**
 * Exports a real, high-DPI architectural PDF sheet from the standalone CAD SVG.
 */
export async function exportFloorplanPdf(fp, floorNumber, meta = {}) {
  const svgText = buildStandaloneCadSvg(fp, floorNumber, meta);
  const svgBlob = new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' });
  const svgUrl = URL.createObjectURL(svgBlob);

  try {
    const img = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = reject;
      el.src = svgUrl;
    });

    const scale = 2;
    const canvasW = Math.min(2400, Math.max(800, Math.round(img.naturalWidth * scale)));
    const canvasH = Math.min(2400, Math.max(800, Math.round(img.naturalHeight * scale)));
    const canvas = document.createElement('canvas');
    canvas.width = canvasW;
    canvas.height = canvasH;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, canvasW, canvasH);
    ctx.drawImage(img, 0, 0, canvasW, canvasH);

    const dataUrl = canvas.toDataURL('image/jpeg', 0.94);
    const base64 = dataUrl.split(',')[1] || '';
    const binStr = atob(base64);
    const jpegBytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i += 1) {
      jpegBytes[i] = binStr.charCodeAt(i);
    }

    const pdfBlob = buildPdfFromJpegBytes(jpegBytes, canvasW, canvasH);
    const code = (meta.projectCode || 'ARC').replace(/[^a-zA-Z0-9_-]/g, '');
    triggerBlobDownload(pdfBlob, `MatBang2D_Tang${floorNumber}_${code}.pdf`);
    return { ok: true, format: 'PDF', bytes: pdfBlob.size };
  } finally {
    URL.revokeObjectURL(svgUrl);
  }
}
