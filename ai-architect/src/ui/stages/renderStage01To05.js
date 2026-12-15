import {
  filterAndRankDesignTemplates,
  findDesignTemplateById,
} from '../../data/designTemplateLibrary.js';
import { HOUSE_TEMPLATES } from '../../data/houseTemplates.js';
import {
  BIM_PARAM_GROUPS,
  BUDGET_TIERS,
  EXTERIOR_OPTIONS,
  HOLOGRAPHIC_MODELS,
} from '../../data/stagesData.js';
import { CREDIT_POLICY_CONFIG } from '../../services/platformServices.js';
import { STUDIO_PARTS } from '../../studio/materialLibrary.js';
import { ICONS } from '../icons.js';

function fmtVndBillion(millions) {
  if (millions >= 1000) {
    return `${(millions / 1000).toFixed(2).replace('.', ',')} tỷ đ`;
  }
  return `${Math.round(millions)} triệu đ`;
}

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function buildUnboxedSpecMeta(req, flow) {
  const c = flow?.collected || {};
  const parts = [];
  if (c.dimensions) {
    const area = Math.round(req.landWidth * req.landLength);
    parts.push(`${req.landWidth} × ${req.landLength}m (${area}m²)`);
  }
  if (c.floors) parts.push(`${req.floors} tầng`);
  if (c.bedrooms) parts.push(`${req.bedrooms} phòng ngủ`);
  if (c.style) parts.push(req.style);
  if (c.budget) {
    const bStr =
      req.targetBudgetM >= 1000
        ? `~${(req.targetBudgetM / 1000).toFixed(1).replace('.', ',').replace(',0', '')} tỷ`
        : `~${req.targetBudgetM} triệu`;
    parts.push(bStr);
  }
  return parts;
}

function renderStage01TemplateShowcase(state, { settled = false } = {}) {
  const req = state.requirements;
  const flow = state.stage1Flow || {};
  const zoomOpen = Boolean(flow.zoomTemplateOpen);
  const introKey = flow.introKey || 1;

  const ranked = filterAndRankDesignTemplates(req, {
    houseType: 'all',
    chipId: 'all',
  });

  const selectedState = state.selectedDesignTemplate;
  const activeTpl =
    findDesignTemplateById(selectedState?.templateId) ||
    findDesignTemplateById(flow.previewTemplateId) ||
    ranked.items[0];
  const editNotes = selectedState?.editNotes || [];
  const landArea = Math.round(req.landWidth * req.landLength);

  return `
    <div
      class="s1-cinema-stage has-2d-filmstrip ${settled ? 'is-settled' : 'is-entering'}"
      data-s1-cinema-stage
      data-s1-intro-key="${introKey}"
      data-s1-mode="template"
    >
      <!-- Layer 1: Soft Environmental Ambient Light -->
      <div class="s1-depth-ambient" aria-hidden="true"></div>

      <!-- Quiet Top-Left Unboxed Metadata & Top-Right Confirm Action -->
      <div class="s1-cinema-header">
        <div class="s1-cinema-caption">
          <div class="s1-cinema-kicker">Chốt mẫu thiết kế 2D · Thư viện chuẩn</div>
          <h3 class="s1-cinema-title">${escapeHtml(activeTpl?.name || 'Mẫu nhà thiết kế 2D')}</h3>
          <div class="s1-cinema-meta">
            <span>${req.landWidth} × ${req.landLength}m (${landArea}m²)</span>
            <span aria-hidden="true">·</span>
            <span>${req.floors} tầng</span>
            <span aria-hidden="true">·</span>
            <span>${escapeHtml(req.style)}</span>
            ${
              editNotes.length > 0
                ? `<span aria-hidden="true">·</span><span class="s1-cinema-meta-accent">${escapeHtml(editNotes.slice(-2).join(' · '))}</span>`
                : ''
            }
          </div>
        </div>

        <div class="s1-cinema-actions">
          <button
            type="button"
            class="s1-cinema-ghost-btn"
            data-s1-zoom-tpl
            title="Phóng to xem chi tiết ảnh 2D"
          >
            ${ICONS.expand}
            <span>Phóng to</span>
          </button>
          <button
            type="button"
            class="btn-champagne-sm"
            data-s1-proceed-stage2="${activeTpl?.id || ''}"
          >
            Chốt mẫu 2D & sang GĐ 2 →
          </button>
        </div>
      </div>

      <!-- 2.5D Depth Camera Stack (Zero 360° Spin, Subtle Perspective Parallax) -->
      <div class="s1-cinema-camera">
        <!-- Layer 2: Perspective Pedestal + Technical Hairlines -->
        <div class="s1-depth-pedestal" aria-hidden="true">
          <div class="s1-pedestal-plane">
            <div class="s1-pedestal-grid"></div>
            <div class="s1-pedestal-lines"></div>
            <div class="s1-pedestal-rim"></div>
          </div>
        </div>

        <!-- Layer 3: Ground Contact Shadow -->
        <div class="s1-depth-shadow" aria-hidden="true"></div>

        <!-- Layer 4 & 5: Transparent PNG House + Thin Scan Sheen & Rim Light -->
        <div class="s1-depth-house-wrap">
          <button
            type="button"
            class="s1-cinema-house-btn"
            data-s1-zoom-tpl
            title="Bấm phóng to xem chi tiết ảnh mẫu 2D"
          >
            <img
              src="${activeTpl?.image || ''}"
              alt="${escapeHtml(activeTpl?.name || 'Mẫu nhà 2D')}"
              class="s1-cinema-house-img"
              data-autofit-model
            />
          </button>
          <div class="s1-depth-scan-beam" aria-hidden="true"></div>
        </div>
      </div>

      <!-- Sleek Floating 2D Template Filmstrip (Only for picking the 2D reference image) -->
      <div class="s1-2d-filmstrip" role="listbox" aria-label="Chọn mẫu nhà 2D">
        <button
          type="button"
          class="s1-2d-card s1-2d-upload-card"
          data-s1-trigger-upload-tpl
          title="Tải ảnh mẫu nhà riêng từ thiết bị"
        >
          <span class="s1-2d-upload-ico">${ICONS.uploadImage}</span>
          <span>Tải mẫu riêng</span>
        </button>
        ${ranked.items
          .map((tpl) => {
            const isSelected = activeTpl && tpl.id === activeTpl.id;
            return `
              <button
                type="button"
                role="option"
                aria-selected="${isSelected}"
                class="s1-2d-card ${isSelected ? 'is-selected' : ''}"
                data-s1-select-design-tpl="${tpl.id}"
                title="${escapeHtml(tpl.name)}"
              >
                <div class="s1-2d-thumb">
                  <img
                    src="${tpl.image}"
                    data-tpl-thumb-src="${tpl.image}"
                    alt="${escapeHtml(tpl.shortName || tpl.name)}"
                    loading="lazy"
                  />
                </div>
                <span class="s1-2d-name">${escapeHtml(tpl.shortName || tpl.name)}</span>
              </button>
            `;
          })
          .join('')}
      </div>

      ${
        zoomOpen && activeTpl
          ? `
          <div class="s1-zoom-modal" role="dialog" aria-modal="true" aria-label="Xem chi tiết mẫu nhà 2D">
            <div class="s1-zoom-backdrop" data-s1-close-zoom></div>
            <div class="s1-zoom-dialog">
              <div class="s1-zoom-head">
                <div>
                  <h4>${escapeHtml(activeTpl.name)}</h4>
                  <span>${escapeHtml(activeTpl.houseTypeLabel)} · ${activeTpl.observedFloors} tầng mẫu · ${escapeHtml(activeTpl.style)}</span>
                </div>
                <button type="button" class="s1-decomp-close" data-s1-close-zoom aria-label="Đóng xem lớn">
                  ${ICONS.close}
                </button>
              </div>
              <div class="s1-zoom-stage">
                <img src="${activeTpl.image}" alt="${escapeHtml(activeTpl.name)}" />
              </div>
              <div class="s1-zoom-foot">
                <div class="s1-zoom-tags">
                  ${(activeTpl.estimatedMaterials || [])
                    .slice(0, 4)
                    .map((m) => `<span>${escapeHtml(m)}</span>`)
                    .join('')}
                </div>
                <button type="button" class="btn-champagne-sm" data-s1-proceed-stage2="${activeTpl.id}">
                  Chốt mẫu 2D này & sang GĐ 2 →
                </button>
              </div>
            </div>
          </div>
        `
          : ''
      }
    </div>
  `;
}

