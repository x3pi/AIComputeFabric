import { aiStageRunner } from '../animation/aiStageRunner.js';
import { WORKFLOW_STAGES } from '../data/stagesData.js';
import { architectStore } from '../state/store.js';
import { cadfabricService } from './cadfabricService.js';

const TOUR_STAGES = [2, 4, 6, 7, 8, 9, 10];

function escapeHtml(text) {
  return String(text ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

class CadFabricPresenter {
  constructor() {
    this.projects = [];
    this.autoTourActive = false;
    this.paused = false;
    this.speed = 1;
    this.dwellTimer = null;
    this.stage4TriggerTimer = null;
    this.showcaseController = null;
    this.els = null;
    this.dockEl = null;
    this._boundListeners = false;
  }

  attachShell(els, showcaseController) {
    this.els = els;
    this.showcaseController = showcaseController;
    this._ensureListeners();
  }

  _ensureListeners() {
    if (this._boundListeners) return;
    this._boundListeners = true;

    window.addEventListener('cadfabric:stage-complete', (event) => {
      const stageId = Number(event.detail?.stageId);
      this._handleStageFinished(stageId);
    });

    window.addEventListener('stage4:floor-draw-complete', () => {
      this._handleStageFinished(4);
    });
  }

  async ensureProjectsCatalog() {
    if (this.projects.length > 0) return this.projects;
    try {
      const res = await cadfabricService.listProjects();
      if (res?.ok && Array.isArray(res.projects)) {
        this.projects = res.projects;
      }
    } catch {
      this.projects = [];
    }
    return this.projects;
  }

  async loadProject(
    projectId = 'nha-hang-banh-cuon-cao-bang-new',
    { autoplay = false, startStage = 2, rev = null } = {}
  ) {
    this.stopTour();

    architectStore.showToast('Đang kết nối máy chủ AI Architect & nạp hồ sơ BIM...');

    const sessionRes = await cadfabricService.initPresenterSession(projectId);
    if (sessionRes?.ok && sessionRes.user) {
      architectStore.syncAccountFromBackend(sessionRes.user);
    }

    const [bundle] = await Promise.all([
      cadfabricService.fetchBundle(projectId, rev),
      this.ensureProjectsCatalog(),
    ]);

    // Stop homepage carousel & enter workspace shell BEFORE mutating viewMode
    // so CSS `.is-workspace` and `chatController.syncChatZoneMount()` stay 100% synced.
    this.showcaseController?.stopAutoTimer?.();
    this.showcaseController?.cancelActiveAnimations?.();
    const appEl = this.els?.app || document.getElementById('spatial-app');
    if (appEl && !appEl.classList.contains('is-workspace')) {
      appEl.classList.add('is-workspace');
    }

    architectStore.applyCadFabricBundle(bundle);
    this._renderDock();
    window.requestAnimationFrame(() => {
      window.dispatchEvent(new Event('resize'));
    });

    if (autoplay) {
      await this.startAutoTour(startStage);
    } else {
      await this.runStagePresentation(startStage);
    }
    return bundle;
  }

  async runStagePresentation(stageId) {
    const id = Number(stageId) || 2;
    this._clearTimers();

    if (id === 4) {
      await aiStageRunner.goToStage(4);
      this.stage4TriggerTimer = window.setTimeout(() => {
        window.dispatchEvent(
          new CustomEvent('stage4:replay-floor', {
            detail: { floorNumber: 1, speed: this.speed },
          })
        );
      }, 120);
      this._renderDock();
      return;
    }

    await aiStageRunner.goToStage(id, { forceRun: true });
    aiStageRunner.setSpeed(this.speed);
    this._renderDock();
  }

  async startAutoTour(startStage = 2) {
    this._clearTimers();
    const validStart = TOUR_STAGES.includes(Number(startStage)) ? Number(startStage) : TOUR_STAGES[0];
    this.autoTourActive = true;
    this.paused = false;
    this._renderDock();
    await this.runStagePresentation(validStart);
  }

  toggleAutoTour() {
    if (!architectStore.getState().cadfabric?.active) return;
    if (!this.autoTourActive) {
      const cur = architectStore.getState().currentStage;
      const start = TOUR_STAGES.includes(cur) ? cur : TOUR_STAGES[0];
      this.startAutoTour(start);
      return;
    }
    this.paused = !this.paused;
    if (!this.paused && !this.dwellTimer && architectStore.getState().stageMode === 'editing') {
      this._scheduleAdvanceFrom(architectStore.getState().currentStage);
    } else if (this.paused) {
      this._clearTimers();
    }
    this._renderDock();
  }

  stopTour() {
    this.autoTourActive = false;
    this.paused = false;
    this._clearTimers();
    this._renderDock();
  }

  _clearTimers() {
    if (this.dwellTimer) {
      window.clearTimeout(this.dwellTimer);
      this.dwellTimer = null;
    }
    if (this.stage4TriggerTimer) {
      window.clearTimeout(this.stage4TriggerTimer);
      this.stage4TriggerTimer = null;
    }
  }

  _handleStageFinished(stageId) {
    const state = architectStore.getState();
    if (!state.cadfabric?.active) return;
    if (!this.autoTourActive || this.paused) {
      this._renderDock();
      return;
    }
    if (state.currentStage !== stageId) return;
    this._scheduleAdvanceFrom(stageId);
  }

  _scheduleAdvanceFrom(stageId) {
    this._clearTimers();
    const idx = TOUR_STAGES.indexOf(Number(stageId));
    if (idx === -1) return;

    if (idx >= TOUR_STAGES.length - 1) {
      this.autoTourActive = false;
      this.paused = false;
      architectStore.showToast('Đã hoàn tất trình diễn toàn bộ hồ sơ AI Architect!');
      this._renderDock();
      return;
    }

    const nextStage = TOUR_STAGES[idx + 1];
    const dwellMs = this.speed === 3 ? 1400 : 3000;
    this.dwellTimer = window.setTimeout(() => {
      this.dwellTimer = null;
      if (!this.autoTourActive || this.paused) return;
      this.runStagePresentation(nextStage);
    }, dwellMs);
  }

  async nextStage() {
    const cur = architectStore.getState().currentStage;
    const idx = TOUR_STAGES.indexOf(cur);
    const nextStage = idx >= 0 && idx < TOUR_STAGES.length - 1 ? TOUR_STAGES[idx + 1] : TOUR_STAGES[0];
    await this.runStagePresentation(nextStage);
  }

  async replayCurrentStage() {
    const cur = architectStore.getState().currentStage;
    const target = cur === 1 ? 2 : cur;
    await this.runStagePresentation(target);
  }

  setSpeed(nextSpeed) {
    this.speed = nextSpeed === 3 ? 3 : 1;
    aiStageRunner.setSpeed(this.speed);
    this._renderDock();
  }

  exitShowcase() {
    this.stopTour();
    aiStageRunner.cancel();
    architectStore.clearCadFabricBundle();
    if (this.dockEl) {
      this.dockEl.remove();
      this.dockEl = null;
    }
  }

  syncDock() {
    this._renderDock();
  }

  _renderDock() {
    const state = architectStore.getState();
    const cf = state.cadfabric;
    // Keep the restored original UI 100% clean in standard user workflows;
    // only display the presenter dock during an explicit Auto-Tour showcase.
    if (!this.autoTourActive || !cf?.active || !cf?.bundle || state.viewMode !== 'workspace') {
      if (this.dockEl) {
        this.dockEl.hidden = true;
      }
      return;
    }

    if (!this.dockEl) {
      this.dockEl = document.createElement('div');
      this.dockEl.id = 'cadfabric-presenter-dock';
      this.dockEl.className = 'cf-presenter-dock';
      document.body.appendChild(this.dockEl);

      this.dockEl.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-cf-action]');
        if (!btn) return;
        const action = btn.dataset.cfAction;
        if (action === 'toggle-tour') this.toggleAutoTour();
        else if (action === 'replay') this.replayCurrentStage();
        else if (action === 'next') this.nextStage();
        else if (action === 'speed-1') this.setSpeed(1);
        else if (action === 'speed-3') this.setSpeed(3);
        else if (action === 'exit') this.exitShowcase();
      });

      this.dockEl.addEventListener('change', (e) => {
        const sel = e.target.closest('[data-cf-project-select]');
        if (sel && sel.value) {
          this.loadProject(sel.value, { autoplay: this.autoTourActive, startStage: 2 });
        }
      });
    }

    this.dockEl.hidden = false;
    const stageMeta = WORKFLOW_STAGES[state.currentStage - 1] || WORKFLOW_STAGES[1];
    const tourStatus = this.autoTourActive
      ? this.paused
        ? 'Tạm dừng'
        : 'Đang trình diễn tự động'
      : 'Chế độ tương tác';

    const projOptions = (this.projects.length ? this.projects : [{ id: cf.projectId, name: cf.bundle.project.name, latestRev: cf.rev }])
      .map(
        (p) =>
          `<option value="${escapeHtml(p.id)}" ${p.id === cf.projectId ? 'selected' : ''}>${escapeHtml(p.name)} (${escapeHtml(p.latestRev || cf.rev)})</option>`
      )
      .join('');

    this.dockEl.innerHTML = `
      <div class="cf-dock-head">
        <span class="cf-live-dot" aria-hidden="true"></span>
        <div class="cf-dock-meta">
          <strong>AI Architect Live</strong>
          <span>${escapeHtml(tourStatus)} · GĐ ${stageMeta.code}/10</span>
        </div>
        <select class="cf-project-select" data-cf-project-select aria-label="Chọn dự án AI Architect">
          ${projOptions}
        </select>
      </div>
      <div class="cf-dock-controls">
        <button type="button" class="cf-dock-btn is-primary" data-cf-action="toggle-tour">
          ${this.autoTourActive && !this.paused ? 'Tạm dừng Tour' : this.autoTourActive && this.paused ? 'Tiếp tục Tour' : 'Chạy Tour tự động'}
        </button>
        <button type="button" class="cf-dock-btn" data-cf-action="replay" title="Vẽ lại trình diễn bằng chuột AI ở bước hiện tại">
          Vẽ lại bước ${stageMeta.code}
        </button>
        <button type="button" class="cf-dock-btn" data-cf-action="next" title="Chuyển nhanh sang giai đoạn kế tiếp">
          Bước tiếp →
        </button>
        <div class="cf-speed-group">
          <button type="button" class="cf-speed-btn ${this.speed === 1 ? 'is-active' : ''}" data-cf-action="speed-1">1×</button>
          <button type="button" class="cf-speed-btn ${this.speed === 3 ? 'is-active' : ''}" data-cf-action="speed-3">3×</button>
        </div>
        <button type="button" class="cf-dock-btn is-ghost" data-cf-action="exit" title="Thoát chế độ trình diễn AI Architect">
          Thoát
        </button>
      </div>
    `;
  }
}

export const cadfabricPresenter = new CadFabricPresenter();
