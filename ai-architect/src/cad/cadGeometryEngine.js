import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import {
  applyClippingPlaneToGroup,
  loadOptimizedCadFabricGlb,
  setCadFabricGlbXray,
} from '../cadfabric/glbOptimizer.js';
import {
  buildBlueprintElementObject,
  createBlueprintMaterial,
  createBlueprintTexture,
} from '../studio/blueprint3dMeshFactory.js';
import { findMaterialDef, getThreeTextureForMaterial } from '../studio/materialLibrary.js';

/**
 * Real Incremental Three.js CAD Geometry Engine for AI Agent Workspace.
 *
 * - Transparent WebGL over existing Warm Titanium background (never darkens backdrop).
 * - Constructs genuine Three.js geometry command-by-command (Line, Rectangle, Offset, Wall,
 *   real vertical Extrude/Push-Pull per floor, Column, Slab, Door, Window, Stair, Railing,
 *   Roof, Structural Frame, MEP Tube conduits, Interior Furniture, PBR Material application).
 * - Supports Layer visibility, Section Cut plane, Grid toggle, interactive ViewCube camera,
 *   Undo/Redo of executed CAD commands, and real-time 3D->2D screen projection for the AI cursor.
 */

const _projVec = new THREE.Vector3();
const _camGoalPos = new THREE.Vector3();
const _camGoalTarget = new THREE.Vector3();

const isSoftwareGl = (() => {
  try {
    const gl = document.createElement('canvas').getContext('webgl2');
    if (!gl) return true;
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    const param = ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER;
    const gpu = String(gl.getParameter(param) || '');
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(gpu);
  } catch {
    return true;
  }
})();

export const CAD_LAYERS = [
  { id: 'A-SITE', label: 'A-SITE · Ranh giới đất', color: '#F4D9AE' },
  { id: 'A-GRID', label: 'A-GRID · Lưới trục', color: '#C9D3DC' },
  { id: 'A-WALL', label: 'A-WALL · Tường kiến trúc', color: '#F7F5F0' },
  { id: 'A-STRC', label: 'A-STRC · Kết cấu móng cột dầm', color: '#E8B87D' },
  { id: 'A-OPEN', label: 'A-OPEN · Cửa đi & cửa sổ', color: '#9AD0EC' },
  { id: 'A-ARCH', label: 'A-ARCH · Thang & lan can', color: '#E5CFA8' },
  { id: 'A-ROOF', label: 'A-ROOF · Mái công trình', color: '#95A2AE' },
  { id: 'A-FURN', label: 'A-FURN · Nội thất', color: '#D8B388' },
  { id: 'A-MEP', label: 'A-MEP · Điện nước HVAC', color: '#7ED4A8' },
  { id: 'A-ANNO', label: 'A-ANNO · Kích thước & Hatch', color: '#F5DDB4' },
];

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function easeOutCubic(t) {
  return 1 - Math.pow(1 - clamp(t, 0, 1), 3);
}

