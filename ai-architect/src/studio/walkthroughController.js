import * as THREE from 'three';
import { Octree } from 'three/addons/math/Octree.js';
import { Capsule } from 'three/addons/math/Capsule.js';
import { compileWalkRules, resolveWalkProfile, walkBehavior, walkTagFromObject } from './walkProfile.js';

/**
 * Walkthrough (first / third person) mode for House3DEngine — works for any project without per-model code.
 *
 * Semantics come from the production pipeline: every exported GLB node is stamped with extras.aicf_walk
 * (lift / door / passable / stair / floor) and the scene with the tour profile (player size, step height,
 * lift speeds, level detection). See ai-architect-backend arch/walk_tags.py and walkthrough_profile.json.
 * Legacy / procedural scenes fall back to the same rules bundled in src/data/walkthroughProfile.json.
 *
 *  - solid geometry blocks a capsule that floats step_up_m above the feet; feet follow the highest surface below
 *    (downward rays), so stairs and ramps are climbed and descended without special stair data;
 *  - 'pass' tags (doors, gates, curtains, foliage) are walked through;
 *  - 'lift' tags form lift zones; stops = measured storey levels inside the lift's span; the car floor bridges
 *    the shaft opening at a stop.
 */

/** Flatten the (pipeline-stamped or default) profile into the numbers the simulation uses. */
function tourConfig(profile) {
  const pl = profile.player || {};
  const lf = profile.lift || {};
  const lv = profile.levels || {};
  return {
    radius: pl.radius_m ?? 0.28,
    height: pl.height_m ?? 1.72,
    eye: pl.eye_height_m ?? 1.6,
    stepUp: pl.step_up_m ?? 0.42,
    walk: pl.walk_speed_mps ?? 1.7,
    run: pl.run_speed_mps ?? 4.0,
    jump: pl.jump_speed_mps ?? 4.6,
    gravity: pl.gravity_mps2 ?? 24,
    liftMin: lf.speed_min_mps ?? 1.0,
    liftMax: lf.speed_max_mps ?? 2.5,
    liftTarget: lf.ride_target_s ?? 6,
    liftDoor: lf.door_s ?? 0.9,
    sill: lf.sill_m ?? 0.75,
    liftMinSize: lf.min_size_m ?? 0.6,
    liftMaxSize: lf.max_size_m ?? 6,
    liftHeadroom: lf.min_headroom_above_stop_m ?? 1.0,
    storeyGap: lv.min_storey_gap_m ?? 2.2,
    gridSamples: lv.grid_samples ?? 600,
    minShare: lv.min_share ?? 0.04,
  };
}

const SUBSTEPS = 5;

const _v1 = new THREE.Vector3();
const _v2 = new THREE.Vector3();
const _v3 = new THREE.Vector3();
const _box = new THREE.Box3();
const _mat = new THREE.Matrix4();
const _instMat = new THREE.Matrix4();
const _ray = new THREE.Ray();
const _down = new THREE.Vector3(0, -1, 0);
const _up = new THREE.Vector3(0, 1, 0);

function isVisibleInWorld(obj, stopAt) {
  let cur = obj;
  while (cur) {
    if (!cur.visible) return false;
    if (cur === stopAt) return true;
    cur = cur.parent;
  }
  return true;
}

function clusterValues(values, tol) {
  const sorted = [...values].sort((a, b) => a - b);
  const out = [];
  for (const v of sorted) {
    const last = out[out.length - 1];
    if (last && v - last.max <= tol) {
      last.max = v;
    } else {
      out.push({ min: v, max: v });
    }
  }
  return out.map((c) => c.max);
}

function buildAvatar() {
  const g = new THREE.Group();
  g.name = 'WalkthroughAvatar';
  const skin = new THREE.MeshStandardMaterial({ color: 0xe8c4a0, roughness: 0.7 });
  const shirt = new THREE.MeshStandardMaterial({ color: 0x2f6f9f, roughness: 0.75 });
  const pants = new THREE.MeshStandardMaterial({ color: 0x2b2f36, roughness: 0.85 });
  const shoes = new THREE.MeshStandardMaterial({ color: 0x1b1b1b, roughness: 0.6 });
  const hair = new THREE.MeshStandardMaterial({ color: 0x2a1d14, roughness: 0.9 });

  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.17, 0.42, 6, 12), shirt);
  torso.position.y = 1.18;
  torso.scale.set(1.05, 1, 0.68);
  g.add(torso);

  const head = new THREE.Mesh(new THREE.SphereGeometry(0.115, 18, 14), skin);
  head.position.y = 1.6;
  g.add(head);
  const hairCap = new THREE.Mesh(new THREE.SphereGeometry(0.12, 18, 10, 0, Math.PI * 2, 0, Math.PI * 0.55), hair);
  hairCap.position.y = 1.615;
  g.add(hairCap);
  const nose = new THREE.Mesh(new THREE.SphereGeometry(0.02, 8, 6), skin);
  nose.position.set(0, 1.59, 0.115);
  g.add(nose);

  const makeLimb = (len, radius, mat, footMat) => {
    const pivot = new THREE.Group();
    const limb = new THREE.Mesh(new THREE.CapsuleGeometry(radius, len, 4, 10), mat);
    limb.position.y = -(len / 2 + radius);
    pivot.add(limb);
    if (footMat) {
      const foot = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.06, 0.22), footMat);
      foot.position.set(0, -(len + radius * 2) + 0.03, 0.05);
      pivot.add(foot);
    }
    return pivot;
  };
  const legL = makeLimb(0.68, 0.07, pants, shoes);
  const legR = makeLimb(0.68, 0.07, pants, shoes);
  legL.position.set(-0.09, 0.88, 0);
  legR.position.set(0.09, 0.88, 0);
  const armL = makeLimb(0.5, 0.05, shirt);
  const armR = makeLimb(0.5, 0.05, shirt);
  armL.position.set(-0.23, 1.43, 0);
  armR.position.set(0.23, 1.43, 0);
  g.add(legL, legR, armL, armR);
  g.userData.limbs = { legL, legR, armL, armR };
  g.traverse((o) => {
    if (o.isMesh) {
      o.castShadow = true;
      o.receiveShadow = false;
    }
  });
  return g;
}

