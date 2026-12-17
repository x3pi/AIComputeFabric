import {
  COLOR_SWATCHES,
  findMaterialDef,
  getAllMaterials,
  getMaterialThumbnail,
  MATERIAL_CATEGORIES,
  STUDIO_PARTS,
} from './materialLibrary.js';
import { ICONS } from '../ui/icons.js';

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

/**
 * Context-filtered Game-Style Floating Toolbar Definitions (Section III)
 * Shows only tools genuinely relevant to each stage — never cluttered!
 */
export function getLeftToolsForStage(stageId) {
  const navTools = [
    { id: 'orbit', label: 'Xoay mô hình 360°', icon: ICONS.orbit },
    { id: 'zoom-in', label: 'Phóng to', icon: ICONS.zoomIn, instant: true },
    { id: 'zoom-out', label: 'Thu nhỏ', icon: ICONS.zoomOut, instant: true },
    { id: 'pan', label: 'Di chuyển góc nhìn', icon: ICONS.hand },
    { id: 'select', label: 'Chọn đối tượng 3D', icon: ICONS.cursor },
    { id: 'pen', label: 'Bút chỉnh sửa / Khoanh vùng', icon: ICONS.pen },
    { id: 'measure', label: 'Đo kích thước', icon: ICONS.ruler },
    { id: 'walk', label: 'Tham quan nhập vai (đi bộ, cầu thang, thang máy)', icon: ICONS.walk },
    { id: 'view2d3d', label: 'Chuyển đổi 2D / 3D', icon: ICONS.cube2d3d, instant: true },
  ];

  if (stageId === 4) {
    return navTools.filter((t) => ['select', 'pen', 'measure', 'view2d3d'].includes(t.id));
  }
  if (stageId === 6) {
    return navTools.filter((t) => ['select', 'pen', 'view2d3d'].includes(t.id));
  }
  if (stageId === 10) {
    return navTools.filter((t) => ['zoom-in', 'zoom-out', 'walk', 'view2d3d'].includes(t.id));
  }
  return navTools;
}

export function getRightToolsForStage(stageId) {
  const allRight = [
    { id: 'material', label: 'Vật liệu thực tế', icon: ICONS.texture, stages: [2, 5, 6] },
    { id: 'color', label: 'Màu sắc & bảng màu', icon: ICONS.palette, stages: [2, 5, 6] },
    { id: 'lighting', label: 'Ánh sáng ngày / đêm', icon: ICONS.sun, stages: [2, 5, 6] },
    { id: 'scan', label: 'Chạy hiệu ứng AI dựng & quét', icon: ICONS.scan, instant: true, stages: [1, 2, 3, 5, 7, 8, 9] },
    { id: 'compare', label: 'So sánh trước & sau', icon: ICONS.compare, stages: [2, 5, 6] },
    { id: 'undo', label: 'Hoàn tác', icon: ICONS.undo, instant: true, stages: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] },
    { id: 'redo', label: 'Làm lại', icon: ICONS.redo, instant: true, stages: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] },
    { id: 'versions', label: 'Lịch sử phiên bản', icon: ICONS.history, stages: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] },
    { id: 'confirm', label: 'Xác nhận & bước tiếp theo', icon: ICONS.check, instant: true, accent: true, stages: [1, 2, 3, 4, 5, 6, 7, 8, 9] },
  ];
  return allRight.filter((t) => t.stages.includes(stageId));
}

export function renderGameToolRails(state) {
  const studio = state.studio;
  const leftTools = getLeftToolsForStage(state.currentStage);
  const rightTools = getRightToolsForStage(state.currentStage);

  const renderBtn = (t) => {
    const isActive =
      studio.activeTool === t.id ||
      (t.id === 'measure' && state.bim.measureMode) ||
      (t.id === 'compare' && studio.compareMode);
    const isDisabled =
      (t.id === 'undo' && state.undoStack.length === 0) ||
      (t.id === 'redo' && state.redoStack.length === 0);

    return `
      <button
        type="button"
        class="game-tool-btn ${isActive ? 'is-active' : ''} ${t.accent ? 'is-accent' : ''}"
        data-studio-tool="${t.id}"
        data-tooltip="${escapeHtml(t.label)}"
        aria-label="${escapeHtml(t.label)}"
        title="${escapeHtml(t.label)}"
        ${isDisabled ? 'disabled' : ''}
      >
        ${t.icon}
      </button>
    `;
  };

  return `
    <div class="game-tool-rail game-tool-rail-left" aria-label="Công cụ điều hướng mô hình">
      ${leftTools.map(renderBtn).join('')}
    </div>
    <div class="game-tool-rail game-tool-rail-right" aria-label="Công cụ chỉnh sửa thiết kế">
      ${rightTools.map(renderBtn).join('')}
    </div>
  `;
}