/**
 * STAGE 01 — Chat-First & AAA 2.5D Cinematic House Showcase
 * - Zero right-side parameter forms, zero thumbnail rows, zero material/CAD editors.
 * - Full 65-70% right showcase dedicated to the existing white 3D-massing representative PNG
 *   with layered 2.5D depth, perspective pedestal, ground contact shadow, reveal & scan sheen.
 */
export function renderStage01(state, _budget, options = {}) {
  if (state.stage1Flow?.choiceMode === 'template') {
    return renderStage01TemplateShowcase(state, options);
  }

  const req = state.requirements;
  const flow = state.stage1Flow || {};
  const holoToHouseId = {
    'holo-townhouse-3f': 'nha-pho',
    'holo-shophouse': 'shophouse',
    'holo-villa-pool': 'biet-thu',
    'holo-villa-jp': 'biet-thu',
    'holo-bungalow-mod': 'nha-cap-4',
    'holo-gable': 'nha-tien-che',
    'holo-garden': 'nha-vuon',
    'holo-row': 'nha-pho-lien-ke',
    'holo-apartment': 'can-ho-dich-vu',
    'holo-boarding': 'nha-tro',
  };
  const resolvedHouseTypeId =
    req.houseTypeId ||
    holoToHouseId[req.holoModelId] ||
    (state.selectedTemplateId && state.selectedTemplateId !== 'trang-chinh' ? state.selectedTemplateId : null) ||
    'nha-pho';
  const activeHouseTpl =
    HOUSE_TEMPLATES.find((t) => t.id === resolvedHouseTypeId) || HOUSE_TEMPLATES[0];
  const activeHolo =
    HOLOGRAPHIC_MODELS.find((m) => m.id === req.holoModelId) || HOLOGRAPHIC_MODELS[0];
  const repImageSrc = activeHouseTpl?.image || activeHolo.src;
  const houseLabel = flow.detectedHouseTypeLabel || activeHouseTpl?.name || activeHolo.label;
  const introKey = flow.introKey || 1;
  const settled = Boolean(options.settled);
  const specMeta = buildUnboxedSpecMeta(req, flow);

  return `
    <div
      class="s1-cinema-stage has-2d-filmstrip ${settled ? 'is-settled' : 'is-entering'}"
      data-s1-cinema-stage
      data-s1-intro-key="${introKey}"
      data-s1-mode="representative"
    >
      <!-- Layer 1: Soft Environmental Ambient Light -->
      <div class="s1-depth-ambient" aria-hidden="true"></div>

      <!-- Minimal Unboxed Architectural Readout (No forms, no pills, no editors) -->
      <div class="s1-cinema-header">
        <div class="s1-cinema-caption">
          <div class="s1-cinema-kicker">Phân loại kiểu nhà · ${escapeHtml(activeHouseTpl?.style || 'AI Architect')}</div>
          <h3 class="s1-cinema-title">${escapeHtml(houseLabel)}</h3>
          ${
            specMeta.length > 0
              ? `<div class="s1-cinema-meta">${specMeta
                  .map((p) => `<span>${escapeHtml(p)}</span>`)
                  .join('<span aria-hidden="true">·</span>')}</div>`
              : `<div class="s1-cinema-meta"><span>Chọn loại hình nhà hoặc mô tả yêu cầu trong khung chat để bắt đầu</span></div>`
          }
        </div>
      </div>

      <!-- 2.5D Depth Camera Stack (AAA Showcase Reveal + Subtle Pointer Parallax) -->
      <div class="s1-cinema-camera">
        <!-- Layer 2: Perspective Pedestal + Fine Architectural Grid Lines -->
        <div class="s1-depth-pedestal" aria-hidden="true">
          <div class="s1-pedestal-plane">
            <div class="s1-pedestal-grid"></div>
            <div class="s1-pedestal-lines"></div>
            <div class="s1-pedestal-rim"></div>
          </div>
        </div>

        <!-- Layer 3: Ground Contact Shadow (Anchors Foundation Firmly to Base) -->
        <div class="s1-depth-shadow" aria-hidden="true"></div>

        <!-- Layer 4 & 5: Original House Classification PNG + Thin Scan Sheen -->
        <div class="s1-depth-house-wrap">
          <img
            src="${repImageSrc}"
            alt="${escapeHtml(houseLabel)}"
            class="s1-cinema-house-img"
            data-autofit-model
          />
          <div class="s1-depth-scan-beam" aria-hidden="true"></div>
        </div>
      </div>

      <!-- Original Web 10 House-Type Classification Image Selector -->
      <div class="s1-2d-filmstrip" role="listbox" aria-label="Phân loại kiểu nhà">
        ${HOUSE_TEMPLATES.map((ht) => {
          const isSelected = activeHouseTpl && ht.id === activeHouseTpl.id;
          return `
            <button
              type="button"
              role="option"
              aria-selected="${isSelected}"
              class="s1-2d-card ${isSelected ? 'is-selected' : ''}"
              data-s1-pick-house-type="${ht.id}"
              title="${escapeHtml(ht.name)} · ${escapeHtml(ht.style)}"
            >
              <div class="s1-2d-thumb">
                <img
                  src="${escapeHtml(ht.imageWebpSmall || ht.image)}"
                  data-fb="${escapeHtml(ht.imageFallback || ht.image)}"
                  alt="${escapeHtml(ht.name)}"
                  width="180"
                  height="60"
                  loading="lazy"
                  decoding="async"
                  onerror="if(this.dataset.fb&&this.getAttribute('src')!==this.dataset.fb){this.src=this.dataset.fb;this.removeAttribute('data-fb');}"
                />
              </div>
              <span class="s1-2d-name">${escapeHtml(ht.name)}</span>
            </button>
          `;
        }).join('')}
      </div>
    </div>
  `;
}

