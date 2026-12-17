/**
 * Stage 04 — 3D Isometric Architectural Floorplan Engine (Three.js)
 *
 * Unified single-geometry renderer supporting:
 *  - Default 3D Isometric cutaway view with low walls (1.26m), silver-white architectural
 *    edge outlines, warm champagne wall-base light strips, and deep technical grid
 *  - Auto-landscape horizontal framing for long narrow townhouses (zero ratio distortion)
 *  - Smooth 8-step GPU-friendly progressive floor drawing (no per-frame geometry rebuilds)
 *  - Exact 3D-to-screen projection for geometry-tracked AI Agent cursor & crisp room labels
 *  - Smooth vertical floor lift/drop transition when switching floors
 *  - Whole-House Overview: Stacked 3D Building & Animated Exploded View across all 1..N floors
 */

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { clamp, getOpeningGeometry, round2 } from './floorplanModel.js';

const ROOM_FLOOR_COLORS = {
  living: 0xd8c3a5,
  kitchen: 0xc9c2b8,
  bedroom: 0xd2bfa4,
  master: 0xdac6a8,
  office: 0xc7bfb2,
  worship: 0xd4be9c,
  wc: 0xbac7cf,
  garage: 0x9ea5ae,
  rearyard: 0xa4bc9f,
  balcony: 0x9eb29e,
  corridor: 0xc4c2be,
  laundry: 0xb2b8bf,
};

function disposeObject3D(root) {
  if (!root) return;
  root.traverse((obj) => {
    if (obj.geometry && typeof obj.geometry.dispose === 'function') {
      obj.geometry.dispose();
    }
    if (obj.material) {
      if (Array.isArray(obj.material)) {
        obj.material.forEach((m) => m && typeof m.dispose === 'function' && m.dispose());
      } else if (typeof obj.material.dispose === 'function') {
        obj.material.dispose();
      }
    }
  });
}