/**
 * Renders the compact collapsible floating popover when a game tool is active.
 * Never blocks the central 3D house; closes cleanly when the user deselects the tool.
 */
export function renderStudioToolPopover(state, cfHistory = null) {
  const studio = state.studio;
  const tool = studio.activeTool;
  if (!tool || !['material', 'color', 'lighting', 'pen', 'versions', 'select'].includes(tool)) {
    return '';
  }

  const partId = studio.selectedPart || 'facade';
  const partMeta = STUDIO_PARTS.find((p) => p.id === partId) || STUDIO_PARTS[0];
  const partCfg = studio.partMaterials[partId] || {
    materialId: 'paint-pearl',
    colorHex: '#F2EEE7',
    roughness: 0.65,
    metalness: 0.06,
    textureScale: 2,
  };

  let bodyHtml = '';
  let title = '';

  if (tool === 'select') {
    const isCf = Boolean(state.cadfabric?.active);
    const isLocked = isCf && Boolean(state.cadfabric?.bundle?.project?.locks?.[partId]);
    title = 'Chọn cấu kiện 3D';
    bodyHtml = `
      <p class="studio-pop-hint">Bấm trực tiếp lên ngôi nhà 3D hoặc chọn nhanh bộ phận dưới đây:</p>
      <div class="studio-part-grid">
        ${STUDIO_PARTS.map((p) => {
          const lockedMark = isCf && state.cadfabric?.bundle?.project?.locks?.[p.id] ? ' 🔒' : '';
          return `
          <button
            type="button"
            class="studio-part-chip ${p.id === partId ? 'is-active' : ''}"
            data-studio-select-part="${p.id}"
          >${escapeHtml(p.label)}${lockedMark}</button>
        `;
        }).join('')}
      </div>
      ${
        isCf
          ? `<div class="studio-pen-actions" style="margin-top:8px;">
              <button type="button" class="mini-ghost-btn" data-studio-lock-part="${escapeHtml(partId)}">
                ${isLocked ? `🔓 Mở khóa "${escapeHtml(partMeta.label)}"` : `🔒 Khóa "${escapeHtml(partMeta.label)}" (chống AI sửa đè)`}
              </button>
            </div>`
          : ''
      }
      <div class="studio-pop-note">Chỉnh sửa chỉ áp dụng bề mặt — giữ nguyên kết cấu và kích thước công trình.</div>
    `;
  } else if (tool === 'material') {
    title = `Vật liệu · ${partMeta.label}`;
    const activeCat = studio.materialCategory || 'all';
    const mats = getAllMaterials().filter((m) => activeCat === 'all' || m.category === activeCat);

    bodyHtml = `
      <div class="studio-part-bar">
        ${STUDIO_PARTS.map(
          (p) => `
          <button type="button" class="studio-mini-chip ${p.id === partId ? 'is-active' : ''}" data-studio-select-part="${p.id}">
            ${escapeHtml(p.label)}
          </button>
        `
        ).join('')}
      </div>

      <div class="studio-cat-strip">
        ${MATERIAL_CATEGORIES.map(
          (c) => `
          <button type="button" class="studio-cat-btn ${c.id === activeCat ? 'is-active' : ''}" data-studio-mat-cat="${c.id}">
            ${escapeHtml(c.label)}
          </button>
        `
        ).join('')}
      </div>

      <div class="studio-material-grid">
        ${mats
          .map((m) => {
            const thumb = getMaterialThumbnail(m);
            const active = partCfg.materialId === m.id;
            return `
              <button
                type="button"
                class="studio-mat-tile ${active ? 'is-active' : ''}"
                data-studio-apply-mat="${m.id}"
                title="${escapeHtml(m.label)}"
              >
                <img src="${thumb}" alt="${escapeHtml(m.label)}" class="studio-mat-thumb" />
                <span>${escapeHtml(m.label)}</span>
              </button>
            `;
          })
          .join('')}
      </div>

      <div class="studio-upload-row">
        <button type="button" class="studio-upload-mat-btn" data-trigger-upload-material>
          ${ICONS.uploadImage} <span>Tải ảnh vật liệu riêng</span>
        </button>
      </div>

      <div class="studio-sliders">
        <label class="studio-slider-row">
          <span>Độ nhám</span>
          <input type="range" min="0.08" max="0.95" step="0.02" value="${partCfg.roughness}" data-studio-mat-prop="roughness" />
          <strong>${Math.round(partCfg.roughness * 100)}%</strong>
        </label>
        <label class="studio-slider-row">
          <span>Độ bóng kim loại</span>
          <input type="range" min="0" max="0.95" step="0.05" value="${partCfg.metalness}" data-studio-mat-prop="metalness" />
          <strong>${Math.round(partCfg.metalness * 100)}%</strong>
        </label>
        <label class="studio-slider-row">
          <span>Tỷ lệ texture</span>
          <input type="range" min="0.8" max="4.5" step="0.2" value="${partCfg.textureScale}" data-studio-mat-prop="textureScale" />
          <strong>${Number(partCfg.textureScale).toFixed(1)}×</strong>
        </label>
      </div>
    `;
  } else if (tool === 'color') {
    title = `Màu sắc · ${partMeta.label}`;
    const matDef = findMaterialDef(partCfg.materialId);
    bodyHtml = `
      <div class="studio-part-bar">
        ${STUDIO_PARTS.map(
          (p) => `
          <button type="button" class="studio-mini-chip ${p.id === partId ? 'is-active' : ''}" data-studio-select-part="${p.id}">
            ${escapeHtml(p.label)}
          </button>
        `
        ).join('')}
      </div>

      <div class="studio-swatch-grid">
        ${COLOR_SWATCHES.map(
          (sw) => `
          <button
            type="button"
            class="studio-swatch-tile ${partCfg.colorHex?.toLowerCase() === sw.hex.toLowerCase() ? 'is-active' : ''}"
            data-studio-apply-color="${sw.hex}"
            title="${escapeHtml(sw.label)}"
          >
            <span class="studio-swatch-circle" style="background:${sw.hex}"></span>
            <span>${escapeHtml(sw.label)}</span>
          </button>
        `
        ).join('')}
      </div>

      <div class="studio-color-picker-row">
        <span>Chọn màu tùy chỉnh (${escapeHtml(matDef.label)}):</span>
        <label class="studio-native-color">
          <input type="color" value="${partCfg.colorHex || '#F2EEE7'}" data-studio-color-input />
          <span>${(partCfg.colorHex || '#F2EEE7').toUpperCase()}</span>
        </label>
      </div>
    `;
  } else if (tool === 'lighting') {
    title = 'Ánh sáng kiến trúc';
    const mode = studio.lightingMode || 'daylight';
    bodyHtml = `
      <div class="studio-light-grid">
        ${[
          { id: 'daylight', label: 'Ban ngày tự nhiên', sub: 'Ánh sáng trắng ấm 5500K' },
          { id: 'sunset', label: 'Hoàng hôn Champagne', sub: 'Nắng xiên vàng ấm 3400K' },
          { id: 'night', label: 'Ban đêm & Đèn nội thất', sub: 'Bật đèn hắt trần & cửa kính' },
        ]
          .map(
            (l) => `
          <button type="button" class="studio-light-card ${mode === l.id ? 'is-active' : ''}" data-studio-lighting="${l.id}">
            <strong>${l.label}</strong>
            <span>${l.sub}</span>
          </button>
        `
          )
          .join('')}
      </div>
    `;
  } else if (tool === 'pen') {
    title = 'Bút chỉnh sửa trực tiếp';
    const pm = studio.penMode || 'circle';
    bodyHtml = `
      <p class="studio-pop-hint">Khoanh vùng trực tiếp lên ngôi nhà rồi nhập yêu cầu vào ô chat bên dưới (VD: "đổi vùng này sang đá trắng").</p>
      <div class="studio-pen-modes">
        ${[
          ['circle', 'Khoanh vùng'],
          ['arrow', 'Chỉ dẫn'],
          ['marker', 'Đánh dấu'],
        ]
          .map(
            ([id, lbl]) => `
          <button type="button" class="studio-mini-chip ${pm === id ? 'is-active' : ''}" data-studio-pen-mode="${id}">
            ${lbl}
          </button>
        `
          )
          .join('')}
      </div>
      <div class="studio-pen-actions">
        <button type="button" class="mini-ghost-btn" data-studio-pen-clear>Xóa nét vẽ</button>
        <button type="button" class="btn-champagne-sm" data-studio-pen-focus-chat>Nhập lệnh chỉnh vùng này</button>
      </div>
    `;
  } else if (tool === 'versions') {
    const isCf = Boolean(state.cadfabric?.active && state.cadfabric?.projectId);
    const txList = Array.isArray(cfHistory?.transactions) ? cfHistory.transactions : [];
    const sqliteHtml = isCf
      ? `
        <div class="studio-sqlite-hist-box">
          <div class="studio-sqlite-hist-head">
            <strong>SQLite BIM History (${txList.length})</strong>
            <div style="display:flex;gap:4px;">
              <button type="button" class="studio-mini-chip" data-ws-undo ${!cfHistory?.canUndo ? 'disabled' : ''}>↶ Undo</button>
              <button type="button" class="studio-mini-chip" data-ws-redo ${!cfHistory?.canRedo ? 'disabled' : ''}>↷ Redo</button>
              <button type="button" class="studio-mini-chip" data-cf-refresh-history title="Tải lại SQLite">↻</button>
            </div>
          </div>
          <div class="studio-ver-list" style="max-height:150px;overflow-y:auto;margin-bottom:8px;">
            ${
              txList.length > 0
                ? txList
                    .slice(0, 8)
                    .map(
                      (tx) => `
                  <div class="studio-ver-item ${tx.txUid === cfHistory?.currentTxUid ? 'is-current' : ''}">
                    <div>
                      <strong>${escapeHtml((tx.summaryVi && tx.summaryVi[0]) || tx.prompt || tx.txUid)}</strong>
                      <span>${escapeHtml(tx.status)} · ${escapeHtml(tx.source)} · ${escapeHtml(String(tx.createdAt || '').slice(11, 19))}</span>
                    </div>
                    ${
                      tx.txUid !== cfHistory?.currentTxUid && tx.status === 'applied'
                        ? `<button type="button" class="studio-mini-chip" data-cf-tx-rollback="${escapeHtml(tx.txUid)}">Quay về</button>`
                        : tx.txUid === cfHistory?.currentTxUid
                        ? `<span class="doc-fmt-tag">Hiện tại</span>`
                        : ''
                    }
                  </div>
                `
                    )
                    .join('')
                : `<p style="font-size:11px;opacity:0.7;margin:4px 0;">Chưa có giao dịch trong project_history.sqlite.</p>`
            }
          </div>
        </div>
      `
      : '';
    title = isCf ? `SQLite & Phiên bản (${txList.length} / ${state.versions.length})` : `Phiên bản (${state.versions.length})`;
    bodyHtml = `
      ${sqliteHtml}
      <div class="studio-ver-list">
        ${state.versions
          .slice(0, 6)
          .map(
            (v) => `
          <div class="studio-ver-item">
            <div>
              <strong>${escapeHtml(v.label)}</strong>
              <span>${v.time} · ${v.estimateLabel}</span>
            </div>
            <button type="button" class="studio-mini-chip" data-restore-version="${v.id}">Khôi phục</button>
          </div>
        `
          )
          .join('')}
      </div>
      <button type="button" class="btn-champagne-sm full-width" data-save-version>
        ${ICONS.save} <span>Lưu phiên bản hiện tại</span>
      </button>
    `;
  }

  return `
    <div class="studio-tool-popover" id="studio-tool-popover" role="dialog" aria-label="${escapeHtml(title)}">
      <div class="studio-pop-head">
        <strong>${escapeHtml(title)}</strong>
        <button type="button" class="popover-close" data-studio-close-tool aria-label="Thu gọn bảng">${ICONS.close}</button>
      </div>
      <div class="studio-pop-body">
        ${bodyHtml}
      </div>
    </div>
  `;
}
