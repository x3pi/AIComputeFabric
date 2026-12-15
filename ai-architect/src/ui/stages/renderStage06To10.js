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
              <span class="stage-kicker">Phối cảnh nội thất thật từ CadFabric ArchViz</span>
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
  const selectedLayer =
    STRUCTURAL_LAYERS.find((l) => l.id === st.selectedComponent) || STRUCTURAL_LAYERS[0];

  return `
    <div class="stage-studio-dock stage-07-dock">
      <div class="stage-controls-card stage-dock-wide">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Kết cấu chịu lực 3D X-Ray · Cấu kiện: ${escapeHtml(selectedLayer.label)}</span>
            <h3 class="stage-card-title">Bật / tắt lớp kết cấu & chọn phương án móng</h3>
          </div>
          <span class="stage-pill-badge">Bê tông ${st.concreteGrade} · Thép ${st.steelGrade}</span>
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
  const cwRuns = mepRuns.filter((r) => /CW|WATER|BOOST/i.test(r.system || ''));
  const drRuns = mepRuns.filter((r) => /DRAIN|GREASE/i.test(r.system || ''));
  const isHvac = (r) => /HVAC|EXHAUST/i.test(`${r.system || ''} ${r.subsystemId || ''}`);
  const hvacRuns = subRuns.filter(isHvac);
  const acDevs = elecDevices.filter((d) => /AC_|EXHAUST/i.test(d.kind || ''));
  const otherRuns = subRuns.filter((r) => !isHvac(r));

  const wetShaft = mepShafts.find((s) => /WET/i.test(s.id || ''))?.id || 'SHAFT-WET-01';
  const exShaft = mepShafts.find((s) => /EXHAUST|HVAC/i.test(s.id || ''))?.id || 'SHAFT-EXHAUST-01';
  const totalLightW = Math.round(lightDevs.reduce((s, d) => s + (Number(d.powerW) || 12), 0));

  const isFnb = state?.cadfabric?.bundle?.project?.buildingType === 'fnb_shophouse';
  const elecPanelDevices = elecPanels.map((ep) => ({
    id: `cf-${ep.id}`,
    name: `${ep.id} · Tầng ${ep.storeyId}`,
    info: `${ep.name}${ep.breaker ? ` · ${ep.breaker}` : ''}`,
    altPrice: ep.feederCable ? `Cáp nguồn: ${ep.feederCable}` : 'Đồng bộ thông số CadFabric',
  }));
  const steamerDev = powerDevs.find((d) => /STEAMER|32A/i.test(d.kind || ''));
  if (steamerDev) {
    elecPanelDevices.push({
      id: `cf-${steamerDev.id}`,
      name: `${steamerDev.label || steamerDev.kind} (${steamerDev.storeyId})`,
      info: `Nhánh nguồn riêng ${steamerDev.powerW ? `${steamerDev.powerW}W` : '3 pha 32A'} cho thiết bị công suất lớn${isFnb ? ' (khu bếp F&B)' : ''}.`,
      altPrice: 'Cáp chống cháy riêng biệt · Đạt kiểm định',
    });
  }

  return [
    {
      id: 'electric',
      label: 'Điện',
      color: '#F4D9AE',
      summary: `${elecPanels.length} tủ điện MSB/DB, ${powerRuns.length} tuyến động lực & ổ cắm, ${powerDevs.length} thiết bị.`,
      devices: elecPanelDevices.length
        ? elecPanelDevices
        : [
            {
              id: 'cf-elec-main',
              name: `Hệ thống điện động lực (${powerRuns.length} tuyến)`,
              info: 'Máng cáp & dây Cu/XLPE phân phối qua các tầng.',
              altPrice: 'Đồng bộ CadFabric BIM',
            },
          ],
    },
    {
      id: 'lighting',
      label: 'Chiếu sáng',
      color: '#FFF1C8',
      summary: `${lightDevs.length} đèn (${lightDevs[0]?.label || 'LED downlight'}) trên ${lightRuns.length} lộ qua ${storeyCount} tầng.`,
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
      summary: `${cwRuns.length} tuyến ống cấp nước PPR từ hộp kỹ thuật ${wetShaft}.`,
      devices: [
        {
          id: 'cf-water-supply',
          name: `Trục cấp nước PPR · ${wetShaft}`,
          info: `${cwRuns.length} đoạn tuyến cấp nước chính & nhánh cấp cho khu bếp, khu giặt và WC các tầng.`,
          altPrice: 'Ống PPR D25–D32 đồng bộ CadFabric',
        },
      ],
    },
    {
      id: 'waterDrain',
      label: 'Thoát nước',
      color: '#7FB7BE',
      summary: isFnb
        ? `${drRuns.length} tuyến thoát nước đứng D110 & nhánh thu sàn/tách mỡ bếp F&B.`
        : `${drRuns.length} tuyến thoát nước đứng D110 & nhánh thu sàn/chống mùi WC và bếp.`,
      devices: [
        {
          id: 'cf-water-drain',
          name: isFnb ? `Trục thoát nước & tách mỡ (${drRuns.length} đoạn)` : `Trục thoát nước & thu sàn (${drRuns.length} đoạn)`,
          info: isFnb
            ? 'Tuyến thoát đứng PVC D110 trong hộp kỹ thuật ẩm tách biệt nước thải bếp và WC.'
            : 'Tuyến thoát đứng uPVC D110 & thoát xám riêng biệt, có ống thông hơi và siphon ngăn mùi.',
          altPrice: 'uPVC Class 2 đồng bộ cao độ dầm sàn',
        },
      ],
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
      summary: `${otherRuns.length} tuyến báo cháy liên tầng (Fire Alarm) & tín hiệu an toàn.`,
      devices: [
        {
          id: 'cf-fire-alarm',
          name: `Hệ thống báo cháy liên tầng (${otherRuns.length} tuyến)`,
          info: 'Trục đứng & nhánh rẽ cáp tín hiệu báo cháy chống cháy 2×1.5mm² kết nối tất cả các tầng.',
          altPrice: 'Đạt chuẩn an toàn PCCC dân dụng CadFabric',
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
  const systems = buildStage08MepSystems(state);
  const isCf = Boolean(state.cadfabric?.active && state.cadfabric?.bundle?.cadModel);

  const allVisibleDevices = systems
    .filter((sys) => mep.visibleSystems[sys.id])
    .flatMap((sys) => sys.devices.map((d) => ({ ...d, systemLabel: sys.label, color: sys.color })));

  return `
    <div class="stage-studio-dock stage-08-dock">
      <div class="stage-controls-card stage-dock-wide">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">${
              isCf
                ? '6 hệ thống MEP 3D thực tế đồng bộ từ hồ sơ CadFabric'
                : '6 hệ thống tuyến ống MEP 3D tích hợp mô hình kiến trúc'
            }</span>
            <h3 class="stage-card-title">Bật / tắt lớp MEP & kiểm tra xung đột dầm cột</h3>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            ${
              isCf
                ? `<button type="button" class="mini-ghost-btn" data-cf-replay-stage="8">Vẽ lại 3D MEP</button>`
                : ''
            }
            <button type="button" class="btn-champagne-sm" data-s8-check-clash>
              ${ICONS.shield} <span>Kiểm tra xung đột</span>
            </button>
          </div>
        </div>

        ${
          (() => {
            const activeClashes = isCf
              ? (state.mep?.clashes ?? state.cadfabric?.bundle?.mepClashes ?? [])
              : MEP_CLASHES;
            const hasReport = isCf
              ? Boolean(mep.clashChecked || state.cadfabric?.bundle?.mepClashReport)
              : Boolean(mep.clashChecked);
            if (!hasReport) {
              return `
          <div class="clash-report-box">
            <div class="clash-report-head">
              <strong>Chưa quét xung đột MEP – Kết cấu · Bấm "Kiểm tra xung đột" để kiểm định</strong>
            </div>
          </div>`;
            }
            const resolved = isCf
              ? (Boolean(mep.clashesResolved) || (hasReport && activeClashes.length === 0))
              : Boolean(mep.clashesResolved);
            return `
          <div class="clash-report-box ${resolved ? 'is-clean' : ''}">
            <div class="clash-report-head">
              <strong>
                ${
                  resolved
                    ? '✓ 0 xung đột MEP – Kết cấu (Đã kiểm định & xử lý)'
                    : `Phát hiện ${activeClashes.length} điểm xung đột giữa đường ống & dầm cột`
                }
              </strong>
              ${
                !resolved
                  ? `<button type="button" class="btn-champagne-sm" data-s8-resolve-clash>AI tự động xử lý</button>`
                  : ''
              }
            </div>
            ${
              !resolved && activeClashes.length > 0
                ? `<div class="clash-list">
                    ${activeClashes
                      .slice(0, 30)
                      .map((c) => {
                        const pt = c.pointMm || c.point_mm;
                        const loc =
                          c.location ||
                          c.storeyId ||
                          (Array.isArray(pt) && pt.length >= 3 ? `Z=${(Number(pt[2]) / 1000).toFixed(2)}m` : 'BIM 3D');
                        const title =
                          c.title ||
                          (c.a_name || c.b_name ? `Va chạm 3D ${c.a_name || ''} ↔ ${c.b_name || ''}` : 'Xung đột MEP – Kết cấu');
                        const fix = c.fix || 'Điều chỉnh cao độ tuyến ống hoặc bổ sung ống lồng xuyên dầm/sàn.';
                        return `
                      <div class="clash-item">
                        <span class="clash-loc">${escapeHtml(loc)}</span>
                        <div><strong>${escapeHtml(title)}</strong> — ${escapeHtml(fix)}</div>
                      </div>
                    `;
                      })
                      .join('')}
                  </div>`
                : ''
            }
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

/**
 * STAGE 10 — Hồ sơ thi công hoàn chỉnh
 */
export function renderStage10(state, budget) {
  const isCf = Boolean(state.cadfabric?.active);
  const approvals = state.cadfabric?.bundle?.project?.approvals || null;
  const isVerified =
    state.docs.reviewStatus === 'verified' || Boolean(approvals?.is_construction_released);
  const activeCat = state.docs?.categoryFilter || 'all';
  const allDeliverables =
    isCf && state.cadfabric?.bundle?.assets?.deliverables?.length
      ? state.cadfabric.bundle.assets.deliverables
      : STAGE10_DELIVERABLES;
  const deliverables =
    activeCat === 'all'
      ? allDeliverables
      : allDeliverables.filter((d) => !d.docCategory || d.docCategory === activeCat || d.docCategory === 'all');

  return `
    <div class="stage-10-layout">
      <div class="docs-status-banner ${isVerified ? 'is-verified' : ''}">
        <div class="docs-status-left">
          ${ICONS.shield}
          <div>
            <div class="docs-status-title">
              Trạng thái kỹ thuật:
              <strong>${isVerified ? 'Đã xác nhận kỹ sư' : 'Đang kiểm tra chuyên môn'}</strong>
            </div>
            <p class="docs-status-sub">
              Hồ sơ đồng bộ đầy đủ giữa bản vẽ 2D, mô hình BIM 3D, kết cấu, MEP và dự toán (${fmtVndBillion(budget.midM)}).
            </p>
          </div>
        </div>
        <button type="button" class="mini-ghost-btn" data-s10-toggle-review>
          ${isVerified ? 'Chuyển về đang rà soát' : 'Xác nhận đã kiểm tra chuyên môn'}
        </button>
      </div>

      ${
        isCf
          ? `<div class="param-section" style="padding:12px 14px;border-radius:12px;border:1px solid rgba(255,255,255,0.1);background:rgba(255,255,255,0.03);margin-bottom:12px;">
              <div class="param-label" style="margin-bottom:8px;">Ký duyệt phát hành hồ sơ chuyên môn (ISO 19650 · approvals.json)</div>
              <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
                <select class="mini-ghost-btn" data-cf-approval-role aria-label="Bộ môn ký duyệt" style="padding:6px 10px;">
                  <option value="architect">KTS Chủ trì</option>
                  <option value="structural">Kỹ sư Kết cấu</option>
                  <option value="mep">Kỹ sư MEP</option>
                </select>
                <input type="text" class="mini-ghost-btn" data-cf-approval-name placeholder="Họ tên kỹ sư / KTS..." style="min-width:190px;padding:6px 10px;text-align:left;" />
                <input type="text" class="mini-ghost-btn" data-cf-approval-license placeholder="Số chứng chỉ hành nghề" style="min-width:160px;padding:6px 10px;text-align:left;" />
                <button type="button" class="btn-champagne-sm" data-cf-submit-approval>Ký phát hành</button>
              </div>
            </div>`
          : ''
      }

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
          return `
            <article class="doc-package-card ${isZip ? 'is-zip-card' : ''}">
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
                  ${doc.formats.map((f) => `<span class="doc-fmt-tag">${f}</span>`).join('')}
                </div>
                <div class="doc-pkg-actions">
                  <button type="button" class="mini-ghost-btn" data-s10-preview="${doc.id}">
                    ${ICONS.eye} <span>Xem trước</span>
                  </button>
                  <button type="button" class="${isZip ? 'btn-champagne-sm' : 'mini-ghost-btn'}" data-s10-download="${doc.id}">
                    ${ICONS.download} <span>${isZip ? 'Tải toàn bộ' : 'Tải xuống'}</span>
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
