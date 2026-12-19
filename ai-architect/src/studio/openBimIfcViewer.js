import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import * as WebIFC from 'web-ifc';

const STRUCTURE_TYPES = new Set([
  'IFCCOLUMN',
  'IFCBEAM',
  'IFCFOOTING',
  'IFCSLAB',
  'IFCMEMBER',
  'IFCREINFORCINGBAR',
  'IFCPILE',
]);

function classifyDiscipline(ifcType) {
  const t = String(ifcType || '').toUpperCase();
  if (STRUCTURE_TYPES.has(t)) return 'structure';
  if (
    t.startsWith('IFCFLOW') ||
    t.startsWith('IFCPIPE') ||
    t.startsWith('IFCDUCT') ||
    t.startsWith('IFCCABLE') ||
    t.startsWith('IFCDISTRIBUTION') ||
    t.startsWith('IFCELECTRIC') ||
    t === 'IFCSANITARYTERMINAL' ||
    t === 'IFCLIGHTFIXTURE'
  ) {
    return 'mep';
  }
  return 'architecture';
}

function escapeHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/**
 * Native OpenBIM IFC4 browser viewer powered by web-ifc (MIT WASM) + Three.js.
 * Renders exact IFC geometry (including OpenCASCADE IfcTriangulatedFaceSet),
 * supports discipline toggles (KT/KC/MEP), clipping section plane, 3D measure,
 * and GlobalId element picking.
 */
export class OpenBimIfcViewer {
  constructor(containerEl, { wasmPath = '/wasm/', onSelectElement = null, onStatus = null } = {}) {
    if (!containerEl) {
      throw new Error('OpenBimIfcViewer requires a valid container element.');
    }
    this.containerEl = containerEl;
    this.wasmPath = wasmPath.endsWith('/') ? wasmPath : `${wasmPath}/`;
    this.onSelectElement = onSelectElement;
    this.onStatus = onStatus;

    this.ifcApi = null;
    this._ifcInitPromise = null;
    this.modelID = -1;
    this.loadedUrl = null;
    this.paused = false;
    this.disposed = false;
    this.rafId = null;

    this.disciplineVisibility = { architecture: true, structure: true, mep: true };
    this.archXrayEnabled = false;
    this.sectionState = { enabled: false, axis: 'y', ratio: 0.55 };
    this.measureMode = false;
    this.measurePoints = [];
    this.lastMeasureMm = null;
    this.selectedMesh = null;
    this.selectedMeta = null;
    this.modelBounds = new THREE.Box3();
    this.meshList = [];
    this.counts = { architecture: 0, structure: 0, mep: 0, triangles: 0 };

    this._initThree();
    this._initHud();
    this._bindEvents();
    this._startLoop();
  }

  _initThree() {
    this.canvasWrap = document.createElement('div');
    this.canvasWrap.className = 'openbim-canvas-wrap';
    this.containerEl.appendChild(this.canvasWrap);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#0d121a');

    const w = Math.max(320, this.containerEl.clientWidth || 800);
    const h = Math.max(240, this.containerEl.clientHeight || 560);

    this.camera = new THREE.PerspectiveCamera(45, w / h, 0.05, 500);
    this.camera.position.set(12, 9, 14);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.localClippingEnabled = true;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.canvasWrap.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxDistance = 200;
    this.controls.minDistance = 0.4;

    const hemi = new THREE.HemisphereLight('#eef4ff', '#2a303a', 1.15);
    this.scene.add(hemi);

    const key = new THREE.DirectionalLight('#fff8eb', 1.45);
    key.position.set(14, 22, 16);
    this.scene.add(key);

    const fill = new THREE.DirectionalLight('#b7d2ff', 0.55);
    fill.position.set(-12, 8, -10);
    this.scene.add(fill);

    this.gridHelper = new THREE.GridHelper(40, 40, '#3a4658', '#1d2532');
    this.gridHelper.position.y = -0.01;
    this.scene.add(this.gridHelper);

    this.modelRoot = new THREE.Group();
    this.modelRoot.name = 'OpenBimModelRoot';
    this.scene.add(this.modelRoot);

    this.groups = {
      architecture: new THREE.Group(),
      structure: new THREE.Group(),
      mep: new THREE.Group(),
    };
    this.groups.architecture.name = 'ifc-architecture';
    this.groups.structure.name = 'ifc-structure';
    this.groups.mep.name = 'ifc-mep';
    this.modelRoot.add(this.groups.architecture, this.groups.structure, this.groups.mep);

    this.measureGroup = new THREE.Group();
    this.measureGroup.name = 'ifc-measure-overlay';
    this.scene.add(this.measureGroup);

    this.raycaster = new THREE.Raycaster();
    this._pointerDownPos = null;
  }