function buildLiftCar(zone) {
  const w = Math.max(0.6, zone.maxX - zone.minX - 0.12);
  const d = Math.max(0.6, zone.maxZ - zone.minZ - 0.12);
  const g = new THREE.Group();
  g.name = 'WalkthroughLiftCar';
  const plate = new THREE.Mesh(
    new THREE.BoxGeometry(w, 0.05, d),
    new THREE.MeshStandardMaterial({ color: 0xcfc6b8, roughness: 0.35, metalness: 0.25 })
  );
  plate.position.y = -0.025;
  g.add(plate);
  const glow = new THREE.Mesh(
    new THREE.BoxGeometry(w * 0.9, 0.012, d * 0.9),
    new THREE.MeshBasicMaterial({ color: 0xffd79a, transparent: true, opacity: 0.55 })
  );
  glow.position.y = 2.25;
  g.add(glow);
  const barMat = new THREE.MeshStandardMaterial({ color: 0xb08d57, roughness: 0.3, metalness: 0.7 });
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(0.035, 2.25, 0.035), barMat);
      bar.position.set((sx * w) / 2, 1.125, (sz * d) / 2);
      g.add(bar);
    }
  }
  g.position.set(zone.cx, zone.carY, zone.cz);
  return g;
}

export class WalkthroughController {
  constructor(engine) {
    this.engine = engine;
    this.active = false;
    this.ready = false;
    this.viewMode = 'first'; // 'first' | 'third'
    this.octree = null;
    this._applyProfile();
    this.collider = new Capsule(new THREE.Vector3(), new THREE.Vector3(), this.cfg.radius);
    this.velocity = new THREE.Vector3();
    this.onFloor = false;
    this.yaw = 0;
    this.pitch = 0;
    this.keys = new Set();
    this.joy = { x: 0, y: 0, active: false };
    this.levels = [];
    this.liftZones = [];
    this.currentLift = null;
    this.ride = null;
    this.walkPhase = 0;
    this.avatarYaw = 0;
    this.stats = null;
    this._sig = '';
    this._sigCheckT = 0;
    this._hudFloorText = '';
    this._hudLiftSig = '';
  }

  // ---------------------------------------------------------------- lifecycle
  enter() {
    if (this.active) return true;
    const eng = this.engine;
    if (eng.disposed) return false;
    this.active = true;
    this.ready = false;

    if (eng.buildAnimActive) eng.skipBuildSequence();
    eng.orbit360 = false;
    eng.stage3AutoRotate = false;
    eng.cameraGoalPos = null;
    eng.cameraGoalTarget = null;
    eng.explodedTarget = 0;
    eng._applyExplodedOffset?.(0);
    if (eng.measureActive) eng.setMeasureActive(false);

    this._saved = {
      pos: eng.camera.position.clone(),
      target: eng.controls.target.clone(),
      fov: eng.camera.fov,
      near: eng.camera.near,
      rotOrder: eng.camera.rotation.order,
    };
    eng.controls.enabled = false;
    eng.camera.fov = 68;
    eng.camera.near = 0.05;
    eng.camera.updateProjectionMatrix();
    eng.camera.rotation.order = 'YXZ';

    this._mountHud();
    this._setHudStatus('Đang dựng va chạm cho mô hình…');
    this._bindInput();

    this.avatar = buildAvatar();
    this.avatar.visible = false;
    eng.scene.add(this.avatar);

    // Let the HUD paint before the (synchronous) octree build.
    window.setTimeout(() => {
      if (!this.active) return;
      this._rebuildCollision({ respawn: true });
    }, 30);
    return true;
  }

  exit() {
    if (!this.active) return;
    const eng = this.engine;
    this.active = false;
    this.ready = false;
    this.ride = null;
    this.keys.clear();
    this._unbindInput();
    if (document.pointerLockElement === eng.renderer.domElement) document.exitPointerLock?.();
    this._unmountHud();
    if (this.avatar) {
      eng.scene.remove(this.avatar);
      this._disposeObject(this.avatar);
      this.avatar = null;
    }
    this._clearLiftCars();
    this.octree = null;

    const s = this._saved;
    eng.camera.rotation.order = s?.rotOrder || 'XYZ';
    eng.camera.fov = s?.fov || 40;
    eng.camera.near = s?.near || 0.2;
    eng.camera.updateProjectionMatrix();
    eng.controls.enabled = true;
    if (s) {
      eng.camera.position.copy(s.pos);
      eng.controls.target.copy(s.target);
    }
    eng.camera.up.set(0, 1, 0);
    eng.camera.lookAt(eng.controls.target);
    eng.controls.update();
    if (typeof eng.callbacks?.onWalkthroughChange === 'function') eng.callbacks.onWalkthroughChange(false);
  }

  dispose() {
    this.exit();
  }

  // ---------------------------------------------------------------- collision world
  _collisionRoots() {
    const eng = this.engine;
    const roots = [];
    if (eng.cadfabricGlbGroup?.visible) roots.push(eng.cadfabricGlbGroup);
    if (eng.rootGroup?.visible) roots.push(eng.rootGroup);
    if (eng.structureRoot?.visible) roots.push(eng.structureRoot);
    return roots;
  }

  _sceneSignature() {
    const eng = this.engine;
    let n = 0;
    for (const root of this._collisionRoots()) {
      root.traverseVisible((o) => {
        if (o.isMesh) n += 1;
      });
    }
    return `${eng.currentSpecKey}|${eng.activeGlbUrl}|${eng.glbLoadedReady ? 1 : 0}|${n}`;
  }

  /** Profile stamped into the GLB by the production pipeline (engine.walkProfile), else the bundled default. */
  _applyProfile() {
    this.profile = resolveWalkProfile(this.engine.walkProfile || null);
    this.cfg = tourConfig(this.profile);
    this.walkRules = compileWalkRules(this.profile);
    this.profileSource = this.engine.walkProfile ? 'glb' : 'default';
  }

