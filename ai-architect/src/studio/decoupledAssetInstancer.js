import * as THREE from 'three';

/** Boundary adapter from OpenBIM `design_spec.json` (`mm, Z-up`) to Three.js (`m, Y-up`). Never mutate `design_spec.json` coords! */
export function mmToThree(xMm = 0, yMm = 0, zMm = 0) {
  return [Number(xMm) / 1000.0, Number(zMm) / 1000.0, -Number(yMm) / 1000.0];
}

export function threeToMm(xM = 0, yM = 0, zM = 0) {
  return [Math.round(Number(xM) * 1000.0), Math.round(-Number(zM) * 1000.0), Math.round(Number(yM) * 1000.0)];
}

const _dummyPos = new THREE.Vector3();
const _dummyQuat = new THREE.Quaternion();
const _dummyEuler = new THREE.Euler();
const _dummyScale = new THREE.Vector3();
const _dummyMat4 = new THREE.Matrix4();

function createProceduralProxyMesh(meta = {}) {
  const dims = Array.isArray(meta.dimensions_mm) && meta.dimensions_mm.length >= 3
    ? meta.dimensions_mm
    : [800, 600, 750];
  const w = Math.max(0.18, Number(dims[0]) / 1000);
  const d = Math.max(0.18, Number(dims[1]) / 1000);
  const h = Math.max(0.18, Number(dims[2]) / 1000);
  const geo = new THREE.BoxGeometry(w, h, d);
  geo.translate(0, h * 0.5, 0);
  const colorBySub = {
    sofa: 0x9aa4b2,
    bed: 0xd6c7b2,
    dining: 0xb68d65,
    toilet: 0xeff3f7,
    basin: 0xe6edf2,
    kitchen: 0x8b6f52,
    wardrobe: 0xa4896c,
  };
  const col = colorBySub[String(meta.subtype || '').toLowerCase()] || 0xbec7d5;
  const mat = new THREE.MeshStandardMaterial({
    color: col,
    roughness: 0.65,
    metalness: 0.08,
  });
  return { geometry: geo, material: mat };
}

function extractFirstMeshFromGltf(rootObj) {
  let found = null;
  rootObj?.traverse?.((child) => {
    if (!found && child.isMesh && child.geometry) {
      found = child;
    }
  });
  if (!found) return null;
  const clonedGeo = found.geometry.clone();
  found.updateMatrixWorld(true);
  clonedGeo.applyMatrix4(found.matrixWorld);
  return {
    geometry: clonedGeo,
    material: found.material,
  };
}

/**
 * Decoupled Asset Instancer:
 * - Loads each unique `asset_id` proxy GLB once into `assetCache` (with instant procedural fallback).
 * - Renders N furniture/landscape instances via `THREE.InstancedMesh` (1 draw call per unique asset_id).
 * - Supports O(1) transform updates and emits minimal JSON transform patches for server High-Poly Cycles.
 */
export class DecoupledAssetInstancer {
  constructor(parentGroup, { gltfLoader = null, onInstanceUpdated = null } = {}) {
    this.parentGroup = parentGroup;
    this.gltfLoader = gltfLoader;
    this.onInstanceUpdated = onInstanceUpdated;
    this.assetCache = new Map(); // assetId -> { geometry, material }
    this.instancedMeshes = new Map(); // assetId -> THREE.InstancedMesh
    this.instanceMap = new Map(); // instanceId -> { assetId, index, data }
    this.dirtyIds = new Set();
    this.proxyCacheHits = 0;
  }

  clear() {
    this.instancedMeshes.forEach((im) => {
      this.parentGroup?.remove?.(im);
      im.geometry?.dispose?.();
      if (Array.isArray(im.material)) im.material.forEach((m) => m?.dispose?.());
      else im.material?.dispose?.();
    });
    this.instancedMeshes.clear();
    this.instanceMap.clear();
    this.dirtyIds.clear();
  }

  async _resolveProxyGeometry(assetId, meta) {
    if (this.assetCache.has(assetId)) {
      this.proxyCacheHits += 1;
      return this.assetCache.get(assetId);
    }
    if (this.gltfLoader && meta?.proxy_url) {
      try {
        const gltf = await this.gltfLoader.loadAsync(meta.proxy_url);
        const extracted = extractFirstMeshFromGltf(gltf?.scene);
        if (extracted) {
          this.assetCache.set(assetId, extracted);
          return extracted;
        }
      } catch {
        // Fallback smoothly to dimensioned proxy box when offline or uncached
      }
    }
    const fallback = createProceduralProxyMesh(meta);
    this.assetCache.set(assetId, fallback);
    return fallback;
  }