  _initHud() {
    this.hudEl = document.createElement('div');
    this.hudEl.className = 'openbim-hud';
    this.containerEl.appendChild(this.hudEl);
    this._renderHud();
  }

  _renderHud() {
    if (!this.hudEl) return;
    const vis = this.disciplineVisibility;
    const sec = this.sectionState;
    const sel = this.selectedMeta;

    this.hudEl.innerHTML = `
      <div class="openbim-hud-row">
        <span class="openbim-badge-title">OpenBIM IFC4 · web-ifc WASM</span>
        <label class="openbim-chip-toggle ${vis.architecture ? 'is-on' : ''}">
          <input type="checkbox" data-ob-disc="architecture" ${vis.architecture ? 'checked' : ''} />
          <span>KT (${this.counts.architecture})</span>
        </label>
        <label class="openbim-chip-toggle ${vis.structure ? 'is-on' : ''}">
          <input type="checkbox" data-ob-disc="structure" ${vis.structure ? 'checked' : ''} />
          <span>KC (${this.counts.structure})</span>
        </label>
        <label class="openbim-chip-toggle ${vis.mep ? 'is-on' : ''}">
          <input type="checkbox" data-ob-disc="mep" ${vis.mep ? 'checked' : ''} />
          <span>MEP (${this.counts.mep})</span>
        </label>
        <button type="button" class="openbim-tool-btn ${this.archXrayEnabled ? 'is-active' : ''}" data-ob-action="toggle-arch-xray" title="Làm mờ tường/vỏ kiến trúc để thấy kết cấu & điện nước đi ngầm bên trong">
          Bóc lớp ngầm ${this.archXrayEnabled ? 'BẬT' : 'TẮT'}
        </button>
        <button type="button" class="openbim-tool-btn ${sec.enabled ? 'is-active' : ''}" data-ob-action="toggle-section">
          Mặt cắt ${sec.enabled ? 'BẬT' : 'TẮT'}
        </button>
        ${
          sec.enabled
            ? `
          <select class="openbim-axis-select" data-ob-section-axis aria-label="Trục mặt cắt">
            <option value="y" ${sec.axis === 'y' ? 'selected' : ''}>Cao độ Y</option>
            <option value="x" ${sec.axis === 'x' ? 'selected' : ''}>Trục X</option>
            <option value="z" ${sec.axis === 'z' ? 'selected' : ''}>Trục Z</option>
          </select>
          <input type="range" min="0.05" max="0.98" step="0.02" value="${sec.ratio}" class="openbim-section-slider" data-ob-section-ratio />
        `
            : ''
        }
        <button type="button" class="openbim-tool-btn ${this.measureMode ? 'is-active' : ''}" data-ob-action="toggle-measure">
          Đo 3D${this.lastMeasureMm != null ? ` (${(this.lastMeasureMm / 1000).toFixed(2)}m)` : ''}
        </button>
        <button type="button" class="openbim-tool-btn" data-ob-action="fit">Khung hình</button>
      </div>
      ${
        sel
          ? `
        <div class="openbim-selection-pill">
          <strong>${escapeHtml(sel.ifcType)}</strong>
          <span>${escapeHtml(sel.name || 'Không tên')}</span>
          <code>GUID: ${escapeHtml(sel.globalId || String(sel.expressID))}</code>
        </div>
      `
          : ''
      }
    `;
  }