  _rebuildCollision({ respawn = false } = {}) {
    const eng = this.engine;
    this._applyProfile();
    const t0 = performance.now();
    const octree = new Octree();
    // Default depth (16) explodes on dense fans/duplicate faces (7.5 s for 83k tris); ~0.4 m leaves are plenty.
    octree.trianglesPerLeaf = 24;
    octree.maxLevel = 8;
    const buildingBox = new THREE.Box3();
    const floorTops = [];
    const liftBoxes = [];
    const tagCounts = {};
    let tris = 0;
    let meshes = 0;
    let passable = 0;

    const addTri = (a, b, c) => {
      _v1.subVectors(b, a);
      _v2.subVectors(c, a);
      if (_v3.crossVectors(_v1, _v2).lengthSq() < 1e-10) return;
      octree.addTriangle(new THREE.Triangle(a.clone(), b.clone(), c.clone()));
      tris += 1;
    };

    for (const root of this._collisionRoots()) {
      root.updateWorldMatrix(true, true);
      root.traverse((obj) => {
        if (!obj.isMesh || obj.isSkinnedMesh || !obj.geometry?.getAttribute?.('position')) return;
        if (!isVisibleInWorld(obj, root)) return;
        const mat = Array.isArray(obj.material) ? obj.material[0] : obj.material;
        if (mat && (mat.visible === false || (mat.transparent && mat.opacity < 0.02))) return;

        const tag = walkTagFromObject(obj, this.walkRules);
        const behavior = walkBehavior(this.profile, tag);
        tagCounts[tag || 'solid'] = (tagCounts[tag || 'solid'] || 0) + 1;
        const isLift = behavior === 'lift';
        if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();

        const instCount = obj.isInstancedMesh ? obj.count : 1;
        if (isLift) {
          for (let i = 0; i < instCount; i += 1) {
            _mat.copy(obj.matrixWorld);
            if (obj.isInstancedMesh) {
              obj.getMatrixAt(i, _instMat);
              _mat.multiply(_instMat);
            }
            liftBoxes.push(obj.geometry.boundingBox.clone().applyMatrix4(_mat));
          }
          passable += 1;
          return;
        }
        if (behavior === 'pass') {
          passable += 1;
          return;
        }

        const isFloor = tag === 'floor' || obj.userData?.isFloorOrPlinth || obj.userData?.buildSubGroup === 'slab';

        const geom = obj.geometry;
        const pos = geom.getAttribute('position');
        const index = geom.index;
        const triCount = index ? index.count / 3 : pos.count / 3;
        for (let i = 0; i < instCount; i += 1) {
          _mat.copy(obj.matrixWorld);
          if (obj.isInstancedMesh) {
            obj.getMatrixAt(i, _instMat);
            _mat.multiply(_instMat);
          }
          _box.copy(geom.boundingBox).applyMatrix4(_mat);
          buildingBox.union(_box);
          if (isFloor) {
            const area = (_box.max.x - _box.min.x) * (_box.max.z - _box.min.z);
            if (area >= 3) floorTops.push(_box.max.y);
          }
          const a = new THREE.Vector3();
          const b = new THREE.Vector3();
          const c = new THREE.Vector3();
          for (let t = 0; t < triCount; t += 1) {
            const i0 = index ? index.getX(t * 3) : t * 3;
            const i1 = index ? index.getX(t * 3 + 1) : t * 3 + 1;
            const i2 = index ? index.getX(t * 3 + 2) : t * 3 + 2;
            a.fromBufferAttribute(pos, i0).applyMatrix4(_mat);
            b.fromBufferAttribute(pos, i1).applyMatrix4(_mat);
            c.fromBufferAttribute(pos, i2).applyMatrix4(_mat);
            addTri(a, b, c);
          }
        }
        meshes += 1;
      });
    }

    if (buildingBox.isEmpty()) buildingBox.set(new THREE.Vector3(-5, 0, -8), new THREE.Vector3(5, 6, 8));
    // Ground plane at the site datum (engine convention y = 0; foundations below it are not terrain).
    const gy = 0;
    const pad = 40;
    const g0 = new THREE.Vector3(buildingBox.min.x - pad, gy, buildingBox.min.z - pad);
    const g1 = new THREE.Vector3(buildingBox.max.x + pad, gy, buildingBox.min.z - pad);
    const g2 = new THREE.Vector3(buildingBox.max.x + pad, gy, buildingBox.max.z + pad);
    const g3 = new THREE.Vector3(buildingBox.min.x - pad, gy, buildingBox.max.z + pad);
    addTri(g0, g2, g1);
    addTri(g0, g3, g2);
    const tCollect = performance.now();
    octree.build();
    const tBuild = performance.now();

    this.octree = octree;
    this.buildingBox = buildingBox;
    this.groundY = gy;
    this.levels = this._computeLevels(floorTops);
    this.liftZones = this._computeLiftZones(liftBoxes);
    this._clearLiftCars();
    this.liftZones.forEach((z) => {
      z.car = buildLiftCar(z);
      eng.scene.add(z.car);
    });
    this.stats = {
      profile: this.profileSource,
      tags: tagCounts,
      meshes,
      passable,
      triangles: tris,
      collectMs: Math.round(tCollect - t0),
      buildMs: Math.round(tBuild - tCollect),
      levels: this.levels.map((y) => Number(y.toFixed(2))),
      lifts: this.liftZones.map((z) => ({
        center: [Number(z.cx.toFixed(2)), Number(z.cz.toFixed(2))],
        stops: z.stops.map((y) => Number(y.toFixed(2))),
      })),
    };
    this._sig = this._sceneSignature();
    this.ready = true;
    if (respawn) this.respawn();
    this._setHudStatus('');
    this._hudLiftSig = '';
    if (typeof eng.callbacks?.onWalkthroughChange === 'function') eng.callbacks.onWalkthroughChange(true, this.stats);
  }