function createSoftShadowTexture() {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 256;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(128, 128, 28, 128, 128, 124);
  g.addColorStop(0, 'rgba(6, 9, 14, 0.56)');
  g.addColorStop(0.65, 'rgba(6, 9, 14, 0.22)');
  g.addColorStop(1, 'rgba(6, 9, 14, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export class FloorplanIso3DEngine {
  constructor(mountEl, { onSelectItem, onCameraChange, onFrameProject } = {}) {
    this.mountEl = mountEl;
    this.onSelectItem = onSelectItem || null;
    this.onCameraChange = onCameraChange || null;
    this.onFrameProject = onFrameProject || null;
    this.disposed = false;
    this.rafId = null;
    this.needsRender = false;
    this.animTween = null;
    this.floorLiftAnim = null;
    this.explodeAnim = null;
    this.pickables = [];
    this.currentFp = null;
    this.cutWallHeight = 1.26; // Low architectural cutaway wall height for clear interior sightlines
    this.landscapeRotated = false;
    this.lastScopeKey = '';
    this.buildProgress = 1; // 0..1 progressive build state
    this.activeFloorRefs = null;
    this.overviewFloorGroups = [];
    this.currentExplodeFactor = 0; // 0 = stacked, 1 = exploded

    const rect = mountEl.getBoundingClientRect();
    const w = Math.max(320, rect.width || 640);
    const h = Math.max(260, rect.height || 480);

    this.scene = new THREE.Scene();

    this.camera = new THREE.PerspectiveCamera(34, w / h, 0.1, 180);
    this.camera.position.set(11, 13.5, 13);

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    });

    const gl = this.renderer.getContext();
    const dbg = gl?.getExtension?.('WEBGL_debug_renderer_info');
    const rendererStr = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || '') : '';
    this.isSoftwareGl = /SwiftShader|llvmpipe|Software|Mesa/i.test(rendererStr);

    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.isSoftwareGl ? 1 : 2));
    this.renderer.setSize(w, h);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.1;
    this.renderer.shadowMap.enabled = !this.isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.renderer.domElement.style.display = 'block';
    mountEl.innerHTML = '';
    mountEl.appendChild(this.renderer.domElement);

    // Environment IBL
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envRenderTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
    this.scene.environment = this.envRenderTarget.texture;
    this.scene.environmentIntensity = 0.68;
    pmrem.dispose();

    // Warm Architectural Studio Lighting (Champagne key + cool slate fill + subtle rim)
    const hemi = new THREE.HemisphereLight(0xf8f1e4, 0x242b38, 0.92);
    this.scene.add(hemi);

    this.keyLight = new THREE.DirectionalLight(0xfff1dc, 1.55);
    this.keyLight.position.set(12, 20, 11);
    if (!this.isSoftwareGl) {
      this.keyLight.castShadow = true;
      this.keyLight.shadow.mapSize.set(1024, 1024);
      this.keyLight.shadow.camera.near = 2;
      this.keyLight.shadow.camera.far = 55;
      this.keyLight.shadow.camera.left = -18;
      this.keyLight.shadow.camera.right = 18;
      this.keyLight.shadow.camera.top = 18;
      this.keyLight.shadow.camera.bottom = -18;
      this.keyLight.shadow.bias = -0.0006;
    }
    this.scene.add(this.keyLight);

    const rimLight = new THREE.DirectionalLight(0xc8dcf8, 0.56);
    rimLight.position.set(-12, 10, -10);
    this.scene.add(rimLight);

    const champagneAccentLight = new THREE.PointLight(0xe5c692, 0.85, 28, 1.6);
    champagneAccentLight.position.set(0, 3.2, 0);
    this.scene.add(champagneAccentLight);

    // Controls
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.09;
    this.controls.minDistance = 4.2;
    this.controls.maxDistance = 54;
    this.controls.maxPolarAngle = Math.PI * 0.475;
    this.controls.minPolarAngle = 0.05;
    this.controls.addEventListener('change', () => {
      this.emitCameraOrientation();
      this.requestRender();
    });

    // Root orientation group (auto-rotates long narrow townhouses horizontally to maximize viewport usage)
    this.orientationGroup = new THREE.Group();
    this.scene.add(this.orientationGroup);

    this.floorplanGroup = new THREE.Group();
    this.orientationGroup.add(this.floorplanGroup);

    this.gridGroup = new THREE.Group();
    this.orientationGroup.add(this.gridGroup);

    this.shadowTex = createSoftShadowTexture();

    // Pointer click raycasting
    this.raycaster = new THREE.Raycaster();
    this.pointerDownPos = null;
    this._onPointerDown = (e) => {
      this.pointerDownPos = { x: e.clientX, y: e.clientY };
    };
    this._onPointerUp = (e) => {
      if (!this.pointerDownPos) return;
      const dist = Math.hypot(e.clientX - this.pointerDownPos.x, e.clientY - this.pointerDownPos.y);
      this.pointerDownPos = null;
      if (dist > 6) return;
      this.handleCanvasClick(e);
    };
    this.renderer.domElement.addEventListener('pointerdown', this._onPointerDown);
    this.renderer.domElement.addEventListener('pointerup', this._onPointerUp);

    if (typeof ResizeObserver !== 'undefined') {
      this.resizeObserver = new ResizeObserver(() => this.resize());
      this.resizeObserver.observe(mountEl);
    }

    this.hasFramedOnce = false;
    this.requestRender();
  }

  emitCameraOrientation() {
    if (!this.onCameraChange) return;
    const offset = this.camera.position.clone().sub(this.controls.target);
    const sph = new THREE.Spherical().setFromVector3(offset);
    this.onCameraChange({
      azimuthDeg: (sph.theta * 180) / Math.PI,
      polarDeg: (sph.phi * 180) / Math.PI,
    });
  }

  handleCanvasClick(event) {
    if (!this.onSelectItem || this.pickables.length === 0) return;
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1
    );
    this.raycaster.setFromCamera(ndc, this.camera);
    const hits = this.raycaster.intersectObjects(this.pickables, true);
    if (hits.length > 0) {
      let obj = hits[0].object;
      while (obj && !obj.userData?.fpItem) {
        obj = obj.parent;
      }
      if (obj?.userData?.fpItem) {
        this.onSelectItem(obj.userData.fpItem);
        return;
      }
    }
    this.onSelectItem(null);
  }

  /**
   * Projects a model-space point (mx, my in meters, elevY in meters) to mountEl-relative screen pixels.
   * Respects auto-landscape orientation and active camera projection!
   */
  projectModelPointToScreen(mx, my, elevY = 0.25) {
    const fp = this.currentFp;
    if (!fp || !this.mountEl) return { x: 120, y: 120, visible: false };
    const W = fp.buildingWidth || 5;
    const L = fp.buildingLength || 15;
    const localPt = new THREE.Vector3(mx - W / 2, elevY, my - L / 2);
    this.orientationGroup.updateMatrixWorld(true);
    localPt.applyMatrix4(this.floorplanGroup.matrixWorld);
    localPt.project(this.camera);

    const rect = this.mountEl.getBoundingClientRect();
    return {
      x: (localPt.x * 0.5 + 0.5) * rect.width,
      y: (-localPt.y * 0.5 + 0.5) * rect.height,
      visible: localPt.z >= -1 && localPt.z <= 1,
    };
  }

  /**
   * Projects either active-floor room labels or overview floor level badges onto 2D screen space.
   */
  getProjectedLabels() {
    const fp = this.currentFp;
    if (!fp || !this.mountEl) return { roomLabels: [], floorBadges: [] };
    const W = fp.buildingWidth || 5;
    const L = fp.buildingLength || 15;

    if (fp.displayScope === 'overview') {
      const floorBadges = this.overviewFloorGroups.map((entry) => {
        const pt = this.projectModelPointToScreen(0, L * 0.5, entry.group.position.y + 0.55);
        return {
          floorNumber: entry.floorNumber,
          name: entry.name,
          area: round2(W * L),
          x: pt.x,
          y: pt.y,
          visible: pt.visible,
        };
      });
      return { roomLabels: [], floorBadges };
    }

    const activeFloor = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
    if (!activeFloor) return { roomLabels: [], floorBadges: [] };

    const roomLabels = activeFloor.rooms.map((r) => {
      const pt = this.projectModelPointToScreen(r.x + r.w / 2, r.y + r.h / 2, 0.25);
      return {
        id: r.id,
        name: r.name,
        w: round2(r.w),
        h: round2(r.h),
        area: round2(r.w * r.h),
        isSelected: fp.selectedItem?.type === 'room' && fp.selectedItem?.id === r.id,
        x: pt.x,
        y: pt.y,
        visible: pt.visible,
      };
    });
    return { roomLabels, floorBadges: [] };
  }

  /**
   * Builds a complete cutaway 3D floor group for any floor object (reused by both Single Floor & Overview!).
   */
  buildSingleFloorGroup(fp, floor, { isOverview = false, includeSelection = true } = {}) {
    const W = fp.buildingWidth || 5;
    const L = fp.buildingLength || 15;
    const halfW = W / 2;
    const halfL = L / 2;
    const layers = fp.layers || {};
    const selected = includeSelection ? fp.selectedItem : null;

    const to3DX = (x) => x - halfW;
    const to3DZ = (y) => y - halfL;

    const root = new THREE.Group();
    const boundaryGroup = new THREE.Group();
    const slabGroup = new THREE.Group();
    const roomPadsGroup = new THREE.Group();
    const extWallGroup = new THREE.Group();
    const intWallGroup = new THREE.Group();
    const baseGlowGroup = new THREE.Group();
    const openingsGroup = new THREE.Group();
    const stairsGroup = new THREE.Group();
    const shaftsGroup = new THREE.Group();
    const furnitureGroup = new THREE.Group();

    root.add(
      boundaryGroup,
      slabGroup,
      roomPadsGroup,
      baseGlowGroup,
      extWallGroup,
      intWallGroup,
      openingsGroup,
      stairsGroup,
      shaftsGroup,
      furnitureGroup
    );

    const floorItemRef = (item) =>
      isOverview ? { ...item, floorNumber: floor.floorNumber } : item;

    // 1. Building boundary outline & dimension ticks (Silver-white & Champagne)
    if (layers.boundary?.visible !== false) {
      const bPts = [
        new THREE.Vector3(-halfW - 0.16, 0.02, -halfL - 0.16),
        new THREE.Vector3(halfW + 0.16, 0.02, -halfL - 0.16),
        new THREE.Vector3(halfW + 0.16, 0.02, halfL + 0.16),
        new THREE.Vector3(-halfW - 0.16, 0.02, halfL + 0.16),
        new THREE.Vector3(-halfW - 0.16, 0.02, -halfL - 0.16),
      ];
      const bLine = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(bPts),
        new THREE.LineBasicMaterial({ color: 0xe5c692, transparent: true, opacity: isOverview ? 0.36 : 0.68 })
      );
      boundaryGroup.add(bLine);
    }

    // 2. Structural Floor Slab Plinth with crisp silver-white rim
    const slabMat = new THREE.MeshStandardMaterial({
      color: 0x262c38,
      roughness: 0.8,
      metalness: 0.16,
    });
    const slabGeo = new THREE.BoxGeometry(W + 0.24, 0.14, L + 0.24);
    const slab = new THREE.Mesh(slabGeo, slabMat);
    slab.position.set(0, -0.07, 0);
    slab.receiveShadow = true;
    if (isOverview) {
      slab.userData.fpItem = { type: 'floor-jump', floorNumber: floor.floorNumber };
      this.pickables.push(slab);
    }
    slabGroup.add(slab);

    const slabEdges = new THREE.LineSegments(
      new THREE.EdgesGeometry(slabGeo),
      new THREE.LineBasicMaterial({ color: 0xcbd5e1, transparent: true, opacity: 0.35 })
    );
    slabEdges.position.copy(slab.position);
    slabGroup.add(slabEdges);

    // 3. Room Floor Pads
    if (layers.overall?.visible !== false) {
      floor.rooms.forEach((r) => {
        const isSel = selected?.type === 'room' && selected?.id === r.id;
        const baseColor = ROOM_FLOOR_COLORS[r.kind] || 0xcfc4b4;
        const mat = new THREE.MeshStandardMaterial({
          color: isSel ? 0x9fd8f8 : baseColor,
          roughness: r.kind === 'wc' ? 0.35 : 0.72,
          metalness: 0.05,
        });
        let pad;
        if (Array.isArray(r.polygon) && r.polygon.length >= 3) {
          const shape = new THREE.Shape();
          r.polygon.forEach(([px, py], pIdx) => {
            const sx = to3DX(px);
            const sy = -to3DZ(py);
            if (pIdx === 0) shape.moveTo(sx, sy);
            else shape.lineTo(sx, sy);
          });
          shape.closePath();
          const padGeo = new THREE.ExtrudeGeometry(shape, { depth: 0.03, bevelEnabled: false });
          pad = new THREE.Mesh(padGeo, mat);
          pad.rotation.x = -Math.PI / 2;
          pad.position.set(0, 0.001, 0);
        } else {
          pad = new THREE.Mesh(
            new THREE.BoxGeometry(Math.max(0.1, r.w - 0.04), 0.03, Math.max(0.1, r.h - 0.04)),
            mat
          );
          pad.position.set(to3DX(r.x + r.w / 2), 0.015, to3DZ(r.y + r.h / 2));
        }
        pad.receiveShadow = true;
        pad.userData.fpItem = floorItemRef({ type: 'room', id: r.id });
        roomPadsGroup.add(pad);
        this.pickables.push(pad);

        if (isSel) {
          const edgeGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(r.w, 0.1, r.h));
          const wire = new THREE.LineSegments(
            edgeGeo,
            new THREE.LineBasicMaterial({ color: 0x7dd3fc })
          );
          wire.position.set(to3DX(r.x + r.w / 2), 0.06, to3DZ(r.y + r.h / 2));
          roomPadsGroup.add(wire);

          // 4 Corner Control Nodes in 3D when room is selected
          const cornerMat = new THREE.MeshBasicMaterial({ color: 0x7dd3fc });
          [
            [r.x, r.y],
            [r.x + r.w, r.y],
            [r.x + r.w, r.y + r.h],
            [r.x, r.y + r.h],
          ].forEach(([cx, cy]) => {
            const node = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.16, 0.16), cornerMat);
            node.position.set(to3DX(cx), 0.14, to3DZ(cy));
            roomPadsGroup.add(node);
          });
        }
      });
    }

    // 4. Cutaway Walls with Silver-White Edges + Warm Champagne Base Light Strip
    if (layers.walls?.visible !== false) {
      const extWallMat = new THREE.MeshStandardMaterial({ color: 0xebe6de, roughness: 0.62, metalness: 0.06 });
      const intWallMat = new THREE.MeshStandardMaterial({ color: 0xdfd9ce, roughness: 0.68, metalness: 0.04 });
      const capMat = new THREE.MeshStandardMaterial({ color: 0x3b4252, roughness: 0.48, metalness: 0.28 });
      const selWallMat = new THREE.MeshStandardMaterial({ color: 0xe5c692, roughness: 0.4, metalness: 0.25 });
      const silverEdgeMat = new THREE.LineBasicMaterial({ color: 0xe6eef8, transparent: true, opacity: 0.58 });
      const champagneBaseMat = new THREE.MeshBasicMaterial({ color: 0xe5c692, transparent: true, opacity: 0.52 });

      const cutH = this.cutWallHeight;

      floor.walls.forEach((wall) => {
        const dx = wall.x2 - wall.x1;
        const dy = wall.y2 - wall.y1;
        const len = Math.hypot(dx, dy);
        if (len < 0.08) return;

        const angle = Math.atan2(dy, dx);
        const wallOpenings =
          layers.openings?.visible !== false
            ? floor.openings
                .filter((o) => o.wallId === wall.id)
                .map((o) => {
                  const centerDist = clamp(o.offsetT, 0.06, 0.94) * len;
                  const half = Math.min(o.width / 2, len * 0.44);
                  return {
                    opening: o,
                    start: Math.max(0.04, centerDist - half),
                    end: Math.min(len - 0.04, centerDist + half),
                  };
                })
                .sort((a, b) => a.start - b.start)
            : [];

        const isSelWall = selected?.type === 'wall' && selected?.id === wall.id;
        const wallMat = isSelWall ? selWallMat : wall.isExterior ? extWallMat : intWallMat;

        const wallGroup = new THREE.Group();
        wallGroup.position.set(to3DX(wall.x1), 0, to3DZ(wall.y1));
        wallGroup.rotation.y = -angle;
        wallGroup.userData.fpItem = floorItemRef({ type: 'wall', id: wall.id });

        // Champagne warm base light trim along wall foot
        const glowStrip = new THREE.Mesh(
          new THREE.BoxGeometry(len, 0.035, wall.thickness + 0.038),
          champagneBaseMat
        );
        glowStrip.position.set(len / 2, 0.025, 0);
        const glowHolder = new THREE.Group();
        glowHolder.position.copy(wallGroup.position);
        glowHolder.rotation.y = wallGroup.rotation.y;
        glowHolder.add(glowStrip);
        baseGlowGroup.add(glowHolder);

        let cursor = 0;
        const addSolidSegment = (s0, s1, yBottom = 0, segH = cutH, addCap = true) => {
          const segLen = s1 - s0;
          if (segLen < 0.03 || segH < 0.03) return;
          const segGeo = new THREE.BoxGeometry(segLen, segH, wall.thickness);
          const mesh = new THREE.Mesh(segGeo, wallMat);
          mesh.position.set(s0 + segLen / 2, yBottom + segH / 2, 0);
          mesh.castShadow = !this.isSoftwareGl && !isOverview;
          mesh.receiveShadow = true;
          mesh.userData.fpItem = floorItemRef({ type: 'wall', id: wall.id });
          wallGroup.add(mesh);
          this.pickables.push(mesh);

          // Crisp silver-white architectural edge outline
          const edge = new THREE.LineSegments(new THREE.EdgesGeometry(segGeo), silverEdgeMat);
          edge.position.copy(mesh.position);
          wallGroup.add(edge);

          if (addCap && Math.abs(yBottom + segH - cutH) < 0.02) {
            const cap = new THREE.Mesh(new THREE.BoxGeometry(segLen + 0.005, 0.03, wall.thickness + 0.01), capMat);
            cap.position.set(s0 + segLen / 2, cutH + 0.014, 0);
            wallGroup.add(cap);
          }
        };

        wallOpenings.forEach((seg) => {
          if (seg.start > cursor + 0.02) {
            addSolidSegment(cursor, seg.start, 0, cutH, true);
          }
          if (seg.opening.kind === 'window') {
            const sillH = clamp((seg.opening.sillHeight || 0.9) * 0.55, 0.3, 0.56);
            addSolidSegment(seg.start, seg.end, 0, sillH, false);
            const winTop = sillH + Number(seg.opening.height || 1.4);
            if (cutH > winTop + 0.05) {
              addSolidSegment(seg.start, seg.end, winTop, cutH - winTop, true);
            }
          } else {
            const doorTop = Number(seg.opening.height || 2.2);
            if (cutH > doorTop + 0.05) {
              addSolidSegment(seg.start, seg.end, doorTop, cutH - doorTop, true);
            }
          }
          cursor = Math.max(cursor, seg.end);
        });

        if (cursor < len - 0.02) {
          addSolidSegment(cursor, len, 0, cutH, true);
        }

        if (wall.isExterior) extWallGroup.add(wallGroup);
        else intWallGroup.add(wallGroup);
      });
    }

    // 5. Doors & Windows
    if (layers.openings?.visible !== false) {
      const frameMat = new THREE.MeshStandardMaterial({ color: 0x3b352d, roughness: 0.4, metalness: 0.55 });
      const selFrameMat = new THREE.MeshStandardMaterial({ color: 0x7dd3fc, roughness: 0.3, metalness: 0.35 });
      const woodDoorMat = new THREE.MeshStandardMaterial({ color: 0x9b744d, roughness: 0.52, metalness: 0.08 });
      const glassMat = new THREE.MeshPhysicalMaterial({
        color: 0xaad8f5,
        roughness: 0.12,
        metalness: 0.08,
        transparent: true,
        opacity: 0.46,
      });

      floor.openings.forEach((op) => {
        const geom = getOpeningGeometry(op, floor.walls);
        if (!geom) return;
        const isSel = selected?.type === 'opening' && selected?.id === op.id;
        const fMat = isSel ? selFrameMat : frameMat;
        const group = new THREE.Group();
        group.position.set(to3DX(geom.cx), 0, to3DZ(geom.cy));
        group.rotation.y = -geom.angleRad;
        group.userData.fpItem = floorItemRef({ type: 'opening', id: op.id });

        const w = Math.min(op.width, geom.len - 0.1);
        const t = geom.thickness + 0.03;

        if (op.kind === 'window') {
          const sillH = clamp((op.sillHeight || 0.9) * 0.55, 0.3, 0.56);
          const winH = Math.max(0.38, this.cutWallHeight - sillH - 0.05);
          const glass = new THREE.Mesh(new THREE.BoxGeometry(w - 0.08, winH, 0.04), glassMat);
          glass.position.set(0, sillH + winH / 2, 0);
          glass.userData.fpItem = floorItemRef({ type: 'opening', id: op.id });
          group.add(glass);

          const sill = new THREE.Mesh(new THREE.BoxGeometry(w + 0.04, 0.045, t + 0.04), fMat);
          sill.position.set(0, sillH + 0.02, 0);
          group.add(sill);

          const mullionL = new THREE.Mesh(new THREE.BoxGeometry(0.045, winH, t), fMat);
          mullionL.position.set(-w / 2 + 0.022, sillH + winH / 2, 0);
          group.add(mullionL);

          const mullionR = new THREE.Mesh(new THREE.BoxGeometry(0.045, winH, t), fMat);
          mullionR.position.set(w / 2 - 0.022, sillH + winH / 2, 0);
          group.add(mullionR);
        } else {
          const doorH = this.cutWallHeight - 0.04;
          const jambL = new THREE.Mesh(new THREE.BoxGeometry(0.055, doorH, t), fMat);
          jambL.position.set(-w / 2 + 0.028, doorH / 2, 0);
          group.add(jambL);

          const jambR = new THREE.Mesh(new THREE.BoxGeometry(0.055, doorH, t), fMat);
          jambR.position.set(w / 2 - 0.028, doorH / 2, 0);
          group.add(jambR);

          if (op.variant === 'sliding' || op.variant === 'glass') {
            const pane = new THREE.Mesh(new THREE.BoxGeometry(w - 0.1, doorH - 0.04, 0.045), glassMat);
            pane.position.set(0, doorH / 2, 0);
            pane.userData.fpItem = floorItemRef({ type: 'opening', id: op.id });
            group.add(pane);
          } else {
            const leafW = op.variant === 'double' ? (w - 0.1) / 2 : w - 0.1;
            const swingSign = (op.swingSide || 1) >= 0 ? 1 : -1;
            const leafPivot = new THREE.Group();
            leafPivot.position.set(op.hinge === 'right' ? w / 2 - 0.05 : -w / 2 + 0.05, 0, 0);
            leafPivot.rotation.y = (op.hinge === 'right' ? -1 : 1) * swingSign * 0.62;
            const leaf = new THREE.Mesh(new THREE.BoxGeometry(leafW, doorH - 0.04, 0.045), isSel ? selFrameMat : woodDoorMat);
            leaf.position.set(op.hinge === 'right' ? -leafW / 2 : leafW / 2, doorH / 2, 0);
            leaf.userData.fpItem = floorItemRef({ type: 'opening', id: op.id });
            leafPivot.add(leaf);
            group.add(leafPivot);
          }
        }

        openingsGroup.add(group);
        this.pickables.push(group);
      });
    }

    // 6. Staircases
    if (layers.stairs?.visible !== false) {
      const treadMat = new THREE.MeshStandardMaterial({ color: 0xc29e74, roughness: 0.52, metalness: 0.08 });
      const railMat = new THREE.MeshStandardMaterial({ color: 0xe5c692, roughness: 0.28, metalness: 0.72 });
      const selStairMat = new THREE.MeshStandardMaterial({ color: 0x7dd3fc, roughness: 0.4, metalness: 0.25 });

      floor.stairs.forEach((st) => {
        const isSel = selected?.type === 'stair' && selected?.id === st.id;
        const stGroup = new THREE.Group();
        stGroup.position.set(to3DX(st.x + st.w / 2), 0.03, to3DZ(st.y + st.h / 2));
        stGroup.rotation.y = -((st.rotation || 0) * Math.PI) / 180;
        stGroup.userData.fpItem = floorItemRef({ type: 'stair', id: st.id });

        const mat = isSel ? selStairMat : treadMat;
        const steps = st.variant === 'spiral' ? 12 : 9;

        if (st.variant === 'spiral') {
          const r = Math.min(st.w, st.h) * 0.46;
          const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 1.22, 14), railMat);
          pole.position.y = 0.61;
          stGroup.add(pole);
          for (let i = 0; i < steps; i += 1) {
            const ang = (i / steps) * Math.PI * 1.75;
            const stepMesh = new THREE.Mesh(new THREE.BoxGeometry(r, 0.055, 0.25), mat);
            stepMesh.position.set(Math.cos(ang) * (r * 0.48), 0.1 + i * 0.095, Math.sin(ang) * (r * 0.48));
            stepMesh.rotation.y = -ang;
            stGroup.add(stepMesh);
          }
        } else if (st.variant === 'u-shape') {
          const halfRun = st.w * 0.46;
          const runSteps = 6;
          const stepDepth = (st.h - 0.62) / runSteps;
          for (let i = 0; i < runSteps; i += 1) {
            const h1 = 0.09 + i * 0.085;
            const m1 = new THREE.Mesh(new THREE.BoxGeometry(halfRun, h1, stepDepth * 0.94), mat);
            m1.position.set(-st.w * 0.24, h1 / 2, st.h / 2 - 0.2 - i * stepDepth);
            stGroup.add(m1);

            const h2 = 0.64 + i * 0.085;
            const m2 = new THREE.Mesh(new THREE.BoxGeometry(halfRun, h2, stepDepth * 0.94), mat);
            m2.position.set(st.w * 0.24, h2 / 2, -st.h / 2 + 0.62 + i * stepDepth);
            stGroup.add(m2);
          }
          const landing = new THREE.Mesh(new THREE.BoxGeometry(st.w - 0.08, 0.6, 0.6), mat);
          landing.position.set(0, 0.3, -st.h / 2 + 0.31);
          stGroup.add(landing);
        } else {
          const stepDepth = st.h / steps;
          for (let i = 0; i < steps; i += 1) {
            const hStep = 0.1 + i * 0.1;
            const mesh = new THREE.Mesh(new THREE.BoxGeometry(st.w - 0.08, hStep, stepDepth * 0.94), mat);
            mesh.position.set(0, hStep / 2, st.h / 2 - stepDepth * (i + 0.5));
            stGroup.add(mesh);
          }
        }

        const rail = new THREE.Mesh(new THREE.BoxGeometry(0.038, 0.038, st.h * 0.8), railMat);
        rail.position.set(-st.w * 0.46, 0.82, 0);
        rail.rotation.x = 0.26;
        stGroup.add(rail);

        stairsGroup.add(stGroup);
        this.pickables.push(stGroup);
      });
    }

    // 7. Technical Shafts
    if (layers.shafts?.visible !== false) {
      const shaftMat = new THREE.MeshStandardMaterial({ color: 0x454e5e, roughness: 0.6, metalness: 0.35 });
      floor.shafts.forEach((sh) => {
        const box = new THREE.Mesh(new THREE.BoxGeometry(sh.w, this.cutWallHeight, sh.h), shaftMat);
        box.position.set(to3DX(sh.x + sh.w / 2), this.cutWallHeight / 2, to3DZ(sh.y + sh.h / 2));
        box.userData.fpItem = floorItemRef({ type: 'shaft', id: sh.id });
        shaftsGroup.add(box);
        this.pickables.push(box);
      });
      // Synchronized Skylight (Giếng trời) glass atrium frame
      const skyFrameMat = new THREE.MeshStandardMaterial({ color: 0x3b4252, roughness: 0.4, metalness: 0.5 });
      const skyGlassMat = new THREE.MeshPhysicalMaterial({
        color: 0xd9f2ff,
        roughness: 0.1,
        metalness: 0.05,
        transparent: true,
        opacity: 0.34,
      });
      (floor.skylights || []).forEach((sk) => {
        const skGroup = new THREE.Group();
        skGroup.position.set(to3DX(sk.x + sk.w / 2), 0.04, to3DZ(sk.y + sk.h / 2));
        const glassPane = new THREE.Mesh(new THREE.BoxGeometry(sk.w, 0.03, sk.h), skyGlassMat);
        skGroup.add(glassPane);
        const edge = new THREE.LineSegments(
          new THREE.EdgesGeometry(new THREE.BoxGeometry(sk.w, 0.14, sk.h)),
          new THREE.LineBasicMaterial({ color: 0x7dd3fc })
        );
        edge.position.y = 0.06;
        skGroup.add(edge);
        const rail = new THREE.Mesh(new THREE.BoxGeometry(sk.w + 0.06, 0.04, 0.04), skyFrameMat);
        rail.position.set(0, 0.12, sk.h / 2);
        skGroup.add(rail);
        shaftsGroup.add(skGroup);
      });
    }

    // 8. Composite 3D Furniture & Architectural Greenery
    if (layers.furniture?.visible !== false) {
      floor.furniture.forEach((item) => {
        const isSel = selected?.type === 'furniture' && selected?.id === item.id;
        const fGroup = this.buildCompositeFurniture(item, isSel);
        fGroup.position.set(to3DX(item.x + item.w / 2), 0.03, to3DZ(item.y + item.h / 2));
        fGroup.rotation.y = -((item.rotation || 0) * Math.PI) / 180;
        fGroup.userData.fpItem = floorItemRef({ type: 'furniture', id: item.id });
        furnitureGroup.add(fGroup);
        this.pickables.push(fGroup);
      });

      // Subtle greenery planters synced from 2D CAD
      const potMat = new THREE.MeshStandardMaterial({ color: 0xd6d3cd, roughness: 0.72, metalness: 0.05 });
      const leafMat = new THREE.MeshStandardMaterial({ color: 0x6fa876, roughness: 0.8, metalness: 0.02 });
      (floor.plants || []).forEach((pl) => {
        const pGroup = new THREE.Group();
        const r = clamp(pl.r || 0.3, 0.18, 0.48);
        const pot = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.62, r * 0.48, 0.32, 12), potMat);
        pot.position.y = 0.16;
        pGroup.add(pot);
        const crown = new THREE.Mesh(new THREE.SphereGeometry(r * 0.88, 12, 10), leafMat);
        crown.position.y = 0.48;
        crown.scale.y = 0.78;
        pGroup.add(crown);
        pGroup.position.set(to3DX(pl.x), 0.03, to3DZ(pl.y));
        furnitureGroup.add(pGroup);
      });
    }

    return {
      root,
      boundaryGroup,
      slabGroup,
      roomPadsGroup,
      extWallGroup,
      intWallGroup,
      baseGlowGroup,
      openingsGroup,
      stairsGroup,
      shaftsGroup,
      furnitureGroup,
    };
  }

  /**
   * Synchronizes Three.js scene from unified floorplanModel (Single Floor OR Whole-House Overview).
   */
  syncFromFloorplan(fp, { refit = false, floorTransitionDir = 0 } = {}) {
    if (this.disposed || !fp || !Array.isArray(fp.floors)) return;
    this.currentFp = fp;

    disposeObject3D(this.floorplanGroup);
    this.floorplanGroup.clear();
    disposeObject3D(this.gridGroup);
    this.gridGroup.clear();
    this.pickables = [];
    this.activeFloorRefs = null;
    this.overviewFloorGroups = [];

    const W = fp.buildingWidth || 5;
    const L = fp.buildingLength || 15;
    const isOverview = fp.displayScope === 'overview';
    const isExploded = isOverview && fp.overviewMode === 'exploded';

    // Auto-landscape rotation for long narrow townhouses so it fills wide canvas naturally without altering real ratios!
    this.landscapeRotated = L > W * 1.32;
    this.orientationGroup.rotation.y = this.landscapeRotated ? Math.PI / 2 : 0;

    // Deep Technical Architectural Grid + Soft Ground Contact Shadow
    const gridSize = Math.ceil(Math.max(W, L) + 12);
    const grid = new THREE.GridHelper(gridSize, gridSize, 0x7c7466, 0x2d3342);
    grid.position.y = -0.15;
    const gridMats = Array.isArray(grid.material) ? grid.material : [grid.material];
    gridMats.forEach((m) => {
      if (!m) return;
      m.transparent = true;
      m.opacity = 0.42;
    });
    this.gridGroup.add(grid);

    const shadowPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(W * 1.52, L * 1.4),
      new THREE.MeshBasicMaterial({ map: this.shadowTex, transparent: true, depthWrite: false, opacity: 0.72 })
    );
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.y = -0.135;
    this.gridGroup.add(shadowPlane);

    if (isOverview) {
      // Whole-House 3D Overview: Stack all floors 1..N vertically (or explode vertically)
      this.currentExplodeFactor = isExploded ? 1 : 0;
      const spacing = isExploded ? 4.45 : 2.38;

      fp.floors.forEach((fl, idx) => {
        const refs = this.buildSingleFloorGroup(fp, fl, { isOverview: true, includeSelection: false });
        refs.root.position.y = idx * spacing;
        this.floorplanGroup.add(refs.root);
        this.overviewFloorGroups.push({
          floorNumber: fl.floorNumber,
          name: fl.name,
          index: idx,
          group: refs.root,
        });
      });

      // Vertical champagne alignment lines linking staircases across stacked/exploded floors
      const refStair = fp.floors[0]?.stairs?.[0];
      if (refStair && fp.floors.length > 1) {
        const sx = refStair.x + refStair.w / 2 - W / 2;
        const sz = refStair.y + refStair.h / 2 - L / 2;
        const topY = (fp.floors.length - 1) * spacing + 1.2;
        const guideLine = new THREE.Line(
          new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(sx, 0, sz),
            new THREE.Vector3(sx, topY, sz),
          ]),
          new THREE.LineDashedMaterial({ color: 0xe5c692, dashSize: 0.28, gapSize: 0.16, transparent: true, opacity: 0.65 })
        );
        guideLine.computeLineDistances();
        this.floorplanGroup.add(guideLine);
      }

      this.floorplanGroup.position.y = 0;
    } else {
      // Single Floor Cutaway Isometric
      const activeFloor = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
      if (activeFloor) {
        // Optional translucent lower-floor ghost underlay
        if (fp.showUnderlay && activeFloor.floorNumber > 1) {
          const lowerFloor = fp.floors.find((f) => f.floorNumber === activeFloor.floorNumber - 1);
          if (lowerFloor) {
            const ghostGroup = new THREE.Group();
            const ghostMat = new THREE.MeshBasicMaterial({
              color: 0x94c5f8,
              transparent: true,
              opacity: 0.12,
              depthWrite: false,
            });
            lowerFloor.walls.forEach((w) => {
              const len = Math.hypot(w.x2 - w.x1, w.y2 - w.y1);
              if (len < 0.08) return;
              const m = new THREE.Mesh(new THREE.BoxGeometry(len, 0.55, w.thickness), ghostMat);
              m.position.set((w.x1 + w.x2) / 2 - W / 2, -0.45, (w.y1 + w.y2) / 2 - L / 2);
              m.rotation.y = -Math.atan2(w.y2 - w.y1, w.x2 - w.x1);
              ghostGroup.add(m);
            });
            this.floorplanGroup.add(ghostGroup);
          }
        }

        this.activeFloorRefs = this.buildSingleFloorGroup(fp, activeFloor, { isOverview: false, includeSelection: true });
        this.floorplanGroup.add(this.activeFloorRefs.root);
        this.applyBuildProgressToActiveFloor(this.buildProgress);

        // Smooth lift/drop floor transition animation
        if (floorTransitionDir !== 0) {
          const startY = floorTransitionDir > 0 ? -1.9 : 1.9;
          this.floorplanGroup.position.y = startY;
          this.floorLiftAnim = { startY, endY: 0, startTime: performance.now(), duration: 420 };
        } else {
          this.floorplanGroup.position.y = 0;
        }
      }
    }

    const scopeKey = `${fp.displayScope}-${fp.overviewMode}-${fp.floors.length}-${W}-${L}`;
    if (refit || !this.hasFramedOnce || scopeKey !== this.lastScopeKey) {
      this.hasFramedOnce = true;
      this.lastScopeKey = scopeKey;
      this.setCameraPreset('iso', this.hasFramedOnce && scopeKey !== '');
    }
    this.requestRender();
  }

  /**
   * Smoothly animates between Stacked 3D (factor=0) and Exploded 3D (factor=1) without rebuilding meshes!
   */
  animateOverviewExplode(exploded) {
    if (this.overviewFloorGroups.length <= 1) return;
    const targetFactor = exploded ? 1 : 0;
    this.explodeAnim = {
      startFactor: this.currentExplodeFactor,
      endFactor: targetFactor,
      startTime: performance.now(),
      duration: 540,
    };
    this.requestRender();
  }

  /**
   * 8-Step GPU-friendly progressive floor drawing reveal (0.0 -> 1.0):
   *  1. 0.00–0.12: Boundary & dimension outline
   *  2. 0.12–0.26: Exterior wall footprint lines
   *  3. 0.26–0.42: Interior partition walls & room floor pads
   *  4. 0.42–0.56: Wall height extrusion (scale.y 0.05 -> 1.0) + champagne base glow
   *  5. 0.56–0.70: Staircase, doors & windows
   *  6. 0.70–0.84: Basic composite furniture
   *  7. 0.84–0.94: Labels & dimensions (handled via overlay)
   *  8. 0.94–1.00: Complete isometric finish
   */
  setBuildProgress(p) {
    this.buildProgress = clamp(p, 0, 1);
    this.applyBuildProgressToActiveFloor(this.buildProgress);
    this.requestRender();
  }

  applyBuildProgressToActiveFloor(p) {
    const refs = this.activeFloorRefs;
    if (!refs) return;

    refs.boundaryGroup.visible = p >= 0.01;
    refs.slabGroup.visible = p >= 0.08;
    refs.baseGlowGroup.visible = p >= 0.14;

    // Exterior walls appear flat along footprint at 0.12..0.26, then extrude upward at 0.42..0.56
    const extVisible = p >= 0.12;
    refs.extWallGroup.visible = extVisible;
    const wallExtrude = p < 0.42 ? 0.07 : clamp((p - 0.42) / 0.14, 0.07, 1);
    refs.extWallGroup.scale.y = wallExtrude;

    // Reveal exterior walls progressively by child count during 0.12..0.26
    const extChildren = refs.extWallGroup.children;
    const extReveal = p >= 0.26 ? extChildren.length : Math.ceil(clamp((p - 0.12) / 0.14, 0, 1) * extChildren.length);
    extChildren.forEach((child, idx) => {
      child.visible = idx < extReveal;
    });

    // Interior walls & rooms reveal at 0.26..0.42, then extrude with exterior walls at 0.42..0.56
    refs.roomPadsGroup.visible = p >= 0.26;
    const roomChildren = refs.roomPadsGroup.children;
    const roomReveal = p >= 0.42 ? roomChildren.length : Math.ceil(clamp((p - 0.26) / 0.16, 0, 1) * roomChildren.length);
    roomChildren.forEach((child, idx) => {
      child.visible = idx < roomReveal;
    });

    refs.intWallGroup.visible = p >= 0.28;
    refs.intWallGroup.scale.y = wallExtrude;
    const intChildren = refs.intWallGroup.children;
    const intReveal = p >= 0.42 ? intChildren.length : Math.ceil(clamp((p - 0.28) / 0.14, 0, 1) * intChildren.length);
    intChildren.forEach((child, idx) => {
      child.visible = idx < intReveal;
    });

    // Stairs, shafts, doors & windows at 0.56..0.70
    refs.stairsGroup.visible = p >= 0.56;
    refs.shaftsGroup.visible = p >= 0.58;
    refs.openingsGroup.visible = p >= 0.58;
    const opChildren = refs.openingsGroup.children;
    const opReveal = p >= 0.7 ? opChildren.length : Math.ceil(clamp((p - 0.58) / 0.12, 0, 1) * opChildren.length);
    opChildren.forEach((child, idx) => {
      child.visible = idx < opReveal;
    });

    // Furniture drops cleanly into place at 0.70..0.84
    refs.furnitureGroup.visible = p >= 0.7;
    const furnChildren = refs.furnitureGroup.children;
    const furnReveal = p >= 0.84 ? furnChildren.length : Math.ceil(clamp((p - 0.7) / 0.14, 0, 1) * furnChildren.length);
    furnChildren.forEach((child, idx) => {
      child.visible = idx < furnReveal;
    });
  }

  buildCompositeFurniture(item, isSel) {
    const g = new THREE.Group();
    const w = Math.max(0.35, item.w);
    const h = Math.max(0.35, item.h);

    const woodMat = new THREE.MeshStandardMaterial({ color: isSel ? 0x89cff0 : 0x8c6d4e, roughness: 0.55, metalness: 0.08 });
    const fabricMat = new THREE.MeshStandardMaterial({ color: isSel ? 0xb5e2fa : 0xe8e2d8, roughness: 0.85, metalness: 0.02 });
    const accentMat = new THREE.MeshStandardMaterial({ color: isSel ? 0x7dd3fc : 0xcfb284, roughness: 0.5, metalness: 0.2 });
    const stoneMat = new THREE.MeshStandardMaterial({ color: 0xdedad2, roughness: 0.32, metalness: 0.12 });
    const darkMetal = new THREE.MeshStandardMaterial({ color: 0x2f333b, roughness: 0.4, metalness: 0.65 });

    const sub = String(item.subtype || item.variant || 'cabinet').toLowerCase();
    const hY = Math.max(0.35, Number(item.heightM || 0));

    if (sub === 'bed' || sub === 'bed_single') {
      const base = new THREE.Mesh(new THREE.BoxGeometry(w, 0.24, h), woodMat);
      base.position.y = 0.12;
      g.add(base);

      const mattress = new THREE.Mesh(new THREE.BoxGeometry(w - 0.08, 0.16, h - 0.1), fabricMat);
      mattress.position.y = 0.31;
      g.add(mattress);

      const blanket = new THREE.Mesh(new THREE.BoxGeometry(w - 0.06, 0.05, h * 0.56), accentMat);
      blanket.position.set(0, 0.39, h * 0.18);
      g.add(blanket);

      const head = new THREE.Mesh(new THREE.BoxGeometry(w, 0.76, 0.09), woodMat);
      head.position.set(0, 0.38, -h / 2 + 0.045);
      g.add(head);

      if (sub === 'bed_single' || w < 1.35) {
        const p1 = new THREE.Mesh(new THREE.BoxGeometry(w * 0.56, 0.1, 0.34), fabricMat);
        p1.position.set(0, 0.43, -h / 2 + 0.3);
        g.add(p1);
      } else {
        const p1 = new THREE.Mesh(new THREE.BoxGeometry(w * 0.34, 0.1, 0.34), fabricMat);
        p1.position.set(-w * 0.22, 0.43, -h / 2 + 0.3);
        g.add(p1);
        const p2 = p1.clone();
        p2.position.x = w * 0.22;
        g.add(p2);
      }
    } else if (sub === 'wardrobe') {
      const tall = clamp(hY || 2.2, 1.8, 2.6);
      const body = new THREE.Mesh(new THREE.BoxGeometry(w, tall, h), woodMat);
      body.position.y = tall * 0.5;
      g.add(body);
      const trim = new THREE.Mesh(new THREE.BoxGeometry(0.03, tall - 0.12, 0.02), darkMetal);
      trim.position.set(0, tall * 0.5, h / 2 + 0.01);
      g.add(trim);
    } else if (sub === 'sofa') {
      const seat = new THREE.Mesh(new THREE.BoxGeometry(w, 0.32, h * 0.82), fabricMat);
      seat.position.set(0, 0.18, h * 0.08);
      g.add(seat);

      const back = new THREE.Mesh(new THREE.BoxGeometry(w, 0.64, h * 0.22), fabricMat);
      back.position.set(0, 0.34, -h * 0.38);
      g.add(back);

      const armL = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.48, h * 0.9), fabricMat);
      armL.position.set(-w / 2 + 0.08, 0.25, 0);
      g.add(armL);
      const armR = armL.clone();
      armR.position.x = w / 2 - 0.08;
      g.add(armR);

      const pillow = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.24, 0.12), accentMat);
      pillow.position.set(-w * 0.26, 0.45, -h * 0.18);
      g.add(pillow);
    } else if (sub === 'dining') {
      const top = new THREE.Mesh(new THREE.BoxGeometry(w, 0.065, h), woodMat);
      top.position.y = 0.68;
      g.add(top);

      [
        [-w * 0.42, -h * 0.38],
        [w * 0.42, -h * 0.38],
        [-w * 0.42, h * 0.38],
        [w * 0.42, h * 0.38],
      ].forEach(([lx, lz]) => {
        const leg = new THREE.Mesh(new THREE.BoxGeometry(0.055, 0.66, 0.055), darkMetal);
        leg.position.set(lx, 0.33, lz);
        g.add(leg);
      });

      const chairCount = Math.max(2, Math.min(3, Math.floor(w / 0.55)));
      for (let i = 0; i < chairCount; i += 1) {
        const cx = -w * 0.34 + (chairCount > 1 ? (i / (chairCount - 1)) * w * 0.68 : 0);
        [-1, 1].forEach((side) => {
          const ch = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.4, 0.32), fabricMat);
          ch.position.set(cx, 0.2, side * (h * 0.54));
          g.add(ch);
        });
      }
    } else if (sub === 'kitchen') {
      const base = new THREE.Mesh(new THREE.BoxGeometry(w, 0.78, h), woodMat);
      base.position.y = 0.39;
      g.add(base);

      const counter = new THREE.Mesh(new THREE.BoxGeometry(w + 0.03, 0.055, h + 0.03), stoneMat);
      counter.position.y = 0.81;
      g.add(counter);

      const sink = new THREE.Mesh(new THREE.BoxGeometry(0.54, 0.02, 0.36), darkMetal);
      sink.position.set(-w * 0.25, 0.845, 0);
      g.add(sink);

      const hob = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.02, 0.38), darkMetal);
      hob.position.set(w * 0.22, 0.845, 0);
      g.add(hob);
    } else if (sub === 'desk') {
      const top = new THREE.Mesh(new THREE.BoxGeometry(w, 0.05, h), woodMat);
      top.position.y = 0.71;
      g.add(top);
      [-w * 0.42, w * 0.42].forEach((lx) => {
        const leg = new THREE.Mesh(new THREE.BoxGeometry(0.055, 0.7, h * 0.84), darkMetal);
        leg.position.set(lx, 0.35, 0);
        g.add(leg);
      });
      const chair = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.44, 0.42), fabricMat);
      chair.position.set(0, 0.22, h * 0.5 + 0.22);
      g.add(chair);
    } else if (sub === 'tv_console') {
      const consoleBox = new THREE.Mesh(new THREE.BoxGeometry(w, 0.44, h), woodMat);
      consoleBox.position.y = 0.22;
      g.add(consoleBox);
      const screen = new THREE.Mesh(new THREE.BoxGeometry(Math.min(1.6, w * 0.65), 0.82, 0.05), darkMetal);
      screen.position.set(0, 0.9, -h * 0.15);
      g.add(screen);
    } else if (sub === 'altar') {
      const altarBody = new THREE.Mesh(new THREE.BoxGeometry(w, 1.22, h), woodMat);
      altarBody.position.y = 0.61;
      g.add(altarBody);
    } else if (sub === 'toilet') {
      const wcBase = new THREE.Mesh(new THREE.BoxGeometry(Math.min(0.38, w), 0.39, Math.max(0.36, h * 0.72)), fabricMat);
      wcBase.position.set(0, 0.195, h * 0.08);
      g.add(wcBase);

      const wcTank = new THREE.Mesh(new THREE.BoxGeometry(Math.min(0.38, w), 0.38, 0.18), fabricMat);
      wcTank.position.set(0, 0.54, -h * 0.32);
      g.add(wcTank);
    } else if (sub === 'basin') {
      const vanity = new THREE.Mesh(new THREE.BoxGeometry(w, 0.32, h * 0.88), woodMat);
      vanity.position.set(0, 0.58, 0);
      g.add(vanity);

      const bowl = new THREE.Mesh(new THREE.BoxGeometry(w * 0.8, 0.11, h * 0.72), stoneMat);
      bowl.position.set(0, 0.79, 0);
      g.add(bowl);

      const mirror = new THREE.Mesh(new THREE.BoxGeometry(w * 0.9, 0.72, 0.03), darkMetal);
      mirror.position.set(0, 1.38, -h * 0.44);
      g.add(mirror);
    } else if (sub === 'shower') {
      const tray = new THREE.Mesh(new THREE.BoxGeometry(w, 0.05, h), stoneMat);
      tray.position.y = 0.025;
      g.add(tray);
      const glassMat = new THREE.MeshPhysicalMaterial({ color: 0xbae6fd, transparent: true, opacity: 0.35, roughness: 0.1 });
      const glass = new THREE.Mesh(new THREE.BoxGeometry(w, 2.0, 0.025), glassMat);
      glass.position.set(0, 1.05, h * 0.48);
      g.add(glass);
    } else if (sub === 'sanitary') {
      const wcBase = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.39, 0.52), fabricMat);
      wcBase.position.set(0, 0.195, 0.06);
      g.add(wcBase);
      const wcTank = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.36, 0.18), fabricMat);
      wcTank.position.set(0, 0.52, -0.18);
      g.add(wcTank);
    } else {
      const body = new THREE.Mesh(new THREE.BoxGeometry(w, clamp(hY || 1.1, 0.6, 2.2), h), woodMat);
      body.position.y = clamp(hY || 1.1, 0.6, 2.2) * 0.5;
      g.add(body);
      const trim = new THREE.Mesh(new THREE.BoxGeometry(w + 0.02, 0.035, h + 0.02), accentMat);
      trim.position.y = clamp(hY || 1.1, 0.6, 2.2) + 0.015;
      g.add(trim);
    }

    return g;
  }

  /**
   * Tight auto-framing so the floorplan (or stacked/exploded building) maximizes canvas area!
   */
  setCameraPreset(preset = 'iso', animate = true) {
    const fp = this.currentFp;
    const W = fp?.buildingWidth || 5;
    const L = fp?.buildingLength || 15;
    const isOverview = fp?.displayScope === 'overview';
    const isExploded = isOverview && fp?.overviewMode === 'exploded';
    const floorCount = fp?.floors?.length || 1;
    const stackH = isOverview ? (floorCount - 1) * (isExploded ? 4.45 : 2.38) + 1.4 : 1.2;

    const spanX = this.landscapeRotated ? L : W;
    const spanZ = this.landscapeRotated ? W : L;
    const maxSpan = Math.max(spanX, spanZ * 1.15, stackH * 1.25);
    const radius = maxSpan * (isOverview ? 1.16 : 0.94);

    const target = new THREE.Vector3(0, isOverview ? stackH * 0.44 : 0.22, 0);
    let endPos = new THREE.Vector3(
      radius * (this.landscapeRotated ? 0.56 : 0.68),
      target.y + radius * (isOverview ? 0.62 : 0.86),
      radius * (this.landscapeRotated ? 0.86 : 0.74)
    );

    if (preset === 'top') {
      endPos = new THREE.Vector3(0.01, target.y + radius * 1.32, 0.01);
    } else if (preset === 'front') {
      endPos = new THREE.Vector3(0, target.y + radius * 0.42, radius * 1.12);
    } else if (preset === 'back') {
      endPos = new THREE.Vector3(0, target.y + radius * 0.42, -radius * 1.12);
    } else if (preset === 'right') {
      endPos = new THREE.Vector3(radius * 1.12, target.y + radius * 0.42, 0);
    } else if (preset === 'left') {
      endPos = new THREE.Vector3(-radius * 1.12, target.y + radius * 0.42, 0);
    }

    if (!animate) {
      this.camera.position.copy(endPos);
      this.controls.target.copy(target);
      this.controls.update();
      this.emitCameraOrientation();
      this.requestRender();
      return;
    }

    const startPos = this.camera.position.clone();
    const startTarget = this.controls.target.clone();
    const startTime = performance.now();
    const duration = 420;

    this.animTween = { startPos, endPos, startTarget, endTarget: target, startTime, duration };
    this.requestRender();
  }

  zoomBy(factor) {
    const offset = this.camera.position.clone().sub(this.controls.target);
    const nextLen = clamp(offset.length() * factor, this.controls.minDistance, this.controls.maxDistance);
    offset.setLength(nextLen);
    this.camera.position.copy(this.controls.target).add(offset);
    this.controls.update();
    this.requestRender();
  }

  rotateStep(deltaRad = Math.PI / 4) {
    const offset = this.camera.position.clone().sub(this.controls.target);
    offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), deltaRad);
    this.camera.position.copy(this.controls.target).add(offset);
    this.controls.update();
    this.emitCameraOrientation();
    this.requestRender();
  }

  setPanMode(isPan) {
    this.controls.mouseButtons = isPan
      ? { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }
      : { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
  }

  resize() {
    if (this.disposed || !this.mountEl) return;
    const rect = this.mountEl.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    this.camera.aspect = rect.width / rect.height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(rect.width, rect.height);
    this.requestRender();
  }

  requestRender() {
    if (this.disposed) return;
    this.needsRender = true;
    if (this.rafId === null) {
      this.rafId = window.requestAnimationFrame(() => this._renderFrame());
    }
  }

  _renderFrame() {
    this.rafId = null;
    if (this.disposed) return;

    let keepGoing = false;
    const now = performance.now();

    if (this.animTween) {
      const t = clamp((now - this.animTween.startTime) / this.animTween.duration, 0, 1);
      const ease = 1 - Math.pow(1 - t, 3);
      this.camera.position.lerpVectors(this.animTween.startPos, this.animTween.endPos, ease);
      this.controls.target.lerpVectors(this.animTween.startTarget, this.animTween.endTarget, ease);
      if (t < 1) keepGoing = true;
      else this.animTween = null;
      this.controls.update();
      this.emitCameraOrientation();
    } else if (this.controls.update()) {
      keepGoing = true;
    }

    if (this.floorLiftAnim) {
      const t = clamp((now - this.floorLiftAnim.startTime) / this.floorLiftAnim.duration, 0, 1);
      const ease = 1 - Math.pow(1 - t, 3);
      this.floorplanGroup.position.y =
        this.floorLiftAnim.startY + (this.floorLiftAnim.endY - this.floorLiftAnim.startY) * ease;
      if (t < 1) keepGoing = true;
      else this.floorLiftAnim = null;
    }

    if (this.explodeAnim) {
      const t = clamp((now - this.explodeAnim.startTime) / this.explodeAnim.duration, 0, 1);
      const ease = 1 - Math.pow(1 - t, 3);
      this.currentExplodeFactor =
        this.explodeAnim.startFactor + (this.explodeAnim.endFactor - this.explodeAnim.startFactor) * ease;
      const spacing = 2.38 + (4.45 - 2.38) * this.currentExplodeFactor;
      this.overviewFloorGroups.forEach((entry) => {
        entry.group.position.y = entry.index * spacing;
      });
      if (t < 1) keepGoing = true;
      else this.explodeAnim = null;
    }

    this.renderer.render(this.scene, this.camera);
    if (this.isSoftwareGl) {
      this.renderer.getContext()?.finish?.();
    }

    if (typeof this.onFrameProject === 'function') {
      this.onFrameProject(this.getProjectedLabels());
    }

    this.needsRender = false;
    if (keepGoing) {
      this.requestRender();
    }
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.resizeObserver) {
      this.resizeObserver.disconnect();
      this.resizeObserver = null;
    }
    this.renderer.domElement.removeEventListener('pointerdown', this._onPointerDown);
    this.renderer.domElement.removeEventListener('pointerup', this._onPointerUp);
    this.controls.dispose();
    disposeObject3D(this.floorplanGroup);
    disposeObject3D(this.gridGroup);
    this.shadowTex?.dispose();
    this.envRenderTarget?.dispose();
    this.renderer.dispose();
    if (this.mountEl) {
      this.mountEl.innerHTML = '';
    }
  }
}