  _bindEvents() {
    this._onHudChange = (e) => {
      const discCb = e.target.closest('[data-ob-disc]');
      if (discCb) {
        const key = discCb.dataset.obDisc;
        this.setDisciplineVisibility({ [key]: Boolean(discCb.checked) });
        return;
      }
      const axisSel = e.target.closest('[data-ob-section-axis]');
      if (axisSel) {
        this.setSectionCut({ enabled: true, axis: axisSel.value, ratio: this.sectionState.ratio });
        return;
      }
      const ratioInput = e.target.closest('[data-ob-section-ratio]');
      if (ratioInput) {
        this.setSectionCut({ enabled: true, axis: this.sectionState.axis, ratio: Number(ratioInput.value) });
      }
    };

    this._onHudClick = (e) => {
      const btn = e.target.closest('[data-ob-action]');
      if (!btn) return;
      const act = btn.dataset.obAction;
      if (act === 'toggle-arch-xray') {
        this.setArchitectureXray(!this.archXrayEnabled);
      } else if (act === 'toggle-section') {
        this.setSectionCut({ enabled: !this.sectionState.enabled, axis: this.sectionState.axis, ratio: this.sectionState.ratio });
      } else if (act === 'toggle-measure') {
        this.setMeasureMode(!this.measureMode);
      } else if (act === 'fit') {
        this.fitCameraToModel();
      }
    };

    this._onPointerDown = (e) => {
      this._pointerDownPos = { x: e.clientX, y: e.clientY };
    };

    this._onPointerUp = (e) => {
      if (!this._pointerDownPos) return;
      const dx = e.clientX - this._pointerDownPos.x;
      const dy = e.clientY - this._pointerDownPos.y;
      this._pointerDownPos = null;
      if (Math.hypot(dx, dy) > 5) return; // Dragged camera
      this._handleViewportClick(e);
    };

    this.hudEl.addEventListener('change', this._onHudChange);
    this.hudEl.addEventListener('click', this._onHudClick);
    this.renderer.domElement.addEventListener('pointerdown', this._onPointerDown);
    this.renderer.domElement.addEventListener('pointerup', this._onPointerUp);

    if (typeof ResizeObserver !== 'undefined') {
      this._resizeObs = new ResizeObserver(() => this.resize());
      this._resizeObs.observe(this.containerEl);
    }
  }

  async _ensureIfcApi() {
    if (this.ifcApi) return this.ifcApi;
    if (!this._ifcInitPromise) {
      this._ifcInitPromise = (async () => {
        const api = new WebIFC.IfcAPI();
        api.SetWasmPath(this.wasmPath, true);
        await api.Init(undefined, true);
        this.ifcApi = api;
        return api;
      })();
    }
    return this._ifcInitPromise;
  }

