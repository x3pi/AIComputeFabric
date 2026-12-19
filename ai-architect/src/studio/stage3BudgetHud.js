/**
 * Stage 03 — 3D Financial Analysis HUD & Architectural Engineering Breakdown
 *
 * Purely math-driven from real project specs & architectStore.getComputedBudget():
 * - Computes 9 architectural component groups (FOUNDATION / 01 -> LANDSCAPE & YARD / 09)
 * - Projects exact 3D house anchors to 2D SVG leader lines & non-overlapping floating HUD callouts
 * - Drives bottom-to-top architectural scan reveal + smooth Count-Up & Tier-Switch interpolation
 * - Supports bidirectional hover/click sync between 3D meshes and floating HUD callouts
 * - Zero AI calls, zero external packages, zero per-frame DOM thrashing
 */

const SVG_NS = 'http://www.w3.org/2000/svg';

const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
const easeOutCubic = (t) => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
const easeInOutSine = (t) => -(Math.cos(Math.PI * clamp(t, 0, 1)) - 1) / 2;

const roundToStep = (value, step) => Math.max(step, Math.round(value / step) * step);

export function formatVndFull(vnd) {
  return `${Math.max(0, Math.round(vnd)).toLocaleString('vi-VN')} đ`;
}

export function formatVndCompact(vnd) {
  const n = Math.max(0, Math.round(vnd));
  if (n >= 1_000_000_000) {
    return `${(n / 1_000_000_000).toFixed(2).replace('.', ',')} tỷ đ`;
  }
  if (n >= 1_000_000) {
    const m = n / 1_000_000;
    return `${(m >= 100 ? Math.round(m) : Number(m.toFixed(1))).toLocaleString('vi-VN')} tr đ`;
  }
  return formatVndFull(n);
}

export function formatQty(qty, unit) {
  const num = Number(qty) || 0;
  const formatted = num >= 100 || Number.isInteger(num)
    ? Math.round(num).toLocaleString('vi-VN')
    : num.toFixed(1).replace('.', ',');
  return `${formatted} ${unit}`;
}

/**
 * Computes the 9 real engineering component cost groups from current project specs & budget.
 * All figures are preliminary estimates (ước tính sơ bộ) reconciled to the project's budget tier.
 */
