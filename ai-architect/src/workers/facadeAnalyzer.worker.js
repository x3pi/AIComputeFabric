/**
 * Dedicated Web Worker for zero-upload local 2D house facade & architectural analysis.
 * Strictly follows AGENTS.md Rules 1 & 2: zero main-thread blocking, zero network transmission.
 */

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function rgbToHex(r, g, b) {
  const h = (n) => clamp(Math.round(n), 0, 255).toString(16).padStart(2, '0');
  return `#${h(r)}${h(g)}${h(b)}`.toUpperCase();
}

function avgHex(list, fallback) {
  if (!list || list.length === 0) return fallback;
  let r = 0;
  let g = 0;
  let b = 0;
  for (let i = 0; i < list.length; i += 1) {
    r += list[i][0];
    g += list[i][1];
    b += list[i][2];
  }
  return rgbToHex(r / list.length, g / list.length, b / list.length);
}

function analyzePixelBuffer(rgba, w, h, origW, origH, reqFloors, reqWidth) {
  const idx = (x, y) => (y * w + x) * 4;
  const lum = new Float32Array(w * h);

  // Sample border sky/bg color from top-left and top-right corners
  const corners = [
    [2, 2],
    [w - 3, 2],
    [Math.floor(w * 0.5), 2],
  ];
  let skyR = 0;
  let skyG = 0;
  let skyB = 0;
  corners.forEach(([cx, cy]) => {
    const p = idx(clamp(cx, 0, w - 1), clamp(cy, 0, h - 1));
    skyR += rgba[p];
    skyG += rgba[p + 1];
    skyB += rgba[p + 2];
  });
  skyR /= corners.length;
  skyG /= corners.length;
  skyB /= corners.length;

  let fgMinX = w;
  let fgMaxX = 0;
  let fgMinY = h;
  let fgMaxY = 0;
  const wallSamples = [];
  const roofSamples = [];
  const woodSamples = [];
  const stoneSamples = [];
  let poolHits = 0;
  let greenHits = 0;
  let woodHitsLeft = 0;
  let woodHitsRight = 0;

  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      const p = idx(x, y);
      const r = rgba[p];
      const g = rgba[p + 1];
      const b = rgba[p + 2];
      lum[y * w + x] = 0.299 * r + 0.587 * g + 0.114 * b;

      const distSky = Math.abs(r - skyR) + Math.abs(g - skyG) + Math.abs(b - skyB);
      const isFg = distSky > 42 || y > h * 0.35;
      if (isFg && x > w * 0.04 && x < w * 0.96 && y > h * 0.05 && y < h * 0.94) {
        if (x < fgMinX) fgMinX = x;
        if (x > fgMaxX) fgMaxX = x;
        if (y < fgMinY) fgMinY = y;
        if (y > fgMaxY) fgMaxY = y;
      }

      const luma = lum[y * w + x];
      const yFrac = y / h;
      const xFrac = x / w;

      if (yFrac >= 0.12 && yFrac <= 0.36 && luma < 145 && distSky > 36) {
        roofSamples.push([r, g, b]);
      } else if (yFrac >= 0.28 && yFrac <= 0.72 && luma > 138 && Math.abs(r - b) < 38) {
        wallSamples.push([r, g, b]);
      } else if (yFrac >= 0.68 && yFrac <= 0.88 && luma >= 55 && luma <= 170 && Math.abs(r - b) < 35) {
        stoneSamples.push([r, g, b]);
      }

      // Warm wood louver detection
      if (yFrac >= 0.20 && yFrac <= 0.78 && r > g + 16 && g > b + 14 && r > 90 && r < 230) {
        woodSamples.push([r, g, b]);
        if (xFrac < 0.5) woodHitsLeft += 1;
        else woodHitsRight += 1;
      }

      // Pool water cyan detection in lower 35%
      if (yFrac >= 0.65 && b > r + 24 && g > r + 14 && b > 110) {
        poolHits += 1;
      }
      // Foliage greenery detection
      if (g > r + 14 && g > b + 10 && g > 65) {
        greenHits += 1;
      }
    }
  }

  // Roof top silhouette contour across 16 X-bins to separate pitched gables/hips vs flat parapet
  const bins = 16;
  const binTopY = [];
  for (let bi = 0; bi < bins; bi += 1) {
    const bx0 = Math.floor(((bi + 0.15) / bins) * w);
    const bx1 = Math.floor(((bi + 0.85) / bins) * w);
    let foundY = h * 0.45;
    for (let y = Math.floor(h * 0.06); y < Math.floor(h * 0.55); y += 1) {
      let fgCount = 0;
      for (let x = bx0; x <= bx1; x += 1) {
        const p = idx(x, y);
        const dSky = Math.abs(rgba[p] - skyR) + Math.abs(rgba[p + 1] - skyG) + Math.abs(rgba[p + 2] - skyB);
        if (dSky > 46) fgCount += 1;
      }
      if (fgCount >= Math.max(2, (bx1 - bx0 + 1) * 0.4)) {
        foundY = y;
        break;
      }
    }
    binTopY.push(foundY / h);
  }
  const midTop = (binTopY[7] + binTopY[8]) * 0.5;
  const edgeTop = (binTopY[2] + binTopY[13]) * 0.5;
  const roofDrop = edgeTop - midTop; // positive => pitched center higher than sides

  // Horizontal Sobel slab-band detection for storey counting
  const rowEnergy = new Float32Array(h);
  for (let y = Math.floor(h * 0.18); y < Math.floor(h * 0.84); y += 1) {
    let eSum = 0;
    for (let x = Math.floor(w * 0.14); x < Math.floor(w * 0.86); x += 1) {
      eSum += Math.abs(lum[(y + 1) * w + x] - lum[(y - 1) * w + x]);
    }
    rowEnergy[y] = eSum / (w * 0.72);
  }
  let meanE = 0;
  for (let y = Math.floor(h * 0.18); y < Math.floor(h * 0.84); y += 1) meanE += rowEnergy[y];
  meanE /= Math.max(1, Math.floor(h * 0.66));

  let peakBands = 0;
  let lastPeakY = -99;
  const minGap = Math.max(6, Math.floor(h * 0.08));
  for (let y = Math.floor(h * 0.22); y < Math.floor(h * 0.82); y += 1) {
    if (
      rowEnergy[y] > meanE * 1.45 &&
      rowEnergy[y] >= rowEnergy[y - 1] &&
      rowEnergy[y] >= rowEnergy[y + 1] &&
      y - lastPeakY >= minGap
    ) {
      peakBands += 1;
      lastPeakY = y;
    }
  }

  // Left-right mirror symmetry correlation
  let symDiff = 0;
  let symCount = 0;
  for (let y = Math.floor(h * 0.25); y < Math.floor(h * 0.78); y += 2) {
    for (let x = Math.floor(w * 0.15); x < Math.floor(w * 0.48); x += 2) {
      const mx = w - 1 - x;
      symDiff += Math.abs(lum[y * w + x] - lum[y * w + mx]);
      symCount += 1;
    }
  }
  const avgSymDiff = symDiff / Math.max(1, symCount);
  const hasSymmetry = avgSymDiff < 26;

  // Dark vertical fin blade on left flank
  let darkLeftCount = 0;
  for (let y = Math.floor(h * 0.20); y < Math.floor(h * 0.80); y += 1) {
    for (let x = Math.floor(w * 0.14); x < Math.floor(w * 0.24); x += 1) {
      if (lum[y * w + x] < 85) darkLeftCount += 1;
    }
  }
  const hasLeftFin = darkLeftCount / Math.max(1, h * 0.6 * w * 0.1) > 0.38;

  // Detect wide foreground vs tall narrow mass
  const fgSpanW = Math.max(1, fgMaxX - fgMinX) / w;
  const fgSpanH = Math.max(1, fgMaxY - fgMinY) / h;
  const aspectRatio = (origW || w) / Math.max(1, origH || h);
  const isWideMass = fgSpanW / Math.max(0.15, fgSpanH) > 1.25 || (Number(reqWidth) || 5) >= 8.0;

  let roofKind = 'flat';
  let roofTypeLabel = 'Mái bằng hiện đại';
  if (roofDrop > 0.10) {
    roofKind = 'gable';
    roofTypeLabel = 'Mái ngói dốc';
  } else if (roofDrop > 0.045) {
    roofKind = 'japanese';
    roofTypeLabel = 'Mái Nhật dốc nhẹ';
  }

  const observedFloors = clamp(
    peakBands >= 2 ? peakBands : aspectRatio < 0.72 ? 4 : isWideMass ? 2 : Number(reqFloors) || 3,
    1,
    5
  );

  const totalWoodHits = woodHitsLeft + woodHitsRight;
  const hasWoodLouvers = totalWoodHits > w * h * 0.012;
  const louverSide =
    woodHitsLeft > woodHitsRight * 1.4 ? 'left' : woodHitsRight > woodHitsLeft * 1.4 ? 'right' : 'both';
  const hasPool = poolHits > w * h * 0.015;
  const greeneryRatio = greenHits / Math.max(1, w * h);
  const greeneryDensity = greeneryRatio > 0.12 ? 'lush' : greeneryRatio > 0.03 ? 'moderate' : 'minimal';
  const bayCount = isWideMass ? (hasSymmetry ? 3 : 2) : observedFloors >= 3 ? 1 : 2;
  const curvedCorners = !hasSymmetry && hasWoodLouvers && !hasLeftFin && observedFloors >= 3 && avgSymDiff < 42;

  let wingLayout = 'standard';
  if (isWideMass && hasSymmetry && roofKind === 'japanese') {
    wingLayout = 'tripartite_villa';
  } else if (isWideMass && hasPool) {
    wingLayout = 'l_cantilever';
  } else if (curvedCorners) {
    wingLayout = 'curved_corner';
  } else if (!hasSymmetry && observedFloors >= 4 && fgSpanW < 0.55) {
    wingLayout = 'zigzag';
  }

  let inferredHouseType = 'nha-pho';
  if (isWideMass && observedFloors >= 2) inferredHouseType = 'biet-thu';
  else if (observedFloors === 1 && greeneryDensity === 'lush') inferredHouseType = 'nha-vuon';
  else if (observedFloors === 1) inferredHouseType = 'nha-cap-4';
  else if (observedFloors >= 5) inferredHouseType = 'can-ho-dich-vu';

  const wallHex = avgHex(wallSamples, '#EFECE6');
  const roofHex = avgHex(roofSamples, '#343C46');
  const woodHex = avgHex(woodSamples, '#B8804C');
  const stoneHex = avgHex(stoneSamples, '#666D77');

  const roofHexR = parseInt(roofHex.slice(1, 3), 16) || 52;
  const wallHexR = parseInt(wallHex.slice(1, 3), 16) || 239;
  const wallWarmth = wallSamples.length
    ? wallSamples.reduce((acc, p) => acc + (p[0] - p[2]), 0) / (wallSamples.length * 255)
    : 0.04;
  const isWarmCream = wallHexR > 210 && wallWarmth > 0.035;
  const isDarkSteel = roofHexR < 75 && wallHexR < 185 && !hasWoodLouvers;

  let styleId = 'hien_dai';
  let styleLabelVi = 'Hiện đại (Modern)';
  if (hasSymmetry && isWarmCream && (roofDrop > 0.045 || peakBands >= 2) && !hasWoodLouvers) {
    styleId = 'tan_co_dien';
    styleLabelVi = 'Tân cổ điển (Neoclassical)';
  } else if (hasSymmetry && isWarmCream && hasWoodLouvers && roofDrop > 0.04) {
    styleId = 'indochine';
    styleLabelVi = 'Đông Dương (Indochine)';
  } else if (roofKind === 'japanese' || (isWideMass && roofDrop > 0.045 && greeneryDensity !== 'lush')) {
    styleId = 'nhat_ban';
    styleLabelVi = 'Nhật Bản (Mái Nhật)';
  } else if ((hasWoodLouvers && greeneryDensity === 'lush') || (hasPool && hasWoodLouvers)) {
    styleId = 'nhiet_doi';
    styleLabelVi = 'Nhiệt đới (Tropical)';
  } else if (isDarkSteel && !hasWoodLouvers) {
    styleId = 'cong_nghiep';
    styleLabelVi = 'Công nghiệp (Industrial)';
  } else if (!hasWoodLouvers && hasSymmetry && greeneryDensity === 'minimal') {
    styleId = 'toi_gian';
    styleLabelVi = 'Tối giản (Minimalist)';
  } else if (observedFloors === 1 && greeneryDensity === 'lush') {
    styleId = 'nha_vuon_truyen_thong';
    styleLabelVi = 'Nhà vườn truyền thống';
  }

  const roofSlopeDeg = roofKind === 'flat' ? 3 : roofKind === 'japanese' ? 22 : 28;
  const porticoColumns =
    styleId === 'tan_co_dien'
      ? observedFloors >= 3
        ? 'double_height'
        : 'round_classical'
      : styleId === 'nha_vuon_truyen_thong'
      ? 'square_modern'
      : 'none';
  const hasArches = styleId === 'tan_co_dien' || styleId === 'indochine';
  const hasCornices = styleId === 'tan_co_dien' || styleId === 'indochine' || (hasSymmetry && peakBands >= 3);
  const hasPilasters = styleId === 'tan_co_dien' || styleId === 'indochine';
  const frenchGrid = styleId === 'tan_co_dien' || styleId === 'indochine';
  const windowStyle = styleId === 'tan_co_dien' ? 'arched_classic' : frenchGrid ? 'french_grid' : 'panoramic';
  const railingStyle = styleId === 'tan_co_dien' ? 'balustrade' : styleId === 'indochine' ? 'iron' : 'glass';
  const hasWarmSoffit = hasWoodLouvers || styleId === 'nhiet_doi' || styleId === 'nhat_ban' || styleId === 'hien_dai';
  const hasGroundStone = stoneSamples.length > w * h * 0.015 || observedFloors >= 2;
  const hasPlanterBoxes = greeneryDensity !== 'minimal' && observedFloors >= 2;

  // Per-floor, per-bay local pixel grammar (strictly local OffscreenCanvas/buffer analysis)
  const floorsSpec = [];
  const fgH = Math.max(12, fgMaxY - fgMinY);
  const fgW = Math.max(12, fgMaxX - fgMinX);
  const bayCols = clamp(bayCount, 1, 4);
  for (let fIdx = 0; fIdx < observedFloors; fIdx += 1) {
    const fl = fIdx + 1;
    const bandBot = Math.round(fgMaxY - (fIdx / observedFloors) * fgH);
    const bandTop = Math.round(fgMaxY - ((fIdx + 1) / observedFloors) * fgH);
    const yStart = clamp(Math.min(bandTop, bandBot), 0, h - 1);
    const yEnd = clamp(Math.max(bandTop, bandBot), yStart + 1, h);

    let rowMinX = w;
    let rowMaxX = 0;
    const bays = [];
    for (let bi = 0; bi < bayCols; bi += 1) {
      const bx0Frac = bi / bayCols;
      const bx1Frac = (bi + 1) / bayCols;
      const xStart = clamp(Math.round(fgMinX + bx0Frac * fgW), 0, w - 1);
      const xEnd = clamp(Math.round(fgMinX + bx1Frac * fgW), xStart + 1, w);
      let total = 0;
      let glassHits = 0;
      let woodHits = 0;
      let stoneHits = 0;
      let greenHitsBay = 0;
      for (let yy = yStart; yy < yEnd; yy += 1) {
        for (let xx = xStart; xx < xEnd; xx += 1) {
          const p = idx(xx, yy);
          const r = rgba[p];
          const g = rgba[p + 1];
          const b = rgba[p + 2];
          const luma = lum[yy * w + xx];
          const dSky = Math.abs(r - skyR) + Math.abs(g - skyG) + Math.abs(b - skyB);
          if (dSky > 36) {
            if (xx < rowMinX) rowMinX = xx;
            if (xx > rowMaxX) rowMaxX = xx;
          }
          total += 1;
          if (luma < 118 && b >= r - 10) glassHits += 1;
          if (r > g + 14 && g > b + 12 && r > 85) woodHits += 1;
          if (luma >= 55 && luma <= 165 && Math.abs(r - b) < 28) stoneHits += 1;
          if (g > r + 12 && g > b + 8 && g > 65) greenHitsBay += 1;
        }
      }
      const denom = Math.max(1, total);
      const gFrac = glassHits / denom;
      const wFrac = woodHits / denom;
      const sFrac = stoneHits / denom;
      const grFrac = greenHitsBay / denom;

      let kind = 'window';
      let material = 'glass';
      if (wFrac > 0.24) {
        kind = 'louver_screen';
        material = 'wood';
      } else if (fl === 1 && (bayCols === 1 || bi === Math.floor(bayCols / 2))) {
        kind = 'door';
        material = 'glass';
      } else if (gFrac > 0.20) {
        kind = hasArches ? 'arch_window' : 'window';
        material = 'glass';
      } else if (sFrac > 0.36) {
        kind = 'solid_wall';
        material = 'stone';
      } else if (gFrac < 0.10) {
        kind = 'solid_wall';
        material = 'wall';
      } else if (hasArches) {
        kind = 'arch_window';
      }

      bays.push({
        x0: Number(bx0Frac.toFixed(2)),
        x1: Number(bx1Frac.toFixed(2)),
        kind,
        material,
        has_arch: kind === 'arch_window',
        has_canopy: fl === 1 && kind === 'door',
        has_planter: fl >= 2 && grFrac > 0.08,
      });
    }

    const rowRatio = rowMaxX > rowMinX ? (rowMaxX - rowMinX) / fgW : 1.0;
    const setbackM = rowRatio < 0.86 ? Number(((1.0 - rowRatio) * 1.1).toFixed(2)) : 0.0;
    const hasBalcony = fl >= 2 && (bays.some((b) => b.kind !== 'solid_wall') || hasPlanterBoxes);
    floorsSpec.push({
      floor: fl,
      setback_m: clamp(setbackM, -0.35, 0.55),
      cantilever_m: hasBalcony ? 0.55 : 0.0,
      has_balcony: hasBalcony,
      curved_left: Boolean(curvedCorners && fl >= 2),
      curved_right: Boolean(curvedCorners && fl >= 2),
      bays,
    });
  }

  const detectedElementsVi = [
    `${styleLabelVi} · ${bayCount} nhịp · ${observedFloors} tầng`,
    roofTypeLabel,
  ];
  if (porticoColumns !== 'none') {
    detectedElementsVi.push(porticoColumns === 'round_classical' || porticoColumns === 'double_height' ? 'Hệ cột đón cổ điển' : 'Cột sảnh vuông');
  }
  if (hasCornices) detectedElementsVi.push('Phào chỉ phân tầng');
  if (hasArches) detectedElementsVi.push('Cửa & vòm cong mặt tiền');
  if (hasWoodLouvers) detectedElementsVi.push('Lam gỗ trang trí');
  if (hasPool) detectedElementsVi.push('Hồ bơi sân vườn');

  return {
    inferredHouseType,
    observedFloors,
    aspectRatio: Number(aspectRatio.toFixed(3)),
    roofKind,
    roofTypeLabel,
    styleId,
    styleLabelVi,
    detectedElementsVi: detectedElementsVi.slice(0, 5),
    palette: {
      wallHex,
      roofHex,
      woodHex,
      stoneHex,
      frameHex: '#232932',
    },
    customFacadeSpec: {
      styleId,
      styleLabelVi,
      observedFloors,
      roofKind,
      roofSlopeDeg,
      wingLayout,
      bayCount,
      hasSymmetry,
      porticoColumns,
      hasArches,
      hasCornices,
      hasPilasters,
      windowStyle,
      frenchGrid,
      railingStyle,
      hasWarmSoffit,
      hasGroundStone,
      hasPlanterBoxes,
      hasWoodLouvers,
      louverSide,
      hasLeftFin,
      curvedCorners,
      hasPool,
      hasPergola: roofKind === 'flat' && observedFloors >= 3,
      hasHangingVines: greeneryDensity === 'lush',
      greeneryDensity,
      floorsSpec,
      detectedElementsVi: detectedElementsVi.slice(0, 5),
      wallHex,
      roofHex,
      woodHex,
      stoneHex,
    },
  };
}

self.addEventListener('message', async (event) => {
  const { id, bitmap, rgbaBuffer, width, height, origWidth, origHeight, reqFloors, reqWidth } = event.data || {};
  try {
    let px = null;
    let w = width || 128;
    let h = height || 128;

    if (bitmap && typeof OffscreenCanvas !== 'undefined') {
      w = bitmap.width || 128;
      h = bitmap.height || 128;
      const canvas = new OffscreenCanvas(w, h);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(bitmap, 0, 0, w, h);
      px = ctx.getImageData(0, 0, w, h).data;
      if (typeof bitmap.close === 'function') bitmap.close();
    } else if (rgbaBuffer) {
      px = new Uint8ClampedArray(rgbaBuffer);
    }

    if (!px) {
      self.postMessage({ id, ok: false, error: 'Missing pixel buffer' });
      return;
    }

    const analysis = analyzePixelBuffer(px, w, h, origWidth, origHeight, reqFloors, reqWidth);
    self.postMessage({ id, ok: true, analysis });
  } catch (err) {
    self.postMessage({ id, ok: false, error: err?.message || 'Worker analysis error' });
  }
});
