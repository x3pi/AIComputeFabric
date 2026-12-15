/**
 * Architectural Asset Auto-Trim & Auto-Fit Utility
 * - Trims excess transparent padding around holographic / 3D architectural PNGs once via offscreen canvas.
 * - Caches trimmed data URLs + true trimmed aspect ratios in memory for instant zero-lag reuse.
 * - Dynamically scales each house model to occupy 80-90% of available viewport height according to its
 *   architectural proportion (tall multi-story vs wide low-slung) while anchoring its base flush on the pedestal.
 */

const trimCache = new Map();
const pendingPromises = new Map();

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.decoding = 'async';
    img.onload = () => resolve(img);
    img.onerror = (err) => reject(err);
    img.src = src;
  });
}

async function trimTransparentMargins(src) {
  if (trimCache.has(src)) {
    return trimCache.get(src);
  }
  if (pendingPromises.has(src)) {
    return pendingPromises.get(src);
  }

  const job = (async () => {
    try {
      const img = await loadImage(src);
      const natW = img.naturalWidth || img.width;
      const natH = img.naturalHeight || img.height;
      if (!natW || !natH) {
        const fallback = { trimmedSrc: src, width: 1, height: 1, ratio: 1 };
        trimCache.set(src, fallback);
        return fallback;
      }

      const canvas = document.createElement('canvas');
      canvas.width = natW;
      canvas.height = natH;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      if (!ctx) {
        const fallback = { trimmedSrc: src, width: natW, height: natH, ratio: natW / natH };
        trimCache.set(src, fallback);
        return fallback;
      }

      ctx.drawImage(img, 0, 0);
      const { data } = ctx.getImageData(0, 0, natW, natH);

      let minX = natW;
      let minY = natH;
      let maxX = -1;
      let maxY = -1;
      const alphaThreshold = 14;

      for (let y = 0; y < natH; y += 1) {
        const rowOffset = y * natW * 4;
        for (let x = 0; x < natW; x += 1) {
          const alpha = data[rowOffset + x * 4 + 3];
          if (alpha > alphaThreshold) {
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
          }
        }
      }

      // If image has no visible pixels or virtually no padding, use original
      if (maxX <= minX || maxY <= minY) {
        const fallback = { trimmedSrc: src, width: natW, height: natH, ratio: natW / natH };
        trimCache.set(src, fallback);
        return fallback;
      }

      // Keep a tiny 2px safety margin so anti-aliased edges never clip
      const pad = 2;
      minX = Math.max(0, minX - pad);
      minY = Math.max(0, minY - pad);
      maxX = Math.min(natW - 1, maxX + pad);
      maxY = Math.min(natH - 1, maxY + pad);

      const trimW = maxX - minX + 1;
      const trimH = maxY - minY + 1;

      const outCanvas = document.createElement('canvas');
      outCanvas.width = trimW;
      outCanvas.height = trimH;
      const outCtx = outCanvas.getContext('2d');
      outCtx.drawImage(canvas, minX, minY, trimW, trimH, 0, 0, trimW, trimH);

      const trimmedSrc = outCanvas.toDataURL('image/png');
      const result = {
        trimmedSrc,
        width: trimW,
        height: trimH,
        ratio: trimW / trimH,
      };
      trimCache.set(src, result);
      return result;
    } catch {
      const fallback = { trimmedSrc: src, width: 1, height: 1, ratio: 1.25 };
      trimCache.set(src, fallback);
      return fallback;
    } finally {
      pendingPromises.delete(src);
    }
  })();

  pendingPromises.set(src, job);
  return job;
}

/**
 * Computes responsive height/width targeting 80-90% of available viewport height
 * without ever distorting aspect ratio or overflowing container width.
 */
