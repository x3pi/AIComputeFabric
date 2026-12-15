import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const sharedLoader = new GLTFLoader();
const optimizedTemplateCache = new Map();

const CONTEXT_DROP_RE = /^(CTX_(?!ShopPlinth)|AVZ_CTX_|ReflStreetTree_)/i;
const CF_TAG_RE = /CF_STOREY_([A-Za-z0-9]+)__CF_PART_([A-Za-z0-9]+)/;
const STOREY_TOKEN_RE = /(?:^|[_-])(F\d{1,2}|ROOF|RF|B\d)(?:$|[_-])/i;

function isContextSubtree(obj) {
  let cur = obj;
  while (cur) {
    if (cur.name && CONTEXT_DROP_RE.test(cur.name)) {
      return true;
    }
    cur = cur.parent;
  }
  return false;
}

function storeyIdToIndex(storeyId) {
  if (!storeyId || storeyId === 'ROOF' || storeyId === 'RF') return 99;
  const m = /^F(\d+)$/i.exec(storeyId);
  if (m) return Math.max(0, Number(m[1]) - 1);
  return 0;
}

function classifyMeshStoreyAndPart(obj) {
  let cur = obj;
  while (cur) {
    if (cur.name) {
      const m = CF_TAG_RE.exec(cur.name);
      if (m) {
        return {
          storeyId: m[1].toUpperCase(),
          partId: m[2],
          storeyIndex: storeyIdToIndex(m[1].toUpperCase()),
        };
      }
    }
    cur = cur.parent;
  }

  // Fallback heuristic for legacy GLBs without CF_STOREY_ prefixes
  const rawName = `${obj.name || ''} ${obj.parent?.name || ''} ${obj.material?.name || ''}`;
  const u = rawName.toUpperCase();
  let storeyId = 'F1';
  const sm = STOREY_TOKEN_RE.exec(rawName);
  if (sm) {
    const tok = sm[1].toUpperCase();
    storeyId = tok === 'RF' ? 'ROOF' : tok;
  } else if (/ROOF|PERGOLA|CROWN|PARAPET/.test(u)) {
    storeyId = 'ROOF';
  } else if (obj.geometry) {
    obj.geometry.computeBoundingBox();
    const box = obj.geometry.boundingBox;
    if (box) {
      const cy = ((box.min.y + box.max.y) * 0.5) + (obj.matrixWorld?.elements?.[13] || 0);
      if (cy >= 10.5) storeyId = 'ROOF';
      else if (cy >= 7.1) storeyId = 'F3';
      else if (cy >= 3.7) storeyId = 'F2';
      else storeyId = 'F1';
    }
  }

  let partId = 'facade';
  if (/GATE|FENCE|LS-GATE|LS-FENCE/.test(u)) partId = 'gateFence';
  else if (/TREE|LEAF|FROND|PLANT|GARDEN|PLANTER|HEDGE|YARD|KOI|FOLIAGE/.test(u)) partId = 'garden';
  else if (/RAIL|BALUSTER|HANDRAIL/.test(u)) partId = 'railing';
  else if (/BALC|LOGGIA|TERRACE/.test(u)) partId = 'balcony';
  else if (/MAIN_DOOR|DOOR-MAIN|ENTRANCE|SHOPFRONT/.test(u) || (/DOOR/.test(u) && storeyId === 'F1')) partId = 'mainDoor';
  else if (/WIN|GLAZ|GLASS|SKYLIGHT|CURTAIN/.test(u)) partId = 'windows';
  else if (/ROOF|PERGOLA|CROWN|EAVE/.test(u)) {
    partId = 'roof';
    storeyId = 'ROOF';
  } else if (/FAC_|FACADE|LOUVER|PILASTER|SPANDREL|SIGN|CANOPY|WOOD|SOFFIT/.test(u)) partId = 'facade';
  else if (/WALL|SLAB|PLINTH|W-F|W_F/.test(u)) partId = storeyId === 'ROOF' ? 'roof' : 'walls';
  else if (/DOOR/.test(u)) partId = 'mainDoor';

  return {
    storeyId,
    partId,
    storeyIndex: storeyIdToIndex(storeyId),
  };
}

function normalizeGeometryForMerge(rawGeo, meshMatrixWorld, includeUv) {
  let g = rawGeo.index ? rawGeo.toNonIndexed() : rawGeo.clone();
  g.applyMatrix4(meshMatrixWorld);

  if (!g.getAttribute('normal')) {
    g.computeVertexNormals();
  }

  const keep = new Set(['position', 'normal']);
  if (includeUv && g.getAttribute('uv')) {
    keep.add('uv');
  }
  for (const attrName of Object.keys(g.attributes)) {
    if (!keep.has(attrName)) {
      g.deleteAttribute(attrName);
    }
  }
  g.morphAttributes = {};
  return g;
}