export function computeStage3EngineeringBreakdown(state, budget) {
  const req = state.requirements || {};
  const ext = state.exterior || {};
  const str = state.structure || {};
  const bim = state.bim?.params || {};

  const landW = Math.max(3.5, Number(req.landWidth) || 5);
  const landL = Math.max(8, Number(req.landLength) || 20);
  const floors = Math.max(1, Math.min(6, Number(req.floors) || 3));
  const flH = Math.max(2.9, Math.min(4.2, Number(bim.floorHeight) || 3.4));
  const balconyDepth = Math.max(0.8, Math.min(2.2, Number(bim.balconyDepth) || 1.2));
  const windowRatio = Math.max(18, Math.min(68, Number(bim.windowRatio) || 38)) / 100;

  const footprint = landW * landL;
  const builtFootprint = footprint * 0.6;
  const totalFloorArea = Math.max(40, Number(budget?.totalFloorArea) || Math.round(builtFootprint * floors));
  const houseW = Math.max(3.6, Math.min(landW, landW * 0.92));
  const houseL = Math.max(6.5, builtFootprint / houseW);
  const totalH = floors * flH;

  const roofType = String(ext.roofType || 'Mái bằng hiện đại');
  const roofSlopeFactor = roofType.includes('Thái') ? 1.26 : roofType.includes('Nhật') ? 1.16 : 1.0;
  const rawFoundType = String(str.foundationType || 'strip').toLowerCase();
  const foundType =
    rawFoundType === 'pile' || rawFoundType === 'coc'
      ? 'pile'
      : rawFoundType === 'strip' || rawFoundType === 'bang'
      ? 'strip'
      : 'isolated';
  const foundDepthFactor = foundType === 'pile' ? 0.44 : foundType === 'strip' ? 0.35 : 0.27;
  const facadeMat = String(ext.facadeMaterial || 'Đá');

  // Target preliminary budget (in VND) from architectStore.getComputedBudget()
  const targetTotalVnd = Math.max(320_000_000, Math.round((Number(budget?.midM) || 1400) * 1_000_000));

  // Extract relative weights from real Stage 03 budget macro-categories so tier/material changes flow naturally
  const byId = new Map((budget?.items || []).map((it) => [it.id, it.mid || 100]));
  const structMid = byId.get('structure') || 520;
  const finishMid = byId.get('finishing') || 410;
  const mepMid = byId.get('mep') || 125;
  const interiorMid = byId.get('interior') || 320;
  const landscapeMid = byId.get('landscape') || 125;
  const contingencyMid = byId.get('contingency') || 125;

  // Distribute structural + architectural + MEP + landscape weights proportionally into the 9 3D components
  const rawWeights = {
    foundation: structMid * (foundType === 'pile' ? 0.36 : 0.31),
    frame: structMid * 0.51 + contingencyMid * 0.22,
    walls: finishMid * 0.34 + interiorMid * 0.22,
    roof: structMid * 0.18 * roofSlopeFactor + finishMid * 0.08,
    doors: finishMid * 0.24 + interiorMid * 0.28,
    balcony: finishMid * 0.14 + interiorMid * 0.12,
    exterior: finishMid * 0.20 + interiorMid * 0.24 + (facadeMat === 'Đá' || facadeMat === 'Gỗ' ? 28 : 0),
    mep: mepMid * 1.15 + interiorMid * 0.14 + contingencyMid * 0.38,
    landscape: landscapeMid * 1.05 + contingencyMid * 0.40,
  };
  const weightSum = Object.values(rawWeights).reduce((acc, v) => acc + v, 0) || 1;

  // Deterministic physical quantities computed from house geometry
  const rawDefs = [
    {
      id: 'foundation',
      index: 1,
      code: 'FOUNDATION / 01',
      viLabel: 'Móng & nền công trình',
      specNote: foundType === 'pile' ? 'Móng cọc BTCT & đài cọc' : foundType === 'strip' ? 'Móng băng BTCT 2 phương' : 'Móng đơn & đà kiềng',
      unit: 'm³',
      qty: +(builtFootprint * foundDepthFactor).toFixed(1),
      partIds: ['struct:mong', 'walls'],
      scanBandY: 0.07,
      side: 'left',
      slotIndex: 4,
      tone: 'champagne',
      getWorldAnchor: (b) => ({ x: -b.houseW * 0.44, y: 0.22, z: b.houseL * 0.32 }),
    },
    {
      id: 'frame',
      index: 2,
      code: 'STRUCTURAL FRAME / 02',
      viLabel: 'Cột, dầm & sàn',
      specNote: `Khung BTCT ${str.concreteGrade || 'M250'} · ${floors} tầng`,
      unit: 'm³',
      qty: +(totalFloorArea * 0.235).toFixed(1),
      partIds: ['struct:cot', 'struct:dam', 'struct:san', 'walls'],
      scanBandY: 0.24,
      side: 'left',
      slotIndex: 3,
      tone: 'champagne',
      getWorldAnchor: (b) => ({ x: -b.houseW * 0.48, y: Math.min(b.totalH * 0.34, b.flH * 0.9), z: -b.houseL * 0.08 }),
    },
    {
      id: 'walls',
      index: 3,
      code: 'WALL SYSTEM / 03',
      viLabel: 'Tường xây & tô trát',
      specNote: 'Gạch ống xây tường bao & ngăn phòng',
      unit: 'm²',
      qty: +(totalFloorArea * 1.78).toFixed(1),
      partIds: ['walls'],
      scanBandY: 0.44,
      side: 'left',
      slotIndex: 2,
      tone: 'cool',
      getWorldAnchor: (b) => ({ x: -b.houseW * 0.5, y: b.totalH * 0.52, z: b.houseL * 0.08 }),
    },
    {
      id: 'roof',
      index: 4,
      code: 'ROOF & TERRACE / 04',
      viLabel: 'Mái & sân thượng',
      specNote: `${roofType} · chống thấm & cách nhiệt`,
      unit: 'm²',
      qty: +(builtFootprint * 1.06 * roofSlopeFactor).toFixed(1),
      partIds: ['roof', 'struct:mai'],
      scanBandY: 0.89,
      side: 'left',
      slotIndex: 0,
      tone: 'champagne',
      getWorldAnchor: (b) => ({ x: -b.houseW * 0.2, y: b.totalH + 0.52, z: 0.05 }),
    },
    {
      id: 'doors',
      index: 5,
      code: 'DOORS & GLAZING / 05',
      viLabel: 'Cửa & hệ kính',
      specNote: `${ext.doorMaterial || 'Nhôm kính Xingfa'} · kính Low-E`,
      unit: 'm²',
      qty: +(houseW * totalH * windowRatio * 1.25 + floors * 4.8).toFixed(1),
      partIds: ['mainDoor', 'windows'],
      scanBandY: 0.35,
      side: 'right',
      slotIndex: 2,
      tone: 'cool',
      getWorldAnchor: (b) => ({ x: b.houseW * 0.22, y: b.flH * 0.58, z: b.houseL * 0.51 }),
    },
    {
      id: 'balcony',
      index: 6,
      code: 'BALCONY & RAILING / 06',
      viLabel: 'Ban công & lan can',
      specNote: 'Sàn vươn ban công & kính cường lực',
      unit: 'm²',
      qty: +(Math.max(1, floors - 1) * houseW * balconyDepth * 1.2 + Math.max(1, floors - 1) * houseW * 0.65).toFixed(1),
      partIds: ['balcony', 'railing'],
      scanBandY: 0.67,
      side: 'left',
      slotIndex: 1,
      tone: 'champagne',
      getWorldAnchor: (b) => ({ x: -b.houseW * 0.3, y: Math.min(b.totalH - 0.7, b.flH * 1.15), z: b.houseL * 0.56 }),
    },
    {
      id: 'exterior',
      index: 7,
      code: 'EXTERIOR FINISH / 07',
      viLabel: 'Hoàn thiện ngoại thất',
      specNote: `Ốp mặt tiền (${facadeMat}) & sơn ngoại thất`,
      unit: 'm²',
      qty: +(houseW * totalH * 1.28 + houseL * totalH * 0.34).toFixed(1),
      partIds: ['facade'],
      scanBandY: 0.78,
      side: 'right',
      slotIndex: 0,
      tone: 'champagne',
      getWorldAnchor: (b) => ({ x: b.houseW * 0.44, y: b.totalH * 0.76, z: b.houseL * 0.46 }),
    },
    {
      id: 'mep',
      index: 8,
      code: 'MEP SYSTEMS / 08',
      viLabel: 'Hệ thống điện nước',
      specNote: 'Điện âm tường, cấp thoát nước & chờ ĐHKK',
      unit: 'm²',
      qty: totalFloorArea,
      partIds: ['mep:electric', 'mep:waterSupply', 'mep:hvac', 'walls'],
      scanBandY: 0.56,
      side: 'right',
      slotIndex: 1,
      tone: 'cool',
      getWorldAnchor: (b) => ({ x: b.houseW * 0.48, y: b.totalH * 0.56, z: -b.houseL * 0.16 }),
    },
    {
      id: 'landscape',
      index: 9,
      code: 'LANDSCAPE & YARD / 09',
      viLabel: 'Cảnh quan & sân vườn',
      specNote: 'Sân lát đá, cổng hàng rào & tiểu cảnh',
      unit: 'm²',
      qty: Math.max(16, Math.round(footprint * 0.4)),
      partIds: ['garden', 'gateFence'],
      scanBandY: 0.14,
      side: 'right',
      slotIndex: 3,
      tone: 'cool',
      getWorldAnchor: (b) => ({ x: b.houseW * 0.52, y: 0.4, z: b.houseL * 0.62 }),
    },
  ];

  // Calculate unit prices and exact subtotals so qty * unitPrice === estVnd
  const computed = rawDefs.map((def) => {
    const shareTargetVnd = targetTotalVnd * (rawWeights[def.id] / weightSum);
    const unitPriceVnd = roundToStep(shareTargetVnd / Math.max(1, def.qty), 10_000);
    const estVnd = Math.round(def.qty * unitPriceVnd);
    return {
      ...def,
      unitPriceVnd,
      estVnd,
      sharePct: 0,
    };
  });

  const totalEstVnd = computed.reduce((acc, it) => acc + it.estVnd, 0) || 1;
  computed.forEach((it) => {
    it.sharePct = +((it.estVnd / totalEstVnd) * 100).toFixed(1);
  });

  return {
    items: computed,
    totalEstVnd,
    minVnd: Math.round((Number(budget?.minM) || 1200) * 1_000_000),
    maxVnd: Math.round((Number(budget?.maxM) || 1600) * 1_000_000),
    tierId: budget?.tier?.id || 'standard',
    tierLabel: budget?.tier?.label || 'Tiêu chuẩn',
    totalFloorArea,
  };
}

