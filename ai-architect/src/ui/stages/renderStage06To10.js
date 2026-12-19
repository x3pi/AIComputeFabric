import {
  FOUNDATION_COMPARISON,
  INTERIOR_LIGHTING,
  INTERIOR_ROOMS,
  INTERIOR_TONES,
  MEP_CLASHES,
  MEP_SYSTEMS,
  STAGE10_DELIVERABLES,
  STRUCTURAL_LAYERS,
} from '../../data/stagesData.js';
import { ICONS } from '../icons.js';

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function fmtVndBillion(millions) {
  if (millions >= 1000) {
    return `${(millions / 1000).toFixed(2).replace('.', ',')} tỷ`;
  }
  return `${Math.round(millions)} triệu`;
}

/**
 * STAGE 06 — Phối cảnh & nội thất từng phòng
 */
export function renderStage06(state, budget) {
  const intr = state.interior;
  const cfInteriorViews = state.cadfabric?.active
    ? state.cadfabric?.bundle?.assets?.interiorViews || []
    : [];

  if (cfInteriorViews.length > 0) {
    const activeView =
      cfInteriorViews.find((v) => v.id === intr.activeCadFabricViewId) || cfInteriorViews[0];
    const toneObj = INTERIOR_TONES.find((t) => t.id === intr.toneId) || INTERIOR_TONES[0];
    const lightObj = INTERIOR_LIGHTING.find((l) => l.id === intr.lightingId) || INTERIOR_LIGHTING[0];
    const spaces = (state.cadfabric?.bundle?.cadModel?.spaces || []).filter(
      (s) => s.storeyId === activeView.storeyId
    );
    const pinItems = Array.isArray(activeView.items) ? activeView.items : [];
    const selectedPin = pinItems.find((i) => i.id === intr.selectedItemId) || pinItems[0] || null;
    const interiorElems = (state.cadfabric?.bundle?.cadModel?.interiorElements || []).filter(
      (e) => e.storeyId === activeView.storeyId
    );

    return `
      <div class="stage-grid stage-06-layout">
        <div class="stage-visual-card">
          <div class="stage-card-head">
            <div class="floor-pills">
              ${cfInteriorViews
                .map(
                  (v) => `
                <button
                  type="button"
                  class="mini-tab-btn ${v.id === activeView.id ? 'is-active' : ''}"
                  data-cf-int-view="${escapeHtml(v.id)}"
                >${escapeHtml(v.label)}</button>
              `
                )
                .join('')}
            </div>
            <span class="stage-pill-badge">Tầng ${escapeHtml(activeView.storeyId)} · ${pinItems.length} món BIM</span>
          </div>

          ${
            activeView.needsRerender
              ? `<div class="over-budget-banner">
                  <div class="over-budget-text">
                    <strong>Cần kết xuất lại ảnh phòng này:</strong> Vị trí/mẫu đồ nội thất trong <code>design_spec.json</code> vừa thay đổi.
                  </div>
                  <button type="button" class="btn-champagne-sm" data-cf-rerender-shot="${escapeHtml(activeView.shotPrefix || '05_')}">
                    Kết xuất lại góc phòng này
                  </button>
                </div>`
              : ''
          }

          <div class="interior-viewport" id="interior-viewport">
            <img
              src="${escapeHtml(activeView.url || activeView.thumbUrl)}"
              alt="${escapeHtml(activeView.label)}"
              class="interior-render-img"
              decoding="async"
              style="filter: ${toneObj.filter === 'none' ? '' : toneObj.filter} ${lightObj.filter};"
            />
            ${pinItems
              .map((it) => {
                const isSel = selectedPin && it.id === selectedPin.id;
                return `
                  <button
                    type="button"
                    class="interior-item-pin ${isSel ? 'is-selected' : ''}"
                    style="left:${it.x}%; top:${it.y}%; transform: translate(-50%, -50%);"
                    data-s6-item="${escapeHtml(it.id)}"
                    data-cf-pin="1"
                    title="${escapeHtml(it.name)} (${it.price} triệu${it.rot ? ` · ${it.rot}°` : ''})"
                  >
                    <span class="pin-dot"></span>
                    <span class="pin-label">${escapeHtml(it.name)}</span>
                  </button>
                `;
              })
              .join('')}

            <div class="interior-tool-dock">
              ${[
                ['move', 'Di chuyển'],
                ['rotate', 'Xoay đồ'],
                ['swap', 'Đổi mẫu'],
                ['delete', 'Xóa đồ'],
              ]
                .map(
                  ([toolId, label]) => `
                  <button
                    type="button"
                    class="mini-tab-btn ${intr.activeTool === toolId ? 'is-active' : ''}"
                    data-s6-tool="${toolId}"
                  >${label}</button>
                `
                )
                .join('')}
            </div>
          </div>
        </div>

        <div class="stage-controls-card">
          <div class="stage-card-head">
            <div>
              <span class="stage-kicker">Phối cảnh nội thất thật từ AI Architect</span>
              <h3 class="stage-card-title">${escapeHtml(activeView.label)}</h3>
            </div>
            <button type="button" class="mini-ghost-btn" data-cf-rerender-shot="${escapeHtml(activeView.shotPrefix || '05_')}">
              ${ICONS.sparkles} <span>Re-render Cycles</span>
            </button>
          </div>

          <div class="param-section">
            <div class="param-label">Không gian công năng (${escapeHtml(activeView.storeyId)})</div>
            <div class="chip-row">
              ${spaces
                .map(
                  (sp) => `<span class="glass-chip is-active">${escapeHtml(sp.name)}</span>`
                )
                .join('')}
            </div>
          </div>

          <div class="param-section">
            <div class="param-label">Tone màu không gian</div>
            <div class="chip-row">
              ${INTERIOR_TONES.map(
                (t) => `
                <button type="button" class="glass-chip ${t.id === intr.toneId ? 'is-active' : ''}" data-s6-tone="${t.id}">
                  ${t.label}
                </button>
              `
              ).join('')}
            </div>
          </div>

          <div class="param-section">
            <div class="param-label">Kịch bản ánh sáng</div>
            <div class="chip-row">
              ${INTERIOR_LIGHTING.map(
                (l) => `
                <button type="button" class="glass-chip ${l.id === intr.lightingId ? 'is-active' : ''}" data-s6-light="${l.id}">
                  ${l.label}
                </button>
              `
              ).join('')}
            </div>
          </div>

          ${
            selectedPin
              ? `<div class="selected-room-panel">
                  <div class="room-stat-row">
                    <span>${escapeHtml(selectedPin.name)} (${escapeHtml(selectedPin.elementId)})</span>
                    <strong>${selectedPin.price != null ? `${selectedPin.price} triệu đ` : 'Chưa có đơn giá'}</strong>
                  </div>
                  <div class="hint-micro">SKU: ${escapeHtml(selectedPin.sku)} · Hoàn thiện: ${escapeHtml(selectedPin.material)} · Xoay: ${selectedPin.rot || 0}°</div>
                  <div class="room-resize-grid">
                    <button type="button" class="mini-ghost-btn" data-s6-action="rotate">↻ Xoay +15°</button>
                    <button type="button" class="mini-ghost-btn" data-s6-action="swap">✦ Đổi mẫu khác</button>
                    <button type="button" class="mini-ghost-btn" data-s6-action="nudge-left">← Dịch trái</button>
                    <button type="button" class="mini-ghost-btn" data-s6-action="nudge-right">→ Dịch phải</button>
                  </div>
                  <button type="button" class="mini-danger-btn" data-s6-action="delete">
                    ${ICONS.trash} <span>Xóa đồ nội thất này</span>
                  </button>
                </div>`
              : `<div class="param-section">
                  <div class="param-label">Hạng mục nội thất & millwork đã dựng (${interiorElems.length})</div>
                  <div class="cf-interior-spec-list">
                    ${interiorElems
                      .slice(0, 5)
                      .map((el) => `<div class="cf-spec-item">• ${escapeHtml(el.name)}</div>`)
                      .join('')}
                  </div>
                  <button type="button" class="mini-ghost-btn" data-s6-reset-room style="margin-top:8px;">Khôi phục nội thất phòng</button>
                </div>`
          }

          <div class="stage-primary-cta-bar">
            <div class="cta-summary">
              <span>Tổng dự toán nội thất đồng bộ:</span>
              <strong>${fmtVndBillion(budget.items?.[3]?.mid || 318)}</strong>
            </div>
            <button type="button" class="btn-champagne-primary" data-go-stage="7">
              Sang thiết kế kết cấu →
            </button>
          </div>
        </div>
      </div>
    `;
  }

  const room = INTERIOR_ROOMS.find((r) => r.id === intr.activeRoomId) || INTERIOR_ROOMS[0];
  const items = intr.roomsItems[room.id] || [];
  const selectedItem = items.find((i) => i.id === intr.selectedItemId) || items[0] || null;
  const toneObj = INTERIOR_TONES.find((t) => t.id === intr.toneId) || INTERIOR_TONES[0];
  const lightObj = INTERIOR_LIGHTING.find((l) => l.id === intr.lightingId) || INTERIOR_LIGHTING[0];
  const roomTotalM = items.reduce((s, i) => s + (i.price || 0), 0);

  return `
    <div class="stage-grid stage-06-layout">
      <div class="stage-visual-card">
        <div class="stage-card-head">
          <div class="floor-pills">
            ${INTERIOR_ROOMS.map(
              (r) => `
              <button
                type="button"
                class="mini-tab-btn ${r.id === room.id ? 'is-active' : ''}"
                data-s6-room="${r.id}"
              >${r.label}</button>
            `
            ).join('')}
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            ${
              state.cadfabric?.active
                ? `<button type="button" class="mini-ghost-btn" data-cf-render-archviz>${ICONS.sparkles} <span>Kết xuất Cycles thật</span></button>`
                : ''
            }
            <span class="stage-pill-badge">${room.area} · ${roomTotalM.toFixed(1)} triệu</span>
          </div>
        </div>

        <div class="interior-viewport" id="interior-viewport">
          <img
            src="${room.image}"
            alt="${escapeHtml(room.label)}"
            class="interior-render-img"
            style="filter: ${toneObj.filter === 'none' ? '' : toneObj.filter} ${lightObj.filter};"
          />

          ${items
            .map((it) => {
              const isSel = selectedItem && it.id === selectedItem.id;
              return `
                <button
                  type="button"
                  class="interior-item-pin ${isSel ? 'is-selected' : ''}"
                  style="left:${it.x}%; top:${it.y}%; transform: translate(-50%, -50%) rotate(${it.rot || 0}deg);"
                  data-s6-item="${it.id}"
                  title="${escapeHtml(it.name)} (${it.price} triệu)"
                >
                  <span class="pin-dot"></span>
                  <span class="pin-label">${escapeHtml(it.name)}</span>
                </button>
              `;
            })
            .join('')}

          <div class="interior-tool-dock">
            ${[
              ['move', 'Di chuyển'],
              ['rotate', 'Xoay đồ'],
              ['swap', 'Đổi mẫu'],
              ['delete', 'Xóa đồ'],
            ]
              .map(
                ([toolId, label]) => `
                <button
                  type="button"
                  class="mini-tab-btn ${intr.activeTool === toolId ? 'is-active' : ''}"
                  data-s6-tool="${toolId}"
                >${label}</button>
              `
              )
              .join('')}
          </div>
        </div>
      </div>

      <div class="stage-controls-card">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Tùy biến nội thất & chi phí trực tiếp</span>
            <h3 class="stage-card-title">${escapeHtml(room.label)}</h3>
          </div>
        </div>

        <div class="param-section">
          <div class="param-label">Tone màu không gian</div>
          <div class="chip-row">
            ${INTERIOR_TONES.map(
              (t) => `
              <button type="button" class="glass-chip ${t.id === intr.toneId ? 'is-active' : ''}" data-s6-tone="${t.id}">
                ${t.label}
              </button>
            `
            ).join('')}
          </div>
        </div>

        <div class="param-section">
          <div class="param-label">Kịch bản ánh sáng</div>
          <div class="chip-row">
            ${INTERIOR_LIGHTING.map(
              (l) => `
              <button type="button" class="glass-chip ${l.id === intr.lightingId ? 'is-active' : ''}" data-s6-light="${l.id}">
                ${l.label}
              </button>
            `
            ).join('')}
          </div>
        </div>

        ${
          selectedItem
            ? `
          <div class="selected-room-panel">
            <div class="room-stat-row">
              <span>${escapeHtml(selectedItem.name)}</span>
              <strong>${selectedItem.price} triệu đ</strong>
            </div>
            <div class="hint-micro">Vật liệu: ${escapeHtml(selectedItem.material)} · Góc xoay: ${selectedItem.rot || 0}°</div>
            <div class="room-resize-grid">
              <button type="button" class="mini-ghost-btn" data-s6-action="rotate">↻ Xoay +15°</button>
              <button type="button" class="mini-ghost-btn" data-s6-action="swap">✦ Đổi mẫu khác</button>
              <button type="button" class="mini-ghost-btn" data-s6-action="nudge-left">← Dịch trái</button>
              <button type="button" class="mini-ghost-btn" data-s6-action="nudge-right">→ Dịch phải</button>
            </div>
            <button type="button" class="mini-danger-btn" data-s6-action="delete">
              ${ICONS.trash} <span>Xóa đồ nội thất này</span>
            </button>
          </div>
        `
            : `<p class="hint-micro">Chọn một món đồ trong phối cảnh hoặc bấm "Khôi phục đồ mặc định".</p>
               <button type="button" class="mini-ghost-btn" data-s6-reset-room>Khôi phục nội thất phòng</button>`
        }

        <div class="stage-primary-cta-bar">
          <div class="cta-summary">
            <span>Tổng nội thất dự kiến:</span>
            <strong>${budget.items[3].min} – ${budget.items[3].max} triệu</strong>
          </div>
          <button type="button" class="btn-champagne-primary" data-go-stage="7">
            Thiết kế kết cấu →
          </button>
        </div>
      </div>
    </div>
  `;
}