  /**
   * Storey levels = walkable surfaces actually found by vertical rays on a ~1 m grid over the building
   * (bounding boxes of slab meshes overstate the finished floor). Falls back to slab-mesh tops.
   */
  _computeLevels(floorTops) {
    const b = this.buildingBox;
    const sx = b.max.x - b.min.x;
    const sz = b.max.z - b.min.z;
    const step = Math.max(1, Math.sqrt((sx * sz) / this.cfg.gridSamples));
    const bins = new Map();
    let samples = 0;
    for (let x = b.min.x + step / 2; x < b.max.x; x += step) {
      for (let z = b.min.z + step / 2; z < b.max.z; z += step) {
        samples += 1;
        for (const y of this._surfacesBelow(x, z, b.max.y + 0.5, this.groundY - 0.01)) {
          const k = Math.round(y * 10);
          const bin = bins.get(k) || { n: 0, sum: 0 };
          bin.n += 1;
          bin.sum += y;
          bins.set(k, bin);
        }
      }
    }
    const minCount = Math.max(3, samples * this.cfg.minShare);
    const peaks = [...bins.entries()]
      .filter(([, bin]) => bin.n >= minCount)
      .map(([, bin]) => ({ y: bin.sum / bin.n, n: bin.n }))
      .sort((p, q) => p.y - q.y);
    // One level per storey: within this.cfg.storeyGap keep the most populated surface.
    const sampled = [];
    for (const p of peaks) {
      const last = sampled[sampled.length - 1];
      if (!last || p.y - last.y >= this.cfg.storeyGap) sampled.push({ ...p });
      else if (p.n > last.n) Object.assign(last, p);
    }
    if (sampled.length) {
      this.levelSamples = sampled;
      return sampled.map((p) => p.y);
    }
    let levels = clusterValues(floorTops.filter((y) => Number.isFinite(y)), 0.6);
    // Keep one level per storey: drop levels closer than this.cfg.storeyGap to the previous kept one.
    const kept = [];
    for (const y of levels) {
      if (!kept.length || y - kept[kept.length - 1] >= this.cfg.storeyGap) kept.push(y);
      else kept[kept.length - 1] = Math.max(kept[kept.length - 1], y);
    }
    levels = kept;
    if (!levels.length) {
      const hb = this.engine.houseBounds || {};
      const floors = Math.max(1, Number(hb.floors) || 1);
      const flH = Number(hb.flH) || 3.3;
      for (let i = 0; i < floors; i += 1) levels.push(i * flH);
    }
    return levels;
  }

  _computeLiftZones(boxes) {
    const zones = [];
    for (const b of boxes) {
      if (b.isEmpty()) continue;
      const hit = zones.find(
        (z) => b.min.x <= z.box.max.x + 0.25 && b.max.x >= z.box.min.x - 0.25 && b.min.z <= z.box.max.z + 0.25 && b.max.z >= z.box.min.z - 0.25
      );
      if (hit) hit.box.union(b);
      else zones.push({ box: b.clone() });
    }
    const out = [];
    for (const z of zones) {
      const sx = z.box.max.x - z.box.min.x;
      const sz = z.box.max.z - z.box.min.z;
      const { liftMinSize: lo, liftMaxSize: hi } = this.cfg;
      if (sx < lo || sz < lo || sx > hi || sz > hi) continue;
      const cx = (z.box.min.x + z.box.max.x) / 2;
      const cz = (z.box.min.z + z.box.max.z) / 2;
      // Stops = storey levels inside the lift's vertical span, plus any walkable surface found under its centre.
      const candidates = this.levels.filter((y) => y >= z.box.min.y - 0.8 && y <= z.box.max.y - this.cfg.liftHeadroom);
      candidates.push(...this._surfacesBelow(cx, cz, z.box.max.y + 0.5, z.box.min.y - 0.8));
      let stops = clusterValues(candidates, 0.5);
      const kept = [];
      for (const y of stops) {
        if (!kept.length || y - kept[kept.length - 1] >= this.cfg.storeyGap) kept.push(y);
      }
      stops = kept;
      if (stops.length < 2) continue;
      out.push({
        minX: z.box.min.x,
        maxX: z.box.max.x,
        minZ: z.box.min.z,
        maxZ: z.box.max.z,
        minY: z.box.min.y,
        maxY: z.box.max.y,
        cx,
        cz,
        stops,
        carY: stops[0],
        car: null,
      });
    }
    return out;
  }

  _surfacesBelow(x, z, fromY, toY) {
    const ys = [];
    if (!this.octree) return ys;
    let y = fromY;
    for (let i = 0; i < 16 && y > toY; i += 1) {
      _ray.set(_v1.set(x, y, z), _down);
      const hit = this.octree.rayIntersect(_ray);
      if (!hit || hit.position.y < toY) break;
      if (hit.triangle.getNormal(_v2).y > 0.7) ys.push(hit.position.y);
      y = hit.position.y - 0.05;
    }
    return ys;
  }

  _clearLiftCars() {
    for (const z of this.liftZones || []) {
      if (z.car) {
        this.engine.scene.remove(z.car);
        this._disposeObject(z.car);
        z.car = null;
      }
    }
  }

  _disposeObject(root) {
    root.traverse((o) => {
      if (o.isMesh) {
        o.geometry?.dispose();
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        mats.forEach((m) => m?.dispose());
      }
    });
  }

  // ---------------------------------------------------------------- player
  // The body capsule floats this.cfg.stepUp above the feet: anything lower (stair risers, kerbs, sills) never blocks,
  // walls and furniture taller than a step do. Feet follow the highest surface below via downward rays.
  feetY() {
    return this.collider.start.y - this.cfg.radius - this.cfg.stepUp;
  }

  setFeet(x, y, z) {
    this.collider.start.set(x, y + this.cfg.stepUp + this.cfg.radius, z);
    this.collider.end.set(x, y + this.cfg.height - this.cfg.radius, z);
    this.collider.radius = this.cfg.radius;
  }

