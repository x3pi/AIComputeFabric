import { BUILD_SEQUENCE_STEPS, HOLOGRAPHIC_MODELS, WORKFLOW_STAGES } from '../../data/stagesData.js';
import { ICONS } from '../icons.js';

function escapeHtml(text) {
  return String(text ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

const SIDEBAR_TOOLS = ['SELECT', 'WALL', 'GRID', 'BIM', 'LIGHT', 'CALC'];

const AI_DRAW_PHASE_LABELS = [
  'Khởi tạo hệ lưới tọa độ kiến trúc 3D...',
  'Bút vẽ AI đang phác họa đường nét kiến trúc...',
  'Định hình khối nhà 3D & ánh sáng bề mặt...',
  'Quét hoàn thiện chi tiết phối cảnh ngoại thất...',
];

/**
 * Renders Trạng thái 1 — "AI đang thiết kế" inside the right design workspace.
 * For Stage 02 (2D exterior generation), renders the upgraded 3D-Game × Google Stitch
 * AI Drawing Canvas centerpiece with minimal HUD chrome and zero extra boxes blocking the house.
 */
export function renderDesigningOverlay(state) {
  const stageMeta = WORKFLOW_STAGES[state.currentStage - 1] || WORKFLOW_STAGES[0];
  const progress = state.designProgress || 0;
  const speed = state.designSpeed || 1;

  if (state.studio?.awaitingAiSynthesis) {
    const pct = Math.max(6, Math.min(99, Number(state.studio?.aiSynthesisPercent) || Math.max(10, progress)));
    const elapsedMs = Number(state.studio?.sovereignProgress?.elapsedMs || 0);
    const elapsedSec = Math.floor(elapsedMs / 1000);
    const elapsedTag =
      elapsedMs > 0
        ? elapsedSec >= 60
          ? ` · Đã chạy ${Math.floor(elapsedSec / 60)}p ${elapsedSec % 60}s`
          : ` · Đã chạy ${elapsedSec}s`
        : '';
    const statusMsg =
      state.studio?.aiSynthesisMessage ||
      'Đang đồng bộ yêu cầu với AI Kiến trúc sư & hệ thống OpenBIM...';
    const req = state.requirements || {};
    return `
      <div class="ai-design-env" role="status" aria-live="polite" data-server-synthesis-wait>
        <div class="ai-env-topbar">
          <div class="ai-env-brand">
            <span class="ai-env-dot" aria-hidden="true"></span>
            <span class="ai-env-name">Máy chủ AI Architect</span>
            <span class="ai-env-ref">GĐ ${escapeHtml(stageMeta.code)}/10 · ${escapeHtml(stageMeta.title)}${escapeHtml(elapsedTag)}</span>
          </div>
        </div>

        <div class="ai-env-viewport" style="align-items:center;padding:24px;">
          <div class="ai-env-grid" aria-hidden="true"></div>
          <div style="position:relative;z-index:2;max-width:520px;width:100%;padding:22px 24px;border-radius:16px;border:1px solid rgba(244,217,174,0.38);background:rgba(36,43,51,0.82);backdrop-filter:blur(10px);box-shadow:0 16px 36px rgba(0,0,0,0.28);text-align:center;">
            <div style="display:inline-flex;align-items:center;gap:8px;padding:4px 12px;border-radius:999px;background:rgba(244,217,174,0.14);border:1px solid rgba(244,217,174,0.35);color:#f4d9ae;font-size:11.5px;font-weight:600;margin-bottom:12px;">
              ${ICONS.scan}
              <span>Đang xử lý dữ liệu thật trên máy chủ</span>
            </div>
            <h3 style="margin:0 0 8px;font-size:16px;font-weight:700;color:#f7f5f0;">
              Đang khởi tạo &amp; biên dịch dữ liệu thật trên máy chủ
            </h3>
            <p style="margin:0 0 14px;font-size:13px;line-height:1.5;color:rgba(247,245,240,0.84);" data-server-synthesis-message>
              ${escapeHtml(statusMsg)}
            </p>
            <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:6px;margin-bottom:12px;">
              <span style="padding:3px 10px;border-radius:999px;background:rgba(247,245,240,0.08);border:1px solid rgba(244,217,174,0.25);font-size:11.5px;color:#f4d9ae;">
                Lô đất: ${escapeHtml(req.landWidth)} × ${escapeHtml(req.landLength)}m
              </span>
              <span style="padding:3px 10px;border-radius:999px;background:rgba(247,245,240,0.08);border:1px solid rgba(244,217,174,0.25);font-size:11.5px;color:#f4d9ae;">
                ${escapeHtml(req.floors)} tầng · ${escapeHtml(req.bedrooms)} PN
              </span>
              <span style="padding:3px 10px;border-radius:999px;background:rgba(247,245,240,0.08);border:1px solid rgba(244,217,174,0.25);font-size:11.5px;color:#f4d9ae;">
                ${escapeHtml(req.style)}
              </span>
            </div>
            <p style="margin:0 0 14px;font-size:12px;color:rgba(247,245,240,0.62);">
              Sau khi máy chủ hoàn tất hồ sơ thiết kế, trình diễn con trỏ CAD sẽ tự động chạy lại từ đúng dữ liệu thật này.
            </p>
            <button type="button" class="mini-ghost-btn" data-abort-3d-build>
              Hủy chờ &amp; quay lại
            </button>
          </div>
        </div>

        <div class="ai-env-footer">
          <div class="ai-env-status-row">
            <div class="ai-env-status-text">
              ${ICONS.sparkles}
              <span>${escapeHtml(statusMsg)}</span>
            </div>
            <strong class="ai-env-percent">${Math.round(pct)}%</strong>
          </div>
          <div class="ai-env-progress-track">
            <div class="ai-env-progress-fill" style="width: ${Math.round(pct)}%"></div>
          </div>
        </div>
      </div>
    `;
  }

  const isStage2Drawing = state.currentStage === 2 && state.exterior?.phase === '2d';

  if (isStage2Drawing) {
    const phaseIdx =
      progress < 18 ? 0 : progress < 64 ? 1 : progress < 84 ? 2 : 3;
    const phaseText =
      progress >= 92 && progress < 100
        ? 'Đang hoàn tất đồng bộ kết quả thiết kế...'
        : AI_DRAW_PHASE_LABELS[phaseIdx];

    return `
      <div class="ai-design-env ai-design-env-draw" role="status" aria-live="polite">
        <div class="ai-env-topbar ai-draw-topbar">
          <div class="ai-env-brand">
            <span class="ai-env-dot" aria-hidden="true"></span>
            <span class="ai-env-name">AI Đang Vẽ Ngoại Thất</span>
            <span class="ai-env-ref">${state.requirements.landWidth} × ${state.requirements.landLength}m · ${state.requirements.floors} tầng · ${state.requirements.style}</span>
          </div>

          <div class="ai-env-controls">
            <button
              type="button"
              class="env-ctrl-btn ${speed === 1 ? 'is-active' : ''}"
              data-runner-speed="1"
            >
              ${ICONS.play}
              <span>1×</span>
            </button>
            <button
              type="button"
              class="env-ctrl-btn ${speed === 3 ? 'is-active' : ''}"
              data-runner-speed="3"
            >
              ${ICONS.fastForward}
              <span>3×</span>
            </button>
            <button
              type="button"
              class="env-ctrl-btn env-ctrl-skip"
              data-runner-skip
            >
              ${ICONS.skip}
              <span>Bỏ qua</span>
            </button>
          </div>
        </div>

        <div class="ai-draw-stage">
          <canvas class="ai-draw-canvas" data-ai-draw-canvas></canvas>
        </div>

        <div class="ai-env-footer ai-draw-footer">
          <div class="ai-env-status-row">
            <div class="ai-env-status-text">
              ${ICONS.sparkles}
              <span data-ai-draw-status>${phaseText}</span>
            </div>
            <strong class="ai-env-percent" data-ai-draw-pct>${progress}%</strong>
          </div>
          <div class="ai-env-progress-track">
            <div class="ai-env-progress-fill" data-ai-draw-bar style="width: ${progress}%"></div>
          </div>
        </div>
      </div>
    `;
  }

  const stepIndex = Math.min(
    (stageMeta.aiSteps?.length || 1) - 1,
    state.designStepIndex || Math.floor((progress / 100) * (stageMeta.aiSteps?.length || 1))
  );
  const activeToolIdx = Math.floor((progress / 100) * SIDEBAR_TOOLS.length) % SIDEBAR_TOOLS.length;
  const holo =
    HOLOGRAPHIC_MODELS.find((m) => m.id === state.requirements?.holoModelId) ||
    HOLOGRAPHIC_MODELS[0];
  const scanTop = (progress * 1.6) % 100;

  return `
    <div class="ai-design-env" role="status" aria-live="polite">
      <div class="ai-env-topbar">
        <div class="ai-env-brand">
          <span class="ai-env-dot" aria-hidden="true"></span>
          <span class="ai-env-name">${stageMeta.aiEnvLabel}</span>
          <span class="ai-env-ref">${stageMeta.refTools}</span>
        </div>

        <div class="ai-env-controls">
          <button
            type="button"
            class="env-ctrl-btn ${speed === 1 ? 'is-active' : ''}"
            data-runner-speed="1"
          >
            ${ICONS.play}
            <span>Bình thường (1×)</span>
          </button>
          <button
            type="button"
            class="env-ctrl-btn ${speed === 3 ? 'is-active' : ''}"
            data-runner-speed="3"
          >
            ${ICONS.fastForward}
            <span>Tua nhanh (3×)</span>
          </button>
          <button
            type="button"
            class="env-ctrl-btn env-ctrl-skip"
            data-runner-skip
          >
            ${ICONS.skip}
            <span>Bỏ qua</span>
          </button>
        </div>
      </div>

      <div class="ai-env-body">
        <div class="ai-env-sidebar" aria-hidden="true">
          ${SIDEBAR_TOOLS.map(
            (label, idx) =>
              `<div class="env-tool-chip ${idx === activeToolIdx ? 'is-active' : ''}">${label}</div>`
          ).join('')}
        </div>

        <div class="ai-env-viewport">
          <div class="ai-env-grid" aria-hidden="true"></div>
          <div class="ai-env-scanline" style="top:${scanTop}%" aria-hidden="true"></div>

          <div class="ai-env-visual">
            <div class="ai-env-pedestal-ring" aria-hidden="true"></div>
            <img
              src="${holo.src}"
              alt="${holo.label}"
              class="ai-env-holo-img"
              data-autofit-model
              style="opacity:${0.62 + (progress / 100) * 0.38};transform:scale(${0.95 + (progress / 100) * 0.05})"
            />
          </div>

          <div class="ai-env-coords">
            <span>Lô đất: ${state.requirements.landWidth} × ${state.requirements.landLength}m</span>
            <span>${state.requirements.floors} tầng · ${state.requirements.bedrooms} PN</span>
            <span>${state.requirements.style}</span>
          </div>

          <span class="ai-env-telemetry-note">GĐ ${stageMeta.code}/10 · ${stageMeta.title}</span>
        </div>
      </div>

      <div class="ai-env-footer">
        <div class="ai-env-status-row">
          <div class="ai-env-status-text">
            ${ICONS.sparkles}
            <span>${stageMeta.aiStatusTitle}</span>
          </div>
          <strong class="ai-env-percent">${progress}%</strong>
        </div>

        <div class="ai-env-progress-track">
          <div class="ai-env-progress-fill" style="width: ${progress}%"></div>
        </div>

        <div class="ai-env-steps">
          ${(stageMeta.aiSteps || [])
            .map((step, idx) => {
              const isDone = idx < stepIndex || progress >= 100;
              const isActive = idx === stepIndex && progress < 100;
              return `
                <div class="ai-env-step ${isDone ? 'is-done' : ''} ${isActive ? 'is-active' : ''}">
                  <span class="ai-env-step-dot">${isDone ? ICONS.check : idx + 1}</span>
                  <span>${step}</span>
                </div>
              `;
            })
            .join('')}
        </div>
      </div>
    </div>
  `;
}

const SOVEREIGN_BUILD_STEPS = [
  'Định vị móng, cốt nền & sân lát lối vào',
  'Dựng khung kết cấu cột, dầm, cầu thang & trục kỹ thuật',
  'Xây tường bao, sàn các tầng & khối kiến trúc',
  'Lắp đặt hệ mái nghiêng, ô văng & trần nan gỗ',
  'Lắp khung cửa, kính mặt dựng, lam gỗ & lan can',
  'Bố trí nội thất, thiết bị vệ sinh & đèn trang trí',
  'Hoàn thiện cây xanh, tiểu cảnh & bàn giao 3D tương tác',
];

function computeBuildHudMeta(state) {
  const stageMeta = WORKFLOW_STAGES[state.currentStage - 1] || WORKFLOW_STAGES[1];
  const isStageDesigning = state.stageMode === 'designing';
  const awaitingAi = Boolean(state.studio?.awaitingAiSynthesis);
  const isSovereignGlb = Boolean(
    state.cadfabric?.bundle?.assets?.gauntlet?.sovereignGlbUrl ||
      String(state.cadfabric?.bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')
  );
  const stepsList = isSovereignGlb ? SOVEREIGN_BUILD_STEPS : BUILD_SEQUENCE_STEPS;
  const totalSteps = stepsList.length;
  const pct = awaitingAi
    ? Math.max(6, Math.min(99, Number(state.studio?.aiSynthesisPercent) || 12))
    : isStageDesigning
    ? Math.max(state.designProgress || 0, state.studio?.buildPercent || 0)
    : state.studio?.buildPercent || 0;
  const pctRounded = Math.min(100, Math.max(0, Math.round(pct)));
  const stepIdx = Math.min(totalSteps - 1, Math.max(0, Math.floor((pct / 100) * totalSteps)));
  const speed = state.designSpeed || 1;
  const currentStepText = awaitingAi
    ? state.studio?.aiSynthesisMessage || 'Đang phân tích đề bài & dựng hình học 3D OpenBIM...'
    : stepsList[stepIdx] || stageMeta.aiStatusTitle;
  const badgeTitle = awaitingAi
    ? 'AI Kiến trúc sư & Blender 4.2'
    : isSovereignGlb
    ? 'Sovereign 3D Studio'
    : stageMeta.aiEnvLabel;
  const badgeTools = awaitingAi
    ? 'Đang dựng mô hình 3D từ máy chủ'
    : isSovereignGlb
    ? 'Blender OpenBIM · PBR'
    : stageMeta.refTools;
  const pillText = awaitingAi
    ? 'AI BUILD'
    : `Bước ${String(stepIdx + 1).padStart(2, '0')}/${String(totalSteps).padStart(2, '0')}`;
  const modeKey = `${awaitingAi ? 'wait' : 'live'}-${isSovereignGlb ? 'sov' : 'std'}`;
  return {
    awaitingAi,
    isSovereignGlb,
    modeKey,
    badgeTitle,
    badgeTools,
    speed,
    pillText,
    currentStepText,
    pctRounded,
  };
}

/**
 * Renders the sleek non-blocking Live 3D Build & Scan HUD
 * floating cleanly at the top & bottom of the live Three.js WebGL canvas.
 */
export function renderBuildHudOverlay(state) {
  const meta = computeBuildHudMeta(state);

  return `
    <div class="ai-build-hud-overlay" role="status" aria-live="polite" data-build-hud-mode="${meta.modeKey}">
      <div class="ai-build-hud-top">
        <div class="ai-build-hud-badge">
          ${ICONS.scan}
          <strong>${meta.badgeTitle}</strong>
          <span class="ai-build-hud-sep">·</span>
          <span>${meta.badgeTools}</span>
        </div>

        ${
          meta.awaitingAi
            ? ''
            : `<div class="ai-build-hud-controls">
          <button
            type="button"
            class="env-ctrl-btn ${meta.speed === 1 ? 'is-active' : ''}"
            data-runner-speed="1"
          >
            ${ICONS.play}
            <span>1×</span>
          </button>
          <button
            type="button"
            class="env-ctrl-btn ${meta.speed === 3 ? 'is-active' : ''}"
            data-runner-speed="3"
          >
            ${ICONS.fastForward}
            <span>3×</span>
          </button>
          <button
            type="button"
            class="env-ctrl-btn env-ctrl-skip"
            data-runner-skip
          >
            ${ICONS.skip}
            <span>Bỏ qua</span>
          </button>
        </div>`
        }
      </div>

      <div class="ai-build-hud-bottom">
        <div class="ai-build-hud-meta">
          <div class="ai-build-hud-step-label">
            <span class="ai-build-step-pill" data-build-hud-pill>${meta.pillText}</span>
            <span data-build-hud-step>${meta.currentStepText}</span>
          </div>
          <strong class="ai-build-hud-pct" data-build-hud-pct>${meta.pctRounded}%</strong>
        </div>
        <div class="ai-env-progress-track">
          <div class="ai-env-progress-fill" data-build-hud-fill style="width: ${meta.pctRounded}%"></div>
        </div>
      </div>
    </div>
  `;
}

/**
 * Patches progress/step text and active speed button in-place so interactive buttons
 * (1x / 3x / Bỏ qua) stay attached to the DOM without uid detachment across animation ticks.
 */
export function syncBuildHudOverlay(containerEl, state) {
  if (!containerEl) return;
  const meta = computeBuildHudMeta(state);
  const existing = containerEl.querySelector('.ai-build-hud-overlay');
  if (!existing || existing.dataset.buildHudMode !== meta.modeKey) {
    containerEl.innerHTML = renderBuildHudOverlay(state);
    return;
  }
  const pillEl = existing.querySelector('[data-build-hud-pill]');
  if (pillEl && pillEl.textContent !== meta.pillText) pillEl.textContent = meta.pillText;
  const stepEl = existing.querySelector('[data-build-hud-step]');
  if (stepEl && stepEl.textContent !== meta.currentStepText) stepEl.textContent = meta.currentStepText;
  const pctEl = existing.querySelector('[data-build-hud-pct]');
  const pctLabel = `${meta.pctRounded}%`;
  if (pctEl && pctEl.textContent !== pctLabel) pctEl.textContent = pctLabel;
  const fillEl = existing.querySelector('[data-build-hud-fill]');
  if (fillEl) fillEl.style.width = `${meta.pctRounded}%`;
  existing.querySelectorAll('[data-runner-speed]').forEach((btn) => {
    btn.classList.toggle('is-active', Number(btn.dataset.runnerSpeed) === meta.speed);
  });
}