/**
 * STAGE 02 — Thiết kế ngoại thất
 * - Phase '2d': Displays clean 2D Exterior Preview first (dedicated design template or custom idea)
 *   with explicit "Tiếp tục dựng mô hình 3D" unlock CTA (no auto-3D build).
 * - Phase '3d': Paired seamlessly below the live Interactive 3D Studio (existing behavior intact).
 */
export function renderStage02(state, budget) {
  const ext = state.exterior;
  const req = state.requirements;

  if (ext.phase !== '3d') {
    const designTpl =
      findDesignTemplateById(ext.previewTemplateId) ||
      findDesignTemplateById(state.selectedDesignTemplate?.templateId);
    const tpl =
      designTpl ||
      HOUSE_TEMPLATES.find((t) => t.id === ext.previewTemplateId) ||
      HOUSE_TEMPLATES[0];
    const previewSrc = ext.previewImageUrl || tpl.image;
    const isCustom = ext.source === 'custom';
    const titleLabel = ext.previewLabel || `Ngoại thất 2D · ${tpl.name}`;
    const editNotes = state.selectedDesignTemplate?.editNotes || [];

    return `
      <div class="stage-02-2d-shell">
        <div class="stage-visual-card stage-02-2d-card">
          <div class="stage-card-head">
            <div>
              <span class="stage-kicker">
                ${isCustom ? 'Phối cảnh ngoại thất 2D · Ý tưởng riêng (Demo Mode)' : 'Phối cảnh ngoại thất 2D · Mẫu thiết kế đã bóc tách 11 nhóm'}
              </span>
              <h3 class="stage-card-title">${escapeHtml(titleLabel)}</h3>
            </div>
            <div class="ws-inline-actions">
              <span class="stage-pill-badge">${req.landWidth} × ${req.landLength}m · ${req.floors} tầng · ${escapeHtml(req.style)}</span>
              <button type="button" class="mini-ghost-btn" data-chat-action="s1-rechoose-template">
                Đổi mẫu / Tùy biến
              </button>
            </div>
          </div>

          <div class="stage-02-2d-viewport">
            <div class="holo-pedestal-ring" aria-hidden="true"></div>
            ${
              editNotes.length > 0
                ? `<div class="s1-hero-overlay-badges">
                    ${editNotes
                      .slice(-4)
                      .map((n) => `<span class="s1-hero-chip is-edited">✓ ${escapeHtml(n)}</span>`)
                      .join('')}
                  </div>`
                : ''
            }
            <img
              src="${previewSrc}"
              alt="${escapeHtml(titleLabel)}"
              class="stage-02-2d-img"
              data-autofit-model
            />
          </div>

          <div class="stage-02-2d-footer">
            <div class="stage-02-2d-hint">
              ${ICONS.sparkles}
              <span>Bạn có thể nhập chỉnh sửa màu sắc, vật liệu trong khung chat bên trái hoặc dựng mô hình 3D tương tác theo đúng mẫu đã chọn.</span>
            </div>
            <button type="button" class="btn-champagne-primary" data-chat-action="s2-start-3d">
              Bắt đầu dựng 3D (${CREDIT_POLICY_CONFIG.stage2Build3DCostCredits} credit) →
            </button>
          </div>
        </div>
      </div>
    `;
  }

  if (ext.phase === '3d' && state.rightViewTab === 'image') {
    const extViews = state.cadfabric?.active
      ? (state.cadfabric?.bundle?.assets?.exteriorViews || []).filter((v) => !v.id?.startsWith('interior-'))
      : [];
    const visualFidelity = state.cadfabric?.bundle?.aiSynthesis?.visualFidelity || null;
    const fidelityScore = Number(visualFidelity?.score);
    const fidelityBadge =
      Number.isFinite(fidelityScore) && fidelityScore > 0
        ? `<span style="display:inline-flex;align-items:center;gap:6px;margin-top:6px;padding:3px 10px;border-radius:999px;font-size:11px;font-weight:600;background:rgba(16,185,129,0.14);color:#6ee7b7;border:1px solid rgba(16,185,129,0.32);">Khớp ảnh mẫu ${Math.round(fidelityScore)}% · Đã đối chiếu &amp; tối ưu 3D</span>`
        : '';
    return `
      <div class="stage-02-2d-shell">
        <div class="stage-visual-card stage-02-2d-card">
          <div class="stage-card-head">
            <div>
              <span class="stage-kicker">Blender 4.2 Cycles + OpenImageDenoise · AgX Photorealistic</span>
              <h3 class="stage-card-title">Thư viện phối cảnh thực từ mô hình OpenBIM (${extViews.length} góc)</h3>
              ${fidelityBadge}
            </div>
            <div class="ws-inline-actions">
              <button type="button" class="mini-ghost-btn" data-cf-render-archviz>
                ${ICONS.sparkles} <span>${extViews.length > 0 ? 'Kết xuất lại (Cycles 20s)' : 'Kết xuất Blender Cycles'}</span>
              </button>
              <button type="button" class="btn-champagne-sm" data-view-tab="3d">Quay lại mô hình 3D</button>
            </div>
          </div>

          ${
            extViews.length > 0
              ? `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:8px;">
                  ${extViews
                    .map(
                      (v) => `
                    <article class="ws-tpl-card cf-cycles-card is-active" style="overflow:hidden;">
                      <img src="${escapeHtml(v.url || v.thumbUrl)}" alt="${escapeHtml(v.label)}" style="width:100%;height:auto;aspect-ratio:16/9;padding:0;object-fit:cover;display:block;" loading="lazy" />
                      <div class="ws-tpl-info">
                        <strong>${escapeHtml(v.label)}</strong>
                        <span>Kết xuất thực từ blueprint_3d OpenBIM</span>
                      </div>
                    </article>`
                    )
                    .join('')}
                </div>`
              : `<div style="padding:28px 18px;text-align:center;color:#cbd5e1;">
                  <p style="margin-bottom:12px;">Chưa có ảnh render Blender 4.2 Cycles cho phiên bản hiện tại.</p>
                  <button type="button" class="btn-champagne-primary" data-cf-render-archviz>
                    ${ICONS.sparkles} Kết xuất ảnh Photorealistic (Ban ngày / Hoàng hôn / Đêm + Nội thất)
                  </button>
                </div>`
          }
        </div>
      </div>
    `;
  }

  const selectedPart = state.studio?.selectedPart || 'walls';
  const partMeta = STUDIO_PARTS.find((p) => p.id === selectedPart) || STUDIO_PARTS[0];
  const partMatCfg = state.studio?.partMaterials?.[selectedPart] || {};
  const activeHex = (partMatCfg.colorHex || '#F2EEE7').toUpperCase();
  const activeMatId = partMatCfg.materialId || '';
  const canUndo = (state.undoStack?.length || 0) > 0;
  const canRedo = (state.redoStack?.length || 0) > 0;

  const partSwatches = [
    { label: 'Trắng ngọc trai', hex: '#F3EFE8' },
    { label: 'Kem Champagne', hex: '#E8DEC9' },
    { label: 'Xám Titanium', hex: '#C6CDD3' },
    { label: 'Xám Slate', hex: '#505860' },
    { label: 'Nâu Gỗ ấm', hex: '#A47852' },
    { label: 'Xanh Olive', hex: '#7A8C78' },
  ];

  const materialGroups = [
    { id: 'paint', label: 'Sơn', matId: 'paint-pearl', facade: 'Sơn' },
    { id: 'wood', label: 'Gỗ', matId: 'wood-oak', facade: 'Gỗ' },
    { id: 'stone', label: 'Đá', matId: 'stone-travertine', facade: 'Đá' },
    { id: 'glass', label: 'Kính', matId: 'glass-lowe', facade: 'Sơn' },
    { id: 'brick', label: 'Gạch', matId: 'brick-arch', facade: 'Gạch' },
  ];

  const renderColorRow = (title = 'Màu sắc khu vực') => `
    <div class="param-section">
      <div class="param-label">${title}</div>
      <div class="swatch-row">
        ${partSwatches
          .map(
            (sw) => `
          <button
            type="button"
            class="color-swatch-btn ${activeHex === sw.hex.toUpperCase() ? 'is-active' : ''}"
            data-s2-part-color="${sw.hex}"
            data-s2-part-id="${selectedPart}"
            title="${sw.label}"
          >
            <span class="swatch-dot" style="background:${sw.hex}"></span>
            <span>${sw.label}</span>
          </button>
        `
          )
          .join('')}
      </div>
    </div>
  `;

  const renderMaterialRow = (title = 'Vật liệu bề mặt') => `
    <div class="param-section">
      <div class="param-label">${title}</div>
      <div class="chip-row">
        ${materialGroups
          .map(
            (mg) => `
          <button
            type="button"
            class="glass-chip ${activeMatId.startsWith(mg.id) ? 'is-active' : ''}"
            data-s2-part-mat="${mg.matId}"
            data-s2-part-facade="${mg.facade}"
            data-s2-part-id="${selectedPart}"
          >${mg.label}</button>
        `
          )
          .join('')}
      </div>
    </div>
  `;

  let contextualControlsHtml = '';

  if (selectedPart === 'walls' || selectedPart === 'facade') {
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        ${renderColorRow(`Màu sơn · ${partMeta.label}`)}
        ${renderMaterialRow(`Vật liệu · ${partMeta.label}`)}
      </div>
    `;
  } else if (selectedPart === 'mainDoor') {
    const doorStyles = [
      { id: 'single-modern', label: '1 cánh hiện đại' },
      { id: 'double-glass', label: '2 cánh kính' },
      { id: 'wood-pivot', label: 'Gỗ xoay Pivot' },
      { id: 'arched', label: 'Cửa vòm' },
    ];
    const doorSizes = [
      { id: 'small', label: 'Nhỏ (1.6m)' },
      { id: 'medium', label: 'Vừa (2.4m)' },
      { id: 'large', label: 'Lớn (3.2m)' },
    ];
    const doorPositions = [
      { id: 'left', label: 'Trái' },
      { id: 'center', label: 'Giữa' },
      { id: 'right', label: 'Phải' },
    ];
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Mẫu cửa đi</div>
          <div class="chip-row">
            ${doorStyles
              .map(
                (ds) => `
              <button type="button" class="glass-chip ${(ext.doorStyle || 'double-glass') === ds.id ? 'is-active' : ''}" data-s2-door-style="${ds.id}">${ds.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Chất liệu cửa đi</div>
          <div class="chip-row">
            ${EXTERIOR_OPTIONS.doorMaterials
              .map(
                (d) => `
              <button type="button" class="glass-chip ${ext.doorMaterial === d.id ? 'is-active' : ''}" data-s2-door="${d.id}">${d.id}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Kích thước cửa</div>
          <div class="chip-row">
            ${doorSizes
              .map(
                (sz) => `
              <button type="button" class="glass-chip ${(ext.doorSize || 'medium') === sz.id ? 'is-active' : ''}" data-s2-door-size="${sz.id}">${sz.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Vị trí cửa trên mặt tiền</div>
          <div class="chip-row">
            ${doorPositions
              .map(
                (pos) => `
              <button type="button" class="glass-chip ${(ext.doorPosition || 'center') === pos.id ? 'is-active' : ''}" data-s2-door-pos="${pos.id}">${pos.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
      </div>
    `;
  } else if (selectedPart === 'windows') {
    const winCount = Number(ext.windowCount ?? 3);
    const winStyles = [
      { id: 'sliding', label: 'Cửa lùa' },
      { id: 'casement', label: 'Mở quay' },
      { id: 'full-height', label: 'Kính tràn tầng' },
      { id: 'arched', label: 'Cửa sổ vòm' },
    ];
    const winSizes = [
      { id: 'small', label: 'Nhỏ' },
      { id: 'medium', label: 'Vừa' },
      { id: 'large', label: 'Lớn' },
    ];
    const winPositions = [
      { id: 'left', label: 'Trái' },
      { id: 'center', label: 'Giữa' },
      { id: 'right', label: 'Phải' },
    ];
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Thêm / Xóa cửa sổ (hiện có ${winCount} cửa)</div>
          <div class="chip-row">
            <button type="button" class="glass-chip" data-s2-win-delta="-1" ${winCount <= 1 ? 'disabled' : ''}>− Xóa cửa sổ</button>
            <span class="s2-count-badge">${winCount} cửa sổ</span>
            <button type="button" class="glass-chip is-active" data-s2-win-delta="1" ${winCount >= 6 ? 'disabled' : ''}>+ Thêm cửa sổ</button>
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Mẫu cửa sổ</div>
          <div class="chip-row">
            ${winStyles
              .map(
                (ws) => `
              <button type="button" class="glass-chip ${(ext.windowStyle || 'sliding') === ws.id ? 'is-active' : ''}" data-s2-win-style="${ws.id}">${ws.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Kích thước cửa sổ</div>
          <div class="chip-row">
            ${winSizes
              .map(
                (sz) => `
              <button type="button" class="glass-chip ${(ext.windowSize || 'medium') === sz.id ? 'is-active' : ''}" data-s2-win-size="${sz.id}">${sz.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Vị trí cửa sổ</div>
          <div class="chip-row">
            ${winPositions
              .map(
                (pos) => `
              <button type="button" class="glass-chip ${(ext.windowPosition || 'center') === pos.id ? 'is-active' : ''}" data-s2-win-pos="${pos.id}">${pos.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
      </div>
    `;
  } else if (selectedPart === 'balcony') {
    const balconyStyles = [
      { id: 'cantilever', label: 'Vươn thẳng' },
      { id: 'recessed', label: 'Ban công lõm' },
      { id: 'curved', label: 'Bo cong mềm' },
      { id: 'planter', label: 'Bồn cây viền' },
    ];
    const balconyDepths = [0.8, 1.0, 1.2, 1.5];
    const curDepth = Number(ext.balconyDepth ?? state.bim?.params?.balconyDepth ?? 1.2);
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Kiểu dáng ban công</div>
          <div class="chip-row">
            ${balconyStyles
              .map(
                (bs) => `
              <button type="button" class="glass-chip ${(ext.balconyStyle || 'cantilever') === bs.id ? 'is-active' : ''}" data-s2-balcony-style="${bs.id}">${bs.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Kích thước độ vươn (${curDepth.toFixed(1)}m)</div>
          <div class="chip-row">
            ${balconyDepths
              .map(
                (d) => `
              <button type="button" class="glass-chip ${Math.abs(curDepth - d) < 0.08 ? 'is-active' : ''}" data-s2-balcony-depth="${d}">${d.toFixed(1)} m</button>
            `
              )
              .join('')}
          </div>
        </div>
        ${renderColorRow('Màu sắc ban công')}
        ${renderMaterialRow('Vật liệu ốp ban công')}
      </div>
    `;
  } else if (selectedPart === 'railing') {
    const railTypes = [
      { id: 'glass', label: 'Lan can Kính' },
      { id: 'iron-bars', label: 'Lan can Sắt' },
      { id: 'wood-slats', label: 'Lan can Gỗ' },
    ];
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Chất liệu & kiểu lan can</div>
          <div class="chip-row">
            ${railTypes
              .map(
                (rt) => `
              <button type="button" class="glass-chip ${(ext.railingType || 'glass') === rt.id ? 'is-active' : ''}" data-s2-railing="${rt.id}">${rt.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        ${renderColorRow('Màu sắc khung / tay vịn lan can')}
      </div>
    `;
  } else if (selectedPart === 'roof') {
    const roofList = ['Mái bằng hiện đại', 'Mái Nhật', 'Mái Thái', 'Mái Pergola'];
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Kiểu mái công trình</div>
          <div class="chip-row">
            ${roofList
              .map((r) => {
                const curRoof = String(ext.roofType || '').toLowerCase();
                const normR = r.toLowerCase();
                const isActive =
                  curRoof === normR ||
                  (normR.includes('mái nhật') && curRoof.includes('nhật')) ||
                  (normR.includes('mái thái') && curRoof.includes('thái')) ||
                  (normR.includes('mái bằng') && curRoof.includes('bằng')) ||
                  (normR.includes('pergola') && curRoof.includes('pergola'));
                return `
              <button type="button" class="glass-chip ${isActive ? 'is-active' : ''}" data-s2-roof="${r}">${r}</button>
            `;
              })
              .join('')}
          </div>
        </div>
        ${renderColorRow('Màu sắc mái')}
        ${renderMaterialRow('Vật liệu mái')}
      </div>
    `;
  } else if (selectedPart === 'gateFence') {
    const gateStyles = [
      { id: 'modern-slat', label: 'Nan sắt hiện đại' },
      { id: 'wood-steel', label: 'Thép ốp gỗ' },
      { id: 'minimal-solid', label: 'Tường kín tối giản' },
      { id: 'open-none', label: 'Mở (không cổng)' },
    ];
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Mẫu hàng rào & cổng</div>
          <div class="chip-row">
            ${gateStyles
              .map(
                (gs) => `
              <button type="button" class="glass-chip ${(ext.gateStyle || 'modern-slat') === gs.id ? 'is-active' : ''}" data-s2-gate-style="${gs.id}">${gs.label}</button>
            `
              )
              .join('')}
          </div>
        </div>
        ${renderColorRow('Màu sắc hàng rào & cổng')}
      </div>
    `;
  } else {
    // garden / landscape
    const trees = Array.isArray(ext.trees) ? ext.trees : [];
    const selIdx = Math.min(Math.max(0, trees.length - 1), Number(ext.selectedTreeIndex) || 0);
    contextualControlsHtml = `
      <div class="stage-dock-grid-2">
        <div class="param-section">
          <div class="param-label">Cây xanh sân vườn (${trees.length} cây)</div>
          <div class="chip-row">
            <button type="button" class="glass-chip is-active" data-s2-tree-add ${trees.length >= 8 ? 'disabled' : ''}>+ Thêm cây xanh</button>
            <button type="button" class="glass-chip" data-s2-tree-remove ${trees.length === 0 ? 'disabled' : ''}>− Xóa cây đang chọn</button>
            ${trees
              .map(
                (tr, idx) => `
              <button type="button" class="glass-chip ${idx === selIdx ? 'is-active' : ''}" data-s2-tree-select="${idx}">Cây #${idx + 1}</button>
            `
              )
              .join('')}
          </div>
        </div>
        <div class="param-section">
          <div class="param-label">Di chuyển vị trí cây #${trees.length > 0 ? selIdx + 1 : '—'}</div>
          <div class="chip-row">
            <button type="button" class="glass-chip" data-s2-tree-move="left" ${trees.length === 0 ? 'disabled' : ''}>← Trái</button>
            <button type="button" class="glass-chip" data-s2-tree-move="right" ${trees.length === 0 ? 'disabled' : ''}>Phải →</button>
            <button type="button" class="glass-chip" data-s2-tree-move="forward" ${trees.length === 0 ? 'disabled' : ''}>↓ Ra trước</button>
            <button type="button" class="glass-chip" data-s2-tree-move="back" ${trees.length === 0 ? 'disabled' : ''}>↑ Về sau</button>
            <button type="button" class="glass-chip" data-s2-tree-preset="front-left" ${trees.length === 0 ? 'disabled' : ''}>Sân trái</button>
            <button type="button" class="glass-chip" data-s2-tree-preset="front-right" ${trees.length === 0 ? 'disabled' : ''}>Sân phải</button>
          </div>
        </div>
      </div>
    `;
  }

  return `
    <div class="stage-studio-dock stage-02-dock">
      <div class="stage-controls-card stage-dock-wide">
        <div class="stage-card-head s2-ctx-head">
          <div>
            <span class="stage-kicker">Chỉnh sửa theo đối tượng 3D · Đang chọn: ${escapeHtml(partMeta.label)}</span>
            <h3 class="stage-card-title">Nhấp trực tiếp trên mô hình 3D hoặc chọn bộ phận để tinh chỉnh</h3>
          </div>
          <div class="ws-inline-actions">
            <button type="button" class="mini-ghost-btn" data-ws-undo ${canUndo ? '' : 'disabled'} title="Hoàn tác">
              ${ICONS.undo} <span>Hoàn tác</span>
            </button>
            <button type="button" class="mini-ghost-btn" data-ws-redo ${canRedo ? '' : 'disabled'} title="Làm lại">
              ${ICONS.redo} <span>Làm lại</span>
            </button>
            <button type="button" class="mini-ghost-btn" data-s2-chat-part="${selectedPart}">
              ${ICONS.sparkles} <span>Chỉnh qua chat</span>
            </button>
          </div>
        </div>

        <div class="s2-part-strip" role="tablist" aria-label="Chọn đối tượng ngoại thất 3D">
          ${STUDIO_PARTS.map(
            (p) => `
            <button
              type="button"
              role="tab"
              aria-selected="${p.id === selectedPart ? 'true' : 'false'}"
              class="s2-part-tab ${p.id === selectedPart ? 'is-active' : ''}"
              data-studio-select-part="${p.id}"
            >${escapeHtml(p.label)}</button>
          `
          ).join('')}
        </div>

        <div class="s2-contextual-body">
          ${contextualControlsHtml}
        </div>

        <div class="stage-primary-cta-bar">
          <div class="cta-summary">
            <span>Ngân sách sơ bộ đồng bộ theo ngoại thất 3D:</span>
            <strong>${fmtVndBillion(budget.minM)} – ${fmtVndBillion(budget.maxM)}</strong>
          </div>
          <button type="button" class="btn-champagne-primary" data-s2-confirm-exterior>
            Xác nhận ngoại thất & ước tính ngân sách
          </button>
        </div>
      </div>
    </div>
  `;
}

/**
 * STAGE 03 — Ước tính ngân sách sơ bộ
 */
export function renderStage03(state, budget) {
  const req = state.requirements;
  const maxItemVal = Math.max(...budget.items.map((i) => i.max), 1);

  return `
    <div class="stage-03-layout">
      <div class="budget-hero-card">
        <div class="budget-hero-left">
          <span class="stage-kicker">${
            budget.isCadFabricReal
              ? `Dữ liệu dự toán thật từ AI Architect (${escapeHtml(state.cadfabric?.rev || 'rev2')}) · ${budget.totalBoqLines} dòng BOQ`
              : 'Ước tính ngân sách sơ bộ · Chưa phải dự toán chính thức'
          }</span>
          <h3 class="budget-range-title">
            ${fmtVndBillion(budget.minM)} – ${fmtVndBillion(budget.maxM)}
          </h3>
          <p class="budget-subtitle">
            ${escapeHtml(state.projectTitle)} · Đất ${req.landWidth} × ${req.landLength}m · Tổng diện tích sàn <strong>${budget.totalFloorArea} m²</strong> · ${
              budget.isCadFabricReal
                ? `BOQ chi tiết: <strong>${fmtVndBillion(budget.detailedBoqM)}</strong> · Khái toán m²: <strong>${fmtVndBillion(budget.quickReferenceM)}</strong>`
                : `Mức đầu tư <strong>${budget.tier.label}</strong>`
            }
          </p>
        </div>

        <div class="budget-target-box">
          <label class="param-label" for="input-target-budget">Ngân sách mục tiêu (triệu đồng)</label>
          <div class="target-input-row">
            <input
              type="number"
              id="input-target-budget"
              class="glass-num-input"
              min="600"
              max="15000"
              step="50"
              value="${req.targetBudgetM}"
              data-s3-target-input
            />
            <span class="target-equiv">≈ ${fmtVndBillion(req.targetBudgetM)}</span>
          </div>
          <div class="budget-status-pill ${budget.isOverBudget ? 'is-over' : 'is-safe'}">
            ${
              budget.isOverBudget
                ? `${ICONS.alert} Vượt mục tiêu khoảng ${budget.overDeltaM} triệu`
                : `${ICONS.check} Nằm trong ngân sách mục tiêu`
            }
          </div>
        </div>
      </div>

      ${
        budget.isOverBudget
          ? `
        <div class="over-budget-banner">
          <div class="over-budget-text">
            <strong>Cảnh báo vượt ngân sách mục tiêu:</strong> Phương án hiện tại (~${fmtVndBillion(budget.midM)}) cao hơn mức ${fmtVndBillion(budget.targetM)}. AI đề xuất chuyển sang gói hoàn thiện Tiết kiệm hoặc tối ưu vật liệu mặt tiền.
          </div>
          <button type="button" class="btn-champagne-sm" data-s3-auto-fit>
            AI điều chỉnh về đúng ngân sách
          </button>
        </div>
      `
          : ''
      }

      <div class="tier-selector-grid">
        ${BUDGET_TIERS.map(
          (t) => `
          <button
            type="button"
            class="tier-card ${state.budget.tierId === t.id ? 'is-active' : ''}"
            data-s3-tier="${t.id}"
          >
            <div class="tier-card-top">
              <strong>${t.label}</strong>
              <span>×${t.multiplier.toFixed(2)}</span>
            </div>
            <p>${t.desc}</p>
          </button>
        `
        ).join('')}
      </div>

      <div class="budget-breakdown-card">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Phân bổ khoảng chi phí theo hạng mục</span>
            <h3 class="stage-card-title">Chi tiết 6 nhóm đầu tư chính</h3>
          </div>
          <span class="disclaimer-pill">Lưu ý: Ước tính sơ bộ · Chưa phải dự toán thi công</span>
        </div>

        <div class="budget-bars-list">
          ${budget.items
            .map((item) => {
              const pct = Math.min(100, Math.round((item.max / maxItemVal) * 100));
              return `
                <div class="budget-bar-row">
                  <div class="budget-bar-meta">
                    <span class="budget-bar-label">${escapeHtml(item.label)}</span>
                    <strong class="budget-bar-value">${item.min} – ${item.max} triệu</strong>
                  </div>
                  <div class="budget-bar-track">
                    <div class="budget-bar-fill" style="width:${pct}%"></div>
                  </div>
                </div>
              `;
            })
            .join('')}
        </div>

        <div class="stage-primary-cta-bar">
          <div class="cta-summary">
            <span>Bước tiếp theo (AutoCAD / LibreCAD):</span>
            <strong>Triển khai mặt bằng công năng 2D</strong>
          </div>
          <button type="button" class="btn-champagne-primary" data-go-stage="4">
            Thiết kế mặt bằng 2D →
          </button>
        </div>
      </div>
    </div>
  `;
}

/**
 * STAGE 04 — Thiết kế mặt bằng 2D (Interactive SVG CAD Floorplan with drag & resize)
 */
export function renderStage04() {
  return `<div id="stage4-floorplan-studio" class="s4-studio-host"></div>`;
}

/**
 * STAGE 05 — Dựng mô hình 3D/BIM (Revit / FreeCAD / Bonsai — paired with live 3D BIM Studio)
 */
export function renderStage05(state) {
  const bim = state.bim;
  const activeGroup =
    BIM_PARAM_GROUPS.find((g) => g.id === bim.activeGroupId) || BIM_PARAM_GROUPS[0];
  const floorList = Array.from({ length: Math.max(1, Number(state.requirements?.floors) || 1) }, (_, i) => i + 1);
  const cfStoreys = state.cadfabric?.bundle?.cadModel?.storeys?.filter((s) => !s?.isRoof) || [];
  const totalHeightM = cfStoreys.length > 0
    ? cfStoreys.reduce((sum, s) => sum + (Number(s.heightMm) || bim.params.floorHeight * 1000) / 1000, 0) + 0.6
    : bim.params.floorHeight * state.requirements.floors + 0.6;
  const sync2d3d = state.cadfabric?.bundle?.sync2d3d || null;
  const syncOk = sync2d3d ? sync2d3d.ok !== false : true;
  const syncW = Number(sync2d3d?.site?.widthM ?? state.requirements?.landWidth ?? 0).toFixed(1).replace(/\.0$/, '');
  const syncD = Number(sync2d3d?.site?.depthM ?? state.requirements?.landLength ?? 0).toFixed(1).replace(/\.0$/, '');
  const syncStoreys = sync2d3d?.storeysCount || floorList.length;
  const syncRoof = sync2d3d?.params?.roof_kind || state.requirements?.roofType || '';
  const syncBadgeHtml = sync2d3d
    ? `<span class="s5-sync-badge ${syncOk ? 'is-ok' : 'is-warn'}" data-s5-sync-badge title="${escapeHtml(sync2d3d.summary || '')}">${
        syncOk
          ? `✓ Đồng bộ 2D ↔ 3D · ${syncW}×${syncD}m · ${syncStoreys} tầng${syncRoof ? ` · ${escapeHtml(syncRoof)}` : ''}`
          : '⚠ Lệch thông số 2D ↔ 3D'
      }</span>`
    : '';

  return `
    <div class="stage-studio-dock stage-05-dock">
      <div class="stage-controls-card stage-dock-wide">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">OpenBIM (LOD 350) · 8 nhóm cấu kiện tùy chỉnh trực tiếp lên mô hình 3D</span>
            <h3 class="stage-card-title">Tham số BIM: ${escapeHtml(activeGroup.label)}</h3>
          </div>
          <div class="format-badges">
            ${syncBadgeHtml}
            <button type="button" class="format-badge-btn" data-export-bim="IFC">IFC</button>
            <button type="button" class="format-badge-btn" data-export-bim="GLB">GLB</button>
            <button type="button" class="format-badge-btn" data-export-bim="DWG">DWG</button>
          </div>
        </div>

        <div class="chip-row bim-quick-controls">
          <button type="button" class="glass-chip ${bim.exploded ? 'is-active' : ''}" data-s5-exploded>
            Tách tầng 3D
          </button>
          <button type="button" class="glass-chip ${bim.sectionCut ? 'is-active' : ''}" data-s5-section>
            Mặt cắt A-A
          </button>
          <button type="button" class="glass-chip ${bim.hideRoof ? 'is-active' : ''}" data-s5-hide-roof>
            ${bim.hideRoof ? 'Hiện mái' : 'Ẩn mái'}
          </button>
          <button type="button" class="glass-chip ${bim.hideWalls ? 'is-active' : ''}" data-s5-hide-walls>
            ${bim.hideWalls ? 'Hiện tường' : 'Ẩn tường bao'}
          </button>
          <button type="button" class="glass-chip ${bim.measureMode ? 'is-active' : ''}" data-s5-measure>
            ${ICONS.ruler} Đo kích thước
          </button>
          ${floorList
            .map(
              (fl) => `
              <button
                type="button"
                class="glass-chip ${bim.visibleFloors[fl] !== false ? 'is-active' : ''}"
                data-s5-floor-vis="${fl}"
              >Tầng ${fl}</button>
            `
            )
            .join('')}
        </div>

        <div class="chip-row bim-group-tabs">
          ${BIM_PARAM_GROUPS.map(
            (g) => `
            <button
              type="button"
              class="glass-chip ${g.id === activeGroup.id ? 'is-active' : ''}"
              data-s5-group="${g.id}"
            >${g.label}</button>
          `
          ).join('')}
        </div>

        <div class="bim-sliders-box bim-sliders-grid">
          ${activeGroup.params
            .map((p) => {
              const val = bim.params[p.key];
              return `
                <div class="slider-field">
                  <div class="slider-field-head">
                    <span>${escapeHtml(p.label)}</span>
                    <strong>${val} ${p.unit}</strong>
                  </div>
                  <input
                    type="range"
                    min="${p.min}"
                    max="${p.max}"
                    step="${p.step}"
                    value="${val}"
                    class="glass-slider"
                    data-s5-param="${p.key}"
                  />
                </div>
              `;
            })
            .join('')}
        </div>

        <div class="ai-inline-note">
          ${ICONS.sparkles}
          <p>${escapeHtml(activeGroup.aiNote)}</p>
        </div>

        <div class="stage-primary-cta-bar">
          <div class="cta-summary">
            <span>Tổng cao công trình:</span>
            <strong>${totalHeightM.toFixed(1)} m · Tường ${bim.params.extWallThickness}mm</strong>
          </div>
          <button type="button" class="btn-champagne-primary" data-go-stage="6">
            Thiết kế phối cảnh & nội thất →
          </button>
        </div>
      </div>
    </div>
  `;
}