/**
 * STAGE 07 — Thiết kế kết cấu (ETABS / SAFE / Tekla — paired with live 3D Structural X-Ray viewport)
 */
export function renderStage07(state, budget) {
  const st = state.structure;
  const s7ViewMode = st.concealedViewMode || 'xray';
  const cutRatio = Number(state.studio?.sectionCutRatio ?? 0.12);
  const selectedLayer =
    STRUCTURAL_LAYERS.find((l) => l.id === st.selectedComponent) || STRUCTURAL_LAYERS[0];

  return `
    <div class="stage-studio-dock stage-07-dock">
      <div class="stage-controls-card stage-dock-wide">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Kết cấu chịu lực 3D đi ngầm trong Tường / Trần / Đất · ${escapeHtml(selectedLayer.label)}</span>
            <h3 class="stage-card-title">Bóc lớp khung BTCT âm tường, cổ cột, đà kiềng & móng ngầm</h3>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <div class="viewer-mode-toggle" role="group" aria-label="Chế độ xem kết cấu">
              <button
                type="button"
                class="viewer-mode-btn ${(state.studio?.viewerMode || 'studio3d') !== 'openbim_ifc' ? 'is-active' : ''}"
                data-studio-viewer-mode="studio3d"
              >3D Studio</button>
              <button
                type="button"
                class="viewer-mode-btn ${state.studio?.viewerMode === 'openbim_ifc' ? 'is-active' : ''}"
                data-studio-viewer-mode="openbim_ifc"
              >OpenBIM IFC4</button>
            </div>
            <span class="stage-pill-badge">Bê tông ${st.concreteGrade} · Thép ${st.steelGrade}</span>
          </div>
        </div>

        <div class="param-section" style="margin-bottom:10px;padding:9px 12px;border-radius:10px;background:rgba(15,23,42,0.36);border:1px solid rgba(148,163,184,0.22);">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
            <div>
              <div class="param-label" style="margin-bottom:3px;">Chế độ mô tả Kết cấu đi ngầm 3D (Thực tế thi công)</div>
              <div style="font-size:11.5px;color:rgba(226,232,240,0.78);">
                Móng, cổ cột &amp; đà kiềng chôn ngầm dưới cốt <code>±0.000</code> · Cột âm phẳng tường gạch 200mm · Dầm âm trần thạch cao.
              </div>
            </div>
            <div class="chip-row" style="margin:0;">
              <button type="button" class="glass-chip ${s7ViewMode === 'xray' ? 'is-active' : ''}" data-s7-view-mode="xray" title="Làm mờ vỏ kiến trúc + hiện mặt đất ±0.000 để thấy toàn bộ móng, đà kiềng, cột, dầm đi ngầm">
                Bóc lớp X-Ray (Thấy hệ ngầm)
              </button>
              <button type="button" class="glass-chip ${s7ViewMode === 'cutaway' ? 'is-active' : ''}" data-s7-view-mode="cutaway" title="Giữ nguyên tường/mái đặc thực tế và cắt bổ dọc để thấy cột & dầm nằm âm trong tường gạch">
                Mặt cắt A-A (Bổ tường đặc)
              </button>
              <button type="button" class="glass-chip ${s7ViewMode === 'realistic' ? 'is-active' : ''}" data-s7-view-mode="realistic" title="Xem nhà hoàn thiện thực tế — toàn bộ khung kết cấu & móng đi ngầm được che kín đúng thực tế">
                Hoàn thiện (Ẩn khung ngầm)
              </button>
            </div>
          </div>
          ${
            s7ViewMode === 'cutaway'
              ? `<div style="display:flex;align-items:center;gap:10px;margin-top:8px;font-size:12px;">
                  <span style="white-space:nowrap;color:rgba(244,217,174,0.92);">Vị trí lát cắt bóc tường:</span>
                  <input type="range" min="-0.85" max="0.85" step="0.03" value="${cutRatio}" data-coord-cut-ratio style="flex:1;max-width:280px;" />
                  <span style="font-size:11px;opacity:0.75;">Kéo để bóc lớp tường xem cột &amp; dầm âm bên trong</span>
                </div>`
              : ''
          }
        </div>

        ${
          st.safetyAlert
            ? `
          <div class="safety-guard-alert">
            ${ICONS.shield}
            <div>
              <strong>Kiểm tra an toàn kết cấu:</strong> ${escapeHtml(st.safetyAlert)}
            </div>
          </div>
        `
            : state.cadfabric?.active && state.cadfabric?.bundle?.structureCheck && !state.cadfabric.bundle.structureCheck.ok
            ? `
          <div class="safety-guard-alert">
            ${ICONS.shield}
            <div>
              <strong>Cảnh báo TCVN A8 (${escapeHtml(state.cadfabric.bundle.structureCheck.summary || 'Cần kiểm tra')}):</strong> ${escapeHtml((state.cadfabric.bundle.structureCheck.issues || [])[0] || '')}
            </div>
          </div>
        `
            : `
          <div class="cad-validation-bar is-ok">
            ${ICONS.shield}
            <span>${
              state.cadfabric?.active && state.cadfabric?.bundle?.structureCheck?.summary
                ? escapeHtml(state.cadfabric.bundle.structureCheck.summary)
                : `Hệ số an toàn chịu lực đạt TCVN 5574:2018 cho nhà ${state.requirements.floors} tầng.`
            }</span>
          </div>
        `
        }

        <div class="stage-dock-grid-2">
          <div class="param-section">
            <div class="param-label">Bật / tắt lớp kết cấu 3D & xem phân tích</div>
            <div class="chip-row">
              ${STRUCTURAL_LAYERS.map(
                (l) => `
                <button
                  type="button"
                  class="glass-chip ${st.visibleLayers[l.id] ? 'is-active' : ''}"
                  data-s7-layer="${l.id}"
                >${l.label}</button>
              `
              ).join('')}
            </div>
            <div class="chip-row" style="margin-top:6px;">
              ${STRUCTURAL_LAYERS.map(
                (l) => `
                <button
                  type="button"
                  class="mini-tab-btn ${st.selectedComponent === l.id ? 'is-active' : ''}"
                  data-s7-select="${l.id}"
                >AI tư vấn: ${l.label}</button>
              `
              ).join('')}
            </div>
          </div>

          <div class="param-section">
            <div class="param-label">Phương án móng & mác vật liệu</div>
            <div class="foundation-cards">
              ${FOUNDATION_COMPARISON.map(
                (f) => `
                <button
                  type="button"
                  class="foundation-option-btn ${st.foundationType === f.id ? 'is-active' : ''}"
                  data-s7-foundation="${f.id}"
                >
                  <strong>${f.name}</strong>
                  <span>${escapeHtml(f.pros)}</span>
                </button>
              `
              ).join('')}
            </div>
          </div>
        </div>

        <div class="param-two-col">
          <div class="param-section">
            <div class="param-label">Mác bê tông</div>
            <div class="chip-row">
              ${['M200', 'M250', 'M300']
                .map(
                  (m) => `
                  <button type="button" class="glass-chip ${st.concreteGrade === m ? 'is-active' : ''}" data-s7-concrete="${m}">${m}</button>
                `
                )
                .join('')}
            </div>
          </div>

          <div class="param-section">
            <div class="param-label">Cốt thép chủ</div>
            <div class="chip-row">
              ${['CB300-V', 'CB400-V']
                .map(
                  (s) => `
                  <button type="button" class="glass-chip ${st.steelGrade === s ? 'is-active' : ''}" data-s7-steel="${s}">${s}</button>
                `
                )
                .join('')}
            </div>
          </div>
        </div>

        <div class="ai-inline-note">
          ${ICONS.sparkles}
          <p>${escapeHtml(selectedLayer.detail)}</p>
        </div>

        ${(() => {
          const bbs = state.cadfabric?.bundle?.project?.structuralBbsStatus || null;
          const isApproved = Boolean(bbs?.approved);
          return `
            <div class="param-section" style="margin-top:10px;padding:12px;border-radius:12px;border:1px solid ${isApproved ? 'rgba(34,197,94,0.38)' : 'rgba(212,175,55,0.32)'};background:rgba(15,23,42,0.42);">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <div>
                  <div class="param-label" style="margin-bottom:2px;">Thẩm tra &amp; Ký duyệt Cốt thép (BBS · Chuẩn Null != 0)</div>
                  <div style="font-size:12px;color:rgba(247,245,240,0.8);">
                    ${
                      isApproved
                        ? `<strong>ĐÃ PHÊ DUYỆT:</strong> ${escapeHtml(bbs.approverName)} (${escapeHtml(bbs.approvalId)})${bbs.totalNetMassKg ? ` · <strong>${bbs.totalNetMassKg} kg</strong> thép` : ''}`
                        : `<strong>SƠ BỘ:</strong> Chờ Kỹ sư Kết cấu kiểm toán &amp; ký duyệt${bbs?.draftBarsCount ? ` (${bbs.draftBarsCount} nhóm thanh nháp TCVN 5574)` : ''}`
                    }
                  </div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  ${
                    state.cadfabric?.active
                      ? `<button type="button" class="mini-ghost-btn" data-s7-export-handoff>${ICONS.download} <span>Xuất hồ sơ gửi Kỹ sư</span></button>
                         <button type="button" class="mini-ghost-btn" data-s7-toggle-bbs-form>${isApproved ? 'Cập nhật chữ ký BBS' : 'Nhập bảng thép đã ký duyệt'}</button>`
                      : ''
                  }
                </div>
              </div>
              <form class="s7-bbs-form" data-s7-bbs-form hidden>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <input type="text" class="ws-input" name="approverName" placeholder="Họ tên Kỹ sư (vd: KS. Trần Minh Quân)" value="${escapeHtml(bbs?.approverName || '')}" required />
                  <input type="text" class="ws-input" name="approvalId" placeholder="Số CCHN hành nghề (vd: CCHN-009911)" value="${escapeHtml(bbs?.approvalId || '')}" required />
                </div>
                <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;">
                  <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;">
                    <input type="checkbox" name="confirmDraftBars" checked />
                    <span>Xác nhận bảng thép TCVN 5574 sau kiểm toán ETABS/SAP2000</span>
                  </label>
                  <label style="display:inline-flex;align-items:center;gap:5px;color:rgba(247,245,240,0.75);">
                    <span>Hoặc nạp file JSON:</span>
                    <input type="file" accept=".json,application/json" data-s7-bbs-file style="max-width:210px;font-size:11px;" />
                  </label>
                </div>
                <div style="display:flex;justify-content:flex-end;gap:8px;">
                  <button type="button" class="mini-ghost-btn" data-s7-toggle-bbs-form>Hủy</button>
                  <button type="submit" class="btn-champagne-sm">Ký duyệt &amp; Mở khóa IFC4 + PDF S110</button>
                </div>
              </form>
            </div>
          `;
        })()}

        <div class="stage-primary-cta-bar">
          <div class="cta-summary">
            <span>Chi phí móng & kết cấu:</span>
            <strong>${budget.items[0].min} – ${budget.items[0].max} triệu</strong>
          </div>
          <button type="button" class="btn-champagne-primary" data-go-stage="8">
            Thiết kế điện nước MEP →
          </button>
        </div>
      </div>
    </div>
  `;
}

