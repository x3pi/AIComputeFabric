import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { WalkthroughController } from './walkthroughController.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import {
  applyClippingPlaneToGroup,
  loadOptimizedCadFabricGlb,
  setCadFabricGlbXray,
} from '../cadfabric/glbOptimizer.js';
import {
  buildBlueprintElementObject,
  buildCurvedCornerSlabGeo,
  buildJapaneseHipRoofGroup,
  buildPitchedGableRoofGroup,
  computeBlueprintFinalCamera,
  createBlueprintMaterial,
  createBlueprintTexture,
  makeSegmentCylinderGeo,
  sanitizeExteriorTreesInBlueprint,
} from './blueprint3dMeshFactory.js';
import { findMaterialDef, getThreeTextureForMaterial } from './materialLibrary.js';
import { DecoupledAssetInstancer } from './decoupledAssetInstancer.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { BUILD_SEQUENCE_STEPS } from '../data/stagesData.js';
export { BUILD_SEQUENCE_STEPS };

/**
 * AI Architect Interactive 3D Architectural Engine (Pure Vanilla JS + Three.js)
 *
 * - Builds a real composite multi-part 3D house from Stage 01 specs (landWidth, landLength, floors, style, roofType)
 * - Every architectural element is an individually raycast-selectable & editable 3D mesh group:
 *   walls, facade, roof, mainDoor, windows, balcony, railing, gateFence, garden
 * - Dedicated 3D Structural X-Ray frame (Stage 07): foundation, columns, beams, slabs, stairs, roofStructure
 * - Dedicated 3D MEP color-coded conduit tubes (Stage 08): electric, lighting, waterSupply, waterDrain, hvac, other
 * - Dedicated 10-step luminous AI construction & scan animation + localized single-part scan sweep
 * - Dedicated Exploded BIM View (Stage 05), real clipping plane section cut, 2D top-down camera, and BOQ-to-3D highlight (Stage 09)
 * - Transparent WebGL canvas (alpha: true) so Warm Titanium waves remain the backdrop (NEVER black!)
 */

const _vec3A = new THREE.Vector3();
const _vec3B = new THREE.Vector3();
const _projVec = new THREE.Vector3();
const _orbitAxisY = new THREE.Vector3(0, 1, 0);
const _box3 = new THREE.Box3();
const _mouse = new THREE.Vector2();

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

export class House3DEngine {
  constructor(containerEl, callbacks = {}) {
    this.container = containerEl;
    this.callbacks = callbacks;
    this.disposed = false;
    this.paused = false;
    this._loopRunning = false;
    this.frameId = 0;
    this._lastTickTs = performance.now();
    this.raycaster = new THREE.Raycaster();

    this.partMeshes = new Map(); // partId -> Mesh[]
    this.floorGroups = [];
    this.structuralGroups = new Map();
    this.mepGroups = new Map();
    this.wireframeLines = [];
    this.edgePaths = [];
    this.clickableMeshes = [];

    this.currentSpecKey = '';
    this.selectedPartId = 'facade';
    this.highlightedPartIds = new Set();
    this.stageMode = 2; // 1..10
    this.lightingMode = 'daylight'; // 'daylight' | 'sunset' | 'night'
    this.explodedTarget = 0;
    this.explodedCurrent = 0;
    this.concealedViewMode = 'xray'; // 'xray' | 'cutaway' | 'realistic'
    this.archShellClipOnly = false;
    this.sectionCutEnabled = false;
    this.sectionCutTarget = 0.25;
    this.sectionClipPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 100);
    this.hideRoof = false;
    this.hideWalls = false;