  /** Highest surface under the player's footprint that is at most this.cfg.stepUp above the feet (or null). */
  _groundBelow(maxDrop) {
    const feet = this.feetY();
    const fromY = feet + this.cfg.stepUp + 0.05;
    const r = this.cfg.radius * 0.6;
    const cx = this.collider.start.x;
    const cz = this.collider.start.z;
    let best = null;
    for (const [ox, oz] of [[0, 0], [r, 0], [-r, 0], [0, r], [0, -r]]) {
      _ray.set(_v1.set(cx + ox, fromY, cz + oz), _down);
      const hit = this.octree.rayIntersect(_ray);
      if (!hit || hit.position.y < feet - maxDrop) continue;
      if (best === null || hit.position.y > best) best = hit.position.y;
    }
    if (!this.ride) {
      const zone = this._liftZoneAt(cx, cz);
      if (zone) {
        // The lift car is a floor too (shaft openings in slabs must not swallow the player).
        const stop = [...zone.stops].reverse().find((y) => y <= feet + 0.35);
        if (stop !== undefined) {
          zone.carY = stop;
          if (stop >= feet - maxDrop && (best === null || stop > best)) best = stop;
        }
      } else {
        // Landing sill: the shaft void is usually wider than the car; at a stop level, bridge it.
        const near = this._liftZoneAt(cx, cz, this.cfg.sill);
        const stop = near?.stops.find((y) => y >= feet - 0.1 && y <= feet + 0.35);
        if (stop !== undefined && (best === null || stop > best)) best = stop;
      }
    }
    return best;
  }

  /**
   * Spawn on the front side (+Z = engine front) facing the building, at the spot from which a person walking
   * straight in gets indoors (under a roof/slab) and deepest. Purely geometric, so it finds the gate and entrance
   * opening of any project without names; doors are passable, so the entrance reads as a free path.
   */
  respawn() {
    const b = this.buildingBox;
    const depth = b.max.z - b.min.z;
    const z0 = b.max.z + 1.2;
    const width = b.max.x - b.min.x;
    const step = Math.max(0.35, width / 60);
    const cxMid = (b.min.x + b.max.x) / 2;
    let best = { x: cxMid, score: -1, feet: this.groundY };
    for (let x = b.min.x + 0.4; x <= b.max.x - 0.4; x += step) {
      const g0 = this._groundAt(x, z0, this.groundY + 1.9);
      if (g0 === null) continue;
      this.setFeet(x, g0 + 0.01, z0);
      const start = this.octree.capsuleIntersect(this.collider);
      if (start && start.depth > 0.02) continue;
      let feet = g0;
      let travelled = 0;
      let coveredAt = -1;
      for (let z = z0 - 0.25; z > z0 - depth - 1.2; z -= 0.25) {
        const g = this._groundAt(x, z, feet + this.cfg.stepUp + 0.05);
        if (g === null || g < feet - this.cfg.stepUp - 0.05) break; // drop-off
        this.setFeet(x, g + 0.01, z);
        const hit = this.octree.capsuleIntersect(this.collider);
        if (hit && hit.depth > 0.02) break;
        feet = g;
        travelled += 0.25;
        if (coveredAt < 0) {
          _ray.set(_v1.set(x, feet + this.cfg.eye, z), _up);
          const roof = this.octree.rayIntersect(_ray);
          if (roof && roof.distance < 6) coveredAt = travelled;
        }
        if (coveredAt >= 0 && travelled - coveredAt >= 4) break; // deep enough inside
      }
      // Indoors reached beats any outdoor stroll; then depth inside; then a short approach; then the middle.
      const inside = coveredAt >= 0 ? travelled - coveredAt : -1;
      const score = coveredAt >= 0 ? 100 + inside * 2 - coveredAt * 0.05 : travelled * 0.01;
      const tieBreak = -Math.abs(x - cxMid) * 0.001;
      if (score + tieBreak > best.score) best = { x, score: score + tieBreak, feet: g0, inside };
    }
    this.setFeet(best.x, best.feet + 0.01, z0);
    this.spawnInfo = { x: Number(best.x.toFixed(2)), z: Number(z0.toFixed(2)), indoorDepthM: best.inside ?? -1 };
    this.velocity.set(0, 0, 0);
    this.yaw = 0; // camera looks toward -Z
    this.pitch = -0.05;
    this.avatarYaw = Math.PI;
    this.ride = null;
  }

  teleportTo(x, feetY, z, yaw = null) {
    this.setFeet(x, feetY, z);
    this.velocity.set(0, 0, 0);
    if (yaw !== null) this.yaw = yaw;
  }

  _groundAt(x, z, fromY) {
    _ray.set(_v1.set(x, fromY, z), _down);
    const hit = this.octree?.rayIntersect(_ray);
    return hit ? hit.position.y : null;
  }

  _liftZoneAt(x, z, margin = -0.12) {
    return (
      this.liftZones.find(
        (zn) => x > zn.minX - margin && x < zn.maxX + margin && z > zn.minZ - margin && z < zn.maxZ + margin
      ) || null
    );
  }

  /** Walls & ceilings: push the floating capsule out and remove the velocity component into the surface. */
  _collide() {
    const result = this.octree.capsuleIntersect(this.collider);
    if (!result) return null;
    const vn = result.normal.dot(this.velocity);
    if (vn < 0) this.velocity.addScaledVector(result.normal, -vn);
    if (result.depth >= 1e-10) this.collider.translate(result.normal.clone().multiplyScalar(result.depth));
    return result;
  }

  _inputVector(out) {
    let f = 0;
    let s = 0;
    if (this.keys.has('KeyW') || this.keys.has('ArrowUp')) f += 1;
    if (this.keys.has('KeyS') || this.keys.has('ArrowDown')) f -= 1;
    if (this.keys.has('KeyD')) s += 1;
    if (this.keys.has('KeyA')) s -= 1;
    if (this.joy.active) {
      f += -this.joy.y;
      s += this.joy.x;
    }
    const fwdX = -Math.sin(this.yaw);
    const fwdZ = -Math.cos(this.yaw);
    out.set(fwdX * f + Math.cos(this.yaw) * s, 0, fwdZ * f - Math.sin(this.yaw) * s);
    if (out.lengthSq() > 1) out.normalize();
    return out;
  }