export class CadGeometryEngine {
  constructor(containerEl, callbacks = {}) {
    this.container = containerEl;
    this.callbacks = callbacks;
    this.disposed = false;
    this.frameId = 0;
    this.clock = new THREE.Clock();

    this.layerGroups = new Map();
    this.layerVisibility = {};
    this.commandEntities = new Map(); // cmdId -> { group, layer, animFn, cmd }
    this.activeCommandWorldPos = new Map(); // cmdId -> [x, y, z]
    this.executedOrder = [];
    this.undoneStack = [];
    this.materialTargets = {
      walls: [],
      facade: [],
      roof: [],
      mainDoor: [],
      windows: [],
      balcony: [],
      railing: [],
      gateFence: [],
      garden: [],
    };

    this.gridVisible = true;
    this.sectionEnabled = false;
    this.sectionPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 100);
    this.buildRevealPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 100);
    this.sovereignGlbHolder = null;
    this.sovereignGlbBounds = null;
    this.sovereignGlbUrl = '';
    this.sovereignGlbReady = false;
    this.sovereignGlbFailed = false;
    this.sovereignGlbStartTs = 0;
    this.sovereignScanMesh = null;
    this._bpTexCache = new Map();
    this.cameraGoalActive = false;
    this.orbitAngleOffset = 0;
    this.autoInspectOrbit = false;
    this.elapsedWave = 0;

    this._initScene();
    this._initLights();
    this._initTechnicalGridAndAxes();
    this._initLayers();
    this._startLoop();
  }

  _initScene() {
    const w = Math.max(320, this.container.clientWidth || 720);
    const h = Math.max(260, this.container.clientHeight || 480);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(40, w / h, 0.2, 260);
    this.camera.position.set(0.01, 26, 0.01);

    this.renderer = new THREE.WebGLRenderer({
      antialias: !isSoftwareGl,
      alpha: true,
      powerPreference: 'high-performance',
    });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(isSoftwareGl ? 1 : Math.min(window.devicePixelRatio, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    this.renderer.shadowMap.enabled = !isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.localClippingEnabled = true;
    this.renderer.setClearColor(0x000000, 0);

    this.maxAnisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy() || 4);

    // Match House3DEngine daylight sky dome PMREM for identical PBR colors
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const envScene = new THREE.Scene();
    const domeCanvas = document.createElement('canvas');
    domeCanvas.width = 128;
    domeCanvas.height = 64;
    const dCtx = domeCanvas.getContext('2d');
    if (dCtx) {
      const g = dCtx.createLinearGradient(0, 0, 0, 64);
      g.addColorStop(0.0, '#9EC7EB');
      g.addColorStop(0.48, '#F3ECE2');
      g.addColorStop(0.54, '#7E7972');
      g.addColorStop(1.0, '#7E7972');
      dCtx.fillStyle = g;
      dCtx.fillRect(0, 0, 128, 64);
      dCtx.fillStyle = '#FFF4DC';
      dCtx.beginPath();
      dCtx.arc(92, 22, 6, 0, Math.PI * 2);
      dCtx.fill();
    }
    const dTex = new THREE.CanvasTexture(domeCanvas);
    dTex.colorSpace = THREE.SRGBColorSpace;
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(20, 16, 12),
      new THREE.MeshBasicMaterial({ map: dTex, side: THREE.BackSide })
    );
    envScene.add(dome);
    this.envRT = pmrem.fromScene(envScene, 0.04);
    dome.geometry.dispose();
    dome.material.dispose();
    dTex.dispose();
    this.scene.environment = this.envRT.texture;
    pmrem.dispose();

    const dom = this.renderer.domElement;
    dom.className = 'cad-webgl-canvas';
    dom.style.display = 'block';
    dom.style.width = '100%';
    dom.style.height = '100%';
    this.container.innerHTML = '';
    this.container.appendChild(dom);

    this.controls = new OrbitControls(this.camera, dom);
    this.controls.enableDamping = !isSoftwareGl;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 5;
    this.controls.maxDistance = 56;
    this.controls.target.set(0, 1.5, 0);
    this.controls.update();

    this.controls.addEventListener('start', () => {
      this.cameraGoalActive = false;
      this.autoInspectOrbit = false;
    });

    this._onContextLost = (e) => {
      e.preventDefault();
      window.cancelAnimationFrame(this.frameId);
      window.clearTimeout(this.frameId);
    };
    this._onContextRestored = () => {
      if (!this.disposed) this._startLoop();
    };
    dom.addEventListener('webglcontextlost', this._onContextLost, false);
    dom.addEventListener('webglcontextrestored', this._onContextRestored, false);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
  }

  _initLights() {
    this.hemiLight = new THREE.HemisphereLight(0xdce6f2, 0x8e8378, 1.05);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xfff1dc, 2.2);
    this.keyLight.position.set(16, 24, 14);
    this.keyLight.castShadow = !isSoftwareGl;
    if (!isSoftwareGl) {
      this.keyLight.shadow.mapSize.set(512, 512);
      this.keyLight.shadow.camera.left = -18;
      this.keyLight.shadow.camera.right = 18;
      this.keyLight.shadow.camera.top = 18;
      this.keyLight.shadow.camera.bottom = -18;
      this.keyLight.shadow.bias = -0.0005;
      this.keyLight.shadow.normalBias = 0.02;
    }
    this.scene.add(this.keyLight);

    this.rimLight = new THREE.DirectionalLight(0xf4d9ae, 0.95);
    this.rimLight.position.set(-14, 12, -16);
    this.scene.add(this.rimLight);
  }

  _initTechnicalGridAndAxes() {
    this.helpersGroup = new THREE.Group();
    this.scene.add(this.helpersGroup);

    // Subtle slow-moving soft champagne ambient wave plane BELOW the technical grid
    const waveCanvas = document.createElement('canvas');
    waveCanvas.width = 256;
    waveCanvas.height = 256;
    const ctx = waveCanvas.getContext('2d');
    const grad = ctx.createRadialGradient(128, 128, 12, 128, 128, 124);
    grad.addColorStop(0, 'rgba(244, 217, 174, 0.24)');
    grad.addColorStop(0.5, 'rgba(244, 217, 174, 0.09)');
    grad.addColorStop(1, 'rgba(244, 217, 174, 0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 256, 256);

    const waveTex = new THREE.CanvasTexture(waveCanvas);
    waveTex.colorSpace = THREE.SRGBColorSpace;
    const waveMat = new THREE.MeshBasicMaterial({
      map: waveTex,
      transparent: true,
      depthWrite: false,
      opacity: 0.72,
    });
    this.underGridWave = new THREE.Mesh(new THREE.PlaneGeometry(34, 34), waveMat);
    this.underGridWave.rotation.x = -Math.PI / 2;
    this.underGridWave.position.y = -0.06;
    this.helpersGroup.add(this.underGridWave);

    // Fine CAD technical coordinate grid (1m minor / 5m major)
    this.gridMinor = new THREE.GridHelper(32, 32, 0xf4d9ae, 0xcad3dc);
    this.gridMinor.position.y = -0.02;
    this.gridMinor.material.opacity = 0.22;
    this.gridMinor.material.transparent = true;
    this.gridMinor.material.depthWrite = false;
    this.helpersGroup.add(this.gridMinor);

    // Crisp X (Red), Y (Green - architectural depth), Z (Blue - elevation) technical CAD axes
    this.axesGroup = new THREE.Group();
    this.axesGroup.position.set(0, 0.01, 0);
    const makeAxis = (to, color) => {
      const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), to]);
      const mat = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.85 });
      return new THREE.Line(geo, mat);
    };
    this.axesGroup.add(makeAxis(new THREE.Vector3(14, 0, 0), 0xe87a72)); // X
    this.axesGroup.add(makeAxis(new THREE.Vector3(0, 0, 14), 0x7ed4a8)); // Y (Plan depth)
    this.axesGroup.add(makeAxis(new THREE.Vector3(0, 11, 0), 0x7fb8f0)); // Z (Height)
    this.helpersGroup.add(this.axesGroup);

    // Subtle shadow catcher ground plane
    const shadowMat = new THREE.ShadowMaterial({ opacity: 0.18 });
    const shadowPlane = new THREE.Mesh(new THREE.PlaneGeometry(36, 36), shadowMat);
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.y = -0.01;
    shadowPlane.receiveShadow = true;
    this.scene.add(shadowPlane);
  }

  _initLayers() {
    this.modelRoot = new THREE.Group();
    this.scene.add(this.modelRoot);

    CAD_LAYERS.forEach((layer) => {
      const grp = new THREE.Group();
      grp.name = layer.id;
      this.layerGroups.set(layer.id, grp);
      this.layerVisibility[layer.id] = true;
      this.modelRoot.add(grp);
    });
  }

  resetScene() {
    this.commandEntities.forEach((entry) => {
      this._disposeObject3D(entry.group);
      entry.group.parent?.remove(entry.group);
    });
    this.commandEntities.clear();
    this.activeCommandWorldPos.clear();
    this.executedOrder = [];
    this.undoneStack = [];
    this.materialTargets = {
      walls: [],
      facade: [],
      roof: [],
      mainDoor: [],
      windows: [],
      balcony: [],
      railing: [],
      gateFence: [],
      garden: [],
    };
    this.sectionEnabled = false;
    this.sectionPlane.constant = 100;
    this.buildRevealPlane.constant = 100;
    if (this.sovereignGlbHolder) {
      this.sovereignGlbHolder.parent?.remove(this.sovereignGlbHolder);
      this.sovereignGlbHolder = null;
    }
    if (this.sovereignScanMesh) {
      this.sovereignScanMesh.parent?.remove(this.sovereignScanMesh);
      this.sovereignScanMesh.geometry?.dispose?.();
      this.sovereignScanMesh.material?.dispose?.();
      this.sovereignScanMesh = null;
    }
    this.sovereignGlbBounds = null;
    this.sovereignGlbUrl = '';
    this.sovereignGlbReady = false;
    this.sovereignGlbFailed = false;
    this.sovereignGlbStartTs = 0;
    this.autoInspectOrbit = false;
  }

  preloadSovereignGlb(glbUrl, { siteW = 5, siteL = 18 } = {}) {
    if (!glbUrl) return;
    if (this.sovereignGlbUrl === glbUrl && (this.sovereignGlbHolder || this.sovereignGlbReady)) {
      return;
    }
    this.sovereignGlbUrl = glbUrl;
    this.sovereignGlbReady = false;
    this.sovereignGlbFailed = false;
    this.sovereignGlbStartTs = performance.now();
    this.buildRevealPlane.constant = -0.35;

    if (this.sovereignGlbHolder) {
      this.sovereignGlbHolder.parent?.remove(this.sovereignGlbHolder);
      this.sovereignGlbHolder = null;
    }
    const holder = new THREE.Group();
    holder.name = 'CadSovereignGlbHolder';
    holder.visible = false;
    (this.modelRoot || this.scene).add(holder);
    this.sovereignGlbHolder = holder;

    loadOptimizedCadFabricGlb(glbUrl, { siteW, siteL })
      .then((result) => {
        if (this.disposed || this.sovereignGlbHolder !== holder) return;
        applyClippingPlaneToGroup(result.scene, [this.sectionPlane, this.buildRevealPlane]);
        holder.add(result.scene);
        this.sovereignGlbBounds = result.bounds || null;

        const bSize = result.bounds?.size || { x: siteW, y: 11.6, z: siteL };
        if (!this.sovereignScanMesh) {
          const scanGeo = new THREE.PlaneGeometry(Math.max(6, (bSize.x || 5) + 2.2), Math.max(8, (bSize.z || 12) + 2.4));
          const scanMat = new THREE.MeshBasicMaterial({
            color: 0xf4d9ae,
            transparent: true,
            opacity: 0.0,
            side: THREE.DoubleSide,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
          });
          const scanMesh = new THREE.Mesh(scanGeo, scanMat);
          scanMesh.rotation.x = -Math.PI / 2;
          scanMesh.visible = false;
          (this.modelRoot || this.scene).add(scanMesh);
          this.sovereignScanMesh = scanMesh;
        }

        holder.visible = true;
        this.sovereignGlbReady = true;
      })
      .catch((err) => {
        console.error('[CAD Sovereign GLB]', glbUrl, err);
        if (this.sovereignGlbHolder === holder) {
          this.sovereignGlbFailed = true;
        }
      });
  }

  isWaitingForAsyncAsset(cmd) {
    if (!cmd || cmd.op !== 'revealSovereignGlbPhase') return false;
    if (this.sovereignGlbReady || this.sovereignGlbFailed) return false;
    return (performance.now() - (this.sovereignGlbStartTs || 0)) < 12000;
  }

  getCurrentCameraState() {
    if (!this.camera || !this.controls) return null;
    return {
      pos: this.camera.position.clone(),
      target: this.controls.target.clone(),
    };
  }

  _disposeObject3D(obj) {
    obj.traverse((child) => {
      if (child.geometry) child.geometry.dispose();
      if (child.material) {
        if (Array.isArray(child.material)) child.material.forEach((m) => m.dispose());
        else child.material.dispose();
      }
    });
  }

  setGridVisible(visible) {
    this.gridVisible = Boolean(visible);
    if (this.gridMinor) this.gridMinor.visible = this.gridVisible;
  }

  setLayerVisible(layerId, visible) {
    const grp = this.layerGroups.get(layerId);
    if (!grp) return;
    this.layerVisibility[layerId] = Boolean(visible);
    grp.visible = Boolean(visible);
  }

  setSectionCut(enabled, offset = 0.2) {
    this.sectionEnabled = Boolean(enabled);
    this.sectionPlane.constant = this.sectionEnabled ? offset : 100;
  }

  setCameraPreset(preset, instant = false) {
    const presets = {
      topPlan: { pos: [0.01, 25.5, 0.01], target: [0, 0, 0] },
      isoBuild: { pos: [14.5, 11.5, 15.5], target: [0, 2.2, 0] },
      isoBuildHigh: { pos: [17.5, 13.8, 19.5], target: [0, 5.6, 0] },
      frontFocus: { pos: [3.2, 6.8, 20.5], target: [0, 5.4, 1.0] },
      sideAngle: { pos: [19.5, 10.2, 9.5], target: [0, 5.4, 0] },
      isoFront: { pos: [16.5, 11.2, 19.5], target: [0, 5.4, 0.5] },
      isoOverview: { pos: [18.5, 15.5, 19.5], target: [0, 5.8, 0] },
      rearOrbit: { pos: [-16.5, 12.2, -16.5], target: [0, 5.4, 0] },
      isoFinal: { pos: [17.5, 11.6, 20.0], target: [0, 5.8, 0.4] },
      interiorCutaway: { pos: [9.5, 8.8, 10.5], target: [0, 1.4, 0] },
      front: { pos: [0, 5.5, 19.5], target: [0, 4.2, 0] },
      right: { pos: [19.5, 5.5, 0], target: [0, 4.2, 0] },
      back: { pos: [0, 5.5, -19.5], target: [0, 4.2, 0] },
      left: { pos: [-19.5, 5.5, 0], target: [0, 4.2, 0] },
      top: { pos: [0.01, 27, 0.01], target: [0, 0, 0] },
      iso: { pos: [14.2, 10.5, 16.0], target: [0, 4.0, 0] },
    };
    const cfg = presets[preset] || presets.iso;
    _camGoalPos.set(...cfg.pos);
    _camGoalTarget.set(...cfg.target);

    if (instant) {
      this.camera.position.copy(_camGoalPos);
      this.controls.target.copy(_camGoalTarget);
      this.controls.update();
      this.cameraGoalActive = false;
    } else {
      this.cameraGoalActive = true;
    }
  }

  setCameraGoal(posArr, targetArr, instant = false) {
    if (!Array.isArray(posArr) || !Array.isArray(targetArr)) return;
    this.autoInspectOrbit = false;
    _camGoalPos.set(Number(posArr[0]) || 0, Number(posArr[1]) || 8, Number(posArr[2]) || 14);
    _camGoalTarget.set(Number(targetArr[0]) || 0, Number(targetArr[1]) || 1, Number(targetArr[2]) || 0);
    if (instant) {
      this.camera.position.copy(_camGoalPos);
      this.controls.target.copy(_camGoalTarget);
      this.controls.update();
      this.cameraGoalActive = false;
    } else {
      this.cameraGoalActive = true;
    }
  }

  getActiveWorldPoint(cmdId) {
    return this.activeCommandWorldPos.get(cmdId) || null;
  }

  /**
   * Projects a 3D world coordinate [x, y, z] into pixel coordinates relative to the WebGL container.
   */
  projectWorldToScreen(worldArr) {
    if (!worldArr || !this.container) return { x: 200, y: 200 };
    _projVec.set(worldArr[0] || 0, worldArr[1] || 0, worldArr[2] || 0);
    _projVec.project(this.camera);
    const w = this.container.clientWidth || 720;
    const h = this.container.clientHeight || 480;
    return {
      x: (_projVec.x * 0.5 + 0.5) * w,
      y: (-_projVec.y * 0.5 + 0.5) * h,
    };
  }

  /**
   * Helper: creates a crisp Three.js line polyline that progressively draws as t grows 0..1.
   */
  _createProgressivePolyline(pointsVec3, colorHex, opacity = 0.92) {
    const totalSegs = Math.max(1, pointsVec3.length - 1);
    const densePts = [];
    const subSteps = 12;
    for (let i = 0; i < totalSegs; i += 1) {
      const a = pointsVec3[i];
      const b = pointsVec3[i + 1];
      for (let s = 0; s < subSteps; s += 1) {
        const f = s / subSteps;
        densePts.push(new THREE.Vector3().lerpVectors(a, b, f));
      }
    }
    densePts.push(pointsVec3[pointsVec3.length - 1].clone());

    const geo = new THREE.BufferGeometry().setFromPoints(densePts);
    geo.setDrawRange(0, 0);
    const mat = new THREE.LineBasicMaterial({ color: colorHex, transparent: true, opacity });
    const line = new THREE.Line(geo, mat);
    line.userData.totalVertices = densePts.length;
    return line;
  }

  _updateLineProgress(line, t) {
    const total = line.userData.totalVertices || 0;
    const count = Math.max(2, Math.round(total * clamp(t, 0, 1)));
    line.geometry.setDrawRange(0, t <= 0.001 ? 0 : count);
  }

  _makeStdMat(colorHex, roughness = 0.72, metalness = 0.05, extra = {}) {
    return new THREE.MeshStandardMaterial({
      color: colorHex,
      roughness,
      metalness,
      clippingPlanes: [this.sectionPlane],
      ...extra,
    });
  }

  _makeClayWallMat() {
    return this._makeStdMat(0xeae6df, 0.82, 0.02);
  }

  /**
   * Executes or updates a structured CAD command with progress `t` in [0, 1].
   * Creates real Three.js entities the first time the command runs, then smoothly animates
   * real geometry growth (line drawRange, real vertical extrusion, opening assembly, PBR swap).
   */
  applyCommandProgress(cmd, t) {
    const progress = clamp(t, 0, 1);
    let entry = this.commandEntities.get(cmd.id);

    if (!entry) {
      entry = this._instantiateCommand(cmd);
      this.commandEntities.set(cmd.id, entry);
      if (!this.executedOrder.includes(cmd.id)) {
        this.executedOrder.push(cmd.id);
      }
      this.undoneStack = [];
    }

    if (typeof entry.animFn === 'function') {
      entry.animFn(progress);
    }
  }

  undoLastCommand() {
    if (this.executedOrder.length === 0) return null;
    const cmdId = this.executedOrder.pop();
    const entry = this.commandEntities.get(cmdId);
    if (entry) {
      entry.group.visible = false;
      this.undoneStack.push(cmdId);
      return entry.cmd;
    }
    return null;
  }

  redoLastCommand() {
    if (this.undoneStack.length === 0) return null;
    const cmdId = this.undoneStack.pop();
    const entry = this.commandEntities.get(cmdId);
    if (entry) {
      entry.group.visible = true;
      this.executedOrder.push(cmdId);
      return entry.cmd;
    }
    return null;
  }

  _instantiateCommand(cmd) {
    const layerGrp = this.layerGroups.get(cmd.layer) || this.layerGroups.get('A-WALL');
    const group = new THREE.Group();
    group.name = cmd.id;
    layerGrp.add(group);

    const p = cmd.params || {};
    let animFn = () => {};

    switch (cmd.op) {
      case 'drawSiteBoundary': {
        const hw = (p.width || 5) / 2;
        const hl = (p.length || 20) / 2;
        const line = this._createProgressivePolyline(
          [
            new THREE.Vector3(-hw, 0.03, -hl),
            new THREE.Vector3(hw, 0.03, -hl),
            new THREE.Vector3(hw, 0.03, hl),
            new THREE.Vector3(-hw, 0.03, hl),
            new THREE.Vector3(-hw, 0.03, -hl),
          ],
          0xf4d9ae,
          0.95
        );
        group.add(line);
        animFn = (t) => this._updateLineProgress(line, t);
        break;
      }

      case 'addSiteDimensions': {
        const hw = ((p.widthMm || 5000) / 1000) / 2;
        const hl = ((p.lengthMm || 20000) / 1000) / 2;
        const dimFront = this._createProgressivePolyline(
          [
            new THREE.Vector3(-hw, 0.04, hl + 0.15),
            new THREE.Vector3(-hw, 0.04, hl + 0.72),
            new THREE.Vector3(hw, 0.04, hl + 0.72),
            new THREE.Vector3(hw, 0.04, hl + 0.15),
          ],
          0xf5ddb4,
          0.8
        );
        const dimSide = this._createProgressivePolyline(
          [
            new THREE.Vector3(hw + 0.15, 0.04, -hl),
            new THREE.Vector3(hw + 0.72, 0.04, -hl),
            new THREE.Vector3(hw + 0.72, 0.04, hl),
            new THREE.Vector3(hw + 0.15, 0.04, hl),
          ],
          0xf5ddb4,
          0.8
        );
        group.add(dimFront, dimSide);
        animFn = (t) => {
          this._updateLineProgress(dimFront, clamp(t * 1.4, 0, 1));
          this._updateLineProgress(dimSide, clamp((t - 0.3) * 1.45, 0, 1));
        };
        break;
      }

      case 'drawAxisGrid': {
        const hw = (p.bldgW || 4.6) / 2;
        const hl = (p.bldgL || 13.6) / 2;
        const lines = [];
        [-hw, 0, hw].forEach((x) => {
          const l = this._createProgressivePolyline(
            [new THREE.Vector3(x, 0.025, -hl - 1.2), new THREE.Vector3(x, 0.025, hl + 1.2)],
            0xd5dde5,
            0.55
          );
          lines.push(l);
          group.add(l);
        });
        [-hl, -hl * 0.33, hl * 0.33, hl].forEach((z) => {
          const l = this._createProgressivePolyline(
            [new THREE.Vector3(-hw - 1.2, 0.025, z), new THREE.Vector3(hw + 1.2, 0.025, z)],
            0xd5dde5,
            0.55
          );
          lines.push(l);
          group.add(l);
        });
        animFn = (t) => {
          lines.forEach((l, idx) => {
            const start = idx / lines.length;
            this._updateLineProgress(l, clamp((t - start * 0.5) * 2, 0, 1));
          });
        };
        break;
      }

      case 'drawBuildFootprint': {
        const hw = (p.bldgW || 4.6) / 2;
        const hl = (p.bldgL || 13.6) / 2;
        const line = this._createProgressivePolyline(
          [
            new THREE.Vector3(-hw, 0.04, -hl),
            new THREE.Vector3(hw, 0.04, -hl),
            new THREE.Vector3(hw, 0.04, hl),
            new THREE.Vector3(-hw, 0.04, hl),
            new THREE.Vector3(-hw, 0.04, -hl),
          ],
          0xf7f5f0,
          0.95
        );
        group.add(line);
        animFn = (t) => this._updateLineProgress(line, t);
        break;
      }

      case 'offsetWallThickness': {
        const hw = (p.bldgW || 4.6) / 2 - (p.wallT || 0.2);
        const hl = (p.bldgL || 13.6) / 2 - (p.wallT || 0.2);
        const line = this._createProgressivePolyline(
          [
            new THREE.Vector3(-hw, 0.045, -hl),
            new THREE.Vector3(hw, 0.045, -hl),
            new THREE.Vector3(hw, 0.045, hl),
            new THREE.Vector3(-hw, 0.045, hl),
            new THREE.Vector3(-hw, 0.045, -hl),
          ],
          0xf4d9ae,
          0.92
        );
        group.add(line);
        animFn = (t) => this._updateLineProgress(line, t);
        break;
      }

      case 'drawInteriorPartitions': {
        const hw = (p.bldgW || 4.6) / 2 - (p.wallT || 0.2);
        const hl = (p.bldgL || 13.6) / 2 - (p.wallT || 0.2);
        const parts = [
          this._createProgressivePolyline([new THREE.Vector3(-hw, 0.045, hl * 0.22), new THREE.Vector3(hw * 0.28, 0.045, hl * 0.22)], 0xf7f5f0, 0.88),
          this._createProgressivePolyline([new THREE.Vector3(-hw, 0.045, -hl * 0.24), new THREE.Vector3(hw, 0.045, -hl * 0.24)], 0xf7f5f0, 0.88),
          this._createProgressivePolyline([new THREE.Vector3(0, 0.045, -hl * 0.24), new THREE.Vector3(0, 0.045, -hl)], 0xf7f5f0, 0.88),
          this._createProgressivePolyline([new THREE.Vector3(-hw, 0.045, -hl * 0.04), new THREE.Vector3(-hw * 0.1, 0.045, -hl * 0.04)], 0xf4d9ae, 0.85),
        ];
        parts.forEach((l) => group.add(l));
        animFn = (t) => {
          parts.forEach((l, i) => {
            this._updateLineProgress(l, clamp((t - i * 0.18) * 1.8, 0, 1));
          });
        };
        break;
      }

      case 'markOpeningsPlan': {
        const hw = (p.bldgW || 4.6) / 2;
        const hl = (p.bldgL || 13.6) / 2;
        // Door swing arc at main entrance
        const arcPts = [];
        for (let i = 0; i <= 18; i += 1) {
          const ang = (i / 18) * (Math.PI / 2);
          arcPts.push(new THREE.Vector3(-0.9 + Math.cos(ang) * 1.1, 0.05, hl - Math.sin(ang) * 1.1));
        }
        const arcLine = this._createProgressivePolyline(arcPts, 0x9ad0ec, 0.92);
        group.add(arcLine);

        // Stair steps in 2D plan
        const stairLines = [];
        for (let s = 0; s < 8; s += 1) {
          const z = -hl * 0.22 + s * 0.3;
          const sl = this._createProgressivePolyline(
            [new THREE.Vector3(-hw + 0.25, 0.05, z), new THREE.Vector3(-hw + 1.35, 0.05, z)],
            0xf4d9ae,
            0.8
          );
          stairLines.push(sl);
          group.add(sl);
        }
        animFn = (t) => {
          this._updateLineProgress(arcLine, clamp(t * 1.6, 0, 1));
          stairLines.forEach((sl, idx) => {
            this._updateLineProgress(sl, clamp((t - 0.25 - idx * 0.06) * 3, 0, 1));
          });
        };
        break;
      }

      case 'hatchFloorZones': {
        const hw = (p.bldgW || 4.6) / 2 - 0.25;
        const hl = (p.bldgL || 13.6) / 2 - 0.25;
        const lines = [];
        for (let i = -4; i <= 4; i += 1) {
          const z1 = clamp(i * 1.4 - hw, -hl, hl);
          const z2 = clamp(i * 1.4 + hw, -hl, hl);
          const l = this._createProgressivePolyline(
            [new THREE.Vector3(-hw, 0.032, z1), new THREE.Vector3(hw, 0.032, z2)],
            0xf4d9ae,
            0.22
          );
          lines.push(l);
          group.add(l);
        }
        animFn = (t) => {
          lines.forEach((l, i) => this._updateLineProgress(l, clamp((t - i * 0.07) * 2.4, 0, 1)));
        };
        break;
      }

      case 'extrudeFloorWalls': {
        // REAL VERTICAL EXTRUSION FROM PLAN FOOTPRINT (zero clipping-plane tricks!)
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const wt = p.wallT || 0.2;
        const fh = p.height || 3.4;
        const baseY = p.baseY || 0;
        const hw = bw / 2;
        const hl = bl / 2;

        const wallPivot = new THREE.Group();
        wallPivot.position.y = baseY;
        group.add(wallPivot);

        const wallMat = this._makeClayWallMat();
        const facadeMat = this._makeStdMat(0xdcd6cc, 0.72, 0.04);

        const addBox = (w, h, d, x, y, z, mat, targetKey) => {
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
          mesh.position.set(x, y, z);
          mesh.castShadow = !isSoftwareGl;
          mesh.receiveShadow = true;
          wallPivot.add(mesh);
          if (targetKey && this.materialTargets[targetKey]) {
            this.materialTargets[targetKey].push(mesh);
          }
          return mesh;
        };

        // Left, Right, Rear full structural walls
        addBox(wt, fh, bl, -hw + wt / 2, fh / 2, 0, wallMat, 'walls');
        addBox(wt, fh, bl, hw - wt / 2, fh / 2, 0, wallMat, 'walls');
        addBox(bw, fh, wt, 0, fh / 2, -hl + wt / 2, wallMat, 'walls');

        // Front architectural facade piers + spandrel (leaves real window/door openings!)
        const pierW = bw * 0.18;
        addBox(pierW, fh, wt * 1.4, -hw + pierW / 2, fh / 2, hl - wt / 2, facadeMat, 'facade');
        addBox(pierW, fh, wt * 1.4, hw - pierW / 2, fh / 2, hl - wt / 2, facadeMat, 'facade');
        addBox(bw, fh * 0.22, wt * 1.4, 0, fh * 0.89, hl - wt / 2, facadeMat, 'facade');
        if (p.level > 0) {
          addBox(bw * 0.68, fh * 0.24, wt * 1.2, 0, fh * 0.12, hl - wt / 2, facadeMat, 'facade');
        }

        // Crisp architectural edges outlining the extruded volume
        const edgeGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(bw, fh, bl));
        const edgeLine = new THREE.LineSegments(
          edgeGeo,
          new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.42 })
        );
        edgeLine.position.set(0, fh / 2, 0);
        wallPivot.add(edgeLine);

        wallPivot.scale.y = 0.01;
        animFn = (t) => {
          wallPivot.scale.y = Math.max(0.01, easeOutCubic(t));
        };
        break;
      }

      case 'buildFloorStructure': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const baseY = p.baseY || 0;
        const topY = p.topY || 3.4;
        const balcD = p.balconyDepth || 1.15;
        const hw = bw / 2;
        const hl = bl / 2;

        const slabMat = this._makeStdMat(0xc8c3ba, 0.78, 0.06);
        const colMat = this._makeStdMat(0xd4c2ad, 0.62, 0.08);

        // 4 structural corner columns
        const colGroup = new THREE.Group();
        [
          [-hw + 0.18, -hl + 0.18],
          [hw - 0.18, -hl + 0.18],
          [-hw + 0.18, hl - 0.18],
          [hw - 0.18, hl - 0.18],
        ].forEach(([cx, cz]) => {
          const col = new THREE.Mesh(new THREE.BoxGeometry(0.26, topY - baseY, 0.26), colMat);
          col.position.set(cx, baseY + (topY - baseY) / 2, cz);
          colGroup.add(col);
        });
        group.add(colGroup);

        // Floor slab + cantilevered front balcony
        const slab = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.12, 0.18, bl + balcD), slabMat);
        slab.position.set(0, topY + 0.06, balcD / 2);
        slab.castShadow = !isSoftwareGl;
        slab.receiveShadow = true;
        group.add(slab);
        this.materialTargets.facade.push(slab);

        slab.scale.set(0.05, 1, 0.05);
        animFn = (t) => {
          const e = easeOutCubic(t);
          slab.scale.set(Math.max(0.05, e), 1, Math.max(0.05, e));
        };
        break;
      }

      case 'installDoors': {
        const bl = p.bldgL || 13.6;
        const doorW = Math.min((p.bldgW || 4.6) * 0.6, p.doorW || 2.5);
        const doorH = p.doorH || 2.55;
        const hl = bl / 2;

        const doorGrp = new THREE.Group();
        doorGrp.position.set(0, 0, hl + 0.02);
        const frameMat = this._makeStdMat(0x3f4750, 0.35, 0.65);
        const leafMat = this._makeStdMat(0x8a6548, 0.46, 0.08);
        const glassMat = this._makeStdMat(0x9dc2d6, 0.12, 0.18, { transparent: true, opacity: 0.56 });

        const topBar = new THREE.Mesh(new THREE.BoxGeometry(doorW, 0.1, 0.14), frameMat);
        topBar.position.set(0, doorH, 0);
        const leftBar = new THREE.Mesh(new THREE.BoxGeometry(0.1, doorH, 0.14), frameMat);
        leftBar.position.set(-doorW / 2, doorH / 2, 0);
        const rightBar = new THREE.Mesh(new THREE.BoxGeometry(0.1, doorH, 0.14), frameMat);
        rightBar.position.set(doorW / 2, doorH / 2, 0);
        const glassPane = new THREE.Mesh(new THREE.BoxGeometry(doorW - 0.24, doorH - 0.14, 0.05), glassMat);
        glassPane.position.set(0, doorH / 2, 0);
        const woodSide = new THREE.Mesh(new THREE.BoxGeometry(0.32, doorH - 0.1, 0.08), leafMat);
        woodSide.position.set(-doorW * 0.36, doorH / 2, 0.02);

        doorGrp.add(topBar, leftBar, rightBar, glassPane, woodSide);
        this.materialTargets.windows.push(glassPane);
        group.add(doorGrp);

        doorGrp.scale.set(1, 0.05, 1);
        animFn = (t) => {
          doorGrp.scale.y = Math.max(0.05, easeOutCubic(t));
        };
        break;
      }

      case 'installWindows': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const hl = bl / 2;

        const winGroup = new THREE.Group();
        const mullionMat = this._makeStdMat(0x414a54, 0.32, 0.68);
        const glassMat = this._makeStdMat(0xa8cbe0, 0.1, 0.22, { transparent: true, opacity: 0.52 });

        for (let lv = 1; lv < floors; lv += 1) {
          const yMid = lv * fh + fh * 0.54;
          const winW = bw * 0.62;
          const winH = fh * 0.6;
          const pane = new THREE.Mesh(new THREE.BoxGeometry(winW, winH, 0.05), glassMat);
          pane.position.set(0, yMid, hl - 0.04);
          winGroup.add(pane);
          this.materialTargets.windows.push(pane);

          // Mullions
          [-winW / 2, 0, winW / 2].forEach((mx) => {
            const post = new THREE.Mesh(new THREE.BoxGeometry(0.07, winH, 0.1), mullionMat);
            post.position.set(mx, yMid, hl - 0.02);
            winGroup.add(post);
          });
        }
        group.add(winGroup);
        winGroup.scale.set(0.05, 1, 1);
        animFn = (t) => {
          winGroup.scale.x = Math.max(0.05, easeOutCubic(t));
        };
        break;
      }

      case 'buildStaircase': {
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const stairW = p.stairW || 1.05;
        const stepMat = this._makeStdMat(0xd9c2a2, 0.58, 0.05);
        const steps = [];
        for (let lv = 0; lv < Math.max(1, floors - 1); lv += 1) {
          const numSteps = 12;
          for (let s = 0; s < numSteps; s += 1) {
            const step = new THREE.Mesh(new THREE.BoxGeometry(stairW, 0.12, 0.28), stepMat);
            step.position.set(-1.0, lv * fh + (s + 0.5) * (fh / numSteps), -1.4 + s * 0.24);
            step.visible = false;
            group.add(step);
            steps.push(step);
          }
        }
        animFn = (t) => {
          const count = Math.ceil(steps.length * t);
          steps.forEach((st, idx) => {
            st.visible = idx < count;
          });
        };
        break;
      }

      case 'installRailings': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const balcD = p.balconyDepth || 1.15;
        const hl = bl / 2;
        const rType = p.railingType || 'glass';

        const railMat = this._makeStdMat(rType === 'iron-bars' ? 0x353c44 : 0xf4d9ae, 0.28, 0.72);
        const glassMat = this._makeStdMat(0xb6d6e6, 0.1, 0.16, { transparent: true, opacity: 0.36 });
        const wallParapetMat = this._makeStdMat(0xebe6dd, 0.76, 0.03);
        const railGrp = new THREE.Group();

        for (let lv = 1; lv < floors; lv += 1) {
          const yBase = lv * fh + 0.15;
          const zFront = hl + balcD - 0.05;
          if (rType === 'iron-bars') {
            const barCount = Math.max(8, Math.round(bw * 3.4));
            for (let b = 0; b <= barCount; b += 1) {
              const bx = -bw * 0.48 + (b / barCount) * (bw * 0.96);
              const bar = new THREE.Mesh(new THREE.BoxGeometry(0.035, 0.94, 0.035), railMat);
              bar.position.set(bx, yBase + 0.48, zFront);
              railGrp.add(bar);
            }
          } else if (rType === 'minimal-wall') {
            const parapet = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.96, 0.94, 0.12), wallParapetMat);
            parapet.position.set(0, yBase + 0.48, zFront);
            railGrp.add(parapet);
          } else {
            const glass = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.96, 0.95, 0.04), glassMat);
            glass.position.set(0, yBase + 0.48, zFront);
            railGrp.add(glass);
          }
          const topBar = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.98, 0.06, 0.07), railMat);
          topBar.position.set(0, yBase + 0.96, zFront);
          railGrp.add(topBar);
        }
        group.add(railGrp);
        railGrp.scale.set(0.05, 1, 1);
        animFn = (t) => {
          railGrp.scale.x = Math.max(0.05, easeOutCubic(t));
        };
        break;
      }

      case 'buildTemplateFacadeDetails': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const balcD = p.balconyDepth || 1.15;
        const hw = bw / 2;
        const hl = bl / 2;
        const arch = p.arch || {};

        const detailGrp = new THREE.Group();
        group.add(detailGrp);

        // 1. Ground-floor stone/brick cladding portal
        if (arch.stoneAndBrick?.hasGroundStone) {
          const stoneMat = this._makeStdMat(arch.stoneAndBrick.colorHex || '#8C8984', 0.72, 0.05);
          const leftPier = new THREE.Mesh(new THREE.BoxGeometry(0.42, fh - 0.15, 0.18), stoneMat);
          leftPier.position.set(-hw + 0.21, fh / 2, hl + 0.09);
          const rightPier = new THREE.Mesh(new THREE.BoxGeometry(0.42, fh - 0.15, 0.18), stoneMat);
          rightPier.position.set(hw - 0.21, fh / 2, hl + 0.09);
          const lintel = new THREE.Mesh(new THREE.BoxGeometry(bw, 0.42, 0.18), stoneMat);
          lintel.position.set(0, fh - 0.25, hl + 0.09);
          detailGrp.add(leftPier, rightPier, lintel);
          this.materialTargets.facade.push(leftPier, rightPier, lintel);
        }

        // 2. Vertical wood louver slats positioned per template
        if (arch.woodLouvers?.enabled) {
          const woodMat = this._makeStdMat(arch.woodLouvers.colorHex || '#B28352', 0.54, 0.05);
          const pos = arch.woodLouvers.position || 'left-accent';
          const startY = pos === 'left-full' ? 0.15 : fh + 0.1;
          const height = pos === 'left-full' ? floors * fh - 0.15 : Math.max(fh, (floors - 1) * fh - 0.2);
          const xBase = pos === 'center-upper' ? 0.2 : -hw + 0.32;
          const slatCount = pos === 'left-full' ? 7 : 5;
          for (let i = 0; i < slatCount; i += 1) {
            const slat = new THREE.Mesh(new THREE.BoxGeometry(0.06, height, 0.16), woodMat);
            slat.position.set(xBase + i * 0.13, startY + height / 2, hl + 0.14);
            slat.castShadow = !isSoftwareGl;
            detailGrp.add(slat);
            this.materialTargets.facade.push(slat);
          }
        }

        // 3. Optional front slatted iron gate
        if (arch.gateAndFence?.hasGate) {
          const gateMat = this._makeStdMat(arch.gateAndFence.colorHex || '#3B424A', 0.34, 0.78);
          const gateZ = hl + 2.35;
          const postL = new THREE.Mesh(new THREE.BoxGeometry(0.36, 1.9, 0.36), this._makeStdMat('#DEDAD2', 0.75, 0.04));
          postL.position.set(-hw, 0.95, gateZ);
          const postR = postL.clone();
          postR.position.set(hw, 0.95, gateZ);
          detailGrp.add(postL, postR);
          const barCount = Math.max(10, Math.round(bw * 3.2));
          for (let b = 0; b <= barCount; b += 1) {
            const bx = -hw + 0.25 + (b / barCount) * (bw - 0.5);
            const slat = new THREE.Mesh(new THREE.BoxGeometry(0.045, 1.72, 0.05), gateMat);
            slat.position.set(bx, 0.88, gateZ);
            detailGrp.add(slat);
          }
        }

        // 4. Optional commercial entrance awning
        if (arch.doorsAndWindows?.hasAwning) {
          const awningMat = this._makeStdMat(0x525d68, 0.48, 0.22);
          const awning = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.1, 0.1, 1.25), awningMat);
          awning.position.set(0, fh - 0.42, hl + 0.65);
          awning.rotation.x = 0.2;
          detailGrp.add(awning);
        }

        // 5. Optional side carport canopy
        if (arch.massing?.hasSideGarage) {
          const carMat = this._makeStdMat(0x47505a, 0.42, 0.45);
          const canopy = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.18, 4.6), carMat);
          canopy.position.set(hw + 1.25, fh - 0.12, hl - 1.2);
          const colF = new THREE.Mesh(new THREE.BoxGeometry(0.16, fh - 0.15, 0.16), carMat);
          colF.position.set(hw + 2.32, (fh - 0.15) / 2, hl + 0.95);
          const colB = colF.clone();
          colB.position.set(hw + 2.32, (fh - 0.15) / 2, hl - 3.3);
          detailGrp.add(canopy, colF, colB);
        }

        // 6. Balcony greenery & hanging vines
        if (arch.greeneryLandscape?.density !== 'minimal') {
          const greenMat = this._makeStdMat(0x5f8853, 0.86, 0.02);
          for (let lv = 1; lv < floors; lv += 1) {
            const bush = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.36, 0.34, 0.32), greenMat);
            bush.position.set(hw * 0.42, lv * fh + 0.38, hl + balcD - 0.2);
            detailGrp.add(bush);
            if (arch.greeneryLandscape?.hasHangingVines) {
              const vine = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.32, 0.62, 0.14), greenMat);
              vine.position.set(hw * 0.42, lv * fh - 0.05, hl + balcD + 0.02);
              detailGrp.add(vine);
            }
          }
        }

        detailGrp.scale.set(1, 0.05, 1);
        animFn = (t) => {
          detailGrp.scale.y = Math.max(0.05, easeOutCubic(t));
        };
        break;
      }

      case 'buildRoof': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const totalH = p.totalH || 10.2;
        const roofKind = p.roofKind || (p.isPitched ? 'japanese' : 'flat');
        const roofMat = this._makeStdMat(0x555f69, 0.44, 0.34);
        const soffitMat = this._makeStdMat(0xb98e62, 0.54, 0.04);

        const roofPivot = new THREE.Group();
        roofPivot.position.set(0, totalH + 0.12, 0);
        group.add(roofPivot);

        if (roofKind === 'japanese' || roofKind === 'thai' || p.isPitched) {
          const cone = new THREE.Mesh(
            new THREE.ConeGeometry(Math.max(bw, bl) * 0.72, roofKind === 'thai' ? 2.45 : 1.9, 4),
            roofMat
          );
          cone.rotation.y = Math.PI / 4;
          cone.scale.set(bw / Math.max(bw, bl), 1, bl / Math.max(bw, bl));
          cone.position.y = roofKind === 'thai' ? 1.22 : 0.95;
          cone.castShadow = !isSoftwareGl;
          roofPivot.add(cone);
          this.materialTargets.roof.push(cone);
        } else if (roofKind === 'pergola') {
          const deck = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.3, 0.24, bl + 0.4), roofMat);
          deck.position.set(0, 0.12, 0);
          roofPivot.add(deck);
          this.materialTargets.roof.push(deck);

          const frameMat = this._makeStdMat(0x3a414a, 0.36, 0.65);
          const perH = 2.25;
          [
            [-bw / 2 + 0.12, bl / 2 + 0.3],
            [bw / 2 - 0.12, bl / 2 + 0.3],
            [-bw / 2 + 0.12, 0],
            [bw / 2 - 0.12, 0],
          ].forEach(([px, pz]) => {
            const col = new THREE.Mesh(new THREE.BoxGeometry(0.14, perH, 0.14), frameMat);
            col.position.set(px, perH / 2 + 0.2, pz);
            roofPivot.add(col);
          });
          for (let s = 0; s < 8; s += 1) {
            const beam = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.2, 0.09, 0.12), soffitMat);
            beam.position.set(0, perH + 0.22, 0.2 + s * ((bl / 2 + 0.1) / 8));
            roofPivot.add(beam);
          }
        } else if (roofKind === 'polycarbonate') {
          const deck = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.3, 0.22, bl + 0.3), roofMat);
          deck.position.set(0, 0.11, 0);
          roofPivot.add(deck);
          const polyMat = this._makeStdMat(0xc8dce8, 0.14, 0.12, { transparent: true, opacity: 0.48 });
          const polyRoof = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.25, 0.06, bl * 0.52), polyMat);
          polyRoof.position.set(0, 2.35, bl * 0.22);
          roofPivot.add(polyRoof);
          this.materialTargets.roof.push(deck);
        } else {
          const canopy = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.65, 0.28, bl + 1.55), roofMat);
          canopy.position.set(0, 0.24, 0.45);
          canopy.castShadow = !isSoftwareGl;
          const soffit = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.45, 0.08, 1.4), soffitMat);
          soffit.position.set(0, 0.08, bl / 2 + 0.5);
          roofPivot.add(canopy, soffit);
          this.materialTargets.roof.push(canopy);
        }

        roofPivot.scale.set(1, 0.05, 1);
        animFn = (t) => {
          roofPivot.scale.y = Math.max(0.05, easeOutCubic(t));
        };
        break;
      }

      case 'applyMaterial': {
        const matDef = p.materialId ? findMaterialDef(p.materialId) : null;
        const targetHex = p.colorHex || matDef?.colorHex || '#EFEBE4';
        const targetColor = new THREE.Color(targetHex);
        const targetRoughness = p.roughness !== undefined ? Number(p.roughness) : (matDef?.roughness ?? 0.65);
        const rawTargetMetalness = p.metalness !== undefined ? Number(p.metalness) : (matDef?.metalness ?? 0.05);
        const hasCustomTint = Boolean(
          p.colorHex && (!matDef?.colorHex || p.colorHex.toUpperCase() !== matDef.colorHex.toUpperCase())
        );
        const targetMetalness = hasCustomTint ? Math.min(rawTargetMetalness, 0.35) : rawTargetMetalness;
        const pouredTex =
          matDef && !matDef.isGlass
            ? getThreeTextureForMaterial(
                { ...matDef, colorHex: targetHex },
                p.textureScale || matDef.textureScale || 2,
                this.maxAnisotropy,
                THREE
              )
            : null;
        const sweepEmissive = new THREE.Color('#F4D9AE');

        let pourItems = null;
        const initPourItems = () => {
          const rawList = this.materialTargets[p.targetPart] || [];
          const uniq = Array.from(new Set(rawList)).filter((m) => m && m.material);
          const wp = new THREE.Vector3();
          pourItems = uniq
            .map((mesh) => {
              mesh.updateMatrixWorld(true);
              const box = new THREE.Box3().setFromObject(mesh);
              if (!box.isEmpty()) {
                box.getCenter(wp);
              } else {
                mesh.getWorldPosition(wp);
              }
              return {
                mesh,
                cx: wp.x,
                cy: wp.y,
                cz: wp.z,
                startColor: (mesh.userData._rawBaseColor || mesh.material.color).clone(),
                startRoughness:
                  mesh.userData._rawRoughness !== undefined
                    ? Number(mesh.userData._rawRoughness)
                    : (mesh.material.roughness ?? 0.72),
                startMetalness:
                  mesh.userData._rawMetalness !== undefined
                    ? Number(mesh.userData._rawMetalness)
                    : (mesh.material.metalness ?? 0.05),
                origEmissive: mesh.material.emissive ? mesh.material.emissive.clone() : new THREE.Color(0x000000),
                origEmissiveInt: mesh.material.emissiveIntensity ?? 0,
              };
            })
            .sort((a, b) => a.cy - b.cy || a.cx - b.cx || a.cz - b.cz);
        };

        animFn = (t) => {
          if (!pourItems) initPourItems();
          const count = pourItems.length;
          if (count === 0) {
            this.activeCommandWorldPos.delete(cmd.id);
            return;
          }
          if (t >= 0.999) {
            pourItems.forEach((it) => {
              const mat = it.mesh.material;
              const isTransparent = Boolean(mat.transparent && (mat.opacity ?? 1) < 0.95);
              mat.roughness = targetRoughness;
              mat.metalness = targetMetalness;
              if (pouredTex && !isTransparent) {
                mat.map = pouredTex;
                mat.color.set('#FFFFFF');
              } else {
                mat.map = null;
                mat.color.copy(targetColor);
              }
              if (mat.emissive) {
                mat.emissive.copy(it.origEmissive);
                mat.emissiveIntensity = it.origEmissiveInt;
              }
              mat.needsUpdate = true;
            });
            this.activeCommandWorldPos.delete(cmd.id);
            return;
          }

          const span = count <= 1 ? 1.0 : Math.min(0.45, Math.max(0.16, 2.0 / count));
          let activeItem = null;
          let latestItem = null;

          pourItems.forEach((it, idx) => {
            const startAt = count <= 1 ? 0 : (idx / (count - 1)) * (1 - span);
            const localT = clamp((t - startAt) / span, 0, 1);
            const mat = it.mesh.material;
            const isTransparent = Boolean(mat.transparent && (mat.opacity ?? 1) < 0.95);
            if (localT <= 0.001) {
              mat.map = null;
              mat.color.copy(it.startColor);
              mat.roughness = it.startRoughness;
              mat.metalness = it.startMetalness;
              if (mat.emissive) {
                mat.emissive.copy(it.origEmissive);
                mat.emissiveIntensity = it.origEmissiveInt;
              }
              return;
            }
            latestItem = it;
            if (localT < 0.99) {
              activeItem = it;
            }
            const e = easeOutCubic(localT);
            mat.roughness = it.startRoughness + (targetRoughness - it.startRoughness) * e;
            mat.metalness = it.startMetalness + (targetMetalness - it.startMetalness) * e;
            if (localT >= 0.88 && pouredTex && !isTransparent) {
              mat.map = pouredTex;
              mat.color.set('#FFFFFF');
            } else {
              mat.map = null;
              mat.color.lerpColors(it.startColor, targetColor, e);
            }
            if (mat.emissive) {
              if (localT >= 0.99) {
                mat.emissive.copy(it.origEmissive);
                mat.emissiveIntensity = it.origEmissiveInt;
              } else {
                mat.emissive.copy(sweepEmissive);
                mat.emissiveIntensity = Math.sin(localT * Math.PI) * 0.14;
              }
            }
            mat.needsUpdate = true;
          });

          const track = activeItem || latestItem || pourItems[0];
          if (track) {
            this.activeCommandWorldPos.set(cmd.id, [track.cx, track.cy, track.cz]);
          }
        };
        break;
      }

      case 'addElevationDimensions': {
        const hw = ((p.widthMm || 4600) / 1000) / 2;
        const th = (p.totalHeightMm || 10200) / 1000;
        const dimLine = this._createProgressivePolyline(
          [
            new THREE.Vector3(hw + 0.3, 0, hw + 2.4),
            new THREE.Vector3(hw + 0.8, 0, hw + 2.4),
            new THREE.Vector3(hw + 0.8, th, hw + 2.4),
            new THREE.Vector3(hw + 0.3, th, hw + 2.4),
          ],
          0xf4d9ae,
          0.9
        );
        group.add(dimLine);
        animFn = (t) => this._updateLineProgress(dimLine, t);
        break;
      }

      case 'inspectSectionAndOrbit': {
        animFn = (t) => {
          if (p.sectionCheck) {
            this.setSectionCut(t > 0.15 && t < 0.88, 3.2 - t * 4.5);
          }
          this.autoInspectOrbit = t < 0.96;
        };
        break;
      }

      case 'inspectOrbit': {
        animFn = (t) => {
          this.autoInspectOrbit = t < 0.96;
        };
        break;
      }

      case 'finalizeModelView': {
        animFn = () => {
          this.setSectionCut(false);
          this.autoInspectOrbit = false;
        };
        break;
      }

      // ---- SPECIALIZED STAGE OPERATIONS (Stages 03, 06, 07, 08, 09, 10) ----
      case 'buildStructuralFrame': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const hw = bw / 2;
        const hl = bl / 2;
        const pivot = new THREE.Group();
        group.add(pivot);

        if (p.part === 'foundation') {
          const fMat = this._makeStdMat(0xd4a46a, 0.68, 0.1);
          [-hw, hw].forEach((x) => {
            const beam = new THREE.Mesh(new THREE.BoxGeometry(0.65, 0.55, bl + 0.6), fMat);
            beam.position.set(x, 0.25, 0);
            pivot.add(beam);
          });
          [-hl, 0, hl].forEach((z) => {
            const tie = new THREE.Mesh(new THREE.BoxGeometry(bw + 0.6, 0.45, 0.55), fMat);
            tie.position.set(0, 0.22, z);
            pivot.add(tie);
          });
        } else if (p.part === 'columnsBeams') {
          const cMat = this._makeStdMat(0xf4d9ae, 0.52, 0.16);
          const bMat = this._makeStdMat(0x8bb6d8, 0.55, 0.2);
          [-hw, hw].forEach((x) => {
            [-hl, 0, hl].forEach((z) => {
              const col = new THREE.Mesh(new THREE.BoxGeometry(0.28, floors * fh, 0.28), cMat);
              col.position.set(x, (floors * fh) / 2, z);
              pivot.add(col);
            });
          });
          for (let lv = 1; lv <= floors; lv += 1) {
            const y = lv * fh;
            [-hw, hw].forEach((x) => {
              const bm = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.34, bl), bMat);
              bm.position.set(x, y, 0);
              pivot.add(bm);
            });
            [-hl, 0, hl].forEach((z) => {
              const bm = new THREE.Mesh(new THREE.BoxGeometry(bw, 0.34, 0.24), bMat);
              bm.position.set(0, y, z);
              pivot.add(bm);
            });
          }
        } else {
          const sMat = this._makeStdMat(0xdde4ec, 0.58, 0.08, { transparent: true, opacity: 0.42 });
          for (let lv = 1; lv <= floors; lv += 1) {
            const slab = new THREE.Mesh(new THREE.BoxGeometry(bw, 0.14, bl), sMat);
            slab.position.set(0, lv * fh + 0.18, 0);
            pivot.add(slab);
          }
        }
        pivot.scale.y = 0.04;
        animFn = (t) => {
          pivot.scale.y = Math.max(0.04, easeOutCubic(t));
        };
        break;
      }

      case 'buildGhostArchitecture': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const totalH = (p.floors || 3) * (p.floorH || 3.4);
        const ghostMat = this._makeStdMat(0xdce4ec, 0.4, 0.05, { transparent: true, opacity: 0.18, depthWrite: false });
        const shell = new THREE.Mesh(new THREE.BoxGeometry(bw, totalH, bl), ghostMat);
        shell.position.set(0, totalH / 2, 0);
        const wire = new THREE.LineSegments(
          new THREE.EdgesGeometry(new THREE.BoxGeometry(bw, totalH, bl)),
          new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.42 })
        );
        wire.position.set(0, totalH / 2, 0);
        group.add(shell, wire);
        animFn = (t) => {
          shell.scale.y = Math.max(0.05, easeOutCubic(t));
          wire.scale.y = shell.scale.y;
        };
        break;
      }

      case 'routeMepSystem': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const hw = bw / 2;
        const hl = bl / 2;
        const colorMap = { electric: 0xf6c358, water: 0x5ab7f0, hvac: 0x76d6a6 };
        const pts = [];
        for (let lv = 0; lv < floors; lv += 1) {
          const y = lv * fh + fh * 0.82;
          if (p.system === 'electric') {
            pts.push(new THREE.Vector3(-hw + 0.35, y, hl - 0.6));
            pts.push(new THREE.Vector3(hw - 0.35, y, hl - 0.6));
            pts.push(new THREE.Vector3(hw - 0.35, y, -hl + 0.6));
          } else if (p.system === 'water') {
            pts.push(new THREE.Vector3(-hw + 0.45, lv * fh + 0.15, -hl * 0.45));
            pts.push(new THREE.Vector3(-hw + 0.45, (lv + 1) * fh, -hl * 0.45));
            pts.push(new THREE.Vector3(0, (lv + 1) * fh - 0.25, -hl * 0.45));
          } else {
            pts.push(new THREE.Vector3(hw - 0.45, y - 0.2, 0));
            pts.push(new THREE.Vector3(0, y - 0.2, 0));
            pts.push(new THREE.Vector3(0, y - 0.2, hl * 0.45));
          }
        }
        const curve = new THREE.CatmullRomCurve3(pts);
        const tubeGeo = new THREE.TubeGeometry(curve, 64, 0.08, 8, false);
        const tube = new THREE.Mesh(tubeGeo, this._makeStdMat(colorMap[p.system] || 0xf4d9ae, 0.36, 0.25));
        group.add(tube);
        tube.scale.set(1, 0.05, 1);
        animFn = (t) => {
          tube.scale.y = Math.max(0.05, easeOutCubic(t));
        };
        break;
      }

      case 'buildInteriorRoomShell': {
        const bw = p.bldgW || 5.0;
        const bl = Math.min(8.5, p.bldgL || 8.0);
        const fh = p.floorH || 3.4;
        const floorMesh = new THREE.Mesh(
          new THREE.BoxGeometry(bw, 0.16, bl),
          this._makeStdMat(0xd5c4ae, 0.62, 0.04)
        );
        floorMesh.position.set(0, 0.08, 0);
        const backWall = new THREE.Mesh(
          new THREE.BoxGeometry(bw, fh, 0.2),
          this._makeClayWallMat()
        );
        backWall.position.set(0, fh / 2, -bl / 2);
        const leftWall = new THREE.Mesh(
          new THREE.BoxGeometry(0.2, fh, bl),
          this._makeClayWallMat()
        );
        leftWall.position.set(-bw / 2, fh / 2, 0);
        group.add(floorMesh, backWall, leftWall);
        this.materialTargets.walls.push(backWall, leftWall);
        animFn = (t) => {
          const e = Math.max(0.05, easeOutCubic(t));
          backWall.scale.y = e;
          leftWall.scale.y = e;
        };
        break;
      }

      case 'placeInteriorFurniture': {
        const sofaMat = this._makeStdMat(0xe7dfd3, 0.84, 0.02);
        const woodMat = this._makeStdMat(0xb68b60, 0.52, 0.06);
        const sofa = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.72, 0.95), sofaMat);
        sofa.position.set(-0.6, 0.44, -1.6);
        const table = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.42, 0.65), woodMat);
        table.position.set(-0.6, 0.3, -0.3);
        const consoleUnit = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.52, 0.45), woodMat);
        consoleUnit.position.set(-0.6, 0.34, 1.4);
        const items = [sofa, table, consoleUnit];
        items.forEach((it) => {
          group.add(it);
          this.materialTargets.facade.push(it);
        });
        animFn = (t) => {
          items.forEach((it, idx) => {
            const e = clamp((t - idx * 0.25) * 2.1, 0, 1);
            it.scale.setScalar(Math.max(0.01, easeOutCubic(e)));
          });
        };
        break;
      }

      case 'buildCompactReferenceHouse': {
        const bw = p.bldgW || 4.6;
        const bl = p.bldgL || 13.6;
        const floors = p.floors || 3;
        const fh = p.floorH || 3.4;
        const totalH = floors * fh;
        const body = new THREE.Mesh(new THREE.BoxGeometry(bw, totalH, bl), this._makeClayWallMat());
        body.position.set(0, totalH / 2, 0);
        const edges = new THREE.LineSegments(
          new THREE.EdgesGeometry(new THREE.BoxGeometry(bw, totalH, bl)),
          new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.7 })
        );
        edges.position.set(0, totalH / 2, 0);
        group.add(body, edges);
        body.scale.y = 0.04;
        edges.scale.y = 0.04;
        animFn = (t) => {
          const e = Math.max(0.04, easeOutCubic(t));
          body.scale.y = e;
          edges.scale.y = e;
        };
        break;
      }

      case 'drawCadFabricGrids': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        if (p.preloadGlbUrl) {
          this.preloadSovereignGlb(p.preloadGlbUrl, { siteW: sw, siteL: sl });
        }
        const lines = [];
        (p.xAxes || []).forEach((ax) => {
          const wx = ax.m - sw / 2;
          const l = this._createProgressivePolyline(
            [new THREE.Vector3(wx, 0.03, -sl / 2 - 1.0), new THREE.Vector3(wx, 0.03, sl / 2 + 1.0)],
            0xd5dde5,
            0.65
          );
          lines.push(l);
          group.add(l);
        });
        (p.yAxes || []).forEach((ax) => {
          const wz = sl / 2 - ax.m;
          const l = this._createProgressivePolyline(
            [new THREE.Vector3(-sw / 2 - 1.0, 0.03, wz), new THREE.Vector3(sw / 2 + 1.0, 0.03, wz)],
            0xd5dde5,
            0.65
          );
          lines.push(l);
          group.add(l);
        });
        animFn = (t) => {
          lines.forEach((l, idx) => {
            const start = idx / Math.max(1, lines.length);
            this._updateLineProgress(l, clamp((t - start * 0.45) * 1.9, 0, 1));
          });
        };
        break;
      }

      case 'extrudeCadFabricStorey': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const elev = Number(p.elevationM) || 0;
        const storeyH = Number(p.heightM) || 3.4;
        const storeyWrap = new THREE.Group();
        storeyWrap.position.y = elev;
        group.add(storeyWrap);

        const slabMat = this._makeStdMat(p.isRoof ? 0x9a3412 : 0xe2ddd4, 0.78, 0.04);
        const wallMat = this._makeStdMat(p.wallHex || 0xfbf4e6, 0.76, 0.02);
        const intWallMat = this._makeStdMat(0xefe9de, 0.82, 0.02);
        const edgeMat = new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.48 });

        (p.slabs || []).forEach((slb) => {
          const [sx, sy, swidth, slen] = slb.rectM || [0, 0, sw, sl - 1.5];
          const x0 = sx - sw / 2;
          const x1 = sx + swidth - sw / 2;
          const y0 = sy - sl / 2;
          const y1 = sy + slen - sl / 2;
          const shape = new THREE.Shape();
          shape.moveTo(x0, y0);
          shape.lineTo(x1, y0);
          shape.lineTo(x1, y1);
          shape.lineTo(x0, y1);
          shape.closePath();

          (slb.voidRectsM || []).forEach((vr) => {
            const [vx, vy, vw, vh] = vr;
            const hx0 = vx - sw / 2;
            const hx1 = vx + vw - sw / 2;
            const hy0 = vy - sl / 2;
            const hy1 = vy + vh - sl / 2;
            const hole = new THREE.Path();
            hole.moveTo(hx0, hy0);
            hole.lineTo(hx0, hy1);
            hole.lineTo(hx1, hy1);
            hole.lineTo(hx1, hy0);
            hole.closePath();
            shape.holes.push(hole);
          });

          const geo = new THREE.ExtrudeGeometry(shape, { depth: slb.thicknessM || 0.14, bevelEnabled: false });
          geo.rotateX(-Math.PI / 2);
          const mesh = new THREE.Mesh(geo, slabMat);
          mesh.castShadow = !isSoftwareGl;
          mesh.receiveShadow = true;
          storeyWrap.add(mesh);
        });

        const wallEntries = [];
        (p.walls || []).forEach((w) => {
          const dx = w.x2 - w.x1;
          const dy = w.y2 - w.y1;
          const len = Math.hypot(dx, dy);
          if (len < 0.05) return;
          const h = w.heightM || storeyH;
          const th = Math.max(0.08, w.thicknessM || 0.15);
          const geo = new THREE.BoxGeometry(len, h, th);
          const mesh = new THREE.Mesh(geo, w.isExterior ? wallMat : intWallMat);
          mesh.castShadow = !isSoftwareGl;
          mesh.receiveShadow = true;
          const mx = (w.x1 + w.x2) / 2 - sw / 2;
          const mz = sl / 2 - (w.y1 + w.y2) / 2;
          const ang = Math.atan2(dy, dx);

          const pivot = new THREE.Group();
          pivot.position.set(mx, 0, mz);
          pivot.rotation.y = ang;
          mesh.position.y = h / 2;
          const wire = new THREE.LineSegments(new THREE.EdgesGeometry(geo), edgeMat);
          wire.position.y = h / 2;
          pivot.add(mesh, wire);
          pivot.scale.y = 0.02;
          storeyWrap.add(pivot);
          wallEntries.push(pivot);
          if (w.isExterior) {
            this.materialTargets.walls.push(mesh);
          }
        });

        animFn = (t) => {
          const e = Math.max(0.02, easeOutCubic(t));
          wallEntries.forEach((pv) => {
            pv.scale.y = e;
          });
          edgeMat.opacity = t < 0.9 ? 0.58 : 0.24;
        };
        break;
      }

      case 'placeCadFabricOpenings': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const frameMat = this._makeStdMat(0x23262b, 0.35, 0.72);
        const glassMat = this._makeStdMat(0x9fc9e2, 0.08, 0.15, { transparent: true, opacity: 0.55 });
        const woodMat = this._makeStdMat(0x8e5e3c, 0.48, 0.06);
        const items = [];

        (p.openings || []).forEach((op) => {
          const w = op.wall;
          if (!w) return;
          const dx = w.x2 - w.x1;
          const dy = w.y2 - w.y1;
          const len = Math.hypot(dx, dy);
          if (len < 0.2) return;
          const ux = dx / len;
          const uy = dy / len;
          const centerDist = Math.min(len - op.widthM / 2, op.offsetM + op.widthM / 2);
          const cx = w.x1 + ux * centerDist;
          const cy = w.y1 + uy * centerDist;
          const wx = cx - sw / 2;
          const wz = sl / 2 - cy;
          const elev = (op.elevationM || 0) + (op.sillM || 0);
          const ang = Math.atan2(dy, dx);

          const unit = new THREE.Group();
          unit.position.set(wx, elev + op.heightM / 2, wz);
          unit.rotation.y = ang;

          const th = (w.thicknessM || 0.2) + 0.05;
          const frame = new THREE.Mesh(new THREE.BoxGeometry(op.widthM, op.heightM, th), frameMat);
          const isGlass = op.kind === 'window' || /GLASS|4PANEL|SLIDE/i.test(op.sku || '');
          const panel = new THREE.Mesh(
            new THREE.BoxGeometry(Math.max(0.2, op.widthM - 0.12), Math.max(0.2, op.heightM - 0.12), th + 0.02),
            isGlass ? glassMat : woodMat
          );
          unit.add(frame, panel);
          unit.scale.setScalar(0.01);
          group.add(unit);
          items.push(unit);
          if (isGlass) this.materialTargets.windows.push(panel);
        });

        animFn = (t) => {
          items.forEach((it, idx) => {
            const localT = clamp((t - (idx / Math.max(1, items.length)) * 0.55) * 2.2, 0, 1);
            it.scale.setScalar(Math.max(0.01, easeOutCubic(localT)));
          });
        };
        break;
      }

      case 'buildCadFabricStairsAndFacade': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const woodMat = this._makeStdMat(0xdba36a, 0.52, 0.06);
        const railMat = this._makeStdMat(0xbcd8e6, 0.1, 0.2, { transparent: true, opacity: 0.45 });
        const plantMat = this._makeStdMat(0x4b7f4f, 0.85, 0.02);
        const parts = [];

        (p.stairs || []).forEach((st) => {
          const [sx, sy, stW, stL] = st.rectM || [3.1, 5.9, 1.7, 5.65];
          const elev = st.elevationM || 0;
          const rise = st.totalRiseM || 3.4;
          const stGrp = new THREE.Group();
          const steps = 12;
          for (let i = 0; i < steps; i += 1) {
            const half = i < steps / 2 ? 0 : 1;
            const localIdx = i < steps / 2 ? i : i - steps / 2;
            const stepW = stW * 0.46;
            const stepD = (stL * 0.7) / (steps / 2);
            const stepX = sx + (half === 0 ? stepW * 0.5 : stW - stepW * 0.5) - sw / 2;
            const stepY = elev + ((i + 0.5) / steps) * rise;
            const stepZ = sl / 2 - (sy + 0.8 + (half === 0 ? localIdx : steps / 2 - 1 - localIdx) * stepD);
            const tread = new THREE.Mesh(new THREE.BoxGeometry(stepW, 0.12, stepD * 0.92), woodMat);
            tread.position.set(stepX, stepY, stepZ);
            stGrp.add(tread);
          }
          group.add(stGrp);
          parts.push(stGrp);
        });

        (p.railings || []).forEach((r) => {
          const dx = r.x2 - r.x1;
          const dy = r.y2 - r.y1;
          const len = Math.hypot(dx, dy);
          if (len < 0.2) return;
          const h = r.heightM || 1.1;
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(len, h, 0.05), railMat);
          mesh.position.set((r.x1 + r.x2) / 2 - sw / 2, (r.elevationM || 0) + h / 2, sl / 2 - (r.y1 + r.y2) / 2);
          mesh.rotation.y = Math.atan2(dy, dx);
          group.add(mesh);
          parts.push(mesh);
        });

        (p.facadeElements || []).forEach((fe) => {
          const [x0, y0, z0] = fe.bboxMinM || [0, 0, 0];
          const [x1, y1, z1] = fe.bboxMaxM || [1, 1, 1];
          const bx = Math.max(0.08, x1 - x0);
          const by = Math.max(0.08, z1 - z0);
          const bz = Math.max(0.08, y1 - y0);
          const isPlanter = String(fe.kind || '').includes('planter');
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(bx, by, bz), isPlanter ? plantMat : woodMat);
          mesh.position.set((x0 + x1) / 2 - sw / 2, (z0 + z1) / 2, sl / 2 - (y0 + y1) / 2);
          group.add(mesh);
          parts.push(mesh);
          this.materialTargets.facade.push(mesh);
        });

        animFn = (t) => {
          parts.forEach((pt, idx) => {
            const localT = clamp((t - (idx / Math.max(1, parts.length)) * 0.5) * 2.0, 0, 1);
            pt.scale.setScalar(Math.max(0.01, easeOutCubic(localT)));
          });
        };
        break;
      }

      case 'buildCadFabricStructure': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const ftgMat = this._makeStdMat(0xc59a6c, 0.65, 0.1);
        const colMat = this._makeStdMat(0x9bb7d0, 0.45, 0.25);
        const bmMat = this._makeStdMat(0x7fa2c2, 0.48, 0.22);
        const items = [];

        (p.footings || []).forEach((ft) => {
          const [fx, fy, fw, fh] = ft.rectM || [0, 0, 1.2, 0.5];
          const th = ft.thicknessM || 0.6;
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(fw, th, fh), ftgMat);
          mesh.position.set(fx + fw / 2 - sw / 2, (ft.topZM ?? -0.35) - th / 2, sl / 2 - (fy + fh / 2));
          group.add(mesh);
          items.push({ obj: mesh, zOrder: 0 });
        });

        (p.columns || []).forEach((col, i) => {
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(col.sx || 0.2, col.heightM || 3.4, col.sy || 0.3), colMat);
          mesh.position.set(col.cx - sw / 2, (col.elevationM || 0) + (col.heightM || 3.4) / 2, sl / 2 - col.cy);
          group.add(mesh);
          items.push({ obj: mesh, zOrder: 0.2 + (i / Math.max(1, p.columns.length)) * 0.45 });
        });

        (p.beams || []).forEach((bm, i) => {
          const dx = bm.x2 - bm.x1;
          const dy = bm.y2 - bm.y1;
          const len = Math.hypot(dx, dy);
          if (len < 0.1) return;
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(len, bm.h || 0.4, bm.w || 0.2), bmMat);
          mesh.position.set((bm.x1 + bm.x2) / 2 - sw / 2, (bm.topZM || 3.4) - (bm.h || 0.4) / 2, sl / 2 - (bm.y1 + bm.y2) / 2);
          mesh.rotation.y = Math.atan2(dy, dx);
          group.add(mesh);
          items.push({ obj: mesh, zOrder: 0.5 + (i / Math.max(1, p.beams.length)) * 0.4 });
        });

        animFn = (t) => {
          items.forEach(({ obj, zOrder }) => {
            const localT = clamp((t - zOrder * 0.75) * 3.2, 0, 1);
            obj.scale.setScalar(Math.max(0.01, easeOutCubic(localT)));
          });
        };
        break;
      }

      case 'routeCadFabricMep': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const shaftMat = this._makeStdMat(0xf4d9ae, 0.35, 0.1, { transparent: true, opacity: 0.35 });
        const segEntries = [];

        (p.mepShafts || []).forEach((sh) => {
          const [sx, sy, swidth, slen] = sh.rectM || [0.2, 8.15, 0.5, 0.3];
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(swidth, 15.0, slen), shaftMat);
          mesh.position.set(sx + swidth / 2 - sw / 2, 7.5, sl / 2 - (sy + slen / 2));
          group.add(mesh);
        });

        const colorForSystem = (sys) => {
          const s = String(sys || '').toUpperCase();
          if (s.includes('CW') || s.includes('WATER') || s.includes('BOOST')) return 0x38bdf8;
          if (s.includes('DRAIN') || s.includes('GREASE')) return 0x34d399;
          if (s.includes('HVAC') || s.includes('EXHAUST')) return 0xa78bfa;
          if (s.includes('FIRE')) return 0xf87171;
          return 0xf59e0b;
        };

        const addRun = (startM, endM, radius, colorHex) => {
          const a = new THREE.Vector3(startM[0] - sw / 2, startM[2], sl / 2 - startM[1]);
          const b = new THREE.Vector3(endM[0] - sw / 2, endM[2], sl / 2 - endM[1]);
          const len = a.distanceTo(b);
          if (len < 0.04) return;
          const mid = new THREE.Vector3().addVectors(a, b).multiplyScalar(0.5);
          const geo = new THREE.CylinderGeometry(radius, radius, len, 8);
          const mat = this._makeStdMat(colorHex, 0.32, 0.52);
          const mesh = new THREE.Mesh(geo, mat);
          mesh.position.copy(mid);
          mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3().subVectors(b, a).normalize());
          mesh.scale.y = 0.01;
          group.add(mesh);
          segEntries.push(mesh);
        };

        (p.mepRuns || []).forEach((r) => addRun(r.startM, r.endM, Math.max(0.025, (r.diameterM || 0.05) * 0.7), colorForSystem(r.system)));
        (p.subsystemRuns || []).forEach((r) => addRun(r.startM, r.endM, Math.max(0.026, (r.diameterM || 0.04) * 0.7), colorForSystem(r.system || r.subsystemId)));

        // Render electrical distribution panels (MSB / DB)
        const panelMat = this._makeStdMat(0xf59e0b, 0.3, 0.5, { emissive: 0xf59e0b, emissiveIntensity: 0.4 });
        (p.elecPanels || []).forEach((ep) => {
          const pm = ep.posM || [1.15, 8.3, 1.5];
          const box = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.56, 0.16), panelMat);
          box.position.set(pm[0] - sw / 2, pm[2], sl / 2 - pm[1]);
          box.scale.y = 0.01;
          group.add(box);
          segEntries.push(box);
        });

        // Batch all electrical conduit runs into 2 LineSegments draw calls (lighting vs power/feeder)
        const elecList = p.elecRuns || [];
        const lightPts = [];
        const powerPts = [];
        elecList.forEach((r) => {
          const targetPts = r.circuitType === 'LIGHT' ? lightPts : powerPts;
          targetPts.push(
            new THREE.Vector3(r.startM[0] - sw / 2, r.startM[2], sl / 2 - r.startM[1]),
            new THREE.Vector3(r.endM[0] - sw / 2, r.endM[2], sl / 2 - r.endM[1])
          );
        });
        const lineBatches = [];
        if (powerPts.length > 0) {
          const pGeo = new THREE.BufferGeometry().setFromPoints(powerPts);
          pGeo.setDrawRange(0, 0);
          const pLine = new THREE.LineSegments(
            pGeo,
            new THREE.LineBasicMaterial({ color: 0xf5b942, transparent: true, opacity: 0.92 })
          );
          group.add(pLine);
          lineBatches.push({ line: pLine, totalVerts: powerPts.length });
        }
        if (lightPts.length > 0) {
          const lGeo = new THREE.BufferGeometry().setFromPoints(lightPts);
          lGeo.setDrawRange(0, 0);
          const lLine = new THREE.LineSegments(
            lGeo,
            new THREE.LineBasicMaterial({ color: 0xfff3c8, transparent: true, opacity: 0.88 })
          );
          group.add(lLine);
          lineBatches.push({ line: lLine, totalVerts: lightPts.length });
        }

        animFn = (t) => {
          segEntries.forEach((m, idx) => {
            const st = (idx / Math.max(1, segEntries.length)) * 0.65;
            const localT = clamp((t - st) * 3.2, 0, 1);
            m.scale.y = Math.max(0.01, easeOutCubic(localT));
          });
          lineBatches.forEach(({ line, totalVerts }) => {
            const drawVerts = Math.floor((totalVerts * easeOutCubic(t)) / 2) * 2;
            line.geometry.setDrawRange(0, t <= 0.01 ? 0 : Math.max(2, drawVerts));
          });
        };
        break;
      }

      case 'placeCadFabricInterior': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const items = [];

        (p.spaces || []).forEach((sp) => {
          const [rx, ry, rw, rh] = sp.rectM || [0, 0, 2, 2];
          const mat = this._makeStdMat(0xf4d9ae, 0.85, 0.02, { transparent: true, opacity: 0.22 });
          const pad = new THREE.Mesh(new THREE.BoxGeometry(rw, 0.04, rh), mat);
          pad.position.set(rx + rw / 2 - sw / 2, (sp.elevationM || 0) + 0.14, sl / 2 - (ry + rh / 2));
          group.add(pad);
          items.push(pad);
        });

        (p.fixtures || []).forEach((fx) => {
          const sku = String(fx.sku || '').toUpperCase();
          const isRound = sku.includes('VIP-ROUND');
          const w = sku.includes('STEAMER') || sku.includes('PANTRY') ? 2.0 : isRound ? 1.6 : 1.3;
          const h = sku.includes('STEAMER') || sku.includes('PANTRY') ? 0.9 : 0.78;
          const d = isRound ? 1.6 : 0.85;
          const mat = this._makeStdMat(fx.finishHex || '#9C6F44', 0.5, 0.08);
          const geo = isRound ? new THREE.CylinderGeometry(w * 0.5, w * 0.5, h, 18) : new THREE.BoxGeometry(w, h, d);
          const mesh = new THREE.Mesh(geo, mat);
          mesh.position.set((fx.posM?.[0] || 2.5) - sw / 2, (fx.elevationM || 0) + h / 2 + 0.12, sl / 2 - (fx.posM?.[1] || 4));
          mesh.rotation.y = ((fx.rotDeg || 0) * Math.PI) / 180;
          group.add(mesh);
          items.push(mesh);
        });

        (p.interiorElements || []).forEach((ie) => {
          const [x0, y0, z0] = ie.bboxMinM || [0, 0, 0];
          const [x1, y1, z1] = ie.bboxMaxM || [1, 1, 1];
          const mat = this._makeStdMat(0xdba36a, 0.55, 0.06, { transparent: true, opacity: 0.78 });
          const mesh = new THREE.Mesh(
            new THREE.BoxGeometry(Math.max(0.06, x1 - x0), Math.max(0.06, z1 - z0), Math.max(0.06, y1 - y0)),
            mat
          );
          mesh.position.set((x0 + x1) / 2 - sw / 2, (z0 + z1) / 2, sl / 2 - (y0 + y1) / 2);
          group.add(mesh);
          items.push(mesh);
        });

        animFn = (t) => {
          items.forEach((it, idx) => {
            const st = (idx / Math.max(1, items.length)) * 0.65;
            const localT = clamp((t - st) * 3.2, 0, 1);
            it.scale.setScalar(Math.max(0.01, easeOutCubic(localT)));
          });
        };
        break;
      }

      case 'loadCadFabricGlb': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        const isXray = Boolean(p.xray);
        const glbHolder = new THREE.Group();
        glbHolder.visible = false;
        group.add(glbHolder);

        let loadedDone = false;
        loadOptimizedCadFabricGlb(p.glbUrl, { siteW: sw, siteL: sl })
          .then((result) => {
            if (this.disposed) return;
            applyClippingPlaneToGroup(result.scene, this.sectionPlane);
            if (isXray) {
              setCadFabricGlbXray(result.scene, true, p.opacity ?? 0.18, this.sectionPlane);
            }
            glbHolder.add(result.scene);
            loadedDone = true;

            const bSize = result.bounds?.size || { x: sw, y: 14.5, z: sl };
            const maxDim = Math.max(bSize.x || 5, bSize.y || 14.5, bSize.z || 18);
            _camGoalPos.set(maxDim * 0.92, bSize.y * 0.72, maxDim * 1.15);
            _camGoalTarget.set(0, bSize.y * 0.44, 0);
            this.cameraGoalActive = true;

            if (!isXray) {
              // Hide preliminary extruded placeholder walls once full textured GLB arrives
              ['A-WALL', 'A-OPEN', 'A-ARCH'].forEach((lid) => {
                const lg = this.layerGroups.get(lid);
                if (lg) lg.visible = false;
              });
              const roofGrp = this.layerGroups.get('A-ROOF');
              if (roofGrp) {
                roofGrp.children.forEach((ch) => {
                  if (ch.name !== cmd.id) ch.visible = false;
                });
              }
            }
            glbHolder.visible = true;
          })
          .catch(() => {
            // Keep procedural CadFabric geometry visible as fallback if GLB fails
          });

        animFn = (t) => {
          if (loadedDone) {
            glbHolder.visible = true;
            const s = isXray ? 1 : Math.max(0.85, 0.85 + 0.15 * easeOutCubic(t));
            glbHolder.scale.setScalar(s);
          }
          if (!isXray && t > 0.45) {
            this.autoInspectOrbit = true;
          }
        };
        break;
      }

      case 'revealSovereignGlbPhase': {
        const sw = p.siteW || 5;
        const sl = p.siteL || 18;
        if (p.glbUrl) {
          this.preloadSovereignGlb(p.glbUrl, { siteW: sw, siteL: sl });
        }
        let camSynced = false;
        animFn = (t) => {
          if (!this.sovereignGlbReady) return;
          if (this.sovereignGlbHolder) this.sovereignGlbHolder.visible = true;
          const bSize = this.sovereignGlbBounds?.size || { x: sw, y: 11.6, z: sl };
          const maxH = Math.max(8, Number(this.sovereignGlbBounds?.max?.y || bSize.y || 11.6));
          const ct = clamp(t, 0, 1);
          const e = ct < 0.5 ? 4 * ct * ct * ct : 1 - Math.pow(-2 * ct + 2, 3) / 2;

          if (p.finishReveal) {
            this.buildRevealPlane.constant = 100;
            if (this.sovereignScanMesh) {
              if (ct < 0.35) {
                this.sovereignScanMesh.visible = true;
                this.sovereignScanMesh.material.opacity = (1 - ct / 0.35) * 0.28;
              } else {
                this.sovereignScanMesh.visible = false;
              }
            }
            if (p.syncHeroCamera && !camSynced) {
              camSynced = true;
              const maxDim = Math.max(bSize.x || 5, bSize.y || 11.6, bSize.z || 14);
              _camGoalPos.set(maxDim * 0.92, (bSize.y || 11.6) * 0.72, maxDim * 1.15);
              _camGoalTarget.set(0, (bSize.y || 11.6) * 0.44, 0);
              this.cameraGoalActive = true;
            }
          } else {
            const yFrom = Number(p.yFromFrac ?? 0);
            const yTo = Number(p.yToFrac ?? 1.05);
            const revealY = (yFrom + (yTo - yFrom) * e) * maxH;
            this.buildRevealPlane.constant = revealY;
            if (this.sovereignScanMesh) {
              this.sovereignScanMesh.visible = ct < 0.99;
              this.sovereignScanMesh.position.set(0, Math.max(0.02, revealY), 0);
              this.sovereignScanMesh.material.opacity = 0.22 + 0.44 * Math.sin(clamp(ct, 0.02, 0.98) * Math.PI);
            }
            this.activeCommandWorldPos.set(cmd.id, [
              Math.sin(e * Math.PI) * 1.8,
              revealY,
              (bSize.z || 10) * 0.35,
            ]);
          }
        };
        break;
      }

      case 'buildBlueprint3DPhase': {
        const bpMeta = p.bpMeta || {};
        const pal = bpMeta.palette || {};
        const animMode = p.animMode || 'popScale';
        const baseY = Number(p.baseY) || 0;
        const elements = Array.isArray(p.elements) ? p.elements : [];

        const getBpTex = (kind) => {
          if (this._bpTexCache.has(kind)) return this._bpTexCache.get(kind);
          const tex = createBlueprintTexture(kind, this.maxAnisotropy || 4);
          this._bpTexCache.set(kind, tex);
          return tex;
        };
        const makeMaterial = (matKind, override) => {
          const mat = createBlueprintMaterial(matKind, pal, {
            colorOverride: override,
            textureGetter: getBpTex,
          });
          mat.clippingPlanes = [this.sectionPlane];
          return mat;
        };

        let fpLine = null;
        if (Array.isArray(p.footprintPts) && p.footprintPts.length >= 3) {
          const fpVecs = p.footprintPts.map(([x, z]) => new THREE.Vector3(x, 0.04, z));
          fpVecs.push(fpVecs[0].clone());
          fpLine = this._createProgressivePolyline(fpVecs, 0xf4d9ae, 0.78);
          fpLine.visible = false;
          group.add(fpLine);
        }

        const deferredSet = new Set(Array.isArray(bpMeta.rawDeferredParts) ? bpMeta.rawDeferredParts : []);
        const resolveBpStudioPart = (el) => {
          const pid = String(el?.partId || '');
          const tag = String(el?.tag || '');
          const kind = String(el?.kind || '');
          const mk = String(el?.matKind || '');
          if (mk === 'emissive' || mk === 'water' || mk === 'foliage' || mk === 'soil') return null;
          if (tag === 'gate_pillar' || pid === 'gate' || pid === 'frame') return 'gateFence';
          if (pid === 'wall') return 'walls';
          if (pid === 'roof' || kind === 'hip_roof' || kind === 'gable_roof') return 'roof';
          if (pid === 'door') return 'mainDoor';
          if (pid === 'window') return 'windows';
          if (pid === 'railing') return 'railing';
          if (pid === 'slab' || pid === 'cornice') return 'balcony';
          if (['louvers', 'soffit', 'column', 'facade', 'pergola'].includes(pid)) return 'facade';
          if (['plinth', 'planter'].includes(pid) || mk === 'yard') return 'garden';
          return null;
        };
        const applyRawDeferredIfNeeded = (targetKey, mesh) => {
          if (!mesh || !mesh.material || !deferredSet.has(targetKey)) return;
          mesh.material = mesh.material.clone();
          if (!(mesh.material.transparent && (mesh.material.opacity ?? 1) < 0.95)) {
            mesh.material.color.set('#DDD9D1');
            mesh.material.map = null;
            mesh.material.bumpMap = null;
            mesh.material.roughness = 0.86;
            mesh.material.metalness = 0.02;
          } else {
            mesh.material.color.set('#E6ECEF');
          }
          mesh.material.needsUpdate = true;
          mesh.userData._rawBaseColor = mesh.material.color.clone();
          mesh.userData._rawRoughness = mesh.material.roughness;
          mesh.userData._rawMetalness = mesh.material.metalness;
        };

        const builtItems = [];
        elements.forEach((el) => {
          const obj = buildBlueprintElementObject(el, bpMeta, {
            makeMaterial,
            onSubMesh: (studioPartId, mesh) => {
              if (mesh.material) {
                mesh.material.clippingPlanes = [this.sectionPlane];
              }
              const targetKey = studioPartId === 'wall' ? 'walls' : studioPartId;
              if (targetKey && this.materialTargets[targetKey]) {
                applyRawDeferredIfNeeded(targetKey, mesh);
                this.materialTargets[targetKey].push(mesh);
              }
            },
            onElementMesh: (elem, mesh) => {
              const targetKey = resolveBpStudioPart(elem);
              if (targetKey && this.materialTargets[targetKey]) {
                applyRawDeferredIfNeeded(targetKey, mesh);
                this.materialTargets[targetKey].push(mesh);
              }
            },
          });
          obj.updateMatrixWorld(true);
          const box = new THREE.Box3().setFromObject(obj);
          const fallbackPos = Array.isArray(el?.pos) ? el.pos : [0, baseY, 0];
          const fallbackSz = Array.isArray(el?.size) ? el.size : [0.5, 0.5, 0.5];
          const validBox = !box.isEmpty() && Number.isFinite(box.min.x) && Number.isFinite(box.max.x);
          const minX = validBox ? box.min.x : (Number(fallbackPos[0]) || 0) - (Number(fallbackSz[0]) || 0.5) * 0.5;
          const maxX = validBox ? box.max.x : (Number(fallbackPos[0]) || 0) + (Number(fallbackSz[0]) || 0.5) * 0.5;
          const minY = validBox ? box.min.y : (Number(fallbackPos[1]) || baseY) - (Number(fallbackSz[1]) || 0.5) * 0.5;
          const maxY = validBox ? box.max.y : (Number(fallbackPos[1]) || baseY) + (Number(fallbackSz[1]) || 0.5) * 0.5;
          const minZ = validBox ? box.min.z : (Number(fallbackPos[2]) || 0) - (Number(fallbackSz[2]) || 0.5) * 0.5;
          const maxZ = validBox ? box.max.z : (Number(fallbackPos[2]) || 0) + (Number(fallbackSz[2]) || 0.5) * 0.5;

          const cx = Number.isFinite((minX + maxX) * 0.5) ? (minX + maxX) * 0.5 : 0;
          const cy = Number.isFinite((minY + maxY) * 0.5) ? (minY + maxY) * 0.5 : 0;
          const cz = Number.isFinite((minZ + maxZ) * 0.5) ? (minZ + maxZ) * 0.5 : 0;
          const safeMinY = Number.isFinite(minY) ? minY : 0;

          const itemPivot = new THREE.Group();
          itemPivot.position.set(cx, safeMinY, cz);
          itemPivot.visible = false;
          obj.position.set(obj.position.x - cx, obj.position.y - safeMinY, obj.position.z - cz);
          itemPivot.add(obj);
          group.add(itemPivot);

          builtItems.push({ pivot: itemPivot, cx, cy, cz, minY: safeMinY });
        });

        animFn = (t) => {
          if (t >= 0.999) {
            if (fpLine) {
              fpLine.visible = true;
              this._updateLineProgress(fpLine, 1);
            }
            builtItems.forEach((item) => {
              item.pivot.visible = true;
              item.pivot.scale.set(1, 1, 1);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            });
            this.activeCommandWorldPos.delete(cmd.id);
            return;
          }

          if (fpLine) {
            fpLine.visible = t > 0.001;
            this._updateLineProgress(fpLine, clamp(t / 0.35, 0, 1));
          }

          const count = builtItems.length;
          if (count === 0) {
            this.activeCommandWorldPos.delete(cmd.id);
            return;
          }
          const span = count <= 1 ? 1.0 : Math.min(0.42, Math.max(0.14, 2.2 / count));
          let activeItem = null;
          let latestRevealed = null;

          builtItems.forEach((item, idx) => {
            const startAt = count <= 1 ? 0 : (idx / (count - 1)) * (1 - span);
            const localT = clamp((t - startAt) / span, 0, 1);
            if (localT <= 0.001) {
              item.pivot.visible = false;
              return;
            }
            item.pivot.visible = true;
            latestRevealed = item;
            if (localT < 0.99) {
              activeItem = item;
            }
            const e = easeOutCubic(localT);
            if (animMode === 'staggerGrowXZ' || animMode === 'growXZ') {
              const s = Math.max(0.01, e);
              item.pivot.scale.set(s, 1, s);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            } else if (animMode === 'staggerExtrudeUp' || animMode === 'extrudeUp') {
              item.pivot.scale.set(1, Math.max(0.01, e), 1);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            } else if (animMode === 'staggerRise') {
              const xz = 0.4 + 0.6 * e;
              item.pivot.scale.set(xz, Math.max(0.01, e), xz);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            } else if (animMode === 'staggerFitIn' || animMode === 'popScale') {
              const s = 0.2 + 0.8 * e;
              item.pivot.scale.set(s, Math.max(0.01, e), s);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            } else if (animMode === 'staggerSlideIn' || animMode === 'staggerIn') {
              const s = Math.max(0.01, e);
              item.pivot.scale.set(s, s, s);
              item.pivot.position.set(item.cx, item.minY + (1 - e) * 0.22, item.cz);
            } else if (animMode === 'staggerRoofAssemble' || animMode === 'dropSettle') {
              const xz = 0.72 + 0.28 * e;
              item.pivot.scale.set(xz, Math.max(0.01, e), xz);
              item.pivot.position.set(item.cx, item.minY + (1 - e) * 0.45, item.cz);
            } else if (animMode === 'staggerGrowFromGround' || animMode === 'growFromGround') {
              const xz = 0.22 + 0.78 * e;
              item.pivot.scale.set(xz, Math.max(0.01, e), xz);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            } else {
              const s = Math.max(0.01, e);
              item.pivot.scale.set(s, s, s);
              item.pivot.position.set(item.cx, item.minY, item.cz);
            }
          });

          const track = activeItem || latestRevealed || builtItems[0];
          if (track) {
            this.activeCommandWorldPos.set(cmd.id, [track.cx, track.cy, track.cz]);
          }
        };
        break;
      }

      case 'setExactCameraGoal': {
        const goalPos = Array.isArray(p.cameraPos) ? new THREE.Vector3(...p.cameraPos) : null;
        const goalTarget = Array.isArray(p.cameraTarget) ? new THREE.Vector3(...p.cameraTarget) : null;
        const startPos = this.camera.position.clone();
        const startTarget = this.controls.target.clone();
        if (goalPos && goalTarget) {
          this.cameraGoalActive = false;
          this.autoInspectOrbit = false;
          animFn = (t) => {
            const et = easeOutCubic(t);
            this.camera.position.lerpVectors(startPos, goalPos, et);
            this.controls.target.lerpVectors(startTarget, goalTarget, et);
            this.controls.update();
          };
        }
        break;
      }

      default:
        break;
    }

    return { group, layer: cmd.layer, animFn, cmd };
  }

  resize() {
    if (this.disposed || !this.container || !this.renderer) return;
    const w = Math.max(300, this.container.clientWidth);
    const h = Math.max(240, this.container.clientHeight);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _afterDraw(cb) {
    const gl = this.renderer.getContext();
    const sync = gl?.fenceSync ? gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0) : null;
    if (sync && gl.flush) {
      gl.flush();
      const poll = () => {
        if (this.disposed) return;
        const st = gl.getSyncParameter(sync, gl.SYNC_STATUS);
        if (st === gl.UNSIGNALED) {
          this.frameId = window.setTimeout(poll, 6);
        } else {
          gl.deleteSync(sync);
          this.frameId = window.setTimeout(cb, 72);
        }
      };
      this.frameId = window.setTimeout(poll, 6);
    } else {
      this.frameId = window.setTimeout(cb, 72);
    }
  }

  _startLoop() {
    const tick = () => {
      if (this.disposed) return;
      const dt = Math.min(0.08, this.clock.getDelta() || 0.016);
      this.elapsedWave += dt;

      // Gentle slow ambient light wave drifting softly beneath the CAD grid
      if (this.underGridWave) {
        const drift = Math.sin(this.elapsedWave * 0.48);
        this.underGridWave.position.x = drift * 2.2;
        this.underGridWave.position.z = Math.cos(this.elapsedWave * 0.36) * 2.2;
        this.underGridWave.material.opacity = 0.56 + Math.sin(this.elapsedWave * 0.7) * 0.14;
      }

      if (this.cameraGoalActive) {
        const k = 1 - Math.exp(-2.2 * dt);
        this.camera.position.lerp(_camGoalPos, k);
        this.controls.target.lerp(_camGoalTarget, k);
        if (this.camera.position.distanceTo(_camGoalPos) < 0.02) {
          this.cameraGoalActive = false;
        }
      } else if (this.autoInspectOrbit) {
        const r = Math.hypot(this.camera.position.x, this.camera.position.z);
        const ang = Math.atan2(this.camera.position.z, this.camera.position.x) + dt * 0.45;
        this.camera.position.x = Math.cos(ang) * r;
        this.camera.position.z = Math.sin(ang) * r;
      }

      this.controls.update();
      this.renderer.render(this.scene, this.camera);

      if (typeof this.callbacks.onFrame === 'function') {
        this.callbacks.onFrame();
      }

      if (isSoftwareGl) {
        this._afterDraw(tick);
      } else {
        this.frameId = window.requestAnimationFrame(tick);
      }
    };

    this.frameId = window.requestAnimationFrame(tick);
  }

  dispose() {
    this.disposed = true;
    window.cancelAnimationFrame(this.frameId);
    window.clearTimeout(this.frameId);
    this.resizeObserver?.disconnect();
    this.renderer?.domElement?.removeEventListener('webglcontextlost', this._onContextLost);
    this.renderer?.domElement?.removeEventListener('webglcontextrestored', this._onContextRestored);
    this.resetScene();
    this._disposeObject3D(this.scene);
    this.envRT?.dispose();
    this.controls?.dispose();
    this.renderer?.dispose();
  }
}
