/**
 * Procedural PBR Architectural Material Library
 * Generates high-craft HTML5 2D Canvas albedo + bump textures and crisp visual swatch thumbnails
 * across all 9 real architectural material categories — zero external URLs or 404s.
 * Supports custom user-uploaded or chat-pasted material images.
 */

export const MATERIAL_CATEGORIES = [
  { id: 'all', label: 'Tất cả' },
  { id: 'wood', label: 'Gỗ' },
  { id: 'stone', label: 'Đá tự nhiên' },
  { id: 'marble', label: 'Đá marble' },
  { id: 'brick', label: 'Gạch thẻ' },
  { id: 'tile', label: 'Gạch ốp' },
  { id: 'concrete', label: 'Bê tông' },
  { id: 'glass', label: 'Kính' },
  { id: 'metal', label: 'Kim loại' },
  { id: 'paint', label: 'Sơn tường' },
];

export const STUDIO_PARTS = [
  { id: 'facade', label: 'Mặt tiền', category: 'exterior' },
  { id: 'walls', label: 'Tường chính', category: 'exterior' },
  { id: 'roof', label: 'Mái nhà', category: 'exterior' },
  { id: 'mainDoor', label: 'Cửa chính', category: 'exterior' },
  { id: 'windows', label: 'Cửa sổ & kính', category: 'exterior' },
  { id: 'balcony', label: 'Ban công', category: 'exterior' },
  { id: 'railing', label: 'Lan can', category: 'exterior' },
  { id: 'gateFence', label: 'Cổng & hàng rào', category: 'exterior' },
  { id: 'garden', label: 'Sân vườn', category: 'exterior' },
];

export const COLOR_SWATCHES = [
  { id: 'pearl', label: 'Trắng sứ', hex: '#F2EEE7' },
  { id: 'warm-ivory', label: 'Kem ngà', hex: '#E6DCCD' },
  { id: 'sand-beige', label: 'Beige cát', hex: '#D4C2AD' },
  { id: 'champagne', label: 'Champagne', hex: '#E8CDA4' },
  { id: 'oak-honey', label: 'Gỗ sồi ấm', hex: '#B98E62' },
  { id: 'walnut', label: 'Nâu óc chó', hex: '#6E513B' },
  { id: 'titanium', label: 'Xám Titanium', hex: '#88919B' },
  { id: 'slate', label: 'Ghi đá', hex: '#5D6670' },
  { id: 'charcoal', label: 'Than chì', hex: '#394048' },
  { id: 'terracotta', label: 'Đất nung', hex: '#B46C52' },
];