/**
 * Returns Stage 08 MEP systems enriched from real CadFabric `design_spec.json` data
 * when active, or static default residential systems otherwise.
 */
export function buildStage08MepSystems(state) {
  const cm = state?.cadfabric?.active ? state.cadfabric?.bundle?.cadModel : null;
  if (!cm) return MEP_SYSTEMS;

  const elecRuns = cm.elecRuns || [];
  const elecDevices = cm.elecDevices || [];
  const elecPanels = cm.elecPanels || [];
  const mepRuns = cm.mepRuns || [];
  const mepShafts = cm.mepShafts || [];
  const subRuns = cm.subsystemRuns || [];
  const storeyCount = (cm.storeys || []).filter((s) => !s.isRoof).length || 4;

  const powerRuns = elecRuns.filter((r) => r.circuitType !== 'LIGHT');
  const lightRuns = elecRuns.filter((r) => r.circuitType === 'LIGHT');
  const powerDevs = elecDevices.filter((d) => /POWER|OUTLET|SWITCH/i.test(d.kind || ''));
  const lightDevs = elecDevices.filter((d) => /LED|DOWNLIGHT|LIGHT/i.test(d.kind || ''));
  const cwRuns = mepRuns.filter((r) => /CW|WATER|BOOST|PUMP|HW/i.test(r.system || ''));
  const drRuns = mepRuns.filter((r) => /SOIL|GREY|DRAIN|GREASE|VENT|SEWER/i.test(r.system || ''));
  const wsys = cm.mepWaterSystem || null;
  const esch = cm.elecSchedule || null;
  const elvDoc = cm.elecElv || null;
  const sleeves = cm.mepSleeves || [];
  const isHvac = (r) => /HVAC|EXHAUST/i.test(`${r.system || ''} ${r.subsystemId || ''}`);
  const hvacRuns = subRuns.filter(isHvac);
  const acDevs = elecDevices.filter((d) => /AC_|EXHAUST/i.test(d.kind || ''));
  const otherRuns = subRuns.filter((r) => !isHvac(r));

  const wetShaft = mepShafts.find((s) => /WET/i.test(s.id || ''))?.id || 'SHAFT-WET-01';
  const exShaft = mepShafts.find((s) => /EXHAUST|HVAC/i.test(s.id || ''))?.id || 'SHAFT-EXHAUST-01';
  const totalLightW = Math.round(lightDevs.reduce((s, d) => s + (Number(d.powerW) || 12), 0));

  const isFnb = state?.cadfabric?.bundle?.project?.buildingType === 'fnb_shophouse';
  const elecPanelDevices = elecPanels.map((ep) => {
    const plLoad = (esch?.panels || []).find((pl) => pl.panel_id === ep.id);
    const circTxt = (plLoad?.circuits || [])
      .slice(0, 4)
      .map((c) => `${c.circuit_id.split('-').pop()}:${String(c.breaker || '').replace(/ 6kA| 30mA/g, '')}(${c.phase || 'L1'})`)
      .join(' · ');
    return {
      id: `cf-${ep.id}`,
      name: `${ep.id} · Tầng ${ep.storeyId}${plLoad?.p_calc_kw ? ` (${plLoad.p_calc_kw} kW)` : ''}`,
      info: `${ep.name}${ep.breaker ? ` · ${ep.breaker}` : ''}${circTxt ? ` | Lộ: ${circTxt}` : ''}`,
      altPrice: ep.feederCable ? `Cáp nguồn: ${ep.feederCable}` : 'Đồng bộ thông số AI Architect',
    };
  });
  if (esch?.roof_pump_panel) {
    const rp = esch.roof_pump_panel;
    elecPanelDevices.push({
      id: 'cf-db-pump-roof',
      name: `${rp.panel_id} · Tầng ${rp.storey_id || 'ROOF'} (${rp.p_calc_kw || 1.8} kW)`,
      info: `${(rp.loads || []).join(', ')} · ${rp.main_breaker || 'RCBO 2P-25A'}`,
      altPrice: `Cáp: ${rp.feeder_cable || 'Cu/XLPE 2×4+E2.5mm²'}`,
    });
  }
  if (esch?.phase_balance) {
    const pb = esch.phase_balance;
    elecPanelDevices.push({
      id: 'cf-phase-balance',
      name: `Cân pha MSB 3P (${pb.i_l1_a}A / ${pb.i_l2_a}A / ${pb.i_l3_a}A)`,
      info: `Lệch pha ${pb.imbalance_pct}% (${pb.balanced ? 'Đạt chuẩn ≤ 15%' : 'Cần hiệu chỉnh'}) · Tổng ${esch.total_calc_kw} kW · TN-S R≤4Ω + SPD Type 2`,
      altPrice: esch.msb_main_breaker || 'MCCB 3P + SPD',
    });
  }
  const steamerDev = powerDevs.find((d) => /STEAMER|32A/i.test(d.kind || ''));
  if (steamerDev) {
    elecPanelDevices.push({
      id: `cf-${steamerDev.id}`,
      name: `${steamerDev.label || steamerDev.kind} (${steamerDev.storeyId})`,
      info: `Nhánh nguồn riêng ${steamerDev.powerW ? `${steamerDev.powerW}W` : '3 pha 32A'} cho thiết bị công suất lớn${isFnb ? ' (khu bếp F&B)' : ''}.`,
      altPrice: 'Cáp chống cháy riêng biệt · Đạt kiểm định',
    });
  }

  const fc = wsys?.fixture_counts || {};
  const hyd = wsys?.hydraulics || null;
  const cont = wsys?.continuity || null;
  const sanitaryTrioTxt = `${fc.TOILET || wsys?.toilet_count || 0} Bồn cầu · ${fc.BASIN || 0} Lavabo · ${fc.SHOWER || 0} Vòi sen${fc.KITCHEN ? ` · ${fc.KITCHEN} Chậu bếp` : ''}`;

  const waterSupplyDevices = wsys
    ? [
        wsys.underground_tank && {
          id: 'cf-tank-ug',
          name: wsys.underground_tank.label,
          info: wsys.underground_tank.description,
          altPrice: `Bơm đẩy ${wsys.transfer_pump?.specs?.power_w || 750}W · H=${wsys.transfer_pump?.specs?.head_m || 16}m · Q=${wsys.transfer_pump?.specs?.flow_m3h || 3.6}m³/h`,
        },
        wsys.roof_tank && {
          id: 'cf-tank-roof',
          name: `${wsys.roof_tank.label} & ${wsys.booster_pump?.label || 'Bơm tăng áp'}`,
          info: `${wsys.roof_tank.description} · ${wsys.booster_pump?.description || ''}`,
          altPrice: `NLMT ${wsys.solar_heater?.specs?.volume_l || 180}L + ${wsys.water_heaters?.length || 0} bình nóng lạnh ELCB`,
        },
        hyd && {
          id: 'cf-hydraulics-hunter',
          name: `Thủy lực Hunter (${hyd.total_wsfu || 0} WSFU · Q=${hyd.peak_flow_ls || 0} L/s · v=${hyd.cw_velocity_ms || 0} m/s)`,
          info: `Trục lạnh DN${hyd.cw_main_dn_mm || 32} · Trục nóng DN${hyd.hw_main_dn_mm || 25} · Đấu nối trực tiếp: ${sanitaryTrioTxt}`,
          altPrice: cont?.continuous ? `✓ Nối liền mạch 100% (${cont.checked_ports || 0} cổng · hở ${cont.max_gap_mm ?? 0}mm)` : 'Kiểm tra OpenBIM IFC4 Port',
        },
      ].filter(Boolean)
    : [
        {
          id: 'cf-water-supply',
          name: `Trục cấp nước PPR · ${wetShaft}`,
          info: `${cwRuns.length} đoạn tuyến cấp nước chính & nhánh cấp cho khu bếp, khu giặt và WC các tầng.`,
          altPrice: 'Ống PPR D25–D32 đồng bộ AI Architect',
        },
      ];

  const waterDrainDevices = wsys
    ? [
        wsys.septic_tank && {
          id: 'cf-septic-3c',
          name: wsys.septic_tank.label,
          info: `${wsys.septic_tank.description} -> ${wsys.manhole?.label || 'Hố ga D200'}`,
          altPrice: `Tách 100% trục phân D${hyd?.soil_stack_dn_mm || 110} & nước xám D${hyd?.grey_stack_dn_mm || 90} (i=2%)`,
        },
        {
          id: 'cf-toilets-roughin',
          name: `Thiết bị vệ sinh: ${sanitaryTrioTxt}`,
          info: `Đấu nối liền mạch vào trục SOIL_STACK D110, GREY_STACK D90 & thông hơi VENT_STACK D60 · ${sleeves.length} lỗ mở Sleeve · ${hyd?.total_dfu || 0} DFU.`,
          altPrice: 'Chi tiết bản vẽ ME-01, ME-04 & ME-05 · OpenBIM IFC4',
        },
      ].filter(Boolean)
    : [
        {
          id: 'cf-water-drain',
          name: isFnb ? `Trục thoát nước & tách mỡ (${drRuns.length} đoạn)` : `Trục thoát nước & thu sàn (${drRuns.length} đoạn)`,
          info: isFnb
            ? 'Tuyến thoát đứng PVC D110 trong hộp kỹ thuật ẩm tách biệt nước thải bếp và WC.'
            : 'Tuyến thoát đứng uPVC D110 & thoát xám riêng biệt, có ống thông hơi và siphon ngăn mùi.',
          altPrice: 'uPVC Class 2 đồng bộ cao độ dầm sàn',
        },
      ];

  const elvSummaryDevices = elvDoc
    ? [
        {
          id: 'cf-elv-net',
          name: `Điện nhẹ ELV: ${elvDoc.wifi_count || 0} Wi-Fi 6 · ${elvDoc.cctv_count || 0} CCTV · ${elvDoc.rj45_count || 0} RJ45`,
          info: `Tủ Rack 6U Switch PoE tầng 1 kết nối cáp Cat6 (${elvDoc.total_cat6_m || 0} md) tới các tầng & chuông cửa Intercom.`,
          altPrice: 'Chi tiết sơ đồ bản vẽ ME-06',
        },
      ]
    : [];

  return [
    {
      id: 'electric',
      label: 'Điện',
      color: '#F4D9AE',
      summary: `${elecPanels.length} tủ MSB/DB âm tường sảnh khô, ${powerRuns.length} tuyến PVC Ø25 đi âm nền cán vữa & đục rãnh âm tường, ${powerDevs.length} đế âm/ổ cắm phẳng vách.`,
      devices: elecPanelDevices.length
        ? elecPanelDevices
        : [
            {
              id: 'cf-elec-main',
              name: `Hệ thống điện động lực đi ngầm (${powerRuns.length} tuyến)`,
              info: 'Ống PVC Ø25 đi âm lớp cán nền + ngóc rãnh âm tường lên ổ cắm +400mm & trục máng cáp kỹ thuật.',
              altPrice: 'Đồng bộ AI Architect BIM',
            },
          ],
    },
    {
      id: 'lighting',
      label: 'Chiếu sáng',
      color: '#FFF1C8',
      summary: `${lightDevs.length} đèn (${lightDevs[0]?.label || 'LED downlight'}) + ${lightRuns.length} tuyến PVC Ø20 đi âm trần thạch cao & hạ rãnh âm tường xuống công tắc +1.25m.`,
      devices: [
        {
          id: 'cf-light-array',
          name: `${lightDevs[0]?.label || 'Đèn LED âm trần'} (${lightDevs.length} bộ)`,
          info: `${lightRuns.length} tuyến dây chiếu sáng phân bố đều các không gian sinh hoạt & phòng chức năng.`,
          altPrice: `Tổng công suất chiếu sáng ~${totalLightW.toLocaleString('vi-VN')} W`,
        },
      ],
    },
    {
      id: 'waterSupply',
      label: 'Cấp nước',
      color: '#9BD2F2',
      summary: wsys
        ? `Bể ngầm ${wsys.underground_tank?.specs?.volume_m3 || 3.5}m³ + Bơm đẩy ${wsys.transfer_pump?.specs?.power_w || 750}W -> Bồn mái ${wsys.roof_tank?.specs?.volume_l || 2000}L + NLMT (${cwRuns.length} đoạn PPR).`
        : `${cwRuns.length} tuyến ống cấp nước PPR từ hộp kỹ thuật ${wetShaft}.`,
      devices: waterSupplyDevices,
    },
    {
      id: 'waterDrain',
      label: 'Thoát nước',
      color: '#7FB7BE',
      summary: wsys
        ? `Tách phân ${wsys.toilet_count || 0} Bồn cầu D110 -> Bể tự hoại 3 ngăn ${wsys.septic_tank?.specs?.volume_m3 || 3.0}m³; nước xám D90 -> Hố ga (${sleeves.length} sleeve).`
        : (isFnb
          ? `${drRuns.length} tuyến thoát nước đứng D110 & nhánh thu sàn/tách mỡ bếp F&B.`
          : `${drRuns.length} tuyến thoát nước đứng D110 & nhánh thu sàn/chống mùi WC và bếp.`),
      devices: waterDrainDevices,
    },
    {
      id: 'hvac',
      label: 'Điều hòa',
      color: '#D5E5EE',
      summary: `${acDevs.length} dàn lạnh/quạt hút & ${hvacRuns.length} tuyến ống gió trục ${exShaft}.`,
      devices: [
        {
          id: 'cf-hvac-exhaust',
          name: isFnb
            ? `Hút khói bếp ${exShaft} & ĐHKK (${acDevs.length} thiết bị)`
            : `Hệ thống ĐHKK Inverter & thông gió ${exShaft} (${acDevs.length} thiết bị)`,
          info: isFnb
            ? `${hvacRuns.length} tuyến ống hút khói chuyên dụng khu bếp F&B dẫn lên mái kết hợp dàn lạnh Inverter.`
            : `${hvacRuns.length} tuyến ống gió thải/cấp khí tươi & ống đồng điều hòa dẫn qua hộp kỹ thuật các tầng.`,
          altPrice: isFnb ? 'Thông gió bếp F&B & điều hòa đồng bộ' : 'Điều hòa Inverter & thông gió đối lưu đồng bộ',
        },
      ],
    },
    {
      id: 'other',
      label: 'Hệ thống khác',
      color: '#E5C69B',
      summary: elvDoc
        ? `${elvDoc.wifi_count || 0} Wi-Fi 6 · ${elvDoc.cctv_count || 0} CCTV · ${otherRuns.length} tuyến báo cháy.`
        : `${otherRuns.length} tuyến báo cháy liên tầng (Fire Alarm) & tín hiệu an toàn.`,
      devices: [
        ...elvSummaryDevices,
        {
          id: 'cf-fire-alarm',
          name: `Hệ thống báo cháy liên tầng (${otherRuns.length} tuyến)`,
          info: 'Trục đứng & nhánh rẽ cáp tín hiệu báo cháy chống cháy 2×1.5mm² kết nối tất cả các tầng.',
          altPrice: 'Đạt chuẩn an toàn PCCC dân dụng TCVN',
        },
      ],
    },
  ];
}