function fitModelToViewport(imgEl, ratio) {
  const viewport = imgEl.closest('.s1-cinema-stage, .holo-viewport, .ai-env-viewport');
  if (!viewport) return;

  const isCinema = viewport.classList.contains('s1-cinema-stage');
  const isStage01 = viewport.classList.contains('holo-viewport') || isCinema;
  const hasFilmstrip = isCinema && viewport.classList.contains('has-2d-filmstrip');
  const rect = viewport.getBoundingClientRect();
  const reservedVertical = isCinema ? (hasFilmstrip ? 136 : 56) : isStage01 ? 16 : 44;
  const availH = Math.max(240, rect.height - reservedVertical);
  const availW = Math.max(240, rect.width - 36);
  const maxAllowedW = Math.round(availW * (isCinema ? 0.9 : 0.94));

  // Reference visual height targeting 80-90% of available showcase space cleanly
  const villaRefH = Math.min(availH * (isCinema ? 0.88 : 0.84), maxAllowedW / 1.48);

  let targetH;
  if (isCinema) {
    if (ratio < 0.95) {
      // Tall narrow townhouses (2D templates or 3-4 story massing): 84-88% height
      targetH = Math.round(availH * 0.86);
    } else if (ratio <= 1.55) {
      targetH = Math.round(availH * 0.87);
    } else {
      // Wide villas / garden houses: generous height clamped gracefully by width
      targetH = Math.round(availH * 0.83);
    }
  } else if (ratio < 1.15) {
    targetH = Math.round(villaRefH * 1.02);
  } else if (ratio <= 1.65) {
    targetH = Math.round(availH * 0.85);
  } else {
    targetH = Math.round(availH * 0.82);
  }

  let targetW = Math.round(targetH * ratio);

  // Clamp width gracefully for wide silhouettes so edges never clip
  if (targetW > maxAllowedW) {
    targetW = maxAllowedW;
    targetH = Math.round(targetW / ratio);
  }

  const maxHCap = Math.round(availH * (isCinema ? 0.9 : 0.88));
  targetH = Math.max(180, Math.min(targetH, maxHCap));

  imgEl.style.height = `${targetH}px`;
  imgEl.style.width = 'auto';
  imgEl.style.maxHeight = `${maxHCap}px`;
  imgEl.style.maxWidth = isCinema ? '92%' : '95%';
  imgEl.dataset.autofitRatio = ratio.toFixed(3);
  imgEl.classList.add('is-autofit-ready');
}

/**
 * Finds and auto-trims + auto-fits all architectural model images inside rootEl.
 */
export function applyAutoFitArchitecturalImages(rootEl) {
  if (!rootEl) return;
  const imgs = rootEl.querySelectorAll('img[data-autofit-model]');
  if (!imgs.length) return;

  imgs.forEach((imgEl) => {
    const rawSrc = imgEl.getAttribute('data-raw-src') || imgEl.getAttribute('src');
    if (!rawSrc) return;
    imgEl.setAttribute('data-raw-src', rawSrc);

    const cached = trimCache.get(rawSrc);
    if (cached) {
      if (imgEl.src !== cached.trimmedSrc) {
        imgEl.src = cached.trimmedSrc;
      }
      window.requestAnimationFrame(() => fitModelToViewport(imgEl, cached.ratio));
      return;
    }

    trimTransparentMargins(rawSrc).then((meta) => {
      if (!imgEl.isConnected) return;
      if (imgEl.getAttribute('data-raw-src') !== rawSrc) return;
      if (imgEl.src !== meta.trimmedSrc) {
        imgEl.src = meta.trimmedSrc;
      }
      window.requestAnimationFrame(() => fitModelToViewport(imgEl, meta.ratio));
    });
  });
}

/**
 * Re-calculates sizing on viewport resize using cached ratios (instant, zero re-trimming).
 */
export function refitArchitecturalImages(rootEl) {
  if (!rootEl) return;
  const imgs = rootEl.querySelectorAll('img[data-autofit-model]');
  imgs.forEach((imgEl) => {
    const rawSrc = imgEl.getAttribute('data-raw-src');
    const cached = rawSrc ? trimCache.get(rawSrc) : null;
    if (cached) {
      fitModelToViewport(imgEl, cached.ratio);
    }
  });
}