  update(dt) {
    if (!this.active) return;
    const eng = this.engine;
    if (!this.ready || !this.octree) {
      eng.camera.updateMatrixWorld();
      return;
    }

    this._sigCheckT += dt;
    if (this._sigCheckT > 1.2 && !this.ride) {
      this._sigCheckT = 0;
      const sig = this._sceneSignature();
      if (sig !== this._sig) {
        const p = this.collider.start.clone();
        this._rebuildCollision();
        this.setFeet(p.x, p.y - this.cfg.radius + 0.05, p.z);
      }
    }

    // Keyboard turning (arrow keys) for users without a mouse.
    if (this.keys.has('ArrowLeft')) this.yaw += 1.9 * dt;
    if (this.keys.has('ArrowRight')) this.yaw -= 1.9 * dt;

    if (this.ride) {
      this._updateRide(dt);
    } else {
      const run = this.keys.has('ShiftLeft') || this.keys.has('ShiftRight');
      const wish = this._inputVector(_v3.set(0, 0, 0)).clone();
      const target = run ? this.cfg.run : this.cfg.walk;
      const sdt = dt / SUBSTEPS;
      for (let i = 0; i < SUBSTEPS; i += 1) {
        // Velocity: approach wish*speed on the ground, limited steering in the air.
        const k = this.onFloor ? 12 : 1.5;
        const a = 1 - Math.exp(-k * sdt);
        this.velocity.x += (wish.x * target - this.velocity.x) * a;
        this.velocity.z += (wish.z * target - this.velocity.z) * a;
        if (!this.onFloor || this.velocity.y > 0) this.velocity.y -= this.cfg.gravity * sdt;
        else this.velocity.y = 0;

        const wasOnFloor = this.onFloor;
        this.collider.translate(_v2.set(this.velocity.x * sdt, this.velocity.y * sdt, this.velocity.z * sdt));
        this._collide();

        // Feet: climb onto steps up to this.cfg.stepUp, stay glued when walking down stairs/ramps, else fall.
        const feet = this.feetY();
        const ground = this.velocity.y > 0.01 ? null : this._groundBelow(wasOnFloor ? this.cfg.stepUp + 0.05 : 0.02);
        if (ground !== null && ground >= feet - (wasOnFloor ? this.cfg.stepUp + 0.05 : 0.02)) {
          this.collider.translate(_v1.set(0, ground - feet, 0));
          this.velocity.y = 0;
          this.onFloor = true;
          // Stepping up may have pushed the head into a ceiling: resolve again.
          if (ground > feet + 0.01) this._collide();
        } else {
          this.onFloor = false;
        }
      }

      if (this.onFloor && (this.keys.has('Space') || this._jumpQueued)) {
        this.velocity.y = this.cfg.jump;
        this.onFloor = false;
      }
      this._jumpQueued = false;

      if (this.feetY() < this.groundY - 12) this.respawn();
    }

    this.currentLift = this._liftZoneAt(this.collider.start.x, this.collider.start.z);
    this._updateLiftCars();
    this._camDt = dt;
    this._updateCamera(dt);
    this._updateAvatar(dt);
    this._updateHud();
  }

  // ---------------------------------------------------------------- lift
  callLift(stopIndex) {
    const zone = this.currentLift;
    if (!zone || this.ride || !this.ready) return false;
    const to = zone.stops[stopIndex];
    if (to === undefined) return false;
    const from = this.feetY();
    if (Math.abs(to - from) < 0.3) return false;
    // Centre the rider in the car.
    const x = THREE.MathUtils.clamp(this.collider.start.x, zone.minX + this.cfg.radius + 0.1, zone.maxX - this.cfg.radius - 0.1);
    const z = THREE.MathUtils.clamp(this.collider.start.z, zone.minZ + this.cfg.radius + 0.1, zone.maxZ - this.cfg.radius - 0.1);
    this.setFeet(x, from, z);
    this.velocity.set(0, 0, 0);
    const dist = Math.abs(to - from);
    const travel = dist / THREE.MathUtils.clamp(dist / this.cfg.liftTarget, this.cfg.liftMin, this.cfg.liftMax);
    this.ride = { zone, from, to, t: 0, travel, total: travel + this.cfg.liftDoor * 2, stopIndex };
    return true;
  }

  _updateRide(dt) {
    const r = this.ride;
    r.t += dt;
    const moveT = THREE.MathUtils.clamp((r.t - this.cfg.liftDoor) / r.travel, 0, 1);
    const eased = moveT * moveT * (3 - 2 * moveT);
    const y = THREE.MathUtils.lerp(r.from, r.to, eased);
    this.setFeet(this.collider.start.x, y, this.collider.start.z);
    r.zone.carY = y;
    this.velocity.set(0, 0, 0);
    this.onFloor = true;
    if (r.t >= r.total) {
      this.setFeet(this.collider.start.x, r.to + 0.02, this.collider.start.z);
      r.zone.carY = r.to;
      this.ride = null;
    }
  }

  _updateLiftCars() {
    for (const z of this.liftZones) {
      if (z.car) z.car.position.y = z.carY;
    }
  }

  // ---------------------------------------------------------------- camera & avatar
  _updateCamera() {
    const cam = this.engine.camera;
    // Smooth the eye over stair steps (feet snap 15-20 cm per tread).
    const feet = this.feetY();
    if (this._eyeFeet === undefined || Math.abs(this._eyeFeet - feet) > 1.0 || this.ride) this._eyeFeet = feet;
    else this._eyeFeet += (feet - this._eyeFeet) * Math.min(1, (this._camDt || 0.016) * 14);
    const head = _v1.set(this.collider.start.x, this._eyeFeet + this.cfg.eye, this.collider.start.z);
    const speed = Math.hypot(this.velocity.x, this.velocity.z);
    if (this.viewMode === 'first') {
      const bob = this.onFloor && !this.ride ? Math.sin(this.walkPhase * 2) * 0.025 * Math.min(1, speed / this.cfg.walk) : 0;
      cam.position.set(head.x, head.y + bob, head.z);
      cam.rotation.set(this.pitch, this.yaw, 0, 'YXZ');
    } else {
      const dist = 2.8;
      const dir = _v2.set(Math.sin(this.yaw) * Math.cos(this.pitch), -Math.sin(this.pitch), Math.cos(this.yaw) * Math.cos(this.pitch));
      const pivot = head.clone();
      pivot.y += 0.15;
      _ray.set(pivot, dir);
      const hit = this.octree.rayIntersect(_ray);
      const d = hit && hit.distance < dist + 0.2 ? Math.max(0.35, hit.distance - 0.2) : dist;
      cam.position.copy(pivot).addScaledVector(dir, d);
      cam.rotation.set(this.pitch, this.yaw, 0, 'YXZ');
    }
    cam.updateMatrixWorld();
  }