function buildOptimizedTemplate(gltfScene, siteW, siteL) {
  gltfScene.updateMatrixWorld(true);

  const buckets = new Map(); // `${storeyId}::${partId}::${matUuid}` -> { storeyId, storeyIndex, partId, material, entries }
  const unmerged = [];

  gltfScene.traverse((obj) => {
    if (!obj.isMesh || !obj.geometry || isContextSubtree(obj)) return;
    const tag = classifyMeshStoreyAndPart(obj);
    if (Array.isArray(obj.material)) {
      unmerged.push({ obj, tag });
      return;
    }
    const mat = obj.material;
    if (!mat) return;
    const key = `${tag.storeyId}::${tag.partId}::${mat.uuid}`;
    if (!buckets.has(key)) {
      buckets.set(key, {
        storeyId: tag.storeyId,
        storeyIndex: tag.storeyIndex,
        partId: tag.partId,
        material: mat,
        entries: [],
      });
    }
    buckets.get(key).entries.push({ geo: obj.geometry, mesh: obj });
  });

  const mergedGroup = new THREE.Group();
  mergedGroup.name = 'CadFabricOptimizedRoot';

  for (const { storeyId, storeyIndex, partId, material, entries } of buckets.values()) {
    const attachMeta = (m) => {
      m.userData = {
        ...m.userData,
        storeyId,
        storeyIndex,
        partId,
        baseY: 0,
        isCfPart: true,
      };
      return m;
    };

    if (entries.length === 1) {
      const { geo, mesh } = entries[0];
      const clonedGeo = geo.clone();
      clonedGeo.applyMatrix4(mesh.matrixWorld);
      clonedGeo.computeBoundingSphere();
      const m = attachMeta(new THREE.Mesh(clonedGeo, material.clone()));
      m.name = mesh.name || `cf_${storeyId}_${partId}`;
      const r = clonedGeo.boundingSphere?.radius || 0;
      m.castShadow = !material.transparent && r >= 2.2;
      m.receiveShadow = true;
      mergedGroup.add(m);
      continue;
    }

    const allHaveUv = entries.every((e) => Boolean(e.geo.getAttribute('uv')));
    const geos = entries.map((e) => normalizeGeometryForMerge(e.geo, e.mesh.matrixWorld, allHaveUv));
    let merged = null;
    try {
      merged = mergeGeometries(geos, false);
    } catch {
      merged = null;
    }

    if (merged) {
      geos.forEach((g) => g.dispose());
      merged.computeBoundingSphere();
      const m = attachMeta(new THREE.Mesh(merged, material.clone()));
      m.name = `cf_merged_${storeyId}_${partId}_${mergedGroup.children.length}`;
      const r = merged.boundingSphere?.radius || 0;
      m.castShadow = !material.transparent && r >= 2.2;
      m.receiveShadow = true;
      mergedGroup.add(m);
    } else {
      geos.forEach((g) => g.dispose());
      entries.forEach(({ geo, mesh }) => {
        const c = geo.clone();
        c.applyMatrix4(mesh.matrixWorld);
        const m = attachMeta(new THREE.Mesh(c, material.clone()));
        m.name = mesh.name || `cf_${storeyId}_${partId}`;
        m.castShadow = false;
        m.receiveShadow = true;
        mergedGroup.add(m);
      });
    }
  }

  unmerged.forEach(({ obj: mesh, tag }) => {
    const c = mesh.geometry.clone();
    c.applyMatrix4(mesh.matrixWorld);
    const mats = Array.isArray(mesh.material) ? mesh.material.map((m) => m.clone()) : mesh.material.clone();
    const m = new THREE.Mesh(c, mats);
    m.userData = {
      ...m.userData,
      storeyId: tag.storeyId,
      storeyIndex: tag.storeyIndex,
      partId: tag.partId,
      baseY: 0,
      isCfPart: true,
    };
    m.castShadow = false;
    m.receiveShadow = true;
    mergedGroup.add(m);
  });

  // Translate from Blender [0..W, 0..+Y up, 0..-D] to centered Three.js [-W/2..W/2, 0..+Y, -D/2..D/2]
  mergedGroup.position.set(-siteW / 2, 0, siteL / 2);
  mergedGroup.updateMatrixWorld(true);

  const box = new THREE.Box3().setFromObject(mergedGroup);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  return {
    template: mergedGroup,
    bounds: {
      min: box.min.clone(),
      max: box.max.clone(),
      size: { x: size.x || siteW, y: size.y || 14.5, z: size.z || siteL },
      center: { x: center.x, y: center.y, z: center.z },
    },
    drawCalls: mergedGroup.children.length,
  };
}