/**
 * STAGE 08 — Thiết kế hệ thống điện nước – MEP (paired with live 3D X-Ray MEP Conduits)
 */
export function renderStage08(state) {
  const mep = state.mep;
  const s8ViewMode = mep.concealedViewMode || 'xray';
  const s8ZoneFilter = mep.zoneFilter || 'all';
  const cutRatio8 = Number(state.studio?.sectionCutRatio ?? 0.12);
  const systems = buildStage08MepSystems(state);
  const isCf = Boolean(state.cadfabric?.active && state.cadfabric?.bundle?.cadModel);

  const allVisibleDevices = systems
    .filter((sys) => mep.visibleSystems[sys.id])
    .flatMap((sys) => sys.devices.map((d) => ({ ...d, systemLabel: sys.label, color: sys.color })));

  const cm8 = state.cadfabric?.bundle?.cadModel;
  const wsys8 = cm8?.mepWaterSystem;
  const esch8 = cm8?.elecSchedule;
  const fc8 = wsys8?.fixture_counts || {};
  const cont8 = wsys8?.continuity || null;
  const hyd8 = wsys8?.hydraulics || null;
  const detailStripHtml = (wsys8 || esch8)
    ? `<div class="spec-grid-4" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:8px;margin-bottom:10px;">
        ${wsys8?.underground_tank ? `<div class="clash-report-box" style="margin:0;padding:8px 10px;"><div style="font-size:11px;opacity:.75;">Cấp nước & Bơm</div><div style="font-size:12px;font-weight:600;">Bể ${wsys8.underground_tank.specs?.volume_m3 || 3.5}m³ · Bơm ${wsys8.transfer_pump?.specs?.power_w || 750}W · Bồn ${wsys8.roof_tank?.specs?.volume_l || 2000}L</div></div>` : ''}
        ${wsys8?.septic_tank ? `<div class="clash-report-box" style="margin:0;padding:8px 10px;"><div style="font-size:11px;opacity:.75;">Thiết bị vệ sinh & Tự hoại</div><div style="font-size:12px;font-weight:600;">${fc8.TOILET || wsys8.toilet_count || 0} Cầu · ${fc8.BASIN || 0} Lavabo · ${fc8.SHOWER || 0} Sen · Tự hoại ${wsys8.septic_tank.specs?.volume_m3 || 3.0}m³</div></div>` : ''}
        ${cont8 ? `<div class="clash-report-box ${cont8.continuous ? 'is-clean' : ''}" style="margin:0;padding:8px 10px;"><div style="font-size:11px;opacity:.75;">Liên mạch & Thủy lực IFC4</div><div style="font-size:12px;font-weight:600;">${cont8.continuous ? '✓ Liền mạch 100%' : 'Cần kiểm tra'} (${cont8.max_gap_mm ?? 0}mm) · ${hyd8?.total_wsfu || 0} WSFU · Q=${hyd8?.peak_flow_ls || 0} L/s</div></div>` : ''}
        ${esch8?.phase_balance ? `<div class="clash-report-box" style="margin:0;padding:8px 10px;"><div style="font-size:11px;opacity:.75;">Phân mạch & Cân pha 3P</div><div style="font-size:12px;font-weight:600;">P_tt=${esch8.total_calc_kw || 0}kW · Lệch ${esch8.phase_balance.imbalance_pct}%</div></div>` : ''}
      </div>`
    : '';

  return `
    <div class="stage-studio-dock stage-08-dock">
      <div class="stage-controls-card stage-dock-wide">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">${
              isCf
                ? '6 hệ thống MEP 3D thực tế đồng bộ từ hồ sơ AI Architect'
                : '6 hệ thống tuyến ống MEP 3D tích hợp mô hình kiến trúc'
            }</span>
            <h3 class="stage-card-title">Bật / tắt lớp MEP & kiểm tra xung đột dầm cột</h3>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <div class="viewer-mode-toggle" role="group" aria-label="Chế độ xem MEP">
              <button
                type="button"
                class="viewer-mode-btn ${(state.studio?.viewerMode || 'studio3d') !== 'openbim_ifc' ? 'is-active' : ''}"
                data-studio-viewer-mode="studio3d"
              >3D Studio</button>
              <button
                type="button"
                class="viewer-mode-btn ${state.studio?.viewerMode === 'openbim_ifc' ? 'is-active' : ''}"
                data-studio-viewer-mode="openbim_ifc"
              >OpenBIM IFC4</button>
            </div>
            ${
              isCf
                ? `<button type="button" class="mini-ghost-btn" data-cf-replay-stage="8">Vẽ lại 3D MEP</button>`
                : ''
            }
            <button type="button" class="btn-champagne-sm" data-s8-check-clash>
              ${ICONS.shield} <span>Kiểm tra &amp; Xử lý xung đột</span>
            </button>
          </div>
        </div>

        ${detailStripHtml}

        <div class="param-section" style="margin-bottom:10px;padding:9px 12px;border-radius:10px;background:rgba(15,23,42,0.36);border:1px solid rgba(148,163,184,0.22);">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
            <div>
              <div class="param-label" style="margin-bottom:3px;">Chế độ mô tả Điện nước MEP đi ngầm 3D (Đúng tỷ lệ &amp; Biện pháp thi công)</div>
              <div style="font-size:11.5px;color:rgba(226,232,240,0.78);">
                Bể nước &amp; bể tự hoại 3 ngăn chôn ngầm <code>&lt; ±0.000</code> · Trục đứng trong hộp kỹ thuật xây gạch · Ống nhánh đi âm trần, âm nền &amp; đục rãnh âm tường.
              </div>
            </div>
            <div class="chip-row" style="margin:0;">
              <button type="button" class="glass-chip ${s8ViewMode === 'xray' ? 'is-active' : ''}" data-s8-view-mode="xray" title="Làm mờ vỏ kiến trúc để quan sát đầy đủ rãnh đục âm tường, ống âm nền, hộp kỹ thuật & bể ngầm">
                Bóc lớp X-Ray (Thấy đi ngầm)
              </button>
              <button type="button" class="glass-chip ${s8ViewMode === 'cutaway' ? 'is-active' : ''}" data-s8-view-mode="cutaway" title="Giữ nguyên tường hoàn thiện đặc và cắt bổ dọc để thấy đường ống nằm âm trong tường/sàn/hộp kỹ thuật">
                Mặt cắt A-A (Bổ tường/sàn)
              </button>
              <button type="button" class="glass-chip ${s8ViewMode === 'realistic' ? 'is-active' : ''}" data-s8-view-mode="realistic" title="Ẩn toàn bộ ống đi ngầm trong tường/trần/đất — chỉ giữ thiết bị lộ thiên thực tế (mặt công tắc, đèn, ĐH, TBVS, bồn mái)">
                Hoàn thiện (Ẩn ống ngầm)
              </button>
            </div>
          </div>
          ${
            s8ViewMode === 'cutaway'
              ? `<div style="display:flex;align-items:center;gap:10px;margin-top:8px;font-size:12px;">
                  <span style="white-space:nowrap;color:rgba(244,217,174,0.92);">Vị trí lát cắt A-A:</span>
                  <input type="range" min="-0.85" max="0.85" step="0.03" value="${cutRatio8}" data-coord-cut-ratio style="flex:1;max-width:280px;" />
                  <span style="font-size:11px;opacity:0.75;">Kéo mặt cắt qua khu WC / hộp kỹ thuật để xem ống âm tường &amp; bể ngầm</span>
                </div>`
              : ''
          }
          ${
            s8ViewMode !== 'realistic'
              ? `<div class="chip-row" style="margin-top:8px;align-items:center;">
                  <span style="font-size:11.5px;opacity:0.78;margin-right:4px;">Lọc lớp đi ngầm:</span>
                  ${[
                    ['all', 'Tất cả vùng (100%)'],
                    ['underground', 'Ngầm dưới đất (< ±0.00)'],
                    ['inWallFloor', 'Rãnh âm tường & Âm nền'],
                    ['ceilingShaft', 'Hộp kỹ thuật & Âm trần'],
                    ['exposed', 'Thiết bị lộ thiên & Mái'],
                  ]
                    .map(
                      ([zid, zlbl]) => `
                      <button type="button" class="mini-tab-btn ${s8ZoneFilter === zid ? 'is-active' : ''}" data-s8-zone-filter="${zid}">
                        ${zlbl}
                      </button>
                    `
                    )
                    .join('')}
                </div>`
              : ''
          }
        </div>

        ${
          (() => {
            const activeClashes = isCf
              ? (state.mep?.clashes ?? state.cadfabric?.bundle?.mepClashes ?? [])
              : MEP_CLASHES;
            const hasReport = isCf
              ? Boolean(mep.clashChecked || state.cadfabric?.bundle?.mepClashReport)
              : Boolean(mep.clashChecked);
            const resolved = isCf
              ? (Boolean(mep.clashesResolved) || (hasReport && activeClashes.length === 0))
              : Boolean(mep.clashesResolved);
            const isAutoResolving = Boolean(mep.clashAutoResolving) || (isCf && (!hasReport || !resolved));
            if (isAutoResolving) {
              return `
          <div class="clash-report-box">
            <div class="clash-report-head">
              <strong>⏳ Hệ thống đang tự động kiểm tra &amp; xử lý xung đột MEP – Kết cấu...</strong>
            </div>
          </div>`;
            }
            if (!hasReport && !resolved) {
              return `
          <div class="clash-report-box">
            <div class="clash-report-head">
              <strong>Sẵn sàng kiểm tra &amp; tự động xử lý xung đột MEP – Kết cấu</strong>
            </div>
          </div>`;
            }
            return `
          <div class="clash-report-box is-clean">
            <div class="clash-report-head">
              <strong>✓ 0 xung đột MEP – Kết cấu (Đã tự động kiểm định &amp; xử lý)</strong>
            </div>
          </div>
        `;
          })()
        }

        <div class="mep-system-list mep-system-grid">
          ${systems.map((sys) => {
            const on = mep.visibleSystems[sys.id];
            return `
              <button
                type="button"
                class="mep-sys-card ${on ? 'is-active' : ''}"
                data-s8-toggle="${sys.id}"
              >
                <div class="mep-sys-top">
                  <span class="mep-sys-dot" style="background:${sys.color}"></span>
                  <strong>${escapeHtml(sys.label)}</strong>
                  <span class="toggle-pill">${on ? 'Hiện' : 'Ẩn'}</span>
                </div>
                <p>${escapeHtml(sys.summary)}</p>
              </button>
            `;
          }).join('')}
        </div>

        <div class="param-section">
          <div class="param-label">Thiết bị MEP nổi bật (bấm để AI tư vấn thông số & so sánh vật tư)</div>
          <div class="chip-row">
            ${allVisibleDevices
              .map(
                (dev) => `
                <button
                  type="button"
                  class="glass-chip ${mep.selectedDeviceId === dev.id ? 'is-active' : ''}"
                  data-s8-device="${dev.id}"
                >
                  <span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${dev.color};margin-right:6px;"></span>
                  ${escapeHtml(dev.name)}
                </button>
              `
              )
              .join('')}
          </div>
        </div>

        <div class="stage-primary-cta-bar">
          <button type="button" class="btn-champagne-primary full-width" data-go-stage="9">
            Bóc tách khối lượng & dự toán →
          </button>
        </div>
      </div>
    </div>
  `;
}