  _updateAvatar(dt) {
    const av = this.avatar;
    if (!av) return;
    av.visible = this.viewMode === 'third';
    const speed = Math.hypot(this.velocity.x, this.velocity.z);
    this.walkPhase += dt * (2.2 + speed * 2.6) * (speed > 0.15 ? 1 : 0);
    av.position.set(this.collider.start.x, this.feetY(), this.collider.start.z);
    if (speed > 0.2) {
      const targetYaw = Math.atan2(this.velocity.x, this.velocity.z);
      let delta = targetYaw - this.avatarYaw;
      delta = Math.atan2(Math.sin(delta), Math.cos(delta));
      this.avatarYaw += delta * Math.min(1, dt * 10);
    }
    av.rotation.y = this.avatarYaw;
    const swing = speed > 0.15 && this.onFloor ? Math.sin(this.walkPhase) * Math.min(0.75, 0.25 + speed * 0.12) : 0;
    const { legL, legR, armL, armR } = av.userData.limbs;
    legL.rotation.x = swing;
    legR.rotation.x = -swing;
    armL.rotation.x = -swing * 0.8;
    armR.rotation.x = swing * 0.8;
  }

  toggleView() {
    this.viewMode = this.viewMode === 'first' ? 'third' : 'first';
    this._hudLiftSig = '';
  }

  // ---------------------------------------------------------------- input
  _bindInput() {
    const dom = this.engine.renderer.domElement;
    const isTyping = (e) => {
      const t = e.target;
      return t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
    };
    this._onKeyDown = (e) => {
      if (!this.active || isTyping(e)) return;
      const code = e.code;
      if (['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space', 'ShiftLeft', 'ShiftRight'].includes(code)) {
        this.keys.add(code);
        e.preventDefault();
      }
      if (code === 'Space') this._jumpQueued = true;
      if (code === 'KeyV' && !e.repeat) this.toggleView();
      if (code === 'KeyR' && !e.repeat) this.respawn();
      if (this.currentLift && !e.repeat) {
        const m = /^(?:Digit|Numpad)([1-9])$/.exec(code);
        if (m) this.callLift(Number(m[1]) - 1);
        const idx = this._currentStopIndex();
        if (code === 'KeyE' || code === 'PageUp') this.callLift(Math.min(this.currentLift.stops.length - 1, idx + 1));
        if (code === 'KeyQ' || code === 'PageDown') this.callLift(Math.max(0, idx - 1));
      }
    };
    this._onKeyUp = (e) => {
      this.keys.delete(e.code);
    };
    this._onBlur = () => this.keys.clear();

    let drag = null;
    this._onPDown = (e) => {
      if (!this.active || e.button !== 0) return;
      drag = { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, id: e.pointerId, type: e.pointerType };
    };
    this._onPMove = (e) => {
      if (!this.active) return;
      if (document.pointerLockElement === dom) {
        this._look(e.movementX, e.movementY, 0.0024);
        return;
      }
      if (!drag || drag.id !== e.pointerId) return;
      this._look(e.clientX - drag.x, e.clientY - drag.y, 0.0045);
      drag.x = e.clientX;
      drag.y = e.clientY;
    };
    this._onPUp = (e) => {
      if (!drag || drag.id !== e.pointerId) return;
      const moved = Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy);
      if (moved < 5 && drag.type === 'mouse' && document.pointerLockElement !== dom) {
        dom.requestPointerLock?.()?.catch?.(() => {});
      }
      drag = null;
    };
    this._onPointerLockChange = () => this._hudLiftSig = '';