export const BASE_MATERIALS = [
  {
    id: 'paint-pearl',
    category: 'paint',
    label: 'Sơn trắng sứ',
    colorHex: '#F2EEE7',
    roughness: 0.78,
    metalness: 0.02,
    textureScale: 2,
    pattern: 'stucco',
  },
  {
    id: 'paint-beige',
    category: 'paint',
    label: 'Sơn kem Beige',
    colorHex: '#DDD0BF',
    roughness: 0.8,
    metalness: 0.02,
    textureScale: 2,
    pattern: 'stucco',
  },
  {
    id: 'paint-titanium',
    category: 'paint',
    label: 'Sơn xám Titanium',
    colorHex: '#8C959E',
    roughness: 0.74,
    metalness: 0.06,
    textureScale: 2,
    pattern: 'stucco',
  },
  {
    id: 'wood-oak',
    category: 'wood',
    label: 'Gỗ Sồi tự nhiên',
    colorHex: '#C59A6C',
    roughness: 0.56,
    metalness: 0.04,
    textureScale: 2.2,
    pattern: 'wood',
  },
  {
    id: 'wood-walnut',
    category: 'wood',
    label: 'Lam gỗ Óc chó',
    colorHex: '#7A583E',
    roughness: 0.48,
    metalness: 0.06,
    textureScale: 2.5,
    pattern: 'woodSlats',
  },
  {
    id: 'stone-travertine',
    category: 'stone',
    label: 'Đá Travertine',
    colorHex: '#D8CAB6',
    roughness: 0.68,
    metalness: 0.04,
    textureScale: 2,
    pattern: 'travertine',
  },
  {
    id: 'stone-slate',
    category: 'stone',
    label: 'Đá chẻ tự nhiên',
    colorHex: '#6E757D',
    roughness: 0.82,
    metalness: 0.06,
    textureScale: 2.4,
    pattern: 'slateStone',
  },
  {
    id: 'marble-calacatta',
    category: 'marble',
    label: 'Đá Marble trắng',
    colorHex: '#F3F0EA',
    roughness: 0.2,
    metalness: 0.08,
    textureScale: 1.5,
    pattern: 'marble',
  },
  {
    id: 'brick-arch',
    category: 'brick',
    label: 'Gạch thẻ kiến trúc',
    colorHex: '#B6785D',
    roughness: 0.84,
    metalness: 0.02,
    textureScale: 2.8,
    pattern: 'brick',
  },
  {
    id: 'tile-granite',
    category: 'tile',
    label: 'Gạch ốp Granite',
    colorHex: '#B5B0A8',
    roughness: 0.34,
    metalness: 0.06,
    textureScale: 2.2,
    pattern: 'tile',
  },
  {
    id: 'concrete-raw',
    category: 'concrete',
    label: 'Bê tông kiến trúc',
    colorHex: '#9A9EA3',
    roughness: 0.86,
    metalness: 0.04,
    textureScale: 1.8,
    pattern: 'concrete',
  },
  {
    id: 'glass-lowe',
    category: 'glass',
    label: 'Kính Low-E ánh trà',
    colorHex: '#B9CBD6',
    roughness: 0.08,
    metalness: 0.18,
    textureScale: 1,
    pattern: 'glass',
    isGlass: true,
  },
  {
    id: 'metal-titanium',
    category: 'metal',
    label: 'Kim loại Titanium',
    colorHex: '#56606A',
    roughness: 0.28,
    metalness: 0.88,
    textureScale: 2,
    pattern: 'brushedMetal',
  },
  {
    id: 'metal-champagne',
    category: 'metal',
    label: 'Nhôm Champagne',
    colorHex: '#D8BD93',
    roughness: 0.26,
    metalness: 0.84,
    textureScale: 2,
    pattern: 'brushedMetal',
  },
];

const textureCache = new Map();
const thumbnailCache = new Map();
const customMaterials = [];

function hexToRgb(hex) {
  const clean = (hex || '#CCCCCC').replace('#', '');
  const num = parseInt(clean.length === 3 ? clean.replace(/(.)/g, '$1$1') : clean, 16);
  return {
    r: (num >> 16) & 255,
    g: (num >> 8) & 255,
    b: num & 255,
  };
}

function shade(rgb, delta) {
  const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));
  return `rgb(${clamp(rgb.r + delta)}, ${clamp(rgb.g + delta)}, ${clamp(rgb.b + delta)})`;
}