  async loadManifest(manifest) {
    this.clear();
    if (!manifest || !Array.isArray(manifest.instances)) {
      return this.getStats();
    }
    const catalog = manifest.asset_catalog || {};
    const grouped = new Map();
    manifest.instances.forEach((inst) => {
      const aid = String(inst.asset_id || inst.sku || 'GENERIC');
      if (!grouped.has(aid)) grouped.set(aid, []);
      grouped.get(aid).push(inst);
    });

    for (const [assetId, list] of grouped.entries()) {
      const proto = await this._resolveProxyGeometry(assetId, catalog[assetId] || {});
      const mesh = new THREE.InstancedMesh(proto.geometry, proto.material, list.length);
      mesh.name = `InstancedProxy_${assetId}`;
      mesh.castShadow = true;
      mesh.receiveShadow = true;

      list.forEach((inst, idx) => {
        const p = inst.position_m || [0, 0, 0];
        const r = inst.rotation_rad || [0, 0, 0];
        const s = inst.scale || [1, 1, 1];
        _dummyPos.set(Number(p[0]) || 0, Number(p[1]) || 0, Number(p[2]) || 0);
        _dummyEuler.set(Number(r[0]) || 0, Number(r[1]) || 0, Number(r[2]) || 0, 'XYZ');
        _dummyQuat.setFromEuler(_dummyEuler);
        _dummyScale.set(Number(s[0]) || 1, Number(s[1]) || 1, Number(s[2]) || 1);
        _dummyMat4.compose(_dummyPos, _dummyQuat, _dummyScale);
        mesh.setMatrixAt(idx, _dummyMat4);

        this.instanceMap.set(String(inst.id), {
          assetId,
          index: idx,
          data: {
            id: String(inst.id),
            asset_id: assetId,
            position_m: [_dummyPos.x, _dummyPos.y, _dummyPos.z],
            rotation_rad: [_dummyEuler.x, _dummyEuler.y, _dummyEuler.z],
            scale: [_dummyScale.x, _dummyScale.y, _dummyScale.z],
          },
        });
      });

      mesh.instanceMatrix.needsUpdate = true;
      this.instancedMeshes.set(assetId, mesh);
      this.parentGroup?.add?.(mesh);
    }
    return this.getStats();
  }

  updateInstanceTransform(instanceId, { position_m, rotation_rad, scale } = {}) {
    const rec = this.instanceMap.get(String(instanceId));
    if (!rec) return false;
    const im = this.instancedMeshes.get(rec.assetId);
    if (!im) return false;

    if (Array.isArray(position_m) && position_m.length >= 3) {
      rec.data.position_m = [Number(position_m[0]), Number(position_m[1]), Number(position_m[2])];
    }
    if (Array.isArray(rotation_rad) && rotation_rad.length >= 3) {
      rec.data.rotation_rad = [Number(rotation_rad[0]), Number(rotation_rad[1]), Number(rotation_rad[2])];
    }
    if (Array.isArray(scale) && scale.length >= 3) {
      rec.data.scale = [Number(scale[0]), Number(scale[1]), Number(scale[2])];
    }

    _dummyPos.set(...rec.data.position_m);
    _dummyEuler.set(...rec.data.rotation_rad, 'XYZ');
    _dummyQuat.setFromEuler(_dummyEuler);
    _dummyScale.set(...rec.data.scale);
    _dummyMat4.compose(_dummyPos, _dummyQuat, _dummyScale);
    im.setMatrixAt(rec.index, _dummyMat4);
    im.instanceMatrix.needsUpdate = true;
    this.dirtyIds.add(String(instanceId));
    this.onInstanceUpdated?.(rec.data);
    return true;
  }

  exportTransformPatch({ clearDirty = false } = {}) {
    const out = [];
    this.dirtyIds.forEach((id) => {
      const rec = this.instanceMap.get(id);
      if (rec) out.push({ ...rec.data });
    });
    if (clearDirty) this.dirtyIds.clear();
    return out;
  }

  getStats() {
    return {
      uniqueAssets: this.instancedMeshes.size,
      totalInstances: this.instanceMap.size,
      drawCalls: this.instancedMeshes.size,
      proxyCacheHits: this.proxyCacheHits,
      dirtyCount: this.dirtyIds.size,
    };
  }
}
