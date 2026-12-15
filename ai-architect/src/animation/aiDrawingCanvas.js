/**
 * Pure-Frontend 3D-Game × Google Stitch Architectural AI Drawing Canvas Engine.
 *
 * Strictly zero AI API calls — runs 100% on client Canvas 2D with requestAnimationFrame.
 * Respects Warm Titanium (#59636D–#78818A) + Pearl (#F7F5F0) + Champagne Gold (#F4D9AE).
 *
 * 6-Phase Visual Choreography synchronized with external progress (0..100):
 *  1. 0–16%  : Perspective 3D architectural coordinate grid fades in on the titanium floor plane
 *  2. 12–62% : Luminous drawing pen tip with short warm trailing light glides along 3D perspective edges
 *  3. 18–68% : Crisp white & champagne-gold lines draw progressively with depth-graded thickness/opacity
 *  4. 48–82% : Translucent architectural volume & slow warm floor light wave expand beneath the house
 *  5. 66–95% : Gentle pearl-champagne scan plane sweeps vertically across the architectural model
 *  6. 68–100%: Target house preview progressively masks/reveals cleanly in sync with the scan sweep
 *              (holds calmly in soft idle-scan around 92–96% until actual async result resolves!)
 */

function clamp(v, min, max) {
  return Math.max(min, Math.min(max, v));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function easeOutCubic(t) {
  return 1 - Math.pow(1 - clamp(t, 0, 1), 3);
}

/**
 * Builds a clean 3D perspective architectural wireframe segment list tailored to floor count & style.
 * Coordinates are in normalized architectural space: x in [-1.4, 1.4], y in [0, H], z in [-1.1, 1.1].
 */
function buildHouseSegments(floors = 3, style = 'Hiện đại') {
  const f = clamp(Number(floors) || 3, 1, 5);
  const isPitched = /mái nhật|mái thái|cấp 4|vườn/i.test(String(style || '')) || f === 1;
  const w = f === 1 ? 1.28 : 0.92;
  const d = f === 1 ? 0.96 : 1.04;
  const floorH = f === 1 ? 0.62 : 0.44;
  const totalH = f * floorH;

  const segs = [];
  const add = (p1, p2, kind = 'white', weight = 1) => {
    segs.push({ a: p1, b: p2, kind, weight });
  };

  // 1. Foundation & ground slab outline (champagne gold)
  add([-w - 0.14, 0, d + 0.12], [w + 0.14, 0, d + 0.12], 'gold', 1.35);
  add([w + 0.14, 0, d + 0.12], [w + 0.14, 0, -d - 0.12], 'gold', 1.05);
  add([w + 0.14, 0, -d - 0.12], [-w - 0.14, 0, -d - 0.12], 'gold', 0.85);
  add([-w - 0.14, 0, -d - 0.12], [-w - 0.14, 0, d + 0.12], 'gold', 1.05);

  // 2. Primary structural corner columns (crisp pearl-white)
  add([-w, 0, d], [-w, totalH, d], 'white', 1.4);
  add([w, 0, d], [w, totalH, d], 'white', 1.4);
  add([w, 0, -d], [w, totalH, -d], 'white', 1.0);
  add([-w, 0, -d], [-w, totalH, -d], 'white', 0.85);

  // 3. Floor slabs, balconies & architectural framing per level
  for (let level = 1; level <= f; level += 1) {
    const y = level * floorH;
    const isTop = level === f;
    // Front & side slab edges
    add([-w, y, d], [w, y, d], isTop ? 'gold' : 'white', 1.3);
    add([w, y, d], [w, y, -d], 'white', 1.05);
    add([w, y, -d], [-w, y, -d], 'white', 0.78);
    add([-w, y, -d], [-w, y, d], 'white', 0.95);

    // Cantilevered balcony slab & glass railing on upper levels (or front porch on 1-story)
    const balcZ = d + 0.24;
    if (level < f || f === 1) {
      const by = f === 1 ? 0.04 : y;
      add([-w * 0.82, by, d], [-w * 0.82, by, balcZ], 'gold', 1.05);
      add([-w * 0.82, by, balcZ], [w * 0.82, by, balcZ], 'gold', 1.25);
      add([w * 0.82, by, balcZ], [w * 0.82, by, d], 'gold', 1.05);
      if (f > 1) {
        // Glass railing top bar
        add([-w * 0.82, by + 0.14, balcZ], [w * 0.82, by + 0.14, balcZ], 'white', 0.9);
      }
    }

    // Glazing mullions & warm window frames on facade
    const yBot = (level - 1) * floorH + 0.06;
    const yTop = y - 0.05;
    add([-w * 0.62, yBot, d + 0.01], [-w * 0.62, yTop, d + 0.01], 'white', 0.9);
    add([w * 0.62, yBot, d + 0.01], [w * 0.62, yTop, d + 0.01], 'white', 0.9);
    add([-w * 0.62, yTop, d + 0.01], [w * 0.62, yTop, d + 0.01], 'gold', 0.95);
    add([0, yBot, d + 0.01], [0, yTop, d + 0.01], 'white', 0.75);

    // Side architectural window accent
    add([w + 0.01, yBot + 0.04, d * 0.45], [w + 0.01, yTop - 0.03, d * 0.45], 'white', 0.72);
    add([w + 0.01, yBot + 0.04, -d * 0.35], [w + 0.01, yTop - 0.03, -d * 0.35], 'white', 0.65);
    add([w + 0.01, yTop - 0.03, d * 0.45], [w + 0.01, yTop - 0.03, -d * 0.35], 'gold', 0.72);
  }

  // 4. Roof geometry (modern floating canopy or pitched Japanese/Thai roof)
  if (isPitched) {
    const eaves = 0.22;
    const ridgeH = totalH + 0.56;
    const ridgeW = w * 0.48;
    // Eaves perimeter
    add([-w - eaves, totalH, d + eaves], [w + eaves, totalH, d + eaves], 'gold', 1.35);
    add([w + eaves, totalH, d + eaves], [w + eaves, totalH, -d - eaves], 'gold', 1.05);
    add([w + eaves, totalH, -d - eaves], [-w - eaves, totalH, -d - eaves], 'gold', 0.8);
    add([-w - eaves, totalH, -d - eaves], [-w - eaves, totalH, d + eaves], 'gold', 1.0);
    // Hips & ridge
    add([-ridgeW, ridgeH, 0], [ridgeW, ridgeH, 0], 'gold', 1.45);
    add([-w - eaves, totalH, d + eaves], [-ridgeW, ridgeH, 0], 'white', 1.25);
    add([w + eaves, totalH, d + eaves], [ridgeW, ridgeH, 0], 'white', 1.25);
    add([w + eaves, totalH, -d - eaves], [ridgeW, ridgeH, 0], 'white', 0.95);
    add([-w - eaves, totalH, -d - eaves], [-ridgeW, ridgeH, 0], 'white', 0.85);
  } else {
    const canopyY = totalH + 0.16;
    add([-w - 0.1, canopyY, d + 0.24], [w + 0.1, canopyY, d + 0.24], 'gold', 1.4);
    add([w + 0.1, canopyY, d + 0.24], [w + 0.1, canopyY, -d], 'gold', 1.05);
    add([-w - 0.1, canopyY, d + 0.24], [-w - 0.1, canopyY, -d], 'gold', 1.0);
    add([-w - 0.1, totalH, d + 0.24], [-w - 0.1, canopyY, d + 0.24], 'white', 1.0);
    add([w + 0.1, totalH, d + 0.24], [w + 0.1, canopyY, d + 0.24], 'white', 1.0);
  }

  // Compute total polyline lengths for uniform luminous pen travel
  let totalLen = 0;
  segs.forEach((s) => {
    const dx = s.b[0] - s.a[0];
    const dy = s.b[1] - s.a[1];
    const dz = s.b[2] - s.a[2];
    s.len = Math.hypot(dx, dy, dz) || 0.001;
    s.startDist = totalLen;
    totalLen += s.len;
    s.endDist = totalLen;
  });

  return { segs, totalLen, totalH: isPitched ? totalH + 0.56 : totalH + 0.2 };
}

export class AIDrawingCanvas {
  constructor(canvas, options = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.progress = clamp(Number(options.progress) || 0, 0, 100);
    this.targetProgress = this.progress;
    this.floors = options.floors || 3;
    this.style = options.style || 'Hiện đại';
    this.targetImageSrc = options.targetImageSrc || null;

    this.model = buildHouseSegments(this.floors, this.style);
    this.trail = [];
    this.rafId = null;
    this.startTime = performance.now();
    this.destroyed = false;

    this.targetImage = null;
    this.targetImageReady = false;
    if (this.targetImageSrc) {
      this.setTargetImage(this.targetImageSrc);
    }

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    this.resize();
    this.start();
  }

  setTargetImage(src) {
    if (!src || src === this.targetImageSrc && this.targetImage) return;
    this.targetImageSrc = src;
    this.targetImageReady = false;
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => {
      if (!this.destroyed && this.targetImageSrc === src) {
        this.targetImage = img;
        this.targetImageReady = true;
      }
    };
    img.src = src;
  }

  setConfig({ floors, style, targetImageSrc } = {}) {
    if ((floors && floors !== this.floors) || (style && style !== this.style)) {
      this.floors = floors || this.floors;
      this.style = style || this.style;
      this.model = buildHouseSegments(this.floors, this.style);
    }
    if (targetImageSrc && targetImageSrc !== this.targetImageSrc) {
      this.setTargetImage(targetImageSrc);
    }
  }

  setProgress(pct) {
    this.targetProgress = clamp(Number(pct) || 0, 0, 100);
  }

  resize() {
    if (!this.canvas || this.destroyed) return;
    const rect = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(300, Math.round(rect.width));
    const h = Math.max(240, Math.round(rect.height));
    if (this.width !== w || this.height !== h || this.dpr !== dpr) {
      this.width = w;
      this.height = h;
      this.dpr = dpr;
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
  }

  /**
   * Projects 3D architectural point (x, y, z) to 2D canvas coordinates with depth ratio.
   */
  project(x, y, z, yaw, pitch, scale, cx, baseY) {
    const cy = Math.cos(yaw);
    const sy = Math.sin(yaw);
    const cp = Math.cos(pitch);
    const sp = Math.sin(pitch);

    const rx = x * cy - z * sy;
    const rz = x * sy + z * cy;
    const ry = y * cp - rz * sp;
    const pz = y * sp + rz * cp;

    const camDist = 5.4;
    const persp = camDist / (camDist - pz);
    return {
      x: cx + rx * scale * persp,
      y: baseY - ry * scale * persp,
      depth: clamp((pz + 1.8) / 3.6, 0.15, 1),
      persp,
    };
  }

  drawPerspectiveGrid(ctx, yaw, pitch, scale, cx, baseY, alpha, waveRadius) {
    if (alpha <= 0.01) return;
    ctx.save();
    const extent = 2.6;
    const step = 0.52;

    for (let g = -extent; g <= extent + 0.01; g += step) {
      const isMajor = Math.abs(g) < 0.02 || Math.abs(Math.abs(g) - 1.04) < 0.05;
      // X-parallel lines
      const a1 = this.project(-extent, 0, g, yaw, pitch, scale, cx, baseY);
      const b1 = this.project(extent, 0, g, yaw, pitch, scale, cx, baseY);
      ctx.beginPath();
      ctx.moveTo(a1.x, a1.y);
      ctx.lineTo(b1.x, b1.y);
      ctx.strokeStyle = isMajor
        ? `rgba(244, 217, 174, ${alpha * 0.34})`
        : `rgba(235, 240, 245, ${alpha * 0.14})`;
      ctx.lineWidth = isMajor ? 1.15 : 0.75;
      ctx.stroke();

      // Z-parallel lines
      const a2 = this.project(g, 0, -extent, yaw, pitch, scale, cx, baseY);
      const b2 = this.project(g, 0, extent, yaw, pitch, scale, cx, baseY);
      ctx.beginPath();
      ctx.moveTo(a2.x, a2.y);
      ctx.lineTo(b2.x, b2.y);
      ctx.strokeStyle = isMajor
        ? `rgba(244, 217, 174, ${alpha * 0.34})`
        : `rgba(235, 240, 245, ${alpha * 0.14})`;
      ctx.lineWidth = isMajor ? 1.15 : 0.75;
      ctx.stroke();
    }

    // Subtle slow luminous light wave expanding across the floor plane beneath the house
    if (waveRadius > 0.05) {
      const ringPts = 48;
      ctx.beginPath();
      for (let i = 0; i <= ringPts; i += 1) {
        const ang = (i / ringPts) * Math.PI * 2;
        const pt = this.project(
          Math.cos(ang) * waveRadius,
          0.005,
          Math.sin(ang) * waveRadius,
          yaw,
          pitch,
          scale,
          cx,
          baseY
        );
        if (i === 0) ctx.moveTo(pt.x, pt.y);
        else ctx.lineTo(pt.x, pt.y);
      }
      const waveAlpha = alpha * (1 - waveRadius / 2.9) * 0.45;
      ctx.strokeStyle = `rgba(244, 217, 174, ${Math.max(0, waveAlpha)})`;
      ctx.lineWidth = 1.6;
      ctx.stroke();
    }

    ctx.restore();
  }

  drawFrame(now) {
    if (this.destroyed) return;
    const ctx = this.ctx;
    const w = this.width;
    const h = this.height;
    const elapsed = (now - this.startTime) * 0.001;

    // Smooth interpolation toward external progress
    this.progress = lerp(this.progress, this.targetProgress, 0.14);
    const p = this.progress / 100;

    ctx.clearRect(0, 0, w, h);

    // Subtle warm titanium radial depth aura (blends naturally with existing background)
    const aura = ctx.createRadialGradient(w * 0.5, h * 0.54, 16, w * 0.5, h * 0.54, Math.max(w, h) * 0.55);
    aura.addColorStop(0, 'rgba(244, 217, 174, 0.11)');
    aura.addColorStop(0.55, 'rgba(120, 129, 138, 0.04)');
    aura.addColorStop(1, 'rgba(72, 82, 92, 0)');
    ctx.fillStyle = aura;
    ctx.fillRect(0, 0, w, h);

    // Gentle living architectural turntable sway (3D depth feel)
    const yaw = -0.52 + Math.sin(elapsed * 0.42) * 0.09;
    const pitch = 0.24;
    const minDim = Math.min(w, h);
    const scale = minDim * (this.floors <= 2 ? 0.34 : 0.29);
    const cx = w * 0.5;
    const baseY = h * 0.76;

    // Step 1: Coordinate grid + slow ground light wave
    const gridAlpha = easeOutCubic(p / 0.18) * (1 - clamp((p - 0.88) / 0.18, 0, 0.45));
    const waveRadius = 0.35 + ((elapsed * 0.42) % 2.45);
    this.drawPerspectiveGrid(ctx, yaw, pitch, scale, cx, baseY, gridAlpha, waveRadius);

    // Step 2 & 3: Progressive 3D architectural lines + moving luminous drawing pen
    const drawPhase = clamp((p - 0.06) / 0.62, 0, 1);
    const drawnDist = drawPhase * this.model.totalLen;
    const wireFade = 1 - clamp((p - 0.8) / 0.24, 0, 0.72);
    let penPos = null;

    if (wireFade > 0.02) {
      ctx.save();
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';

      // Soft translucent architectural silhouette fill once wireframe reaches 45%+
      const volumeAlpha = clamp((drawPhase - 0.45) / 0.55, 0, 1) * wireFade * 0.16;
      if (volumeAlpha > 0.005) {
        const bw = this.floors === 1 ? 1.28 : 0.92;
        const bd = this.floors === 1 ? 0.96 : 1.04;
        const bh = this.floors * (this.floors === 1 ? 0.62 : 0.44);
        const f1 = this.project(-bw, 0, bd, yaw, pitch, scale, cx, baseY);
        const f2 = this.project(bw, 0, bd, yaw, pitch, scale, cx, baseY);
        const f3 = this.project(bw, bh, bd, yaw, pitch, scale, cx, baseY);
        const f4 = this.project(-bw, bh, bd, yaw, pitch, scale, cx, baseY);
        const s3 = this.project(bw, bh, -bd, yaw, pitch, scale, cx, baseY);
        const s2 = this.project(bw, 0, -bd, yaw, pitch, scale, cx, baseY);

        const grad = ctx.createLinearGradient(0, f4.y, 0, f1.y);
        grad.addColorStop(0, `rgba(247, 245, 240, ${volumeAlpha * 1.1})`);
        grad.addColorStop(1, `rgba(244, 217, 174, ${volumeAlpha * 0.65})`);
        ctx.fillStyle = grad;

        ctx.beginPath();
        ctx.moveTo(f1.x, f1.y);
        ctx.lineTo(f2.x, f2.y);
        ctx.lineTo(f3.x, f3.y);
        ctx.lineTo(f4.x, f4.y);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = `rgba(218, 224, 232, ${volumeAlpha * 0.6})`;
        ctx.beginPath();
        ctx.moveTo(f2.x, f2.y);
        ctx.lineTo(s2.x, s2.y);
        ctx.lineTo(s3.x, s3.y);
        ctx.lineTo(f3.x, f3.y);
        ctx.closePath();
        ctx.fill();
      }

      // Draw each architectural edge progressively with depth-based brightness & thickness
      for (let i = 0; i < this.model.segs.length; i += 1) {
        const s = this.model.segs[i];
        if (drawnDist <= s.startDist) break;

        const segRatio = clamp((drawnDist - s.startDist) / s.len, 0, 1);
        const bx = lerp(s.a[0], s.b[0], segRatio);
        const by = lerp(s.a[1], s.b[1], segRatio);
        const bz = lerp(s.a[2], s.b[2], segRatio);

        const pa = this.project(s.a[0], s.a[1], s.a[2], yaw, pitch, scale, cx, baseY);
        const pb = this.project(bx, by, bz, yaw, pitch, scale, cx, baseY);
        const avgDepth = (pa.depth + pb.depth) * 0.5;
        const lineAlpha = (0.28 + avgDepth * 0.68) * wireFade;

        ctx.beginPath();
        ctx.moveTo(pa.x, pa.y);
        ctx.lineTo(pb.x, pb.y);
        ctx.lineWidth = (0.7 + avgDepth * 1.1) * s.weight;
        ctx.strokeStyle =
          s.kind === 'gold'
            ? `rgba(244, 217, 174, ${lineAlpha})`
            : `rgba(247, 245, 240, ${lineAlpha * 0.92})`;
        ctx.stroke();

        // Subtle luminous node dots at finished vertices
        if (segRatio >= 0.99 && s.weight >= 1.2) {
          ctx.fillStyle = `rgba(255, 244, 219, ${lineAlpha * 0.7})`;
          ctx.beginPath();
          ctx.arc(pb.x, pb.y, 1.8, 0, Math.PI * 2);
          ctx.fill();
        }

        if (segRatio < 1) {
          penPos = pb;
        }
      }

      // Luminous drawing pen tip with short warm light trail (active during drawing phase)
      if (penPos && drawPhase > 0.01 && drawPhase < 0.995) {
        this.trail.push({ x: penPos.x, y: penPos.y });
        if (this.trail.length > 14) this.trail.shift();

        for (let t = 1; t < this.trail.length; t += 1) {
          const frac = t / this.trail.length;
          ctx.beginPath();
          ctx.moveTo(this.trail[t - 1].x, this.trail[t - 1].y);
          ctx.lineTo(this.trail[t].x, this.trail[t].y);
          ctx.strokeStyle = `rgba(255, 238, 200, ${frac * 0.75})`;
          ctx.lineWidth = 1.2 + frac * 2.4;
          ctx.stroke();
        }

        // Soft glowing pen nib (refined pearl-champagne light, never harsh neon)
        const penGlow = ctx.createRadialGradient(penPos.x, penPos.y, 1, penPos.x, penPos.y, 18);
        penGlow.addColorStop(0, 'rgba(255, 252, 242, 0.98)');
        penGlow.addColorStop(0.35, 'rgba(244, 217, 174, 0.62)');
        penGlow.addColorStop(1, 'rgba(244, 217, 174, 0)');
        ctx.fillStyle = penGlow;
        ctx.beginPath();
        ctx.arc(penPos.x, penPos.y, 18, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = '#FFFDF7';
        ctx.beginPath();
        ctx.arc(penPos.x, penPos.y, 2.8, 0, Math.PI * 2);
        ctx.fill();
      } else {
        this.trail.length = 0;
      }

      ctx.restore();
    }

    // Step 5 & 6: Gentle scan plane sweeping vertically & progressive reveal of real target house render
    const revealPhase = clamp((p - 0.62) / 0.36, 0, 1);
    const easedReveal = easeOutCubic(revealPhase);

    if (this.targetImageReady && this.targetImage && easedReveal > 0.01) {
      const img = this.targetImage;
      const maxImgW = w * 0.84;
      const maxImgH = h * 0.78;
      const ratio = Math.min(maxImgW / img.naturalWidth, maxImgH / img.naturalHeight);
      const drawW = img.naturalWidth * ratio;
      const drawH = img.naturalHeight * ratio;
      const imgX = (w - drawW) * 0.5;
      const imgY = h * 0.52 - drawH * 0.5;

      const revealTopY = imgY + drawH * (1 - easedReveal);

      ctx.save();
      ctx.beginPath();
      ctx.rect(imgX - 10, revealTopY, drawW + 20, drawH * easedReveal + 12);
      ctx.clip();
      ctx.globalAlpha = clamp(easedReveal * 1.15, 0, 1);
      ctx.drawImage(img, imgX, imgY, drawW, drawH);
      ctx.restore();

      // Luminous horizontal architectural scan beam riding cleanly along the reveal frontier
      // (When waiting at 92-96% for real/demo response, gently pulses along upper section)
      const isHolding = p >= 0.9 && p < 0.995;
      const scanY = isHolding
        ? imgY + drawH * (0.14 + (Math.sin(elapsed * 2.2) * 0.5 + 0.5) * 0.35)
        : revealTopY;
      const scanAlpha = isHolding ? 0.55 : Math.sin(easedReveal * Math.PI) * 0.85;

      if (scanAlpha > 0.02) {
        const beamGrad = ctx.createLinearGradient(imgX, scanY, imgX + drawW, scanY);
        beamGrad.addColorStop(0, 'rgba(244, 217, 174, 0)');
        beamGrad.addColorStop(0.18, `rgba(244, 217, 174, ${scanAlpha * 0.7})`);
        beamGrad.addColorStop(0.5, `rgba(255, 250, 238, ${scanAlpha})`);
        beamGrad.addColorStop(0.82, `rgba(244, 217, 174, ${scanAlpha * 0.7})`);
        beamGrad.addColorStop(1, 'rgba(244, 217, 174, 0)');

        ctx.save();
        ctx.fillStyle = beamGrad;
        ctx.fillRect(imgX - 8, scanY - 1.2, drawW + 16, 2.4);

        const glowBand = ctx.createLinearGradient(0, scanY - 22, 0, scanY + 22);
        glowBand.addColorStop(0, 'rgba(244, 217, 174, 0)');
        glowBand.addColorStop(0.5, `rgba(244, 217, 174, ${scanAlpha * 0.18})`);
        glowBand.addColorStop(1, 'rgba(244, 217, 174, 0)');
        ctx.fillStyle = glowBand;
        ctx.fillRect(imgX, scanY - 22, drawW, 44);
        ctx.restore();
      }
    }

    this.rafId = window.requestAnimationFrame((ts) => this.drawFrame(ts));
  }

  start() {
    if (this.rafId !== null || this.destroyed) return;
    this.startTime = performance.now();
    this.rafId = window.requestAnimationFrame((ts) => this.drawFrame(ts));
  }

  destroy() {
    this.destroyed = true;
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this.resizeObserver?.disconnect();
  }
}
