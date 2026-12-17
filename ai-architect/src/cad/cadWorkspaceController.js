import { BASE_MATERIALS, getMaterialThumbnail } from '../studio/materialLibrary.js';
import { getStructuredCadCommandPlan } from './cadCommandPlanner.js';
import { CAD_LAYERS, CadGeometryEngine } from './cadGeometryEngine.js';
import {
  AI_CURSOR_SVGS,
  CAD_TOOL_GROUPS,
  CAD_TOOLS,
  CAD_TOOLS_BY_ID,
  getStageCadConfig,
} from './cadToolRegistry.js';

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function easeInOutCubic(t) {
  const x = clamp(t, 0, 1);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

/**
 * AI Agent Architectural CAD Workspace Controller
 *
 * Mounts inside the workspace design viewport during Stages 02–10 design execution.
 * Synchronizes 4 real layers to the exact same executing CAD command:
 *  1. Toolbar (5 grouped professional SVG CAD toolsets + hover tooltips + active highlight)
 *  2. AI Agent Cursor ("AI Architect" with 6 dynamic CAD cursor types moving toolbar -> canvas)
 *  3. Real Three.js CAD Geometry Engine (incremental line/wall/extrude/opening/roof/material ops)
 *  4. Live CAD Command Bar (latest 3–4 authentic CAD command lines from real project specs)
 */
export class CadWorkspaceController {
  constructor(hostEl, { stageId, state, onProgress, onSequenceComplete, onToolNotice }) {
    this.hostEl = hostEl;
    this.stageId = stageId;
    this.state = state;
    this.onProgress = onProgress;
    this.onSequenceComplete = onSequenceComplete;
    this.onToolNotice = onToolNotice;

    this.plan = getStructuredCadCommandPlan(stageId, state);
    this.stageCfg = getStageCadConfig(stageId);
    this.activeGroupId = this.stageCfg.primaryGroups[0] || 'draw';
    this.activeToolId = this.plan.commands[0]?.toolId || 'rectangle';

    this.cmdIndex = 0;
    this.cmdElapsedMs = 0;
    this.cmdCursorStartX = 160;
    this.cmdCursorStartY = 140;
    this.cmdNeedsToolVisit = true;
    this.speed = state.designSpeed || 1;
    this.paused = false;
    this.sequenceDone = false;
    this.destroyed = false;

    this.commandLog = [];
    this.loggedCmdIds = new Set();
    this.activeDrawer = null; // null | 'layers' | 'properties' | 'materials'
    this.selectedMaterialId = null;

    // Cursor pixel state relative to `.cad-ws-root`
    this.cursorX = 160;
    this.cursorY = 140;
    this.cursorMode = 'select';
    this.cursorClicking = false;
    this.lastFrameTs = 0;
    this.rafId = 0;
    this._finishTimer = 0;
    this._wasWaitingAsset = false;

    this._mountDom();
    this._initEngine();
    this._bindEvents();
    this._startSequenceLoop();
  }

  _mountDom() {
    const req = this.state.requirements || {};
    const rulerTicksH = Array.from({ length: 13 }, (_, i) => `<span>${i * 2000}</span>`).join('');
    const rulerTicksV = Array.from({ length: 8 }, (_, i) => `<span>${i * 2000}</span>`).join('');

    this.hostEl.innerHTML = `
      <div class="cad-ws-root" data-cad-ws-root>
        <!-- Top Compact CAD Header + Playback Controls -->
        <div class="cad-topbar">
          <div class="cad-title-cluster">
            <span class="cad-workspace-name">${escapeHtml(this.stageCfg.workspaceLabel)}</span>
            <span class="cad-meta-sep" aria-hidden="true">·</span>
            <span class="cad-phase-label" data-cad-phase>Khởi tạo bản vẽ kỹ thuật</span>
            <span class="cad-meta-sep" aria-hidden="true">·</span>
            <span class="cad-cmd-counter" data-cad-counter>Lệnh 1/${this.plan.commands.length}</span>
            ${
              this.plan.source === 'server-bundle'
                ? `<span class="cad-meta-sep" aria-hidden="true">·</span><span class="cad-source-badge" data-cad-source="server-bundle">Dữ liệu máy chủ ${escapeHtml(this.plan.projectCode || 'AI Architect')}</span>`
                : ''
            }
          </div>

          <div class="cad-playback-bar">
            <button type="button" class="cad-pb-btn" data-cad-pause title="Tạm dừng / Tiếp tục trình diễn">
              <span data-cad-pause-lbl>Tạm dừng</span>
            </button>
            <button type="button" class="cad-pb-btn ${this.speed === 1 ? 'is-active' : ''}" data-cad-speed="1">1×</button>
            <button type="button" class="cad-pb-btn ${this.speed === 3 ? 'is-active' : ''}" data-cad-speed="3">3×</button>
            <button type="button" class="cad-pb-btn is-skip" data-cad-skip title="Thực thi nhanh toàn bộ lệnh CAD để xem kết quả">
              Bỏ qua trình diễn
            </button>
          </div>
        </div>

        <!-- Grouped Professional CAD Toolbar Ribbon -->
        <div class="cad-ribbon">
          <div class="cad-ribbon-tabs" role="tablist" aria-label="Nhóm công cụ CAD">
            ${CAD_TOOL_GROUPS.map((g) => {
              const isPrimary = this.stageCfg.primaryGroups.includes(g.id);
              return `
                <button
                  type="button"
                  role="tab"
                  class="cad-group-tab ${g.id === this.activeGroupId ? 'is-active' : ''} ${isPrimary ? 'is-stage-primary' : ''}"
                  data-cad-group="${g.id}"
                >${escapeHtml(g.label)}</button>
              `;
            }).join('')}
          </div>

          <div class="cad-tool-strip" data-cad-tool-strip></div>
        </div>

        <!-- Main Expanded CAD Viewport -->
        <div class="cad-viewport-wrap" data-cad-viewport-wrap>
          <!-- Technical Rulers -->
          <div class="cad-ruler-top" aria-hidden="true">${rulerTicksH}</div>
          <div class="cad-ruler-left" aria-hidden="true">${rulerTicksV}</div>

          <!-- Real Three.js WebGL CAD Canvas Mount -->
          <div class="cad-webgl-mount" data-cad-webgl-mount></div>

          <!-- Interactive ViewCube + Axis Triad Legend -->
          <div class="cad-viewcube-box" aria-label="ViewCube chuyển góc nhìn">
            <div class="cad-viewcube-grid">
              <button type="button" class="cad-vc-btn" data-cad-view="top" title="Mặt bằng (Top)">TOP</button>
              <button type="button" class="cad-vc-btn" data-cad-view="iso" title="Phối cảnh 3D (ISO)">ISO</button>
              <button type="button" class="cad-vc-btn" data-cad-view="front" title="Mặt tiền (Front)">FRONT</button>
              <button type="button" class="cad-vc-btn" data-cad-view="right" title="Mặt bên phải (Right)">RIGHT</button>
              <button type="button" class="cad-vc-btn" data-cad-view="back" title="Mặt sau (Back)">BACK</button>
              <button type="button" class="cad-vc-btn" data-cad-view="left" title="Mặt bên trái (Left)">LEFT</button>
            </div>
            <div class="cad-axis-legend" aria-hidden="true">
              <span class="ax-x">X</span>
              <span class="ax-y">Y</span>
              <span class="ax-z">Z</span>
            </div>
          </div>

          <!-- Compact Collapsible Right Drawer (Layer Manager / Properties / Material Library) -->
          <aside class="cad-side-drawer" data-cad-side-drawer hidden></aside>

          <!-- Compact Unsupported Tool / Undo Notice Toast inside CAD -->
          <div class="cad-inline-toast" data-cad-inline-toast hidden></div>
        </div>

        <!-- Compact CAD Command Bar (Bottom of drawing area, above chat/progress) -->
        <div class="cad-command-bar" aria-live="polite">
          <div class="cad-cmd-lines" data-cad-cmd-lines>
            <div class="cad-cmd-line">Command: INIT · Project ${escapeHtml(this.state.projectCode || '')} (${req.landWidth || 5}×${req.landLength || 20}m · ${req.floors || 3} tầng)</div>
          </div>
          <div class="cad-coords-readout" data-cad-coords>X: 0  Y: 0  Z: 0 mm · OSNAP: ON</div>
        </div>

        <!-- Floating Live Dimension / Extrude Height Readout (aligned with cad-ws-root coordinates) -->
        <div class="cad-live-callout" data-cad-callout hidden></div>

        <!-- Unclipped Floating CAD Tool Hover Tooltip -->
        <div class="cad-floating-tooltip" data-cad-floating-tooltip hidden></div>

        <!-- AI Agent Cursor Layer -->
        <div class="cad-ai-cursor" data-cad-ai-cursor aria-hidden="true">
          <span class="cad-ai-cursor-icon" data-cad-cursor-icon>${AI_CURSOR_SVGS.select}</span>
          <span class="cad-ai-cursor-ring" data-cad-cursor-ring></span>
          <span class="cad-ai-cursor-tag">AI Architect</span>
        </div>
      </div>
    `;

    this.rootEl = this.hostEl.querySelector('[data-cad-ws-root]');
    this.toolStripEl = this.hostEl.querySelector('[data-cad-tool-strip]');
    this.phaseEl = this.hostEl.querySelector('[data-cad-phase]');
    this.counterEl = this.hostEl.querySelector('[data-cad-counter]');
    this.pauseLblEl = this.hostEl.querySelector('[data-cad-pause-lbl]');
    this.viewportWrapEl = this.hostEl.querySelector('[data-cad-viewport-wrap]');
    this.webglMountEl = this.hostEl.querySelector('[data-cad-webgl-mount]');
    this.calloutEl = this.hostEl.querySelector('[data-cad-callout]');
    this.tooltipEl = this.hostEl.querySelector('[data-cad-floating-tooltip]');
    this.sideDrawerEl = this.hostEl.querySelector('[data-cad-side-drawer]');
    this.inlineToastEl = this.hostEl.querySelector('[data-cad-inline-toast]');
    this.cmdLinesEl = this.hostEl.querySelector('[data-cad-cmd-lines]');
    this.coordsEl = this.hostEl.querySelector('[data-cad-coords]');
    this.cursorEl = this.hostEl.querySelector('[data-cad-ai-cursor]');
    this.cursorIconEl = this.hostEl.querySelector('[data-cad-cursor-icon]');

    this._cachedRootRect = null;
    this._cachedVpRect = null;
    this._toolCentersMap = new Map();
    this._lastCoordsUpdateTs = 0;
    this._lastReportedPct = -1;

    this._renderToolStrip();
    window.requestAnimationFrame(() => this._refreshLayoutCache());
  }

  _refreshLayoutCache() {
    if (this.destroyed || !this.rootEl) return;
    const rootRect = this.rootEl.getBoundingClientRect();
    if (!rootRect.width || !rootRect.height) return;
    this._cachedRootRect = rootRect;
    this._cachedVpRect = this.viewportWrapEl ? this.viewportWrapEl.getBoundingClientRect() : rootRect;
    this._toolCentersMap.clear();
    this.toolStripEl?.querySelectorAll('[data-cad-tool]').forEach((btn) => {
      const r = btn.getBoundingClientRect();
      this._toolCentersMap.set(btn.dataset.cadTool, {
        x: r.left - rootRect.left + r.width / 2,
        y: r.top - rootRect.top + r.height / 2,
      });
    });
  }

  _renderToolStrip() {
    if (!this.toolStripEl) return;
    const toolsInGroup = CAD_TOOLS.filter((t) => t.group === this.activeGroupId);
    this.toolStripEl.innerHTML = toolsInGroup
      .map((tool) => {
        const isActive = tool.id === this.activeToolId;
        const isFeatured = this.stageCfg.featuredTools.includes(tool.id);
        const statusHint = tool.supported
          ? `${tool.label} (${tool.shortcut}) — ${tool.desc}`
          : `${tool.label} (${tool.shortcut}) — Chưa hỗ trợ trong CAD engine hiện tại`;
        return `
          <button
            type="button"
            class="cad-tool-btn ${isActive ? 'is-active' : ''} ${isFeatured ? 'is-featured' : ''} ${tool.supported ? '' : 'is-unsupported'}"
            data-cad-tool="${tool.id}"
            aria-label="${escapeHtml(statusHint)}"
          >
            ${tool.svg}
          </button>
        `;
      })
      .join('');
    this._refreshLayoutCache();
  }

  _renderSideDrawer() {
    if (!this.sideDrawerEl) return;
    if (!this.activeDrawer) {
      this.sideDrawerEl.hidden = true;
      return;
    }

    this.sideDrawerEl.hidden = false;

    if (this.activeDrawer === 'layers') {
      this.sideDrawerEl.innerHTML = `
        <div class="cad-drawer-head">
          <strong>Layer Manager</strong>
          <button type="button" class="cad-drawer-close" data-cad-close-drawer>×</button>
        </div>
        <div class="cad-layer-list">
          ${CAD_LAYERS.map((ly) => {
            const on = this.engine?.layerVisibility?.[ly.id] !== false;
            return `
              <button type="button" class="cad-layer-row ${on ? 'is-on' : ''}" data-cad-toggle-layer="${ly.id}">
                <span class="cad-layer-swatch" style="background:${ly.color}"></span>
                <span class="cad-layer-name">${escapeHtml(ly.label)}</span>
                <span class="cad-layer-state">${on ? 'ON' : 'OFF'}</span>
              </button>
            `;
          }).join('')}
        </div>
      `;
    } else if (this.activeDrawer === 'materials') {
      const swatches = BASE_MATERIALS.slice(0, 12);
      this.sideDrawerEl.innerHTML = `
        <div class="cad-drawer-head">
          <strong>Material Library</strong>
          <button type="button" class="cad-drawer-close" data-cad-close-drawer>×</button>
        </div>
        <div class="cad-mat-grid">
          ${swatches
            .map((m) => {
              const thumb = getMaterialThumbnail(m);
              const isSelected = m.id === this.selectedMaterialId;
              return `
                <button
                  type="button"
                  class="cad-mat-tile ${isSelected ? 'is-active' : ''}"
                  data-cad-apply-mat="${m.id}"
                  title="${escapeHtml(m.label)}"
                >
                  <img src="${thumb}" alt="${escapeHtml(m.label)}" />
                  <span>${escapeHtml(m.label)}</span>
                </button>
              `;
            })
            .join('')}
        </div>
      `;
    } else if (this.activeDrawer === 'properties') {
      const req = this.state.requirements || {};
      const curCmd = this.plan.commands[Math.min(this.cmdIndex, this.plan.commands.length - 1)];
      this.sideDrawerEl.innerHTML = `
        <div class="cad-drawer-head">
          <strong>Properties</strong>
          <button type="button" class="cad-drawer-close" data-cad-close-drawer>×</button>
        </div>
        <div class="cad-prop-list">
          <div><span>Kích thước đất</span><strong>${req.landWidth || 5} × ${req.landLength || 20} m</strong></div>
          <div><span>Quy mô tầng</span><strong>${req.floors || 3} tầng · ${req.bedrooms || 4} PN</strong></div>
          <div><span>Phong cách</span><strong>${escapeHtml(req.style || 'Hiện đại')}</strong></div>
          <div><span>Lớp hiện hành</span><strong>${escapeHtml(curCmd?.layer || 'A-WALL')}</strong></div>
          <div><span>Lệnh đã thực thi</span><strong>${this.engine?.executedOrder?.length || 0} / ${this.plan.commands.length}</strong></div>
        </div>
      `;
    }
  }

  _showInlineNotice(msg) {
    if (!this.inlineToastEl) return;
    this.inlineToastEl.textContent = msg;
    this.inlineToastEl.hidden = false;
    window.clearTimeout(this._noticeTimer);
    this._noticeTimer = window.setTimeout(() => {
      if (this.inlineToastEl) this.inlineToastEl.hidden = true;
    }, 2600);
    if (typeof this.onToolNotice === 'function') {
      this.onToolNotice(msg);
    }
  }

  _initEngine() {
    this.engine = new CadGeometryEngine(this.webglMountEl, {});
    const firstCmd = this.plan.commands[0];
    if (firstCmd?.cameraGoal) {
      this.engine.setCameraGoal(firstCmd.cameraGoal.pos, firstCmd.cameraGoal.target, true);
    } else {
      this.engine.setCameraPreset(firstCmd?.cameraPreset || 'topPlan', true);
    }
  }

  _bindEvents() {
    this._onClick = (e) => {
      const groupBtn = e.target.closest('[data-cad-group]');
      if (groupBtn) {
        this.activeGroupId = groupBtn.dataset.cadGroup;
        this.rootEl.querySelectorAll('[data-cad-group]').forEach((b) => {
          b.classList.toggle('is-active', b.dataset.cadGroup === this.activeGroupId);
        });
        this._renderToolStrip();
        return;
      }

      const viewBtn = e.target.closest('[data-cad-view]');
      if (viewBtn) {
        this.engine?.setCameraPreset(viewBtn.dataset.cadView, false);
        return;
      }

      if (e.target.closest('[data-cad-pause]')) {
        this.paused = !this.paused;
        if (this.pauseLblEl) {
          this.pauseLblEl.textContent = this.paused ? 'Tiếp tục' : 'Tạm dừng';
        }
        return;
      }

      const speedBtn = e.target.closest('[data-cad-speed]');
      if (speedBtn) {
        this.setSpeed(Number(speedBtn.dataset.cadSpeed));
        return;
      }

      if (e.target.closest('[data-cad-skip]')) {
        this.fastForwardAll();
        return;
      }

      if (e.target.closest('[data-cad-close-drawer]')) {
        this.activeDrawer = null;
        this._renderSideDrawer();
        return;
      }

      const layerBtn = e.target.closest('[data-cad-toggle-layer]');
      if (layerBtn) {
        const lid = layerBtn.dataset.cadToggleLayer;
        const nextVis = !(this.engine?.layerVisibility?.[lid] !== false);
        this.engine?.setLayerVisible(lid, nextVis);
        this._renderSideDrawer();
        return;
      }

      const matBtn = e.target.closest('[data-cad-apply-mat]');
      if (matBtn) {
        const matId = matBtn.dataset.cadApplyMat;
        this.selectedMaterialId = matId;
        this.engine?.applyCommandProgress(
          {
            id: `manual-mat-${Date.now()}`,
            op: 'applyMaterial',
            layer: 'A-WALL',
            params: { targetPart: 'facade', materialId: matId },
          },
          1
        );
        this._appendCommandLines([`Command: MATERIAL`, `Applied ${matId} to active facade geometry.`]);
        this._renderSideDrawer();
        return;
      }

      const toolBtn = e.target.closest('[data-cad-tool]');
      if (toolBtn) {
        const tool = CAD_TOOLS_BY_ID[toolBtn.dataset.cadTool];
        if (!tool) return;
        if (!tool.supported) {
          this._showInlineNotice(`Công cụ "${tool.label}" chưa hỗ trợ trong CAD engine hiện tại.`);
          return;
        }
        this._handleSupportedToolClick(tool);
      }
    };

    this._onPointerOver = (e) => {
      const btn = e.target.closest('[data-cad-tool]');
      if (!btn || !this.tooltipEl || !this.rootEl) return;
      const tool = CAD_TOOLS_BY_ID[btn.dataset.cadTool];
      if (!tool) return;
      const rootRect = this.rootEl.getBoundingClientRect();
      const btnRect = btn.getBoundingClientRect();
      this.tooltipEl.innerHTML = `
        <strong>${escapeHtml(tool.label)}</strong> <em>${escapeHtml(tool.shortcut)}</em>
        <small>${escapeHtml(tool.supported ? tool.desc : 'Chưa hỗ trợ trong CAD engine hiện tại')}</small>
      `;
      this.tooltipEl.hidden = false;
      const leftPx = clamp(btnRect.left - rootRect.left + btnRect.width / 2, 108, rootRect.width - 108);
      const topPx = btnRect.bottom - rootRect.top + 8;
      this.tooltipEl.style.left = `${Math.round(leftPx)}px`;
      this.tooltipEl.style.top = `${Math.round(topPx)}px`;
    };

    this._onPointerOut = (e) => {
      const btn = e.target.closest('[data-cad-tool]');
      if (!btn || !this.tooltipEl) return;
      if (e.relatedTarget && btn.contains(e.relatedTarget)) return;
      this.tooltipEl.hidden = true;
    };

    this.rootEl.addEventListener('click', this._onClick);
    this.rootEl.addEventListener('pointerover', this._onPointerOver);
    this.rootEl.addEventListener('pointerout', this._onPointerOut);
  }

  _handleSupportedToolClick(tool) {
    this.activeToolId = tool.id;
    this._renderToolStrip();

    if (tool.id === 'grid') {
      this.engine?.setGridVisible(!this.engine.gridVisible);
      this._appendCommandLines([`Command: GRID`, `Grid display: ${this.engine.gridVisible ? 'ON' : 'OFF'}`]);
    } else if (tool.id === 'section' || tool.id === 'sectionView') {
      this.engine?.setSectionCut(!this.engine.sectionEnabled, 0.25);
      this._appendCommandLines([`Command: SECTION`, `Section cut plane: ${this.engine.sectionEnabled ? 'ACTIVE' : 'OFF'}`]);
    } else if (tool.id === 'layerManager') {
      this.activeDrawer = this.activeDrawer === 'layers' ? null : 'layers';
      this._renderSideDrawer();
    } else if (tool.id === 'material' || tool.id === 'texture') {
      this.activeDrawer = this.activeDrawer === 'materials' ? null : 'materials';
      this._renderSideDrawer();
    } else if (tool.id === 'properties') {
      this.activeDrawer = this.activeDrawer === 'properties' ? null : 'properties';
      this._renderSideDrawer();
    } else if (tool.id === 'orbit') {
      this.engine?.setCameraPreset('isoOverview', false);
      this._appendCommandLines(['Command: 3DORBIT', 'Drag viewport to inspect all elevations.']);
    } else if (tool.id === 'undoRedo') {
      const undone = this.engine?.undoLastCommand();
      if (undone) {
        this._appendCommandLines(['Command: UNDO', `Reverted ${undone.commandName} (${undone.layer})`]);
        this._showInlineNotice(`Đã hoàn tác lệnh ${undone.commandName}`);
      } else {
        const redone = this.engine?.redoLastCommand();
        if (redone) {
          this._appendCommandLines(['Command: REDO', `Restored ${redone.commandName}`]);
        }
      }
    } else {
      this._showInlineNotice(`Đã chọn công cụ ${tool.label} (${tool.shortcut})`);
    }
  }

  setSpeed(speed) {
    this.speed = speed === 3 ? 3 : 1;
    this.rootEl?.querySelectorAll('[data-cad-speed]').forEach((b) => {
      b.classList.toggle('is-active', Number(b.dataset.cadSpeed) === this.speed);
    });
  }

  /**
   * Executes EVERY remaining structured CAD command synchronously in code
   * (never skips real geometry commands — strictly satisfies Section 9!).
   */
  fastForwardAll() {
    if (this.destroyed) return;
    for (let i = this.cmdIndex; i < this.plan.commands.length; i += 1) {
      const cmd = this.plan.commands[i];
      this.engine?.applyCommandProgress(cmd, 1);
      if (!this.loggedCmdIds.has(cmd.id)) {
        this.loggedCmdIds.add(cmd.id);
        this._appendCommandLines(cmd.promptLines || [`Command: ${cmd.commandName}`]);
      }
    }
    this.cmdIndex = this.plan.commands.length;
    this.sequenceDone = true;
    const lastCmd = this.plan.commands[this.plan.commands.length - 1];
    if (lastCmd?.cameraGoal) {
      this.engine?.setCameraGoal(lastCmd.cameraGoal.pos, lastCmd.cameraGoal.target, false);
    } else if (lastCmd?.params?.cameraPos && lastCmd?.params?.cameraTarget) {
      this.engine?.setCameraGoal(lastCmd.params.cameraPos, lastCmd.params.cameraTarget, false);
    } else {
      this.engine?.setCameraPreset('isoFinal', false);
    }
    this.activeDrawer = null;
    this._renderSideDrawer();
    if (this.calloutEl) this.calloutEl.hidden = true;
    if (this.cursorEl) this.cursorEl.style.opacity = '0';

    if (typeof this.onProgress === 'function') {
      this.onProgress(100, this.plan.commands.length, this.plan.commands.length);
    }
    if (typeof this.onSequenceComplete === 'function') {
      this.onSequenceComplete({
        fastForwarded: true,
        finalCamera: this.engine?.getCurrentCameraState?.() || null,
      });
    }
  }

  _appendCommandLines(lines) {
    if (!Array.isArray(lines) || !lines.length) return;
    this.commandLog.push(...lines);
    if (this.commandLog.length > 4) {
      this.commandLog = this.commandLog.slice(-4);
    }
    if (this.cmdLinesEl) {
      this.cmdLinesEl.innerHTML = this.commandLog
        .map((ln, idx) => {
          const isLatest = idx === this.commandLog.length - 1;
          return `<div class="cad-cmd-line ${isLatest ? 'is-latest' : ''}">${escapeHtml(ln)}</div>`;
        })
        .join('');
    }
  }

  _getToolButtonCenter(toolId) {
    if (this._toolCentersMap?.has(toolId)) {
      return this._toolCentersMap.get(toolId);
    }
    this._refreshLayoutCache();
    return this._toolCentersMap?.get(toolId) || { x: 90, y: 78 };
  }

  _worldToRootCoords(worldArr) {
    if (!this.engine || !this.viewportWrapEl || !this.rootEl) return { x: 360, y: 260 };
    if (!this._cachedRootRect || !this._cachedVpRect) {
      this._refreshLayoutCache();
    }
    const localPt = this.engine.projectWorldToScreen(worldArr);
    const rootRect = this._cachedRootRect || { left: 0, width: 720, height: 480 };
    const vpRect = this._cachedVpRect || rootRect;
    return {
      x: clamp(vpRect.left - rootRect.left + localPt.x, 36, rootRect.width - 36),
      y: clamp(vpRect.top - rootRect.top + localPt.y, 88, rootRect.height - 54),
    };
  }

  _setCursorMode(mode) {
    if (this.cursorMode === mode) return;
    this.cursorMode = mode;
    if (this.cursorIconEl) {
      this.cursorIconEl.innerHTML = AI_CURSOR_SVGS[mode] || AI_CURSOR_SVGS.select;
    }
  }

  _startSequenceLoop() {
    const tick = (ts) => {
      if (this.destroyed) return;
      if (!this.lastFrameTs) this.lastFrameTs = ts;
      const dtMs = Math.min(36, Math.max(0, ts - this.lastFrameTs));
      this.lastFrameTs = ts;

      if (!this.paused && !this.sequenceDone) {
        const cmd = this.plan.commands[this.cmdIndex];
        if (!cmd) {
          this.sequenceDone = true;
          if (typeof this.onSequenceComplete === 'function') {
            this.onSequenceComplete({
              fastForwarded: false,
              finalCamera: this.engine?.getCurrentCameraState?.() || null,
            });
          }
          return;
        }

        // Start-of-command setup: switch ribbon tab, log command, switch camera & drawers
        if (this.cmdElapsedMs === 0) {
          this.cmdCursorStartX = this.cursorX;
          this.cmdCursorStartY = this.cursorY;
          this.cmdNeedsToolVisit = this.activeToolId !== cmd.toolId || this.cmdIndex === 0;
          const toolMeta = CAD_TOOLS_BY_ID[cmd.toolId];
          if (toolMeta && toolMeta.group !== this.activeGroupId) {
            this.activeGroupId = toolMeta.group;
            this.rootEl.querySelectorAll('[data-cad-group]').forEach((b) => {
              b.classList.toggle('is-active', b.dataset.cadGroup === this.activeGroupId);
            });
            this._renderToolStrip();
          }
          if (cmd.cameraGoal) {
            this.engine?.setCameraGoal(cmd.cameraGoal.pos, cmd.cameraGoal.target, false);
          } else if (cmd.cameraPreset) {
            this.engine?.setCameraPreset(cmd.cameraPreset, false);
          }
          if (cmd.openMaterialDrawer) {
            this.activeDrawer = 'materials';
            this.selectedMaterialId = cmd.activeMaterialId || null;
            this._renderSideDrawer();
          } else if (this.activeDrawer === 'materials') {
            this.activeDrawer = null;
            this._renderSideDrawer();
          }
          if (this.phaseEl) this.phaseEl.textContent = cmd.phase || '';
          if (this.counterEl) {
            this.counterEl.textContent = `Lệnh ${this.cmdIndex + 1}/${this.plan.commands.length}`;
          }
        }

        if (this.engine?.isWaitingForAsyncAsset?.(cmd)) {
          this.engine.applyCommandProgress(cmd, 0);
          if (this.phaseEl) {
            this.phaseEl.textContent = 'Đang nạp mô hình 3D Sovereign GLB...';
          }
          this._wasWaitingAsset = true;
          this.rafId = window.requestAnimationFrame(tick);
          return;
        }

        if (this._wasWaitingAsset) {
          this._wasWaitingAsset = false;
          if (this.phaseEl) this.phaseEl.textContent = cmd.phase || '';
        } else {
          this.cmdElapsedMs += dtMs * this.speed;
        }
        const dur = Math.max(450, cmd.durationMs || 1800);
        const u = clamp(this.cmdElapsedMs / dur, 0, 1);

        const toolMeta = CAD_TOOLS_BY_ID[cmd.toolId] || CAD_TOOLS_BY_ID.line;
        const toolPt = this._getToolButtonCenter(cmd.toolId);
        const startPt = this._worldToRootCoords(cmd.worldStart || [0, 0, 0]);
        const endPt = this._worldToRootCoords(cmd.worldEnd || [0, 0, 0]);

        let targetX = this.cursorX;
        let targetY = this.cursorY;
        let clicking = false;
        let inGeomPhase = false;
        let geomT = 0;

        if (this.cmdNeedsToolVisit) {
          if (u < 0.11) {
            this._setCursorMode('select');
            const f = easeInOutCubic(u / 0.11);
            targetX = lerp(this.cmdCursorStartX, toolPt.x, f);
            targetY = lerp(this.cmdCursorStartY, toolPt.y, f);
          } else if (u < 0.15) {
            targetX = toolPt.x;
            targetY = toolPt.y;
            clicking = true;
            if (this.activeToolId !== cmd.toolId) {
              this.activeToolId = cmd.toolId;
              this._renderToolStrip();
            }
            if (!this.loggedCmdIds.has(cmd.id)) {
              this.loggedCmdIds.add(cmd.id);
              this._appendCommandLines(cmd.promptLines || [`Command: ${cmd.commandName}`]);
            }
          } else if (u < 0.22) {
            this._setCursorMode(toolMeta.cursor || 'crosshair');
            const f = easeInOutCubic((u - 0.15) / 0.07);
            targetX = lerp(toolPt.x, startPt.x, f);
            targetY = lerp(toolPt.y, startPt.y, f);
          } else {
            inGeomPhase = true;
            geomT = clamp((u - 0.22) / 0.74, 0, 1);
          }
        } else {
          if (u >= 0.02 && !this.loggedCmdIds.has(cmd.id)) {
            this.loggedCmdIds.add(cmd.id);
            this._appendCommandLines(cmd.promptLines || [`Command: ${cmd.commandName}`]);
          }
          if (u < 0.10) {
            this._setCursorMode(toolMeta.cursor || 'crosshair');
            const f = easeInOutCubic(u / 0.10);
            targetX = lerp(this.cmdCursorStartX, startPt.x, f);
            targetY = lerp(this.cmdCursorStartY, startPt.y, f);
          } else {
            inGeomPhase = true;
            geomT = clamp((u - 0.10) / 0.86, 0, 1);
          }
        }

        if (inGeomPhase) {
          this._setCursorMode(toolMeta.cursor || 'crosshair');
          const easedG = easeInOutCubic(geomT);

          // Drive real Three.js CAD geometry creation first so activeCommandWorldPos updates for this frame
          this.engine?.applyCommandProgress(cmd, geomT);

          const activeW = this.engine?.getActiveWorldPoint?.(cmd.id);
          let desiredX = lerp(startPt.x, endPt.x, easedG);
          let desiredY = lerp(startPt.y, endPt.y, easedG);
          if (activeW) {
            const pt = this._worldToRootCoords(activeW);
            desiredX = pt.x;
            desiredY = pt.y;
          }
          const followK = 1 - Math.exp(-11 * (dtMs / 1000));
          targetX = lerp(this.cursorX, desiredX, followK);
          targetY = lerp(this.cursorY, desiredY, followK);
          clicking = geomT < 0.08 || (geomT > 0.94 && geomT < 0.99);

          // Live coordinate readout in mm (throttled to ~10Hz)
          if (this.coordsEl && ts - this._lastCoordsUpdateTs >= 100) {
            this._lastCoordsUpdateTs = ts;
            const wx = activeW ? activeW[0] : lerp(cmd.worldStart?.[0] || 0, cmd.worldEnd?.[0] || 0, easedG);
            const wy = activeW ? activeW[2] : lerp(cmd.worldStart?.[2] || 0, cmd.worldEnd?.[2] || 0, easedG);
            const wz = activeW ? activeW[1] : lerp(cmd.worldStart?.[1] || 0, cmd.worldEnd?.[1] || 0, easedG);
            this.coordsEl.textContent = `X: ${Math.round(wx * 1000)}  Y: ${Math.round(wy * 1000)}  Z: ${Math.round(wz * 1000)} mm · OSNAP: ON`;
          }

          // Live Extrude height or Dimension callout floating near active geometry
          if (this.calloutEl) {
            if (cmd.liveHeightHud) {
              const curMm = Math.round(cmd.liveHeightHud.targetHeightMm * easedG);
              this.calloutEl.hidden = false;
              this.calloutEl.textContent = `${cmd.liveHeightHud.levelLabel} · Height: ${curMm} mm`;
              this.calloutEl.style.transform = `translate3d(${Math.round(targetX + 18)}px, ${Math.round(targetY - 34)}px, 0)`;
            } else if (cmd.dimOverlay) {
              this.calloutEl.hidden = false;
              this.calloutEl.textContent = cmd.dimOverlay.label;
              this.calloutEl.style.transform = `translate3d(${Math.round(targetX + 16)}px, ${Math.round(targetY - 30)}px, 0)`;
            } else {
              this.calloutEl.hidden = true;
            }
          }
        }

        this.cursorX = targetX;
        this.cursorY = targetY;
        if (this.cursorEl) {
          this.cursorEl.style.opacity = '1';
          this.cursorEl.style.transform = `translate3d(${this.cursorX.toFixed(1)}px, ${this.cursorY.toFixed(1)}px, 0)`;
          this.cursorEl.classList.toggle('is-clicking', clicking);
        }

        // Report real command-based progress only when integer percentage changes
        const totalCmds = this.plan.commands.length;
        const pct = Math.min(99, Math.round(((this.cmdIndex + u) / totalCmds) * 100));
        if (pct !== this._lastReportedPct) {
          this._lastReportedPct = pct;
          if (typeof this.onProgress === 'function') {
            this.onProgress(pct, this.cmdIndex + 1, totalCmds);
          }
        }

        if (u >= 1) {
          this.engine?.applyCommandProgress(cmd, 1);
          this.cmdIndex += 1;
          this.cmdElapsedMs = 0;

          if (this.cmdIndex >= this.plan.commands.length) {
            this.sequenceDone = true;
            if (this.calloutEl) this.calloutEl.hidden = true;
            if (this.cursorEl) this.cursorEl.style.opacity = '0';
            if (this.phaseEl) {
              this.phaseEl.textContent = 'Hoàn tất trình diễn 3D · Chuyển sang chế độ tương tác...';
            }
            if (typeof this.onProgress === 'function') {
              this.onProgress(100, totalCmds, totalCmds);
            }
            window.clearTimeout(this._finishTimer);
            this._finishTimer = window.setTimeout(() => {
              if (this.destroyed) return;
              if (typeof this.onSequenceComplete === 'function') {
                this.onSequenceComplete({
                  fastForwarded: false,
                  finalCamera: this.engine?.getCurrentCameraState?.() || null,
                });
              }
            }, 450);
          }
        }
      }

      this.rafId = window.requestAnimationFrame(tick);
    };

    this.rafId = window.requestAnimationFrame(tick);
  }

  resize() {
    if (this.destroyed) return;
    this._refreshLayoutCache();
    this.engine?.resize?.();
  }

  destroy() {
    this.destroyed = true;
    window.cancelAnimationFrame(this.rafId);
    window.clearTimeout(this._noticeTimer);
    window.clearTimeout(this._finishTimer);
    if (this.rootEl && this._onClick) {
      this.rootEl.removeEventListener('click', this._onClick);
      this.rootEl.removeEventListener('pointerover', this._onPointerOver);
      this.rootEl.removeEventListener('pointerout', this._onPointerOut);
    }
    this.engine?.dispose();
    this.engine = null;
  }
}