  async loadIfcUrl(url, { authToken = null } = {}) {
    if (!url || this.disposed) return null;
    this.onStatus?.({ state: 'loading', message: 'Đang nạp tệp OpenBIM IFC4...' });
    const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};
    const resp = await fetch(url, { cache: 'no-store', headers });
    if (!resp.ok) {
      throw new Error(`Không thể tải OpenBIM IFC4 (${resp.status})`);
    }
    const buf = await resp.arrayBuffer();
    this.loadedUrl = url;
    return this.loadIfcBytes(new Uint8Array(buf));
  }

  async loadIfcBytes(uint8Array) {
    if (this.disposed) return null;
    const api = await this._ensureIfcApi();
    if (this.disposed) return null;

    this._clearCurrentModel();

    this.modelID = api.OpenModel(uint8Array, { COORDINATE_TO_ORIGIN: false });
    try {
      api.CreateIfcGuidToExpressIdMapping(this.modelID);
    } catch {
      // Optional mapping
    }

    const materialCache = new Map();
    let triTotal = 0;

    api.StreamAllMeshes(
      this.modelID,
      (flatMesh) => {
        const expressID = flatMesh.expressID;
        let ifcType = 'IFCPRODUCT';
        try {
          const typeCode = api.GetLineType(this.modelID, expressID);
          ifcType = api.GetNameFromTypeCode(typeCode) || 'IFCPRODUCT';
        } catch {
          // Fallback type
        }
        if (ifcType === 'IFCSPACE' || ifcType === 'IFCOPENINGELEMENT') return;

        const discipline = classifyDiscipline(ifcType);
        let globalId = '';
        let elemName = '';
        try {
          const g = api.GetGuidFromExpressId(this.modelID, expressID);
          if (typeof g === 'string') globalId = g;
        } catch {
          // Ignore guid lookup error
        }
        try {
          const line = api.GetLine(this.modelID, expressID, false);
          if (line?.GlobalId?.value && !globalId) globalId = String(line.GlobalId.value);
          if (line?.Name?.value) elemName = String(line.Name.value);
        } catch {
          // Ignore line error
        }

        const geoms = flatMesh.geometries;
        let addedForElement = false;
        for (let i = 0; i < geoms.size(); i++) {
          const placed = geoms.get(i);
          if (placed.geomType !== 0) continue; // Only triangles
          const ifcGeom = api.GetGeometry(this.modelID, placed.geometryExpressID);
          const verts = api.GetVertexArray(ifcGeom.GetVertexData(), ifcGeom.GetVertexDataSize());
          const indices = api.GetIndexArray(ifcGeom.GetIndexData(), ifcGeom.GetIndexDataSize());
          ifcGeom.delete();

          if (!verts.length || !indices.length) continue;

          const vertexCount = Math.floor(verts.length / 6);
          const pos = new Float32Array(vertexCount * 3);
          const norm = new Float32Array(vertexCount * 3);
          for (let v = 0; v < vertexCount; v++) {
            const src = v * 6;
            const dst = v * 3;
            pos[dst] = verts[src];
            pos[dst + 1] = verts[src + 1];
            pos[dst + 2] = verts[src + 2];
            norm[dst] = verts[src + 3];
            norm[dst + 1] = verts[src + 4];
            norm[dst + 2] = verts[src + 5];
          }

          const geometry = new THREE.BufferGeometry();
          geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
          geometry.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
          geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(indices), 1));

          const c = placed.color || { x: 0.85, y: 0.85, z: 0.85, w: 1 };
          const hasAlpha = c.w < 0.99;
          const colorKey = `${c.x.toFixed(2)}_${c.y.toFixed(2)}_${c.z.toFixed(2)}_${c.w.toFixed(2)}`;
          let baseMat = materialCache.get(colorKey);
          if (!baseMat) {
            baseMat = new THREE.MeshStandardMaterial({
              color: new THREE.Color(c.x, c.y, c.z),
              opacity: c.w,
              transparent: hasAlpha,
              roughness: hasAlpha ? 0.16 : 0.62,
              metalness: hasAlpha ? 0.18 : 0.08,
              side: THREE.DoubleSide,
            });
            materialCache.set(colorKey, baseMat);
          }

          const mesh = new THREE.Mesh(geometry, baseMat.clone());
          mesh.applyMatrix4(new THREE.Matrix4().fromArray(placed.flatTransformation));
          mesh.userData = {
            expressID,
            globalId,
            ifcType,
            name: elemName,
            discipline,
            origOpacity: mesh.material.opacity,
            origTransparent: mesh.material.transparent,
            origDepthWrite: mesh.material.depthWrite,
          };
          this.groups[discipline].add(mesh);
          this.meshList.push(mesh);
          triTotal += Math.floor(indices.length / 3);
          addedForElement = true;
        }
        if (addedForElement) {
          this.counts[discipline] += 1;
        }
      },
      true
    );

    this.counts.triangles = triTotal;
    this.modelBounds.setFromObject(this.modelRoot);
    this.setDisciplineVisibility(this.disciplineVisibility);
    if (this.archXrayEnabled) {
      this._applyArchitectureXray();
    }
    if (this.sectionState.enabled) {
      this._applySectionPlane();
    }
    this.fitCameraToModel();
    this._renderHud();

    const summary = this.getSummary();
    this.onStatus?.({ state: 'ready', summary });
    return summary;
  }

  _clearCurrentModel() {
    this._clearSelection();
    this._clearMeasure();
    for (const mesh of this.meshList) {
      mesh.geometry?.dispose();
      mesh.material?.dispose();
    }
    this.meshList = [];
    Object.values(this.groups).forEach((g) => g.clear());
    this.counts = { architecture: 0, structure: 0, mep: 0, triangles: 0 };
    this.modelBounds.makeEmpty();
    if (this.ifcApi && this.modelID >= 0) {
      try {
        this.ifcApi.CloseModel(this.modelID);
      } catch {
        // Ignore close errors
      }
      this.modelID = -1;
    }
  }

  setDisciplineVisibility(patch = {}) {
    this.disciplineVisibility = { ...this.disciplineVisibility, ...patch };
    for (const [k, grp] of Object.entries(this.groups)) {
      grp.visible = this.disciplineVisibility[k] !== false;
    }
    this._renderHud();
  }

  setArchitectureXray(enabled) {
    this.archXrayEnabled = Boolean(enabled);
    this._applyArchitectureXray();
    this._renderHud();
  }

  _applyArchitectureXray() {
    this.groups.architecture.traverse((obj) => {
      if (!obj.isMesh || !obj.material) return;
      if (this.archXrayEnabled) {
        obj.material.transparent = true;
        obj.material.opacity = 0.16;
        obj.material.depthWrite = false;
      } else {
        obj.material.transparent = Boolean(obj.userData?.origTransparent);
        obj.material.opacity = obj.userData?.origOpacity ?? 1;
        obj.material.depthWrite = obj.userData?.origDepthWrite ?? true;
      }
      obj.material.needsUpdate = true;
    });
  }

  setSectionCut({ enabled = false, axis = 'y', ratio = 0.55 } = {}) {
    this.sectionState = {
      enabled: Boolean(enabled),
      axis: ['x', 'y', 'z'].includes(axis) ? axis : 'y',
      ratio: Math.max(0.02, Math.min(0.98, Number(ratio) || 0.55)),
    };
    this._applySectionPlane();
    this._renderHud();
  }

  _applySectionPlane() {
    if (!this.sectionState.enabled || this.modelBounds.isEmpty()) {
      this.renderer.clippingPlanes = [];
      return;
    }
    const { axis, ratio } = this.sectionState;
    const minVal = this.modelBounds.min[axis];
    const maxVal = this.modelBounds.max[axis];
    const cutCoord = minVal + (maxVal - minVal) * ratio;
    const normal = new THREE.Vector3(
      axis === 'x' ? -1 : 0,
      axis === 'y' ? -1 : 0,
      axis === 'z' ? -1 : 0
    );
    const plane = new THREE.Plane(normal, cutCoord);
    this.renderer.clippingPlanes = [plane];
  }

  setMeasureMode(enabled) {
    this.measureMode = Boolean(enabled);
    if (!this.measureMode) {
      this._clearMeasure();
    }
    this._renderHud();
  }

  _clearMeasure() {
    this.measurePoints = [];
    this.lastMeasureMm = null;
    while (this.measureGroup.children.length) {
      const child = this.measureGroup.children[0];
      this.measureGroup.remove(child);
      child.geometry?.dispose();
      child.material?.dispose();
    }
  }

  _handleViewportClick(e) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const ndc = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1
    );
    this.raycaster.setFromCamera(ndc, this.camera);
    const visibleMeshes = this.meshList.filter(
      (m) => m.parent?.visible && !(this.archXrayEnabled && m.userData?.discipline === 'architecture')
    );
    const hits = this.raycaster.intersectObjects(visibleMeshes, false);

    if (!hits.length) {
      if (!this.measureMode) {
        this._clearSelection();
        this._renderHud();
        this.onSelectElement?.(null);
      }
      return;
    }

    const hit = hits[0];
    if (this.measureMode) {
      if (this.measurePoints.length >= 2) {
        this._clearMeasure();
      }
      const pt = hit.point.clone();
      this.measurePoints.push(pt);
      const marker = new THREE.Mesh(
        new THREE.SphereGeometry(0.08, 12, 12),
        new THREE.MeshBasicMaterial({ color: '#f59e0b' })
      );
      marker.position.copy(pt);
      this.measureGroup.add(marker);
      if (this.measurePoints.length === 2) {
        const lineGeo = new THREE.BufferGeometry().setFromPoints(this.measurePoints);
        const line = new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: '#f59e0b' }));
        this.measureGroup.add(line);
        this.lastMeasureMm = Math.round(this.measurePoints[0].distanceTo(this.measurePoints[1]) * 1000);
      }
      this._renderHud();
      return;
    }

    this._selectMesh(hit.object);
  }

  _clearSelection() {
    if (this.selectedMesh?.material?.emissive) {
      this.selectedMesh.material.emissive.setHex(0x000000);
      this.selectedMesh.material.emissiveIntensity = 0;
    }
    this.selectedMesh = null;
    this.selectedMeta = null;
  }

  _selectMesh(mesh) {
    this._clearSelection();
    if (!mesh) return;
    if (mesh.material?.emissive) {
      mesh.material.emissive.setHex(0xd4a853);
      mesh.material.emissiveIntensity = 0.55;
    }
    this.selectedMesh = mesh;
    const ud = mesh.userData || {};
    let properties = null;
    if (this.ifcApi && this.modelID >= 0 && ud.expressID) {
      try {
        properties = this.ifcApi.GetLine(this.modelID, ud.expressID, false);
      } catch {
        properties = null;
      }
    }
    this.selectedMeta = {
      expressID: ud.expressID,
      globalId: ud.globalId || '',
      ifcType: ud.ifcType || 'IFCPRODUCT',
      name: ud.name || '',
      discipline: ud.discipline || 'architecture',
      properties,
    };
    this._renderHud();
    this.onSelectElement?.(this.selectedMeta);
  }

  fitCameraToModel() {
    if (this.modelBounds.isEmpty()) return;
    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    this.modelBounds.getCenter(center);
    this.modelBounds.getSize(size);
    const maxDim = Math.max(4, size.x, size.y, size.z);
    const dist = maxDim * 1.45;
    this.controls.target.copy(center);
    this.camera.position.set(center.x + dist * 0.72, center.y + dist * 0.56, center.z + dist * 0.85);
    this.controls.update();
  }

  setPaused(paused) {
    this.paused = Boolean(paused);
    if (!this.paused) {
      this.resize();
    }
  }

  resize() {
    if (this.disposed || !this.renderer || !this.containerEl) return;
    const w = Math.max(320, this.containerEl.clientWidth || 800);
    const h = Math.max(240, this.containerEl.clientHeight || 560);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  getSummary() {
    return {
      modelID: this.modelID,
      elementsCount: this.counts.architecture + this.counts.structure + this.counts.mep,
      architectureCount: this.counts.architecture,
      structureCount: this.counts.structure,
      mepCount: this.counts.mep,
      triangleCount: this.counts.triangles,
      loadedUrl: this.loadedUrl,
    };
  }

  _startLoop() {
    const tick = () => {
      if (this.disposed) return;
      this.rafId = requestAnimationFrame(tick);
      if (this.paused) return;
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  dispose() {
    this.disposed = true;
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this._resizeObs?.disconnect();
    this.hudEl?.removeEventListener('change', this._onHudChange);
    this.hudEl?.removeEventListener('click', this._onHudClick);
    this.renderer?.domElement?.removeEventListener('pointerdown', this._onPointerDown);
    this.renderer?.domElement?.removeEventListener('pointerup', this._onPointerUp);
    this._clearCurrentModel();
    this.controls?.dispose();
    this.renderer?.dispose();
    this.canvasWrap?.remove();
    this.hudEl?.remove();
  }
}