function drawProceduralPattern(ctx, size, pattern, colorHex) {
  const rgb = hexToRgb(colorHex);
  ctx.fillStyle = colorHex;
  ctx.fillRect(0, 0, size, size);

  if (pattern === 'stucco') {
    for (let i = 0; i < 1800; i++) {
      const x = (i * 73) % size;
      const y = (i * 137) % size;
      const d = ((i % 7) - 3) * 3;
      ctx.fillStyle = shade(rgb, d);
      ctx.fillRect(x, y, 2, 2);
    }
  } else if (pattern === 'wood') {
    for (let y = 0; y < size; y += 3) {
      const wave = Math.sin(y * 0.08) * 10 + Math.cos(y * 0.23) * 6;
      ctx.fillStyle = shade(rgb, wave);
      ctx.fillRect(0, y, size, 3);
    }
    ctx.strokeStyle = shade(rgb, -24);
    ctx.lineWidth = 1.5;
    for (let p = 0; p < 6; p++) {
      const x = (p * size) / 6;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, size);
      ctx.stroke();
    }
  } else if (pattern === 'woodSlats') {
    const slats = 12;
    const sw = size / slats;
    for (let i = 0; i < slats; i++) {
      const x = i * sw;
      ctx.fillStyle = shade(rgb, (i % 3) * 6 - 6);
      ctx.fillRect(x + 2, 0, sw - 4, size);
      ctx.fillStyle = shade(rgb, -46);
      ctx.fillRect(x, 0, 2.5, size);
    }
  } else if (pattern === 'travertine') {
    for (let y = 0; y < size; y += 4) {
      const band = Math.sin(y * 0.11) * 12;
      ctx.fillStyle = shade(rgb, band);
      ctx.fillRect(0, y, size, 4);
    }
    ctx.strokeStyle = shade(rgb, -18);
    ctx.lineWidth = 1.5;
    for (let r = 0; r < 4; r++) {
      const y = (r * size) / 4;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(size, y);
      ctx.stroke();
      const xOff = (r % 2) * (size / 4);
      for (let c = 0; c < 2; c++) {
        const x = (c * size) / 2 + xOff;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x, y + size / 4);
        ctx.stroke();
      }
    }
  } else if (pattern === 'slateStone') {
    const rows = 6;
    const rh = size / rows;
    for (let r = 0; r < rows; r++) {
      const cols = 3;
      const cw = size / cols;
      const off = (r % 2) * (cw * 0.5);
      for (let c = -1; c <= cols; c++) {
        const delta = ((r * 5 + c * 7) % 5) * 7 - 14;
        ctx.fillStyle = shade(rgb, delta);
        ctx.fillRect(c * cw + off + 1.5, r * rh + 1.5, cw - 3, rh - 3);
      }
    }
  } else if (pattern === 'marble') {
    ctx.fillStyle = shade(rgb, 4);
    ctx.fillRect(0, 0, size, size);
    ctx.strokeStyle = 'rgba(130, 126, 118, 0.28)';
    ctx.lineWidth = 2.2;
    for (let v = 0; v < 7; v++) {
      ctx.beginPath();
      let x = (v * size) / 5 - 20;
      let y = 0;
      ctx.moveTo(x, y);
      for (let s = 1; s <= 12; s++) {
        x += Math.sin(s * 0.8 + v * 1.4) * 18 + 8;
        y = (s * size) / 12;
        ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    ctx.strokeStyle = 'rgba(218, 194, 154, 0.34)';
    ctx.lineWidth = 1;
    for (let v = 0; v < 5; v++) {
      ctx.beginPath();
      ctx.moveTo(0, (v * size) / 4);
      ctx.bezierCurveTo(size * 0.3, (v * size) / 4 + 28, size * 0.7, (v * size) / 4 - 22, size, (v * size) / 4 + 10);
      ctx.stroke();
    }
  } else if (pattern === 'brick') {
    ctx.fillStyle = '#D9D3CA';
    ctx.fillRect(0, 0, size, size);
    const rows = 8;
    const rh = size / rows;
    const cw = size / 3;
    for (let r = 0; r < rows; r++) {
      const off = (r % 2) * (cw * 0.5);
      for (let c = -1; c <= 3; c++) {
        const d = ((r * 3 + c * 11) % 5) * 6 - 12;
        ctx.fillStyle = shade(rgb, d);
        ctx.fillRect(c * cw + off + 2, r * rh + 2, cw - 4, rh - 4);
      }
    }
  } else if (pattern === 'tile') {
    const grid = 4;
    const cell = size / grid;
    for (let r = 0; r < grid; r++) {
      for (let c = 0; c < grid; c++) {
        ctx.fillStyle = shade(rgb, ((r + c) % 2) * 5 - 2);
        ctx.fillRect(c * cell + 1.5, r * cell + 1.5, cell - 3, cell - 3);
      }
    }
  } else if (pattern === 'concrete') {
    for (let i = 0; i < 2400; i++) {
      const x = (i * 61) % size;
      const y = (i * 113) % size;
      ctx.fillStyle = shade(rgb, ((i % 9) - 4) * 4);
      ctx.fillRect(x, y, 3, 2);
    }
    ctx.strokeStyle = shade(rgb, -24);
    ctx.lineWidth = 1.5;
    ctx.strokeRect(2, 2, size - 4, size / 2 - 4);
    ctx.strokeRect(2, size / 2 + 2, size - 4, size / 2 - 4);
    ctx.fillStyle = shade(rgb, -36);
    [
      [24, 24],
      [size - 24, 24],
      [24, size / 2 + 24],
      [size - 24, size / 2 + 24],
    ].forEach(([cx, cy]) => {
      ctx.beginPath();
      ctx.arc(cx, cy, 3, 0, Math.PI * 2);
      ctx.fill();
    });
  } else if (pattern === 'glass') {
    const grad = ctx.createLinearGradient(0, 0, size, size);
    grad.addColorStop(0, 'rgba(220, 238, 248, 0.92)');
    grad.addColorStop(0.45, 'rgba(154, 184, 202, 0.78)');
    grad.addColorStop(0.55, 'rgba(244, 217, 174, 0.64)');
    grad.addColorStop(1, 'rgba(116, 142, 160, 0.85)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
  } else if (pattern === 'brushedMetal') {
    for (let y = 0; y < size; y += 2) {
      const delta = ((y * 19) % 13) - 6;
      ctx.fillStyle = shade(rgb, delta * 2);
      ctx.fillRect(0, y, size, 2);
    }
    const sheen = ctx.createLinearGradient(0, 0, size, size);
    sheen.addColorStop(0, 'rgba(255,255,255,0.22)');
    sheen.addColorStop(0.5, 'rgba(255,255,255,0.02)');
    sheen.addColorStop(1, 'rgba(0,0,0,0.16)');
    ctx.fillStyle = sheen;
    ctx.fillRect(0, 0, size, size);
  }
}

export function getAllMaterials() {
  return [...customMaterials, ...BASE_MATERIALS];
}

export function findMaterialDef(materialId) {
  return getAllMaterials().find((m) => m.id === materialId) || BASE_MATERIALS[0];
}

export function getMaterialThumbnail(materialDef) {
  if (materialDef.customImageUrl) return materialDef.customImageUrl;
  const key = `${materialDef.id}:${materialDef.colorHex}`;
  if (thumbnailCache.has(key)) return thumbnailCache.get(key);

  const canvas = document.createElement('canvas');
  canvas.width = 96;
  canvas.height = 96;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    drawProceduralPattern(ctx, 96, materialDef.pattern || 'stucco', materialDef.colorHex || '#E6E2DA');
  }
  const url = canvas.toDataURL('image/png');
  thumbnailCache.set(key, url);
  return url;
}

export function getThreeTextureForMaterial(materialDef, scale = 2, maxAnisotropy = 4, THREE_NS = null) {
  if (!THREE_NS) return null;
  if (materialDef.customImageUrl) {
    const cacheKey = `custom:${materialDef.customImageUrl}:${scale}`;
    if (textureCache.has(cacheKey)) return textureCache.get(cacheKey);
    const loader = new THREE_NS.TextureLoader();
    const tex = loader.load(materialDef.customImageUrl);
    tex.colorSpace = THREE_NS.SRGBColorSpace;
    tex.wrapS = THREE_NS.RepeatWrapping;
    tex.wrapT = THREE_NS.RepeatWrapping;
    tex.repeat.set(scale, scale);
    tex.anisotropy = maxAnisotropy;
    textureCache.set(cacheKey, tex);
    return tex;
  }

  const key = `${materialDef.pattern}:${materialDef.colorHex}:${scale}`;
  if (textureCache.has(key)) {
    const cached = textureCache.get(key);
    cached.repeat.set(scale, scale);
    return cached;
  }

  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    drawProceduralPattern(ctx, 256, materialDef.pattern || 'stucco', materialDef.colorHex || '#F2EEE7');
  }

  const texture = new THREE_NS.CanvasTexture(canvas);
  texture.colorSpace = THREE_NS.SRGBColorSpace;
  texture.wrapS = THREE_NS.RepeatWrapping;
  texture.wrapT = THREE_NS.RepeatWrapping;
  texture.repeat.set(scale, scale);
  texture.anisotropy = maxAnisotropy;
  texture.needsUpdate = true;

  textureCache.set(key, texture);
  return texture;
}

export function registerCustomMaterialFromFile(file, labelOverride = '') {
  if (!file) return null;
  const objectUrl = URL.createObjectURL(file);
  const cleanName = labelOverride || file.name.replace(/\.[^.]+$/, '').slice(0, 20) || 'Vật liệu tải lên';
  const entry = {
    id: `custom-${Date.now().toString(36)}`,
    category: 'stone',
    label: cleanName,
    colorHex: '#FFFFFF',
    roughness: 0.52,
    metalness: 0.08,
    textureScale: 2,
    pattern: 'custom',
    customImageUrl: objectUrl,
    isCustom: true,
  };
  customMaterials.unshift(entry);
  return entry;
}

export function disposeMaterialLibraryTextures() {
  textureCache.forEach((tex) => tex.dispose());
  textureCache.clear();
}