    window.addEventListener('keydown', this._onKeyDown);
    window.addEventListener('keyup', this._onKeyUp);
    window.addEventListener('blur', this._onBlur);
    dom.addEventListener('pointerdown', this._onPDown);
    window.addEventListener('pointermove', this._onPMove);
    window.addEventListener('pointerup', this._onPUp);
    document.addEventListener('pointerlockchange', this._onPointerLockChange);
  }

  _unbindInput() {
    const dom = this.engine.renderer.domElement;
    window.removeEventListener('keydown', this._onKeyDown);
    window.removeEventListener('keyup', this._onKeyUp);
    window.removeEventListener('blur', this._onBlur);
    dom.removeEventListener('pointerdown', this._onPDown);
    window.removeEventListener('pointermove', this._onPMove);
    window.removeEventListener('pointerup', this._onPUp);
    document.removeEventListener('pointerlockchange', this._onPointerLockChange);
  }

  _look(dx, dy, k) {
    this.yaw -= dx * k;
    this.pitch = THREE.MathUtils.clamp(this.pitch - dy * k, -1.35, 1.25);
  }

  // ---------------------------------------------------------------- HUD
  _mountHud() {
    const host = this.engine.container;
    if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
    const hud = document.createElement('div');
    hud.className = 'walk-hud';
    hud.innerHTML = `
      <div class="walk-hud-top">
        <span class="walk-hud-badge">Tham quan</span>
        <span class="walk-hud-floor" data-walk-floor>—</span>
        <span class="walk-hud-status" data-walk-status></span>
        <div class="walk-hud-actions">
          <button type="button" class="walk-hud-btn" data-walk-view>Góc nhìn: thứ nhất</button>
          <button type="button" class="walk-hud-btn" data-walk-respawn>Về cổng</button>
          <button type="button" class="walk-hud-btn is-exit" data-walk-exit>Thoát tham quan</button>
        </div>
      </div>
      <div class="walk-hud-cross" data-walk-cross></div>
      <div class="walk-hud-lift" data-walk-lift hidden></div>
      <div class="walk-hud-help">W A S D / ↑↓ đi · chuột kéo hoặc nhấp để nhìn · Shift chạy · Space nhảy · V đổi góc nhìn · R về cổng · Esc thoát</div>
      <div class="walk-joy" data-walk-joy><div class="walk-joy-knob" data-walk-knob></div></div>
    `;
    host.appendChild(hud);
    this.hud = hud;
    this.hudEls = {
      floor: hud.querySelector('[data-walk-floor]'),
      status: hud.querySelector('[data-walk-status]'),
      lift: hud.querySelector('[data-walk-lift]'),
      view: hud.querySelector('[data-walk-view]'),
      cross: hud.querySelector('[data-walk-cross]'),
      joy: hud.querySelector('[data-walk-joy]'),
      knob: hud.querySelector('[data-walk-knob]'),
    };
    this._onHudClick = (e) => {
      const t = e.target;
      if (!(t instanceof Element)) return;
      if (t.closest('[data-walk-exit]')) {
        this.exit();
        return;
      }
      if (t.closest('[data-walk-view]')) this.toggleView();
      if (t.closest('[data-walk-respawn]')) this.respawn();
      const stopBtn = t.closest('[data-walk-stop]');
      if (stopBtn) this.callLift(Number(stopBtn.dataset.walkStop));
    };
    hud.addEventListener('click', this._onHudClick);

    // Touch joystick
    const joy = this.hudEls.joy;
    const knob = this.hudEls.knob;
    let jid = null;
    const setJoy = (e) => {
      const r = joy.getBoundingClientRect();
      const cx = r.left + r.width / 2;
      const cy = r.top + r.height / 2;
      let dx = (e.clientX - cx) / (r.width / 2);
      let dy = (e.clientY - cy) / (r.height / 2);
      const len = Math.hypot(dx, dy);
      if (len > 1) {
        dx /= len;
        dy /= len;
      }
      this.joy.x = dx;
      this.joy.y = dy;
      knob.style.transform = `translate(${dx * 34}px, ${dy * 34}px)`;
    };
    this._onJoyDown = (e) => {
      e.stopPropagation();
      jid = e.pointerId;
      joy.setPointerCapture?.(e.pointerId);
      this.joy.active = true;
      setJoy(e);
    };
    this._onJoyMove = (e) => {
      if (e.pointerId === jid) setJoy(e);
    };
    this._onJoyUp = (e) => {
      if (e.pointerId !== jid) return;
      jid = null;
      this.joy = { x: 0, y: 0, active: false };
      knob.style.transform = '';
    };
    joy.addEventListener('pointerdown', this._onJoyDown);
    joy.addEventListener('pointermove', this._onJoyMove);
    joy.addEventListener('pointerup', this._onJoyUp);
    joy.addEventListener('pointercancel', this._onJoyUp);
  }

  _unmountHud() {
    if (this.hud) {
      this.hud.removeEventListener('click', this._onHudClick);
      this.hud.remove();
    }
    this.hud = null;
    this.hudEls = null;
  }

  _setHudStatus(text) {
    if (this.hudEls?.status) this.hudEls.status.textContent = text || '';
  }

  _floorLabel(y) {
    if (!this.levels.length) return '';
    if (y < this.levels[0] - 0.5) return 'Sân / ngoài nhà';
    let idx = 0;
    this.levels.forEach((lv, i) => {
      if (y >= lv - 0.5) idx = i;
    });
    return `Tầng ${idx + 1}`;
  }

  _stopLabel(y) {
    let best = 0;
    let bestD = Infinity;
    this.levels.forEach((lv, i) => {
      const d = Math.abs(lv - y);
      if (d < bestD) {
        bestD = d;
        best = i;
      }
    });
    return bestD < 1.2 ? `Tầng ${best + 1}` : `${y.toFixed(1)} m`;
  }

  _currentStopIndex() {
    const zone = this.currentLift;
    if (!zone) return -1;
    const feet = this.feetY();
    let idx = 0;
    zone.stops.forEach((y, i) => {
      if (feet >= y - 0.35) idx = i;
    });
    return idx;
  }

  _updateHud() {
    const els = this.hudEls;
    if (!els) return;
    const floorText = this.ride ? `Thang máy → ${this._stopLabel(this.ride.to)}` : this._floorLabel(this.feetY());
    if (floorText !== this._hudFloorText) {
      this._hudFloorText = floorText;
      els.floor.textContent = floorText;
    }
    const locked = document.pointerLockElement === this.engine.renderer.domElement;
    const zone = this.currentLift;
    const sig = `${zone ? this.liftZones.indexOf(zone) : -1}|${this.ride ? 'ride' : this._currentStopIndex()}|${this.viewMode}|${locked}`;
    if (sig === this._hudLiftSig) return;
    this._hudLiftSig = sig;
    els.view.textContent = this.viewMode === 'first' ? 'Góc nhìn: thứ nhất' : 'Góc nhìn: thứ ba';
    els.cross.hidden = this.viewMode !== 'first';
    if (!zone) {
      els.lift.hidden = true;
      els.lift.innerHTML = '';
      return;
    }
    const cur = this._currentStopIndex();
    els.lift.hidden = false;
    els.lift.innerHTML = `
      <div class="walk-hud-lift-title">${this.ride ? 'Thang máy đang chạy…' : 'Thang máy — chọn tầng (phím 1–9, E lên, Q xuống)'}</div>
      <div class="walk-hud-lift-stops">
        ${zone.stops
          .map(
            (y, i) =>
              `<button type="button" class="walk-hud-stop ${i === cur && !this.ride ? 'is-here' : ''}" data-walk-stop="${i}" ${this.ride ? 'disabled' : ''}>${i + 1}<small>${this._stopLabel(y)}</small></button>`
          )
          .join('')}
      </div>`;
  }
}