/**
 * STAGE 09 — Bóc tách khối lượng & dự toán (Cost Dashboard + Chart + BOQ + Real Excel CSV Export)
 */
export function renderStage09(state, budget, boqRows) {
  const chartItems = [
    { label: 'Kết cấu', val: budget.items[0].mid },
    { label: 'Hoàn thiện', val: budget.items[1].mid },
    { label: 'Nội thất', val: budget.items[3].mid },
    { label: 'Điện nước', val: budget.items[2].mid },
    { label: 'Khác & dự phòng', val: budget.items[4].mid + budget.items[5].mid },
  ];
  const maxChartVal = Math.max(...chartItems.map((c) => c.val), 1);

  return `
    <div class="stage-09-layout">
      <!-- KPI Strip -->
      <div class="kpi-strip">
        <div class="kpi-card is-highlight">
          <span>Tổng dự toán</span>
          <strong>${fmtVndBillion(budget.midM)}</strong>
        </div>
        <div class="kpi-card">
          <span>Ngân sách mục tiêu</span>
          <strong>${fmtVndBillion(budget.targetM)}</strong>
        </div>
        <div class="kpi-card">
          <span>Chi phí vật tư</span>
          <strong>${fmtVndBillion(budget.materialM)}</strong>
        </div>
        <div class="kpi-card">
          <span>Chi phí nhân công</span>
          <strong>${fmtVndBillion(budget.laborM)}</strong>
        </div>
      </div>

      <!-- Category Chart + AI Actions -->
      <div class="boq-top-split">
        <div class="stage-visual-card boq-chart-card">
          <div class="stage-card-head">
            <div>
              <span class="stage-kicker">Phân bổ chi phí theo hạng mục (triệu đồng)</span>
              <h3 class="stage-card-title">Biểu đồ cơ cấu đầu tư</h3>
            </div>
            <span class="stage-pill-badge">${budget.totalFloorArea} m² sàn</span>
          </div>
          <div class="category-bars">
            ${chartItems
              .map(
                (c) => `
                <div class="cat-bar-col">
                  <span class="cat-bar-num">${c.val}</span>
                  <div class="cat-bar-rail">
                    <div class="cat-bar-fill" style="height:${Math.max(16, Math.round((c.val / maxChartVal) * 100))}%"></div>
                  </div>
                  <span class="cat-bar-lbl">${c.label}</span>
                </div>
              `
              )
              .join('')}
          </div>
        </div>

        <div class="stage-controls-card boq-actions-card">
          <span class="stage-kicker">Tối ưu & xuất dự toán</span>
          <h3 class="stage-card-title">Hành động nhanh</h3>
          <button
            type="button"
            class="popover-action-btn ${state.boqOptimized ? 'is-active' : ''}"
            data-s9-optimize
          >
            ${ICONS.sparkles}
            <span>${state.boqOptimized ? '✓ Đang áp dụng gói tối ưu (-9% vật tư)' : 'AI tối ưu chi phí vật tư (-9%)'}</span>
          </button>
          <button
            type="button"
            class="popover-action-btn ${state.boqCompareVariant ? 'is-active' : ''}"
            data-s9-compare
          >
            ${ICONS.layers}
            <span>${state.boqCompareVariant ? 'Ẩn so sánh phương án' : 'So sánh Tiết kiệm / Tiêu chuẩn / Cao cấp'}</span>
          </button>
          <button type="button" class="btn-champagne-primary full-width" data-s9-export-excel>
            ${ICONS.download} <span>${budget.isCadFabricReal && state.cadfabric?.bundle?.assets?.boqXlsxUrl ? 'Tải bảng BOQ Excel thật (.XLSX)' : 'Xuất bảng dự toán Excel (.CSV)'}</span>
          </button>
          <button type="button" class="mini-ghost-btn full-width" data-go-stage="10">
            Chuyển sang 10. Hồ sơ thi công →
          </button>
        </div>
      </div>

      ${
        state.boqCompareVariant
          ? (() => {
              const cfTiers = state.cadfabric?.active ? state.cadfabric?.bundle?.budget?.tiersComparison || [] : [];
              if (cfTiers.length > 0) {
                return `
        <div class="compare-variants-bar">
          ${cfTiers
            .map(
              (tc) =>
                `<div><span>${escapeHtml(tc.label || tc.tier_id)}:</span> <strong>${fmtVndBillion(Math.round((Number(tc.known_subtotal_vnd) || 0) / 1e6))}</strong></div>`
            )
            .join('')}
        </div>
      `;
              }
              return `
        <div class="compare-variants-bar">
          <div><span>Gói Tiết kiệm:</span> <strong>${fmtVndBillion(Math.round(budget.midM * 0.85))}</strong></div>
          <div><span>Phương án hiện tại:</span> <strong>${fmtVndBillion(budget.midM)}</strong></div>
          <div><span>Gói Cao cấp:</span> <strong>${fmtVndBillion(Math.round(budget.midM * 1.26))}</strong></div>
        </div>
      `;
            })()
          : ''
      }

      <!-- Regional & Custom Contractor Pricebook Panel -->
      ${
        state.cadfabric?.active
          ? (() => {
              const pb = state.cadfabric?.bundle?.budget?.pricebook || {};
              const curStatus = String(pb.status || 'DEMO').toUpperCase();
              const isDemo = curStatus === 'DEMO';
              const curPreset = String(pb.presetId || (isDemo ? 'vn_base_demo' : 'custom'));
              const presets = Array.isArray(pb.presets) && pb.presets.length
                ? pb.presets
                : [
                    { id: 'vn_base_demo', label: 'Đơn giá tham khảo chuẩn (Mặc định DEMO)' },
                    { id: 'vn_hcm_2026', label: 'TP.HCM & Đông Nam Bộ (+8%)' },
                    { id: 'vn_hn_2026', label: 'Hà Nội & Miền Bắc (+2%)' },
                    { id: 'vn_central_2026', label: 'Đà Nẵng & Miền Trung (-4%)' },
                    { id: 'contractor_custom', label: 'Bảng báo giá Nhà thầu chính thức (CSV/JSON)' },
                  ];
              return `
      <div class="boq-pricebook-card" data-s9-pricebook-panel>
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Bảng đơn giá khu vực &amp; Nhà thầu (${escapeHtml(pb.sourceId || 'VN_BASE_NORMS_DEMO_2026')})</span>
            <h3 class="stage-card-title">Áp dụng đơn giá thực tế cho dự toán BOQ</h3>
          </div>
          <span class="stage-pill-badge ${isDemo ? '' : 'is-verified'}">${escapeHtml(
            curStatus === 'OFFICIAL'
              ? 'ĐƠN GIÁ CHÍNH THỨC'
              : curStatus === 'REGIONAL_ESTIMATE'
              ? 'ĐƠN GIÁ KHU VỰC'
              : 'ĐƠN GIÁ DEMO'
          )}</span>
        </div>
        <div class="boq-pricebook-controls">
          <label class="boq-pb-field">
            <span>Bộ đơn giá khu vực / Nhà thầu</span>
            <select class="boq-pb-input" data-s9-pb-preset>
              ${presets
                .map(
                  (pr) => `<option value="${escapeHtml(pr.id)}" ${pr.id === curPreset ? 'selected' : ''}>${escapeHtml(pr.label)}</option>`
                )
                .join('')}
            </select>
          </label>
          <label class="boq-pb-field">
            <span>Mã nguồn / Tên báo giá (tuỳ chọn)</span>
            <input type="text" class="boq-pb-input" data-s9-pb-source value="${escapeHtml(
              isDemo ? '' : pb.sourceId || ''
            )}" placeholder="VD: BAO_GIA_NHA_THAU_Q4_2026" />
          </label>
          <label class="boq-pb-field">
            <span>Tải file CSV/JSON đơn giá nhà thầu (tuỳ chọn)</span>
            <input type="file" class="boq-pb-input" accept=".csv,.json" data-s9-pb-file />
          </label>
        </div>
        <div class="boq-pricebook-actions">
          <button type="button" class="mini-ghost-btn" data-s9-download-pb-template>
            ${ICONS.download} <span>Tải mẫu CSV đơn giá</span>
          </button>
          <button type="button" class="btn-champagne-sm" data-s9-apply-pricebook>
            ${ICONS.sparkles} <span>Áp dụng đơn giá &amp; tính lại BOQ</span>
          </button>
        </div>
      </div>`;
            })()
          : ''
      }

      <!-- Full Detailed BOQ Table (click any row to highlight corresponding 3D geometry) -->
      <div class="boq-table-card">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Bóc tách khối lượng từ mô hình BIM · Bấm vào dòng để sáng cấu kiện 3D</span>
            <h3 class="stage-card-title">Bảng khối lượng & dự toán chi tiết</h3>
          </div>
          ${
            state.studio?.highlightedBoqId
              ? `<button type="button" class="mini-ghost-btn" data-s9-highlight="">Bỏ chọn vùng 3D</button>`
              : ''
          }
        </div>
        <div class="boq-table-scroll">
          <table class="boq-table">
            <thead>
              <tr>
                <th>Tên hạng mục</th>
                <th>Quy cách / Vật liệu</th>
                <th>ĐVT</th>
                <th class="num">Khối lượng</th>
                <th class="num">ĐG Vật tư (tr)</th>
                <th class="num">ĐG Nhân công (tr)</th>
                <th class="num">Thành tiền (tr)</th>
              </tr>
            </thead>
            <tbody>
              ${boqRows
                .map((r) => {
                  const isHi = state.studio?.highlightedBoqId === r.id;
                  return `
                  <tr
                    class="boq-clickable-row ${isHi ? 'is-highlighted' : ''}"
                    data-s9-highlight="${r.id}"
                    title="Bấm để tô sáng hạng mục trên mô hình 3D"
                  >
                    <td><strong>${escapeHtml(r.name)}</strong></td>
                    <td class="muted">${escapeHtml(r.spec)}</td>
                    <td>${escapeHtml(r.unit)}</td>
                    <td class="num">${r.qty == null ? '— (Null)' : Number(r.qty).toLocaleString('vi-VN')}</td>
                    <td class="num">${r.matUnit == null ? '—' : r.matUnit}</td>
                    <td class="num">${r.labUnit == null ? '—' : r.labUnit}</td>
                    <td class="num highlight">${r.totalM == null ? '<span class="pill-warn">Chờ hồ sơ (Null)</span>' : Number(r.totalM).toLocaleString('vi-VN')}</td>
                  </tr>
                `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}

function renderSovereignDossierConsole(state) {
  const proj = state.cadfabric?.bundle?.project || {};
  const sc = proj.dossierScorecard || null;
  const par = proj.dossierParallelReport || null;
  const vis = proj.dossierVisualAudit || sc?.visual_audit || null;
  const arb = proj.dossierArbitration || null;
  const live = proj.dossierLiveStatus || null;
  const docs = state.docs || {};
  const mode = docs.dossierMode || 'agent_qa';
  const running = Boolean(docs.dossierJobRunning || live?.status === 'running');
  const statusText = docs.dossierJobStatusText || live?.phase || '';

  const discSpecs = [
    ['KT', 'Kiến trúc', 25],
    ['KC', 'Kết cấu', 25],
    ['MEP', 'Điện - Nước (MEP)', 20],
    ['DT', 'Dự toán BOQ', 15],
  ];

  const allCodes = [];
  for (const [d] of discSpecs) {
    const codes = par?.agents?.[d]?.sheet_codes || [];
    for (const c of codes) {
      if (c && !allCodes.includes(c)) allCodes.push(c);
    }
  }
  const sheetOptions = allCodes.length
    ? allCodes
    : ['KT-02', 'KT-06', 'KC-01', 'KC-04', 'ME-01-03', 'ME-04-03', 'P-06-02', 'DT-01'];
  const selectedCode = docs.selectedSheetCode && sheetOptions.includes(docs.selectedSheetCode)
    ? docs.selectedSheetCode
    : sheetOptions[0];

  const score100 = sc?.score_100 != null ? `${sc.score_100}/100` : '—';
  const visScore = sc?.visual_score_100 ?? vis?.visual_score_100 ?? null;
  const combScore = sc?.combined_score_100 ?? null;
  const conc = par?.concurrency || sc?.parallel_concurrency || null;
  const aiConflicts = Array.isArray(arb?.ai_fixable_conflicts) ? arb.ai_fixable_conflicts : [];
  const engHolds = Array.isArray(arb?.engineer_signoff_holds) ? arb.engineer_signoff_holds : [];
  const visDefs = Array.isArray(vis?.defects) ? vis.defects : [];
  const visSheets = Array.isArray(vis?.audited_sheets) ? vis.audited_sheets : [];

  return `
    <section class="sovereign-dossier-panel" data-s10-sovereign-dossier-panel>
      <div class="sovereign-dossier-head">
        <div class="sovereign-dossier-title">
          <strong>Sovereign Dossier Studio (4 Agent Bộ môn Song song)</strong>
          ${
            conc?.parallel_overlap_detected
              ? `<span class="sovereign-conc-pill">${Number(conc.distinct_threads || 4)} luồng · ${Number(conc.speedup_ratio || 1)}x (${Number(conc.total_wall_s || 0)}s)</span>`
              : ''
          }
          ${running ? `<span class="sovereign-conc-pill is-live">ĐANG CHẠY ${escapeHtml(statusText)}</span>` : ''}
        </div>
        <div class="sovereign-dossier-actions">
          <select class="mini-select" data-s10-dossier-mode aria-label="Chế độ Sovereign Dossier">
            <option value="agent_qa" ${mode === 'agent_qa' ? 'selected' : ''}>Agent QA (VLM + Tự vá lỗi)</option>
            <option value="sovereign_full" ${mode === 'sovereign_full' ? 'selected' : ''}>Sovereign Full (4 Agent Closed-Loop)</option>
            <option value="deterministic" ${mode === 'deterministic' ? 'selected' : ''}>Deterministic (~4.5s · 0 Token)</option>
          </select>
          <button type="button" class="btn-champagne-sm" data-s10-dossier-run ${running ? 'disabled' : ''}>
            Chạy 4 Agent Song song
          </button>
          <button type="button" class="mini-ghost-btn" data-s10-dossier-grade ${running ? 'disabled' : ''}>
            Chấm điểm &amp; Soi ảnh
          </button>
        </div>
      </div>

      <div class="sovereign-dossier-agents">
        ${discSpecs
          .map(([disc, label, maxPts]) => {
            const ag = par?.agents?.[disc] || live?.disciplines?.[disc] || {};
            const dim = sc?.dimensions?.[disc] || {};
            const st = ag.status || (dim.ok === true ? 'PASSED' : dim.ok === false ? 'WARN' : 'READY');
            const stClass = st === 'PASSED' ? 'is-ok' : st === 'FAILED' ? 'is-fail' : 'is-pending';
            const cnt = Number(ag.sheet_count || 0);
            const ptTxt = dim.score != null ? `${dim.score}/${dim.max_score || maxPts}` : `—/${maxPts}`;
            const visD = vis?.per_discipline?.[disc];
            return `
              <div class="sovereign-agent-card ${stClass}" data-s10-agent-card="${disc}">
                <div class="sovereign-agent-top">
                  <strong>[${disc}] ${escapeHtml(label)}</strong>
                  <span class="sovereign-agent-pill ${stClass}">${escapeHtml(st)}</span>
                </div>
                <div class="sovereign-agent-metrics">
                  <span>Số tờ: <b>${cnt > 0 ? `${cnt} A3` : '—'}</b></span>
                  <span>Điểm: <b>${escapeHtml(ptTxt)}</b></span>
                  ${visD != null ? `<span>Visual: <b>${Number(visD).toFixed(1)}</b></span>` : ''}
                  ${ag.elapsed_s ? `<span>${Number(ag.elapsed_s).toFixed(1)}s</span>` : ''}
                </div>
              </div>
            `;
          })
          .join('')}
      </div>

      <div class="sovereign-score-strip">
        <div>Hard-Gate Score (VN_DOSSIER_STANDARD_V1): <strong>${escapeHtml(score100)}</strong></div>
        <div>Visual Audit (${escapeHtml(vis?.mode || 'pixel_qa')}): <strong>${visScore != null ? `${visScore}/100` : 'Chưa soi'}</strong></div>
        ${combScore != null ? `<div>Điểm Tổng hợp (80/20): <strong>${combScore}/100</strong></div>` : ''}
        <div>Xung đột AI tự vá: <strong>${aiConflicts.length}</strong></div>
        <div>Cổng chờ Kỹ sư (Null != 0): <strong>${engHolds.length}</strong></div>
      </div>

      ${
        visDefs.length
          ? `<div class="docs-readiness-alert">
              <strong>Lỗi thị giác phát hiện (${visDefs.length}):</strong>
              ${visDefs
                .slice(0, 4)
                .map((d) => `[${escapeHtml(d.discipline || '')} ${escapeHtml(d.sheet_code || '')}] ${escapeHtml(d.description || '')}`)
                .join(' · ')}
            </div>`
          : ''
      }

      ${
        visSheets.length
          ? `<div class="sovereign-thumb-strip">
              ${visSheets
                .slice(0, 8)
                .map((sh) =>
                  sh.assetUrl
                    ? `<button type="button" class="sovereign-thumb-btn" data-s10-sheet-thumb="${escapeHtml(sh.sheet_code || '')}" title="Xem ${escapeHtml(sh.sheet_code || '')}">
                        <img src="${escapeHtml(sh.assetUrl)}" alt="${escapeHtml(sh.sheet_code || '')}" loading="lazy" />
                        <span>${escapeHtml(sh.sheet_code || '')} · ${sh.pixel_qa?.pixel_score_100 ?? 100}/100</span>
                      </button>`
                    : ''
                )
                .join('')}
            </div>`
          : ''
      }

      <div class="sovereign-refine-row">
        <select class="mini-select" data-s10-sheet-select aria-label="Chọn tờ bản vẽ A3">
          ${sheetOptions
            .map((c) => `<option value="${escapeHtml(c)}" ${c === selectedCode ? 'selected' : ''}>${escapeHtml(c)}</option>`)
            .join('')}
        </select>
        <button type="button" class="mini-ghost-btn" data-s10-sheet-preview-btn>Xem ảnh tờ (&lt;2s)</button>
        <input
          type="text"
          class="sovereign-refine-input"
          data-s10-sheet-refine-input
          value="${escapeHtml(docs.sheetRefineInstruction || '')}"
          placeholder="Nhập lệnh cho Agent tinh chỉnh tờ này (vd: bổ sung ghi chú chống thấm sênô P-06-02)..."
        />
        <button type="button" class="btn-champagne-sm" data-s10-sheet-refine-btn ${running ? 'disabled' : ''}>
          AI Tinh chỉnh tờ này
        </button>
      </div>

      ${
        docs.sheetPreviewUrl
          ? `<div class="sovereign-sheet-preview" data-s10-sheet-preview-box>
              <div class="sovereign-sheet-preview-meta">
                <span>Đang xem: <strong>${escapeHtml(docs.sheetPreviewMeta?.sheetCode || selectedCode)}</strong></span>
                ${docs.sheetPreviewMeta?.elapsed_s != null ? `<span>${docs.sheetPreviewMeta.elapsed_s}s (${escapeHtml(docs.sheetPreviewMeta.source || 'direct')})</span>` : ''}
              </div>
              <img src="${escapeHtml(docs.sheetPreviewUrl)}" alt="Preview ${escapeHtml(selectedCode)}" />
            </div>`
          : ''
      }
    </section>
  `;
}

/**
 * STAGE 10 — Hồ sơ thi công hoàn chỉnh
 */
export function renderStage10(state, budget) {
  const isCf = Boolean(state.cadfabric?.active);
  const approvals = state.cadfabric?.bundle?.project?.approvals || null;
  const readiness = state.cadfabric?.bundle?.project?.constructionReadiness || null;
  const isBlockedNfc = readiness?.verdict === 'NOT_FOR_CONSTRUCTION';
  const isVerified =
    !isBlockedNfc &&
    (state.docs.reviewStatus === 'verified' ||
      Boolean(approvals?.is_construction_released) ||
      readiness?.verdict === 'READY_FOR_ENGINEER_SIGN_OFF');
  const activeCat = state.docs?.categoryFilter || 'all';
  const allDeliverables =
    isCf && state.cadfabric?.bundle?.assets?.deliverables?.length
      ? state.cadfabric.bundle.assets.deliverables
      : STAGE10_DELIVERABLES;
  const deliverables =
    activeCat === 'all'
      ? allDeliverables
      : allDeliverables.filter((d) => !d.docCategory || d.docCategory === activeCat || d.docCategory === 'all');

  const readinessHtml = (() => {
    if (!isCf) return '';
    const verdict = readiness?.verdict || 'CONDITIONAL_HOLD';
    const verdictClass =
      verdict === 'READY_FOR_ENGINEER_SIGN_OFF'
        ? 'is-ready'
        : verdict === 'NOT_FOR_CONSTRUCTION'
        ? 'is-blocked'
        : 'is-hold';
    const verdictLabel =
      readiness?.verdict_label_vi ||
      (verdict === 'READY_FOR_ENGINEER_SIGN_OFF'
        ? 'SẴN SÀNG KỸ SƯ KÝ ĐÓNG DẤU'
        : verdict === 'NOT_FOR_CONSTRUCTION'
        ? 'CHƯA ĐẠT CHUẨN THI CÔNG'
        : 'CHƯA CHẠY THẨM TRA ROLE 7');
    const score = readiness?.readiness_score_100 != null ? `${readiness.readiness_score_100}/100` : '—';
    const p = readiness?.parity || {};
    const pdfA = readiness?.pdf_audit || {};
    const boqA = readiness?.boq_audit || {};
    const zipA = readiness?.zip_hygiene || {};
    const aiBlockers = Array.isArray(boqA.ai_fixable_blockers) ? boqA.ai_fixable_blockers : [];
    const engHolds = Array.isArray(boqA.engineer_signoff_holds) ? boqA.engineer_signoff_holds : [];

    return `
      <section class="docs-readiness-panel ${verdictClass}" data-s10-readiness-panel>
        <div class="docs-readiness-head">
          <div class="docs-readiness-title-wrap">
            <span class="docs-readiness-pill ${verdictClass}">${escapeHtml(verdictLabel)}</span>
            <strong>Điểm thẩm tra Role 7 QA: ${escapeHtml(score)}</strong>
          </div>
          <div class="docs-readiness-actions">
            <button type="button" class="mini-ghost-btn" data-s10-export-turntable>Quay Video 3D Fly-by (Cycles)</button>
            <button type="button" class="mini-ghost-btn" data-s10-export-video>Xuất Video Trình diễn (MP4)</button>
            <button type="button" class="mini-ghost-btn" data-s10-sanity-audit>Kiểm chuẩn S1–S8</button>
            <button type="button" class="mini-ghost-btn" data-s10-run-audit>Thẩm tra lại hồ sơ</button>
            <button type="button" class="btn-champagne-sm" data-s10-autofix-handover>
              Tự động đồng bộ &amp; vá lỗi hồ sơ
            </button>
          </div>
        </div>
        ${
          readiness
            ? `
          <div class="docs-readiness-kpis">
            <div class="docs-readiness-kpi">
              <span>Đồng bộ đa bộ môn</span>
              <strong>${p.ok ? 'PASS' : 'LỆCH'} · ${Number(p.passed || 0)}/${Number(p.total || 0)}</strong>
            </div>
            <div class="docs-readiness-kpi">
              <span>Bản vẽ PDF A3</span>
              <strong>${pdfA.ok ? 'PASS' : 'LỖI'} · ${Number(pdfA.page_count || 0)} tờ</strong>
            </div>
            <div class="docs-readiness-kpi">
              <span>Phủ BOQ &amp; Lỗi AI</span>
              <strong>${Number(boqA.coverage_pct || 0)}% · AI lỗi=${Number(boqA.ai_fixable_count || 0)}</strong>
            </div>
            <div class="docs-readiness-kpi">
              <span>ZIP &amp; Blender 3D</span>
              <strong>${zipA.exists ? `${zipA.size_mb} MB` : 'Chưa nén'} · blend ${Number(readiness.blend_size_mb || 0)} MB</strong>
            </div>
          </div>
          ${
            Array.isArray(p.checks) && p.checks.length
              ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">
                  ${p.checks
                    .map(
                      (chk) => `<span class="bim-cad-feature-pill" style="${
                        chk.ok
                          ? 'border-color:rgba(34,197,94,0.35);color:#bbf7d0;'
                          : 'border-color:rgba(239,68,68,0.45);color:#fecaca;'
                      }">${chk.ok ? '✓' : '✕'} ${escapeHtml(chk.id || chk.label || '')}</span>`
                    )
                    .join('')}
                </div>`
              : ''
          }
          ${
            (Array.isArray(p.mismatches) && p.mismatches.length) || aiBlockers.length
              ? `<div class="docs-readiness-alert" style="margin-top:8px;">
                  <strong>⏳ Hệ thống đang tự động đồng bộ &amp; xử lý chênh lệch đa bộ môn...</strong>
                </div>`
              : ''
          }
          ${
            engHolds.length
              ? `<details class="docs-readiness-holds">
                  <summary>Danh mục chờ Kỹ sư Hành nghề ký đóng dấu (${engHolds.length} · Null != 0)</summary>
                  <ul>
                    ${engHolds.map((h) => `<li><code>${escapeHtml(h.code || '')}</code> — ${escapeHtml(h.message || '')}</li>`).join('')}
                  </ul>
                </details>`
              : ''
          }
        `
            : `<p class="docs-status-sub">Nhấn <strong>Tự động đồng bộ &amp; vá lỗi hồ sơ</strong> để Role 7 QA kiểm tra đối chiếu 2D ↔ IFC4 ↔ BOQ ↔ 3D và xuất <code>00_Bien_Ban_Tham_Tra_Ky_Ket.pdf</code>.</p>`
        }
      </section>
    `;
  })();

  return `
    <div class="stage-10-layout">
      <div class="docs-status-banner ${isVerified ? 'is-verified' : ''}">
        <div class="docs-status-left">
          ${ICONS.shield}
          <div>
            <div class="docs-status-title">
              Trạng thái kỹ thuật:
              <strong>${isVerified ? 'Đã xác nhận kỹ sư / Sẵn sàng ký kết' : 'Đang kiểm tra chuyên môn'}</strong>
            </div>
            <p class="docs-status-sub">
              Hồ sơ đồng bộ đầy đủ giữa bản vẽ 2D, mô hình BIM 3D, kết cấu, MEP và dự toán (${fmtVndBillion(budget.midM)}).
            </p>
          </div>
        </div>
        <button type="button" class="mini-ghost-btn" data-s10-toggle-review ${isBlockedNfc ? 'disabled title="Chưa thể xác nhận khi Role 7 QA đang NOT_FOR_CONSTRUCTION"' : ''}>
          ${isBlockedNfc ? 'Chờ vá lỗi Role 7 trước khi xác nhận' : isVerified ? 'Chuyển về đang rà soát' : 'Xác nhận đã kiểm tra chuyên môn'}
        </button>
      </div>

      ${readinessHtml}
      ${isCf ? renderSovereignDossierConsole(state) : ''}

      <div class="floor-pills" role="tablist" aria-label="Lọc danh mục hồ sơ">
        ${[
          ['all', 'Tất cả'],
          ['arch', 'Kiến trúc & BIM'],
          ['structure', 'Kết cấu'],
          ['mep', 'MEP'],
          ['boq', 'Dự toán BOQ'],
          ['render', 'Phối cảnh ArchViz'],
        ]
          .map(
            ([cid, lbl]) => `
          <button type="button" class="mini-tab-btn ${activeCat === cid ? 'is-active' : ''}" data-s10-cat="${cid}">${lbl}</button>
        `
          )
          .join('')}
      </div>

      <div class="docs-grid">
        ${deliverables.map((doc) => {
          const isZip = doc.id === 'doc-zip';
          const isMaster = doc.id === 'doc-master-dossier';
          return `
            <article class="doc-package-card ${isZip ? 'is-zip-card' : ''} ${isMaster ? 'is-master-card' : ''}">
              <div class="doc-pkg-top">
                <div class="doc-pkg-icon">${ICONS.doc}</div>
                <div class="doc-pkg-meta">
                  <h4>${escapeHtml(doc.title)}</h4>
                  <span>${escapeHtml(doc.pages)} · ${escapeHtml(doc.size)}</span>
                </div>
              </div>
              <p class="doc-pkg-summary">${escapeHtml(doc.summary)}</p>
              <div class="doc-pkg-bottom">
                <div class="doc-format-list">
                  ${
                    Array.isArray(doc.downloads) && doc.downloads.length > 0
                      ? doc.downloads
                          .map(
                            (dl) =>
                              `<a class="doc-fmt-tag is-downloadable" href="${escapeHtml(dl.url)}" download title="Tải ${escapeHtml(dl.label || dl.format)}${dl.size ? ' (' + escapeHtml(dl.size) + ')' : ''}">↓ ${escapeHtml(dl.format)}</a>`
                          )
                          .join('')
                      : doc.formats.map((f) => `<span class="doc-fmt-tag">${f}</span>`).join('')
                  }
                </div>
                <div class="doc-pkg-actions">
                  <button type="button" class="mini-ghost-btn" data-s10-preview="${doc.id}">
                    ${ICONS.eye} <span>Xem trước</span>
                  </button>
                  <button type="button" class="${isZip || isMaster ? 'btn-champagne-sm' : 'mini-ghost-btn'}" data-s10-download="${doc.id}">
                    ${ICONS.download} <span>${isZip ? 'Tải toàn bộ' : isMaster ? 'Tải trọn bộ A3' : 'Tải xuống'}</span>
                  </button>
                </div>
              </div>
            </article>
          `;
        }).join('')}
      </div>
    </div>
  `;
}