/**
 * Interactive 3D Financial Analysis HUD Controller overlaid on #studio-3d-shell in Stage 03.
 */
export class Stage3BudgetHudController {
  constructor(containerEl, engine, callbacks = {}) {
    this.container = containerEl;
    this.engine = engine;
    this.callbacks = callbacks;

    this.active = false;
    this.disposed = false;
    this.breakdown = null;

    // Interactive focus state
    this.hoveredItemId = null;
    this.lockedItemId = null;

    // Entry bottom-to-top scan state
    this.scanActive = false;
    this.scanProgress = 1; // 0..1
    this.scanDurationMs = 4200;
    this.scanStartTs = 0;

    // Per-item animation state (for both scan reveal and smooth tier transitions)
    this.itemStates = new Map();
    this.tierAnimActive = false;
    this.tierAnimStartTs = 0;
    this.tierAnimDurationMs = 640;
    this.totalAnimFrom = 0;
    this.totalAnimTo = 0;
    this.totalCurrentVnd = 0;

    // Pre-allocated projection scratch object (zero per-frame allocations)
    this._projOut = { x: 0, y: 0, visible: false };
    this._rafId = 0;
    this._lastFocusPartKey = '';

    // DOM refs created once on mount
    this.svgEl = null;
    this.calloutLayerEl = null;
    this.topStripEl = null;
    this.detailStripEl = null;
    this.domMap = new Map(); // itemId -> { group, line, elbowDot, anchorRing, anchorDot, card, qtyEl, unitEl, costEl, pctEl, barEl }

    this._buildDom();
  }

  _buildDom() {
    if (!this.container) return;
    this.container.innerHTML = '';

    // 1. Full-viewport crisp SVG layer for thin technical leader lines & 3D anchor reticles
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 's3-hud-svg');
    svg.setAttribute('aria-hidden', 'true');
    this.container.appendChild(svg);
    this.svgEl = svg;

    // 2. Compact floating Top Telemetry Bar (Total Est. + Tier + Scan Status + Replay)
    const topStrip = document.createElement('div');
    topStrip.className = 's3-telemetry-strip';
    topStrip.innerHTML = `
      <div class="s3-telemetry-left">
        <span class="s3-telemetry-tag">3D FINANCIAL HUD</span>
        <span class="s3-telemetry-status" data-s3-status>ĐANG PHÂN TÍCH 00/09</span>
      </div>
      <div class="s3-telemetry-center">
        <span class="s3-telemetry-lbl">TỔNG TẠM TÍNH (SƠ BỘ)</span>
        <strong class="s3-telemetry-total" data-s3-total>0 đ</strong>
      </div>
      <div class="s3-telemetry-right">
        <span class="s3-telemetry-tier" data-s3-tier>Tiêu chuẩn</span>
        <button type="button" class="s3-replay-btn" data-s3-replay title="Chạy lại hiệu ứng quét phân tích chi phí 3D">
          Quét lại
        </button>
      </div>
    `;
    this.container.appendChild(topStrip);
    this.topStripEl = topStrip;
    this.statusTextEl = topStrip.querySelector('[data-s3-status]');
    this.totalTextEl = topStrip.querySelector('[data-s3-total]');
    this.tierTextEl = topStrip.querySelector('[data-s3-tier]');