function cloneOptimizedGroup(template) {
  const cloned = template.clone(true);
  cloned.traverse((obj) => {
    if (obj.isMesh && obj.material) {
      obj.material = Array.isArray(obj.material)
        ? obj.material.map((m) => m.clone())
        : obj.material.clone();
    }
  });
  return cloned;
}

/**
 * Loads, strips neighbor/street context, merges meshes by (storeyId, partId, material.uuid), and caches the optimized GLB.
 */
export function loadOptimizedCadFabricGlb(url, { siteW = 5, siteL = 18 } = {}) {
  if (!url) return Promise.reject(new Error('Missing GLB url'));
  const cacheKey = `${url}::${siteW}x${siteL}`;
  if (!optimizedTemplateCache.has(cacheKey)) {
    const p = new Promise((resolve, reject) => {
      sharedLoader.load(
        url,
        (gltf) => {
          try {
            resolve(buildOptimizedTemplate(gltf.scene, siteW, siteL));
          } catch (err) {
            reject(err);
          }
        },
        undefined,
        (err) => {
          optimizedTemplateCache.delete(cacheKey);
          reject(err);
        }
      );
    });
    optimizedTemplateCache.set(cacheKey, p);
  }

  return optimizedTemplateCache.get(cacheKey).then((entry) => ({
    scene: cloneOptimizedGroup(entry.template),
    bounds: entry.bounds,
    drawCalls: entry.drawCalls,
  }));
}

export function applyClippingPlaneToGroup(group, plane) {
  if (!group) return;
  const planes = plane ? [plane] : [];
  group.traverse((obj) => {
    if (obj.isMesh) {
      const mats = [];
      if (obj.material) {
        if (Array.isArray(obj.material)) mats.push(...obj.material);
        else mats.push(obj.material);
      }
      if (obj.userData._cfOrigMaterial) {
        if (Array.isArray(obj.userData._cfOrigMaterial)) mats.push(...obj.userData._cfOrigMaterial);
        else mats.push(obj.userData._cfOrigMaterial);
      }
      mats.forEach((m) => {
        if (m) m.clippingPlanes = planes;
      });
    }
  });
}

const xrayMaterialCache = new Map();

function getSharedXrayMaterial(opacity, clipPlane) {
  const key = `${opacity.toFixed(2)}::${clipPlane ? 'clip' : 'none'}`;
  let mat = xrayMaterialCache.get(key);
  if (!mat) {
    mat = new THREE.MeshStandardMaterial({
      color: 0xd6dfe7,
      transparent: true,
      opacity,
      depthWrite: false,
      roughness: 0.6,
      metalness: 0.08,
      side: THREE.FrontSide,
      clippingPlanes: clipPlane ? [clipPlane] : [],
    });
    mat.userData._isSharedXray = true;
    xrayMaterialCache.set(key, mat);
  } else {
    mat.clippingPlanes = clipPlane ? [clipPlane] : [];
  }
  return mat;
}

/**
 * Toggles translucent structural/MEP X-Ray mode on a loaded CadFabric GLB group
 * while preserving original PBR materials for instant restoration on Stage 02/03/05/09.
 */
export function setCadFabricGlbXray(group, enabled, opacity = 0.16, clipPlane = null) {
  if (!group) return;
  const planes = clipPlane ? [clipPlane] : [];
  group.traverse((obj) => {
    if (!obj.isMesh) return;
    if (enabled) {
      if (!obj.userData._cfOrigMaterial && obj.material) {
        obj.userData._cfOrigMaterial = obj.material;
        obj.userData._cfOrigCastShadow = obj.castShadow;
      }
      const sharedXray = getSharedXrayMaterial(opacity, clipPlane);
      obj.userData._sharedXrayMat = sharedXray;
      if (obj.userData._cfHighlightXrayMat) {
        obj.userData._cfHighlightXrayMat.clippingPlanes = planes;
        obj.material = obj.userData._cfHighlightXrayMat;
      } else {
        obj.material = sharedXray;
      }
      obj.castShadow = false;
      obj.renderOrder = 1;
    } else if (obj.userData._cfOrigMaterial) {
      if (obj.userData._cfHighlightXrayMat) {
        obj.userData._cfHighlightXrayMat.dispose();
        delete obj.userData._cfHighlightXrayMat;
      }
      delete obj.userData._sharedXrayMat;
      obj.material = obj.userData._cfOrigMaterial;
      obj.castShadow = Boolean(obj.userData._cfOrigCastShadow);
      obj.renderOrder = 0;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      mats.forEach((m) => {
        if (m) m.clippingPlanes = planes;
      });
    }
  });
}