    // 10-step build sequence & localized part scan animation state
    this.buildProgress = 1; // 0..1 (1 = fully constructed)
    this.buildAnimActive = false;
    this.awaitingSynthesis = false;
    this.buildAnimDuration = 5.4;
    this.buildAnimElapsed = 0;
    this.buildSpeed = 1;
    this.buildClipPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 100);
    this._clayRevealed = true;
    this._lastState = null;

    this.localScanActive = false;
    this.localScanElapsed = 0;
    this.localScanBounds = { minY: 0, maxY: 6, centerX: 0, centerZ: 0, sizeX: 5, sizeZ: 8 };

    // Smooth camera transitions (canceled immediately on manual user drag)
    this.cameraGoalPos = null;
    this.cameraGoalTarget = null;

    // Stage 03 — 3D Financial Analysis HUD state (strictly scoped to Stage 03)
    this.stage3Active = false;
    this.stage3AutoRotate = false;
    this.orbit360 = false;
    this.stage3ScanActive = false;
    this.stage3ScanProgress = 1;
    this.stage3ScanParts = new Set();
    this.stage3FocusParts = new Set();
    this._lastHoverRaycastTs = 0;
    this._lastHoveredPartId = null;

    this._initRendererAndScene();
    this._initLights();
    this._initGroundAndHelpers();
    this._bindInteractions();
    this._startLoop();
  }

  _initRendererAndScene() {
    const width = Math.max(320, this.container.clientWidth || 720);
    const height = Math.max(260, this.container.clientHeight || 480);

    this.scene = new THREE.Scene();

    this.camera = new THREE.PerspectiveCamera(40, width / height, 0.2, 220);
    this.camera.position.set(14, 10.5, 16.5);

    this.renderer = new THREE.WebGLRenderer({
      antialias: !isSoftwareGl,
      alpha: true,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: false,
    });
    this.renderer.setSize(width, height);
    this.renderer.setPixelRatio(isSoftwareGl ? 1 : Math.min(window.devicePixelRatio, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 0.96;
    this.renderer.shadowMap.enabled = !isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.localClippingEnabled = true;
    this.renderer.setClearColor(0x000000, 0);

    this.maxAnisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy() || 4);

    // Studio environment maps for daylight, golden hour sunset, and blue hour night
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envRT = pmrem.fromScene(new RoomEnvironment(), 0.04);
    const buildSkyEnv = (topHex, horizonHex, groundHex, sunHex) => {
      const envScene = new THREE.Scene();
      const domeCanvas = document.createElement('canvas');
      domeCanvas.width = 128;
      domeCanvas.height = 64;
      const dCtx = domeCanvas.getContext('2d');
      if (dCtx) {
        const g = dCtx.createLinearGradient(0, 0, 0, 64);
        g.addColorStop(0.0, topHex);
        g.addColorStop(0.48, horizonHex);
        g.addColorStop(0.54, groundHex);
        g.addColorStop(1.0, groundHex);
        dCtx.fillStyle = g;
        dCtx.fillRect(0, 0, 128, 64);
        dCtx.fillStyle = sunHex;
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
      const rt = pmrem.fromScene(envScene, 0.04);
      dome.geometry.dispose();
      dome.material.dispose();
      dTex.dispose();
      return rt;
    };
    this._envMaps = {
      daylight: buildSkyEnv('#9EC7EB', '#F3ECE2', '#7E7972', '#FFF4DC'),
      sunset: buildSkyEnv('#495B82', '#FFBA86', '#564E49', '#FFD19A'),
      night: buildSkyEnv('#0D182C', '#24385B', '#1C2026', '#AECBFF'),
    };
    this._bpTexCache = new Map();
    this.scene.environment = this._envMaps.daylight.texture;
    pmrem.dispose();

    this.renderer.domElement.className = 'studio-webgl-canvas';
    this.renderer.domElement.style.display = 'block';
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.container.innerHTML = '';
    this.container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = !isSoftwareGl;
    this.controls.dampingFactor = 0.07;
    this.controls.maxPolarAngle = Math.PI * 0.49;
    this.controls.minDistance = 6;
    this.controls.maxDistance = 90;
    this.controls.target.set(0, 3.6, 0);
    this.controls.update();

    this.controls.addEventListener('start', () => {
      this.cameraGoalPos = null;
      this.cameraGoalTarget = null;
      this.stage3AutoRotate = false;
      if (this.orbit360) {
        this.orbit360 = false;
        if (typeof this.callbacks.onOrbitStop === 'function') {
          this.callbacks.onOrbitStop();
        }
      }
    });

    this._onContextLost = (e) => {
      e.preventDefault();
      window.cancelAnimationFrame(this.frameId);
      window.clearTimeout(this.frameId);
    };
    this._onContextRestored = () => {
      if (!this.disposed) {
        if (this._lastState) this.syncFromState(this._lastState);
        this._startLoop();
      }
    };
    this.renderer.domElement.addEventListener('webglcontextlost', this._onContextLost, false);
    this.renderer.domElement.addEventListener('webglcontextrestored', this._onContextRestored, false);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
  }

  _initLights() {
    this.hemiLight = new THREE.HemisphereLight(0xdce6f2, 0x7d746b, 0.85);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xfff1dc, 1.75);
    this.keyLight.position.set(16, 24, 14);
    this.keyLight.castShadow = !isSoftwareGl;
    if (!isSoftwareGl) {
      this.keyLight.shadow.mapSize.set(2048, 2048);
      this.keyLight.shadow.camera.left = -16;
      this.keyLight.shadow.camera.right = 16;
      this.keyLight.shadow.camera.top = 16;
      this.keyLight.shadow.camera.bottom = -16;
      this.keyLight.shadow.bias = -0.0005;
      this.keyLight.shadow.normalBias = 0.02;
    }
    this.scene.add(this.keyLight);

    this.rimLight = new THREE.DirectionalLight(0xf4d9ae, 0.65);
    this.rimLight.position.set(-14, 12, -16);
    this.scene.add(this.rimLight);

    this.warmInteriorLight = new THREE.PointLight(0xffcf8d, 0.4, 22);
    this.warmInteriorLight.position.set(0, 2.6, 1.2);
    this.scene.add(this.warmInteriorLight);
  }

  _initGroundAndHelpers() {
    this.rootGroup = new THREE.Group();
    this.scene.add(this.rootGroup);

    this.structureRoot = new THREE.Group();
    this.structureRoot.visible = false;
    this.scene.add(this.structureRoot);

    this.mepRoot = new THREE.Group();
    this.mepRoot.visible = false;
    this.scene.add(this.mepRoot);

    this.subterraneanContextGroup = new THREE.Group();
    this.subterraneanContextGroup.visible = false;
    this.scene.add(this.subterraneanContextGroup);

    this.cadfabricGlbGroup = new THREE.Group();
    this.cadfabricGlbGroup.visible = false;
    this.scene.add(this.cadfabricGlbGroup);
    this.clashMarkersGroup = new THREE.Group();
    this.clashMarkersGroup.visible = false;
    this.scene.add(this.clashMarkersGroup);
    this.cfPartMeshes = new Map();
    this.cfClickableMeshes = [];
    this.activeGlbUrl = '';
    this.glbLoadedReady = false;
    this.glbBounds = null;
    this._cfGlbModelRoot = null;
    this._sovereignSketchGroup = null;
    this._sovereignMeshSketchGroup = null;
    this._clashSig = '';

    // Luminous Champagne Architectural Grid
    this.gridGroup = new THREE.Group();
    this.gridHelper = new THREE.GridHelper(28, 28, 0xf4d9ae, 0xd8dfe6);
    this.gridHelper.material.transparent = true;
    this.gridHelper.material.opacity = 0.24;
    this.gridHelper.position.y = -0.02;
    this.gridGroup.add(this.gridHelper);

    // Subtle Radial Contact Shadow Plane
    const shadowCanvas = document.createElement('canvas');
    shadowCanvas.width = 256;
    shadowCanvas.height = 256;
    const sCtx = shadowCanvas.getContext('2d');
    if (sCtx) {
      const grad = sCtx.createRadialGradient(128, 128, 12, 128, 128, 122);
      grad.addColorStop(0, 'rgba(32, 38, 46, 0.48)');
      grad.addColorStop(0.55, 'rgba(42, 48, 56, 0.22)');
      grad.addColorStop(1, 'rgba(42, 48, 56, 0)');
      sCtx.fillStyle = grad;
      sCtx.fillRect(0, 0, 256, 256);
    }
    const shadowTex = new THREE.CanvasTexture(shadowCanvas);
    const contactMat = new THREE.MeshBasicMaterial({
      map: shadowTex,
      transparent: true,
      depthWrite: false,
      opacity: 0.72,
    });
    this.contactPlane = new THREE.Mesh(new THREE.PlaneGeometry(24, 24), contactMat);
    this.contactPlane.rotation.x = -Math.PI / 2;
    this.contactPlane.position.y = -0.01;
    this.gridGroup.add(this.contactPlane);

    // Soft Glowing Pedestal Ring beneath house
    const ringGeo = new THREE.RingGeometry(8.6, 8.78, 72);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xf4d9ae,
      transparent: true,
      opacity: 0.5,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    this.pedestalRing = new THREE.Mesh(ringGeo, ringMat);
    this.pedestalRing.rotation.x = -Math.PI / 2;
    this.pedestalRing.position.y = 0.01;
    this.gridGroup.add(this.pedestalRing);

    this.scene.add(this.gridGroup);

    // Luminous Champagne Scan Plane (horizontal light veil)
    const scanGeo = new THREE.BoxGeometry(10, 0.08, 16);
    const scanMat = new THREE.MeshBasicMaterial({
      color: 0xf4d9ae,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    this.scanPlane = new THREE.Mesh(scanGeo, scanMat);
    this.scanPlane.visible = false;
    this.scene.add(this.scanPlane);

    // Luminous AI Stylus / Pen Spark Orb tracing edges during construction
    const stylusGeo = new THREE.SphereGeometry(0.16, 14, 14);
    const stylusMat = new THREE.MeshBasicMaterial({
      color: 0xfff4d6,
      transparent: true,
      opacity: 0.96,
    });
    this.stylusOrb = new THREE.Mesh(stylusGeo, stylusMat);
    const haloGeo = new THREE.SphereGeometry(0.36, 12, 12);
    const haloMat = new THREE.MeshBasicMaterial({
      color: 0xf4d9ae,
      transparent: true,
      opacity: 0.42,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.stylusOrb.add(new THREE.Mesh(haloGeo, haloMat));
    this.stylusOrb.visible = false;
    this.scene.add(this.stylusOrb);

    // Static Stage 03 subtle bounding guides (NEVER shown in interactive user Measure Mode)
    this.measureGroup = new THREE.Group();
    this.measureGroup.visible = false;
    this.scene.add(this.measureGroup);

    // Interactive User 2-Point 3D Distance Measurement Group (real raycast hits + scaled meters)
    this.userMeasureGroup = new THREE.Group();
    this.scene.add(this.userMeasureGroup);
    this.measureActive = false;
    this.measureDraftStart = null;
    this.measureHoverPoint = null;
    this.measureHoverMeters = null;
    this.measurements = [];
    this.realScale = { x: 1, y: 1, z: 1 };
    this.houseBounds = null;
    this._measureGroundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    this._measurePreviewLine = null;
    this._measureStartDot = null;
    this._measureHoverDot = null;

    // Stage 03 thin horizontal champagne financial scan frame (no harsh neon, strictly refined)
    this.budgetScanGroup = new THREE.Group();
    const bScanGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 0.012, 1));
    const bScanLineMat = new THREE.LineBasicMaterial({
      color: 0xf4d9ae,
      transparent: true,
      opacity: 0.88,
    });
    this.budgetScanOutline = new THREE.LineSegments(bScanGeo, bScanLineMat);
    const bScanVeilGeo = new THREE.PlaneGeometry(1, 1);
    const bScanVeilMat = new THREE.MeshBasicMaterial({
      color: 0xf4d9ae,
      transparent: true,
      opacity: 0.14,
      side: THREE.DoubleSide,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    this.budgetScanVeil = new THREE.Mesh(bScanVeilGeo, bScanVeilMat);
    this.budgetScanVeil.rotation.x = -Math.PI / 2;
    this.budgetScanGroup.add(this.budgetScanOutline);
    this.budgetScanGroup.add(this.budgetScanVeil);
    this.budgetScanGroup.visible = false;
    this.scene.add(this.budgetScanGroup);
  }

  _clearGroup(group) {
    while (group.children.length > 0) {
      const child = group.children[0];
      group.remove(child);
      child.traverse((obj) => {
        if (obj.geometry) obj.geometry.dispose();
        if (obj.material) {
          if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
          else obj.material.dispose();
        }
      });
    }
  }

  _registerPartMesh(partId, mesh, clickable = true, preserveIntrinsic = false) {
    mesh.userData.partId = partId;
    if (mesh.material) {
      const matSnap = {
        color: mesh.material.color ? mesh.material.color.getHex() : 0xffffff,
        roughness: mesh.material.roughness ?? 0.65,
        metalness: mesh.material.metalness ?? 0.05,
        transparent: Boolean(mesh.material.transparent),
        opacity: mesh.material.opacity ?? 1,
        depthWrite: mesh.material.depthWrite !== false,
        map: mesh.material.map || null,
        emissive: mesh.material.emissive ? mesh.material.emissive.getHex() : 0x000000,
        emissiveIntensity: mesh.material.emissiveIntensity ?? 0,
      };
      mesh.userData._baseMatProps = matSnap;
      if (preserveIntrinsic) {
        mesh.userData.preserveIntrinsicMaterial = true;
        mesh.userData._intrinsicMatProps = matSnap;
      }
    }
    if (!this.partMeshes.has(partId)) this.partMeshes.set(partId, []);
    this.partMeshes.get(partId).push(mesh);
    if (clickable) this.clickableMeshes.push(mesh);

    // Add subtle glowing architectural wireframe edges for AI build animation
    if (mesh.geometry && clickable) {
      const edges = new THREE.EdgesGeometry(mesh.geometry, 24);
      const lineMat = new THREE.LineBasicMaterial({
        color: partId === 'roof' || partId === 'facade' ? 0xf4d9ae : 0xf7f5f0,
        transparent: true,
        opacity: 0,
      });
      const lineSeg = new THREE.LineSegments(edges, lineMat);
      mesh.add(lineSeg);
      this.wireframeLines.push(lineSeg);
    }
  }

  _resolveHouseTypeId(state) {
    const req = state?.requirements || {};
    const tpl = state?.selectedDesignTemplate;
    if (req.houseTypeId) return req.houseTypeId;
    if (tpl?.houseType) return tpl.houseType;
    const holo = req.holoModelId || '';
    const map = {
      'holo-villa-pool': 'biet-thu',
      'holo-villa-jp': 'biet-thu',
      'holo-bungalow-mod': 'nha-cap-4',
      'holo-gable': 'nha-tien-che',
      'holo-garden': 'nha-vuon',
      'holo-shophouse': 'shophouse',
      'holo-row': 'nha-pho-lien-ke',
      'holo-apartment': 'can-ho-dich-vu',
      'holo-boarding': 'nha-tro',
    };
    return map[holo] || 'nha-pho';
  }

  /**
   * Builds a true 4-slope Japanese Hip Roof with horizontal ridge beam, planar UVs,
   * dark fascia eaves, warm timber soffit underside, hip/ridge caps, and subtle tile steps.
   */
  _createTrueHipRoofGeometry(w, l, h) {
    const hw = w * 0.5;
    const hl = l * 0.5;
    const ridgeAlongZ = l >= w;
    const halfSpan = ridgeAlongZ ? hw : hl;
    const halfRidge = Math.max(0.28, (ridgeAlongZ ? hl : hw) - halfSpan * 0.65);

    const fl = [-hw, 0, hl];
    const fr = [hw, 0, hl];
    const br = [hw, 0, -hl];
    const bl = [-hw, 0, -hl];
    const rA = ridgeAlongZ ? [0, h, halfRidge] : [halfRidge, h, 0];
    const rB = ridgeAlongZ ? [0, h, -halfRidge] : [-halfRidge, h, 0];

    const tris = ridgeAlongZ
      ? [
          [fl, fr, rA], // front slope
          [fr, br, rA], // right slope 1
          [br, rB, rA], // right slope 2
          [br, bl, rB], // back slope
          [bl, fl, rB], // left slope 1
          [fl, rA, rB], // left slope 2
        ]
      : [
          [fl, fr, rA],
          [fl, rA, rB],
          [fr, br, rA],
          [br, bl, rB],
          [br, rB, rA],
          [bl, fl, rB],
        ];

    const positions = [];
    const uvs = [];
    tris.forEach(([a, b, c]) => {
      positions.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
      uvs.push(
        (a[0] + hw) / Math.max(1, w),
        (a[2] + hl) / Math.max(1, l),
        (b[0] + hw) / Math.max(1, w),
        (b[2] + hl) / Math.max(1, l),
        (c[0] + hw) / Math.max(1, w),
        (c[2] + hl) / Math.max(1, l)
      );
    });

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    geo.computeVertexNormals();
    return { geo, rA, rB, fl, fr, br, bl };
  }

  _buildJapaneseHipRoof(targetGroup, spanW, spanL, ridgeH, roofMat, { addSecondaryFront = false } = {}) {
    const eaveW = spanW + 1.05;
    const eaveL = spanL + 1.05;
    const { geo, rA, rB, fl, fr, br, bl } = this._createTrueHipRoofGeometry(eaveW, eaveL, ridgeH);
    const mainRoof = new THREE.Mesh(geo, roofMat);
    mainRoof.position.y = 0.24;
    mainRoof.castShadow = true;
    mainRoof.receiveShadow = true;
    this._registerPartMesh('roof', mainRoof, true);
    targetGroup.add(mainRoof);

    // Warm oak timber eave soffit ceiling underside + dark fascia rim frame
    const soffitMesh = new THREE.Mesh(
      new THREE.BoxGeometry(eaveW - 0.14, 0.08, eaveL - 0.14),
      new THREE.MeshStandardMaterial({ color: 0xba8856, roughness: 0.56, metalness: 0.04 })
    );
    soffitMesh.position.y = 0.16;
    this._registerPartMesh('facade', soffitMesh, true);
    targetGroup.add(soffitMesh);

    const fasciaMat = new THREE.MeshStandardMaterial({ color: 0x2c323b, roughness: 0.42, metalness: 0.35 });
    const fascia = new THREE.Mesh(new THREE.BoxGeometry(eaveW + 0.08, 0.16, eaveL + 0.08), fasciaMat);
    fascia.position.y = 0.22;
    this._registerPartMesh('roof', fascia, true, true);
    targetGroup.add(fascia);

    // Subtle recessed warm LED eave glow
    const ledRim = new THREE.Mesh(
      new THREE.BoxGeometry(eaveW - 0.36, 0.04, eaveL - 0.36),
      new THREE.MeshBasicMaterial({ color: 0xffd79c })
    );
    ledRim.position.y = 0.11;
    this._registerPartMesh('roof', ledRim, false, true);
    targetGroup.add(ledRim);

    // Crisp horizontal ridge cap + 4 hip ridge caps
    const capMat = new THREE.MeshStandardMaterial({ color: 0x323942, roughness: 0.38, metalness: 0.42 });
    const addRidgeSeg = (p1, p2, rad = 0.08) => {
      const segGeo = this._makeSegmentCylinderGeo(
        new THREE.Vector3(p1[0], p1[1] + 0.25, p1[2]),
        new THREE.Vector3(p2[0], p2[1] + 0.25, p2[2]),
        rad,
        8
      );
      if (segGeo) {
        const seg = new THREE.Mesh(segGeo, capMat);
        this._registerPartMesh('roof', seg, true, true);
        targetGroup.add(seg);
      }
    };
    addRidgeSeg(rA, rB, 0.095);
    const ridgeAlongZ = eaveL >= eaveW;
    if (ridgeAlongZ) {
      addRidgeSeg(fl, rA, 0.075);
      addRidgeSeg(fr, rA, 0.075);
      addRidgeSeg(br, rB, 0.075);
      addRidgeSeg(bl, rB, 0.075);
    } else {
      addRidgeSeg(fl, rB, 0.075);
      addRidgeSeg(bl, rB, 0.075);
      addRidgeSeg(fr, rA, 0.075);
      addRidgeSeg(br, rA, 0.075);
    }

    if (addSecondaryFront && spanW >= 5.2) {
      const subW = spanW * 0.56;
      const subL = spanL * 0.44;
      const sub = this._createTrueHipRoofGeometry(subW + 0.65, subL + 0.65, ridgeH * 0.66);
      const subMesh = new THREE.Mesh(sub.geo, roofMat.clone());
      subMesh.position.set(spanW * 0.18, 0.08, spanL * 0.30);
      subMesh.castShadow = true;
      this._registerPartMesh('roof', subMesh, true);
      targetGroup.add(subMesh);
    }
  }

  _buildPitchedGableRoof(
    targetGroup,
    spanW,
    spanL,
    ridgeH,
    roofMat,
    { overhangX = 0.48, overhangZ = 0.48, addFrontSubGable = false, standingSeam = false } = {}
  ) {
    const halfSpan = spanW * 0.5 + overhangX;
    const totalDepth = spanL + overhangZ * 2;
    const slopeAngle = Math.atan2(ridgeH, halfSpan);
    const slopeLen = Math.hypot(halfSpan, ridgeH) + 0.08;

    // Extruded triangular gable wall tympanums
    const wallShape = new THREE.Shape();
    wallShape.moveTo(-spanW * 0.5, 0);
    wallShape.lineTo(0, ridgeH - 0.04);
    wallShape.lineTo(spanW * 0.5, 0);
    wallShape.closePath();
    const gableWallGeo = new THREE.ExtrudeGeometry(wallShape, { depth: spanL, bevelEnabled: false });
    gableWallGeo.translate(0, 0.14, -spanL * 0.5);
    const gableWall = new THREE.Mesh(
      gableWallGeo,
      new THREE.MeshStandardMaterial({ color: 0xf2eee7, roughness: 0.76, metalness: 0.02 })
    );
    gableWall.castShadow = true;
    this._registerPartMesh('walls', gableWall, true);
    targetGroup.add(gableWall);

    // Warm oak soffit ceiling planks under gable eaves
    const soffitMat = new THREE.MeshStandardMaterial({ color: 0xb98654, roughness: 0.54, metalness: 0.04 });
    [-1, 1].forEach((side) => {
      const slopeWing = new THREE.Mesh(new THREE.BoxGeometry(slopeLen, 0.13, totalDepth), roofMat.clone());
      slopeWing.position.set(side * halfSpan * 0.5, ridgeH * 0.5 + 0.14, 0);
      slopeWing.rotation.z = -side * slopeAngle;
      slopeWing.castShadow = true;
      slopeWing.receiveShadow = true;
      this._registerPartMesh('roof', slopeWing, true);
      targetGroup.add(slopeWing);

      const soffit = new THREE.Mesh(new THREE.BoxGeometry(slopeLen - 0.12, 0.05, totalDepth - 0.12), soffitMat);
      soffit.position.set(side * halfSpan * 0.5, ridgeH * 0.5 + 0.07, 0);
      soffit.rotation.z = -side * slopeAngle;
      this._registerPartMesh('facade', soffit, true);
      targetGroup.add(soffit);

      // Subtle standing-seam or tile course ribs on roof slope
      const ribCount = standingSeam ? 7 : 6;
      const ribMat = new THREE.MeshStandardMaterial({ color: 0x2c333c, roughness: 0.42, metalness: 0.38 });
      for (let r = 0; r < ribCount; r += 1) {
        const rz = -totalDepth * 0.44 + (r / Math.max(1, ribCount - 1)) * (totalDepth * 0.88);
        const rib = new THREE.Mesh(new THREE.BoxGeometry(slopeLen - 0.06, 0.045, 0.065), ribMat);
        rib.position.set(side * halfSpan * 0.5, ridgeH * 0.5 + 0.22, rz);
        rib.rotation.z = -side * slopeAngle;
        this._registerPartMesh('roof', rib, true, true);
        targetGroup.add(rib);
      }
    });

    // Ridge beam cap
    const ridgeCap = new THREE.Mesh(
      new THREE.CylinderGeometry(0.11, 0.11, totalDepth + 0.08, 12),
      new THREE.MeshStandardMaterial({ color: 0x2c333c, roughness: 0.36, metalness: 0.45 })
    );
    ridgeCap.rotation.x = Math.PI / 2;
    ridgeCap.position.set(0, ridgeH + 0.18, 0);
    this._registerPartMesh('roof', ridgeCap, true, true);
    targetGroup.add(ridgeCap);

    // Optional front accent gable for Mái Thái (with enclosed tympanum, warm soffit & ridge cap)
    if (addFrontSubGable) {
      const subW = Math.min(spanW * 0.56, 4.2);
      const subHalf = subW * 0.5 + 0.24;
      const subH = ridgeH * 0.72;
      const subAngle = Math.atan2(subH, subHalf);
      const subSlopeLen = Math.hypot(subHalf, subH) + 0.06;
      const subDepth = Math.min(spanL * 0.36, 2.8);
      const subZ = spanL * 0.36;

      const subWallShape = new THREE.Shape();
      subWallShape.moveTo(-subW * 0.5, 0);
      subWallShape.lineTo(0, subH - 0.04);
      subWallShape.lineTo(subW * 0.5, 0);
      subWallShape.closePath();
      const subWallGeo = new THREE.ExtrudeGeometry(subWallShape, { depth: subDepth * 0.86, bevelEnabled: false });
      subWallGeo.translate(0, 0.14, subZ - (subDepth * 0.86) * 0.5);
      const subWall = new THREE.Mesh(
        subWallGeo,
        new THREE.MeshStandardMaterial({ color: 0xf2eee7, roughness: 0.76, metalness: 0.02 })
      );
      subWall.castShadow = true;
      this._registerPartMesh('walls', subWall, true);
      targetGroup.add(subWall);

      [-1, 1].forEach((side) => {
        const wing = new THREE.Mesh(new THREE.BoxGeometry(subSlopeLen, 0.12, subDepth), roofMat.clone());
        wing.position.set(side * subHalf * 0.5, subH * 0.5 + 0.14, subZ);
        wing.rotation.z = -side * subAngle;
        wing.castShadow = true;
        this._registerPartMesh('roof', wing, true);
        targetGroup.add(wing);

        const subSoffit = new THREE.Mesh(new THREE.BoxGeometry(subSlopeLen - 0.1, 0.045, subDepth - 0.1), soffitMat);
        subSoffit.position.set(side * subHalf * 0.5, subH * 0.5 + 0.075, subZ);
        subSoffit.rotation.z = -side * subAngle;
        this._registerPartMesh('facade', subSoffit, true);
        targetGroup.add(subSoffit);
      });

      const subRidge = new THREE.Mesh(
        new THREE.CylinderGeometry(0.085, 0.085, subDepth + 0.06, 10),
        new THREE.MeshStandardMaterial({ color: 0x2c333c, roughness: 0.36, metalness: 0.45 })
      );
      subRidge.rotation.x = Math.PI / 2;
      subRidge.position.set(0, subH + 0.17, subZ);
      this._registerPartMesh('roof', subRidge, true, true);
      targetGroup.add(subRidge);
    }
  }

  _buildFloatingCantileverFlatRoof(targetGroup, spanW, spanL, roofMat, { overhang = 0.62, hasSkylight = true } = {}) {
    const rw = spanW + overhang * 2;
    const rl = spanL + overhang * 2;

    // Warm oak soffit underside
    const soffit = new THREE.Mesh(
      new THREE.BoxGeometry(rw - 0.16, 0.08, rl - 0.16),
      new THREE.MeshStandardMaterial({ color: 0xb98552, roughness: 0.54, metalness: 0.04 })
    );
    soffit.position.y = 0.08;
    this._registerPartMesh('facade', soffit, true);
    targetGroup.add(soffit);

    // Main light architectural fascia slab
    const roofDeck = new THREE.Mesh(new THREE.BoxGeometry(rw, 0.24, rl), roofMat);
    roofDeck.position.y = 0.22;
    roofDeck.castShadow = true;
    roofDeck.receiveShadow = true;
    this._registerPartMesh('roof', roofDeck, true);
    targetGroup.add(roofDeck);

    // Dark anodized charcoal top rim cap
    const rimCap = new THREE.Mesh(
      new THREE.BoxGeometry(rw + 0.06, 0.09, rl + 0.06),
      new THREE.MeshStandardMaterial({ color: 0x2c323b, roughness: 0.36, metalness: 0.48 })
    );
    rimCap.position.y = 0.36;
    this._registerPartMesh('roof', rimCap, true, true);
    targetGroup.add(rimCap);

    // Recessed champagne LED perimeter glow
    const ledPerimeter = new THREE.Mesh(
      new THREE.BoxGeometry(rw - 0.28, 0.035, rl - 0.28),
      new THREE.MeshBasicMaterial({ color: 0xffd79b })
    );
    ledPerimeter.position.y = 0.03;
    this._registerPartMesh('roof', ledPerimeter, false, true);
    targetGroup.add(ledPerimeter);

    if (hasSkylight) {
      const skylight = new THREE.Mesh(
        new THREE.BoxGeometry(spanW * 0.34, 0.18, spanL * 0.24),
        new THREE.MeshPhysicalMaterial({
          color: 0xdcebf4,
          roughness: 0.1,
          metalness: 0.15,
          transparent: true,
          opacity: 0.65,
        })
      );
      skylight.position.set(0, 0.44, -spanL * 0.05);
      this._registerPartMesh('roof', skylight, true, true);
      targetGroup.add(skylight);
    }
  }

  /**
   * Rebuilds the complete multi-part 3D house from Stage 01 specs & Stage 02/05/07/08 state.
   */
  syncFromState(state) {
    if (this.disposed) return;
    this._lastState = state;

    const req = state.requirements;
    const ext = state.exterior;
    const bim = state.bim;
    const st = state.structure;

    const tpl = state.selectedDesignTemplate;
    const tplArch = tpl?.architecture || null;
    const previewOv = state.studio?.previewOverlay || null;
    const bp3d = previewOv?.blueprint3d || state.cadfabric?.bundle?.cadModel?.blueprint3d || null;
    const bpSig = bp3d
      ? `bp:${previewOv?.txUid || 'live'}:${bp3d.archetypeId || ''}:${bp3d.roofSig || ''}:${bp3d.elements?.length || 0}`
      : 'nobp';
    const treesSig = Array.isArray(ext.trees)
      ? ext.trees.map((t) => `${t.x},${t.z},${t.scale}`).join(';')
      : 'default';
    const houseTypeId = this._resolveHouseTypeId(state);
    const specKey = [
      houseTypeId,
      req.landWidth,
      req.landLength,
      req.floors,
      req.style,
      ext.roofType,
      ext.doorStyle || 'double-glass',
      ext.doorSize || 'medium',
      ext.doorPosition || 'center',
      ext.doorMaterial || 'Nhôm kính',
      ext.windowCount ?? 3,
      ext.windowStyle || 'sliding',
      ext.windowSize || 'medium',
      ext.windowPosition || 'center',
      ext.balconyStyle || 'cantilever',
      ext.balconyDepth ?? bim.params.balconyDepth,
      ext.railingType || 'glass',
      ext.gateStyle || 'modern-slat',
      treesSig,
      st.foundationType,
      bim.params.floorHeight,
      bim.params.balconyDepth,
      bim.params.mainDoorWidth,
      ext.extras.join(','),
      tpl?.templateId || 'default',
      tplArch?.woodLouvers?.enabled ?? 'd',
      tplArch?.woodLouvers?.position || '',
      tplArch?.stoneAndBrick?.hasGroundStone ?? 'd',
      tplArch?.massing?.curvedCorners ? 1 : 0,
      tplArch?.massing?.hasSideGarage ? 1 : 0,
      tplArch?.doorsAndWindows?.hasAwning ? 1 : 0,
      tplArch?.greeneryLandscape?.density || 'moderate',
      tplArch?.greeneryLandscape?.hasHangingVines ? 1 : 0,
      bpSig,
      state.cadfabric?.rev || 'rev1',
      state.mep?.clashesResolved ? 'mepok' : 'mepraw',
      `${state.cadfabric?.bundle?.cadModel?.mepRuns?.length || 0}:${state.cadfabric?.bundle?.cadModel?.wetFixtures?.length || 0}:${Number(state.cadfabric?.bundle?.cadModel?.mepRuns?.[0]?.startM?.[2] ?? 0).toFixed(3)}`,
      state.cadfabric?.preferGlb
        ? `glb:${state.cadfabric?.projectId || ''}:${state.cadfabric?.rev || ''}`
        : 'demo',
    ].join('|');

    if (specKey !== this.currentSpecKey) {
      this.currentSpecKey = specKey;
      this._buildArchitecture(state);
    }

    this.stageMode = state.currentStage;
    this.selectedPartId = state.studio?.selectedPart || 'facade';
    const cadModelAtm = state.cadfabric?.bundle?.cadModel;
    const atmMode =
      cadModelAtm?.lightingAndAtmosphere?.lighting_mode ||
      cadModelAtm?.facadeGrammar?.atmosphere?.lighting_mode ||
      cadModelAtm?.spec?.lighting_and_atmosphere?.lighting_mode ||
      cadModelAtm?.spec?.facade_grammar?.atmosphere?.lighting_mode;
    const mappedAtmLight = (atmMode === 'twilight' || atmMode === 'golden_hour' || atmMode === 'night') ? 'sunset' : null;
    this.lightingMode =
      (state.studio?.lightingMode && state.studio.lightingMode !== 'daylight')
        ? state.studio.lightingMode
        : (mappedAtmLight || state.studio?.lightingMode || 'daylight');
    const walkOn = Boolean(this.walkthrough?.active);
    this.orbit360 = Boolean(
      !walkOn && ext.orbit360 && state.currentStage === 2 && !(this.buildAnimActive && this._sovereignBuildMode)
    );
    this.explodedTarget = !walkOn && state.currentStage === 5 && state.bim.exploded ? 1 : 0;
    const rawConcealedMode =
      state.currentStage === 7
        ? (state.structure?.concealedViewMode || 'xray')
        : state.currentStage === 8
        ? (state.mep?.concealedViewMode || 'xray')
        : 'xray';
    this.concealedViewMode = ['xray', 'cutaway', 'realistic'].includes(rawConcealedMode)
      ? rawConcealedMode
      : 'xray';
    const isCoordCutaway =
      (state.currentStage === 7 || state.currentStage === 8) && this.concealedViewMode === 'cutaway';
    this.archShellClipOnly = isCoordCutaway;
    this.sectionCutEnabled = Boolean(
      (state.currentStage === 5 && state.bim.sectionCut) ||
        isCoordCutaway ||
        ((state.currentStage === 7 || state.currentStage === 8) && state.studio?.sectionCut)
    );
    const halfSpanW = Math.max(2.4, (this.houseBounds?.houseW || Number(req.landWidth) || 5) * 0.52);
    const cutRatio = Number(state.studio?.sectionCutRatio ?? 0.12);
    this.sectionCutTarget = isCoordCutaway
      ? THREE.MathUtils.clamp(cutRatio, -0.88, 0.88) * halfSpanW
      : 0.25;
    const prevHideRoof = this.hideRoof;
    const prevHideWalls = this.hideWalls;
    this.hideRoof = Boolean(state.bim.hideRoof);
    this.hideWalls = Boolean(state.bim.hideWalls);
    if ((!prevHideRoof && this.hideRoof) || (!prevHideWalls && this.hideWalls && this.hideRoof)) {
      const bH = this.houseBounds?.totalH || 4.2;
      const maxDim = Math.max(this.houseBounds?.houseW || 8, this.houseBounds?.houseL || 8, 8);
      if (!walkOn && this.camera && this.camera.position.y < Math.max(6.4, bH * 1.6) && !(this.buildAnimActive && this._sovereignBuildMode)) {
        this.cameraGoalPos = new THREE.Vector3(maxDim * 0.54, Math.max(8.6, bH * 2.15), maxDim * 0.66);
        this.cameraGoalTarget = new THREE.Vector3(0, 0.85, 0);
      }
    }
    const nextMeasureActive = Boolean(
      state.bim.measureMode || state.studio?.activeTool === 'measure'
    );
    if (this.measureActive !== nextMeasureActive) {
      this.setMeasureActive(nextMeasureActive);
    }
    // Keep static bounding lines strictly for Stage 03 scan when manual Measure Mode is OFF
    this.measureGroup.visible = Boolean(this.stage3Active && !this.measureActive);

    this._applyMaterials(state);
    this._syncCadFabricGlb(state);
    this._applyStageVisibility(state);
    this._applyLighting(this.lightingMode);
    this._applyHighlights(state);
    if (this.buildAnimActive && this._sovereignBuildMode) {
      this._applyBuildProgressVisuals(this.buildProgress);
    }
  }

  _syncCadFabricGlb(state) {
    const cf = state.cadfabric;
    const glbUrl =
      cf?.active && cf?.preferGlb === true ? cf?.bundle?.assets?.glbUrl || '' : '';
    if (glbUrl && glbUrl === this.activeGlbUrl && this.glbLoadedReady && this.glbBounds?.size) {
      this.houseBounds = {
        ...(this.houseBounds || {}),
        houseW: this.glbBounds.size.x || this.houseBounds?.houseW || 5,
        houseL: this.glbBounds.size.z || this.houseBounds?.houseL || 18,
        totalH: this.glbBounds.size.y || this.houseBounds?.totalH || 14.5,
      };
      return;
    }
    if (glbUrl === this.activeGlbUrl) return;

    this.activeGlbUrl = glbUrl;
    this.glbLoadedReady = false;
    this.walkProfile = null;
    this.glbBounds = null;
    this._cfGlbModelRoot = null;
    this._clearSovereignSketchGroup?.();
    this._sovereignAssemblyList = null;
    this.cfPartMeshes.clear();
    this.cfClickableMeshes = [];
    if (this.cadfabricGlbGroup) {
      setCadFabricGlbXray(this.cadfabricGlbGroup, false);
      this._clearGroup(this.cadfabricGlbGroup);
      this.cadfabricGlbGroup.visible = false;
    }
    if (!glbUrl) return;

    const siteW = Number(cf?.bundle?.cadModel?.site?.widthM || state.requirements?.landWidth || 5);
    const siteL = Number(cf?.bundle?.cadModel?.site?.depthM || state.requirements?.landLength || 18);

    loadOptimizedCadFabricGlb(glbUrl, { siteW, siteL })
      .then((result) => {
        if (this.disposed || this.activeGlbUrl !== glbUrl) return;
        const initPlanes = this.sectionCutEnabled
          ? [this.sectionClipPlane, this.buildClipPlane]
          : [this.buildClipPlane];
        applyClippingPlaneToGroup(result.scene, initPlanes);
        this.cadfabricGlbGroup.add(result.scene);
        this._cfGlbModelRoot = result.scene;
        this.cfPartMeshes.clear();
        this.cfClickableMeshes = [];
        result.scene.traverse((obj) => {
          if (obj.isMesh && obj.userData?.partId) {
            const pid = obj.userData.partId;
            if (!this.cfPartMeshes.has(pid)) this.cfPartMeshes.set(pid, []);
            this.cfPartMeshes.get(pid).push(obj);
            this.cfClickableMeshes.push(obj);
          }
        });
        this.glbLoadedReady = true;
        this.glbBounds = result.bounds || null;
        this.walkProfile = result.walkProfile || null; // tour profile stamped by the production pipeline
        this._sovereignAssemblyList = null;

        // Auto-frame camera cleanly on the full multi-storey building (zero roof clipping)
        const bSize = result.bounds?.size || { x: siteW, y: 14.5, z: siteL };
        const nonRoofCount =
          (cf?.bundle?.cadModel?.storeys || []).filter((s) => !s.isRoof).length ||
          state.requirements?.floors ||
          4;
        this.houseBounds = {
          plotW: siteW,
          plotL: siteL,
          houseW: bSize.x || siteW,
          houseL: bSize.z || siteL,
          floors: nonRoofCount,
          flH: 3.4,
          totalH: bSize.y || 14.5,
        };
        const ringRadius = Math.max(siteW, siteL) * 0.68;
        this.pedestalRing?.scale.set(ringRadius / 8.7, ringRadius / 8.7, 1);

        const maxDim = Math.max(bSize.x || 5, bSize.y || 14.5, bSize.z || 18);
        if (this.stage3Active) {
          this.setStage3Mode(true, { autoRotate: this.stage3AutoRotate });
        } else if (!this.buildAnimActive) {
          this.cameraGoalPos = new THREE.Vector3(maxDim * 0.92, bSize.y * 0.72, maxDim * 1.15);
          this.cameraGoalTarget = new THREE.Vector3(0, bSize.y * 0.44, 0);
        }

        if (this._lastState) {
          this._applyStageVisibility(this._lastState);
        }
        if (this.buildAnimActive) {
          if (!this._sovereignBuildMode && this._isSovereignPresentation()) {
            this._sovereignBuildMode = true;
            this.buildAnimDuration = 12.5;
            this._clayRevealed = true;
            this.cameraGoalPos = null;
            this.cameraGoalTarget = null;
            this.orbit360 = false;
            this._prepareSovereignBuildSchedule();
          } else if (this._sovereignBuildMode && !this._sovereignAssemblyList?.length) {
            this._prepareSovereignBuildSchedule();
          }
          this._applyBuildProgressVisuals(this.buildProgress);
        }
      })
      .catch((err) => {
        console.error('[3D GLB Loader]', glbUrl, err);
        if (this.activeGlbUrl === glbUrl) {
          this.glbLoadedReady = false;
        }
      });
  }

  _getBlueprintTexture(matKind) {
    if (!this._bpTexCache) this._bpTexCache = new Map();
    if (this._bpTexCache.has(matKind)) return this._bpTexCache.get(matKind);
    const kind = String(matKind || '');
    if (!['wall', 'wood', 'soffit', 'stone', 'roof'].includes(kind)) return null;
    const cv = document.createElement('canvas');
    cv.width = 128;
    cv.height = 128;
    const ctx = cv.getContext('2d');
    if (!ctx) return null;
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, 128, 128);
    if (kind === 'wood' || kind === 'soffit') {
      for (let i = 0; i < 64; i += 1) {
        const alpha = 0.03 + (i % 5) * 0.015;
        ctx.fillStyle = `rgba(120, 75, 38, ${alpha})`;
        ctx.fillRect(0, i * 2, 128, 1);
      }
    } else if (kind === 'roof') {
      for (let y = 0; y < 128; y += 16) {
        ctx.fillStyle = 'rgba(0, 0, 0, 0.09)';
        ctx.fillRect(0, y, 128, 2);
      }
      for (let x = 0; x < 128; x += 24) {
        ctx.fillStyle = 'rgba(0, 0, 0, 0.06)';
        ctx.fillRect(x, 0, 1, 128);
      }
    } else if (kind === 'stone') {
      for (let i = 0; i < 90; i += 1) {
        const px = (i * 37) % 128;
        const py = (i * 53) % 128;
        ctx.fillStyle = i % 2 === 0 ? 'rgba(0,0,0,0.045)' : 'rgba(255,255,255,0.05)';
        ctx.fillRect(px, py, 14, 3);
      }
    } else {
      // Subtle stucco grain on plaster walls
      for (let i = 0; i < 160; i += 1) {
        const px = (i * 29) % 128;
        const py = (i * 71) % 128;
        ctx.fillStyle = 'rgba(0,0,0,0.025)';
        ctx.fillRect(px, py, 2, 2);
      }
    }
    const tex = new THREE.CanvasTexture(cv);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(3, 3);
    tex.anisotropy = this.maxAnisotropy || 4;
    this._bpTexCache.set(kind, tex);
    return tex;
  }

  _makeBlueprintMat(matKind, palette, colorOverride = null) {
    const pal = palette || {};
    const hex = colorOverride || pal[matKind] || '#EFEAE0';
    if (matKind === 'glass') {
      return new THREE.MeshPhysicalMaterial({
        color: hex,
        roughness: 0.06,
        metalness: 0.14,
        clearcoat: 1.0,
        clearcoatRoughness: 0.05,
        ior: 1.52,
        transparent: true,
        opacity: 0.38,
        emissive: new THREE.Color(0xf4d9ae),
        emissiveIntensity: 0.12,
      });
    }
    if (matKind === 'railing_glass') {
      return new THREE.MeshPhysicalMaterial({
        color: hex,
        roughness: 0.08,
        metalness: 0.12,
        clearcoat: 0.9,
        ior: 1.5,
        transparent: true,
        opacity: 0.38,
        depthWrite: false,
      });
    }
    if (matKind === 'water') {
      return new THREE.MeshPhysicalMaterial({
        color: hex,
        roughness: 0.04,
        metalness: 0.08,
        clearcoat: 1.0,
        clearcoatRoughness: 0.04,
        ior: 1.333,
        transparent: true,
        opacity: 0.88,
        emissive: new THREE.Color('#0C5E6F'),
        emissiveIntensity: 0.22,
      });
    }
    if (matKind === 'emissive') {
      return new THREE.MeshBasicMaterial({ color: hex });
    }
    const roughnessMap = {
      wall: 0.78,
      stone: 0.70,
      wood: 0.54,
      soffit: 0.50,
      roof: 0.42,
      frame: 0.32,
      slab: 0.65,
      cornice: 0.58,
      container: 0.46,
      foliage: 0.88,
      soil: 0.92,
      yard: 0.86,
      metal: 0.24,
    };
    const metalnessMap = {
      wall: 0.02,
      stone: 0.04,
      wood: 0.04,
      soffit: 0.05,
      roof: 0.24,
      frame: 0.62,
      slab: 0.04,
      cornice: 0.04,
      container: 0.44,
      foliage: 0.0,
      soil: 0.0,
      yard: 0.0,
      metal: 0.82,
    };
    const tex = this._getBlueprintTexture(matKind);
    return new THREE.MeshStandardMaterial({
      color: hex,
      map: tex || null,
      roughness: roughnessMap[matKind] ?? 0.65,
      metalness: metalnessMap[matKind] ?? 0.06,
    });
  }

  _buildCurvedCornerSlabGeo(sx, sy, sz, cornerR, corners = {}) {
    const hw = sx * 0.5;
    const hd = sz * 0.5;
    const r = Math.min(cornerR || 0.7, hw * 0.45, hd * 0.45);
    const shape = new THREE.Shape();
    // Shape in XY -> after rotateX(-PI/2): X->X, Y->-Z. So Y=+hd is back (-Z), Y=-hd is front (+Z)
    const rLF = corners.lf ? r : 0;
    const rRF = corners.rf ? r : 0;
    const rRB = corners.rb ? r : 0;
    const rLB = corners.lb ? r : 0;

    shape.moveTo(-hw + rLF, -hd);
    shape.lineTo(hw - rRF, -hd);
    if (rRF > 0) shape.quadraticCurveTo(hw, -hd, hw, -hd + rRF);
    else shape.lineTo(hw, -hd);

    shape.lineTo(hw, hd - rRB);
    if (rRB > 0) shape.quadraticCurveTo(hw, hd, hw - rRB, hd);
    else shape.lineTo(hw, hd);

    shape.lineTo(-hw + rLB, hd);
    if (rLB > 0) shape.quadraticCurveTo(-hw, hd, -hw, hd - rLB);
    else shape.lineTo(-hw, hd);

    shape.lineTo(-hw, -hd + rLF);
    if (rLF > 0) shape.quadraticCurveTo(-hw, -hd, -hw + rLF, -hd);
    else shape.lineTo(-hw, -hd);

    const geo = new THREE.ExtrudeGeometry(shape, { depth: sy, bevelEnabled: false, curveSegments: 10 });
    geo.rotateX(-Math.PI / 2);
    geo.translate(0, -sy * 0.5, 0);
    return geo;
  }

  _buildFromBackendBlueprint(bp, state) {
    const floors = Math.max(1, Number(bp.floors) || Number(state.requirements?.floors) || 1);
    const spanW = Math.max(4.0, Number(bp.width) || 5.2);
    const spanL = Math.max(6.0, Number(bp.depth) || 12.0);
    const flH = Math.max(2.7, Number(bp.floorHeight) || 3.45);
    const totalH = floors * flH;

    const bounds = bp.bounds || { min: [-spanW / 2, 0, -spanL / 2], max: [spanW / 2, totalH + 1.5, spanL / 2] };
    const bSpanX = Math.max(4.5, (bounds.max?.[0] ?? spanW / 2) - (bounds.min?.[0] ?? -spanW / 2));
    const bSpanY = Math.max(3.5, (bounds.max?.[1] ?? totalH) - (bounds.min?.[1] ?? 0));
    const bSpanZ = Math.max(6.0, (bounds.max?.[2] ?? spanL / 2) - (bounds.min?.[2] ?? -spanL / 2));

    this.realScale = { x: 1, y: 1, z: 1 };
    this.houseBounds = {
      plotW: Math.max(spanW, Number(bp.plotW || bp.plotWidth || bSpanX)),
      plotL: Math.max(spanL, Number(bp.plotL || bp.plotDepth || bSpanZ)),
      houseW: spanW,
      houseL: spanL,
      floors,
      flH,
      totalH: bSpanY,
    };
    const camInfo = computeBlueprintFinalCamera(bp);
    const camSpecKey = `bp|${bp.archetypeId}|${floors}|${bSpanX.toFixed(1)}|${bSpanZ.toFixed(1)}`;
    const isInitialMount = !this.cameraGoalPos || this._lastCamSpecKey !== camSpecKey;
    if (isInitialMount) {
      this._lastCamSpecKey = camSpecKey;
      this.cameraGoalPos = new THREE.Vector3(...camInfo.pos);
      this.cameraGoalTarget = new THREE.Vector3(...camInfo.target);
      this.camera.position.copy(this.cameraGoalPos);
      this.controls.target.copy(this.cameraGoalTarget);
      this.controls.update();
    }

    const ringRadius = Math.max(bSpanX, bSpanZ) * 0.66;
    this.pedestalRing.scale.set(ringRadius / 8.7, ringRadius / 8.7, 1);
    this.scanPlane.scale.set((bSpanX + 2.0) / 10, 1, (bSpanZ + 2.4) / 16);
    if (this.budgetScanGroup) {
      this.budgetScanGroup.scale.set(spanW + 1.6, 1, spanL + 1.8);
    }
    if (this.keyLight?.shadow?.camera) {
      const shSpan = Math.max(12, Math.max(bSpanX, bSpanZ) * 0.85);
      this.keyLight.shadow.camera.left = -shSpan;
      this.keyLight.shadow.camera.right = shSpan;
      this.keyLight.shadow.camera.top = shSpan;
      this.keyLight.shadow.camera.bottom = -shSpan;
      this.keyLight.shadow.camera.updateProjectionMatrix();
    }

    const fp = Array.isArray(bp.footprintPts) && bp.footprintPts.length >= 3
      ? bp.footprintPts
      : [[-spanW / 2, -spanL / 2], [spanW / 2, -spanL / 2], [spanW / 2, spanL / 2], [-spanW / 2, spanL / 2]];
    const fpVecs = fp.map(([x, z]) => new THREE.Vector3(x, 0.04, z));
    fpVecs.push(fpVecs[0].clone());
    this.footprintLine = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(fpVecs),
      new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.72 })
    );
    this.rootGroup.add(this.footprintLine);

    this.coordNodesGroup = new THREE.Group();
    const nodeGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.08, 12);
    const nodeMat = new THREE.MeshBasicMaterial({ color: 0xfff1d2 });
    fp.forEach(([nx, nz]) => {
      const n = new THREE.Mesh(nodeGeo, nodeMat);
      n.position.set(nx, 0.06, nz);
      this.coordNodesGroup.add(n);
    });
    this.rootGroup.add(this.coordNodesGroup);

    this.edgePaths = [
      ...fp.map(([nx, nz]) => new THREE.Vector3(nx, 0.08, nz)),
      ...fp.map(([nx, nz]) => new THREE.Vector3(nx, totalH, nz)),
    ];

    this.gardenGroup = new THREE.Group();
    this.roofGroup = new THREE.Group();
    this.roofGroup.userData = { baseY: 0 };

    const floorMap = new Map();
    for (let f = 1; f <= floors; f += 1) {
      const fg = new THREE.Group();
      fg.userData = { floorIndex: f, floorNum: f, baseY: 0 };
      floorMap.set(f, fg);
      this.floorGroups.push(fg);
      this.rootGroup.add(fg);
    }

    const partToStudioId = {
      wall: 'walls',
      slab: 'balcony',
      plinth: 'garden',
      column: 'facade',
      louvers: 'facade',
      pergola: 'facade',
      soffit: 'facade',
      cornice: 'balcony',
      roof: 'roof',
      door: 'mainDoor',
      window: 'windows',
      frame: 'gateFence',
      railing: 'railing',
      gate: 'gateFence',
      greenery: 'garden',
      planter: 'garden',
      water: 'windows',
      tank: 'facade',
      light: 'facade',
      stairs: 'stairs',
      interior: 'interior',
    };
    const intrinsicMatKinds = new Set(['yard', 'foliage', 'soil', 'water', 'emissive', 'metal', 'container', 'frame', 'stone']);
    const alwaysIntrinsicMatKinds = new Set(['emissive', 'water', 'foliage', 'soil']);
    const pal = bp.palette || {};
    const modifiedParts = state.studio?.modifiedParts || {};

    const sanitizedElems = sanitizeExteriorTreesInBlueprint(bp);
    sanitizedElems.forEach((el) => {
      const rawPart = String(el.partId || 'wall');
      const studioPartId = partToStudioId[rawPart] || 'walls';
      const matKind = String(el.matKind || 'wall');
      const fl = Number(el.floor ?? 1);
      const isRoofBucket = fl >= 99 || rawPart === 'roof' || el.kind === 'hip_roof' || el.kind === 'gable_roof';
      const isGardenBucket = fl <= 0 || rawPart === 'plinth' || rawPart === 'greenery' || rawPart === 'water' || rawPart === 'gate';
      const targetGroup = isRoofBucket
        ? this.roofGroup
        : isGardenBucket
        ? this.gardenGroup
        : floorMap.get(Math.max(1, Math.min(floors, fl))) || this.floorGroups[0];

      const isAlwaysIntrinsic = alwaysIntrinsicMatKinds.has(matKind);
      const userModifiedThis = Boolean(modifiedParts[studioPartId]);
      const preserveIntrinsic = isAlwaysIntrinsic || (!userModifiedThis && (Boolean(el.intrinsic) || intrinsicMatKinds.has(matKind)));

      const obj = buildBlueprintElementObject(el, bp, {
        makeMaterial: (k, override) => this._makeBlueprintMat(k, pal, override),
        onSubMesh: (subPart, mesh, clickable = true, keepIntrinsic = false) => {
          this._registerPartMesh(subPart, mesh, clickable, keepIntrinsic);
        },
        onElementMesh: (_elem, mesh) => {
          const clickable = matKind !== 'emissive' && matKind !== 'yard';
          if (isAlwaysIntrinsic) {
            mesh.userData.alwaysIntrinsic = true;
          }
          this._registerPartMesh(studioPartId, mesh, clickable, preserveIntrinsic);
        },
      });
      targetGroup.add(obj);
    });

    this.rootGroup.add(this.gardenGroup);
    this.rootGroup.add(this.roofGroup);

    const cfModel = state.cadfabric?.active ? state.cadfabric?.bundle?.cadModel : null;
    if (
      cfModel &&
      ((cfModel.columns?.length || 0) > 0 ||
        (cfModel.elecRuns?.length || 0) > 0 ||
        (cfModel.mepRuns?.length || 0) > 0)
    ) {
      this._buildCadFabricStructure(cfModel, bp, state.structure?.foundationType);
      this._buildCadFabricMep(cfModel, bp);
    } else {
      this._buildStructuralFrame(spanW, spanL, floors, flH, state.structure?.foundationType);
      this._buildMepConduits(spanW, spanL, floors, flH);
    }
    this._buildDimensionGuides(spanW, spanL, totalH);
  }

  _buildArchitecture(state) {
    this._clearGroup(this.rootGroup);
    if (this.structureRoot) this._clearGroup(this.structureRoot);
    if (this.mepRoot) this._clearGroup(this.mepRoot);
    if (this.subterraneanContextGroup) this._clearGroup(this.subterraneanContextGroup);
    this._clearGroup(this.measureGroup);
    this.partMeshes.clear();
    this.floorGroups = [];
    this.structuralGroups.clear();
    this.mepGroups.clear();
    this.wireframeLines = [];
    this.edgePaths = [];
    this.clickableMeshes = [];

    const bp3d = state.studio?.previewOverlay?.blueprint3d || state.cadfabric?.bundle?.cadModel?.blueprint3d || null;
    if (bp3d && Array.isArray(bp3d.elements) && bp3d.elements.length > 0) {
      this._buildFromBackendBlueprint(bp3d, state);
      return;
    }

    const req = state.requirements;
    const ext = state.exterior;
    const bim = state.bim;
    const houseTypeId = this._resolveHouseTypeId(state);

    // Normalize architectural scale nicely by house typology (matching /assets/houses/*.png proportions)
    const isWideDetached = ['biet-thu', 'nha-vuon', 'nha-cap-4'].includes(houseTypeId);
    const isMultiBay = ['shophouse', 'nha-pho-lien-ke', 'can-ho-dich-vu', 'nha-tro'].includes(houseTypeId);
    const rawW = Number(req.landWidth) || (isWideDetached ? 10 : 5);
    const rawL = Number(req.landLength) || 18;
    const plotW = isWideDetached
      ? Math.max(8.5, Math.min(15.0, rawW * 0.95))
      : isMultiBay
      ? Math.max(6.8, Math.min(13.5, Math.max(rawW, 7.2) * 0.92))
      : Math.max(4.8, Math.min(12.0, rawW * 0.95));
    const plotL = Math.max(9.5, Math.min(16.0, rawL * 0.68));
    const houseW = isWideDetached ? plotW * 0.78 : isMultiBay ? plotW * 0.88 : plotW * 0.86;
    const houseL =
      houseTypeId === 'nha-container'
        ? Math.min(6.4, plotL * 0.52)
        : houseTypeId === 'nha-cap-4' || houseTypeId === 'nha-vuon'
        ? plotL * 0.52
        : houseTypeId === 'biet-thu'
        ? plotL * 0.56
        : houseTypeId === 'nha-tro'
        ? Math.max(8.4, plotL * 0.78)
        : plotL * 0.64;
    const maxF = houseTypeId === 'can-ho-dich-vu' ? 5 : 4;
    const floors = Math.max(1, Math.min(maxF, Number(req.floors) || 1));
    const flH =
      houseTypeId === 'nha-container'
        ? 3.0
        : Math.max(2.9, Math.min(4.0, (bim.params.floorHeight || 3.4) * 0.86));
    const balconyD = Math.max(0.8, Math.min(1.6, bim.params.balconyDepth));
    const totalH = floors * flH;

    this.houseBounds = { plotW, plotL, houseW, houseL, floors, flH, totalH };
    // Exact architectural scale ratio (real meters per Three.js world unit)
    this.realScale = {
      x: rawW / Math.max(0.01, plotW),
      y: (Number(bim.params?.floorHeight) || 3.6) / Math.max(0.01, flH),
      z: rawL / Math.max(0.01, plotL),
    };

    const camSpecKey = `${houseTypeId}|${floors}|${plotW.toFixed(1)}|${plotL.toFixed(1)}`;
    if (!this.cameraGoalPos || this._lastCamSpecKey !== camSpecKey) {
      this._lastCamSpecKey = camSpecKey;
      const spanMax = Math.max(plotW, totalH * 1.45, houseL);
      this.cameraGoalPos = new THREE.Vector3(spanMax * 0.98, Math.max(6.2, totalH * 0.88 + 3.4), spanMax * 1.24);
      this.cameraGoalTarget = new THREE.Vector3(0, totalH * 0.48, 0.25);
    }

    // Resize pedestal ring, scan plane & Stage 03 budget scan frame to fit plot
    const ringRadius = Math.max(plotW, plotL) * 0.68;
    this.pedestalRing.scale.set(ringRadius / 8.7, ringRadius / 8.7, 1);
    this.scanPlane.scale.set((houseW + 2.4) / 10, 1, (houseL + 3.2) / 16);
    if (this.budgetScanGroup) {
      this.budgetScanGroup.scale.set(houseW + 1.6, 1, houseL + 1.8);
    }

    // 1. FOOTPRINT GLOWING OUTLINE (Step 3 of 10-step build)
    const fpPts = [
      new THREE.Vector3(-houseW / 2, 0.04, -houseL / 2),
      new THREE.Vector3(houseW / 2, 0.04, -houseL / 2),
      new THREE.Vector3(houseW / 2, 0.04, houseL / 2),
      new THREE.Vector3(-houseW / 2, 0.04, houseL / 2),
      new THREE.Vector3(-houseW / 2, 0.04, -houseL / 2),
    ];
    this.footprintLine = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(fpPts),
      new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.72 })
    );
    this.rootGroup.add(this.footprintLine);

    // Corner coordinate nodes (Step 4)
    this.coordNodesGroup = new THREE.Group();
    const nodeGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.08, 12);
    const nodeMat = new THREE.MeshBasicMaterial({ color: 0xfff1d2 });
    [
      [-houseW / 2, -houseL / 2],
      [houseW / 2, -houseL / 2],
      [houseW / 2, houseL / 2],
      [-houseW / 2, houseL / 2],
    ].forEach(([nx, nz]) => {
      const n = new THREE.Mesh(nodeGeo, nodeMat);
      n.position.set(nx, 0.06, nz);
      this.coordNodesGroup.add(n);
    });
    this.rootGroup.add(this.coordNodesGroup);

    // Save 3D stylus trace path along key architectural corners
    this.edgePaths = [
      new THREE.Vector3(-houseW / 2, 0.08, houseL / 2),
      new THREE.Vector3(houseW / 2, 0.08, houseL / 2),
      new THREE.Vector3(houseW / 2, 0.08, -houseL / 2),
      new THREE.Vector3(-houseW / 2, 0.08, -houseL / 2),
      new THREE.Vector3(-houseW / 2, totalH, -houseL / 2),
      new THREE.Vector3(-houseW / 2, totalH, houseL / 2),
      new THREE.Vector3(houseW / 2, totalH, houseL / 2),
      new THREE.Vector3(houseW / 2, totalH, -houseL / 2),
    ];

    // 2. GARDEN, LOT PAVING, TREES & TYPOLOGY LANDSCAPE PROPS
    this.gardenGroup = new THREE.Group();
    const yardMat = new THREE.MeshStandardMaterial({ color: 0xbfb9ae, roughness: 0.84, metalness: 0.04 });
    const yardSlab = new THREE.Mesh(new THREE.BoxGeometry(plotW + 1.2, 0.14, plotL + 1.2), yardMat);
    yardSlab.position.set(0, 0.07, 0.45);
    yardSlab.receiveShadow = true;
    this._registerPartMesh('garden', yardSlab, true);
    this.gardenGroup.add(yardSlab);

    // Rich front & side emerald lawn patches (intrinsic green preserved!)
    const grassMat = new THREE.MeshStandardMaterial({ color: 0x5c8451, roughness: 0.92, metalness: 0.0 });
    if (isWideDetached || houseTypeId === 'nha-tien-che' || houseTypeId === 'nha-container') {
      const fullLawn = new THREE.Mesh(new THREE.BoxGeometry(plotW + 0.9, 0.06, plotL * 0.44), grassMat);
      fullLawn.position.set(0, 0.15, plotL * 0.28 + 0.4);
      this._registerPartMesh('garden', fullLawn, true, true);
      this.gardenGroup.add(fullLawn);

      // Architectural concrete stepping stones across lawn
      const stoneMat = new THREE.MeshStandardMaterial({ color: 0xd9d4cb, roughness: 0.72 });
      for (let stIdx = 0; stIdx < 5; stIdx += 1) {
        const stMesh = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.075, 0.46), stoneMat);
        stMesh.position.set(-plotW * 0.12, 0.175, houseL * 0.5 + 0.75 + stIdx * 0.72);
        this._registerPartMesh('balcony', stMesh, true, true);
        this.gardenGroup.add(stMesh);
      }
    } else {
      const grassL = new THREE.Mesh(new THREE.BoxGeometry(plotW * 0.28, 0.06, plotL * 0.24), grassMat);
      grassL.position.set(-plotW * 0.34, 0.16, plotL * 0.34);
      this._registerPartMesh('garden', grassL, true, true);
      this.gardenGroup.add(grassL);

      const grassR = new THREE.Mesh(new THREE.BoxGeometry(plotW * 0.24, 0.06, plotL * 0.24), grassMat);
      grassR.position.set(plotW * 0.36, 0.16, plotL * 0.34);
      this._registerPartMesh('garden', grassR, true, true);
      this.gardenGroup.add(grassR);
    }

    // Typology Hero Landscape Props (matching /assets/houses/*.png)
    if (houseTypeId === 'biet-thu') {
      // Infinity pool + travertine deck + poolside lounge pergola
      const poolW = Math.min(houseW * 0.52, 4.4);
      const poolL = Math.max(2.2, (plotL - houseL) * 0.56);
      const poolZ = houseL * 0.5 + poolL * 0.5 + 0.65;
      const poolDeck = new THREE.Mesh(
        new THREE.BoxGeometry(poolW + 0.55, 0.14, poolL + 0.55),
        new THREE.MeshStandardMaterial({ color: 0xd9d1c5, roughness: 0.68 })
      );
      poolDeck.position.set(houseW * 0.14, 0.18, poolZ);
      this._registerPartMesh('balcony', poolDeck, true, true);
      this.gardenGroup.add(poolDeck);

      const waterMesh = new THREE.Mesh(
        new THREE.BoxGeometry(poolW, 0.16, poolL),
        new THREE.MeshPhysicalMaterial({
          color: 0x3ba8bd,
          roughness: 0.08,
          metalness: 0.12,
          transparent: true,
          opacity: 0.84,
          emissive: new THREE.Color(0x1f6e80),
          emissiveIntensity: 0.22,
        })
      );
      waterMesh.position.set(houseW * 0.14, 0.20, poolZ);
      this._registerPartMesh('garden', waterMesh, true, true);
      this.gardenGroup.add(waterMesh);

      // Poolside dark steel lounge gazebo
      const lX = houseW * 0.42;
      const lZ = houseL * 0.24;
      const steelMat = new THREE.MeshStandardMaterial({ color: 0x2a3038, roughness: 0.35, metalness: 0.72 });
      const lTop = new THREE.Mesh(new THREE.BoxGeometry(2.1, 0.12, 2.3), steelMat);
      lTop.position.set(lX, 2.35, lZ);
      this._registerPartMesh('facade', lTop, true, true);
      this.gardenGroup.add(lTop);
      [
        [lX - 0.92, lZ - 1.0],
        [lX + 0.92, lZ - 1.0],
        [lX - 0.92, lZ + 1.0],
        [lX + 0.92, lZ + 1.0],
      ].forEach(([px, pz]) => {
        const post = new THREE.Mesh(new THREE.BoxGeometry(0.11, 2.3, 0.11), steelMat);
        post.position.set(px, 1.2, pz);
        this._registerPartMesh('facade', post, true, true);
        this.gardenGroup.add(post);
      });
    } else if (houseTypeId === 'nha-vuon') {
      // Front-left koi pond with boulders + right timber garden pergola with lush green vine top
      const pond = new THREE.Mesh(
        new THREE.CylinderGeometry(1.5, 1.5, 0.14, 22),
        new THREE.MeshPhysicalMaterial({
          color: 0x3b8696,
          roughness: 0.10,
          transparent: true,
          opacity: 0.86,
        })
      );
      pond.scale.set(1.3, 1, 0.82);
      pond.position.set(-plotW * 0.28, 0.18, houseL * 0.5 + 1.9);
      this._registerPartMesh('garden', pond, true, true);
      this.gardenGroup.add(pond);

      const pergX = houseW * 0.38 + 1.1;
      const pergZ = houseL * 0.45;
      const darkWood = new THREE.MeshStandardMaterial({ color: 0x3e322a, roughness: 0.55 });
      const pergCanopy = new THREE.Mesh(
        new THREE.BoxGeometry(2.2, 0.28, 2.4),
        new THREE.MeshStandardMaterial({ color: 0x4e7c44, roughness: 0.88 })
      );
      pergCanopy.position.set(pergX, 2.55, pergZ);
      this._registerPartMesh('garden', pergCanopy, true, true);
      this.gardenGroup.add(pergCanopy);
      [
        [pergX - 0.95, pergZ - 1.0],
        [pergX + 0.95, pergZ - 1.0],
        [pergX - 0.95, pergZ + 1.0],
        [pergX + 0.95, pergZ + 1.0],
      ].forEach(([px, pz]) => {
        const p = new THREE.Mesh(new THREE.BoxGeometry(0.12, 2.45, 0.12), darkWood);
        p.position.set(px, 1.25, pz);
        this._registerPartMesh('facade', p, true, true);
        this.gardenGroup.add(p);
      });
    }

    // Composite architectural trees (trunk + 3 foliage canopies, intrinsic colors preserved!)
    const addTree = (tx, tz, scale = 1) => {
      const tree = new THREE.Group();
      const trunk = new THREE.Mesh(
        new THREE.CylinderGeometry(0.09 * scale, 0.14 * scale, 1.55 * scale, 8),
        new THREE.MeshStandardMaterial({ color: 0x6f543e, roughness: 0.88 })
      );
      trunk.position.y = 0.78 * scale;
      trunk.castShadow = true;
      this._registerPartMesh('garden', trunk, true, true);
      tree.add(trunk);

      const leafColors = [0x4c7c44, 0x5d8d52, 0x6fa161];
      [
        [0, 1.9, 0, 0.72],
        [-0.36, 1.64, 0.24, 0.5],
        [0.36, 1.72, -0.2, 0.54],
      ].forEach(([lx, ly, lz, rad], idx) => {
        const canopy = new THREE.Mesh(
          new THREE.DodecahedronGeometry(rad * scale, 1),
          new THREE.MeshStandardMaterial({ color: leafColors[idx], roughness: 0.84 })
        );
        canopy.position.set(lx * scale, ly * scale, lz * scale);
        canopy.castShadow = true;
        this._registerPartMesh('garden', canopy, true, true);
        tree.add(canopy);
      });
      tree.position.set(tx, 0.14, tz);
      this.gardenGroup.add(tree);
    };

    const treeList = Array.isArray(ext.trees)
      ? ext.trees
      : [
          { x: -0.4, z: 0.68, scale: 1.05 },
          { x: 0.41, z: 0.62, scale: 0.85 },
          { x: -0.36, z: -0.68, scale: 0.95 },
        ];
    treeList.forEach((tr) => {
      const sc = Number(tr.scale) || 0.95;
      let tx = Number(tr.x || 0) * plotW;
      let tz = Number(tr.z || 0) * (plotL * 0.54);
      const clearance = Math.max(1.05, sc * 0.9 + 0.22);
      const exclX = houseW * 0.5 + clearance;
      const exclZ = houseL * 0.5 + clearance;
      if (Math.abs(tx) < exclX && Math.abs(tz) < exclZ) {
        const dFront = Math.abs(exclZ + 0.2 - tz);
        const dSide = Math.abs(exclX + 0.2 - Math.abs(tx));
        if (dFront <= dSide || tz >= 0) {
          tz = exclZ + 0.25;
        } else {
          tx = (tx >= 0 ? 1 : -1) * (exclX + 0.25);
        }
      }
      addTree(tx, tz, sc);
    });

    this.rootGroup.add(this.gardenGroup);

    const tplArch = state.selectedDesignTemplate?.architecture || null;
    const gateStyle = ext.gateStyle || (tplArch && !tplArch.gateAndFence?.hasGate ? 'open-none' : 'modern-slat');
    const hasGate = gateStyle !== 'open-none';
    const hasLouvers = tplArch ? Boolean(tplArch.woodLouvers?.enabled) : true;
    const louverPos = tplArch?.woodLouvers?.position || 'right-default';
    const hasGroundStone = tplArch ? Boolean(tplArch.stoneAndBrick?.hasGroundStone) : false;
    const railingType = ext.railingType || tplArch?.balconyAndRailing?.railingType || 'glass';
    const roofKind = ext.roofType?.includes('Nhật')
      ? 'japanese'
      : ext.roofType?.includes('Thái')
      ? 'thai'
      : ext.roofType?.includes('Pergola')
      ? 'pergola'
      : ext.roofType?.includes('bằng')
      ? 'flat'
      : tplArch?.roofAndTerrace?.roofKind || 'flat';
    const balconyStyle = ext.balconyStyle || 'cantilever';
    const curvedCorners = Boolean(tplArch?.massing?.curvedCorners) || balconyStyle === 'curved';
    const hasSideGarage = Boolean(tplArch?.massing?.hasSideGarage);
    const hasAwning = Boolean(tplArch?.doorsAndWindows?.hasAwning);
    const greenDensity =
      balconyStyle === 'planter'
        ? 'lush'
        : tplArch?.greeneryLandscape?.density || (ext.extras.includes('balconyGreen') ? 'moderate' : 'minimal');
    const hasHangingVines = Boolean(tplArch?.greeneryLandscape?.hasHangingVines) || balconyStyle === 'planter';
    const activeBalconyD = Math.max(0.75, Math.min(1.6, Number(ext.balconyDepth ?? bim.params.balconyDepth) || 1.2));

    // Gate & Fence Group (supports modern-slat, wood-steel, minimal-solid, open-none)
    this.gateGroup = new THREE.Group();
    if (hasGate) {
      const fenceZ = plotL / 2 + 0.32;
      const pillarMat = new THREE.MeshStandardMaterial({ color: 0xd8d3ca, roughness: 0.72, metalness: 0.05 });
      const metalGateMat = new THREE.MeshStandardMaterial({
        color: gateStyle === 'wood-steel' ? 0x9c6e44 : gateStyle === 'minimal-solid' ? 0x626b74 : 0x3b424a,
        roughness: gateStyle === 'wood-steel' ? 0.56 : 0.34,
        metalness: gateStyle === 'wood-steel' ? 0.12 : 0.78,
      });

      const leftWall = new THREE.Mesh(new THREE.BoxGeometry(plotW * 0.24, 1.75, 0.22), pillarMat);
      leftWall.position.set(-plotW * 0.38, 0.95, fenceZ);
      leftWall.castShadow = true;
      this._registerPartMesh('gateFence', leftWall, true);
      this.gateGroup.add(leftWall);

      const rightWall = new THREE.Mesh(new THREE.BoxGeometry(plotW * 0.22, 1.75, 0.22), pillarMat);
      rightWall.position.set(plotW * 0.39, 0.95, fenceZ);
      rightWall.castShadow = true;
      this._registerPartMesh('gateFence', rightWall, true);
      this.gateGroup.add(rightWall);

      const gateW = plotW * 0.52;
      if (gateStyle === 'minimal-solid') {
        const solidGate = new THREE.Mesh(new THREE.BoxGeometry(gateW, 1.66, 0.1), metalGateMat);
        solidGate.position.set(0, 0.92, fenceZ);
        solidGate.castShadow = true;
        this._registerPartMesh('gateFence', solidGate, true);
        this.gateGroup.add(solidGate);
      } else if (gateStyle === 'wood-steel') {
        const slatCount = 7;
        for (let i = 0; i < slatCount; i += 1) {
          const sy = 0.28 + (i / (slatCount - 1)) * 1.32;
          const hSlat = new THREE.Mesh(new THREE.BoxGeometry(gateW - 0.12, 0.14, 0.07), metalGateMat);
          hSlat.position.set(0, sy, fenceZ);
          this._registerPartMesh('gateFence', hSlat, true);
          this.gateGroup.add(hSlat);
        }
      } else {
        const barCount = 12;
        for (let i = 0; i <= barCount; i += 1) {
          const bx = -gateW / 2 + (i / barCount) * gateW;
          const bar = new THREE.Mesh(new THREE.BoxGeometry(0.055, 1.65, 0.06), metalGateMat);
          bar.position.set(bx, 0.92, fenceZ);
          this._registerPartMesh('gateFence', bar, true);
          this.gateGroup.add(bar);
        }
      }
      const gateTop = new THREE.Mesh(new THREE.BoxGeometry(gateW, 0.08, 0.09), metalGateMat);
      gateTop.position.set(0, 1.72, fenceZ);
      this._registerPartMesh('gateFence', gateTop, true);
      this.gateGroup.add(gateTop);

      const accentGlow = new THREE.Mesh(
        new THREE.BoxGeometry(0.18, 0.22, 0.26),
        new THREE.MeshBasicMaterial({ color: 0xf4d9ae })
      );
      accentGlow.position.set(-plotW * 0.27, 1.45, fenceZ);
      this.gateGroup.add(accentGlow);
    }
    this.rootGroup.add(this.gateGroup);

    // 3. MULTI-FLOOR ARCHITECTURAL MASS (Each Floor is its own Group for Exploded BIM View!)
    for (let f = 0; f < floors; f++) {
      const floorGroup = new THREE.Group();
      const baseY = 0.16 + f * flH;
      floorGroup.userData = { floorIndex: f + 1, baseY };
      floorGroup.position.y = baseY;

      const isVillaUpperStep = houseTypeId === 'biet-thu' && f >= 1 && floors >= 2;
      const floorW = isVillaUpperStep ? houseW * 0.92 : houseW;
      const floorX = isVillaUpperStep ? houseW * 0.04 : 0;

      // Floor slab
      const slabMesh = new THREE.Mesh(
        new THREE.BoxGeometry(floorW + 0.12, 0.22, houseL + 0.12),
        new THREE.MeshStandardMaterial({ color: 0xe6e2da, roughness: 0.72, metalness: 0.04 })
      );
      slabMesh.position.set(floorX, 0.11, 0);
      slabMesh.castShadow = true;
      slabMesh.receiveShadow = true;
      this._registerPartMesh('walls', slabMesh, true);
      floorGroup.add(slabMesh);

      // Main floor wall body
      const wallHex = houseTypeId === 'nha-container' ? 0x3e4752 : 0xf2eee7;
      const bodyMesh = new THREE.Mesh(
        new THREE.BoxGeometry(floorW, flH - 0.22, houseL),
        new THREE.MeshStandardMaterial({ color: wallHex, roughness: 0.76, metalness: houseTypeId === 'nha-container' ? 0.35 : 0.03 })
      );
      bodyMesh.position.set(floorX, flH / 2 + 0.11, 0);
      bodyMesh.castShadow = true;
      bodyMesh.receiveShadow = true;
      this._registerPartMesh('walls', bodyMesh, true);
      floorGroup.add(bodyMesh);

      // Warm glowing interior showcase plane inside glazing so windows/doors emit inviting warm interior light
      const interiorGlow = new THREE.Mesh(
        new THREE.BoxGeometry(Math.max(1.2, floorW * 0.72), Math.max(1.4, flH - 0.55), 0.08),
        new THREE.MeshStandardMaterial({
          color: 0xffe4b8,
          emissive: new THREE.Color(0xffc978),
          emissiveIntensity: 0.32,
          roughness: 0.5,
        })
      );
      interiorGlow.position.set(floorX, flH * 0.5 + 0.12, houseL * 0.5 - 0.06);
      this._registerPartMesh('windows', interiorGlow, false, true);
      floorGroup.add(interiorGlow);

      // Typology signature exterior detailing per floor
      const steelTrimMat = new THREE.MeshStandardMaterial({ color: 0x282e36, roughness: 0.36, metalness: 0.65 });
      if (houseTypeId === 'nha-container') {
        // Corrugated steel wall vertical ribs + extended cantilevered wood-soffit terrace canopy
        const ribMat = new THREE.MeshStandardMaterial({ color: 0x333b45, roughness: 0.48, metalness: 0.42 });
        const ribN = Math.max(8, Math.round(floorW * 2.2));
        for (let r = 0; r < ribN; r += 1) {
          const rx = -floorW * 0.47 + (r / (ribN - 1)) * (floorW * 0.94);
          const rib = new THREE.Mesh(new THREE.BoxGeometry(0.06, flH - 0.32, 0.05), ribMat);
          rib.position.set(rx, flH * 0.5 + 0.1, -houseL * 0.5 - 0.02);
          this._registerPartMesh('walls', rib, false, true);
          floorGroup.add(rib);
        }
        if (f === floors - 1) {
          const deckD = 2.05;
          const canopySlab = new THREE.Mesh(new THREE.BoxGeometry(floorW + 0.35, 0.16, deckD), steelTrimMat);
          canopySlab.position.set(floorX, flH - 0.05, houseL * 0.5 + deckD * 0.5);
          canopySlab.castShadow = true;
          this._registerPartMesh('roof', canopySlab, true, true);
          floorGroup.add(canopySlab);

          const deckSoffit = new THREE.Mesh(
            new THREE.BoxGeometry(floorW + 0.12, 0.06, deckD - 0.12),
            new THREE.MeshStandardMaterial({ color: 0xba8854, roughness: 0.54 })
          );
          deckSoffit.position.set(floorX, flH - 0.14, houseL * 0.5 + deckD * 0.5);
          this._registerPartMesh('facade', deckSoffit, true);
          floorGroup.add(deckSoffit);

          [-floorW * 0.46, floorW * 0.46].forEach((px) => {
            const post = new THREE.Mesh(new THREE.BoxGeometry(0.11, flH + baseY - 0.1, 0.11), steelTrimMat);
            post.position.set(floorX + px, (flH - baseY) * 0.5, houseL * 0.5 + deckD - 0.15);
            this._registerPartMesh('facade', post, true, true);
            floorGroup.add(post);
          });
        }
      } else if (houseTypeId === 'nha-tien-che') {
        // Exposed dark charcoal steel structural H-columns at corners + front steel-pergola porch
        [-floorW * 0.48, 0, floorW * 0.48].forEach((cx) => {
          const col = new THREE.Mesh(new THREE.BoxGeometry(0.14, flH - 0.12, 0.16), steelTrimMat);
          col.position.set(cx, flH * 0.5 + 0.06, houseL * 0.5 + 0.05);
          this._registerPartMesh('facade', col, true, true);
          floorGroup.add(col);
        });
        if (f === 0) {
          const porchD = 1.75;
          const porchBeam = new THREE.Mesh(new THREE.BoxGeometry(floorW + 0.25, 0.12, 0.12), steelTrimMat);
          porchBeam.position.set(0, flH - 0.26, houseL * 0.5 + porchD);
          this._registerPartMesh('roof', porchBeam, true, true);
          floorGroup.add(porchBeam);
          for (let b = 0; b < 6; b += 1) {
            const rafter = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.09, porchD), steelTrimMat);
            rafter.position.set(-floorW * 0.45 + (b / 5) * (floorW * 0.9), flH - 0.26, houseL * 0.5 + porchD * 0.5);
            this._registerPartMesh('roof', rafter, true, true);
            floorGroup.add(rafter);
          }
          [-floorW * 0.45, floorW * 0.45].forEach((px) => {
            const p = new THREE.Mesh(new THREE.BoxGeometry(0.11, flH - 0.22, 0.11), steelTrimMat);
            p.position.set(px, (flH - 0.22) * 0.5, houseL * 0.5 + porchD);
            this._registerPartMesh('facade', p, true, true);
            floorGroup.add(p);
          });
        }
      } else if (houseTypeId === 'nha-cap-4' && f === 0) {
        // Extended lower-sloped front veranda roof + warm oak ceiling + 3 slim charcoal steel posts
        const verD = 1.95;
        const verRoof = new THREE.Mesh(
          new THREE.BoxGeometry(floorW + 0.55, 0.11, verD + 0.35),
          new THREE.MeshStandardMaterial({ color: 0x4b535d, roughness: 0.48, metalness: 0.25 })
        );
        verRoof.position.set(0, flH - 0.28, houseL * 0.5 + verD * 0.5);
        verRoof.rotation.x = 0.12;
        verRoof.castShadow = true;
        this._registerPartMesh('roof', verRoof, true);
        floorGroup.add(verRoof);

        const verWood = new THREE.Mesh(
          new THREE.BoxGeometry(floorW + 0.32, 0.05, verD + 0.12),
          new THREE.MeshStandardMaterial({ color: 0xb78450, roughness: 0.52 })
        );
        verWood.position.set(0, flH - 0.35, houseL * 0.5 + verD * 0.5);
        verWood.rotation.x = 0.12;
        this._registerPartMesh('facade', verWood, true);
        floorGroup.add(verWood);

        [-floorW * 0.46, 0, floorW * 0.46].forEach((px) => {
          const col = new THREE.Mesh(new THREE.BoxGeometry(0.11, flH - 0.38, 0.11), steelTrimMat);
          col.position.set(px, (flH - 0.38) * 0.5 + 0.08, houseL * 0.5 + verD);
          this._registerPartMesh('facade', col, true, true);
          floorGroup.add(col);
        });
      } else if (houseTypeId === 'nha-pho') {
        // Full-height projecting left dark slate architectural fin wall (signature from nha_pho.png)
        const fin = new THREE.Mesh(
          new THREE.BoxGeometry(0.42, flH + (f === floors - 1 ? 0.55 : 0.04), 0.72),
          new THREE.MeshStandardMaterial({ color: 0x4c535b, roughness: 0.72, metalness: 0.06 })
        );
        fin.position.set(-houseW * 0.5 + 0.12, (flH + (f === floors - 1 ? 0.55 : 0.04)) * 0.5, houseL * 0.5 + 0.22);
        fin.castShadow = true;
        this._registerPartMesh('facade', fin, true);
        floorGroup.add(fin);
      } else if ((houseTypeId === 'shophouse' || houseTypeId === 'can-ho-dich-vu') && f === 0) {
        // Commercial shopfront dark canopy awning / cantilevered reception canopy
        const cD = 1.45;
        const cSlab = new THREE.Mesh(new THREE.BoxGeometry(floorW + 0.35, 0.14, cD), steelTrimMat);
        cSlab.position.set(0, flH - 0.18, houseL * 0.5 + cD * 0.5);
        if (houseTypeId === 'shophouse') cSlab.rotation.x = 0.22;
        cSlab.castShadow = true;
        this._registerPartMesh('roof', cSlab, true, true);
        floorGroup.add(cSlab);
      } else if (houseTypeId === 'nha-tro' && f === floors - 1) {
        // Full-length sloped corridor steel canopy
        const corrD = 1.65;
        const corrRoof = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.14, houseL + 0.4), steelTrimMat);
        const corrCanopy = new THREE.Mesh(
          new THREE.BoxGeometry(corrD, 0.08, houseL + 0.3),
          new THREE.MeshStandardMaterial({ color: 0x525b65, roughness: 0.46, metalness: 0.35 })
        );
        corrCanopy.position.set(houseW * 0.5 + corrD * 0.5, flH - 0.18, 0);
        corrCanopy.rotation.z = -0.14;
        this._registerPartMesh('roof', corrCanopy, true);
        floorGroup.add(corrCanopy, corrRoof);
      }

      // Warm golden LED cove underline under eyebrows/eaves on Biệt thự & CHDV
      if (houseTypeId === 'biet-thu' || houseTypeId === 'can-ho-dich-vu') {
        const coveGlow = new THREE.Mesh(
          new THREE.BoxGeometry(floorW + 0.2, 0.04, 0.12),
          new THREE.MeshBasicMaterial({ color: 0xffd596 })
        );
        coveGlow.position.set(floorX, flH - 0.16, houseL * 0.5 + balconyD * 0.55);
        this._registerPartMesh('facade', coveGlow, false, true);
        floorGroup.add(coveGlow);
      }

      // Template-driven Vertical Wood Louver Slats (or omitted when user removes louvers!)
      if (hasLouvers) {
        const showOnFloor =
          louverPos === 'left-full' ||
          louverPos === 'right-default' ||
          (louverPos === 'left-upper' && f >= 1) ||
          (louverPos === 'left-accent' && f <= 1) ||
          (louverPos === 'center-upper' && f >= 1);
        if (showOnFloor) {
          const slatCount = louverPos === 'left-full' ? 7 : 5;
          const xStart =
            louverPos === 'right-default'
              ? houseW * 0.18
              : louverPos === 'center-upper'
              ? houseW * 0.05
              : -houseW * 0.44;
          for (let s = 0; s < slatCount; s += 1) {
            const slat = new THREE.Mesh(
              new THREE.BoxGeometry(0.08, flH - 0.18, 0.2),
              new THREE.MeshStandardMaterial({ color: 0xc59a6c, roughness: 0.52, metalness: 0.05 })
            );
            slat.position.set(xStart + s * 0.16, flH / 2 + 0.08, houseL / 2 + 0.14);
            slat.castShadow = true;
            this._registerPartMesh('facade', slat, true);
            floorGroup.add(slat);
          }
        }
      }

      // Crisp horizontal architectural eyebrow cornice (with curved right-edge accent if curvedCorners)
      const eyebrow = new THREE.Mesh(
        new THREE.BoxGeometry(houseW + 0.36, 0.24, balconyD + 0.45),
        new THREE.MeshStandardMaterial({ color: 0xf4f0e8, roughness: 0.66, metalness: 0.05 })
      );
      eyebrow.position.set(0, flH - 0.04, houseL / 2 + (balconyD - 0.2) / 2);
      eyebrow.castShadow = true;
      this._registerPartMesh('walls', eyebrow, true);
      floorGroup.add(eyebrow);

      if (curvedCorners && f >= 1) {
        const cornerCap = new THREE.Mesh(
          new THREE.CylinderGeometry(0.28, 0.28, 0.24, 16),
          new THREE.MeshStandardMaterial({ color: 0xf4f0e8, roughness: 0.66, metalness: 0.05 })
        );
        cornerCap.position.set(houseW * 0.48, flH - 0.04, houseL / 2 + balconyD * 0.85);
        this._registerPartMesh('walls', cornerCap, true);
        floorGroup.add(cornerCap);
      }

      // Floor 1 Main Door + Ground Stone Cladding + Optional Awning / Side Carport
      if (f === 0) {
        if (hasGroundStone) {
          const stoneMat = new THREE.MeshStandardMaterial({
            color: tplArch?.stoneAndBrick?.colorHex || '#8C8984',
            roughness: 0.72,
            metalness: 0.05,
          });
          const leftPier = new THREE.Mesh(new THREE.BoxGeometry(houseW * 0.16, flH - 0.16, 0.18), stoneMat);
          leftPier.position.set(-houseW * 0.42, flH / 2 + 0.08, houseL / 2 + 0.09);
          const rightPier = new THREE.Mesh(new THREE.BoxGeometry(houseW * 0.16, flH - 0.16, 0.18), stoneMat);
          rightPier.position.set(houseW * 0.42, flH / 2 + 0.08, houseL / 2 + 0.09);
          const topBand = new THREE.Mesh(new THREE.BoxGeometry(houseW + 0.04, 0.46, 0.18), stoneMat);
          topBand.position.set(0, flH - 0.22, houseL / 2 + 0.09);
          this._registerPartMesh('balcony', leftPier, true);
          this._registerPartMesh('balcony', rightPier, true);
          this._registerPartMesh('balcony', topBand, true);
          floorGroup.add(leftPier, rightPier, topBand);
        }

        const doorStyle = ext.doorStyle || 'double-glass';
        const doorSize = ext.doorSize || 'medium';
        const doorPos = ext.doorPosition || 'center';
        const sizeScale = doorSize === 'large' ? 1.24 : doorSize === 'small' ? 0.76 : 1.0;
        const doorW = Math.min(houseW * 0.68, Math.max(1.35, 2.2 * sizeScale));
        const doorH = Math.min(flH - 0.38, doorSize === 'large' ? 2.65 : doorSize === 'small' ? 2.15 : 2.42);
        const doorX =
          doorPos === 'left'
            ? -houseW * 0.2
            : doorPos === 'right'
            ? houseW * 0.2
            : 0;

        const doorFrame = new THREE.Mesh(
          new THREE.BoxGeometry(doorW + 0.18, doorH + 0.12, 0.22),
          new THREE.MeshStandardMaterial({ color: 0x3b424a, roughness: 0.32, metalness: 0.82 })
        );
        doorFrame.position.set(doorX, doorH / 2 + 0.22, houseL / 2 + 0.04);
        this._registerPartMesh('mainDoor', doorFrame, true);
        floorGroup.add(doorFrame);

        if (doorStyle === 'wood-pivot' || doorStyle === 'single-modern') {
          const solidLeaf = new THREE.Mesh(
            new THREE.BoxGeometry(doorW, doorH, 0.14),
            new THREE.MeshStandardMaterial({
              color: doorStyle === 'wood-pivot' ? 0x8e613c : 0x454e56,
              roughness: doorStyle === 'wood-pivot' ? 0.54 : 0.36,
              metalness: doorStyle === 'wood-pivot' ? 0.08 : 0.42,
            })
          );
          solidLeaf.position.set(doorX, doorH / 2 + 0.22, houseL / 2 + 0.1);
          this._registerPartMesh('mainDoor', solidLeaf, true);
          floorGroup.add(solidLeaf);

          const handle = new THREE.Mesh(
            new THREE.BoxGeometry(0.06, 0.82, 0.08),
            new THREE.MeshStandardMaterial({ color: 0xf4d9ae, roughness: 0.25, metalness: 0.85 })
          );
          handle.position.set(doorX + doorW * 0.3, doorH * 0.48 + 0.22, houseL / 2 + 0.2);
          this._registerPartMesh('mainDoor', handle, true);
          floorGroup.add(handle);
        } else {
          const doorPanel = new THREE.Mesh(
            new THREE.BoxGeometry(doorW, doorH, 0.12),
            new THREE.MeshPhysicalMaterial({
              color: 0xaac4d6,
              roughness: 0.08,
              metalness: 0.22,
              transparent: true,
              opacity: 0.8,
              emissive: new THREE.Color(0xf4d9ae),
              emissiveIntensity: 0.18,
            })
          );
          doorPanel.position.set(doorX, doorH / 2 + 0.22, houseL / 2 + 0.1);
          this._registerPartMesh('mainDoor', doorPanel, true);
          floorGroup.add(doorPanel);

          // Center mullion for double-glass
          const mullion = new THREE.Mesh(
            new THREE.BoxGeometry(0.06, doorH, 0.16),
            new THREE.MeshStandardMaterial({ color: 0x3b424a, roughness: 0.3, metalness: 0.8 })
          );
          mullion.position.set(doorX, doorH / 2 + 0.22, houseL / 2 + 0.11);
          this._registerPartMesh('mainDoor', mullion, true);
          floorGroup.add(mullion);
        }

        if (doorStyle === 'arched') {
          const archCap = new THREE.Mesh(
            new THREE.CylinderGeometry(doorW / 2 + 0.08, doorW / 2 + 0.08, 0.22, 20, 1, false, 0, Math.PI),
            new THREE.MeshStandardMaterial({ color: 0x3b424a, roughness: 0.34, metalness: 0.72 })
          );
          archCap.rotation.z = Math.PI / 2;
          archCap.rotation.x = Math.PI / 2;
          archCap.position.set(doorX, doorH + 0.22, houseL / 2 + 0.05);
          this._registerPartMesh('mainDoor', archCap, true);
          floorGroup.add(archCap);
        }

        if (hasAwning) {
          const awning = new THREE.Mesh(
            new THREE.BoxGeometry(houseW * 0.98, 0.12, 1.15),
            new THREE.MeshStandardMaterial({ color: 0x525d68, roughness: 0.52, metalness: 0.25 })
          );
          awning.position.set(0, flH - 0.36, houseL / 2 + 0.62);
          awning.rotation.x = 0.2;
          this._registerPartMesh('roof', awning, true);
          floorGroup.add(awning);
        }

        if (hasSideGarage) {
          const garageRoof = new THREE.Mesh(
            new THREE.BoxGeometry(2.1, 0.18, houseL * 0.55),
            new THREE.MeshStandardMaterial({ color: 0x48515a, roughness: 0.42, metalness: 0.42 })
          );
          garageRoof.position.set(houseW / 2 + 1.05, flH - 0.14, houseL * 0.12);
          const colA = new THREE.Mesh(
            new THREE.BoxGeometry(0.16, flH - 0.15, 0.16),
            new THREE.MeshStandardMaterial({ color: 0x48515a, roughness: 0.4, metalness: 0.5 })
          );
          colA.position.set(houseW / 2 + 1.98, (flH - 0.15) / 2, houseL * 0.36);
          const colB = colA.clone();
          colB.position.set(houseW / 2 + 1.98, (flH - 0.15) / 2, -houseL * 0.12);
          this._registerPartMesh('roof', garageRoof, true);
          this._registerPartMesh('gateFence', colA, true);
          this._registerPartMesh('gateFence', colB, true);
          floorGroup.add(garageRoof, colA, colB);
        }

        const step = new THREE.Mesh(
          new THREE.BoxGeometry(doorW + 0.7, 0.22, 0.7),
          new THREE.MeshStandardMaterial({ color: 0xd9d2c7, roughness: 0.75 })
        );
        step.position.set(doorX, 0.11, houseL / 2 + 0.42);
        this._registerPartMesh('balcony', step, true);
        floorGroup.add(step);
      } else {
        // Upper Floors: Configurable Windows + Balcony Style/Depth + Glass/Iron/Wood Railing
        const winStyle = ext.windowStyle || 'sliding';
        const winSize = ext.windowSize || 'medium';
        const winPos = ext.windowPosition || 'center';
        const winScaleW = winSize === 'large' ? 1.2 : winSize === 'small' ? 0.74 : 1.0;
        const winW = Math.min(houseW * 0.76, houseW * 0.54 * winScaleW);
        const winH =
          winStyle === 'full-height'
            ? flH - 0.34
            : winSize === 'small'
            ? flH * 0.52
            : flH - 0.64;
        const winX =
          winPos === 'left'
            ? -houseW * 0.16
            : winPos === 'right'
            ? houseW * 0.16
            : 0;

        const winFrame = new THREE.Mesh(
          new THREE.BoxGeometry(winW + 0.14, winH + 0.14, 0.16),
          new THREE.MeshStandardMaterial({ color: 0x3f4750, roughness: 0.3, metalness: 0.85 })
        );
        winFrame.position.set(winX, winH / 2 + 0.26, houseL / 2 + 0.02);
        this._registerPartMesh('windows', winFrame, true);
        floorGroup.add(winFrame);

        const winGlass = new THREE.Mesh(
          new THREE.BoxGeometry(winW, winH, 0.08),
          new THREE.MeshPhysicalMaterial({
            color: 0xaac4d6,
            roughness: 0.08,
            metalness: 0.22,
            transparent: true,
            opacity: 0.78,
            emissive: new THREE.Color(0xf4d9ae),
            emissiveIntensity: 0.14,
          })
        );
        winGlass.position.set(winX, winH / 2 + 0.26, houseL / 2 + 0.08);
        this._registerPartMesh('windows', winGlass, true);
        floorGroup.add(winGlass);

        if (winStyle === 'casement') {
          const midBar = new THREE.Mesh(
            new THREE.BoxGeometry(0.05, winH, 0.12),
            new THREE.MeshStandardMaterial({ color: 0x3f4750, roughness: 0.3, metalness: 0.8 })
          );
          midBar.position.set(winX, winH / 2 + 0.26, houseL / 2 + 0.09);
          this._registerPartMesh('windows', midBar, true);
          floorGroup.add(midBar);
        } else if (winStyle === 'arched') {
          const wArch = new THREE.Mesh(
            new THREE.CylinderGeometry(winW * 0.38, winW * 0.38, 0.14, 18, 1, false, 0, Math.PI),
            new THREE.MeshStandardMaterial({ color: 0x3f4750, roughness: 0.3, metalness: 0.8 })
          );
          wArch.rotation.z = Math.PI / 2;
          wArch.rotation.x = Math.PI / 2;
          wArch.position.set(winX, winH + 0.26, houseL / 2 + 0.05);
          this._registerPartMesh('windows', wArch, true);
          floorGroup.add(wArch);
        }

        // Balcony deck (supports cantilever, recessed, curved, planter)
        const balcW = balconyStyle === 'recessed' ? houseW * 0.66 : houseW * 0.84;
        const effectiveBalcD = balconyStyle === 'recessed' ? Math.max(0.65, activeBalconyD * 0.75) : activeBalconyD;
        const balcMesh = new THREE.Mesh(
          new THREE.BoxGeometry(balcW, 0.22, effectiveBalcD),
          new THREE.MeshStandardMaterial({ color: 0xe2dcd2, roughness: 0.72 })
        );
        balcMesh.position.set(0, 0.12, houseL / 2 + effectiveBalcD / 2);
        balcMesh.castShadow = true;
        this._registerPartMesh('balcony', balcMesh, true);
        floorGroup.add(balcMesh);

        if (balconyStyle === 'curved') {
          const curveLip = new THREE.Mesh(
            new THREE.CylinderGeometry(balcW * 0.5, balcW * 0.5, 0.22, 24, 1, false, -Math.PI / 2, Math.PI),
            new THREE.MeshStandardMaterial({ color: 0xe2dcd2, roughness: 0.7 })
          );
          curveLip.scale.set(1, 1, 0.28);
          curveLip.position.set(0, 0.12, houseL / 2 + effectiveBalcD);
          this._registerPartMesh('balcony', curveLip, true);
          floorGroup.add(curveLip);
        }

        // Railing (glass / iron-bars / wood-slats)
        const railZ = houseL / 2 + effectiveBalcD - 0.05;
        if (railingType === 'iron-bars') {
          const barMat = new THREE.MeshStandardMaterial({ color: 0x363d44, roughness: 0.32, metalness: 0.82 });
          const count = 12;
          for (let b = 0; b <= count; b += 1) {
            const bx = -balcW / 2 + (b / count) * balcW;
            const bar = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.86, 0.04), barMat);
            bar.position.set(bx, 0.65, railZ);
            this._registerPartMesh('railing', bar, true);
            floorGroup.add(bar);
          }
        } else if (railingType === 'wood-slats') {
          const woodRailMat = new THREE.MeshStandardMaterial({ color: 0xa8784d, roughness: 0.54, metalness: 0.06 });
          const count = 10;
          for (let b = 0; b <= count; b += 1) {
            const bx = -balcW / 2 + (b / count) * balcW;
            const slat = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.86, 0.05), woodRailMat);
            slat.position.set(bx, 0.65, railZ);
            this._registerPartMesh('railing', slat, true);
            floorGroup.add(slat);
          }
        } else {
          const railGlass = new THREE.Mesh(
            new THREE.BoxGeometry(balcW - 0.06, 0.86, 0.06),
            new THREE.MeshPhysicalMaterial({
              color: 0xc2d8e4,
              roughness: 0.08,
              metalness: 0.15,
              transparent: true,
              opacity: 0.45,
            })
          );
          railGlass.position.set(0, 0.65, railZ);
          this._registerPartMesh('railing', railGlass, true);
          floorGroup.add(railGlass);
        }

        const handrail = new THREE.Mesh(
          new THREE.BoxGeometry(balcW, 0.06, 0.09),
          new THREE.MeshStandardMaterial({
            color: railingType === 'wood-slats' ? 0x8f6139 : 0x454e58,
            roughness: railingType === 'wood-slats' ? 0.5 : 0.25,
            metalness: railingType === 'wood-slats' ? 0.08 : 0.85,
          })
        );
        handrail.position.set(0, 1.1, railZ);
        this._registerPartMesh('railing', handrail, true);
        floorGroup.add(handrail);

        // Balcony planter greenery & hanging vines
        if (greenDensity !== 'minimal') {
          const planterW = greenDensity === 'lush' ? houseW * 0.44 : houseW * 0.26;
          const planter = new THREE.Mesh(
            new THREE.BoxGeometry(planterW, 0.36, 0.34),
            new THREE.MeshStandardMaterial({ color: 0x5d8254, roughness: 0.88 })
          );
          planter.position.set(houseW * 0.16, 0.38, houseL / 2 + effectiveBalcD - 0.22);
          this._registerPartMesh('garden', planter, true);
          floorGroup.add(planter);

          if (hasHangingVines) {
            const vine = new THREE.Mesh(
              new THREE.BoxGeometry(planterW * 0.85, 0.66, 0.14),
              new THREE.MeshStandardMaterial({ color: 0x6b935f, roughness: 0.9 })
            );
            vine.position.set(houseW * 0.16, -0.06, houseL / 2 + effectiveBalcD + 0.04);
            this._registerPartMesh('garden', vine, true);
            floorGroup.add(vine);
          }
        }
      }

      // Dynamic Side & Extra Windows controlled by ext.windowCount (1..6)
      const totalWins = Math.max(1, Math.min(6, Number(ext.windowCount ?? 3)));
      const sideScale = (ext.windowSize === 'large' ? 1.2 : ext.windowSize === 'small' ? 0.72 : 1.0);
      const sideWinGeo = new THREE.BoxGeometry(0.12, flH * 0.46 * sideScale, houseL * 0.22 * sideScale);
      const sideWinMat = new THREE.MeshPhysicalMaterial({
        color: 0xaac4d6,
        roughness: 0.1,
        metalness: 0.2,
        transparent: true,
        opacity: 0.76,
        emissive: new THREE.Color(0xf4d9ae),
        emissiveIntensity: 0.12,
      });
      const sideSlots = [
        { side: -1, z: 0.8 },
        { side: 1, z: -0.6 },
        { side: -1, z: -1.6 },
        { side: 1, z: 1.4 },
        { side: -1, z: 2.2 },
      ];
      const sideCount = Math.max(0, totalWins - 1);
      for (let wi = 0; wi < Math.min(sideCount, sideSlots.length); wi += 1) {
        const slot = sideSlots[wi];
        const sw = new THREE.Mesh(sideWinGeo, sideWinMat.clone());
        sw.position.set(slot.side * (houseW / 2 + 0.03), flH * 0.56, Math.max(-houseL * 0.34, Math.min(houseL * 0.34, slot.z)));
        this._registerPartMesh('windows', sw, true);
        floorGroup.add(sw);
      }

      this.floorGroups.push(floorGroup);
      this.rootGroup.add(floorGroup);
    }

    // 4. ROOF GROUP (Authentic Mái Nhật Hipped, Mái Thái Gable, Cantilever Flat, Pergola, Polycarbonate)
    this.roofGroup = new THREE.Group();
    this.roofGroup.userData = { baseY: 0.16 + totalH };
    this.roofGroup.position.y = this.roofGroup.userData.baseY;

    const roofMat = new THREE.MeshStandardMaterial({ color: 0x4b5561, roughness: 0.50, metalness: 0.24 });
    const useStandingSeam = houseTypeId === 'nha-tien-che';
    if (roofKind === 'japanese' || ext.roofType.includes('Nhật')) {
      const rH = Math.max(1.25, Math.min(2.3, houseW * 0.22));
      this._buildJapaneseHipRoof(this.roofGroup, houseW, houseL, rH, roofMat, {
        addSecondaryFront: houseTypeId === 'biet-thu',
      });
    } else if (roofKind === 'thai' || ext.roofType.includes('Thái') || houseTypeId === 'nha-cap-4' || houseTypeId === 'nha-tien-che') {
      const rH = Math.max(1.55, Math.min(2.5, houseW * 0.26));
      this._buildPitchedGableRoof(this.roofGroup, houseW, houseL, rH, roofMat, {
        overhangX: houseTypeId === 'nha-tien-che' ? 0.35 : 0.52,
        overhangZ: 0.52,
        addFrontSubGable: houseTypeId === 'biet-thu' || ext.roofType.includes('Thái'),
        standingSeam: useStandingSeam,
      });
    } else if (roofKind === 'pergola') {
      this._buildFloatingCantileverFlatRoof(this.roofGroup, houseW, houseL, roofMat, {
        overhang: 0.45,
        hasSkylight: false,
      });

      const postMat = new THREE.MeshStandardMaterial({ color: 0x3b424a, roughness: 0.34, metalness: 0.74 });
      const beamMat = new THREE.MeshStandardMaterial({ color: 0xb88652, roughness: 0.52, metalness: 0.06 });
      const perH = 2.05;
      [
        [-houseW * 0.46, houseL * 0.46],
        [houseW * 0.46, houseL * 0.46],
        [-houseW * 0.46, -houseL * 0.06],
        [houseW * 0.46, -houseL * 0.06],
      ].forEach(([px, pz]) => {
        const post = new THREE.Mesh(new THREE.BoxGeometry(0.14, perH, 0.14), postMat);
        post.position.set(px, perH / 2 + 0.36, pz);
        this._registerPartMesh('roof', post, true, true);
        this.roofGroup.add(post);
      });
      for (let s = 0; s < 8; s += 1) {
        const beam = new THREE.Mesh(new THREE.BoxGeometry(houseW + 0.16, 0.09, 0.12), beamMat);
        beam.position.set(0, perH + 0.36, -houseL * 0.04 + s * ((houseL * 0.52) / 7));
        this._registerPartMesh('facade', beam, true);
        this.roofGroup.add(beam);
      }

      if (tplArch?.greeneryLandscape?.hasRooftopTree) {
        const bush = new THREE.Mesh(
          new THREE.DodecahedronGeometry(0.68, 1),
          new THREE.MeshStandardMaterial({ color: 0x528249, roughness: 0.86 })
        );
        bush.position.set(houseW * 0.26, 1.05, houseL * 0.26);
        this._registerPartMesh('garden', bush, true, true);
        this.roofGroup.add(bush);
      }
    } else if (roofKind === 'polycarbonate') {
      this._buildFloatingCantileverFlatRoof(this.roofGroup, houseW, houseL, roofMat, {
        overhang: 0.42,
        hasSkylight: false,
      });

      const poly = new THREE.Mesh(
        new THREE.BoxGeometry(houseW + 0.2, 0.07, houseL * 0.58),
        new THREE.MeshPhysicalMaterial({ color: 0xd0e4f0, roughness: 0.12, metalness: 0.15, transparent: true, opacity: 0.55 })
      );
      poly.position.set(0, 2.25, houseL * 0.18);
      this._registerPartMesh('roof', poly, true, true);
      this.roofGroup.add(poly);
    } else {
      const ov = isWideDetached ? 0.85 : houseTypeId === 'nha-pho' ? 0.65 : 0.48;
      this._buildFloatingCantileverFlatRoof(this.roofGroup, houseW, houseL, roofMat, {
        overhang: ov,
        hasSkylight: houseTypeId !== 'nha-container' && houseTypeId !== 'nha-tro',
      });
    }
    this.rootGroup.add(this.roofGroup);

    // 5. STRUCTURAL FRAME GROUP (Stage 07 X-Ray & Stage 09 BOQ highlight)
    // 6. MEP 3D CONDUIT SYSTEM (Stage 08 & Stage 09 BOQ highlight)
    const cfModel = state.cadfabric?.active && state.cadfabric?.preferGlb ? state.cadfabric?.bundle?.cadModel : null;
    if (cfModel) {
      this._buildCadFabricStructure(cfModel, null, state.structure?.foundationType);
      this._buildCadFabricMep(cfModel);
    } else {
      this._buildStructuralFrame(houseW, houseL, floors, flH, state.structure.foundationType);
      this._buildMepConduits(houseW, houseL, floors, flH);
    }

    // 7. 3D DIMENSION GUIDES (when measure tool is active)
    this._buildDimensionGuides(houseW, houseL, totalH);
  }

  _mergeNormalizedGeos(geos) {
    if (!geos || geos.length === 0) return null;
    const norm = [];
    for (const raw of geos) {
      if (!raw) continue;
      const g = raw.index ? raw.toNonIndexed() : raw;
      if (!g.getAttribute('normal')) g.computeVertexNormals();
      for (const attr of Object.keys(g.attributes)) {
        if (attr !== 'position' && attr !== 'normal') g.deleteAttribute(attr);
      }
      g.morphAttributes = {};
      norm.push(g);
      if (g !== raw) raw.dispose();
    }
    if (norm.length === 0) return null;
    const merged = mergeGeometries(norm, false);
    norm.forEach((g) => g.dispose());
    return merged || null;
  }

  _makeSegmentCylinderGeo(a, b, radius, radialSegs = 7) {
    const len = a.distanceTo(b);
    if (len < 0.03) return null;
    const geo = new THREE.CylinderGeometry(radius, radius, len, radialSegs);
    const dir = new THREE.Vector3().subVectors(b, a).normalize();
    const quat = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir);
    const mid = new THREE.Vector3().addVectors(a, b).multiplyScalar(0.5);
    const mat = new THREE.Matrix4().compose(mid, quat, new THREE.Vector3(1, 1, 1));
    geo.applyMatrix4(mat);
    return geo;
  }

  _makeCadToWorldMapper(cm, bp = null) {
    const sw = cm.site?.widthM || 5;
    const sl = cm.site?.depthM || 18;
    const tr = bp?.bimTransform || cm.blueprint3d?.bimTransform || null;
    if (!tr) {
      return {
        sw,
        sl,
        toWorld: (x, y, z) => new THREE.Vector3(x - sw / 2, z, sl / 2 - y),
        sxRatio: 1,
        szRatio: 1,
      };
    }
    const srcMinX = Number(tr.srcMinX ?? 0);
    const srcMaxX = Number(tr.srcMaxX ?? sw);
    const srcMinY = Number(tr.srcMinY ?? 0);
    const srcMaxY = Number(tr.srcMaxY ?? sl);
    const srcSpanX = Math.max(0.5, srcMaxX - srcMinX);
    const srcSpanY = Math.max(0.5, srcMaxY - srcMinY);
    const srcMidX = (srcMinX + srcMaxX) * 0.5;
    const srcMidY = (srcMinY + srcMaxY) * 0.5;
    const dstW = Math.max(1.0, Number(tr.dstWidth || srcSpanX));
    const dstD = Math.max(1.0, Number(tr.dstDepth || srcSpanY));
    const dstCx = Number(tr.dstCenterX || 0);
    const dstCz = Number(tr.dstCenterZ || 0);
    const plinthY = Number(tr.plinthY || 0);
    const sxRatio = dstW / srcSpanX;
    const szRatio = dstD / srcSpanY;
    return {
      sw,
      sl,
      sxRatio,
      szRatio,
      toWorld: (x, y, z) =>
        new THREE.Vector3(
          dstCx + (x - srcMidX) * sxRatio,
          plinthY + z,
          dstCz + (srcMidY - y) * szRatio
        ),
    };
  }

  _rebuildSubterraneanDatum(spanW, spanL) {
    if (!this.subterraneanContextGroup) return;
    this._clearGroup(this.subterraneanContextGroup);
    const w = Math.max(4.5, Number(spanW) || 5) + 2.2;
    const l = Math.max(9.0, Number(spanL) || 16) + 2.4;
    const depthH = 2.2;

    // 1. Cốt nền tự nhiên ±0.000 translucent ground horizon stratum
    const groundPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(w, l),
      new THREE.MeshStandardMaterial({
        color: 0x334155,
        roughness: 0.92,
        metalness: 0.02,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
        side: THREE.DoubleSide,
      })
    );
    groundPlane.rotation.x = -Math.PI / 2;
    groundPlane.position.y = -0.015;
    groundPlane.renderOrder = 2;
    this.subterraneanContextGroup.add(groundPlane);

    // 2. Subterranean cutaway soil volume (Z < 0) so buried footings, cisterns & septic tanks look truly underground
    const soilGeo = new THREE.BoxGeometry(w, depthH, l);
    const soilBox = new THREE.Mesh(
      soilGeo,
      new THREE.MeshStandardMaterial({
        color: 0x1e293b,
        roughness: 0.95,
        metalness: 0.0,
        transparent: true,
        opacity: 0.07,
        depthWrite: false,
        side: THREE.BackSide,
      })
    );
    soilBox.position.y = -0.02 - depthH * 0.5;
    soilBox.renderOrder = 1;
    this.subterraneanContextGroup.add(soilBox);

    const soilEdges = new THREE.LineSegments(
      new THREE.EdgesGeometry(soilGeo),
      new THREE.LineBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.34 })
    );
    soilEdges.position.copy(soilBox.position);
    this.subterraneanContextGroup.add(soilEdges);
  }

  _subtractSlabVoids2D(rx0, ry0, rw0, rd0, voids) {
    let rects = [[rx0, ry0, rx0 + rw0, ry0 + rd0]];
    (voids || []).forEach((vr) => {
      if (!Array.isArray(vr) || vr.length < 4) return;
      const vx0 = Number(vr[0]) || 0;
      const vy0 = Number(vr[1]) || 0;
      const vx1 = vx0 + (Number(vr[2]) || 0);
      const vy1 = vy0 + (Number(vr[3]) || 0);
      const next = [];
      rects.forEach(([ax0, ay0, ax1, ay1]) => {
        const ix0 = Math.max(ax0, vx0);
        const iy0 = Math.max(ay0, vy0);
        const ix1 = Math.min(ax1, vx1);
        const iy1 = Math.min(ay1, vy1);
        if (ix1 - ix0 <= 0.06 || iy1 - iy0 <= 0.06) {
          next.push([ax0, ay0, ax1, ay1]);
          return;
        }
        if (ix0 - ax0 > 0.06) next.push([ax0, ay0, ix0, ay1]);
        if (ax1 - ix1 > 0.06) next.push([ix1, ay0, ax1, ay1]);
        if (iy0 - ay0 > 0.06) next.push([ix0, ay0, ix1, iy0]);
        if (ay1 - iy1 > 0.06) next.push([ix0, iy1, ix1, ay1]);
      });
      rects = next;
    });
    return rects;
  }

  _makeOrientedBoxGeo(a, b, widthX, heightY) {
    const len = a.distanceTo(b);
    if (len < 0.04) return null;
    const geo = new THREE.BoxGeometry(widthX, len, heightY);
    const dir = new THREE.Vector3().subVectors(b, a).normalize();
    const quat = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir);
    const mid = new THREE.Vector3().addVectors(a, b).multiplyScalar(0.5);
    geo.applyMatrix4(new THREE.Matrix4().compose(mid, quat, new THREE.Vector3(1, 1, 1)));
    return geo;
  }

  _wallNormalYaw(wallNormal) {
    if (!Array.isArray(wallNormal) || wallNormal.length < 2) return 0;
    const nx = Number(wallNormal[0]) || 0;
    const ny = Number(wallNormal[1]) || 0;
    if (Math.abs(nx) < 0.01 && Math.abs(ny) < 0.01) return 0;
    // CAD Z-up normal (nx, ny) -> Three.js Y-up horizontal normal (nx, -ny); face normal aligns local +Z
    return Math.atan2(nx, -ny);
  }

  _buildCadFabricStructure(cm, bp = null, foundationOverride = null) {
    const { sw, sl, sxRatio, szRatio, toWorld } = this._makeCadToWorldMapper(cm, bp);
    this._rebuildSubterraneanDatum(sw * sxRatio, sl * szRatio);

    const ensureStructGroup = (key) => {
      if (!this.structuralGroups.has(key)) {
        const g = new THREE.Group();
        this.structuralGroups.set(key, g);
        this.structureRoot.add(g);
      }
      return this.structuralGroups.get(key);
    };

    const addStructMesh = (key, geo, mat, { withEdges = false, concealed = true } = {}) => {
      if (!geo) return;
      const mesh = new THREE.Mesh(geo, mat);
      mesh.userData.partId = `struct:${key}`;
      mesh.userData.isConcealedStruct = concealed;
      mesh.renderOrder = 3;
      const grp = ensureStructGroup(key);
      grp.add(mesh);
      this._registerPartMesh(`struct:${key}`, mesh, false);
      if (withEdges) {
        const edges = new THREE.LineSegments(
          new THREE.EdgesGeometry(geo, 24),
          new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.36 })
        );
        edges.userData.isConcealedStruct = concealed;
        edges.renderOrder = 3;
        grp.add(edges);
      }
    };

    // Realistic matte reinforced-concrete (BTCT) materials instead of glossy gold boxes
    const mongMat = new THREE.MeshStandardMaterial({ color: 0x7c8794, roughness: 0.86, metalness: 0.04 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0xb0bac6, roughness: 0.78, metalness: 0.05 });
    const beamMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.80, metalness: 0.05 });
    const slabMat = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.74,
      metalness: 0.03,
      transparent: true,
      opacity: 0.44,
      depthWrite: false,
    });
    const roofStructMat = new THREE.MeshStandardMaterial({
      color: 0xdbe3ec,
      roughness: 0.65,
      metalness: 0.08,
      transparent: true,
      opacity: 0.72,
    });

    // 1. Móng ngầm, Cọc BTCT, Cổ cột móng & Đà kiềng (Zero floating gap below ±0.000!)
    const mongGeos = [];
    const padTopPoints = [];
    let avgFootingTopZ = -0.35;
    if ((cm.footings || []).length > 0) {
      avgFootingTopZ =
        (cm.footings || []).reduce((acc, ft) => acc + Number(ft.topZM ?? -0.35), 0) / cm.footings.length;
    }

    (cm.footings || []).forEach((ft) => {
      const [fx, fy, fw, fh] = ft.rectM || [0, 0, 1.1, 1.1];
      const th = ft.thicknessM || 0.5;
      const topZ = Number(ft.topZM ?? -0.35);
      const p = toWorld(fx + fw / 2, fy + fh / 2, topZ - th / 2);
      const effW = (foundationOverride === 'don' ? fw * 1.2 : fw) * sxRatio;
      const effD = (foundationOverride === 'don' ? fh * 1.2 : fh) * szRatio;
      // Stepped reinforced concrete pad footing (đế móng + vát tháp móng)
      const baseBox = new THREE.BoxGeometry(effW, th * 0.68, effD);
      baseBox.translate(p.x, p.y - th * 0.16, p.z);
      mongGeos.push(baseBox);
      const taperBox = new THREE.BoxGeometry(effW * 0.66, th * 0.34, effD * 0.66);
      taperBox.translate(p.x, p.y + th * 0.33, p.z);
      mongGeos.push(taperBox);
      padTopPoints.push(toWorld(fx + fw / 2, fy + fh / 2, topZ));

      const usePile =
        foundationOverride === 'coc' ||
        (!foundationOverride && String(ft.foundationType || '').includes('pile'));
      if (usePile) {
        const offsets = effW >= 1.1 ? [[-0.26, -0.26], [0.26, 0.26]] : [[0, 0]];
        offsets.forEach(([ox, oz]) => {
          const pile = new THREE.CylinderGeometry(0.13, 0.13, 1.85, 10);
          pile.translate(p.x + ox, p.y - th * 0.5 - 0.92, p.z + oz);
          mongGeos.push(pile);
        });
      }
    });

    // Ground-storey column pedestals (Cổ cột móng từ mặt móng lên ±0.000) & Ground Tie-Beams (Đà kiềng BTCT chữ nhật)
    const groundColBases = [];
    (cm.columns || []).forEach((col) => {
      const elev = Number(col.elevationM || 0);
      if (elev <= 0.08) {
        const pedTop = elev;
        const pedBot = Math.min(avgFootingTopZ, -0.32);
        const pedH = Math.max(0.18, pedTop - pedBot);
        const cp = toWorld(col.cx || 0, col.cy || 0, pedBot + pedH * 0.5);
        const pedW = Math.max(0.22, (col.sx || 0.2) + 0.04);
        const pedD = Math.max(0.24, (col.sy || 0.25) + 0.04);
        const pedBox = new THREE.BoxGeometry(pedW, pedH, pedD);
        pedBox.translate(cp.x, cp.y, cp.z);
        mongGeos.push(pedBox);
        groundColBases.push(toWorld(col.cx || 0, col.cy || 0, -0.17));
      }
    });

    const tieNodes = groundColBases.length >= 2 ? groundColBases : padTopPoints;
    const isStrip = foundationOverride === 'bang';
    const tieW = isStrip ? 0.52 : 0.22;
    const tieH = isStrip ? 0.38 : 0.30;
    for (let i = 0; i < tieNodes.length; i += 1) {
      for (let j = i + 1; j < tieNodes.length; j += 1) {
        const a = tieNodes[i];
        const b = tieNodes[j];
        const dist = a.distanceTo(b);
        if (dist < 0.4 || dist > 7.8) continue;
        const alignedX = Math.abs(a.x - b.x) < 0.28;
        const alignedZ = Math.abs(a.z - b.z) < 0.28;
        if (!alignedX && !alignedZ) continue;
        const dx = b.x - a.x;
        const dz = b.z - a.z;
        const tieBox = new THREE.BoxGeometry(dist, tieH, tieW);
        tieBox.rotateY(-Math.atan2(dz, dx));
        tieBox.translate((a.x + b.x) * 0.5, isStrip ? -0.22 : -0.16, (a.z + b.z) * 0.5);
        mongGeos.push(tieBox);
      }
    }
    addStructMesh('mong', this._mergeNormalizedGeos(mongGeos), mongMat, { withEdges: true, concealed: true });

    // 2. Cột BTCT âm tường (Columns flush inside 200mm walls)
    const colGeos = [];
    (cm.columns || []).forEach((col) => {
      const ch = col.heightM || 3.4;
      const p = toWorld(col.cx || 0, col.cy || 0, (col.elevationM || 0) + ch / 2);
      const box = new THREE.BoxGeometry(Math.max(0.18, (col.sx || 0.2) * sxRatio), ch, Math.max(0.18, (col.sy || 0.25) * szRatio));
      box.translate(p.x, p.y, p.z);
      colGeos.push(box);
    });
    (bp?.wingStructure?.columns || []).forEach((wc) => {
      const s = wc.size || [0.22, 3.4, 0.22];
      const pos = wc.pos || [0, 1.7, 0];
      const box = new THREE.BoxGeometry(s[0], s[1], s[2]);
      box.translate(pos[0], pos[1], pos[2]);
      colGeos.push(box);
    });
    addStructMesh('cot', this._mergeNormalizedGeos(colGeos), colMat, { withEdges: true, concealed: true });

    // 3. Dầm BTCT âm trần (Beams flush below slab soffits)
    const beamGeos = [];
    (cm.beams || []).forEach((bm) => {
      const bh = bm.h || 0.35;
      const p1 = toWorld(bm.x1 || 0, bm.y1 || 0, (bm.topZM || 3.4) - bh / 2);
      const p2 = toWorld(bm.x2 || 0, bm.y2 || 0, (bm.topZM || 3.4) - bh / 2);
      const len = p1.distanceTo(p2);
      if (len < 0.08) return;
      const dx = p2.x - p1.x;
      const dz = p2.z - p1.z;
      const box = new THREE.BoxGeometry(len, bh, Math.max(0.18, bm.w || 0.2));
      box.rotateY(-Math.atan2(dz, dx));
      box.translate((p1.x + p2.x) * 0.5, p1.y, (p1.z + p2.z) * 0.5);
      beamGeos.push(box);
    });
    addStructMesh('dam', this._mergeNormalizedGeos(beamGeos), beamMat, { withEdges: true, concealed: true });

    // 4. Bản sàn BTCT có chừa lỗ mở Cầu thang & Hộp kỹ thuật MEP (Void-subtracted Slabs & Roof Trusses)
    const roofIds = new Set((cm.storeys || []).filter((s) => s.isRoof).map((s) => s.id));
    const shaftVoids = (cm.mepShafts || []).map((sh) => sh.rectM).filter(Boolean);
    const sanGeos = [];
    const maiGeos = [];
    (cm.slabs || []).forEach((slb) => {
      const [rx, ry, rw, rd] = slb.rectM || [0, 0, sw, sl];
      const th = slb.thicknessM || 0.12;
      const isGroundSlab = Math.abs(Number(slb.elevationM || 0)) < 0.08 && !roofIds.has(slb.storeyId);
      const activeVoids = isGroundSlab ? [] : [...(slb.voidRectsM || []), ...shaftVoids];
      const pieces = this._subtractSlabVoids2D(rx, ry, rw, rd, activeVoids);
      pieces.forEach(([px0, py0, px1, py1]) => {
        const pw = px1 - px0;
        const pd = py1 - py0;
        if (pw < 0.06 || pd < 0.06) return;
        const p = toWorld(px0 + pw * 0.5, py0 + pd * 0.5, (slb.elevationM || 0) - th * 0.5);
        const box = new THREE.BoxGeometry(pw * sxRatio, th, pd * szRatio);
        box.translate(p.x, p.y, p.z);
        if (roofIds.has(slb.storeyId)) maiGeos.push(box);
        else sanGeos.push(box);
      });
    });
    (bp?.wingStructure?.roofTrusses || []).forEach((seg) => {
      if (!Array.isArray(seg) || seg.length < 2) return;
      const g = this._makeOrientedBoxGeo(
        new THREE.Vector3(seg[0][0], seg[0][1], seg[0][2]),
        new THREE.Vector3(seg[1][0], seg[1][1], seg[1][2]),
        0.07,
        0.09
      );
      if (g) maiGeos.push(g);
    });
    addStructMesh('san', this._mergeNormalizedGeos(sanGeos), slabMat, { withEdges: false, concealed: true });
    addStructMesh('mai', this._mergeNormalizedGeos(maiGeos), roofStructMat, { withEdges: true, concealed: true });
  }

  _buildCadFabricMep(cm, bp = null) {
    const { sxRatio, szRatio, toWorld } = this._makeCadToWorldMapper(cm, bp);
    const nonRoof = (cm.storeys || []).filter((s) => !s.isRoof);
    const totalH = nonRoof.reduce((sum, s) => sum + (s.heightM || 3.4), 0) || 10.5;
    const toWorldPt = (pt) => toWorld(pt?.[0] || 0, pt?.[1] || 0, pt?.[2] || 0);

    const ensureMepGroup = (sysId) => {
      if (!this.mepGroups.has(sysId)) {
        const g = new THREE.Group();
        this.mepGroups.set(sysId, g);
        this.mepRoot.add(g);
      }
      return this.mepGroups.get(sysId);
    };
    const addMepObj = (sysId, obj, { concealed = true, zone = 'ceilingShaft' } = {}) => {
      if (!obj) return;
      obj.userData.partId = `mep:${sysId}`;
      obj.userData.isConcealedMep = concealed;
      obj.userData.concealedZone = zone;
      obj.renderOrder = concealed ? 4 : 5;
      ensureMepGroup(sysId).add(obj);
      this._registerPartMesh(`mep:${sysId}`, obj, false);
    };
    // Realistic satin PPR / uPVC / galvanized steel / HD-PVC materials (subtle shading, NOT glowing neon tubes)
    const makeMepMat = (colorHex, extra = {}) =>
      new THREE.MeshStandardMaterial({
        color: colorHex,
        emissive: colorHex,
        emissiveIntensity: 0.12,
        roughness: 0.36,
        metalness: 0.14,
        ...extra,
      });

    const classifyInstallZone = (r, fallbackMode = 'CONCEALED_ABOVE_CEILING') => {
      const m = String(r?.installMode || fallbackMode).toUpperCase();
      const zMax = Math.max(Number(r?.startM?.[2] ?? 0), Number(r?.endM?.[2] ?? 0));
      const zMin = Math.min(Number(r?.startM?.[2] ?? 0), Number(r?.endM?.[2] ?? 0));
      if (m === 'UNDERGROUND' || zMax <= 0.06) {
        return { concealed: true, zone: 'underground', mode: 'UNDERGROUND' };
      }
      if (m === 'EXPOSED_TECHNICAL_ROOF' || zMin >= totalH - 0.1) {
        return { concealed: false, zone: 'exposed', mode: 'EXPOSED_TECHNICAL_ROOF' };
      }
      if (m === 'CONCEALED_IN_WALL' || m === 'CONCEALED_IN_FLOOR' || m === 'CONCEALED_IN_SLAB') {
        return { concealed: true, zone: 'inWallFloor', mode: m };
      }
      return { concealed: true, zone: 'ceilingShaft', mode: m };
    };

    const wallChaseMat = new THREE.MeshStandardMaterial({
      color: 0x94a3b8,
      roughness: 0.9,
      metalness: 0.0,
      transparent: true,
      opacity: 0.22,
      depthWrite: false,
    });
    const floorScreedChannelMat = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.88,
      metalness: 0.0,
      transparent: true,
      opacity: 0.20,
      depthWrite: false,
    });

    // Helper: adds true-scale 3D pipe/conduit runs partitioned by concealed zone + subtle wall-chase / screed housings
    const addPartitionedRuns = (sysId, runs, colorHex, minRadius, defaultDiamM, matExtra = {}) => {
      const byZone = { underground: [], inWallFloor: [], ceilingShaft: [], exposed: [] };
      const wallChaseGeos = [];
      const screedGeos = [];
      (runs || []).forEach((r) => {
        const a = toWorldPt(r.startM);
        const b = toWorldPt(r.endM);
        const len = a.distanceTo(b);
        if (len < 0.025) return;
        const trueRad = Math.max(minRadius, (Number(r.diameterM) || defaultDiamM) * 0.5);
        const zInfo = classifyInstallZone(r);
        const g = this._makeSegmentCylinderGeo(a, b, trueRad, 8);
        if (g) byZone[zInfo.zone].push(g);

        if (zInfo.mode === 'CONCEALED_IN_WALL' && len >= 0.16) {
          const ch = this._makeOrientedBoxGeo(a, b, Math.max(0.042, trueRad * 2.5), Math.max(0.036, trueRad * 2.2));
          if (ch) wallChaseGeos.push(ch);
        } else if (zInfo.mode === 'CONCEALED_IN_FLOOR' && len >= 0.20) {
          const sc = this._makeOrientedBoxGeo(a, b, 0.056, 0.024);
          if (sc) screedGeos.push(sc);
        }
      });

      Object.entries(byZone).forEach(([zoneKey, geos]) => {
        const merged = this._mergeNormalizedGeos(geos);
        if (merged) {
          addMepObj(sysId, new THREE.Mesh(merged, makeMepMat(colorHex, matExtra)), {
            concealed: zoneKey !== 'exposed',
            zone: zoneKey,
          });
        }
      });
      const mChase = this._mergeNormalizedGeos(wallChaseGeos);
      if (mChase) {
        addMepObj(sysId, new THREE.Mesh(mChase, wallChaseMat), { concealed: true, zone: 'inWallFloor' });
      }
      const mScreed = this._mergeNormalizedGeos(screedGeos);
      if (mScreed) {
        addMepObj(sysId, new THREE.Mesh(mScreed, floorScreedChannelMat), { concealed: true, zone: 'inWallFloor' });
      }
    };

    const elecRuns = cm.elecRuns || [];
    const elecDevices = cm.elecDevices || [];
    const mepRuns = cm.mepRuns || [];
    const mepEquip = cm.mepEquipment || [];
    const elvDevices = cm.elecElv?.devices || [];
    const subRuns = cm.subsystemRuns || [];
    const shafts = cm.mepShafts || [];
    const sleeves = cm.mepSleeves || [];

    // 1. Điện động lực, Ống luồn dây âm sàn/âm tường & Tủ MSB/DB ốp phẳng vách (electric)
    ensureMepGroup('electric');
    // Vertical feeder cable tray / trunking + DB feeders
    const feederRuns = elecRuns.filter((r) => /FEEDER|KITCHEN_3P/i.test(r.circuitType || ''));
    const trayGeos = [];
    const feederCondRuns = [];
    feederRuns.forEach((r) => {
      const a = toWorldPt(r.startM);
      const b = toWorldPt(r.endM);
      if (r.circuitType === 'FEEDER_3P' && Math.hypot(b.x - a.x, b.z - a.z) < 0.08) {
        const tg = this._makeOrientedBoxGeo(a, b, 0.095, 0.05);
        if (tg) trayGeos.push(tg);
      } else {
        feederCondRuns.push(r);
      }
    });
    const mTray = this._mergeNormalizedGeos(trayGeos);
    if (mTray) {
      addMepObj(
        'electric',
        new THREE.Mesh(mTray, makeMepMat(0x94a3b8, { metalness: 0.62, roughness: 0.3, emissiveIntensity: 0.06 })),
        { concealed: true, zone: 'ceilingShaft' }
      );
    }
    addPartitionedRuns('electric', feederCondRuns, 0xd97706, 0.015, 0.032);
    // Floor-screed socket conduits (warm orange HD-PVC) vs ceiling/wall power conduits (amber PVC Ø25)
    const powerRuns = elecRuns.filter((r) => r.circuitType === 'POWER');
    addPartitionedRuns(
      'electric',
      powerRuns.filter((r) => String(r.installMode || '').toUpperCase() === 'CONCEALED_IN_FLOOR'),
      0xea580c,
      0.0125,
      0.025
    );
    addPartitionedRuns(
      'electric',
      powerRuns.filter((r) => String(r.installMode || '').toUpperCase() !== 'CONCEALED_IN_FLOOR'),
      0xf59e0b,
      0.012,
      0.025
    );

    // Wall-oriented recessed distribution boards (MSB & DB) + flush faceplate switches/sockets + concealed backboxes
    const panelBodyGeos = [];
    const panelTrimGeos = [];
    (cm.elecPanels || []).forEach((ep) => {
      const p = toWorldPt(ep.posM);
      const yaw = this._wallNormalYaw(ep.wallNormal);
      const isMsb = /MSB/i.test(ep.id || '');
      const pw = isMsb ? 0.48 : 0.36;
      const ph = isMsb ? 0.66 : 0.44;
      const pd = isMsb ? 0.12 : 0.10;
      const body = new THREE.BoxGeometry(pw, ph, pd);
      body.rotateY(yaw);
      body.translate(p.x, p.y, p.z);
      panelBodyGeos.push(body);
      const door = new THREE.BoxGeometry(pw * 0.88, ph * 0.86, 0.016);
      door.translate(0, 0, pd * 0.5 + 0.004);
      door.rotateY(yaw);
      door.translate(p.x, p.y, p.z);
      panelTrimGeos.push(door);
    });
    const mPanelBody = this._mergeNormalizedGeos(panelBodyGeos);
    if (mPanelBody) {
      addMepObj(
        'electric',
        new THREE.Mesh(mPanelBody, makeMepMat(0xcbd5e1, { metalness: 0.45, roughness: 0.35, emissiveIntensity: 0.08 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mPanelTrim = this._mergeNormalizedGeos(panelTrimGeos);
    if (mPanelTrim) {
      addMepObj(
        'electric',
        new THREE.Mesh(mPanelTrim, makeMepMat(0x334155, { metalness: 0.35, roughness: 0.4, emissiveIntensity: 0.08 })),
        { concealed: false, zone: 'exposed' }
      );
    }

    const backboxGeos = [];
    const faceplateGeos = [];
    const rockerAccentGeos = [];
    elecDevices
      .filter((d) => /POWER|OUTLET|SWITCH|WATER_HEATER_WC/i.test(d.kind || ''))
      .forEach((d) => {
        const p = toWorldPt(d.posM);
        const yaw = this._wallNormalYaw(d.wallNormal);
        const isWide = /OUTLET_16A|COUNTER|STEAMER/i.test(d.kind || '');
        const fw = isWide ? 0.118 : 0.086;
        const fh = /STEAMER/i.test(d.kind || '') ? 0.16 : 0.086;
        // Concealed recessed PVC backbox embedded inside wall plaster chase
        const bb = new THREE.BoxGeometry(fw * 0.84, fh * 0.84, 0.042);
        bb.translate(0, 0, -0.022);
        bb.rotateY(yaw);
        bb.translate(p.x, p.y, p.z);
        backboxGeos.push(bb);
        // Slim 10mm architectural flush wall plate on finished wall surface
        const plate = new THREE.BoxGeometry(fw, fh, 0.011);
        plate.rotateY(yaw);
        plate.translate(p.x, p.y, p.z);
        faceplateGeos.push(plate);
        const accent = new THREE.BoxGeometry(fw * 0.56, fh * 0.46, 0.006);
        accent.translate(0, 0, 0.006);
        accent.rotateY(yaw);
        accent.translate(p.x, p.y, p.z);
        rockerAccentGeos.push(accent);
      });
    const mBackboxes = this._mergeNormalizedGeos(backboxGeos);
    if (mBackboxes) {
      addMepObj('electric', new THREE.Mesh(mBackboxes, makeMepMat(0xc2410c, { emissiveIntensity: 0.12 })), {
        concealed: true,
        zone: 'inWallFloor',
      });
    }
    const mFaceplates = this._mergeNormalizedGeos(faceplateGeos);
    if (mFaceplates) {
      addMepObj(
        'electric',
        new THREE.Mesh(mFaceplates, makeMepMat(0xf8fafc, { roughness: 0.28, metalness: 0.05, emissiveIntensity: 0.10 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mAccents = this._mergeNormalizedGeos(rockerAccentGeos);
    if (mAccents) {
      addMepObj(
        'electric',
        new THREE.Mesh(mAccents, makeMepMat(0xd97706, { roughness: 0.35, metalness: 0.2, emissiveIntensity: 0.18 })),
        { concealed: false, zone: 'exposed' }
      );
    }

    // 2. Chiếu sáng âm trần & Tuyến ống PVC Ø20 đi âm trần/âm tường xuống công tắc (lighting)
    ensureMepGroup('lighting');
    addPartitionedRuns(
      'lighting',
      elecRuns.filter((r) => r.circuitType === 'LIGHT'),
      0xeab308,
      0.010,
      0.020,
      { emissiveIntensity: 0.16 }
    );
    const lightTrimGeos = [];
    const lightLensGeos = [];
    elecDevices
      .filter((d) => /LED|DOWNLIGHT|LIGHT|PENDANT/i.test(d.kind || ''))
      .forEach((d) => {
        const p = toWorldPt(d.posM);
        const trim = new THREE.CylinderGeometry(0.075, 0.075, 0.022, 14);
        trim.translate(p.x, p.y, p.z);
        lightTrimGeos.push(trim);
        const lens = new THREE.CylinderGeometry(0.055, 0.055, 0.008, 12);
        lens.translate(p.x, p.y - 0.01, p.z);
        lightLensGeos.push(lens);
      });
    const mLightTrims = this._mergeNormalizedGeos(lightTrimGeos);
    if (mLightTrims) {
      addMepObj(
        'lighting',
        new THREE.Mesh(mLightTrims, makeMepMat(0xe2e8f0, { roughness: 0.32, metalness: 0.25, emissiveIntensity: 0.06 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mLightLens = this._mergeNormalizedGeos(lightLensGeos);
    if (mLightLens) {
      addMepObj(
        'lighting',
        new THREE.Mesh(mLightLens, makeMepMat(0xfef3c7, { emissiveIntensity: 0.65, roughness: 0.15 })),
        { concealed: false, zone: 'exposed' }
      );
    }

    // 3. Cấp nước PPR PN16/PN20 đúng tỷ lệ thật + Bể nước ngầm mặt cắt + Bồn Inox mái + NLMT (waterSupply)
    ensureMepGroup('waterSupply');
    addPartitionedRuns(
      'waterSupply',
      mepRuns.filter((r) => /CW|WATER|BOOST|PUMP/i.test(r.system || '')),
      0x0284c7,
      0.012,
      0.025
    );
    addPartitionedRuns(
      'waterSupply',
      mepRuns.filter((r) => /\bHW/i.test(r.system || '')),
      0xdc2626,
      0.011,
      0.022
    );

    const ugShellGeos = [];
    const ugWaterGeos = [];
    const ugHatchGeos = [];
    const roofTankMetalGeos = [];
    const roofCradleGeos = [];
    const pumpGeos = [];
    const solarDrumGeos = [];
    const solarTubeGeos = [];
    const wcHeaterGeos = [];

    mepEquip.forEach((eq) => {
      const k = String(eq.kind || '').toUpperCase();
      const p = toWorldPt(eq.posM);
      const sz = eq.sizeM || [0.6, 0.6, 0.6];
      const bx = Math.max(0.24, (sz[0] || 0.6) * sxRatio);
      const by = Math.max(0.24, sz[2] || 0.6);
      const bz = Math.max(0.24, (sz[1] || 0.6) * szRatio);
      if (k === 'UNDERGROUND_TANK') {
        const wt = 0.10;
        const base = new THREE.BoxGeometry(bx, wt, bz);
        base.translate(p.x, p.y - by * 0.5 + wt * 0.5, p.z);
        ugShellGeos.push(base);
        const backW = new THREE.BoxGeometry(bx, by, wt);
        backW.translate(p.x, p.y, p.z - bz * 0.5 + wt * 0.5);
        ugShellGeos.push(backW);
        const leftW = new THREE.BoxGeometry(wt, by, bz);
        leftW.translate(p.x - bx * 0.5 + wt * 0.5, p.y, p.z);
        ugShellGeos.push(leftW);
        const rightW = new THREE.BoxGeometry(wt, by, bz);
        rightW.translate(p.x + bx * 0.5 - wt * 0.5, p.y, p.z);
        ugShellGeos.push(rightW);
        const lid = new THREE.BoxGeometry(bx, wt * 0.8, bz);
        lid.translate(p.x, p.y + by * 0.5 - wt * 0.4, p.z);
        ugShellGeos.push(lid);
        // Internal clean water volume visible inside cutaway cistern
        const water = new THREE.BoxGeometry(bx - wt * 2.1, by * 0.66, bz - wt * 1.4);
        water.translate(p.x, p.y - by * 0.5 + wt + by * 0.33, p.z + wt * 0.25);
        ugWaterGeos.push(water);
        // Inspection hatch collar rising to ground datum
        const hatchH = Math.max(0.08, -0.02 - (p.y + by * 0.5));
        const hatch = new THREE.BoxGeometry(0.52, hatchH, 0.52);
        hatch.translate(p.x - bx * 0.22, p.y + by * 0.5 + hatchH * 0.5, p.z);
        ugHatchGeos.push(hatch);
      } else if (k === 'ROOF_TANK') {
        const rad = Math.min(by, bz) * 0.44;
        const tankLen = Math.max(1.05, bx * 0.96);
        const cyl = new THREE.CylinderGeometry(rad, rad, tankLen, 20);
        cyl.rotateZ(Math.PI / 2);
        cyl.translate(p.x, p.y + 0.08, p.z);
        roofTankMetalGeos.push(cyl);
        const stand = new THREE.BoxGeometry(tankLen * 0.82, 0.18, rad * 1.55);
        stand.translate(p.x, p.y - rad + 0.02, p.z);
        roofCradleGeos.push(stand);
      } else if (k === 'TRANSFER_PUMP' || k === 'BOOSTER_PUMP') {
        const motor = new THREE.CylinderGeometry(0.095, 0.095, 0.24, 12);
        motor.rotateZ(Math.PI / 2);
        motor.translate(p.x, p.y, p.z);
        pumpGeos.push(motor);
        const base = new THREE.BoxGeometry(0.28, 0.04, 0.18);
        base.translate(p.x, p.y - 0.10, p.z);
        pumpGeos.push(base);
      } else if (k === 'SOLAR_HEATER') {
        const drumLen = Math.max(1.0, bx * 0.88);
        const drum = new THREE.CylinderGeometry(0.19, 0.19, drumLen, 16);
        drum.rotateZ(Math.PI / 2);
        drum.translate(p.x, p.y + by * 0.26, p.z - bz * 0.24);
        solarDrumGeos.push(drum);
        const nTubes = 10;
        for (let ti = 0; ti < nTubes; ti += 1) {
          const tx = p.x - drumLen * 0.42 + (drumLen * 0.84) * (ti / (nTubes - 1));
          const tube = this._makeSegmentCylinderGeo(
            new THREE.Vector3(tx, p.y + by * 0.20, p.z - bz * 0.16),
            new THREE.Vector3(tx, p.y - by * 0.26, p.z + bz * 0.36),
            0.026,
            8
          );
          if (tube) solarTubeGeos.push(tube);
        }
      } else if (k === 'WATER_HEATER_WC') {
        const g = new THREE.BoxGeometry(Math.min(0.46, bx), Math.min(0.32, by), Math.min(0.30, bz));
        g.translate(p.x, p.y, p.z);
        wcHeaterGeos.push(g);
      }
    });

    const mUgShell = this._mergeNormalizedGeos(ugShellGeos);
    if (mUgShell) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mUgShell, makeMepMat(0x64748b, { roughness: 0.88, metalness: 0.04, transparent: true, opacity: 0.78, emissiveIntensity: 0.04 })),
        { concealed: true, zone: 'underground' }
      );
    }
    const mUgWater = this._mergeNormalizedGeos(ugWaterGeos);
    if (mUgWater) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mUgWater, makeMepMat(0x0ea5e9, { roughness: 0.12, metalness: 0.05, transparent: true, opacity: 0.52, depthWrite: false, emissiveIntensity: 0.15 })),
        { concealed: true, zone: 'underground' }
      );
    }
    const mUgHatch = this._mergeNormalizedGeos(ugHatchGeos);
    if (mUgHatch) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mUgHatch, makeMepMat(0x334155, { roughness: 0.65, metalness: 0.35, emissiveIntensity: 0.05 })),
        { concealed: true, zone: 'underground' }
      );
    }
    const mergedRoofTank = this._mergeNormalizedGeos([...roofTankMetalGeos, ...solarDrumGeos]);
    if (mergedRoofTank) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedRoofTank, makeMepMat(0xdbe4ee, { metalness: 0.84, roughness: 0.20, emissiveIntensity: 0.05 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedRoofCradle = this._mergeNormalizedGeos(roofCradleGeos);
    if (mergedRoofCradle) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedRoofCradle, makeMepMat(0x475569, { metalness: 0.7, roughness: 0.35, emissiveIntensity: 0.04 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedSolarTubes = this._mergeNormalizedGeos(solarTubeGeos);
    if (mergedSolarTubes) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedSolarTubes, makeMepMat(0x1e293b, { metalness: 0.55, roughness: 0.16, emissiveIntensity: 0.08 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedPumps = this._mergeNormalizedGeos(pumpGeos);
    if (mergedPumps) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedPumps, makeMepMat(0x0f766e, { metalness: 0.45, roughness: 0.35, emissiveIntensity: 0.12 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedWcHeater = this._mergeNormalizedGeos(wcHeaterGeos);
    if (mergedWcHeater) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedWcHeater, makeMepMat(0xf8fafc, { roughness: 0.26, metalness: 0.08, emissiveIntensity: 0.06 })),
        { concealed: false, zone: 'exposed' }
      );
    }

    // 3b. Exposed 3D Sanitary Fixtures (Bồn cầu, Lavabo, Vòi sen, Bồn tắm, Chậu bếp)
    const ceramicGeos = [];
    const chromeGeos = [];
    const cabinetGeos = [];
    const glassShowerGeos = [];
    const wetList = cm.wetFixtures || [];
    wetList.forEach((wf) => {
      const p = toWorldPt(wf.posM);
      const yaw = -((Number(wf.rotDeg) || 0) * Math.PI) / 180;
      const addPart = (list, geo, lx, ly, lz) => {
        geo.translate(lx, ly, lz);
        if (Math.abs(yaw) > 0.001) geo.rotateY(yaw);
        geo.translate(p.x, p.y, p.z);
        list.push(geo);
      };
      if (wf.kind === 'TOILET') {
        addPart(ceramicGeos, new THREE.CylinderGeometry(0.15, 0.12, 0.38, 12), 0, 0.19, 0.08);
        addPart(ceramicGeos, new THREE.CylinderGeometry(0.19, 0.16, 0.14, 14), 0, 0.41, 0.08);
        addPart(ceramicGeos, new THREE.BoxGeometry(0.36, 0.42, 0.18), 0, 0.58, -0.18);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.03, 0.03, 0.025, 10), 0, 0.80, -0.18);
      } else if (wf.kind === 'BASIN') {
        addPart(cabinetGeos, new THREE.BoxGeometry(0.58, 0.46, 0.42), 0, 0.54, 0);
        addPart(ceramicGeos, new THREE.BoxGeometry(0.60, 0.12, 0.44), 0, 0.82, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.018, 0.018, 0.20, 8), 0, 0.95, -0.14);
        addPart(chromeGeos, new THREE.BoxGeometry(0.035, 0.025, 0.13), 0, 1.04, -0.08);
      } else if (wf.kind === 'SHOWER') {
        const sw = Math.min(0.88, Math.max(0.72, (wf.sizeM?.[0] || 0.85) * sxRatio));
        const sd = Math.min(0.88, Math.max(0.72, (wf.sizeM?.[1] || 0.85) * szRatio));
        addPart(ceramicGeos, new THREE.BoxGeometry(sw, 0.06, sd), 0, 0.03, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.016, 0.016, 1.05, 8), 0, 1.56, -sd * 0.34);
        addPart(chromeGeos, new THREE.BoxGeometry(0.22, 0.048, 0.06), 0, 1.05, -sd * 0.34);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.13, 0.13, 0.022, 14), 0, 2.08, -sd * 0.08);
        addPart(chromeGeos, new THREE.BoxGeometry(0.024, 0.024, 0.28), 0, 2.09, -sd * 0.20);
        addPart(glassShowerGeos, new THREE.BoxGeometry(0.02, 1.95, sd * 0.92), sw * 0.48, 1.02, 0);
      } else if (wf.kind === 'BATHTUB') {
        addPart(ceramicGeos, new THREE.BoxGeometry(1.55, 0.56, 0.72), 0, 0.28, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.022, 0.022, 0.24, 8), 0, 0.68, -0.28);
      } else if (wf.kind === 'KITCHEN') {
        const kw = Math.min(2.2, Math.max(1.2, (wf.sizeM?.[0] || 1.8) * sxRatio));
        addPart(cabinetGeos, new THREE.BoxGeometry(kw, 0.82, 0.56), 0, 0.41, 0);
        addPart(ceramicGeos, new THREE.BoxGeometry(kw + 0.04, 0.045, 0.60), 0, 0.84, 0);
        addPart(chromeGeos, new THREE.BoxGeometry(0.74, 0.05, 0.42), 0, 0.85, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.018, 0.018, 0.30, 8), 0, 1.01, -0.20);
      }
    });
    const mergedCeramic = this._mergeNormalizedGeos(ceramicGeos);
    if (mergedCeramic) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedCeramic,
          new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.16, metalness: 0.04 })
        ),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedChrome = this._mergeNormalizedGeos(chromeGeos);
    if (mergedChrome) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedChrome,
          new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.18, metalness: 0.86 })
        ),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedCab = this._mergeNormalizedGeos(cabinetGeos);
    if (mergedCab) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedCab,
          new THREE.MeshStandardMaterial({ color: 0xc8b7a6, roughness: 0.58, metalness: 0.05 })
        ),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedShowerGlass = this._mergeNormalizedGeos(glassShowerGeos);
    if (mergedShowerGlass) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedShowerGlass,
          new THREE.MeshStandardMaterial({
            color: 0xdbeafe,
            transparent: true,
            opacity: 0.30,
            depthWrite: false,
            roughness: 0.08,
          })
        ),
        { concealed: false, zone: 'exposed' }
      );
    }

    // 3c. True-Scale Pipe Fittings, Angle Valves, Masonry Technical Shafts & Slab Penetration Sleeves
    const cwFitGeos = [];
    const hwFitGeos = [];
    const valveChromeGeos = [];
    const drainFitGeos = [];
    (cm.mepFittings || []).forEach((ft) => {
      const p = toWorldPt(ft.posM);
      const kindU = String(ft.kind || '').toUpperCase();
      const sys = String(ft.system || '').toUpperCase();
      if (kindU.includes('ANGLE_VALVE')) {
        const vg = new THREE.CylinderGeometry(0.018, 0.018, 0.042, 8);
        vg.rotateX(Math.PI / 2);
        vg.translate(p.x, p.y, p.z);
        valveChromeGeos.push(vg);
        return;
      }
      const isDrain = /SOIL|GREY|VENT|DRAIN|SEWER/.test(sys);
      const rad = isDrain ? 0.042 : kindU.includes('VALVE') ? 0.024 : 0.018;
      const g = new THREE.SphereGeometry(rad, 8, 6);
      g.translate(p.x, p.y, p.z);
      if (sys.startsWith('HW')) hwFitGeos.push(g);
      else if (isDrain) drainFitGeos.push(g);
      else cwFitGeos.push(g);
    });
    const mCwFit = this._mergeNormalizedGeos(cwFitGeos);
    if (mCwFit) addMepObj('waterSupply', new THREE.Mesh(mCwFit, makeMepMat(0x0369a1)), { concealed: true, zone: 'inWallFloor' });
    const mHwFit = this._mergeNormalizedGeos(hwFitGeos);
    if (mHwFit) addMepObj('waterSupply', new THREE.Mesh(mHwFit, makeMepMat(0xb91c1c)), { concealed: true, zone: 'inWallFloor' });
    const mValves = this._mergeNormalizedGeos(valveChromeGeos);
    if (mValves) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mValves, new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.85, roughness: 0.2 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mDrFit = this._mergeNormalizedGeos(drainFitGeos);
    if (mDrFit) addMepObj('waterDrain', new THREE.Mesh(mDrFit, makeMepMat(0x9a3412)), { concealed: true, zone: 'ceilingShaft' });

    // Masonry Technical Shaft Housing (Hộp kỹ thuật xây gạch bao quanh các trục ống đứng)
    const wetShaftGeos = [];
    shafts
      .filter((sh) => !/EXHAUST|HVAC/i.test(sh.id || ''))
      .forEach((sh) => {
        const [rx, ry, rw, rd] = sh.rectM || [0.2, 7.55, 0.5, 0.32];
        const h = totalH + 0.45;
        const p = toWorld(rx + rw / 2, ry + rd / 2, h / 2 - 0.15);
        const box = new THREE.BoxGeometry(Math.max(0.32, rw * sxRatio), h, Math.max(0.26, rd * szRatio));
        box.translate(p.x, p.y, p.z);
        wetShaftGeos.push(box);
      });
    const mergedWetShaft = this._mergeNormalizedGeos(wetShaftGeos);
    if (mergedWetShaft) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedWetShaft,
          new THREE.MeshStandardMaterial({
            color: 0x94a3b8,
            roughness: 0.85,
            transparent: true,
            opacity: 0.16,
            depthWrite: false,
          })
        ),
        { concealed: true, zone: 'ceilingShaft' }
      );
      const shaftEdges = new THREE.LineSegments(
        new THREE.EdgesGeometry(mergedWetShaft),
        new THREE.LineBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.42 })
      );
      addMepObj('waterSupply', shaftEdges, { concealed: true, zone: 'ceilingShaft' });
    }

    // Galvanized Steel Slab Sleeves (Ống lồng xuyên sàn BTCT chống thấm & chặn lửa)
    const sleeveGeos = [];
    sleeves.forEach((slv) => {
      const posMm = slv.pos_mm || slv.posMm;
      if (!Array.isArray(posMm) || posMm.length < 3 || slv.kind === 'SHAFT_OPENING') return;
      const p = toWorld(posMm[0] / 1000, posMm[1] / 1000, posMm[2] / 1000 - 0.07);
      const rSlv = Math.max(0.045, (Number(slv.sleeve_dn_mm || slv.sleeveDnMm || 130) / 1000) * 0.5);
      const cyl = new THREE.CylinderGeometry(rSlv, rSlv, 0.16, 12);
      cyl.translate(p.x, p.y, p.z);
      sleeveGeos.push(cyl);
    });
    const mSleeves = this._mergeNormalizedGeos(sleeveGeos);
    if (mSleeves) {
      addMepObj(
        'waterDrain',
        new THREE.Mesh(mSleeves, makeMepMat(0x94a3b8, { metalness: 0.72, roughness: 0.28, emissiveIntensity: 0.06 })),
        { concealed: true, zone: 'ceilingShaft' }
      );
    }

    // 4. Thoát nước uPVC dốc 2% + Bể tự hoại 3 ngăn mặt cắt (50% Chứa / 25% Lắng / 25% Lọc) + Hố ga (waterDrain)
    ensureMepGroup('waterDrain');
    addPartitionedRuns(
      'waterDrain',
      mepRuns.filter((r) => /SOIL/i.test(r.system || '')),
      0xc2410c,
      0.036,
      0.110
    );
    addPartitionedRuns(
      'waterDrain',
      mepRuns.filter((r) => /GREY|DRAIN|GREASE|SEWER|RAIN/i.test(r.system || '') && !/SOIL/i.test(r.system || '')),
      0x0f766e,
      0.026,
      0.090
    );
    addPartitionedRuns(
      'waterDrain',
      mepRuns.filter((r) => /VENT/i.test(r.system || '')),
      0x4d7c0f,
      0.020,
      0.060
    );

    const septicOuterGeos = [];
    const septicBaffleGeos = [];
    const manholeLidGeos = [];
    mepEquip
      .filter((eq) => eq.kind === 'SEPTIC_TANK' || eq.kind === 'MANHOLE')
      .forEach((eq) => {
        const p = toWorldPt(eq.posM);
        const sz = eq.sizeM || [1.8, 1.1, 1.3];
        const sx = Math.max(0.55, (sz[0] || 1.2) * sxRatio);
        const sy = Math.max(0.55, sz[2] || 1.0);
        const szd = Math.max(0.55, (sz[1] || 1.1) * szRatio);
        if (eq.kind === 'SEPTIC_TANK') {
          const wt = 0.09;
          // Cutaway concrete septic chamber (open front face so 3 internal chambers & baffles are clearly visible!)
          const floorB = new THREE.BoxGeometry(sx, wt, szd);
          floorB.translate(p.x, p.y - sy * 0.5 + wt * 0.5, p.z);
          septicOuterGeos.push(floorB);
          const backB = new THREE.BoxGeometry(sx, sy, wt);
          backB.translate(p.x, p.y, p.z - szd * 0.5 + wt * 0.5);
          septicOuterGeos.push(backB);
          const leftB = new THREE.BoxGeometry(wt, sy, szd);
          leftB.translate(p.x - sx * 0.5 + wt * 0.5, p.y, p.z);
          septicOuterGeos.push(leftB);
          const rightB = new THREE.BoxGeometry(wt, sy, szd);
          rightB.translate(p.x + sx * 0.5 - wt * 0.5, p.y, p.z);
          septicOuterGeos.push(rightB);
          const topLid = new THREE.BoxGeometry(sx, wt * 0.85, szd);
          topLid.translate(p.x, p.y + sy * 0.5 - wt * 0.42, p.z);
          septicOuterGeos.push(topLid);
          // 2 Internal baffle walls dividing 50% Settling (Chứa) / 25% Clarification (Lắng) / 25% Filter (Lọc)
          const b1 = new THREE.BoxGeometry(wt * 0.9, sy * 0.82, szd - wt * 1.6);
          b1.translate(p.x, p.y - sy * 0.04, p.z);
          septicBaffleGeos.push(b1);
          const b2 = new THREE.BoxGeometry(wt * 0.9, sy * 0.78, szd - wt * 1.6);
          b2.translate(p.x + sx * 0.25, p.y - sy * 0.06, p.z);
          septicBaffleGeos.push(b2);
          // 2 Desludging manhole covers
          [-sx * 0.24, sx * 0.36].forEach((ox) => {
            const lid = new THREE.CylinderGeometry(0.18, 0.18, 0.06, 12);
            lid.translate(p.x + ox, p.y + sy * 0.5 + 0.03, p.z);
            manholeLidGeos.push(lid);
          });
        } else {
          const mhBox = new THREE.BoxGeometry(sx, sy, szd);
          mhBox.translate(p.x, p.y, p.z);
          septicOuterGeos.push(mhBox);
          const grate = new THREE.BoxGeometry(sx * 0.84, 0.05, szd * 0.84);
          grate.translate(p.x, Math.max(p.y + sy * 0.5 + 0.02, -0.03), p.z);
          manholeLidGeos.push(grate);
        }
      });
    const mSepticOuter = this._mergeNormalizedGeos(septicOuterGeos);
    if (mSepticOuter) {
      addMepObj(
        'waterDrain',
        new THREE.Mesh(mSepticOuter, makeMepMat(0x78716c, { roughness: 0.9, metalness: 0.03, transparent: true, opacity: 0.76, emissiveIntensity: 0.05 })),
        { concealed: true, zone: 'underground' }
      );
    }
    const mSepticBaffles = this._mergeNormalizedGeos(septicBaffleGeos);
    if (mSepticBaffles) {
      addMepObj(
        'waterDrain',
        new THREE.Mesh(mSepticBaffles, makeMepMat(0xa8a29e, { roughness: 0.85, metalness: 0.04, emissiveIntensity: 0.08 })),
        { concealed: true, zone: 'underground' }
      );
    }
    const mManholeLids = this._mergeNormalizedGeos(manholeLidGeos);
    if (mManholeLids) {
      addMepObj(
        'waterDrain',
        new THREE.Mesh(mManholeLids, makeMepMat(0x334155, { roughness: 0.55, metalness: 0.48, emissiveIntensity: 0.05 })),
        { concealed: true, zone: 'underground' }
      );
    }

    // 5. Điều hòa treo tường đúng hướng tường & Ống đồng/ống gió âm trần (hvac)
    ensureMepGroup('hvac');
    const isHvacRun = (r) => /HVAC|EXHAUST/i.test(`${r.system || ''} ${r.subsystemId || ''}`);
    addPartitionedRuns('hvac', subRuns.filter(isHvacRun), 0x0d9488, 0.028, 0.080);
    const exShaftGeos = [];
    shafts
      .filter((sh) => /EXHAUST|HVAC/i.test(sh.id || ''))
      .forEach((sh) => {
        const [rx, ry, rw, rd] = sh.rectM || [0.2, 15.85, 0.45, 0.45];
        const h = totalH + 0.6;
        const p = toWorld(rx + rw / 2, ry + rd / 2, h / 2 - 0.15);
        const box = new THREE.BoxGeometry(rw * sxRatio, h, rd * szRatio);
        box.translate(p.x, p.y, p.z);
        exShaftGeos.push(box);
      });
    const mergedExShaft = this._mergeNormalizedGeos(exShaftGeos);
    if (mergedExShaft) {
      addMepObj(
        'hvac',
        new THREE.Mesh(
          mergedExShaft,
          makeMepMat(0x14b8a6, { transparent: true, opacity: 0.18, depthWrite: false, emissiveIntensity: 0.08 })
        ),
        { concealed: true, zone: 'ceilingShaft' }
      );
    }
    const hvacBodyGeos = [];
    const hvacVaneGeos = [];
    elecDevices
      .filter((d) => /AC_|EXHAUST/i.test(d.kind || ''))
      .forEach((d) => {
        const p = toWorldPt(d.posM);
        if (/EXHAUST/i.test(d.kind || '')) {
          const grille = new THREE.BoxGeometry(0.24, 0.03, 0.24);
          grille.translate(p.x, p.y, p.z);
          hvacBodyGeos.push(grille);
        } else if (d.unitType === 'cassette') {
          const cas = new THREE.BoxGeometry(0.62, 0.06, 0.62);
          cas.translate(p.x, p.y, p.z);
          hvacBodyGeos.push(cas);
        } else {
          const yaw = this._wallNormalYaw(d.wallNormal);
          const body = new THREE.BoxGeometry(0.86, 0.27, 0.21);
          body.rotateY(yaw);
          body.translate(p.x, p.y, p.z);
          hvacBodyGeos.push(body);
          const vane = new THREE.BoxGeometry(0.76, 0.035, 0.02);
          vane.translate(0, -0.09, 0.105);
          vane.rotateY(yaw);
          vane.translate(p.x, p.y, p.z);
          hvacVaneGeos.push(vane);
        }
      });
    const mergedHvacBody = this._mergeNormalizedGeos(hvacBodyGeos);
    if (mergedHvacBody) {
      addMepObj(
        'hvac',
        new THREE.Mesh(mergedHvacBody, makeMepMat(0xf1f5f9, { roughness: 0.25, metalness: 0.06, emissiveIntensity: 0.06 })),
        { concealed: false, zone: 'exposed' }
      );
    }
    const mergedHvacVane = this._mergeNormalizedGeos(hvacVaneGeos);
    if (mergedHvacVane) {
      addMepObj(
        'hvac',
        new THREE.Mesh(mergedHvacVane, makeMepMat(0x0f766e, { roughness: 0.35, metalness: 0.2, emissiveIntensity: 0.14 })),
        { concealed: false, zone: 'exposed' }
      );
    }

    // 6. Báo cháy & Điện nhẹ ELV âm tường/ốp trần (other)
    ensureMepGroup('other');
    addPartitionedRuns('other', subRuns.filter((r) => !isHvacRun(r)), 0xe11d48, 0.010, 0.020);
    const elvGeos = [];
    elvDevices.forEach((edv) => {
      const p = toWorldPt(edv.posM);
      const isRack = edv.kind === 'RACK_SWITCH';
      const isAp = edv.kind === 'WIFI_AP';
      const g = isAp
        ? new THREE.CylinderGeometry(0.085, 0.085, 0.028, 14)
        : new THREE.BoxGeometry(isRack ? 0.36 : 0.086, isRack ? 0.44 : 0.086, isRack ? 0.22 : 0.02);
      g.translate(p.x, p.y, p.z);
      elvGeos.push(g);
    });
    const mergedElv = this._mergeNormalizedGeos(elvGeos);
    if (mergedElv) {
      addMepObj(
        'other',
        new THREE.Mesh(mergedElv, makeMepMat(0x7c3aed, { roughness: 0.32, metalness: 0.18, emissiveIntensity: 0.16 })),
        { concealed: false, zone: 'exposed' }
      );
    }

    // 7. Extra Multi-Volume Branch Pipes/Conduits
    const wingColors = { waterSupply: 0x0284c7, waterDrain: 0x0f766e, lighting: 0xeab308 };
    const wingGeosBySys = { waterSupply: [], waterDrain: [], lighting: [] };
    (bp?.wingMep?.pipes || []).forEach((pipe) => {
      const pts = pipe.pts || [];
      const rad = Math.min(0.032, Number(pipe.radius) || 0.018);
      const sys = wingGeosBySys[pipe.system] ? pipe.system : 'waterSupply';
      for (let i = 0; i < pts.length - 1; i += 1) {
        const g = this._makeSegmentCylinderGeo(
          new THREE.Vector3(pts[i][0], pts[i][1], pts[i][2]),
          new THREE.Vector3(pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]),
          rad,
          8
        );
        if (g) wingGeosBySys[sys].push(g);
      }
    });
    Object.entries(wingGeosBySys).forEach(([sys, geos]) => {
      const merged = this._mergeNormalizedGeos(geos);
      if (merged) {
        ensureMepGroup(sys);
        addMepObj(sys, new THREE.Mesh(merged, makeMepMat(wingColors[sys])), {
          concealed: true,
          zone: 'inWallFloor',
        });
      }
    });
  }

  _buildStructuralFrame(houseW, houseL, floors, flH, foundationType) {
    this._rebuildSubterraneanDatum(houseW, houseL);

    const addStructPart = (key, mesh, withEdges = false) => {
      mesh.userData.partId = `struct:${key}`;
      mesh.userData.isConcealedStruct = true;
      if (!this.structuralGroups.has(key)) {
        const g = new THREE.Group();
        this.structuralGroups.set(key, g);
        this.structureRoot.add(g);
      }
      const grp = this.structuralGroups.get(key);
      grp.add(mesh);
      this._registerPartMesh(`struct:${key}`, mesh, false);
      if (withEdges && mesh.geometry) {
        const edges = new THREE.LineSegments(
          new THREE.EdgesGeometry(mesh.geometry, 24),
          new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.34 })
        );
        edges.position.copy(mesh.position);
        edges.rotation.copy(mesh.rotation);
        edges.userData.isConcealedStruct = true;
        grp.add(edges);
      }
    };

    const mongMat = new THREE.MeshStandardMaterial({ color: 0x7c8794, roughness: 0.86, metalness: 0.04 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0xb0bac6, roughness: 0.78, metalness: 0.05 });
    const beamMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.80, metalness: 0.05 });
    const slabMat = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.74,
      metalness: 0.03,
      transparent: true,
      opacity: 0.42,
      depthWrite: false,
    });
    const roofStructMat = new THREE.MeshStandardMaterial({
      color: 0xdbe3ec,
      roughness: 0.65,
      metalness: 0.08,
      transparent: true,
      opacity: 0.72,
    });

    const xs = [-houseW / 2 + 0.12, houseW / 2 - 0.12];
    const zs = [-houseL / 2 + 0.16, 0, houseL / 2 - 0.16];

    // Móng ngầm + Cổ cột móng + Đà kiềng BTCT dưới cốt ±0.000
    if (foundationType === 'coc') {
      xs.forEach((x) =>
        zs.forEach((z) => {
          const cap = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.46, 0.92), mongMat);
          cap.position.set(x, -0.56, z);
          addStructPart('mong', cap, true);
          const ped = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.36, 0.32), mongMat);
          ped.position.set(x, -0.16, z);
          addStructPart('mong', ped, true);
          [-0.24, 0.24].forEach((ox) => {
            const pile = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.13, 1.8, 10), mongMat);
            pile.position.set(x + ox, -1.68, z);
            addStructPart('mong', pile);
          });
        })
      );
    } else if (foundationType === 'don') {
      xs.forEach((x) =>
        zs.forEach((z) => {
          const pad = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.36, 1.15), mongMat);
          pad.position.set(x, -0.54, z);
          addStructPart('mong', pad, true);
          const ped = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.38, 0.32), mongMat);
          ped.position.set(x, -0.18, z);
          addStructPart('mong', ped, true);
        })
      );
    } else {
      xs.forEach((x) => {
        const strip = new THREE.Mesh(new THREE.BoxGeometry(0.72, 0.36, houseL + 0.2), mongMat);
        strip.position.set(x, -0.52, 0);
        addStructPart('mong', strip, true);
      });
    }
    // Đà kiềng giằng chân cột tại cốt -0.16m
    xs.forEach((x) => {
      const gbL = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.30, houseL - 0.16), mongMat);
      gbL.position.set(x, -0.16, 0);
      addStructPart('mong', gbL, true);
    });
    zs.forEach((z) => {
      const gbW = new THREE.Mesh(new THREE.BoxGeometry(houseW - 0.12, 0.30, 0.22), mongMat);
      gbW.position.set(0, -0.16, z);
      addStructPart('mong', gbW, true);
    });

    // Cột âm tường 200x300mm
    const totalH = floors * flH;
    xs.forEach((x) =>
      zs.forEach((z) => {
        const col = new THREE.Mesh(new THREE.BoxGeometry(0.22, totalH, 0.30), colMat);
        col.position.set(x, totalH / 2, z);
        addStructPart('cot', col, true);
      })
    );

    // Dầm & Sàn BTCT (chừa ô cầu thang thực tế)
    for (let f = 1; f <= floors; f++) {
      const slabTopY = f * flH;
      zs.forEach((z) => {
        const mainBeam = new THREE.Mesh(new THREE.BoxGeometry(houseW - 0.04, 0.34, 0.22), beamMat);
        mainBeam.position.set(0, slabTopY - 0.17, z);
        addStructPart('dam', mainBeam, true);
      });
      xs.forEach((x) => {
        const sideBeam = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.34, houseL - 0.06), beamMat);
        sideBeam.position.set(x, slabTopY - 0.17, 0);
        addStructPart('dam', sideBeam, true);
      });

      if (f === floors) {
        const roofSlab = new THREE.Mesh(new THREE.BoxGeometry(houseW - 0.06, 0.12, houseL - 0.06), roofStructMat);
        roofSlab.position.set(0, slabTopY - 0.06, 0);
        addStructPart('mai', roofSlab, true);
      } else {
        // Split floor slab around stairwell opening (x: 0..houseW/2-0.2, z: -1.4..0.8)
        const frontSlab = new THREE.Mesh(new THREE.BoxGeometry(houseW - 0.08, 0.12, houseL * 0.40), slabMat);
        frontSlab.position.set(0, slabTopY - 0.06, houseL * 0.28);
        addStructPart('san', frontSlab);
        const rearSlab = new THREE.Mesh(new THREE.BoxGeometry(houseW - 0.08, 0.12, houseL * 0.36), slabMat);
        rearSlab.position.set(0, slabTopY - 0.06, -houseL * 0.30);
        addStructPart('san', rearSlab);
        const hallSideSlab = new THREE.Mesh(new THREE.BoxGeometry(houseW * 0.46, 0.12, houseL * 0.24), slabMat);
        hallSideSlab.position.set(-houseW * 0.25, slabTopY - 0.06, -0.02);
        addStructPart('san', hallSideSlab);
      }
    }

    // Bản thang BTCT
    for (let f = 0; f < floors; f++) {
      const stairRun = new THREE.Mesh(new THREE.BoxGeometry(1.02, 0.14, houseL * 0.22), beamMat);
      stairRun.position.set(houseW * 0.22, f * flH + flH * 0.5, -0.02);
      stairRun.rotation.x = -0.56;
      addStructPart('san', stairRun, true);
    }
  }

  _buildMepConduits(houseW, houseL, floors, flH) {
    // Clean 100% rectilinear orthogonal concealed MEP fallback (ZERO curved spaghetti tubes!)
    const ensureGrp = (sysId) => {
      if (!this.mepGroups.has(sysId)) {
        const g = new THREE.Group();
        this.mepGroups.set(sysId, g);
        this.mepRoot.add(g);
      }
      return this.mepGroups.get(sysId);
    };
    const addObj = (sysId, mesh, concealed = true, zone = 'ceilingShaft') => {
      mesh.userData.partId = `mep:${sysId}`;
      mesh.userData.isConcealedMep = concealed;
      mesh.userData.concealedZone = zone;
      mesh.renderOrder = concealed ? 4 : 5;
      ensureGrp(sysId).add(mesh);
      this._registerPartMesh(`mep:${sysId}`, mesh, false);
    };
    const makeMat = (hex, extra = {}) =>
      new THREE.MeshStandardMaterial({
        color: hex,
        emissive: hex,
        emissiveIntensity: 0.12,
        roughness: 0.36,
        metalness: 0.14,
        ...extra,
      });
    const buildOrthoChain = (ptsList, radius) => {
      const geos = [];
      ptsList.forEach((chain) => {
        for (let i = 0; i < chain.length - 1; i += 1) {
          const g = this._makeSegmentCylinderGeo(chain[i], chain[i + 1], radius, 8);
          if (g) geos.push(g);
        }
      });
      return this._mergeNormalizedGeos(geos);
    };

    const totalH = floors * flH;
    const xWallL = -houseW * 0.5 + 0.14;
    const xWallR = houseW * 0.5 - 0.14;
    const zFront = houseL * 0.44;
    const zRear = -houseL * 0.44;
    const zShaft = -houseL * 0.12;

    // 1. Điện: Trục đứng kỹ thuật + Ống âm sàn cán nền (+0.02m) + Ngóc âm tường lên ổ cắm (+0.40m) + Tủ DB ốp tường
    const elecShaftChains = [
      [new THREE.Vector3(xWallR, 0.02, zShaft + 0.45), new THREE.Vector3(xWallR, totalH - 0.4, zShaft + 0.45)],
    ];
    const elecFloorWallChains = [];
    const plateGeos = [];
    for (let f = 0; f < floors; f += 1) {
      const yScreed = f * flH + 0.025;
      const ySock = f * flH + 0.40;
      elecFloorWallChains.push(
        [
          new THREE.Vector3(xWallR, yScreed, zShaft + 0.45),
          new THREE.Vector3(xWallR, yScreed, zFront * 0.75),
          new THREE.Vector3(xWallR, ySock, zFront * 0.75),
        ],
        [
          new THREE.Vector3(xWallR, yScreed, zShaft + 0.45),
          new THREE.Vector3(xWallL, yScreed, zShaft + 0.45),
          new THREE.Vector3(xWallL, yScreed, zRear * 0.72),
          new THREE.Vector3(xWallL, ySock, zRear * 0.72),
        ]
      );
      const db = new THREE.BoxGeometry(0.10, 0.42, 0.34);
      db.translate(xWallR - 0.04, f * flH + 1.55, zShaft + 0.45);
      plateGeos.push(db);
      const p1 = new THREE.BoxGeometry(0.012, 0.085, 0.118);
      p1.translate(xWallR - 0.01, ySock, zFront * 0.75);
      plateGeos.push(p1);
      const p2 = new THREE.BoxGeometry(0.012, 0.085, 0.118);
      p2.translate(xWallL + 0.01, ySock, zRear * 0.72);
      plateGeos.push(p2);
    }
    const gElecShaft = buildOrthoChain(elecShaftChains, 0.018);
    if (gElecShaft) addObj('electric', new THREE.Mesh(gElecShaft, makeMat(0xd97706)), true, 'ceilingShaft');
    const gElecScreed = buildOrthoChain(elecFloorWallChains, 0.013);
    if (gElecScreed) addObj('electric', new THREE.Mesh(gElecScreed, makeMat(0xea580c)), true, 'inWallFloor');
    const mPlates = this._mergeNormalizedGeos(plateGeos);
    if (mPlates) addObj('electric', new THREE.Mesh(mPlates, makeMat(0xf8fafc, { roughness: 0.3 })), false, 'exposed');

    // 2. Chiếu sáng: Ống PVC Ø20 đi âm trần thạch cao + Rãnh âm tường xuống công tắc +1.25m + Đèn LED âm trần
    const lightCeilChains = [];
    const lightWallChains = [];
    const ledGeos = [];
    for (let f = 0; f < floors; f += 1) {
      const yCeil = f * flH + flH - 0.38;
      const ySw = f * flH + 1.25;
      lightCeilChains.push([
        new THREE.Vector3(xWallR, yCeil, zShaft + 0.45),
        new THREE.Vector3(0, yCeil, zShaft + 0.45),
        new THREE.Vector3(0, yCeil, zFront * 0.65),
        new THREE.Vector3(0, yCeil, zRear * 0.65),
      ]);
      lightWallChains.push([
        new THREE.Vector3(0, yCeil, zFront * 0.65),
        new THREE.Vector3(xWallR, yCeil, zFront * 0.65),
        new THREE.Vector3(xWallR, ySw, zFront * 0.65),
      ]);
      [zFront * 0.65, 0, zRear * 0.65].forEach((zL) => {
        const dl = new THREE.CylinderGeometry(0.075, 0.075, 0.02, 12);
        dl.translate(0, yCeil - 0.02, zL);
        ledGeos.push(dl);
      });
    }
    const gLgtCeil = buildOrthoChain(lightCeilChains, 0.011);
    if (gLgtCeil) addObj('lighting', new THREE.Mesh(gLgtCeil, makeMat(0xeab308)), true, 'ceilingShaft');
    const gLgtWall = buildOrthoChain(lightWallChains, 0.011);
    if (gLgtWall) addObj('lighting', new THREE.Mesh(gLgtWall, makeMat(0xfacc15)), true, 'inWallFloor');
    const mLeds = this._mergeNormalizedGeos(ledGeos);
    if (mLeds) addObj('lighting', new THREE.Mesh(mLeds, makeMat(0xfef3c7, { emissiveIntensity: 0.6 })), false, 'exposed');

    // 3. Cấp nước PPR: Bể nước ngầm (-0.9m) -> Trục đứng hộp kỹ thuật -> Nhánh âm trần & rãnh âm tường + Bồn Inox mái
    const cwUgChains = [
      [new THREE.Vector3(-0.7, -0.45, zFront + 0.4), new THREE.Vector3(-0.7, -0.45, zFront * 0.72), new THREE.Vector3(xWallL + 0.08, -0.45, zShaft)],
    ];
    const cwShaftChains = [
      [new THREE.Vector3(xWallL + 0.08, -0.45, zShaft), new THREE.Vector3(xWallL + 0.08, totalH + 0.55, zShaft), new THREE.Vector3(-0.3, totalH + 0.55, zShaft)],
    ];
    const cwWallChains = [];
    for (let f = 0; f < floors; f += 1) {
      const yPlen = f * flH + flH - 0.46;
      cwWallChains.push([
        new THREE.Vector3(xWallL + 0.08, yPlen, zShaft),
        new THREE.Vector3(xWallL + 0.08, yPlen, zShaft - 1.15),
        new THREE.Vector3(xWallL + 0.08, f * flH + 0.55, zShaft - 1.15),
      ]);
    }
    const gCwUg = buildOrthoChain(cwUgChains, 0.018);
    if (gCwUg) addObj('waterSupply', new THREE.Mesh(gCwUg, makeMat(0x0284c7)), true, 'underground');
    const gCwSh = buildOrthoChain(cwShaftChains, 0.018);
    if (gCwSh) addObj('waterSupply', new THREE.Mesh(gCwSh, makeMat(0x0284c7)), true, 'ceilingShaft');
    const gCwWl = buildOrthoChain(cwWallChains, 0.013);
    if (gCwWl) addObj('waterSupply', new THREE.Mesh(gCwWl, makeMat(0x0284c7)), true, 'inWallFloor');

    const ugTank = new THREE.Mesh(
      new THREE.BoxGeometry(1.45, 1.05, 1.15),
      makeMat(0x0ea5e9, { transparent: true, opacity: 0.55, roughness: 0.25 })
    );
    ugTank.position.set(-0.7, -0.75, zFront * 0.72);
    addObj('waterSupply', ugTank, true, 'underground');

    const roofTank = new THREE.Mesh(
      new THREE.CylinderGeometry(0.46, 0.46, 1.38, 18),
      makeMat(0xdbe4ee, { metalness: 0.84, roughness: 0.2, emissiveIntensity: 0.05 })
    );
    roofTank.rotation.z = Math.PI / 2;
    roofTank.position.set(-0.2, totalH + 0.58, zShaft);
    addObj('waterSupply', roofTank, false, 'exposed');

    // 4. Thoát nước uPVC dốc 2% + Bể tự hoại 3 ngăn ngầm
    const drShaftChains = [
      [new THREE.Vector3(xWallL + 0.22, totalH + 0.45, zShaft - 0.16), new THREE.Vector3(xWallL + 0.22, -0.48, zShaft - 0.16)],
    ];
    const drUgChains = [
      [
        new THREE.Vector3(xWallL + 0.22, -0.48, zShaft - 0.16),
        new THREE.Vector3(0.75, -0.58, zShaft - 0.16),
        new THREE.Vector3(0.75, -0.68, zFront + 0.8),
      ],
    ];
    for (let f = 1; f < floors; f += 1) {
      const yUnderSlab = f * flH - 0.22;
      drShaftChains.push([
        new THREE.Vector3(xWallL + 0.55, f * flH, zShaft - 1.15),
        new THREE.Vector3(xWallL + 0.55, yUnderSlab, zShaft - 1.15),
        new THREE.Vector3(xWallL + 0.22, yUnderSlab - 0.03, zShaft - 0.16),
      ]);
    }
    const gDrSh = buildOrthoChain(drShaftChains, 0.048);
    if (gDrSh) addObj('waterDrain', new THREE.Mesh(gDrSh, makeMat(0xc2410c)), true, 'ceilingShaft');
    const gDrUg = buildOrthoChain(drUgChains, 0.055);
    if (gDrUg) addObj('waterDrain', new THREE.Mesh(gDrUg, makeMat(0xc2410c)), true, 'underground');

    const septic = new THREE.Mesh(
      new THREE.BoxGeometry(1.75, 1.15, 1.15),
      makeMat(0x78716c, { transparent: true, opacity: 0.72, roughness: 0.88 })
    );
    septic.position.set(0.75, -0.82, zShaft + 1.25);
    addObj('waterDrain', septic, true, 'underground');

    // 5. Điều hòa: Dàn lạnh treo sát tường + Ống đồng đi âm tường/trần
    const hvacChains = [];
    const acGeos = [];
    for (let f = 0; f < floors; f += 1) {
      const yAc = f * flH + flH - 0.48;
      hvacChains.push([
        new THREE.Vector3(xWallR - 0.02, yAc, zFront * 0.35),
        new THREE.Vector3(xWallR - 0.02, yAc, zRear),
        new THREE.Vector3(xWallR - 0.02, totalH + 0.25, zRear),
      ]);
      const ac = new THREE.BoxGeometry(0.21, 0.27, 0.84);
      ac.translate(xWallR - 0.11, yAc, zFront * 0.35);
      acGeos.push(ac);
    }
    const gHvac = buildOrthoChain(hvacChains, 0.020);
    if (gHvac) addObj('hvac', new THREE.Mesh(gHvac, makeMat(0x0d9488)), true, 'inWallFloor');
    const mAc = this._mergeNormalizedGeos(acGeos);
    if (mAc) addObj('hvac', new THREE.Mesh(mAc, makeMat(0xf1f5f9, { roughness: 0.25 })), false, 'exposed');

    // 6. Điện nhẹ ELV & Báo cháy
    const elvChains = [
      [new THREE.Vector3(xWallR, 0.9, zShaft + 0.62), new THREE.Vector3(xWallR, totalH - 0.35, zShaft + 0.62)],
    ];
    const gElv = buildOrthoChain(elvChains, 0.011);
    if (gElv) addObj('other', new THREE.Mesh(gElv, makeMat(0xe11d48)), true, 'ceilingShaft');
  }

  _buildDimensionGuides(houseW, houseL, totalH) {
    const dimMat = new THREE.LineBasicMaterial({ color: 0xf4d9ae, transparent: true, opacity: 0.9 });
    const addLine = (p1, p2) => {
      const g = new THREE.BufferGeometry().setFromPoints([p1, p2]);
      this.measureGroup.add(new THREE.Line(g, dimMat));
    };
    // Width line
    addLine(new THREE.Vector3(-houseW / 2, 0.18, houseL / 2 + 1.4), new THREE.Vector3(houseW / 2, 0.18, houseL / 2 + 1.4));
    // Length line
    addLine(new THREE.Vector3(houseW / 2 + 1.4, 0.18, -houseL / 2), new THREE.Vector3(houseW / 2 + 1.4, 0.18, houseL / 2));
    // Total Height line
    addLine(new THREE.Vector3(-houseW / 2 - 1.2, 0.16, houseL / 2), new THREE.Vector3(-houseW / 2 - 1.2, totalH + 0.4, houseL / 2));
  }

  _applyMaterials(state) {
    const previewPartMats = state.studio?.previewOverlay?.partMaterials || null;
    const partMaterials = previewPartMats
      ? { ...(state.studio?.partMaterials || {}), ...previewPartMats }
      : (state.studio?.partMaterials || {});
    const modifiedParts = state.studio?.modifiedParts || {};
    const boqTargets = this._getActiveBoqTargets(state);
    const coordStage = state.currentStage === 7 || state.currentStage === 8;
    const isXray =
      (coordStage && this.concealedViewMode === 'xray') ||
      (state.currentStage === 9 &&
        (boqTargets.needsStruct || boqTargets.needsMep || boqTargets.needsInteriorXray));
    const isClayTransition = this.buildAnimActive && this.buildProgress < 0.84;

    this.partMeshes.forEach((meshes, partId) => {
      if (partId.startsWith('struct:') || partId.startsWith('mep:')) return;
      const cfg = partMaterials[partId];
      const matDef = cfg ? findMaterialDef(cfg.materialId) : null;
      const userModifiedThis = Boolean(modifiedParts[partId] || previewPartMats?.[partId]);

      meshes.forEach((mesh) => {
        const mat = mesh.material;
        if (!mat) return;

        // Clipping plane & DoubleSide for clean interior Section Cut A-A
        mat.clippingPlanes = this.sectionCutEnabled ? [this.sectionClipPlane] : [];
        if (mat.isMeshStandardMaterial || mat.isMeshPhysicalMaterial) {
          mat.side = this.sectionCutEnabled ? THREE.DoubleSide : THREE.FrontSide;
        }

        if (isXray) {
          const isTargetBoqPart = state.currentStage === 9 && boqTargets.set.has(partId);
          if (!isTargetBoqPart) {
            mat.transparent = true;
            mat.opacity = state.currentStage === 7 ? 0.16 : state.currentStage === 9 ? 0.16 : 0.22;
            mat.depthWrite = false;
            if (mat.color) mat.color.set('#D6DFE7');
            mat.map = null;
            if ('roughness' in mat) mat.roughness = 0.55;
            if ('metalness' in mat) mat.metalness = 0.08;
            if ('emissiveIntensity' in mat) mat.emissiveIntensity = 0;
            mat.needsUpdate = true;
            return;
          }
          mat.transparent = false;
          mat.opacity = 1;
          mat.depthWrite = true;
        }

        if (isClayTransition) {
          mat.transparent = false;
          mat.opacity = 1;
          mat.depthWrite = true;
          mat.map = null;
          if (mat.color) mat.color.set('#E9E6E0');
          if ('roughness' in mat) mat.roughness = 0.86;
          if ('metalness' in mat) mat.metalness = 0.02;
          if ('emissiveIntensity' in mat) mat.emissiveIntensity = 0;
          mat.needsUpdate = true;
          return;
        }

        if (mesh.userData.preserveIntrinsicMaterial && (!userModifiedThis || mesh.userData.alwaysIntrinsic)) {
          const orig = mesh.userData._intrinsicMatProps;
          if (orig) {
            if (mat.color) mat.color.setHex(orig.color);
            if ('roughness' in mat) mat.roughness = orig.roughness;
            if ('metalness' in mat) mat.metalness = orig.metalness;
            mat.transparent = orig.transparent;
            mat.opacity = orig.opacity;
            mat.depthWrite = orig.depthWrite;
            mat.map = orig.map;
            if (mat.emissive) mat.emissive.setHex(orig.emissive);
            if ('emissiveIntensity' in mat) mat.emissiveIntensity = orig.emissiveIntensity;
            mat.needsUpdate = true;
          }
          return;
        }

        if (cfg && matDef && mat.isMeshStandardMaterial) {
          const railingIsGlass = (state.exterior?.railingType || 'glass') === 'glass';
          const isGlassPart =
            partId === 'windows' ||
            (partId === 'railing' && railingIsGlass) ||
            matDef.isGlass;
          const effectiveHex = cfg.colorHex || matDef.colorHex;
          const tex = getThreeTextureForMaterial(
            { ...matDef, colorHex: effectiveHex },
            cfg.textureScale || matDef.textureScale || 2,
            this.maxAnisotropy,
            THREE
          );
          mat.map = isGlassPart || matDef.isGlass ? null : tex;
          const baseGlassColor =
            partId === 'windows' && matDef.isGlass && (!cfg.colorHex || cfg.colorHex.toUpperCase() === (matDef.colorHex || '').toUpperCase())
              ? '#243544'
              : effectiveHex;
          // CanvasTexture already bakes `effectiveHex` in sRGB; multiplying by `effectiveHex` again double-darkens saturated hues
          mat.color.set(mat.map ? '#FFFFFF' : baseGlassColor);
          const rawMetalness = isGlassPart
            ? Math.max(0.32, cfg.metalness ?? matDef.metalness ?? 0.35)
            : (cfg.metalness ?? matDef.metalness ?? 0.06);
          const hasCustomTint = Boolean(
            cfg.colorHex && matDef.colorHex && cfg.colorHex.toUpperCase() !== matDef.colorHex.toUpperCase()
          );
          mat.roughness = isGlassPart ? Math.min(0.14, cfg.roughness ?? matDef.roughness ?? 0.1) : (cfg.roughness ?? matDef.roughness ?? 0.6);
          mat.metalness = !isGlassPart && userModifiedThis && hasCustomTint ? Math.min(rawMetalness, 0.35) : rawMetalness;
          mat.transparent = isGlassPart;
          mat.opacity = partId === 'railing' && railingIsGlass ? 0.38 : partId === 'windows' ? 0.44 : isGlassPart ? 0.56 : 1;
          mat.depthWrite = !isGlassPart;
          mat.needsUpdate = true;
        } else if (cfg && cfg.colorHex && mat.isMeshStandardMaterial) {
          mat.map = null;
          mat.color.set(cfg.colorHex);
          mat.roughness = cfg.roughness ?? 0.62;
          mat.metalness = Math.min(cfg.metalness ?? 0.08, 0.35);
          mat.needsUpdate = true;
        } else if (mesh.userData._baseMatProps) {
          const base = mesh.userData._baseMatProps;
          if (mat.color) mat.color.setHex(base.color);
          if ('roughness' in mat) mat.roughness = base.roughness;
          if ('metalness' in mat) mat.metalness = base.metalness;
          mat.transparent = base.transparent;
          mat.opacity = base.opacity;
          mat.depthWrite = base.depthWrite;
          mat.map = base.map;
          mat.needsUpdate = true;
        }
      });
    });

    // In 'cutaway' concealed mode, clip only the solid architectural shell so columns/beams/pipes inside walls remain intact & visible!
    const clipInternalSystems = this.sectionCutEnabled && !this.archShellClipOnly;
    this.structuralGroups.forEach((grp) => {
      grp.traverse((obj) => {
        if (obj.material) {
          obj.material.clippingPlanes = clipInternalSystems ? [this.sectionClipPlane] : [];
        }
      });
    });
    this.mepGroups.forEach((grp) => {
      grp.traverse((obj) => {
        if (obj.material) {
          obj.material.clippingPlanes = clipInternalSystems ? [this.sectionClipPlane] : [];
        }
      });
    });
    if (this.cadfabricGlbGroup) {
      const glbClipPlanes = this.sectionCutEnabled
        ? [this.sectionClipPlane, this.buildClipPlane]
        : [this.buildClipPlane];
      applyClippingPlaneToGroup(this.cadfabricGlbGroup, glbClipPlanes);
      const modified = state.studio?.modifiedParts || {};
      if (!isXray && Object.keys(modified).length > 0) {
        this.cfPartMeshes.forEach((meshes, partId) => {
          const cfg = modified[partId] ? partMaterials[partId] : null;
          if (!cfg) return;
          meshes.forEach((m) => {
            const rawMat = m.userData._cfOrigMaterial || m.material;
            const mats = Array.isArray(rawMat) ? rawMat : [rawMat];
            mats.forEach((mat) => {
              if (mat && mat.isMeshStandardMaterial && cfg.colorHex) {
                mat.color.set(cfg.colorHex);
                if (cfg.roughness !== undefined) mat.roughness = cfg.roughness;
                if (cfg.metalness !== undefined) mat.metalness = cfg.metalness;
                mat.needsUpdate = true;
              }
            });
          });
        });
      }
    }
  }

  _syncCadFabricClashes(state, isMep) {
    const cf = state.cadfabric;
    const clashes = isMep && !state.mep?.clashesResolved ? (state.mep?.clashes || cf?.bundle?.mepClashes || []) : [];
    const sig = clashes.map((c) => `${c.id || c.a_guid}:${(c.pointMm || c.point_mm || []).join(',')}`).join('|');
    if (sig !== this._clashSig) {
      this._clashSig = sig;
      this._clearGroup(this.clashMarkersGroup);
      const cm = cf?.bundle?.cadModel || {};
      const bp = !cf?.preferGlb ? (cm.blueprint3d || null) : null;
      const { toWorld } = this._makeCadToWorldMapper(cm, bp);
      clashes.forEach((c) => {
        const pt = c.pointMm || c.point_mm;
        if (!Array.isArray(pt) || pt.length < 3) return;
        const wpt = toWorld(pt[0] / 1000, pt[1] / 1000, pt[2] / 1000);
        const tx = wpt.x;
        const ty = wpt.y;
        const tz = wpt.z;
        const isHard = String(c.severity || 'hard').toLowerCase() === 'hard';
        const color = isHard ? 0xff4d4f : 0xf59e0b;
        const sphere = new THREE.Mesh(
          new THREE.SphereGeometry(isHard ? 0.22 : 0.16, 14, 14),
          new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.92, depthTest: false })
        );
        sphere.position.set(tx, ty, tz);
        sphere.renderOrder = 25;
        this.clashMarkersGroup.add(sphere);
      });
    }
    this.clashMarkersGroup.visible = isMep && clashes.length > 0;
  }

  _getActiveBoqTargets(state) {
    const isBoq = state.currentStage === 9;
    const boqId = isBoq ? state.studio?.highlightedBoqId : null;
    const set = new Set();
    if (!boqId) {
      return { active: false, set, needsStruct: false, needsMep: false, needsInteriorXray: false };
    }
    const cfBoqRow = state.cadfabric?.active
      ? (state.cadfabric?.bundle?.budget?.boqRows || []).find((r) => r.id === boqId)
      : null;
    const boqPartMap = {
      'boq-concrete': ['struct:mong', 'struct:cot', 'struct:dam', 'struct:san'],
      'boq-steel': ['struct:cot', 'struct:dam', 'struct:mong'],
      'boq-brick': ['walls'],
      'boq-tile': ['balcony', 'garden'],
      'boq-paint': ['walls', 'facade'],
      'boq-doors': ['mainDoor', 'windows'],
      'boq-mep': ['mep:electric', 'mep:lighting', 'mep:waterSupply', 'mep:waterDrain', 'mep:hvac', 'mep:other'],
      'boq-interior': ['interior'],
    };
    const rawMaps = cfBoqRow?.boqPartMapping
      ? (Array.isArray(cfBoqRow.boqPartMapping) ? cfBoqRow.boqPartMapping : [cfBoqRow.boqPartMapping])
      : (boqPartMap[boqId] || ['walls']);
    rawMaps.filter(Boolean).forEach((p) => set.add(String(p)));
    const needsStruct = Array.from(set).some((p) => p.startsWith('struct:'));
    const needsMep = Array.from(set).some((p) => p.startsWith('mep:'));
    const needsInteriorXray = set.has('interior') || set.has('stairs');
    return { active: true, set, needsStruct, needsMep, needsInteriorXray };
  }

  _applyStageVisibility(state) {
    if (this.awaitingSynthesis) {
      if (this.cadfabricGlbGroup) this.cadfabricGlbGroup.visible = false;
      this.rootGroup.visible = false;
      this.structureRoot.visible = false;
      this.mepRoot.visible = false;
      if (this.subterraneanContextGroup) this.subterraneanContextGroup.visible = false;
      this.clashMarkersGroup.visible = false;
      return;
    }

    const stage = state.currentStage;
    const isStruct = stage === 7;
    const isMep = stage === 8;
    const isBoq = stage === 9;
    const cMode = (isStruct || isMep) ? this.concealedViewMode : 'xray';
    const isCoordXray = (isStruct || isMep) && cMode === 'xray';
    const isCoordRealistic = (isStruct || isMep) && cMode === 'realistic';
    const mepZoneFilter = isMep ? (state.mep?.zoneFilter || 'all') : 'all';
    const boqTargets = this._getActiveBoqTargets(state);
    const boqNeedsStruct = isBoq && boqTargets.needsStruct;
    const boqNeedsMep = isBoq && boqTargets.needsMep;
    const boqNeedsInterior = isBoq && boqTargets.needsInteriorXray;

    const hasPreviewOverlay = Boolean(state.studio?.previewOverlay?.blueprint3d);
    const showRealGlb = Boolean(
      !hasPreviewOverlay &&
        state.cadfabric?.preferGlb &&
        this.activeGlbUrl &&
        this.glbLoadedReady &&
        [2, 3, 5, 7, 8, 9].includes(stage)
    );
    if (this.cadfabricGlbGroup) {
      this.cadfabricGlbGroup.visible = showRealGlb;
      const xrayGlb =
        showRealGlb &&
        (isCoordXray || (isBoq && (boqNeedsStruct || boqNeedsMep || boqNeedsInterior)));
      setCadFabricGlbXray(
        this.cadfabricGlbGroup,
        xrayGlb,
        isStruct || isBoq ? 0.14 : 0.18,
        [this.sectionClipPlane, this.buildClipPlane]
      );
      if (showRealGlb) {
        const nonRoofCount = Math.max(1, (state.cadfabric?.bundle?.cadModel?.storeys || []).filter((s) => !s.isRoof).length || 4);
        const allowSectionHide = [2, 5, 6].includes(stage);
        this.cadfabricGlbGroup.traverse((obj) => {
          if (!obj.isMesh || !obj.userData?.isCfPart) return;
          const sid = obj.userData.storeyId || 'F1';
          const pid = obj.userData.partId || 'walls';
          // Prevent concealed BIM pipes/underground tanks inside GLB from poking out in normal exterior views or duplicating Stage 07/08 layers
          if (obj.userData.isUndergroundCore || obj.userData.isConcealedBimCore) {
            obj.visible = Boolean(stage === 5 && this.sectionCutEnabled && !obj.userData.isUndergroundCore);
            return;
          }
          const isRoofMesh = Boolean(obj.userData.isRoofOrCeiling || sid === 'ROOF' || pid === 'roof');
          const isExtWallMesh = Boolean(
            obj.userData.isExteriorWallShell ||
              (pid === 'walls' && !obj.userData.isFloorOrPlinth && !obj.userData.isInteriorObject)
          );
          if (isRoofMesh) {
            obj.visible = !(allowSectionHide && this.hideRoof);
            obj.userData.effStoreyIndex = nonRoofCount;
          } else {
            const flIdx = Math.max(1, (obj.userData.storeyIndex || 0) + 1);
            const visFl = stage === 5 ? state.bim?.visibleFloors?.[flIdx] !== false : true;
            const visWall = !(allowSectionHide && this.hideWalls && isExtWallMesh);
            obj.visible = visFl && visWall;
            obj.userData.effStoreyIndex = obj.userData.storeyIndex || 0;
          }
          if ((isStruct || isMep) && !isCoordRealistic && (pid === 'garden' || pid === 'gateFence')) {
            obj.visible = false;
          }
        });
      }
    }
    this.rootGroup.visible = !showRealGlb;

    // Show/hide floors in Stage 05 (procedural fallback)
    this.floorGroups.forEach((fg) => {
      const flIdx = fg.userData.floorIndex;
      const visibleFloor = stage === 5 ? state.bim.visibleFloors[flIdx] !== false : true;
      fg.visible = visibleFloor;
      fg.traverse((obj) => {
        if (obj.isMesh && obj.userData.partId === 'walls') {
          obj.visible = !(stage === 5 && this.hideWalls);
        }
      });
    });

    if (this.roofGroup) {
      this.roofGroup.visible = !(stage === 5 && this.hideRoof);
    }

    if (this.gardenGroup) {
      this.gardenGroup.visible = (!isStruct && !isMep) || isCoordRealistic;
    }
    if (this.gateGroup) {
      this.gateGroup.visible = (!isStruct && !isMep) || isCoordRealistic;
    }

    // Structural frame visibility (concealed concrete frame hides in 'realistic' finished-building mode)
    this.structureRoot.visible = (isStruct && !isCoordRealistic) || boqNeedsStruct;
    if (this.structureRoot.visible) {
      this.structuralGroups.forEach((grp, key) => {
        grp.visible = isStruct
          ? state.structure.visibleLayers[key] !== false
          : boqTargets.set.has(`struct:${key}`);
      });
    }

    // MEP conduits & fixtures visibility (in 'realistic' mode, concealed underground/wall/floor/ceiling pipes hide while flush plates/fixtures/roof tanks remain!)
    this.mepRoot.visible = isMep || boqNeedsMep;
    if (this.mepRoot.visible) {
      this.mepGroups.forEach((grp, sysId) => {
        const sysOn = isMep
          ? state.mep.visibleSystems[sysId] !== false
          : boqTargets.set.has(`mep:${sysId}`);
        grp.visible = sysOn;
        if (sysOn) {
          grp.children.forEach((child) => {
            const isConcealed = Boolean(child.userData?.isConcealedMep);
            const cZone = child.userData?.concealedZone || 'ceilingShaft';
            if (isMep && isCoordRealistic) {
              child.visible = !isConcealed;
            } else if (isMep && mepZoneFilter !== 'all') {
              child.visible = cZone === mepZoneFilter || (mepZoneFilter === 'exposed' && !isConcealed);
            } else {
              child.visible = true;
            }
          });
        }
      });
    }

    // Subterranean ground horizon & soil cutaway (Cốt ±0.000) visible whenever underground foundations or underground MEP tanks/sewers are shown
    if (this.subterraneanContextGroup) {
      const hasUgStruct = (isStruct && !isCoordRealistic && state.structure?.visibleLayers?.mong !== false) ||
        (boqNeedsStruct && boqTargets.set.has('struct:mong'));
      const hasUgMep =
        isMep &&
        !isCoordRealistic &&
        (mepZoneFilter === 'all' || mepZoneFilter === 'underground') &&
        (state.mep?.visibleSystems?.waterSupply !== false || state.mep?.visibleSystems?.waterDrain !== false);
      this.subterraneanContextGroup.visible = Boolean(hasUgStruct || hasUgMep);
    }

    this._syncCadFabricClashes(state, isMep && !isCoordRealistic && mepZoneFilter === 'all');
    if (this.buildAnimActive) {
      this._applyBuildProgressVisuals(this.buildProgress);
    }
  }

  _applyLighting(mode) {
    if (this._envMaps) {
      const targetEnv = this._envMaps[mode] || this._envMaps.daylight || this.envRT;
      if (targetEnv?.texture) this.scene.environment = targetEnv.texture;
    }
    if (mode === 'night') {
      this.hemiLight.intensity = 0.42;
      this.hemiLight.color.setHex(0x88a4c4);
      this.keyLight.intensity = 0.65;
      this.keyLight.color.setHex(0xc8dcf5);
      this.rimLight.intensity = 1.2;
      this.rimLight.color.setHex(0xf4d9ae);
      this.warmInteriorLight.intensity = 3.2;
      this.renderer.toneMappingExposure = 0.96;
    } else if (mode === 'sunset') {
      this.hemiLight.intensity = 0.72;
      this.hemiLight.color.setHex(0xf3d7bc);
      this.keyLight.intensity = 1.95;
      this.keyLight.color.setHex(0xffc994);
      this.keyLight.position.set(-18, 12, 16);
      this.rimLight.intensity = 0.80;
      this.warmInteriorLight.intensity = 1.6;
      this.renderer.toneMappingExposure = 1.00;
    } else {
      // Daylight architectural studio (balanced highlights & warm oak/stucco contrast)
      this.hemiLight.intensity = 0.85;
      this.hemiLight.color.setHex(0xdce6f2);
      this.keyLight.intensity = 1.75;
      this.keyLight.color.setHex(0xfff1dc);
      this.keyLight.position.set(16, 24, 14);
      this.rimLight.intensity = 0.65;
      this.warmInteriorLight.intensity = 0.55;
      this.renderer.toneMappingExposure = 0.96;
    }
  }

  _applyHighlights(state) {
    const boqTargets = this._getActiveBoqTargets(state);
    const activeHighlightSet = new Set();
    let highlightStrength = 0.16;

    if (this.stage3Active) {
      if (this.stage3ScanActive && this.stage3ScanParts.size > 0) {
        this.stage3ScanParts.forEach((p) => activeHighlightSet.add(p));
        highlightStrength = 0.22;
      } else if (this.stage3FocusParts.size > 0) {
        this.stage3FocusParts.forEach((p) => activeHighlightSet.add(p));
        highlightStrength = 0.24;
      }
    } else if (boqTargets.active) {
      boqTargets.set.forEach((p) => activeHighlightSet.add(p));
      highlightStrength = 0.54;
    } else if (state.studio?.activeTool === 'select' || state.studio?.activeTool === 'material' || state.studio?.activeTool === 'color') {
      if (this.selectedPartId) activeHighlightSet.add(this.selectedPartId);
    }

    this.structuralGroups.forEach((grp, key) => {
      const hitStruct = boqTargets.active && boqTargets.set.has(`struct:${key}`);
      grp.traverse((mesh) => {
        if (!mesh.isMesh || !mesh.material || !mesh.material.emissive) return;
        mesh.material.emissive.setHex(hitStruct ? 0xf59e0b : 0x000000);
        mesh.material.emissiveIntensity = hitStruct ? 0.75 : 0;
      });
    });

    this.mepGroups.forEach((grp, sysId) => {
      const hitMep = boqTargets.active && boqTargets.set.has(`mep:${sysId}`);
      grp.traverse((mesh) => {
        if (!mesh.isMesh || !mesh.material || !mesh.material.emissive) return;
        if (boqTargets.active && boqTargets.needsMep) {
          mesh.material.emissive.setHex(hitMep ? 0xf59e0b : 0x000000);
          mesh.material.emissiveIntensity = hitMep ? 0.75 : 0;
        }
      });
    });

    const applyHighlightToMap = (meshMap) => {
      meshMap.forEach((meshes, partId) => {
        const isHit = activeHighlightSet.has(partId);
        meshes.forEach((mesh) => {
          if (!mesh.material || !mesh.material.emissive) return;
          if (partId.startsWith('mep:')) return;
          if (isHit && mesh.material?.userData?._isSharedXray) {
            if (!mesh.userData._cfHighlightXrayMat) {
              mesh.userData._sharedXrayMat = mesh.material;
              mesh.userData._cfHighlightXrayMat = mesh.material.clone();
              mesh.userData._cfHighlightXrayMat.userData = { _clonedXray: true };
            }
            mesh.material = mesh.userData._cfHighlightXrayMat;
          } else if (!isHit && mesh.userData._cfHighlightXrayMat && mesh.userData._sharedXrayMat) {
            mesh.material = mesh.userData._sharedXrayMat;
            mesh.userData._cfHighlightXrayMat.dispose();
            delete mesh.userData._cfHighlightXrayMat;
          }
          if (isHit) {
            mesh.material.emissive.setHex(boqTargets.active ? 0xf59e0b : 0xf4d9ae);
            mesh.material.emissiveIntensity = highlightStrength;
          } else if (partId === 'windows') {
            if (!mesh.material?.userData?._isSharedXray) {
              mesh.material.emissive.setHex(0xf4d9ae);
              mesh.material.emissiveIntensity = this.lightingMode === 'night' ? 0.58 : 0.12;
            }
          } else {
            if (!mesh.material?.userData?._isSharedXray) {
              mesh.material.emissive.setHex(0x000000);
              mesh.material.emissiveIntensity = 0;
            }
          }
        });
      });
    };
    applyHighlightToMap(this.partMeshes);
    if (this.cadfabricGlbGroup?.visible) {
      applyHighlightToMap(this.cfPartMeshes);
    }
  }

  // ---- Stage 03 3D Financial Analysis HUD Hooks (strictly scoped to Stage 03) ----
  setStage3Mode(active, { autoRotate = true } = {}) {
    this.stage3Active = Boolean(active);
    this.stage3AutoRotate = Boolean(active && autoRotate);
    if (!active) {
      this.stage3ScanActive = false;
      this.stage3ScanParts.clear();
      this.stage3FocusParts.clear();
      this._lastHoveredPartId = null;
      if (this.budgetScanGroup) this.budgetScanGroup.visible = false;
    } else {
      // Frame the entire house comfortably centered between flanking 3D callouts
      const bW = (this.glbLoadedReady && this.glbBounds?.size?.x) || this.houseBounds?.houseW || 6;
      const bH = (this.glbLoadedReady && this.glbBounds?.size?.y) || this.houseBounds?.totalH || 10;
      const bL = (this.glbLoadedReady && this.glbBounds?.size?.z) || this.houseBounds?.houseL || 14;
      const cx = (this.glbLoadedReady && this.glbBounds?.center?.x) || 0;
      const cz = (this.glbLoadedReady && this.glbBounds?.center?.z) || 0;
      const h = bH * 0.48;
      const halfFovRad = THREE.MathUtils.degToRad((this.camera?.fov || 40) * 0.5);
      const tanHalf = Math.tan(halfFovRad);
      const aspect = Math.max(1.2, this.camera?.aspect || 1.65);
      const dVert = (bH / 0.54) / (2 * tanHalf);
      const projW = bW * 0.91 + bL * 0.42;
      const dHoriz = (projW / 0.46) / (2 * tanHalf * aspect);
      const dist = Math.max(24, Math.min(72, Math.max(dVert, dHoriz)));
      this.cameraGoalTarget = new THREE.Vector3(cx, h, cz);
      this.cameraGoalPos = new THREE.Vector3(cx - dist * 0.41, h + dist * 0.24, cz + dist * 0.88);
      this._stage3OrbitBasePos = this.cameraGoalPos.clone();
      this._stage3OrbitTarget = this.cameraGoalTarget.clone();
      this._stage3SwayPhase = 0;
    }
    if (this._lastState) {
      this.measureGroup.visible = Boolean(this.stage3Active && !this.measureActive);
      this._applyHighlights(this._lastState);
    }
  }

  stopStage3AutoRotate() {
    this.stage3AutoRotate = false;
  }

  setStage3ScanState({ active = false, progress = 1, highlightPartIds = [] } = {}) {
    this.stage3ScanActive = Boolean(active);
    this.stage3ScanProgress = THREE.MathUtils.clamp(progress, 0, 1);

    if (this.budgetScanGroup) {
      this.budgetScanGroup.visible = Boolean(this.stage3Active && active);
      if (this.budgetScanGroup.visible) {
        const totalH = this.houseBounds?.totalH || 9.5;
        const y = THREE.MathUtils.lerp(-0.12, totalH + 0.85, this.stage3ScanProgress);
        this.budgetScanGroup.position.set(0, y, 0);
        const fade = Math.sin(this.stage3ScanProgress * Math.PI);
        this.budgetScanOutline.material.opacity = 0.25 + fade * 0.68;
        this.budgetScanVeil.material.opacity = 0.04 + fade * 0.14;
      }
    }

    this.stage3ScanParts.clear();
    highlightPartIds.forEach((p) => this.stage3ScanParts.add(p));
    if (this._lastState && this.stage3Active) {
      this._applyHighlights(this._lastState);
    }
  }

  setStage3FocusParts(partIds = []) {
    this.stage3FocusParts.clear();
    partIds.forEach((p) => this.stage3FocusParts.add(p));
    if (this._lastState && this.stage3Active) {
      this._applyHighlights(this._lastState);
    }
  }

  /**
   * Projects a 3D world point into canvas CSS pixels using a pre-allocated vector (zero GC).
   */
  projectWorldPoint(x, y, z, out) {
    _projVec.set(x, y, z).project(this.camera);
    const w = this.container?.clientWidth || 720;
    const h = this.container?.clientHeight || 480;
    out.x = (_projVec.x * 0.5 + 0.5) * w;
    out.y = (-_projVec.y * 0.5 + 0.5) * h;
    out.visible = _projVec.z >= -1 && _projVec.z <= 1;
    return out;
  }

  /**
   * Hides unbuilt house meshes while backend AI Architect & Blender synthesize the 3D model.
   */
  setAwaitingSynthesis(awaiting) {
    const next = Boolean(awaiting);
    if (this.awaitingSynthesis === next) return;
    this.awaitingSynthesis = next;
    if (!next && !this.buildAnimActive && !this.localScanActive && this.scanPlane) {
      this.scanPlane.visible = false;
    }
    if (this._lastState) {
      this._applyStageVisibility(this._lastState);
    }
  }

  _isSovereignPresentation() {
    return Boolean(
      this._lastState?.cadfabric?.preferGlb &&
        (this.activeGlbUrl || this._lastState?.cadfabric?.bundle?.assets?.glbUrl)
    );
  }

  _getSovereignOverviewPose() {
    const bW = this.glbBounds?.size?.x || this.houseBounds?.houseW || 5;
    const bH = this.glbBounds?.size?.y || this.houseBounds?.totalH || 12;
    const bL = this.glbBounds?.size?.z || this.houseBounds?.houseL || 18;
    const maxDim = Math.max(bW, bH, bL);
    return {
      minY: this.glbBounds?.min?.y ?? 0,
      maxY: this.glbBounds?.max?.y ?? bH,
      bW,
      bH,
      bL,
      maxDim,
      endPos: new THREE.Vector3(maxDim * 0.92, bH * 0.72, maxDim * 1.15),
      endTarget: new THREE.Vector3(0, bH * 0.44, 0),
    };
  }

  _ensureStudioAiCursor() {
    if (this._studioAiCursorEl || !this.container) return this._studioAiCursorEl;
    const el = document.createElement('div');
    el.className = 'cad-ai-cursor studio-3d-ai-cursor';
    el.setAttribute('aria-hidden', 'true');
    el.innerHTML = `
      <span class="cad-ai-cursor-icon">
        <svg viewBox="0 0 24 24" fill="none" stroke="#fff7e6" stroke-width="1.8" stroke-linejoin="round">
          <path d="M5 3l14 7.5-6.2 1.8L11 19 5 3Z" fill="#d9a566"/>
        </svg>
      </span>
      <span class="cad-ai-cursor-ring"></span>
      <span class="cad-ai-cursor-tag" data-studio-cursor-tag>AI Architect đang vẽ...</span>
    `;
    this.container.appendChild(el);
    this._studioAiCursorEl = el;
    this._studioAiCursorTagEl = el.querySelector('[data-studio-cursor-tag]');
    this._lastCursorItemKey = '';
    this._cursorPulseUntil = 0;
    return el;
  }

  _hideStudioAiCursor() {
    if (this._studioAiCursorEl) {
      this._studioAiCursorEl.classList.remove('is-visible', 'is-clicking');
    }
  }

  _clearSovereignSketchGroup() {
    if (this._sovereignSketchGroup) {
      this._clearGroup(this._sovereignSketchGroup);
      if (this._sovereignSketchGroup.parent) {
        this._sovereignSketchGroup.parent.remove(this._sovereignSketchGroup);
      }
      this._sovereignSketchGroup = null;
    }
    if (this._sovereignMeshSketchGroup) {
      this._clearGroup(this._sovereignMeshSketchGroup);
      if (this._sovereignMeshSketchGroup.parent) {
        this._sovereignMeshSketchGroup.parent.remove(this._sovereignMeshSketchGroup);
      }
      this._sovereignMeshSketchGroup = null;
    }
    this._sovereignFootprintSketch = null;
    this._sovereignFootprintVertCount = 0;
  }

  _prepareSovereignBuildSchedule() {
    this._clearSovereignSketchGroup();
    if (!this.cadfabricGlbGroup || !this.glbLoadedReady) {
      this._sovereignAssemblyList = [];
      return this._sovereignAssemblyList;
    }
    const PHASE_WINDOWS = [
      [0.04, 0.19], // 0: Foundation, plinth & site paving
      [0.16, 0.33], // 1: Columns, beams, stairs & MEP core
      [0.29, 0.50], // 2: Floor slabs, interior partitions & envelope walls
      [0.46, 0.62], // 3: Roof deck, sloped canopy & teak soffit
      [0.58, 0.75], // 4: Facade portals, glazing, louvers, railings & gate
      [0.71, 0.87], // 5: Interiors, sanitary fixtures & lighting
      [0.83, 0.96], // 6: Greenery, boulders, planters & garden bollards
    ];

    const sketchGroup = new THREE.Group();
    sketchGroup.name = 'SovereignDraftingSketchOverlay';
    this.cadfabricGlbGroup.add(sketchGroup);
    this._sovereignSketchGroup = sketchGroup;

    // Attach part wireframe lines directly to the centered GLB model root (_cfGlbModelRoot)
    // so every mesh's `basePos` matches its wireframe `sketchLines.position` with 0.00mm offset.
    const meshRoot = this._cfGlbModelRoot || this.cadfabricGlbGroup;
    const meshSketchGroup = new THREE.Group();
    meshSketchGroup.name = 'SovereignDraftingMeshOverlay';
    meshRoot.add(meshSketchGroup);
    this._sovereignMeshSketchGroup = meshSketchGroup;

    // 1) Architectural CAD footprint perimeter + crosshairs traced first (p = 0.00 -> 0.14)
    const bMin = this.glbBounds?.min || new THREE.Vector3(-4, 0, -4);
    const bMax = this.glbBounds?.max || new THREE.Vector3(4, 4, 4);
    const padX = Math.max(0.6, (bMax.x - bMin.x) * 0.06);
    const padZ = Math.max(0.6, (bMax.z - bMin.z) * 0.06);
    const fx0 = bMin.x - padX;
    const fx1 = bMax.x + padX;
    const fz0 = bMin.z - padZ;
    const fz1 = bMax.z + padZ;
    const fy = 0.05;
    const fpPts = [];
    const subSegs = 20;
    const fpCorners = [
      [fx0, fz0],
      [fx1, fz0],
      [fx1, fz1],
      [fx0, fz1],
      [fx0, fz0],
    ];
    for (let c = 0; c < 4; c += 1) {
      const [ax, az] = fpCorners[c];
      const [bx, bz] = fpCorners[c + 1];
      for (let s = 0; s < subSegs; s += 1) {
        const u0 = s / subSegs;
        const u1 = (s + 1) / subSegs;
        fpPts.push(
          ax + (bx - ax) * u0, fy, az + (bz - az) * u0,
          ax + (bx - ax) * u1, fy, az + (bz - az) * u1
        );
      }
    }
    const fpGeo = new THREE.BufferGeometry();
    fpGeo.setAttribute('position', new THREE.Float32BufferAttribute(fpPts, 3));
    const fpMat = new THREE.LineBasicMaterial({
      color: 0xf4d9ae,
      transparent: true,
      opacity: 0.9,
      depthTest: false,
    });
    const fpLine = new THREE.LineSegments(fpGeo, fpMat);
    fpLine.renderOrder = 10;
    sketchGroup.add(fpLine);
    this._sovereignFootprintSketch = fpLine;
    this._sovereignFootprintVertCount = fpPts.length / 3;
    this._sovereignFootprintPath = fpCorners.map(([px, pz]) => new THREE.Vector3(px, fy + 0.18, pz));

    const list = [];
    this.cadfabricGlbGroup.traverse((obj) => {
      if (!obj.isMesh || !obj.userData?.isCfPart) return;
      const stage = THREE.MathUtils.clamp(Number(obj.userData.buildStage ?? 2), 0, 6);
      const [winStart, winEnd] = PHASE_WINDOWS[stage];
      const rawIdx = Number(obj.userData.storeyIndex ?? 0);
      const storeyOrder = rawIdx >= 90 ? 1.0 : THREE.MathUtils.clamp(rawIdx / 4, 0, 1);
      const subRank = THREE.MathUtils.clamp(Number(obj.userData.buildSubRank ?? 0.5), 0, 1);
      const stagger = THREE.MathUtils.clamp(storeyOrder * 0.45 + subRank * 0.55, 0, 1);
      const span = Math.max(0.08, winEnd - winStart);
      const pieceDur = Math.min(0.085, span * 0.58);
      const startP = winStart + stagger * Math.max(0.02, span - pieceDur);
      const endP = Math.min(0.96, startP + pieceDur);
      const bp = obj.userData.basePos || {
        x: obj.position.x,
        y: obj.userData.baseY ?? obj.position.y,
        z: obj.position.z,
      };

      // Build lightweight wireframe sketch lines for real architectural meshes (stages 0..5)
      let sketchLines = null;
      let sketchVertCount = 0;
      const posAttr = obj.geometry?.getAttribute?.('position');
      if (stage <= 5 && posAttr && posAttr.count <= 14000) {
        try {
          const edgeGeo = new THREE.EdgesGeometry(obj.geometry, 26);
          const edgePos = edgeGeo.getAttribute('position');
          if (edgePos && edgePos.count > 0) {
            const lineMat = new THREE.LineBasicMaterial({
              color: stage === 5 ? 0x8be2f0 : stage === 1 ? 0x7ecbff : 0xf4d9ae,
              transparent: true,
              opacity: 0.92,
              depthWrite: false,
            });
            sketchLines = new THREE.LineSegments(edgeGeo, lineMat);
            sketchLines.position.set(bp.x, bp.y, bp.z);
            sketchLines.visible = false;
            sketchVertCount = edgePos.count;
            meshSketchGroup.add(sketchLines);
          } else {
            edgeGeo.dispose();
          }
        } catch {
          sketchLines = null;
        }
      }

      obj.geometry?.computeBoundingBox?.();
      const gBox = obj.geometry?.boundingBox;
      const sx = gBox ? (gBox.max.x - gBox.min.x) * 0.5 : 0.4;
      const sy = gBox ? Math.max(0.2, gBox.max.y) : 0.5;
      const sz = gBox ? (gBox.max.z - gBox.min.z) * 0.5 : 0.4;
      const sketchAnchors = [
        new THREE.Vector3(bp.x - sx, bp.y + sy * 0.35, bp.z - sz),
        new THREE.Vector3(bp.x + sx, bp.y + sy * 0.85, bp.z - sz),
        new THREE.Vector3(bp.x + sx, bp.y + sy * 0.95, bp.z + sz),
        new THREE.Vector3(bp.x - sx, bp.y + sy * 0.65, bp.z + sz),
      ];

      list.push({
        mesh: obj,
        parentGroup: obj.parent || meshRoot,
        stage,
        startP,
        endP,
        sketchStart: Math.max(0.02, startP - 0.06),
        sketchEnd: Math.min(0.985, endP + 0.045),
        motion: obj.userData.buildMotion || 'rise',
        basePos: { x: bp.x, y: bp.y, z: bp.z },
        sketchLines,
        sketchVertCount,
        sketchAnchors,
      });
    });
    list.sort((a, b) => a.startP - b.startP);
    this._sovereignAssemblyList = list;
    return list;
  }

  _resetSovereignAssemblyTransforms() {
    if (!this.cadfabricGlbGroup) return;
    this.cadfabricGlbGroup.traverse((obj) => {
      if (!obj.isMesh || !obj.userData?.isCfPart) return;
      const bp = obj.userData.basePos;
      const idx = obj.userData.effStoreyIndex ?? obj.userData.storeyIndex ?? 0;
      const explodedOffset = idx * 1.65 * (this.explodedCurrent || 0);
      if (bp) {
        obj.position.set(bp.x, bp.y + explodedOffset, bp.z);
      } else {
        obj.position.y = (obj.userData.baseY || 0) + explodedOffset;
      }
      obj.scale.set(1, 1, 1);
    });
  }

  /**
   * Plays the full luminous architectural construction & scanning animation
   */
  playBuildSequence({ speed = 1, onProgress, onComplete } = {}) {
    this.awaitingSynthesis = false;
    this._sovereignBuildMode = this._isSovereignPresentation();
    this.buildAnimDuration = this._sovereignBuildMode ? 12.5 : 5.4;
    this.buildAnimActive = true;
    this.buildAnimElapsed = 0;
    this.buildProgress = 0;
    this.buildSpeed = speed;
    this._clayRevealed = this._sovereignBuildMode;
    this.buildClipPlane.constant = 100;
    if (this.scanPlane) this.scanPlane.visible = false;
    this.onBuildProgress = onProgress;
    this.onBuildComplete = onComplete;
    if (this._sovereignBuildMode) {
      this.cameraGoalPos = null;
      this.cameraGoalTarget = null;
      this.orbit360 = false;
      this._prepareSovereignBuildSchedule();
    }
    if (this._lastState) {
      this._applyMaterials(this._lastState);
    }
    this._applyBuildProgressVisuals(0);
  }

  setBuildSpeed(speed) {
    this.buildSpeed = speed === 3 ? 3 : 1;
  }

  skipBuildSequence() {
    if (!this.buildAnimActive) return;
    this.buildProgress = 1;
    this.buildAnimActive = false;
    this._clayRevealed = true;
    this.buildClipPlane.constant = 100;
    if (this.scanPlane) this.scanPlane.visible = false;
    if (this.stylusOrb) this.stylusOrb.visible = false;
    this._hideStudioAiCursor();
    if (this._sovereignSketchGroup) this._sovereignSketchGroup.visible = false;
    if (this._sovereignMeshSketchGroup) this._sovereignMeshSketchGroup.visible = false;
    if (this._sovereignBuildMode) {
      this._resetSovereignAssemblyTransforms();
    }
    if (this._lastState) {
      this._applyMaterials(this._lastState);
      this._applyStageVisibility(this._lastState);
    }
    this._applyBuildProgressVisuals(1);
    if (this._sovereignBuildMode) {
      const { endPos, endTarget } = this._getSovereignOverviewPose();
      this.setImmediateCamera(endPos, endTarget);
    }
    if (typeof this.onBuildComplete === 'function') this.onBuildComplete();
  }

  /**
   * Localized scan effect strictly on ONE edited architectural part (no full rebuild)
   */
  pulsePartScan(partId) {
    const meshes =
      (this.cadfabricGlbGroup?.visible ? this.cfPartMeshes.get(partId) : null) ||
      this.partMeshes.get(partId);
    if (!meshes || meshes.length === 0) return;
    _box3.makeEmpty();
    meshes.forEach((m) => _box3.expandByObject(m));
    if (_box3.isEmpty()) return;

    const size = _box3.getSize(_vec3A);
    const center = _box3.getCenter(_vec3B);
    this.localScanBounds = {
      minY: _box3.min.y,
      maxY: _box3.max.y,
      centerX: center.x,
      centerZ: center.z,
      sizeX: Math.max(1.2, size.x + 0.5),
      sizeZ: Math.max(1.2, size.z + 0.5),
    };
    this.localScanActive = true;
    this.localScanElapsed = 0;
  }

  _applyBuildProgressVisuals(p) {
    if (this._sovereignBuildMode) {
      this.wireframeLines.forEach((ls) => {
        ls.visible = false;
      });
      if (this.footprintLine) this.footprintLine.visible = false;
      if (this.coordNodesGroup) this.coordNodesGroup.visible = false;
      if (this.gridHelper?.material) this.gridHelper.material.opacity = 0.24;

      this.buildClipPlane.constant = 100;
      if (this.scanPlane) this.scanPlane.visible = false;

      const isComplete = p >= 0.975 || !this.buildAnimActive;
      if (this._sovereignSketchGroup) {
        this._sovereignSketchGroup.visible = !isComplete;
      }
      if (this._sovereignMeshSketchGroup) {
        this._sovereignMeshSketchGroup.visible = !isComplete;
      }

      const { bH, maxDim, endPos, endTarget } = this._getSovereignOverviewPose();
      let activeSketchItem = null;
      let cursorWorldPos = null;
      let cursorSpace = this.cadfabricGlbGroup;

      if (this.cadfabricGlbGroup?.visible && this.glbLoadedReady) {
        if (!this._sovereignAssemblyList?.length) {
          this._prepareSovereignBuildSchedule();
          if (this._sovereignSketchGroup) {
            this._sovereignSketchGroup.visible = !isComplete;
          }
          if (this._sovereignMeshSketchGroup) {
            this._sovereignMeshSketchGroup.visible = !isComplete;
          }
        }

        // Phase 0 blueprint footprint line trace (p = 0.00 -> 0.14)
        if (this._sovereignFootprintSketch) {
          if (isComplete || p >= 0.22) {
            this._sovereignFootprintSketch.visible = false;
          } else {
            const fpProg = THREE.MathUtils.clamp(p / 0.14, 0, 1);
            this._sovereignFootprintSketch.visible = true;
            this._sovereignFootprintSketch.geometry.setDrawRange(
              0,
              Math.floor(this._sovereignFootprintVertCount * fpProg)
            );
            this._sovereignFootprintSketch.material.opacity =
              p <= 0.14 ? 0.92 : THREE.MathUtils.lerp(0.92, 0.0, (p - 0.14) / 0.08);
            if (p <= 0.14 && this._sovereignFootprintPath?.length >= 5) {
              const segF = fpProg * 4;
              const segIdx = Math.min(3, Math.floor(segF));
              const frac = segF - segIdx;
              _vec3A.lerpVectors(
                this._sovereignFootprintPath[segIdx],
                this._sovereignFootprintPath[segIdx + 1],
                frac
              );
              cursorWorldPos = _vec3A.clone();
            }
          }
        }

        const st = this._lastState;
        const visFloors = st?.bim?.visibleFloors || {};
        const allowSectionHide = [2, 5, 6].includes(this.stageMode);
        for (const item of this._sovereignAssemblyList) {
          const {
            mesh,
            startP,
            endP,
            sketchStart,
            sketchEnd,
            motion,
            basePos,
            sketchLines,
            sketchVertCount,
          } = item;
          const sid = mesh.userData.storeyId || 'F1';
          const pid = mesh.userData.partId || 'walls';
          const isRoofMesh = Boolean(mesh.userData.isRoofOrCeiling || sid === 'ROOF' || pid === 'roof');
          const isExtWallMesh = Boolean(
            mesh.userData.isExteriorWallShell ||
              (pid === 'walls' && !mesh.userData.isFloorOrPlinth && !mesh.userData.isInteriorObject)
          );
          const flIdx = Math.max(1, (mesh.userData.storeyIndex || 0) + 1);
          const allowedByBim =
            !allowSectionHide ||
            (isRoofMesh
              ? !this.hideRoof
              : (this.stageMode !== 5 || visFloors[flIdx] !== false) && !(this.hideWalls && isExtWallMesh));

          if (sketchLines) {
            if (!allowedByBim || isComplete || p < sketchStart || p > sketchEnd) {
              sketchLines.visible = false;
            } else {
              sketchLines.visible = true;
              const drawDur = Math.max(0.015, endP - sketchStart);
              const drawFrac = THREE.MathUtils.clamp((p - sketchStart) / drawDur, 0, 1);
              sketchLines.geometry.setDrawRange(0, Math.floor(sketchVertCount * drawFrac));
              const fade = p <= endP ? 0.92 : THREE.MathUtils.lerp(0.92, 0.0, (p - endP) / Math.max(0.01, sketchEnd - endP));
              sketchLines.material.opacity = fade;
            }
          }

          if (!allowedByBim || p < startP) {
            mesh.visible = false;
            if (allowedByBim && !isComplete && p >= sketchStart && p <= endP) {
              activeSketchItem = item;
            }
            continue;
          }
          mesh.visible = true;
          if (p >= endP) {
            mesh.position.set(basePos.x, basePos.y, basePos.z);
            mesh.scale.set(1, 1, 1);
            continue;
          }
          activeSketchItem = item;
          const rawT = THREE.MathUtils.clamp((p - startP) / Math.max(0.001, endP - startP), 0, 1);
          const t = 1 - Math.pow(1 - rawT, 3);
          if (motion === 'drop') {
            mesh.position.set(basePos.x, basePos.y + (1 - t) * 0.65, basePos.z);
            mesh.scale.setScalar(THREE.MathUtils.lerp(0.92, 1, t));
          } else if (motion === 'pop') {
            mesh.position.set(basePos.x, basePos.y + (1 - t) * 0.16, basePos.z);
            mesh.scale.setScalar(THREE.MathUtils.lerp(0.18, 1, t));
          } else if (motion === 'settle') {
            mesh.position.set(basePos.x, basePos.y + (1 - t) * 0.28, basePos.z);
            mesh.scale.setScalar(THREE.MathUtils.lerp(0.32, 1, t));
          } else if (motion === 'bloom') {
            mesh.position.set(basePos.x, basePos.y, basePos.z);
            const sxz = THREE.MathUtils.lerp(0.22, 1, t);
            const sy = THREE.MathUtils.lerp(0.06, 1, t);
            mesh.scale.set(sxz, sy, sxz);
          } else {
            mesh.position.set(basePos.x, basePos.y, basePos.z);
            mesh.scale.set(1, THREE.MathUtils.lerp(0.04, 1, t), 1);
          }
        }
      }

      // Smooth quadratic Bezier camera arc landing identically on overview preset (zero jump)
      if (this.camera && this.controls) {
        const camT =
          p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
        const omt = 1 - camT;
        const startPosX = -maxDim * 0.48;
        const startPosY = Math.max(3.6, bH * 0.42);
        const startPosZ = maxDim * 1.32;
        const midPosX = maxDim * 0.38;
        const midPosY = bH * 0.58;
        const midPosZ = maxDim * 1.38;

        this.camera.position.set(
          omt * omt * startPosX + 2 * omt * camT * midPosX + camT * camT * endPos.x,
          omt * omt * startPosY + 2 * omt * camT * midPosY + camT * camT * endPos.y,
          omt * omt * startPosZ + 2 * omt * camT * midPosZ + camT * camT * endPos.z
        );

        const startTgtY = Math.max(1.8, bH * 0.24);
        const midTgtY = bH * 0.36;
        this.controls.target.set(
          0,
          omt * omt * startTgtY + 2 * omt * camT * midTgtY + camT * camT * endTarget.y,
          0
        );
        this.controls.update();
      }

      // Project live 3D stylus tip + AI Architect DOM Cursor onto the actively drafted mesh/edge
      if (isComplete) {
        if (this.stylusOrb) this.stylusOrb.visible = false;
        this._hideStudioAiCursor();
      } else {
        if (activeSketchItem && activeSketchItem.sketchAnchors?.length >= 2) {
          const pts = activeSketchItem.sketchAnchors;
          const span = Math.max(0.01, activeSketchItem.sketchEnd - activeSketchItem.sketchStart);
          const frac = THREE.MathUtils.clamp((p - activeSketchItem.sketchStart) / span, 0, 1);
          const idxF = frac * (pts.length - 1);
          const i0 = Math.min(pts.length - 2, Math.floor(idxF));
          _vec3A.lerpVectors(pts[i0], pts[i0 + 1], idxF - i0);
          cursorWorldPos = _vec3A;
          cursorSpace = activeSketchItem.parentGroup || this._cfGlbModelRoot || this.cadfabricGlbGroup;
        }
        if (cursorWorldPos && this.camera && this.container) {
          // Convert local space (footprint -> cadfabricGlbGroup, part -> mesh.parent/_cfGlbModelRoot) into world space
          _vec3B.copy(cursorWorldPos);
          if (cursorSpace) {
            cursorSpace.updateMatrixWorld(true);
            cursorSpace.localToWorld(_vec3B);
          }
          if (this.stylusOrb) {
            this.stylusOrb.visible = true;
            this.stylusOrb.position.copy(_vec3B);
          }
          const cursorEl = this._ensureStudioAiCursor();
          if (cursorEl) {
            _projVec.copy(_vec3B).project(this.camera);
            const rect = this.container.getBoundingClientRect();
            const px = THREE.MathUtils.clamp((_projVec.x * 0.5 + 0.5) * rect.width, 36, Math.max(48, rect.width - 140));
            const py = THREE.MathUtils.clamp((-_projVec.y * 0.5 + 0.5) * rect.height, 48, Math.max(60, rect.height - 84));
            cursorEl.style.transform = `translate3d(${px.toFixed(1)}px, ${py.toFixed(1)}px, 0)`;
            cursorEl.classList.add('is-visible');

            const stageLabels = [
              'AI Architect · Kẻ lưới & Nền móng',
              'AI Architect · Dựng khung & Hệ MEP',
              'AI Architect · Vẽ tường bao & Vách ngăn',
              'AI Architect · Dựng mái & Lam gỗ sồi',
              'AI Architect · Phác thảo vòm & Cửa kính',
              'AI Architect · Bố trí Nội thất & Phòng tắm',
              'AI Architect · Hoàn thiện Cây xanh & Sân vườn',
            ];
            const stNum = activeSketchItem ? activeSketchItem.stage : 0;
            if (this._studioAiCursorTagEl) {
              this._studioAiCursorTagEl.textContent = stageLabels[stNum] || 'AI Architect đang vẽ 3D...';
            }
            const itemKey = activeSketchItem?.mesh?.uuid || `fp-${Math.floor(p * 12)}`;
            const nowMs = performance.now();
            if (itemKey !== this._lastCursorItemKey) {
              this._lastCursorItemKey = itemKey;
              this._cursorPulseUntil = nowMs + 220;
            }
            cursorEl.classList.toggle('is-clicking', nowMs < this._cursorPulseUntil);
          }
        }
      }
      return;
    }

    const totalH = this.houseBounds?.totalH || 9;

    // 1. Grid fade-in (0.0 -> 0.15)
    this.gridHelper.material.opacity = THREE.MathUtils.clamp(p / 0.15, 0.05, 1) * 0.24;

    // 2. Footprint & coordinate nodes (0.1 -> 0.3)
    if (this.footprintLine) {
      this.footprintLine.visible = p >= 0.08;
      this.footprintLine.material.opacity = p < 0.85 ? 0.85 : THREE.MathUtils.lerp(0.85, 0.22, (p - 0.85) / 0.15);
    }
    if (this.coordNodesGroup) {
      this.coordNodesGroup.visible = p >= 0.14 && p < 0.92;
    }

    // 3. Wireframe luminous lines (0.2 -> 0.82)
    const wireOpacity =
      p < 0.2
        ? 0
        : p < 0.45
        ? (p - 0.2) / 0.25
        : p < 0.78
        ? 0.9
        : Math.max(0, 0.9 * (1 - (p - 0.78) / 0.22));
    this.wireframeLines.forEach((ls) => {
      ls.material.opacity = wireOpacity * 0.75;
      ls.visible = wireOpacity > 0.02;
    });

    // 4. Stylus orb tracing edges (0.22 -> 0.65)
    if (p >= 0.2 && p <= 0.68 && this.edgePaths.length >= 2) {
      this.stylusOrb.visible = true;
      const t = ((p - 0.2) / 0.48) * (this.edgePaths.length - 1);
      const idx = Math.min(this.edgePaths.length - 2, Math.floor(t));
      const frac = t - idx;
      this.stylusOrb.position.lerpVectors(this.edgePaths[idx], this.edgePaths[idx + 1], frac);
    } else {
      this.stylusOrb.visible = false;
    }

    // 5. Floor-by-floor solid extrusion (0.42 -> 0.72)
    const numF = this.floorGroups.length || 1;
    this.floorGroups.forEach((fg, i) => {
      const start = 0.4 + (i / numF) * 0.26;
      const localP = THREE.MathUtils.clamp((p - start) / (0.28 / numF), 0.001, 1);
      fg.scale.y = p < 0.38 ? 0.001 : localP;
      fg.visible = p >= 0.38;
    });

    if (this.roofGroup) {
      this.roofGroup.visible = p >= 0.66 && !this.hideRoof;
      this.roofGroup.scale.setScalar(THREE.MathUtils.clamp((p - 0.66) / 0.12, 0.01, 1));
    }

    if (this.cadfabricGlbGroup?.visible && this.glbLoadedReady) {
      this.buildClipPlane.constant =
        p >= 0.88 ? 100 : p < 0.18 ? -0.25 : THREE.MathUtils.lerp(-0.2, totalH + 1.0, (p - 0.18) / 0.7);
    } else {
      this.buildClipPlane.constant = 100;
    }

    // 6. Champagne Scan Plane sweep (0.64 -> 0.88)
    if (p >= 0.64 && p <= 0.88) {
      const sp = (p - 0.64) / 0.24;
      this.scanPlane.visible = true;
      this.scanPlane.position.set(0, sp * (totalH + 1.2), 0);
      this.scanPlane.material.opacity = Math.sin(sp * Math.PI) * 0.78;
    } else if (!this.localScanActive) {
      this.scanPlane.visible = false;
    }

    // 7. Reveal PBR materials smoothly as champagne scan completes (p >= 0.84)
    if (p >= 0.84 && !this._clayRevealed) {
      this._clayRevealed = true;
      if (this._lastState) {
        this._applyMaterials(this._lastState);
        this._applyHighlights(this._lastState);
      }
    }

    // 8. Garden & Gate fade in at final step (0.85 -> 1.0)
    if (this.gardenGroup) this.gardenGroup.visible = p >= 0.84 && this.stageMode !== 7 && this.stageMode !== 8;
    if (this.gateGroup) this.gateGroup.visible = p >= 0.86 && this.stageMode !== 7 && this.stageMode !== 8;
  }

  // ---- Camera & Game-Like Control Helpers ----
  setOrbit360(enabled) {
    this.orbit360 = Boolean(enabled);
    if (this.orbit360) {
      this.stage3AutoRotate = false;
      this.cameraGoalPos = null;
      this.cameraGoalTarget = null;
    }
  }

  setCameraPreset(preset) {
    const bW = this.glbBounds?.size?.x || this.houseBounds?.houseW || 5;
    const bH = this.glbBounds?.size?.y || this.houseBounds?.totalH || 9;
    const bL = this.glbBounds?.size?.z || this.houseBounds?.houseL || 14;
    const maxDim = Math.max(bW, bH, bL);
    const hasSubterranean =
      (this.stageMode === 7 || this.stageMode === 8) && this.concealedViewMode !== 'realistic';
    const h = hasSubterranean ? bH * 0.34 - 0.45 : bH * 0.44;
    const d = Math.max(hasSubterranean ? 21.0 : 18.5, maxDim * (hasSubterranean ? 1.42 : 1.25));

    if (preset === 'orbit360') {
      this.setOrbit360(true);
      return;
    }
    this.orbit360 = false;
    this.stage3AutoRotate = false;
    if (preset === 'front') {
      this.cameraGoalPos = new THREE.Vector3(0, h + 1.6, d);
      this.cameraGoalTarget = new THREE.Vector3(0, h, 0);
    } else if (preset === 'rear') {
      this.cameraGoalPos = new THREE.Vector3(0, h + 2.2, -d);
      this.cameraGoalTarget = new THREE.Vector3(0, h, 0);
    } else if (preset === 'left') {
      this.cameraGoalPos = new THREE.Vector3(-d, h + 2.2, 0.5);
      this.cameraGoalTarget = new THREE.Vector3(0, h, 0);
    } else if (preset === 'right') {
      this.cameraGoalPos = new THREE.Vector3(d, h + 2.2, 0.5);
      this.cameraGoalTarget = new THREE.Vector3(0, h, 0);
    } else if (preset === 'angle') {
      this.cameraGoalPos = new THREE.Vector3(d * 0.78, h + bH * 0.35, d * 0.9);
      this.cameraGoalTarget = new THREE.Vector3(0, h, 0);
    } else if (preset === 'top2d') {
      this.cameraGoalPos = new THREE.Vector3(0.01, Math.max(24, maxDim * 1.45), 0.01);
      this.cameraGoalTarget = new THREE.Vector3(0, 0, 0);
    } else {
      // Overview / Reset
      this.cameraGoalPos = new THREE.Vector3(maxDim * 0.92, bH * 0.72, maxDim * 1.15);
      this.cameraGoalTarget = new THREE.Vector3(0, h, 0);
    }
  }

  setImmediateCamera(pos, target) {
    if (!pos || !target || !this.camera || !this.controls) return;
    this.orbit360 = false;
    this.stage3AutoRotate = false;
    this.camera.position.set(Number(pos.x) || 0, Number(pos.y) || 8, Number(pos.z) || 16);
    this.controls.target.set(Number(target.x) || 0, Number(target.y) || 4, Number(target.z) || 0);
    this.controls.update();
    this.cameraGoalPos = null;
    this.cameraGoalTarget = null;
  }

  zoomBy(factor) {
    _vec3A.subVectors(this.camera.position, this.controls.target);
    const nextLen = THREE.MathUtils.clamp(_vec3A.length() * factor, 6.5, 38);
    _vec3A.setLength(nextLen);
    this.cameraGoalPos = _vec3B.copy(this.controls.target).add(_vec3A).clone();
    this.cameraGoalTarget = this.controls.target.clone();
  }

  rotateStep(angleRad) {
    _vec3A.subVectors(this.camera.position, this.controls.target);
    _vec3A.applyAxisAngle(new THREE.Vector3(0, 1, 0), angleRad);
    this.cameraGoalPos = _vec3B.copy(this.controls.target).add(_vec3A).clone();
    this.cameraGoalTarget = this.controls.target.clone();
  }

  // ---- Walkthrough (first/third-person tour with stairs & lifts) ----
  enterWalkthrough() {
    if (!this.walkthrough) this.walkthrough = new WalkthroughController(this);
    return this.walkthrough.enter();
  }

  exitWalkthrough() {
    this.walkthrough?.exit();
  }

  isWalkthroughActive() {
    return Boolean(this.walkthrough?.active);
  }

  _applyExplodedOffset(v) {
    this.explodedCurrent = v;
    this.floorGroups.forEach((fg, idx) => {
      fg.position.y = fg.userData.baseY + idx * 1.9 * v;
    });
    if (this.roofGroup) {
      this.roofGroup.position.y = this.roofGroup.userData.baseY + this.floorGroups.length * 1.9 * v;
    }
    if (this.cadfabricGlbGroup?.visible) {
      this.cadfabricGlbGroup.traverse((obj) => {
        if (obj.isMesh && obj.userData?.isCfPart) {
          const idx = obj.userData.effStoreyIndex ?? obj.userData.storeyIndex ?? 0;
          obj.position.y = (obj.userData.baseY || 0) + idx * 1.65 * v;
        }
      });
    }
  }

  setNavigationMode(mode) {
    // 'orbit' | 'pan' | 'select'
    if (mode === 'pan') {
      this.controls.mouseButtons.LEFT = THREE.MOUSE.PAN;
      this.controls.enableRotate = true;
    } else {
      this.controls.mouseButtons.LEFT = THREE.MOUSE.ROTATE;
      this.controls.enableRotate = true;
    }
  }

  captureSnapshotDataUrl() {
    this.renderer.render(this.scene, this.camera);
    try {
      return this.renderer.domElement.toDataURL('image/png');
    } catch {
      return null;
    }
  }

  // ---- Interactive 2-Point 3D Distance Measurement API ----
  _computeRealMeters(pA, pB) {
    const sx = this.realScale?.x || 1;
    const sy = this.realScale?.y || 1;
    const sz = this.realScale?.z || 1;
    const dx = (pB.x - pA.x) * sx;
    const dy = (pB.y - pA.y) * sy;
    const dz = (pB.z - pA.z) * sz;
    return Math.sqrt(dx * dx + dy * dy + dz * dz);
  }

  _pick3DMeasurePoint(clientX, clientY) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    _mouse.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    _mouse.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(_mouse, this.camera);

    const targets = this.cadfabricGlbGroup?.visible && this.cfClickableMeshes.length > 0
      ? this.cfClickableMeshes
      : this.clickableMeshes;
    const hits = this.raycaster.intersectObjects(targets, false);
    if (hits.length > 0) {
      // Slight normal offset so markers & lines stay crisp without z-fighting
      const hit = hits[0];
      const pt = hit.point.clone();
      if (hit.face?.normal) {
        const worldNormal = hit.face.normal.clone().transformDirection(hit.object.matrixWorld).normalize();
        pt.addScaledVector(worldNormal, 0.03);
      }
      return pt;
    }

    // Fallback to ground plane y = 0 so yard / footprint corners can also be picked cleanly
    const groundPt = new THREE.Vector3();
    if (this.raycaster.ray.intersectPlane(this._measureGroundPlane, groundPt)) {
      const lim = Math.max(this.houseBounds?.plotW || 8, this.houseBounds?.plotL || 14) * 1.4;
      if (Math.abs(groundPt.x) <= lim && Math.abs(groundPt.z) <= lim) {
        groundPt.y = 0.04;
        return groundPt;
      }
    }
    return null;
  }

  _createMeasureMarker(point, colorHex = 0xf4d9ae, radius = 0.14) {
    const mesh = new THREE.Mesh(
      new THREE.SphereGeometry(radius, 14, 14),
      new THREE.MeshBasicMaterial({ color: colorHex, depthTest: false, transparent: true, opacity: 0.96 })
    );
    mesh.position.copy(point);
    mesh.renderOrder = 30;
    return mesh;
  }

  _rebuildUserMeasureVisuals() {
    this._clearGroup(this.userMeasureGroup);
    this._measurePreviewLine = null;
    this._measureStartDot = null;
    this._measureHoverDot = null;

    // 1. Committed user measurements
    this.measurements.forEach((item) => {
      const lineGeo = new THREE.BufferGeometry().setFromPoints([item.start, item.end]);
      const lineMat = new THREE.LineBasicMaterial({
        color: 0xf4d9ae,
        depthTest: false,
        transparent: true,
        opacity: 0.95,
      });
      const line = new THREE.Line(lineGeo, lineMat);
      line.renderOrder = 28;
      this.userMeasureGroup.add(line);
      this.userMeasureGroup.add(this._createMeasureMarker(item.start, 0xf4d9ae, 0.14));
      this.userMeasureGroup.add(this._createMeasureMarker(item.end, 0xfff3dc, 0.14));
    });

    // 2. Active draft start point & live hover preview segment
    if (this.measureDraftStart) {
      this._measureStartDot = this._createMeasureMarker(this.measureDraftStart, 0xfff3dc, 0.16);
      this.userMeasureGroup.add(this._measureStartDot);

      const hoverEnd = this.measureHoverPoint || this.measureDraftStart;
      const draftGeo = new THREE.BufferGeometry().setFromPoints([this.measureDraftStart, hoverEnd]);
      const draftMat = new THREE.LineBasicMaterial({
        color: 0xffe4b8,
        depthTest: false,
        transparent: true,
        opacity: 0.78,
      });
      this._measurePreviewLine = new THREE.Line(draftGeo, draftMat);
      this._measurePreviewLine.renderOrder = 29;
      this.userMeasureGroup.add(this._measurePreviewLine);

      if (this.measureHoverPoint) {
        this._measureHoverDot = this._createMeasureMarker(this.measureHoverPoint, 0xf4d9ae, 0.12);
        this.userMeasureGroup.add(this._measureHoverDot);
      }
    }
  }

  _emitMeasureChange() {
    if (typeof this.callbacks.onMeasureChange === 'function') {
      this.callbacks.onMeasureChange(this.getMeasurementSummary());
    }
  }

  setMeasureActive(active) {
    this.measureActive = Boolean(active);
    if (!this.measureActive) {
      this.measureDraftStart = null;
      this.measureHoverPoint = null;
      this.measureHoverMeters = null;
      this._rebuildUserMeasureVisuals();
    }
    this.measureGroup.visible = Boolean(this.stage3Active && !this.measureActive);
    this._emitMeasureChange();
  }

  clearMeasurements() {
    this.measurements = [];
    this.measureDraftStart = null;
    this.measureHoverPoint = null;
    this.measureHoverMeters = null;
    this._rebuildUserMeasureVisuals();
    this._emitMeasureChange();
  }

  getMeasurementSummary() {
    const latest = this.measurements.length > 0 ? this.measurements[this.measurements.length - 1] : null;
    return {
      active: this.measureActive,
      hasDraftStart: Boolean(this.measureDraftStart),
      count: this.measurements.length,
      latestMeters: latest ? latest.meters : null,
      draftMeters: this.measureHoverMeters,
    };
  }

  getProjectedMeasurements() {
    const out = [];
    this.measurements.forEach((m) => {
      const mid = { x: 0, y: 0, visible: false };
      this.projectWorldPoint(m.midpoint.x, m.midpoint.y, m.midpoint.z, mid);
      if (mid.visible) {
        out.push({
          id: m.id,
          x: mid.x,
          y: mid.y,
          meters: m.meters,
          isDraft: false,
        });
      }
    });

    if (this.measureActive && this.measureDraftStart && this.measureHoverPoint && this.measureHoverMeters > 0.04) {
      const midPt = this.measureDraftStart.clone().lerp(this.measureHoverPoint, 0.5);
      const mid = { x: 0, y: 0, visible: false };
      this.projectWorldPoint(midPt.x, midPt.y, midPt.z, mid);
      if (mid.visible) {
        out.push({
          id: 'draft-live',
          x: mid.x,
          y: mid.y,
          meters: this.measureHoverMeters,
          isDraft: true,
        });
      }
    }
    return out;
  }

  _bindInteractions() {
    let downX = 0;
    let downY = 0;

    this._onPointerDown = (e) => {
      downX = e.clientX;
      downY = e.clientY;
    };

    this._onPointerUp = (e) => {
      if (this.walkthrough?.active) return;
      if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return;

      // Interactive 2-Point 3D Distance Measurement Mode takes priority over part selection
      if (this.measureActive) {
        const picked = this._pick3DMeasurePoint(e.clientX, e.clientY);
        if (!picked) return;

        if (!this.measureDraftStart) {
          this.measureDraftStart = picked.clone();
          this.measureHoverPoint = picked.clone();
          this.measureHoverMeters = 0;
          this._rebuildUserMeasureVisuals();
          this._emitMeasureChange();
        } else {
          const meters = this._computeRealMeters(this.measureDraftStart, picked);
          if (meters >= 0.03) {
            const start = this.measureDraftStart.clone();
            const end = picked.clone();
            this.measurements.push({
              id: `m-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              start,
              end,
              midpoint: start.clone().lerp(end, 0.5),
              meters,
            });
          }
          this.measureDraftStart = null;
          this.measureHoverPoint = null;
          this.measureHoverMeters = null;
          this._rebuildUserMeasureVisuals();
          this._emitMeasureChange();
        }
        return;
      }

      const rect = this.renderer.domElement.getBoundingClientRect();
      _mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      _mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

      this.raycaster.setFromCamera(_mouse, this.camera);
      const targets = this.cadfabricGlbGroup?.visible && this.cfClickableMeshes.length > 0
      ? this.cfClickableMeshes
      : this.clickableMeshes;
    const hits = this.raycaster.intersectObjects(targets, false);
      if (hits.length > 0) {
        const partId = hits[0].object.userData.partId;
        if (partId && typeof this.callbacks.onPartSelect === 'function') {
          this.selectedPartId = partId;
          if (!this.stage3Active) {
            this.pulsePartScan(partId);
          }
          this.callbacks.onPartSelect(partId);
        }
      } else if (this.stage3Active && typeof this.callbacks.onPartSelect === 'function') {
        this.callbacks.onPartSelect(null);
      }
    };

    // Throttled hover raycast for live 3D Measure rubber-band preview & Stage 03 HUD callout sync
    this._onPointerMove = (e) => {
      if (this.disposed || this.walkthrough?.active) return;

      if (this.measureActive && this.measureDraftStart) {
        const now = performance.now();
        if (now - this._lastHoverRaycastTs < 32) return;
        this._lastHoverRaycastTs = now;
        const hoverPt = this._pick3DMeasurePoint(e.clientX, e.clientY);
        if (hoverPt) {
          this.measureHoverPoint = hoverPt;
          this.measureHoverMeters = this._computeRealMeters(this.measureDraftStart, hoverPt);
          this._rebuildUserMeasureVisuals();
          this._emitMeasureChange();
        }
        return;
      }

      if (!this.stage3Active) return;
      const now = performance.now();
      if (now - this._lastHoverRaycastTs < 50) return;
      this._lastHoverRaycastTs = now;

      const rect = this.renderer.domElement.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      _mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      _mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

      this.raycaster.setFromCamera(_mouse, this.camera);
      const targets = this.cadfabricGlbGroup?.visible && this.cfClickableMeshes.length > 0
      ? this.cfClickableMeshes
      : this.clickableMeshes;
    const hits = this.raycaster.intersectObjects(targets, false);
      const hitPart = hits.length > 0 ? hits[0].object.userData.partId || null : null;
      if (hitPart !== this._lastHoveredPartId) {
        this._lastHoveredPartId = hitPart;
        if (typeof this.callbacks.onPartHover === 'function') {
          this.callbacks.onPartHover(hitPart);
        }
      }
    };

    this._onPointerLeave = () => {
      if (this._lastHoveredPartId !== null) {
        this._lastHoveredPartId = null;
        if (typeof this.callbacks.onPartHover === 'function') {
          this.callbacks.onPartHover(null);
        }
      }
    };

    this.renderer.domElement.addEventListener('pointerdown', this._onPointerDown);
    this.renderer.domElement.addEventListener('pointerup', this._onPointerUp);
    this.renderer.domElement.addEventListener('pointermove', this._onPointerMove);
    this.renderer.domElement.addEventListener('pointerleave', this._onPointerLeave);
  }

  resize() {
    if (this.disposed || !this.container) return;
    const width = Math.max(300, this.container.clientWidth);
    const height = Math.max(240, this.container.clientHeight);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  }

  setPaused(paused) {
    const next = Boolean(paused);
    if (this.paused === next) return;
    this.paused = next;
    if (next) {
      window.cancelAnimationFrame(this.frameId);
      window.clearTimeout(this.frameId);
      this._loopRunning = false;
    } else if (!this.disposed && !this._loopRunning) {
      this._lastTickTs = performance.now();
      this._startLoop();
    }
  }

  _startLoop() {
    if (this._loopRunning || this.disposed || this.paused) return;
    this._loopRunning = true;

    const afterDraw = (cb) => {
      const gl = this.renderer.getContext();
      if (gl && typeof gl.fenceSync === 'function') {
        const sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
        gl.flush();
        const poll = () => {
          if (this.disposed || this.paused) {
            this._loopRunning = false;
            return;
          }
          const st = sync && gl.getSyncParameter(sync, gl.SYNC_STATUS);
          if (st === gl.UNSIGNALED) {
            this.frameId = window.setTimeout(poll, 8);
          } else {
            if (sync) gl.deleteSync(sync);
            this.frameId = window.setTimeout(cb, 75);
          }
        };
        this.frameId = window.setTimeout(poll, 8);
      } else {
        this.frameId = window.setTimeout(cb, 80);
      }
    };

    const tick = () => {
      if (this.disposed || this.paused) {
        this._loopRunning = false;
        return;
      }
      const nowTs = performance.now();
      const dt = Math.min(0.08, Math.max(0.001, (nowTs - this._lastTickTs) / 1000));
      this._lastTickTs = nowTs;

      const walkActive = Boolean(this.walkthrough?.active);

      // Smooth camera preset interpolation
      if (!walkActive && this.cameraGoalPos && this.cameraGoalTarget) {
        const alpha = 1 - Math.exp(-6.5 * dt);
        this.camera.position.lerp(this.cameraGoalPos, alpha);
        this.controls.target.lerp(this.cameraGoalTarget, alpha);
        if (this.camera.position.distanceTo(this.cameraGoalPos) < 0.08) {
          this.cameraGoalPos = null;
          this.cameraGoalTarget = null;
        }
      }

      // Smooth Exploded BIM view damping (Stage 05) — works on both real CadFabric GLB and procedural groups
      if (Math.abs(this.explodedCurrent - this.explodedTarget) > 0.002) {
        this._applyExplodedOffset(THREE.MathUtils.damp(this.explodedCurrent, this.explodedTarget, 6, dt));
      }

      // Section cut plane position
      if (this.sectionCutEnabled) {
        this.sectionClipPlane.constant = THREE.MathUtils.damp(
          this.sectionClipPlane.constant,
          this.sectionCutTarget ?? 0.25,
          8.5,
          dt
        );
      } else {
        this.sectionClipPlane.constant = 100;
      }

      // Ground pulse while waiting for server AI + Blender 3D synthesis
      if (this.awaitingSynthesis && !this.buildAnimActive && !this.localScanActive) {
        const now = performance.now() * 0.003;
        this.scanPlane.visible = true;
        this.scanPlane.position.set(0, 0.14 + Math.sin(now) * 0.08, 0);
        this.scanPlane.material.opacity = 0.42;
      }

      // 10-Step AI Build Animation / Smooth Sovereign GLB Reveal
      if (this.buildAnimActive) {
        const animDt = Math.min(0.036, dt);
        if (this._sovereignBuildMode && !this.glbLoadedReady) {
          this.buildProgress = Math.min(0.04, this.buildProgress);
          this._applyBuildProgressVisuals(this.buildProgress);
        } else {
          this.buildAnimElapsed += animDt * this.buildSpeed;
          this.buildProgress = Math.min(1, this.buildAnimElapsed / this.buildAnimDuration);
          this._applyBuildProgressVisuals(this.buildProgress);
          if (typeof this.onBuildProgress === 'function') {
            this.onBuildProgress(this.buildProgress);
          }
          if (this.buildProgress >= 1) {
            this.buildAnimActive = false;
            this._clayRevealed = true;
            this.buildClipPlane.constant = 100;
            if (this.scanPlane) this.scanPlane.visible = false;
            if (this._sovereignBuildMode) {
              this._resetSovereignAssemblyTransforms();
            }
            if (this._lastState) {
              this._applyMaterials(this._lastState);
              this._applyStageVisibility(this._lastState);
            }
            this._applyBuildProgressVisuals(1);
            if (typeof this.onBuildComplete === 'function') {
              this.onBuildComplete();
            }
          }
        }
      }

      // Localized single-part luminous scan sweep
      if (this.localScanActive && !this.buildAnimActive) {
        this.localScanElapsed += dt;
        const p = Math.min(1, this.localScanElapsed / 0.95);
        const b = this.localScanBounds;
        this.scanPlane.visible = true;
        this.scanPlane.scale.set(b.sizeX / 10, 1, b.sizeZ / 16);
        this.scanPlane.position.set(b.centerX, THREE.MathUtils.lerp(b.minY, b.maxY + 0.15, p), b.centerZ);
        this.scanPlane.material.opacity = Math.sin(p * Math.PI) * 0.72;
        if (p >= 1) {
          this.localScanActive = false;
          this.scanPlane.visible = false;
          const hw = this.houseBounds?.houseW || 5;
          const hl = this.houseBounds?.houseL || 8;
          this.scanPlane.scale.set((hw + 2.4) / 10, 1, (hl + 3.2) / 16);
        }
      }

      // Full 360° turntable in Stage 02/05 OR gentle front-facade ±16° sway in Stage 03
      if (walkActive) {
        this.walkthrough.update(dt);
      } else if (this.orbit360 && !this.cameraGoalPos && !isSoftwareGl) {
        _vec3A.subVectors(this.camera.position, this.controls.target);
        _vec3A.applyAxisAngle(_orbitAxisY, 0.36 * dt);
        this.camera.position.copy(this.controls.target).add(_vec3A);
      } else if (
        this.stage3Active &&
        this.stage3AutoRotate &&
        !this.cameraGoalPos &&
        this._stage3OrbitBasePos &&
        this._stage3OrbitTarget &&
        !isSoftwareGl
      ) {
        this._stage3SwayPhase = (this._stage3SwayPhase || 0) + dt * 0.35;
        const swayAngle = Math.sin(this._stage3SwayPhase) * 0.28;
        _vec3A.subVectors(this._stage3OrbitBasePos, this._stage3OrbitTarget);
        _vec3A.applyAxisAngle(_orbitAxisY, swayAngle);
        this.camera.position.copy(this._stage3OrbitTarget).add(_vec3A);
      }

      if (!walkActive) this.controls.update();
      this.renderer.render(this.scene, this.camera);

      if (
        (this.stage3Active || this.measureActive || this.measurements.length > 0) &&
        typeof this.callbacks.onAfterRender === 'function'
      ) {
        this.callbacks.onAfterRender();
      }

      if (isSoftwareGl) afterDraw(tick);
      else this.frameId = window.requestAnimationFrame(tick);
    };

    tick();
  }

  async loadDecoupledManifest(manifest) {
    if (!this._decoupledGroup) {
      this._decoupledGroup = new THREE.Group();
      this._decoupledGroup.name = 'DecoupledProxyInstances';
      this.scene.add(this._decoupledGroup);
    }
    if (!this._decoupledInstancer) {
      this._decoupledInstancer = new DecoupledAssetInstancer(this._decoupledGroup, {
        gltfLoader: new GLTFLoader(),
      });
    }
    return this._decoupledInstancer.loadManifest(manifest);
  }

  updateDecoupledInstance(instanceId, transform) {
    return this._decoupledInstancer ? this._decoupledInstancer.updateInstanceTransform(instanceId, transform) : false;
  }

  exportDecoupledTransformPatch(opts) {
    return this._decoupledInstancer ? this._decoupledInstancer.exportTransformPatch(opts) : [];
  }

  dispose() {
    this._decoupledInstancer?.clear();
    this._decoupledInstancer = null;
    this.walkthrough?.dispose();
    this.walkthrough = null;
    this.disposed = true;
    this._hideStudioAiCursor();
    if (this._studioAiCursorEl?.parentNode) {
      this._studioAiCursorEl.parentNode.removeChild(this._studioAiCursorEl);
    }
    this._studioAiCursorEl = null;
    this._clearSovereignSketchGroup();
    window.cancelAnimationFrame(this.frameId);
    window.clearTimeout(this.frameId);
    this.resizeObserver?.disconnect();
    this.renderer.domElement.removeEventListener('pointerdown', this._onPointerDown);
    this.renderer.domElement.removeEventListener('pointerup', this._onPointerUp);
    this.renderer.domElement.removeEventListener('pointermove', this._onPointerMove);
    this.renderer.domElement.removeEventListener('pointerleave', this._onPointerLeave);
    this.renderer.domElement.removeEventListener('webglcontextlost', this._onContextLost);
    this.renderer.domElement.removeEventListener('webglcontextrestored', this._onContextRestored);
    this.controls.dispose();
    this._clearGroup(this.rootGroup);
    if (this.structureRoot) this._clearGroup(this.structureRoot);
    if (this.mepRoot) this._clearGroup(this.mepRoot);
    this._clearSovereignSketchGroup?.();
    this._cfGlbModelRoot = null;
    if (this.cadfabricGlbGroup) {
      setCadFabricGlbXray(this.cadfabricGlbGroup, false);
      this._clearGroup(this.cadfabricGlbGroup);
    }
    this._clearGroup(this.gridGroup);
    this._clearGroup(this.measureGroup);
    this._clearGroup(this.userMeasureGroup);
    if (this.budgetScanGroup) this._clearGroup(this.budgetScanGroup);
    if (this._envMaps) {
      Object.values(this._envMaps).forEach((rt) => rt?.dispose());
      this._envMaps = null;
    }
    if (this._bpTexCache) {
      this._bpTexCache.forEach((tex) => tex?.dispose());
      this._bpTexCache.clear();
    }
    this.envRT?.dispose();
    this.renderer.dispose();
  }
}