    const replayBtn = topStrip.querySelector('[data-s3-replay]');
    if (replayBtn) {
      replayBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (this.breakdown) {
          this.startAnalysisScan(this.breakdown);
        }
      });
    }

    // 3. Floating Callouts Container (pointer-events: none on layer, auto on callouts)
    const calloutLayer = document.createElement('div');
    calloutLayer.className = 's3-callouts-layer';
    this.container.appendChild(calloutLayer);
    this.calloutLayerEl = calloutLayer;

    // 4. Compact Floating Detail Readout (shown when hovering/selecting any 3D part or callout)
    const detailStrip = document.createElement('div');
    detailStrip.className = 's3-focus-detail';
    detailStrip.hidden = true;
    this.container.appendChild(detailStrip);
    this.detailStripEl = detailStrip;
  }

  _ensureItemElements(items) {
    if (!this.svgEl || !this.calloutLayerEl) return;
    if (this.domMap.size === items.length) return;

    this.svgEl.innerHTML = '';
    this.calloutLayerEl.innerHTML = '';
    this.domMap.clear();

    items.forEach((item) => {
      // SVG group: anchor outer ring + anchor core dot + bent technical leader polyline
      const g = document.createElementNS(SVG_NS, 'g');
      g.setAttribute('class', `s3-leader-group is-tone-${item.tone}`);
      g.dataset.itemId = item.id;

      const line = document.createElementNS(SVG_NS, 'path');
      line.setAttribute('class', 's3-leader-path');
      line.setAttribute('fill', 'none');

      const anchorRing = document.createElementNS(SVG_NS, 'circle');
      anchorRing.setAttribute('class', 's3-anchor-ring');
      anchorRing.setAttribute('r', '5.5');

      const anchorDot = document.createElementNS(SVG_NS, 'circle');
      anchorDot.setAttribute('class', 's3-anchor-dot');
      anchorDot.setAttribute('r', '2.3');

      const elbowDot = document.createElementNS(SVG_NS, 'circle');
      elbowDot.setAttribute('class', 's3-elbow-dot');
      elbowDot.setAttribute('r', '1.8');

      g.appendChild(line);
      g.appendChild(anchorRing);
      g.appendChild(anchorDot);
      g.appendChild(elbowDot);
      this.svgEl.appendChild(g);

      // Lightweight floating HUD callout (NOT a bulky dashboard card)
      const card = document.createElement('button');
      card.type = 'button';
      card.className = `s3-callout is-side-${item.side} is-tone-${item.tone}`;
      card.dataset.s3Item = item.id;
      card.innerHTML = `
        <div class="s3-callout-head">
          <span class="s3-callout-code">${item.code}</span>
          <span class="s3-callout-pct" data-pct>0%</span>
        </div>
        <div class="s3-callout-vi">${item.viLabel}</div>
        <div class="s3-callout-metrics">
          <span class="s3-callout-qty" data-qty>0 ${item.unit}</span>
          <span class="s3-callout-sep">·</span>
          <span class="s3-callout-unit" data-unit>0 đ/${item.unit}</span>
        </div>
        <div class="s3-callout-est-row">
          <span class="s3-callout-est-lbl">EST.</span>
          <strong class="s3-callout-cost" data-cost>0 đ</strong>
        </div>
        <div class="s3-callout-bar-track">
          <span class="s3-callout-bar-fill" data-bar style="width:0%"></span>
        </div>
      `;

      card.addEventListener('pointerenter', () => {
        this.hoveredItemId = item.id;
        this._syncFocusVisuals();
      });
      card.addEventListener('pointerleave', () => {
        if (this.hoveredItemId === item.id) {
          this.hoveredItemId = null;
          this._syncFocusVisuals();
        }
      });
      card.addEventListener('click', (e) => {
        e.stopPropagation();
        this.lockedItemId = this.lockedItemId === item.id ? null : item.id;
        this.engine?.stopStage3AutoRotate?.();
        this._syncFocusVisuals();
      });

      this.calloutLayerEl.appendChild(card);

      this.domMap.set(item.id, {
        group: g,
        line,
        anchorRing,
        anchorDot,
        elbowDot,
        card,
        qtyEl: card.querySelector('[data-qty]'),
        unitEl: card.querySelector('[data-unit]'),
        costEl: card.querySelector('[data-cost]'),
        pctEl: card.querySelector('[data-pct]'),
        barEl: card.querySelector('[data-bar]'),
      });
    });
  }

  /**
   * Activates Stage 03 3D Financial Analysis HUD and launches the bottom-to-top scan sequence.
   */
  activate(state, budget, { runScan = true } = {}) {
    this.active = true;
    if (this.container) this.container.hidden = false;

    const nextBreakdown = computeStage3EngineeringBreakdown(state, budget);
    this._ensureItemElements(nextBreakdown.items);
    this.breakdown = nextBreakdown;
    this.hoveredItemId = null;
    this.lockedItemId = null;

    if (this.tierTextEl) {
      this.tierTextEl.textContent = nextBreakdown.tierLabel;
    }

    if (runScan) {
      this.startAnalysisScan(nextBreakdown);
    } else {
      this.scanActive = false;
      this.scanProgress = 1;
      this.totalCurrentVnd = nextBreakdown.totalEstVnd;
      nextBreakdown.items.forEach((it) => {
        this.itemStates.set(it.id, {
          reveal: 1,
          revealStartTs: 0,
          qtyFrom: it.qty,
          qtyTo: it.qty,
          unitFrom: it.unitPriceVnd,
          unitTo: it.unitPriceVnd,
          estFrom: it.estVnd,
          estTo: it.estVnd,
          pctFrom: it.sharePct,
          pctTo: it.sharePct,
          curEst: it.estVnd,
        });
      });
      this._renderItemValues(performance.now());
      this.updateProjection();
    }

    this._syncFocusVisuals();
  }

  /**
   * Deactivates HUD cleanly when leaving Stage 03 (no impact on any other stage).
   */
  deactivate() {
    this.active = false;
    this.scanActive = false;
    this.tierAnimActive = false;
    this.hoveredItemId = null;
    this.lockedItemId = null;
    this._lastFocusPartKey = '';
    if (this._rafId) {
      window.cancelAnimationFrame(this._rafId);
      this._rafId = 0;
    }
    if (this.container) this.container.hidden = true;
    this.engine?.setStage3ScanState?.({ active: false, progress: 1, highlightPartIds: [] });
    this.engine?.setStage3FocusParts?.([]);
  }

  /**
   * Plays the refined bottom-to-top architectural scan & sequential cost count-up.
   */
  startAnalysisScan(breakdown) {
    this.breakdown = breakdown;
    this._ensureItemElements(breakdown.items);
    this.hoveredItemId = null;
    this.lockedItemId = null;
    this.tierAnimActive = false;

    this.scanActive = true;
    this.scanProgress = 0;
    this.scanStartTs = performance.now();
    this.totalCurrentVnd = 0;

    breakdown.items.forEach((it) => {
      this.itemStates.set(it.id, {
        reveal: 0,
        revealStartTs: 0,
        qtyFrom: 0,
        qtyTo: it.qty,
        unitFrom: 0,
        unitTo: it.unitPriceVnd,
        estFrom: 0,
        estTo: it.estVnd,
        pctFrom: 0,
        pctTo: it.sharePct,
        curEst: 0,
      });
    });

    if (this.tierTextEl) {
      this.tierTextEl.textContent = breakdown.tierLabel;
    }

    this._syncFocusVisuals();
    this._ensureAnimLoop();
  }

  /**
   * Smoothly interpolates all 9 floating callouts & total budget when investment tier or specs change
   * WITHOUT rebuilding the 3D house model or restarting the scan!
   */
  updateData(state, budget, { animateNumbers = true } = {}) {
    if (!this.active) return;
    const nextBreakdown = computeStage3EngineeringBreakdown(state, budget);
    this._ensureItemElements(nextBreakdown.items);

    const now = performance.now();
    const prevTotal = this.totalCurrentVnd || this.breakdown?.totalEstVnd || nextBreakdown.totalEstVnd;
    this.breakdown = nextBreakdown;

    if (this.tierTextEl) {
      this.tierTextEl.textContent = nextBreakdown.tierLabel;
    }

    if (this.scanActive) {
      // Update scan targets seamlessly mid-scan
      nextBreakdown.items.forEach((it) => {
        const st = this.itemStates.get(it.id);
        if (st) {
          st.qtyTo = it.qty;
          st.unitTo = it.unitPriceVnd;
          st.estTo = it.estVnd;
          st.pctTo = it.sharePct;
        }
      });
      return;
    }

    if (animateNumbers) {
      this.tierAnimActive = true;
      this.tierAnimStartTs = now;
      this.totalAnimFrom = prevTotal;
      this.totalAnimTo = nextBreakdown.totalEstVnd;

      nextBreakdown.items.forEach((it) => {
        const prev = this.itemStates.get(it.id);
        this.itemStates.set(it.id, {
          reveal: 1,
          revealStartTs: 0,
          qtyFrom: prev ? prev.qtyTo : it.qty,
          qtyTo: it.qty,
          unitFrom: prev ? prev.unitTo : it.unitPriceVnd,
          unitTo: it.unitPriceVnd,
          estFrom: prev ? prev.curEst : it.estVnd,
          estTo: it.estVnd,
          pctFrom: prev ? prev.pctTo : it.sharePct,
          pctTo: it.sharePct,
          curEst: prev ? prev.curEst : it.estVnd,
        });
      });
      this._ensureAnimLoop();
    } else {
      this.totalCurrentVnd = nextBreakdown.totalEstVnd;
      nextBreakdown.items.forEach((it) => {
        this.itemStates.set(it.id, {
          reveal: 1,
          revealStartTs: 0,
          qtyFrom: it.qty,
          qtyTo: it.qty,
          unitFrom: it.unitPriceVnd,
          unitTo: it.unitPriceVnd,
          estFrom: it.estVnd,
          estTo: it.estVnd,
          pctFrom: it.sharePct,
          pctTo: it.sharePct,
          curEst: it.estVnd,
        });
      });
      this._renderItemValues(now);
    }

    this._syncFocusVisuals();
  }

  /**
   * Maps a hovered 3D mesh partId from House3DEngine to the matching Stage 03 budget group.
   */
  handle3DPartHover(partId) {
    if (!this.active || !this.breakdown) return;
    if (!partId) {
      if (this.hoveredItemId !== null) {
        this.hoveredItemId = null;
        this._syncFocusVisuals();
      }
      return;
    }
    const matched = this._findItemByPartId(partId);
    const nextId = matched ? matched.id : null;
    if (this.hoveredItemId !== nextId) {
      this.hoveredItemId = nextId;
      this._syncFocusVisuals();
    }
  }

  /**
   * Maps a clicked 3D mesh partId from House3DEngine to lock/unlock focus on that cost group.
   */
  handle3DPartSelect(partId) {
    if (!this.active || !this.breakdown) return;
    const matched = this._findItemByPartId(partId);
    if (!matched) {
      this.lockedItemId = null;
    } else {
      this.lockedItemId = this.lockedItemId === matched.id ? null : matched.id;
    }
    this._syncFocusVisuals();
  }

  _findItemByPartId(partId) {
    if (!this.breakdown || !partId) return null;
    // Prefer direct specific matches first before fallback 'walls'
    const directMap = {
      'struct:mong': 'foundation',
      'struct:cot': 'frame',
      'struct:dam': 'frame',
      'struct:san': 'frame',
      'struct:mai': 'roof',
      roof: 'roof',
      mainDoor: 'doors',
      windows: 'doors',
      balcony: 'balcony',
      railing: 'balcony',
      facade: 'exterior',
      garden: 'landscape',
      gateFence: 'landscape',
      walls: 'walls',
    };
    const directId = directMap[partId];
    if (directId) {
      return this.breakdown.items.find((it) => it.id === directId) || null;
    }
    if (String(partId).startsWith('mep:')) {
      return this.breakdown.items.find((it) => it.id === 'mep') || null;
    }
    return this.breakdown.items.find((it) => it.partIds.includes(partId)) || null;
  }

  _ensureAnimLoop() {
    if (this._rafId || this.disposed) return;
    const step = (ts) => {
      if (this.disposed || !this.active) {
        this._rafId = 0;
        return;
      }
      let keepRunning = false;

      if (this.scanActive) {
        const rawP = clamp((ts - this.scanStartTs) / this.scanDurationMs, 0, 1);
        this.scanProgress = easeInOutSine(rawP);

        // Determine currently scanned 3D component band for gentle emissive highlight
        const activeHighlightParts = [];
        let revealedCount = 0;

        this.breakdown.items.forEach((it) => {
          const st = this.itemStates.get(it.id);
          if (!st) return;
          if (this.scanProgress >= it.scanBandY) {
            if (!st.revealStartTs) st.revealStartTs = ts;
            const localT = clamp((ts - st.revealStartTs) / 680, 0, 1);
            st.reveal = easeOutCubic(localT);
            revealedCount += 1;
            if (Math.abs(this.scanProgress - it.scanBandY) < 0.14) {
              it.partIds.forEach((p) => activeHighlightParts.push(p));
            }
          }
        });

        this.engine?.setStage3ScanState?.({
          active: rawP < 0.99,
          progress: this.scanProgress,
          highlightPartIds: activeHighlightParts,
        });

        this._renderItemValues(ts);

        if (this.statusTextEl) {
          if (rawP < 1) {
            this.statusTextEl.textContent = `QUÉT PHÂN TÍCH ${String(revealedCount).padStart(2, '0')}/09`;
          } else {
            this.statusTextEl.textContent = 'HOÀN TẤT 09 HẠNG MỤC';
          }
        }

        // Wait until all count-ups finish (~720ms after rawP hits 1)
        const allFinished =
          rawP >= 1 &&
          this.breakdown.items.every((it) => {
            const st = this.itemStates.get(it.id);
            return st && st.reveal >= 0.999;
          });

        if (allFinished) {
          this.scanActive = false;
          this.scanProgress = 1;
          this.totalCurrentVnd = this.breakdown.totalEstVnd;
          this.engine?.setStage3ScanState?.({ active: false, progress: 1, highlightPartIds: [] });
          this._renderItemValues(ts);
          this._syncFocusVisuals();
          if (typeof this.callbacks.onScanComplete === 'function') {
            this.callbacks.onScanComplete(this.breakdown);
          }
        } else {
          keepRunning = true;
        }
      } else if (this.tierAnimActive) {
        const rawT = clamp((ts - this.tierAnimStartTs) / this.tierAnimDurationMs, 0, 1);
        const eased = easeOutCubic(rawT);
        this.totalCurrentVnd = this.totalAnimFrom + (this.totalAnimTo - this.totalAnimFrom) * eased;

        this.breakdown.items.forEach((it) => {
          const st = this.itemStates.get(it.id);
          if (!st) return;
          st.curEst = st.estFrom + (st.estTo - st.estFrom) * eased;
        });

        this._renderItemValues(ts, eased);

        if (rawT >= 1) {
          this.tierAnimActive = false;
          this.totalCurrentVnd = this.breakdown.totalEstVnd;
          this._renderItemValues(ts, 1);
        } else {
          keepRunning = true;
        }
      }

      this.updateProjection();

      if (keepRunning) {
        this._rafId = window.requestAnimationFrame(step);
      } else {
        this._rafId = 0;
      }
    };

    this._rafId = window.requestAnimationFrame(step);
  }

  _renderItemValues(nowTs, tierEased = 1) {
    if (!this.breakdown) return;
    let runningTotal = 0;

    this.breakdown.items.forEach((it) => {
      const dom = this.domMap.get(it.id);
      const st = this.itemStates.get(it.id);
      if (!dom || !st) return;

      let qtyVal = it.qty;
      let unitVal = it.unitPriceVnd;
      let estVal = it.estVnd;
      let pctVal = it.sharePct;

      if (this.scanActive) {
        const p = st.reveal;
        qtyVal = it.qty * p;
        unitVal = it.unitPriceVnd * p;
        estVal = it.estVnd * p;
        pctVal = it.sharePct * p;
        st.curEst = estVal;
      } else if (this.tierAnimActive) {
        qtyVal = st.qtyFrom + (st.qtyTo - st.qtyFrom) * tierEased;
        unitVal = st.unitFrom + (st.unitTo - st.unitFrom) * tierEased;
        estVal = st.estFrom + (st.estTo - st.estFrom) * tierEased;
        pctVal = st.pctFrom + (st.pctTo - st.pctFrom) * tierEased;
        st.curEst = estVal;
      } else {
        st.curEst = it.estVnd;
      }

      runningTotal += estVal;

      const visible = st.reveal > 0.02;
      dom.card.classList.toggle('is-revealed', visible);
      dom.group.classList.toggle('is-revealed', visible);

      if (visible) {
        dom.qtyEl.textContent = formatQty(qtyVal, it.unit);
        dom.unitEl.textContent = `${Math.round(unitVal).toLocaleString('vi-VN')} đ/${it.unit}`;
        dom.costEl.textContent = formatVndCompact(estVal);
        dom.pctEl.textContent = `${pctVal.toFixed(1)}%`;
        dom.barEl.style.width = `${clamp(pctVal * 2.8, 4, 100).toFixed(1)}%`;
      }
    });

    if (this.scanActive) {
      this.totalCurrentVnd = runningTotal;
    }

    if (this.totalTextEl) {
      this.totalTextEl.textContent = formatVndFull(this.totalCurrentVnd);
    }

    if (!this.scanActive && this.statusTextEl) {
      this.statusTextEl.textContent = `09 HẠNG MỤC · ${this.breakdown.totalFloorArea} m²`;
    }
  }

  _syncFocusVisuals() {
    if (!this.breakdown) return;
    const focusedId = this.hoveredItemId || this.lockedItemId;
    const focusedItem = focusedId ? this.breakdown.items.find((it) => it.id === focusedId) : null;

    this.breakdown.items.forEach((it) => {
      const dom = this.domMap.get(it.id);
      if (!dom) return;
      const isFocused = Boolean(focusedId && it.id === focusedId);
      const isDimmed = Boolean(focusedId && it.id !== focusedId);
      dom.card.classList.toggle('is-focused', isFocused);
      dom.card.classList.toggle('is-locked', this.lockedItemId === it.id);
      dom.card.classList.toggle('is-dimmed', isDimmed);
      dom.group.classList.toggle('is-focused', isFocused);
      dom.group.classList.toggle('is-dimmed', isDimmed);
    });

    // Notify 3D engine to gently highlight focused mesh group(s) (never altering material colors!)
    if (!this.scanActive) {
      const nextParts = focusedItem ? focusedItem.partIds : [];
      const key = nextParts.join(',');
      if (key !== this._lastFocusPartKey) {
        this._lastFocusPartKey = key;
        this.engine?.setStage3FocusParts?.(nextParts);
      }
    }

    // Show compact floating technical breakdown strip for the focused component
    if (this.detailStripEl) {
      if (focusedItem) {
        this.detailStripEl.hidden = false;
        this.detailStripEl.innerHTML = `
          <div class="s3-focus-top">
            <span class="s3-focus-code">${focusedItem.code}</span>
            <strong class="s3-focus-name">${focusedItem.viLabel}</strong>
            <span class="s3-focus-spec">${focusedItem.specNote}</span>
          </div>
          <div class="s3-focus-stats">
            <span>Khối lượng: <strong>${formatQty(focusedItem.qty, focusedItem.unit)}</strong></span>
            <span>Đơn giá: <strong>${focusedItem.unitPriceVnd.toLocaleString('vi-VN')} đ/${focusedItem.unit}</strong></span>
            <span>Tạm tính: <strong class="is-champagne">${formatVndFull(focusedItem.estVnd)}</strong> (${focusedItem.sharePct.toFixed(1)}%)</span>
            <span class="s3-focus-disclaimer">Ước tính sơ bộ · chưa phải dự toán chính thức</span>
          </div>
        `;
      } else {
        this.detailStripEl.hidden = true;
      }
    }
  }

  /**
   * Projects all 9 3D world anchor coordinates to 2D canvas coordinates and updates SVG leader paths
   * & anti-collision floating callout positions. Called from House3DEngine's render callback (60fps).
   */
  updateProjection() {
    if (!this.active || !this.breakdown || !this.engine || !this.container) return;
    const width = this.container.clientWidth;
    const height = this.container.clientHeight;
    if (width < 120 || height < 120) return;

    // Keep SVG viewBox synced with live container size
    if (this.svgEl.getAttribute('width') !== String(width) || this.svgEl.getAttribute('height') !== String(height)) {
      this.svgEl.setAttribute('width', String(width));
      this.svgEl.setAttribute('height', String(height));
      this.svgEl.setAttribute('viewBox', `0 0 ${width} ${height}`);
    }

    const bounds = this.engine.houseBounds || {
      houseW: 5,
      houseL: 10,
      floors: 3,
      flH: 3.4,
      totalH: 10.2,
    };

    const compact = width < 680;
    this.container.classList.toggle('is-compact', compact);

    // Safe flank layout geometry (never covers left/right icon rails, top HUD, bottom quick dock, or central 3D house!)
    const railInset = compact ? 50 : 64;
    const calloutW = compact ? 136 : width < 900 ? 174 : 196;
    const topSafe = compact ? 84 : 90;
    const bottomSafe = compact ? 52 : 58;
    const usableH = Math.max(180, height - topSafe - bottomSafe);

    const leftItems = [];
    const rightItems = [];

    this.breakdown.items.forEach((it) => {
      const wp = it.getWorldAnchor(bounds);
      this.engine.projectWorldPoint(wp.x, wp.y, wp.z, this._projOut);
      const entry = {
        item: it,
        ax: this._projOut.x,
        ay: this._projOut.y,
        visible: this._projOut.visible,
      };
      if (it.side === 'left') leftItems.push(entry);
      else rightItems.push(entry);
    });

    const layoutColumn = (entries, isLeft) => {
      const count = entries.length;
      if (!count) return;
      const slotStep = usableH / count;
      const denseCol = slotStep < 84;
      const fallbackCardH = denseCol ? Math.min(54, Math.max(42, slotStep - 6)) : Math.min(62, Math.max(46, slotStep - 6));

      // Sort strictly by slotIndex so vertical order stays calm and predictable while orbiting
      entries.sort((a, b) => a.item.slotIndex - b.item.slotIndex);

      // Measure actual rendered heights and enforce strict vertical separation (zero overlap)
      const minGap = 6;
      const measured = entries.map((en, idx) => {
        const dom = this.domMap.get(en.item.id);
        const cardEl = dom?.card;
        if (cardEl) {
          cardEl.style.width = `${calloutW}px`;
          cardEl.classList.toggle('is-dense', denseCol);
        }
        const h = cardEl ? Math.max(40, cardEl.offsetHeight || fallbackCardH) : fallbackCardH;
        const laneCenterY = topSafe + slotStep * (idx + 0.5);
        const biasY = clamp((en.ay - laneCenterY) * 0.12, -slotStep * 0.12, slotStep * 0.12);
        const idealTop = clamp(laneCenterY + biasY - h * 0.5, topSafe, height - bottomSafe - h);
        return { en, dom, h, top: idealTop };
      });

      for (let i = 1; i < measured.length; i += 1) {
        const minTop = measured[i - 1].top + measured[i - 1].h + minGap;
        if (measured[i].top < minTop) {
          measured[i].top = minTop;
        }
      }
      const last = measured[measured.length - 1];
      const overflow = last.top + last.h - (height - bottomSafe);
      if (overflow > 0) {
        last.top = Math.max(topSafe, last.top - overflow);
        for (let i = measured.length - 2; i >= 0; i -= 1) {
          const maxTop = measured[i + 1].top - measured[i].h - minGap;
          if (measured[i].top > maxTop) {
            measured[i].top = maxTop;
          }
        }
      }

      measured.forEach(({ en, dom, h, top }) => {
        const st = this.itemStates.get(en.item.id);
        if (!dom || !st) return;

        const cardTop = Math.round(top);
        const labelY = cardTop + h * 0.5;
        const cardX = isLeft ? railInset : width - railInset - calloutW;
        const labelEdgeX = isLeft ? cardX + calloutW + 2 : cardX - 2;

        // Place floating HUD callout via GPU transform
        dom.card.style.transform = `translate3d(${Math.round(cardX)}px, ${cardTop}px, 0)`;

        // Clamp 3D anchor inside viewport so lines never fly wildly off-screen
        const ax = clamp(en.ax, 24, width - 24);
        const ay = clamp(en.ay, 32, height - 32);

        // Crisp 45° architectural elbow between 3D anchor and horizontal callout leader
        const dy = labelY - ay;
        const dxAvail = Math.abs(labelEdgeX - ax);
        const diagStep = Math.min(Math.abs(dy) * 0.72, dxAvail * 0.45, 36);
        const elbowX = isLeft
          ? Math.max(labelEdgeX + 10, ax - diagStep)
          : Math.min(labelEdgeX - 10, ax + diagStep);

        const pathD = `M ${ax.toFixed(1)} ${ay.toFixed(1)} L ${elbowX.toFixed(1)} ${labelY.toFixed(1)} L ${labelEdgeX.toFixed(1)} ${labelY.toFixed(1)}`;
        dom.line.setAttribute('d', pathD);

        // Smooth stroke-dashoffset reveal during bottom-to-top scan
        const approxLen = Math.hypot(elbowX - ax, labelY - ay) + Math.abs(labelEdgeX - elbowX) + 4;
        const revealP = clamp(st.reveal * 1.25, 0, 1);
        dom.line.setAttribute('stroke-dasharray', `${approxLen.toFixed(1)}`);
        dom.line.setAttribute('stroke-dashoffset', `${((1 - revealP) * approxLen).toFixed(1)}`);

        dom.anchorRing.setAttribute('cx', ax.toFixed(1));
        dom.anchorRing.setAttribute('cy', ay.toFixed(1));
        dom.anchorDot.setAttribute('cx', ax.toFixed(1));
        dom.anchorDot.setAttribute('cy', ay.toFixed(1));
        dom.elbowDot.setAttribute('cx', elbowX.toFixed(1));
        dom.elbowDot.setAttribute('cy', labelY.toFixed(1));
      });
    };

    layoutColumn(leftItems, true);
    layoutColumn(rightItems, false);
  }

  dispose() {
    this.disposed = true;
    this.deactivate();
    if (this.container) this.container.innerHTML = '';
    this.domMap.clear();
  }
}
