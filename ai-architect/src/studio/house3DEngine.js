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
    this.sectionCutEnabled = false;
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
    const bp3d = state.cadfabric?.bundle?.cadModel?.blueprint3d || null;
    const bpSig = bp3d
      ? `bp:${bp3d.archetypeId || ''}:${bp3d.roofSig || ''}:${bp3d.elements?.length || 0}`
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
    this.sectionCutEnabled = Boolean((state.currentStage === 5 && state.bim.sectionCut) || (state.currentStage === 7 && state.studio?.sectionCut));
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
    this._clearGroup(this.measureGroup);
    this.partMeshes.clear();
    this.floorGroups = [];
    this.structuralGroups.clear();
    this.mepGroups.clear();
    this.wireframeLines = [];
    this.edgePaths = [];
    this.clickableMeshes = [];

    const bp3d = state.cadfabric?.bundle?.cadModel?.blueprint3d || null;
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
      this._buildCadFabricStructure(cfModel);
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

  _buildCadFabricStructure(cm, bp = null, foundationOverride = null) {
    const { sw, sl, sxRatio, szRatio, toWorld } = this._makeCadToWorldMapper(cm, bp);
    const addStructMesh = (key, geo, mat) => {
      if (!geo) return;
      const mesh = new THREE.Mesh(geo, mat);
      mesh.userData.partId = `struct:${key}`;
      mesh.renderOrder = 3;
      if (!this.structuralGroups.has(key)) {
        const g = new THREE.Group();
        this.structuralGroups.set(key, g);
        this.structureRoot.add(g);
      }
      this.structuralGroups.get(key).add(mesh);
      this._registerPartMesh(`struct:${key}`, mesh, false);
    };

    const mongMat = new THREE.MeshStandardMaterial({ color: 0xe6c38d, roughness: 0.45, metalness: 0.2 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0xf4d9ae, roughness: 0.38, metalness: 0.25 });
    const beamMat = new THREE.MeshStandardMaterial({ color: 0x9bb7d0, roughness: 0.42, metalness: 0.22 });
    const slabMat = new THREE.MeshStandardMaterial({
      color: 0xadc2d4,
      roughness: 0.5,
      transparent: true,
      opacity: 0.45,
      depthWrite: false,
    });
    const roofStructMat = new THREE.MeshStandardMaterial({
      color: 0xf7f5f0,
      roughness: 0.35,
      metalness: 0.3,
      transparent: true,
      opacity: 0.78,
    });

    // 1. Móng (Footings & piles respecting foundationOverride: 'don' | 'bang' | 'coc')
    const mongGeos = [];
    const padCenters = [];
    (cm.footings || []).forEach((ft) => {
      const [fx, fy, fw, fh] = ft.rectM || [0, 0, 1.0, 0.5];
      const th = ft.thicknessM || 0.6;
      const p = toWorld(fx + fw / 2, fy + fh / 2, (ft.topZM ?? -0.35) - th / 2);
      const effW = foundationOverride === 'don' ? fw * 1.25 : fw;
      const effH = foundationOverride === 'don' ? fh * 1.25 : fh;
      const box = new THREE.BoxGeometry(effW * sxRatio, th, effH * szRatio);
      box.translate(p.x, p.y, p.z);
      mongGeos.push(box);
      padCenters.push(p);

      const usePile =
        foundationOverride === 'coc' ||
        (!foundationOverride && String(ft.foundationType || 'pile_cap').includes('pile'));
      if (usePile) {
        const pile = new THREE.CylinderGeometry(0.16, 0.16, 1.8, 8);
        pile.translate(p.x, p.y - th * 0.5 - 0.9, p.z);
        mongGeos.push(pile);
      }
    });
    if (foundationOverride === 'bang' && padCenters.length >= 2) {
      for (let i = 0; i < padCenters.length; i += 1) {
        for (let j = i + 1; j < padCenters.length; j += 1) {
          const a = padCenters[i];
          const b = padCenters[j];
          if ((Math.abs(a.x - b.x) < 0.25 && a.distanceTo(b) < 7.5) || (Math.abs(a.z - b.z) < 0.25 && a.distanceTo(b) < 7.5)) {
            const g = this._makeSegmentCylinderGeo(a, b, 0.22, 6);
            if (g) mongGeos.push(g);
          }
        }
      }
    }
    addStructMesh('mong', this._mergeNormalizedGeos(mongGeos), mongMat);

    // 2. Cột (Columns + wing exterior columns)
    const colGeos = [];
    (cm.columns || []).forEach((col) => {
      const ch = col.heightM || 3.4;
      const p = toWorld(col.cx || 0, col.cy || 0, (col.elevationM || 0) + ch / 2);
      const box = new THREE.BoxGeometry(Math.max(0.18, col.sx || 0.2), ch, Math.max(0.18, col.sy || 0.25));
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
    addStructMesh('cot', this._mergeNormalizedGeos(colGeos), colMat);

    // 3. Dầm (Beams + wing beams)
    const beamGeos = [];
    (cm.beams || []).forEach((bm) => {
      const bh = bm.h || 0.4;
      const p1 = toWorld(bm.x1 || 0, bm.y1 || 0, (bm.topZM || 3.4) - bh / 2);
      const p2 = toWorld(bm.x2 || 0, bm.y2 || 0, (bm.topZM || 3.4) - bh / 2);
      const len = p1.distanceTo(p2);
      if (len < 0.08) return;
      const dx = p2.x - p1.x;
      const dz = p2.z - p1.z;
      const box = new THREE.BoxGeometry(len, bh, bm.w || 0.2);
      box.rotateY(-Math.atan2(dz, dx));
      box.translate((p1.x + p2.x) * 0.5, p1.y, (p1.z + p2.z) * 0.5);
      beamGeos.push(box);
    });
    addStructMesh('dam', this._mergeNormalizedGeos(beamGeos), beamMat);

    // 4. Sàn & Vì kèo Mái (Slabs & Roof Trusses)
    const roofIds = new Set((cm.storeys || []).filter((s) => s.isRoof).map((s) => s.id));
    const sanGeos = [];
    const maiGeos = [];
    (cm.slabs || []).forEach((slb) => {
      const [rx, ry, rw, rd] = slb.rectM || [0, 0, sw, sl];
      const th = slb.thicknessM || 0.12;
      const p = toWorld(rx + rw / 2, ry + rd / 2, (slb.elevationM || 0) + th / 2);
      const box = new THREE.BoxGeometry(rw * sxRatio, th, rd * szRatio);
      box.translate(p.x, p.y, p.z);
      if (roofIds.has(slb.storeyId)) maiGeos.push(box);
      else sanGeos.push(box);
    });
    (bp?.wingStructure?.roofTrusses || []).forEach((seg) => {
      if (!Array.isArray(seg) || seg.length < 2) return;
      const g = this._makeSegmentCylinderGeo(
        new THREE.Vector3(seg[0][0], seg[0][1], seg[0][2]),
        new THREE.Vector3(seg[1][0], seg[1][1], seg[1][2]),
        0.06,
        6
      );
      if (g) maiGeos.push(g);
    });
    addStructMesh('san', this._mergeNormalizedGeos(sanGeos), slabMat);
    addStructMesh('mai', this._mergeNormalizedGeos(maiGeos), roofStructMat);
  }

  _buildCadFabricMep(cm, bp = null) {
    const { sxRatio, szRatio, toWorld } = this._makeCadToWorldMapper(cm, bp);
    const nonRoof = (cm.storeys || []).filter((s) => !s.isRoof);
    const totalH = nonRoof.reduce((sum, s) => sum + (s.heightM || 3.4), 0) || 14.5;
    const toWorldPt = (pt) => toWorld(pt?.[0] || 0, pt?.[1] || 0, pt?.[2] || 0);

    const ensureMepGroup = (sysId) => {
      if (!this.mepGroups.has(sysId)) {
        const g = new THREE.Group();
        this.mepGroups.set(sysId, g);
        this.mepRoot.add(g);
      }
      return this.mepGroups.get(sysId);
    };
    const addMepObj = (sysId, obj) => {
      if (!obj) return;
      obj.userData.partId = `mep:${sysId}`;
      obj.renderOrder = 4;
      ensureMepGroup(sysId).add(obj);
      this._registerPartMesh(`mep:${sysId}`, obj, false);
    };
    const makeMepMat = (colorHex, extra = {}) =>
      new THREE.MeshStandardMaterial({
        color: colorHex,
        emissive: colorHex,
        emissiveIntensity: 0.42,
        roughness: 0.3,
        metalness: 0.25,
        ...extra,
      });

    const addCylRuns = (sysId, runs, colorHex, fallbackRadius, radiusScale = 0.7) => {
      const geos = [];
      (runs || []).forEach((r) => {
        const radius = Math.max(fallbackRadius, (r.diameterM || fallbackRadius) * radiusScale);
        const g = this._makeSegmentCylinderGeo(toWorldPt(r.startM), toWorldPt(r.endM), radius, 7);
        if (g) geos.push(g);
      });
      const merged = this._mergeNormalizedGeos(geos);
      if (merged) {
        addMepObj(sysId, new THREE.Mesh(merged, makeMepMat(colorHex)));
      }
    };

    const addLineRuns = (sysId, runs, colorHex) => {
      if (!runs || runs.length === 0) return;
      const pts = [];
      runs.forEach((r) => {
        pts.push(toWorldPt(r.startM), toWorldPt(r.endM));
      });
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({ color: colorHex, transparent: true, opacity: 0.92 });
      addMepObj(sysId, new THREE.LineSegments(geo, mat));
    };

    const elecRuns = cm.elecRuns || [];
    const elecDevices = cm.elecDevices || [];
    const mepRuns = cm.mepRuns || [];
    const mepEquip = cm.mepEquipment || [];
    const elvDevices = cm.elecElv?.devices || [];
    const subRuns = cm.subsystemRuns || [];
    const shafts = cm.mepShafts || [];

    // 1. Điện động lực & tủ MSB/DB (electric)
    ensureMepGroup('electric');
    addCylRuns(
      'electric',
      elecRuns.filter((r) => /FEEDER|KITCHEN_3P/i.test(r.circuitType || '')),
      0xf5b942,
      0.032,
      0.7
    );
    addLineRuns(
      'electric',
      elecRuns.filter((r) => r.circuitType === 'POWER'),
      0xf5b942
    );
    const panelGeos = [];
    (cm.elecPanels || []).forEach((ep) => {
      const p = toWorldPt(ep.posM);
      const box = new THREE.BoxGeometry(0.42, 0.56, 0.16);
      box.translate(p.x, p.y, p.z);
      panelGeos.push(box);
    });
    const devElecGeos = [];
    elecDevices
      .filter((d) => /POWER|OUTLET|SWITCH/i.test(d.kind || ''))
      .forEach((d) => {
        const p = toWorldPt(d.posM);
        const box = new THREE.BoxGeometry(0.11, 0.11, 0.11);
        box.translate(p.x, p.y, p.z);
        devElecGeos.push(box);
      });
    const mergedElecEquip = this._mergeNormalizedGeos([...panelGeos, ...devElecGeos]);
    if (mergedElecEquip) {
      addMepObj('electric', new THREE.Mesh(mergedElecEquip, makeMepMat(0xf59e0b, { emissiveIntensity: 0.5 })));
    }

    // 2. Chiếu sáng (lighting)
    ensureMepGroup('lighting');
    addLineRuns(
      'lighting',
      elecRuns.filter((r) => r.circuitType === 'LIGHT'),
      0xfff3c8
    );
    const lightGeos = [];
    elecDevices
      .filter((d) => /LED|DOWNLIGHT|LIGHT/i.test(d.kind || ''))
      .forEach((d) => {
        const p = toWorldPt(d.posM);
        const disc = new THREE.CylinderGeometry(0.09, 0.09, 0.04, 8);
        disc.translate(p.x, p.y, p.z);
        lightGeos.push(disc);
      });
    const mergedLights = this._mergeNormalizedGeos(lightGeos);
    if (mergedLights) {
      addMepObj('lighting', new THREE.Mesh(mergedLights, makeMepMat(0xfff3c8, { emissiveIntensity: 0.6 })));
    }

    // 3. Cấp nước + Bể ngầm + Bồn mái + Bơm + NLMT + Hộp kỹ thuật ướt (waterSupply)
    ensureMepGroup('waterSupply');
    addCylRuns(
      'waterSupply',
      mepRuns.filter((r) => /CW|WATER|BOOST|PUMP/i.test(r.system || '')),
      0x38bdf8,
      0.028,
      0.75
    );
    addCylRuns(
      'waterSupply',
      mepRuns.filter((r) => /\bHW/i.test(r.system || '')),
      0xef4444,
      0.024,
      0.72
    );
    const tankGeos = [];
    const roofTankMetalGeos = [];
    const pumpGeos = [];
    const solarGeos = [];
    mepEquip.forEach((eq) => {
      const k = String(eq.kind || '').toUpperCase();
      const p = toWorldPt(eq.posM);
      const sz = eq.sizeM || [0.6, 0.6, 0.6];
      const bx = Math.max(0.24, (sz[0] || 0.6) * sxRatio);
      const by = Math.max(0.24, sz[2] || 0.6);
      const bz = Math.max(0.24, (sz[1] || 0.6) * szRatio);
      if (k === 'UNDERGROUND_TANK') {
        const g = new THREE.BoxGeometry(bx, by, bz);
        g.translate(p.x, p.y, p.z);
        tankGeos.push(g);
      } else if (k === 'ROOF_TANK') {
        const cyl = new THREE.CylinderGeometry(Math.min(bx, bz) * 0.45, Math.min(bx, bz) * 0.45, by * 0.88, 16);
        cyl.translate(p.x, p.y + 0.05, p.z);
        roofTankMetalGeos.push(cyl);
      } else if (k === 'TRANSFER_PUMP' || k === 'BOOSTER_PUMP') {
        const g = new THREE.CylinderGeometry(0.14, 0.14, 0.28, 12);
        g.rotateZ(Math.PI / 2);
        g.translate(p.x, p.y, p.z);
        pumpGeos.push(g);
      } else if (k === 'SOLAR_HEATER') {
        const drum = new THREE.CylinderGeometry(0.22, 0.22, Math.max(0.9, bx * 0.72), 14);
        drum.rotateZ(Math.PI / 2);
        drum.translate(p.x, p.y + by * 0.25, p.z - bz * 0.22);
        solarGeos.push(drum);
        const panel = new THREE.BoxGeometry(Math.max(0.9, bx * 0.78), 0.09, Math.max(0.7, bz * 0.68));
        panel.rotateX(0.32);
        panel.translate(p.x, p.y - 0.08, p.z + bz * 0.1);
        solarGeos.push(panel);
      } else if (k === 'WATER_HEATER_WC') {
        const g = new THREE.BoxGeometry(bx, by, bz);
        g.translate(p.x, p.y, p.z);
        solarGeos.push(g);
      }
    });
    const mergedTanks = this._mergeNormalizedGeos(tankGeos);
    if (mergedTanks) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedTanks, makeMepMat(0x0284c7, { transparent: true, opacity: 0.72, emissiveIntensity: 0.35 }))
      );
    }
    const mergedRoofTank = this._mergeNormalizedGeos(roofTankMetalGeos);
    if (mergedRoofTank) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(mergedRoofTank, makeMepMat(0x38bdf8, { metalness: 0.55, roughness: 0.25, emissiveIntensity: 0.32 }))
      );
    }
    const mergedPumps = this._mergeNormalizedGeos(pumpGeos);
    if (mergedPumps) {
      addMepObj('waterSupply', new THREE.Mesh(mergedPumps, makeMepMat(0xf59e0b, { emissiveIntensity: 0.55 })));
    }
    const mergedSolar = this._mergeNormalizedGeos(solarGeos);
    if (mergedSolar) {
      addMepObj('waterSupply', new THREE.Mesh(mergedSolar, makeMepMat(0xf97316, { emissiveIntensity: 0.45 })));
    }

    // 3b. Recognizable 3D Sanitary Fixtures (Bồn cầu, Lavabo, Vòi sen, Bồn tắm, Chậu bếp) + Pipe Fittings!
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
        addPart(chromeGeos, new THREE.CylinderGeometry(0.035, 0.035, 0.03, 10), 0, 0.80, -0.18);
      } else if (wf.kind === 'BASIN') {
        addPart(cabinetGeos, new THREE.BoxGeometry(0.58, 0.46, 0.42), 0, 0.54, 0);
        addPart(ceramicGeos, new THREE.BoxGeometry(0.60, 0.12, 0.44), 0, 0.82, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.02, 0.02, 0.22, 8), 0, 0.96, -0.14);
        addPart(chromeGeos, new THREE.BoxGeometry(0.04, 0.03, 0.14), 0, 1.05, -0.08);
      } else if (wf.kind === 'SHOWER') {
        const sw = Math.min(0.88, Math.max(0.72, (wf.sizeM?.[0] || 0.85) * sxRatio));
        const sd = Math.min(0.88, Math.max(0.72, (wf.sizeM?.[1] || 0.85) * szRatio));
        addPart(ceramicGeos, new THREE.BoxGeometry(sw, 0.08, sd), 0, 0.04, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.022, 0.022, 1.05, 8), 0, 1.56, -sd * 0.34);
        addPart(chromeGeos, new THREE.BoxGeometry(0.24, 0.055, 0.07), 0, 1.05, -sd * 0.34);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.14, 0.14, 0.03, 14), 0, 2.08, -sd * 0.08);
        addPart(chromeGeos, new THREE.BoxGeometry(0.03, 0.03, 0.30), 0, 2.09, -sd * 0.20);
        addPart(glassShowerGeos, new THREE.BoxGeometry(0.025, 1.95, sd * 0.92), sw * 0.48, 1.02, 0);
      } else if (wf.kind === 'BATHTUB') {
        addPart(ceramicGeos, new THREE.BoxGeometry(1.55, 0.56, 0.72), 0, 0.28, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.025, 0.025, 0.26, 8), 0, 0.68, -0.28);
      } else if (wf.kind === 'KITCHEN') {
        const kw = Math.min(2.2, Math.max(1.2, (wf.sizeM?.[0] || 1.8) * sxRatio));
        addPart(cabinetGeos, new THREE.BoxGeometry(kw, 0.82, 0.56), 0, 0.41, 0);
        addPart(ceramicGeos, new THREE.BoxGeometry(kw + 0.04, 0.05, 0.60), 0, 0.84, 0);
        addPart(chromeGeos, new THREE.BoxGeometry(0.76, 0.06, 0.44), 0, 0.85, 0);
        addPart(chromeGeos, new THREE.CylinderGeometry(0.022, 0.022, 0.32, 8), 0, 1.02, -0.20);
      }
    });
    const mergedCeramic = this._mergeNormalizedGeos(ceramicGeos);
    if (mergedCeramic) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedCeramic,
          new THREE.MeshStandardMaterial({
            color: 0xf8fafc,
            emissive: 0xe2e8f0,
            emissiveIntensity: 0.32,
            roughness: 0.18,
            metalness: 0.08,
          })
        )
      );
    }
    const mergedChrome = this._mergeNormalizedGeos(chromeGeos);
    if (mergedChrome) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedChrome,
          new THREE.MeshStandardMaterial({
            color: 0xe2e8f0,
            emissive: 0x94a3b8,
            emissiveIntensity: 0.35,
            roughness: 0.18,
            metalness: 0.85,
          })
        )
      );
    }
    const mergedCab = this._mergeNormalizedGeos(cabinetGeos);
    if (mergedCab) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedCab,
          new THREE.MeshStandardMaterial({
            color: 0xcbd5e1,
            emissive: 0x64748b,
            emissiveIntensity: 0.18,
            roughness: 0.55,
            metalness: 0.1,
          })
        )
      );
    }
    const mergedShowerGlass = this._mergeNormalizedGeos(glassShowerGeos);
    if (mergedShowerGlass) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedShowerGlass,
          new THREE.MeshStandardMaterial({
            color: 0xbae6fd,
            emissive: 0x38bdf8,
            emissiveIntensity: 0.15,
            transparent: true,
            opacity: 0.32,
            depthWrite: false,
            roughness: 0.1,
          })
        )
      );
    }

    // 3c. Pipe Elbows / Tees / Valves (visible 3D connectors proving 0mm continuity)
    const cwFitGeos = [];
    const hwFitGeos = [];
    const drainFitGeos = [];
    (cm.mepFittings || []).forEach((ft) => {
      const p = toWorldPt(ft.posM);
      const isValve = /VALVE/i.test(ft.kind || '');
      const rad = isValve ? 0.044 : 0.032;
      const g = new THREE.SphereGeometry(rad, 8, 6);
      g.translate(p.x, p.y, p.z);
      const sys = String(ft.system || '').toUpperCase();
      if (sys.startsWith('HW')) hwFitGeos.push(g);
      else if (/SOIL|GREY|VENT|DRAIN|SEWER/.test(sys)) drainFitGeos.push(g);
      else cwFitGeos.push(g);
    });
    const mCwFit = this._mergeNormalizedGeos(cwFitGeos);
    if (mCwFit) addMepObj('waterSupply', new THREE.Mesh(mCwFit, makeMepMat(0x7dd3fc, { emissiveIntensity: 0.55 })));
    const mHwFit = this._mergeNormalizedGeos(hwFitGeos);
    if (mHwFit) addMepObj('waterSupply', new THREE.Mesh(mHwFit, makeMepMat(0xfca5a5, { emissiveIntensity: 0.55 })));
    const mDrFit = this._mergeNormalizedGeos(drainFitGeos);
    if (mDrFit) addMepObj('waterDrain', new THREE.Mesh(mDrFit, makeMepMat(0xfdba74, { emissiveIntensity: 0.45 })));
    const wetShaftGeos = [];
    shafts
      .filter((sh) => /WET/i.test(sh.id || ''))
      .forEach((sh) => {
        const [rx, ry, rw, rd] = sh.rectM || [0.2, 8.15, 0.55, 0.3];
        const h = totalH + 1.2;
        const p = toWorld(rx + rw / 2, ry + rd / 2, h / 2 - 0.2);
        const box = new THREE.BoxGeometry(rw * sxRatio, h, rd * szRatio);
        box.translate(p.x, p.y, p.z);
        wetShaftGeos.push(box);
      });
    const mergedWetShaft = this._mergeNormalizedGeos(wetShaftGeos);
    if (mergedWetShaft) {
      addMepObj(
        'waterSupply',
        new THREE.Mesh(
          mergedWetShaft,
          makeMepMat(0x38bdf8, { transparent: true, opacity: 0.22, depthWrite: false, emissiveIntensity: 0.25 })
        )
      );
    }

    // 4. Thoát nước + Bể tự hoại 3 ngăn + Hố ga + Tách trục Phân / Xám / Thông hơi (waterDrain)
    ensureMepGroup('waterDrain');
    addCylRuns(
      'waterDrain',
      mepRuns.filter((r) => /SOIL/i.test(r.system || '')),
      0xea580c,
      0.042,
      0.68
    );
    addCylRuns(
      'waterDrain',
      mepRuns.filter((r) => /GREY|DRAIN|GREASE|SEWER|RAIN/i.test(r.system || '') && !/SOIL/i.test(r.system || '')),
      0x34d399,
      0.032,
      0.65
    );
    addCylRuns(
      'waterDrain',
      mepRuns.filter((r) => /VENT/i.test(r.system || '')),
      0xa3e635,
      0.024,
      0.62
    );
    const septicGeos = [];
    mepEquip
      .filter((eq) => eq.kind === 'SEPTIC_TANK' || eq.kind === 'MANHOLE')
      .forEach((eq) => {
        const p = toWorldPt(eq.posM);
        const sz = eq.sizeM || [1.2, 1.0, 1.2];
        const g = new THREE.BoxGeometry(Math.max(0.5, (sz[0] || 1.2) * sxRatio), Math.max(0.5, sz[2] || 1.0), Math.max(0.5, (sz[1] || 1.2) * szRatio));
        g.translate(p.x, p.y, p.z);
        septicGeos.push(g);
      });
    const mergedSeptic = this._mergeNormalizedGeos(septicGeos);
    if (mergedSeptic) {
      addMepObj(
        'waterDrain',
        new THREE.Mesh(mergedSeptic, makeMepMat(0xd97706, { transparent: true, opacity: 0.72, emissiveIntensity: 0.32 }))
      );
    }

    // 5. Điều hòa & Hút khói bếp (hvac)
    ensureMepGroup('hvac');
    const isHvacRun = (r) => /HVAC|EXHAUST/i.test(`${r.system || ''} ${r.subsystemId || ''}`);
    addCylRuns('hvac', subRuns.filter(isHvacRun), 0x38e8d8, 0.055, 0.8);
    const exShaftGeos = [];
    shafts
      .filter((sh) => /EXHAUST|HVAC/i.test(sh.id || ''))
      .forEach((sh) => {
        const [rx, ry, rw, rd] = sh.rectM || [0.2, 15.85, 0.45, 0.45];
        const h = totalH + 1.2;
        const p = toWorld(rx + rw / 2, ry + rd / 2, h / 2 - 0.2);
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
          makeMepMat(0x38e8d8, { transparent: true, opacity: 0.22, depthWrite: false, emissiveIntensity: 0.25 })
        )
      );
    }
    const hvacDevGeos = [];
    elecDevices
      .filter((d) => /AC_|EXHAUST/i.test(d.kind || ''))
      .forEach((d) => {
        const p = toWorldPt(d.posM);
        const box = new THREE.BoxGeometry(0.72, 0.26, 0.24);
        box.translate(p.x, p.y, p.z);
        hvacDevGeos.push(box);
      });
    const mergedHvacDev = this._mergeNormalizedGeos(hvacDevGeos);
    if (mergedHvacDev) {
      addMepObj('hvac', new THREE.Mesh(mergedHvacDev, makeMepMat(0x6ee2e8)));
    }

    // 6. Báo cháy & Điện nhẹ ELV (other)
    ensureMepGroup('other');
    addCylRuns('other', subRuns.filter((r) => !isHvacRun(r)), 0xf97316, 0.028, 0.7);
    const elvGeos = [];
    elvDevices.forEach((edv) => {
      const p = toWorldPt(edv.posM);
      const isRack = edv.kind === 'RACK_SWITCH';
      const g = new THREE.BoxGeometry(isRack ? 0.42 : 0.14, isRack ? 0.52 : 0.08, isRack ? 0.34 : 0.14);
      g.translate(p.x, p.y, p.z);
      elvGeos.push(g);
    });
    const mergedElv = this._mergeNormalizedGeos(elvGeos);
    if (mergedElv) {
      addMepObj('other', new THREE.Mesh(mergedElv, makeMepMat(0xa855f7, { emissiveIntensity: 0.55 })));
    }

    // 7. Extra Multi-Volume Branch Pipes/Conduits (pool, koi pond, rooftop tank, outdoor lighting)
    const wingColors = { waterSupply: 0x38bdf8, waterDrain: 0x34d399, lighting: 0xfff3c8 };
    const wingGeosBySys = { waterSupply: [], waterDrain: [], lighting: [] };
    (bp?.wingMep?.pipes || []).forEach((pipe) => {
      const pts = pipe.pts || [];
      const rad = Number(pipe.radius) || 0.03;
      const sys = wingGeosBySys[pipe.system] ? pipe.system : 'waterSupply';
      for (let i = 0; i < pts.length - 1; i += 1) {
        const g = this._makeSegmentCylinderGeo(
          new THREE.Vector3(pts[i][0], pts[i][1], pts[i][2]),
          new THREE.Vector3(pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]),
          rad,
          6
        );
        if (g) wingGeosBySys[sys].push(g);
      }
    });
    Object.entries(wingGeosBySys).forEach(([sys, geos]) => {
      const merged = this._mergeNormalizedGeos(geos);
      if (merged) {
        ensureMepGroup(sys);
        addMepObj(sys, new THREE.Mesh(merged, makeMepMat(wingColors[sys])));
      }
    });
  }

  _buildStructuralFrame(houseW, houseL, floors, flH, foundationType) {
    const addStructPart = (key, mesh) => {
      mesh.userData.partId = `struct:${key}`;
      if (!this.structuralGroups.has(key)) {
        const g = new THREE.Group();
        this.structuralGroups.set(key, g);
        this.structureRoot.add(g);
      }
      this.structuralGroups.get(key).add(mesh);
      this._registerPartMesh(`struct:${key}`, mesh, false);
    };

    const mongMat = new THREE.MeshStandardMaterial({ color: 0xe6c38d, roughness: 0.45, metalness: 0.2 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0xf4d9ae, roughness: 0.38, metalness: 0.25 });
    const beamMat = new THREE.MeshStandardMaterial({ color: 0xd9e3ec, roughness: 0.42, metalness: 0.22 });
    const slabMat = new THREE.MeshStandardMaterial({
      color: 0xadc2d4,
      roughness: 0.5,
      transparent: true,
      opacity: 0.42,
    });
    const roofStructMat = new THREE.MeshStandardMaterial({ color: 0xf7f5f0, roughness: 0.35, metalness: 0.3 });

    const xs = [-houseW / 2 + 0.22, houseW / 2 - 0.22];
    const zs = [-houseL / 2 + 0.24, 0, houseL / 2 - 0.24];

    // Móng (Foundation pads / strip beams / deep piles)
    if (foundationType === 'coc') {
      xs.forEach((x) =>
        zs.forEach((z) => {
          const cap = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.45, 0.9), mongMat);
          cap.position.set(x, -0.25, z);
          addStructPart('mong', cap);
          const pile = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.16, 1.8, 10), mongMat);
          pile.position.set(x, -1.25, z);
          addStructPart('mong', pile);
        })
      );
    } else if (foundationType === 'don') {
      xs.forEach((x) =>
        zs.forEach((z) => {
          const pad = new THREE.Mesh(new THREE.BoxGeometry(1.05, 0.42, 1.05), mongMat);
          pad.position.set(x, -0.22, z);
          addStructPart('mong', pad);
        })
      );
    } else {
      // Móng băng 2 phương
      xs.forEach((x) => {
        const strip = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.52, houseL + 0.3), mongMat);
        strip.position.set(x, -0.26, 0);
        addStructPart('mong', strip);
      });
      zs.forEach((z) => {
        const tie = new THREE.Mesh(new THREE.BoxGeometry(houseW + 0.2, 0.42, 0.55), mongMat);
        tie.position.set(0, -0.22, z);
        addStructPart('mong', tie);
      });
    }

    // Cột (Columns)
    const totalH = floors * flH;
    xs.forEach((x) =>
      zs.forEach((z) => {
        const col = new THREE.Mesh(new THREE.BoxGeometry(0.28, totalH, 0.32), colMat);
        col.position.set(x, totalH / 2 + 0.14, z);
        addStructPart('cot', col);
      })
    );

    // Dầm & Sàn per floor
    for (let f = 1; f <= floors; f++) {
      const y = f * flH + 0.1;
      zs.forEach((z) => {
        const mainBeam = new THREE.Mesh(new THREE.BoxGeometry(houseW, 0.34, 0.24), beamMat);
        mainBeam.position.set(0, y, z);
        addStructPart('dam', mainBeam);
      });
      xs.forEach((x) => {
        const sideBeam = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.34, houseL), beamMat);
        sideBeam.position.set(x, y, 0);
        addStructPart('dam', sideBeam);
      });

      const floorSlab = new THREE.Mesh(new THREE.BoxGeometry(houseW - 0.1, 0.14, houseL - 0.1), slabMat);
      floorSlab.position.set(0, y + 0.12, 0);
      addStructPart(f === floors ? 'mai' : 'san', floorSlab);
    }

    // Mái kết cấu (Roof perimeter tie beams)
    const roofFrame = new THREE.Mesh(new THREE.BoxGeometry(houseW + 0.2, 0.22, houseL + 0.2), roofStructMat);
    roofFrame.position.set(0, totalH + 0.34, 0);
    addStructPart('mai', roofFrame);

    // Internal concrete stairs
    for (let f = 0; f < floors; f++) {
      const stairRun = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.2, houseL * 0.32), beamMat);
      stairRun.position.set(0.3, f * flH + flH * 0.5, -0.4);
      stairRun.rotation.x = -0.52;
      addStructPart('san', stairRun);
    }
  }

  _buildMepConduits(houseW, houseL, floors, flH) {
    const makeTube = (sysId, pts, colorHex, radius = 0.065) => {
      const curve = new THREE.CatmullRomCurve3(pts, false, 'catmullrom', 0.06);
      const geo = new THREE.TubeGeometry(curve, 36, radius, 8, false);
      const mat = new THREE.MeshStandardMaterial({
        color: colorHex,
        emissive: colorHex,
        emissiveIntensity: 0.45,
        roughness: 0.3,
        metalness: 0.2,
      });
      const mesh = new THREE.Mesh(geo, mat);
      if (!this.mepGroups.has(sysId)) {
        const g = new THREE.Group();
        this.mepGroups.set(sysId, g);
        this.mepRoot.add(g);
      }
      this.mepGroups.get(sysId).add(mesh);
      this._registerPartMesh(`mep:${sysId}`, mesh, false);
    };

    const totalH = floors * flH;
    const xL = -houseW * 0.36;
    const xR = houseW * 0.36;
    const zF = houseL * 0.34;
    const zB = -houseL * 0.34;

    // Điện (Vàng #F4D9AE)
    const elecPts = [new THREE.Vector3(xL, 1.2, zF)];
    for (let f = 0; f < floors; f++) {
      const y = f * flH + 1.4;
      elecPts.push(new THREE.Vector3(xL, y, zF), new THREE.Vector3(xL, y, 0), new THREE.Vector3(xR * 0.7, y, 0));
    }
    makeTube('electric', elecPts, 0xf4d9ae, 0.06);

    // Chiếu sáng (Kem sáng #FFF3C8)
    for (let f = 0; f < floors; f++) {
      const cy = f * flH + flH - 0.35;
      makeTube(
        'lighting',
        [
          new THREE.Vector3(xL, cy, zF * 0.7),
          new THREE.Vector3(0, cy, zF * 0.7),
          new THREE.Vector3(0, cy, zB * 0.7),
        ],
        0xfff3c8,
        0.045
      );
    }

    // Cấp nước (Xanh dương #66B8F2)
    makeTube(
      'waterSupply',
      [
        new THREE.Vector3(xR, 0.3, zB),
        new THREE.Vector3(xR, totalH + 0.5, zB),
        new THREE.Vector3(0.4, totalH + 0.5, zB),
      ],
      0x66b8f2,
      0.075
    );
    for (let f = 0; f < floors; f++) {
      const wy = f * flH + 1.1;
      makeTube(
        'waterSupply',
        [new THREE.Vector3(xR, wy, zB), new THREE.Vector3(xR * 0.3, wy, zB), new THREE.Vector3(xR * 0.3, wy, 0.3)],
        0x66b8f2,
        0.055
      );
    }

    // Thoát nước (Xanh lá #6FD195)
    makeTube(
      'waterDrain',
      [
        new THREE.Vector3(xR - 0.35, totalH + 0.2, zB + 0.3),
        new THREE.Vector3(xR - 0.35, 0.15, zB + 0.3),
        new THREE.Vector3(xR - 0.35, 0.15, houseL / 2 + 0.8),
      ],
      0x6fd195,
      0.095
    );

    // Điều hòa & thông gió (Xanh ngọc #6EE2E8)
    for (let f = 0; f < floors; f++) {
      const ay = f * flH + flH - 0.55;
      makeTube(
        'hvac',
        [
          new THREE.Vector3(0, ay, zF * 0.85),
          new THREE.Vector3(xR * 0.8, ay, zF * 0.5),
          new THREE.Vector3(xR * 0.8, totalH + 0.4, zB * 0.4),
        ],
        0x6ee2e8,
        0.068
      );
    }

    // Hệ thống khác (Cam đồng #E6B88A - LAN / Camera)
    makeTube(
      'other',
      [
        new THREE.Vector3(xL + 0.25, 0.9, zF),
        new THREE.Vector3(xL + 0.25, totalH - 0.4, zF),
        new THREE.Vector3(0, totalH - 0.4, houseL / 2 + 0.15),
      ],
      0xe6b88a,
      0.048
    );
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
    const partMaterials = state.studio?.partMaterials || {};
    const modifiedParts = state.studio?.modifiedParts || {};
    const boqTargets = this._getActiveBoqTargets(state);
    const isXray =
      state.currentStage === 7 ||
      state.currentStage === 8 ||
      (state.currentStage === 9 &&
        (boqTargets.needsStruct || boqTargets.needsMep || boqTargets.needsInteriorXray));
    const isClayTransition = this.buildAnimActive && this.buildProgress < 0.84;

    this.partMeshes.forEach((meshes, partId) => {
      if (partId.startsWith('struct:') || partId.startsWith('mep:')) return;
      const cfg = partMaterials[partId];
      const matDef = cfg ? findMaterialDef(cfg.materialId) : null;
      const userModifiedThis = Boolean(modifiedParts[partId]);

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

    // Apply clipping plane to structural, MEP, and GLB meshes too
    this.structuralGroups.forEach((grp) => {
      grp.traverse((obj) => {
        if (obj.isMesh && obj.material) {
          obj.material.clippingPlanes = this.sectionCutEnabled ? [this.sectionClipPlane] : [];
        }
      });
    });
    this.mepGroups.forEach((grp) => {
      grp.traverse((obj) => {
        if (obj.material) {
          obj.material.clippingPlanes = this.sectionCutEnabled ? [this.sectionClipPlane] : [];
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
      this.clashMarkersGroup.visible = false;
      return;
    }

    const stage = state.currentStage;
    const isStruct = stage === 7;
    const isMep = stage === 8;
    const isBoq = stage === 9;
    const boqTargets = this._getActiveBoqTargets(state);
    const boqNeedsStruct = isBoq && boqTargets.needsStruct;
    const boqNeedsMep = isBoq && boqTargets.needsMep;
    const boqNeedsInterior = isBoq && boqTargets.needsInteriorXray;

    const showRealGlb = Boolean(
      state.cadfabric?.preferGlb &&
        this.activeGlbUrl &&
        this.glbLoadedReady &&
        [2, 3, 5, 7, 8, 9].includes(stage)
    );
    if (this.cadfabricGlbGroup) {
      this.cadfabricGlbGroup.visible = showRealGlb;
      const xrayGlb = showRealGlb && (isStruct || isMep || (isBoq && (boqNeedsStruct || boqNeedsMep || boqNeedsInterior)));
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
          if ((isStruct || isMep) && (pid === 'garden' || pid === 'gateFence')) {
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
      this.gardenGroup.visible = !isStruct && !isMep;
    }
    if (this.gateGroup) {
      this.gateGroup.visible = !isStruct && !isMep;
    }

    // Structural frame visibility
    this.structureRoot.visible = isStruct || boqNeedsStruct;
    if (this.structureRoot.visible) {
      this.structuralGroups.forEach((grp, key) => {
        grp.visible = isStruct
          ? state.structure.visibleLayers[key] !== false
          : boqTargets.set.has(`struct:${key}`);
      });
    }

    // MEP conduits visibility
    this.mepRoot.visible = isMep || boqNeedsMep;
    if (this.mepRoot.visible) {
      this.mepGroups.forEach((grp, sysId) => {
        grp.visible = isMep
          ? state.mep.visibleSystems[sysId] !== false
          : boqTargets.set.has(`mep:${sysId}`);
      });
    }
    this._syncCadFabricClashes(state, isMep);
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
    const h = bH * 0.44;
    const d = Math.max(18.5, maxDim * 1.25);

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
        this.sectionClipPlane.constant = THREE.MathUtils.damp(this.sectionClipPlane.constant, 0.25, 7, dt);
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
