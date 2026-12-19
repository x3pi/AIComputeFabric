/**
 * Modular 3-Track Workflow Rail, Context Header & Live LLM Concept Material Board.
 *
 * Designed to eliminate competing chrome & dead-end interactions:
 *   - Track 01: Ý tưởng · Ngoại thất → Nội thất (LLM material/style customization + reference images -> optional direct 3D)
 *   - Track 02: Bản vẽ 2D & Mặt cắt kỹ thuật (Independent DXF/DWG/Image upload or LLM 2D drafting -> direct 3D + full docs)
 *   - Track 03: Xuất 3D & Hồ sơ thiết kế (OpenBIM 3D, IFC4, Structural, MEP, BOQ, A3 Drawings, ZIP)
 */

function escapeHtml(text) {
  return String(text ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

export function resolveActiveWorkflowTrack(state) {
  const track = state?.workflowTrack || {};
  const stage = Number(state?.currentStage || 1);
  if (stage === 4) return 'drawing_2d';
  if (stage === 1 || (stage === 2 && state?.exterior?.phase !== '3d')) {
    return track.activeTrack === 'drawing_2d' && state?.feasibilityGate?.consultationActive ? 'drawing_2d' : 'concept';
  }
  if (stage === 6 && !state?.cadfabric?.active && state?.exterior?.phase !== '3d') {
    return 'concept';
  }
  return 'build_3d_docs';
}

/**
 * Hides the 10-stage engineering bottom stepper while user is in early Concept or 2D intake
 * (before any 3D/OpenBIM project exists) so there are NEVER two competing steppers on screen.
 */
export function shouldShowDetailedStageBar(state) {
  if (!state) return false;
  const activeTrack = resolveActiveWorkflowTrack(state);
  const has3DOrOpenBim = Boolean(
    state.cadfabric?.active ||
      state.exterior?.phase === '3d' ||
      (Array.isArray(state.completedStages) && state.completedStages.includes(2))
  );
  return activeTrack === 'build_3d_docs' || has3DOrOpenBim;
}

/**
 * Hides dead-end view tabs (2D / 3D / Tài liệu) on Stage 01 Concept Consultation
 * where 2D/3D/Docs do not exist yet.
 */
export function shouldShowTopViewTabs(state) {
  if (!state) return false;
  const stage = Number(state.currentStage || 1);
  if (stage === 1) return false;
  if (stage === 2 && state.exterior?.phase !== '3d') return false;
  return true;
}

/**
 * Unified topbar badge + left chat header subtitle synchronized with the active modular track.
 */
export function getTrackContextHeader(state, stageMeta = null) {
  const activeTrack = resolveActiveWorkflowTrack(state);
  const track = state?.workflowTrack || {};
  const conceptPhase = track.conceptPhase === 'interior' ? 'interior' : 'exterior';
  const code = state?.projectCode || 'ARC';

  if (activeTrack === 'concept') {
    const phaseLabel = conceptPhase === 'interior' ? 'Tư vấn Nội thất' : 'Tư vấn Ngoại thất';
    return {
      badgeNum: 'Chặng 01',
      badgeTitle: phaseLabel,
      badgeTool: 'LLM Tư vấn',
      leftSub: `Dự án #${code} · Chặng 01: ${phaseLabel} (LLM)`,
    };
  }
  if (activeTrack === 'drawing_2d') {
    const srcName = track.drawing2DSource?.fileName;
    return {
      badgeNum: 'Chặng 02',
      badgeTitle: 'Bản vẽ 2D & Mặt cắt A-A',
      badgeTool: srcName ? 'Đã nạp 2D' : 'Độc lập · DXF / LLM',
      leftSub: `Dự án #${code} · Chặng 02: Bản vẽ 2D & Mặt cắt kỹ thuật`,
    };
  }
  const stCode = stageMeta?.code || String(state?.currentStage || 2).padStart(2, '0');
  const stTitle = stageMeta?.title || 'Mô hình 3D & Hồ sơ';
  const stTools = stageMeta?.refTools || 'OpenBIM · 3D';
  return {
    badgeNum: `Chặng 03 · ${stCode}`,
    badgeTitle: stTitle,
    badgeTool: stTools,
    leftSub: `Dự án #${code} · Chặng 03: ${stTitle}`,
  };
}

function buildLiveMaterialChips(state, conceptPhase) {
  const track = state?.workflowTrack || {};
  const board = track.materialBoard || {};
  const fromBoard = conceptPhase === 'interior' ? board.interior : board.exterior;
  if (Array.isArray(fromBoard) && fromBoard.length > 0) {
    return fromBoard.slice(0, 4);
  }
  const req = state?.requirements || {};
  const ext = state?.exterior || {};
  const intr = state?.interior || {};
  if (conceptPhase === 'interior') {
    return [
      { part: 'Phong cách', material: intr.style || intr.toneLabel || `${req.style || 'Hiện đại'} ấm áp`, hex: intr.toneHex || '#D8C0A2' },
      { part: 'Vật liệu', material: intr.primaryMaterial || 'Gỗ sồi · Đá sáng', hex: intr.accentHex || '#C8A67D' },
      { part: 'Ánh sáng', material: intr.lightingLabel || 'Ánh sáng ấm 3000K', hex: '#F5EFE6' },
    ];
  }
  return [
    { part: 'Phong cách', material: ext.style || req.style || 'Hiện đại', hex: ext.paintColorHex || '#F7F5F0' },
    { part: 'Mặt tiền', material: ext.facadeMaterialLabel || ext.facadeMaterial || 'Sơn · Lam gỗ', hex: ext.facadeAccentHex || '#C59A6C' },
    { part: 'Hệ mái', material: ext.roofType || 'Mái bằng hiện đại', hex: ext.roofColorHex || '#475569' },
  ];
}

export const MODULE3_SUBTABS = [
  { id: '3d_bim', stageId: 2, matchStages: [2, 5], code: '3D', label: '3D & BIM', title: 'Mô hình 3D & OpenBIM IFC4' },
  { id: 'budget', stageId: 3, matchStages: [3], code: 'KT', label: 'Khái toán', title: 'Phân tích ngân sách & Auto-fit' },
  { id: 'interior_3d', stageId: 6, matchStages: [6], code: 'NT', label: 'Nội thất 3D', title: 'Bố trí nội thất 3D & ArchViz' },
  { id: 'structure', stageId: 7, matchStages: [7], code: 'KC', label: 'Kết cấu', title: 'Kết cấu BTCT TCVN 5574 & Thép BBS' },
  { id: 'mep', stageId: 8, matchStages: [8], code: 'MEP', label: 'MEP', title: 'Điện · Nước · HVAC & Clash 3D' },
  { id: 'boq', stageId: 9, matchStages: [9], code: 'BOQ', label: 'Dự toán BOQ', title: 'Bóc tách khối lượng & Đơn giá' },
  { id: 'handover', stageId: 10, matchStages: [10], code: 'A3', label: 'Hồ sơ A3 & ZIP', title: 'Bộ hồ sơ thi công A3, DXF, IFC & ZIP' },
];

export const CONCEPT_INTERIOR_ROOMS = [
  { id: 'living', label: 'Phòng khách' },
  { id: 'kitchen', label: 'Bếp & Ăn' },
  { id: 'bedroom', label: 'Phòng ngủ' },
  { id: 'bathroom', label: 'Phòng tắm' },
];

/**
 * Renders the sleek Module 3 Engineering Sub-Tab Bar inside `#stage-progress-bar`,
 * replacing the legacy competing 10-step linear bar so Concept (01) and 2D (04)
 * are NEVER duplicated in two bars at once.
 */
export function renderModule3SubTabBar(state, { isAuthed = true, isOverlayMode = false, icons = {} } = {}) {
  const curStage = Number(state?.currentStage || 2);
  const completed = Array.isArray(state?.completedStages) ? state.completedStages : [];
  const stale = Array.isArray(state?.staleStages) ? state.staleStages : [];
  const hasIndependent2D = Boolean(state?.cadfabric?.active && state?.workflowTrack?.entryTrack === 'drawing_2d');

  return `
    <div class="m3-subtabs-wrap" role="tablist" aria-label="Các phân hệ kỹ thuật trong Chặng 03">
      <span class="m3-subtabs-kicker">Chặng 03 · Hồ sơ &amp; 3D</span>
      <div class="m3-subtabs-row">
        ${MODULE3_SUBTABS.map((tab) => {
          const isActive = tab.matchStages.includes(curStage) && !isOverlayMode;
          const isDone = tab.matchStages.some((sid) => completed.includes(sid));
          const isStale = tab.matchStages.some((sid) => stale.includes(sid));
          const isLocked = !isAuthed && !hasIndependent2D && tab.stageId >= 3 && tab.stageId !== 6;
          return `
            <button
              type="button"
              role="tab"
              aria-selected="${isActive}"
              class="m3-subtab-btn ${isActive ? 'is-active' : ''} ${isDone && !isLocked ? 'is-done' : ''} ${isStale ? 'is-stale' : ''} ${isLocked ? 'is-locked' : ''}"
              data-go-stage="${tab.stageId}"
              title="${escapeHtml(tab.title)}${isLocked ? ' · Đăng nhập để mở khóa' : ''}"
            >
              <span class="m3-subtab-code">${isDone && !isActive && !isLocked && icons.check ? icons.check : tab.code}</span>
              <span class="m3-subtab-label">${escapeHtml(tab.label)}</span>
              ${isLocked && icons.lock ? `<span class="m3-subtab-lock" aria-hidden="true">${icons.lock}</span>` : ''}
            </button>
          `;
        }).join('')}
      </div>
    </div>
  `;
}

export function renderFlowTrackBar(state) {
  if (!state) return '';
  const track = state.workflowTrack || {};
  const activeTrack = resolveActiveWorkflowTrack(state);
  const conceptPhase = track.conceptPhase === 'interior' ? 'interior' : 'exterior';
  const activeRoomId = track.conceptRoomId || 'living';
  const drawing2DTab = track.drawing2DViewTab === 'section' ? 'section' : 'floorplan';
  const has3D = Boolean(state.cadfabric?.active || state.exterior?.phase === '3d' || state.completedStages?.includes(2));
  const has2DSource = Boolean(track.drawing2DSource?.fileName || state.feasibilityGate?.spatialContract || state.completedStages?.includes(4));
  const activeBoardItems = buildLiveMaterialChips(state, conceptPhase);
  const sectionUrl = track.section2dDataUrl || state.feasibilityGate?.section2dDataUrl || null;

  const conceptStripHtml =
    activeTrack === 'concept'
      ? `
        <div class="ws-track-subbar ws-concept-board-strip">
          <div class="ws-concept-phase-tabs" role="tablist" aria-label="Phân khu tư vấn LLM">
            <button
              type="button"
              class="ws-phase-pill ${conceptPhase === 'exterior' ? 'is-active' : ''}"
              data-chat-action="track-switch-exterior"
            >Ngoại thất</button>
            <button
              type="button"
              class="ws-phase-pill ${conceptPhase === 'interior' ? 'is-active' : ''}"
              data-chat-action="track-switch-interior"
            >Nội thất</button>
          </div>
          ${
            conceptPhase === 'interior'
              ? `
                <div class="ws-concept-room-tabs" role="tablist" aria-label="Chọn phòng nội thất">
                  ${CONCEPT_INTERIOR_ROOMS.map(
                    (rm) => `
                      <button
                        type="button"
                        class="ws-room-pill ${activeRoomId === rm.id ? 'is-active' : ''}"
                        data-chat-action="track-select-room"
                        data-value="${rm.id}"
                      >${escapeHtml(rm.label)}</button>
                    `
                  ).join('')}
                </div>
              `
              : ''
          }
          <div class="ws-mat-chips">
            ${activeBoardItems
              .map(
                (item) => `
                  <span class="ws-mat-chip" title="${escapeHtml(item.part)}: ${escapeHtml(item.material)}">
                    <span class="ws-mat-dot" style="background:${escapeHtml(item.hex || '#D8CAB6')}"></span>
                    <strong>${escapeHtml(item.part)}:</strong>
                    <span>${escapeHtml(item.material)}</span>
                  </span>
                `
              )
              .join('')}
          </div>
          <div class="ws-track-2d-actions">
            <button type="button" class="ws-track-mini-btn" data-chat-action="track-upload-ref-image" title="Tải ảnh ý tưởng ngoại thất / nội thất">
              📷 Thêm ảnh mẫu
            </button>
            <button type="button" class="ws-track-mini-cta" data-chat-action="track-build-3d-direct">
              Dựng 3D ngay →
            </button>
          </div>
        </div>
      `
      : '';

  const drawing2DStripHtml =
    activeTrack === 'drawing_2d'
      ? `
        <div class="ws-track-subbar ws-track-2d-bar">
          <div class="ws-concept-phase-tabs" role="tablist" aria-label="Chế độ xem bản vẽ 2D">
            <button
              type="button"
              class="ws-phase-pill ${drawing2DTab === 'floorplan' ? 'is-active' : ''}"
              data-chat-action="track-2d-subtab"
              data-value="floorplan"
            >Mặt bằng 2D</button>
            <button
              type="button"
              class="ws-phase-pill ${drawing2DTab === 'section' ? 'is-active' : ''}"
              data-chat-action="track-2d-subtab"
              data-value="section"
            >Mặt cắt A-A</button>
          </div>
          <div class="ws-track-2d-info">
            <span class="ws-track-badge-indep">Độc lập · Không cần ảnh ý tưởng</span>
            <span>${
              track.drawing2DSource?.fileName
                ? `Đã nạp: <strong>${escapeHtml(track.drawing2DSource.fileName)}</strong> (${track.drawing2DSource.summary?.roomCount || 0} phòng)`
                : 'Nạp bản vẽ DXF / DWG / PDF / Ảnh 2D hoặc phác thảo 2D + Mặt cắt kỹ thuật A-A cùng LLM'
            }</span>
          </div>
          <div class="ws-track-2d-actions">
            <button type="button" class="ws-track-mini-btn" data-chat-action="track-upload-2d">
              📐 Nạp file 2D (DXF / PDF / Ảnh)
            </button>
            <button type="button" class="ws-track-mini-btn" data-chat-action="track-consult-2d-section">
              ✂️ Tạo 2D &amp; Mặt cắt A-A
            </button>
            ${
              sectionUrl
                ? `<button type="button" class="ws-track-mini-btn" data-chat-action="track-toggle-section-preview">🔍 Phóng to Mặt cắt A-A</button>`
                : ''
            }
            <button type="button" class="ws-track-mini-cta" data-chat-action="track-export-full-docs">
              Xuất 3D &amp; Đủ hồ sơ →
            </button>
          </div>
        </div>
      `
      : '';

  return `
    <div class="ws-flow-tracks-inner">
      <div class="ws-track-pills-row" role="navigation" aria-label="3 chặng thiết kế độc lập">
        <button
          type="button"
          class="ws-track-pill ${activeTrack === 'concept' ? 'is-active' : ''} ${track.exteriorReady || track.interiorReady ? 'is-done' : ''}"
          data-chat-action="track-open-concept"
        >
          <span class="ws-track-step">01</span>
          <span class="ws-track-copy">
            <strong>Ý tưởng · Ngoại thất &amp; Nội thất</strong>
            <span>Ảnh mẫu · Đổi chất liệu/kiểu dáng bằng LLM</span>
          </span>
        </button>

        <span class="ws-track-connector" aria-hidden="true">→</span>

        <button
          type="button"
          class="ws-track-pill ${activeTrack === 'drawing_2d' ? 'is-active' : ''} ${has2DSource ? 'is-done' : ''}"
          data-chat-action="track-open-2d"
        >
          <span class="ws-track-step">02</span>
          <span class="ws-track-copy">
            <strong>Bản vẽ 2D &amp; Mặt cắt kỹ thuật</strong>
            <span>Nạp DXF / Ảnh 2D độc lập → Dựng 3D</span>
          </span>
        </button>

        <span class="ws-track-connector" aria-hidden="true">→</span>

        <button
          type="button"
          class="ws-track-pill ${activeTrack === 'build_3d_docs' ? 'is-active' : ''} ${has3D ? 'is-done' : ''}"
          data-chat-action="track-build-3d-direct"
        >
          <span class="ws-track-step">03</span>
          <span class="ws-track-copy">
            <strong>Xuất 3D &amp; Hồ sơ thiết kế</strong>
            <span>3D · IFC4 · Kết cấu · MEP · BOQ · Bản vẽ A3</span>
          </span>
          <span class="ws-track-tag is-gold">${has3D ? 'Sẵn sàng' : 'Xuất ngay'}</span>
        </button>
      </div>
      ${conceptStripHtml}
      ${drawing2DStripHtml}
    </div>
  `;
}
