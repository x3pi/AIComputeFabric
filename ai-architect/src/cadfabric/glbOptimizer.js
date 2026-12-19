import { compileWalkRules, resolveWalkProfile, walkTagFromObject } from '../studio/walkProfile.js';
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

  // Fallback heuristic for Sovereign & legacy GLBs without CF_STOREY_ prefixes
  const rawName = `${obj.name || ''} ${obj.parent?.name || ''} ${obj.material?.name || ''}`;
  const u = rawName.toUpperCase();
  let storeyId = 'F1';
  const sm = STOREY_TOKEN_RE.exec(rawName);
  if (sm) {
    const tok = sm[1].toUpperCase();
    storeyId = tok === 'RF' ? 'ROOF' : tok;
  } else if (/ROOF|PERGOLA|CROWN|PARAPET|CEILING/.test(u)) {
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
  if (/BIM_EQ_UG|BIM_EQ_SEPTIC|BIM_EQ_CLEANWATER|BIM_PIPE|BIM_MEPSHAFT|BIM_ELECPANEL/.test(u)) partId = 'mepCore';
  else if (/BIM_COL|BIM_BEAM/.test(u)) partId = 'structCore';
  else if (/GATE|FENCE|LS-GATE|LS-FENCE/.test(u)) partId = 'gateFence';
  else if (/TREE|LEAF|FROND|PLANT|GARDEN|PLANTER|HEDGE|YARD|KOI|FOLIAGE/.test(u)) partId = 'garden';
  else if (/ENV_FLOORSLAB|ENV_PLINTH|ENV_OAKDECK|ENV_DECKSUBFRAME|INT_FLOOR|INT_KITCHENFLOOR|INT_BATHROOMTILEFLOOR|BIM_SLAB_F\d|FLOORFINISH|FLOORSLAB|PLINTH/.test(u)) partId = 'floor';
  else if (/RAIL|BALUSTER|HANDRAIL/.test(u)) partId = 'railing';
  else if (/BALC|LOGGIA|TERRACE/.test(u)) partId = 'balcony';
  else if (/MAIN_DOOR|DOOR-MAIN|ENTRANCE|SHOPFRONT/.test(u) || (/DOOR/.test(u) && storeyId === 'F1')) partId = 'mainDoor';
  else if (/WIN|GLAZ|GLASS|SKYLIGHT|CURTAIN/.test(u)) partId = 'windows';
  else if (/ROOF|PERGOLA|CROWN|EAVE|ENV_CEILING|CEILING|INT_OAKCEILINGBEAM|INT_PENDANT/.test(u)) {
    partId = 'roof';
    storeyId = 'ROOF';
  } else if (/FAC_|FACADE|LOUVER|PILASTER|SPANDREL|SIGN|CANOPY|WOOD|SOFFIT/.test(u)) partId = 'facade';
  else if (/WALL|W-F|W_F|STUCCOSHELL|PORTICO|PORTAL|CLADDING/.test(u)) partId = storeyId === 'ROOF' ? 'roof' : 'walls';
  else if (/DOOR/.test(u)) partId = 'mainDoor';

  return {
    storeyId,
    partId,
    storeyIndex: storeyIdToIndex(storeyId),
  };
}

function classifyVisibilityLayer(obj, storeyId, partId) {
  const names = [];
  let cur = obj;
  while (cur) {
    if (cur.name) names.push(cur.name);
    cur = cur.parent;
  }
  if (obj.material?.name) names.push(obj.material.name);
  const u = names.join(' ').toUpperCase();

  const isUndergroundCore = /BIM_EQ_UG|BIM_EQ_SEPTIC|BIM_EQ_CLEANWATER|UNDERGROUND_TANK|SEPTIC_TANK|MANHOLE/.test(u);
  const isConcealedBimCore =
    isUndergroundCore ||
    partId === 'mepCore' ||
    partId === 'structCore' ||
    /BIM_PIPE|BIM_MEPSHAFT|BIM_ELECPANEL|BIM_COL|BIM_BEAM/.test(u);

  const isLandOrPorch = /(?:^|\s)(?:LAND_|PORCH_)|SHRUB|TREE|FERN|HEDGE|BOULDER|GRASS|BOLLARD/.test(u);
  const isRoofOrCeiling =
    !isLandOrPorch &&
    (/ENV_ROOF|ENV_CEILING|CEILING|FASCIA|SOFFIT|CHARCOALCAP|ROOF_TANK|ROOFTANK|SOLAR_HEATER|SOLARHEATER|BIM_SLAB_ROOF|INT_OAKCEILINGBEAM|INT_PENDANT|\bROOF\b|PERGOLA|CROWN|PARAPET|CANOPY|EAVE/.test(u) ||
      storeyId === 'ROOF' ||
      partId === 'roof');

  const isFloorOrPlinth =
    !isRoofOrCeiling &&
    /ENV_FLOORSLAB|ENV_PLINTH|ENV_OAKDECK|ENV_DECKSUBFRAME|INT_FLOOR|INT_KITCHENFLOOR|INT_BATHROOMTILEFLOOR|BIM_SLAB_F\d|FLOORFINISH|FLOORSLAB|PLINTH|CONCRETE_SLAB|PAVER/.test(u);

  const isInteriorPartition =
    !isRoofOrCeiling &&
    !isFloorOrPlinth &&
    /INT_WINGPARTITIONS|INT_SPINESTUCCOCORE|INT_LIVINGVERTICALOAKSLATS|INT_VERTICALOAKSLATBACKING|INT_INTERIORDOOR|INT_WCCLOSETCASEDTRIM|BIM_INTWALL/.test(u);

  const isInteriorObject =
    !isRoofOrCeiling &&
    !isFloorOrPlinth &&
    !isInteriorPartition &&
    !/(?:INT_SHEERCURTAINS|INT_CURTAINRODS)/.test(u) &&
    (/(?:^|\s)(?:INT_|PORCH_)|BIM_TOILET|BIM_BASIN|BIM_SHOWER|BIM_BED|BIM_SOFA|BIM_DIN|BIM_KIT|BIM_DESK|BIM_WARDROBE/.test(u));

  const isExteriorWallShell =
    !isRoofOrCeiling &&
    !isFloorOrPlinth &&
    !isInteriorObject &&
    !isInteriorPartition &&
    !isLandOrPorch &&
    !isConcealedBimCore &&
    (/ENV_STUCCOSHELL|ENV_OAKCLADDINGWALL|ENV_PORCHBACKSTUCCO|ENV_PORTICOARCHFRAME|ENV_FRONTRIGHTARCHPORTAL|ENV_LEFT|ENV_REAR|ENV_RIGHT|ENV_CFRAME|ENV_BLADE|ENV_F\d|FAC_|INT_SHEERCURTAINS|INT_CURTAINRODS|\bWALL\b|W-F\d|W_F\d|BIM_EXTWALL|PORTAL|LOUVER|CLADDING|MULLION|GLASS|GLAZ|WIN|DOOR|SILL|HEAD|JAMB|SCONCE/.test(u) ||
      partId === 'walls' ||
      partId === 'facade' ||
      partId === 'windows' ||
      partId === 'mainDoor');

  const visLayer = isUndergroundCore
    ? 'underground'
    : isConcealedBimCore
    ? 'concealed_core'
    : isRoofOrCeiling
    ? 'roof'
    : isExteriorWallShell
    ? 'extwall'
    : isFloorOrPlinth
    ? 'floor'
    : isInteriorPartition
    ? 'intwall'
    : isInteriorObject
    ? 'interior'
    : 'other';

  return {
    isRoofOrCeiling,
    isFloorOrPlinth,
    isInteriorObject,
    isInteriorPartition,
    isExteriorWallShell,
    isUndergroundCore,
    isConcealedBimCore,
    visLayer,
  };
}

function classifyBuildStage(obj, storeyId, storeyIndex, partId) {
  const names = [];
  let cur = obj;
  while (cur) {
    if (cur.name) names.push(cur.name);
    cur = cur.parent;
  }
  if (obj.material?.name) names.push(obj.material.name);
  const u = names.join(' ').toUpperCase();

  // Stage 0: Foundation, Plinth & Paving / Driveway / Entry Steps
  if (/BIM_EQ_UG|SEPTIC|FOUNDATION|FOOTING|PILE|PLINTH|FLOORSLAB_F1|SLAB_F1|LAWN|DRIVE|PAVER|ENTRYSTEP|STEPLED/.test(u)) {
    const subGroup = /BIM_EQ_UG|SEPTIC|FOUNDATION|FOOTING|PILE/.test(u)
      ? 'ug'
      : /PLINTH|FLOORSLAB_F1|SLAB_F1/.test(u)
      ? 'plinth'
      : 'paving';
    const buildSubRank = subGroup === 'ug' ? 0.0 : subGroup === 'plinth' ? 0.45 : 0.8;
    return { buildStage: 0, buildSubGroup: subGroup, buildSubRank, buildMotion: 'rise' };
  }

  // Stage 1: Open Structural Skeleton (Columns, Beams, Stairs & MEP Risers / Panels)
  if (/BIM_COL|COLUMN|BIM_BEAM|BEAM|BIM_STAIR|STAIR|BIM_MEPSHAFT|BIM_PIPE|BIM_ELECPANEL/.test(u)) {
    const subGroup = /COL/.test(u)
      ? 'col'
      : /BEAM/.test(u)
      ? 'beam'
      : /STAIR/.test(u)
      ? 'stair'
      : 'mep_core';
    const buildSubRank =
      subGroup === 'col' ? 0.05 : subGroup === 'beam' ? 0.35 : subGroup === 'stair' ? 0.6 : 0.82;
    const buildMotion = subGroup === 'beam' ? 'drop' : 'rise';
    return { buildStage: 1, buildSubGroup: subGroup, buildSubRank, buildMotion };
  }

  // Stage 4 (Gate): Gate piers, posts & slats checked before general LAND_* foliage
  if (/LAND_GATE/.test(u)) {
    return { buildStage: 4, buildSubGroup: 'railing', buildSubRank: 0.88, buildMotion: 'pop' };
  }

  // Stage 6: Trees, Shrubs, Planters, Boulders & Garden Bollards (checked BEFORE Roof/WALL/CURTAIN)
  if (/(?:^|\s)LAND_|TREE|SHRUB|FERN|PLANT|VINE|BOULDER|ROCK|HEDGE|HYDRA|GRASS|FLOWER|PLANTER|POT|BALBOX|BOLLARD|GARDEN|FOLIAGE|LEAF|LEAVES/.test(u) || partId === 'garden') {
    const isPlanter = /BALBOX|BALPOT|PLANTER|BOULDER|ROCK|BEDMOUND|SOIL|TROUGH/.test(u);
    const isTreeLight = /TREE|BOLLARD|LAND_F3/.test(u);
    const subGroup = isPlanter ? 'planter' : isTreeLight ? 'tree_light' : 'greenery';
    const buildSubRank = isPlanter ? 0.15 : isTreeLight ? 0.85 : 0.5;
    return {
      buildStage: 6,
      buildSubGroup: subGroup,
      buildSubRank,
      buildMotion: isPlanter ? 'rise' : 'bloom',
    };
  }

  // Stage 3: Roof Deck, Sloped Canopy & Teak Soffit Slats
  if (
    /(?:ENV_ROOF|ENV_CANOPY|ROOF|CANOPY|PARAPET|PERGOLA)|(?:^|[\s_-])(?:EAVE|CROWN)(?:$|[\s_-])/.test(u) ||
    partId === 'roof' ||
    storeyId === 'ROOF'
  ) {
    const isSlat = /SLAT|SOFFIT|TEAK|PERGOLA/.test(u);
    return {
      buildStage: 3,
      buildSubGroup: isSlat ? 'roof_slat' : 'roof_deck',
      buildSubRank: isSlat ? 0.75 : 0.25,
      buildMotion: 'drop',
    };
  }

  // Stage 5: Interiors, Sanitary Fixtures, Chandeliers & Curtains (check before glass/doors)
  if (/(?:^|\s)INT_|BIM_TOILET|BIM_BASIN|BIM_SHOWER|BIM_DIN|BIM_BED|BIM_DESK|BIM_KIT|BIM_WARDROBE|BIM_EQ|SOFA|TABLE|CHAIR|CURTAIN|CHANDELIER|FURN/.test(u)) {
    const subGroup = /TOILET|BASIN|SHOWER|BIM_EQ/.test(u)
      ? 'sanitary'
      : /CURTAIN|CHANDELIER/.test(u)
      ? 'decor'
      : 'furniture';
    const buildSubRank = subGroup === 'sanitary' ? 0.15 : subGroup === 'furniture' ? 0.5 : 0.85;
    return { buildStage: 5, buildSubGroup: subGroup, buildSubRank, buildMotion: 'settle' };
  }

  // Stage 4: Facade Frames, Glazing, Louvers & Railings
  if (/(?:^|\s)FAC_|MULLION|GLASS|GLAZ|HANDLE|LOUVER|BALGLASS|RAIL|SPIGOT|HANDRAIL|PICKET|PORTAL|SLATERETURN|JAMB|SILL|HEAD|GATE|FENCE|DOOR|WIN/.test(u) && !/(?:^|\s)ENV_/.test(u)) {
    const subGroup = /RAIL|SPIGOT|HANDRAIL|PICKET|BALGLASS|GATE|FENCE/.test(u)
      ? 'railing'
      : /LOUVER/.test(u)
      ? 'louver'
      : /GLASS|GLAZ|HANDLE|DOOR|WIN/.test(u)
      ? 'glass'
      : 'portal';
    const buildSubRank =
      subGroup === 'portal' ? 0.1 : subGroup === 'glass' ? 0.38 : subGroup === 'louver' ? 0.65 : 0.85;
    return { buildStage: 4, buildSubGroup: subGroup, buildSubRank, buildMotion: 'pop' };
  }

  // Stage 2: Floor Slabs, Ceilings, Interior Partition Walls & Envelope Walls
  if (/(?:^|\s)ENV_|BIM_INTWALL|ENV_FLOORSLAB|ENV_FLOORFINISH|ENV_CEILTRAY|ENV_LEFT|ENV_REAR|ENV_RIGHT|ENV_CFRAME|ENV_BLADE|ENV_F3|\bWALL\b|SLAB/.test(u)) {
    const isSlab = /SLAB|FLOORFINISH|CEILTRAY/.test(u);
    return {
      buildStage: 2,
      buildSubGroup: isSlab ? 'slab' : 'wall',
      buildSubRank: isSlab ? 0.2 : 0.6,
      buildMotion: 'rise',
    };
  }

  if (['windows', 'mainDoor', 'railing', 'gateFence', 'facade', 'balcony'].includes(partId)) {
    return { buildStage: 4, buildSubGroup: 'portal', buildSubRank: 0.4, buildMotion: 'pop' };
  }
  return {
    buildStage: 2,
    buildSubGroup: 'wall',
    buildSubRank: 0.5,
    buildMotion: 'rise',
  };
}

function centerMeshOnBottomPivot(geo, mesh) {
  geo.computeBoundingBox();
  const bb = geo.boundingBox;
  let px = 0;
  let py = 0;
  let pz = 0;
  if (bb && !bb.isEmpty()) {
    px = (bb.min.x + bb.max.x) * 0.5;
    py = bb.min.y;
    pz = (bb.min.z + bb.max.z) * 0.5;
    geo.translate(-px, -py, -pz);
    geo.computeBoundingBox();
  }
  geo.computeBoundingSphere();
  mesh.position.set(px, py, pz);
  return { x: px, y: py, z: pz };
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

/**
 * Walkthrough tag carried through merging (merged meshes lose their source names): the pipeline stamp
 * (node extras aicf_walk) wins, else the GLB's own embedded profile rules, else the bundled default profile.
 */
function classifyWalkTag(obj, rules) {
  return walkTagFromObject(obj, rules);
}

function buildOptimizedTemplate(gltfScene, siteW, siteL) {
  gltfScene.updateMatrixWorld(true);
  const embeddedWalkProfile = gltfScene.userData?.aicf_walk_profile || null;
  const walkRules = compileWalkRules(resolveWalkProfile(embeddedWalkProfile));

  const buckets = new Map();
  const unmerged = [];

  gltfScene.traverse((obj) => {
    if (!obj.isMesh || !obj.geometry || isContextSubtree(obj)) return;
    if (/^(?:src_|proto_|scatter_src|gn_src)/i.test(obj.name || '')) return;
    const mBox = new THREE.Box3().setFromObject(obj);
    if (!mBox.isEmpty() && (mBox.max.y < -4.0 || mBox.min.y > 60.0)) return;
    const baseTag = classifyMeshStoreyAndPart(obj);
    const stageTag = classifyBuildStage(obj, baseTag.storeyId, baseTag.storeyIndex, baseTag.partId);
    const visTag = classifyVisibilityLayer(obj, baseTag.storeyId, baseTag.partId);
    const tag = { ...baseTag, ...stageTag, ...visTag, walkTag: classifyWalkTag(obj, walkRules) };
    if (Array.isArray(obj.material)) {
      unmerged.push({ obj, tag });
      return;
    }
    const mat = obj.material;
    if (!mat) return;
    const key = `${tag.storeyId}::${tag.partId}::${tag.visLayer}::${tag.buildStage}::${tag.buildSubGroup}::${tag.walkTag}::${mat.uuid}`;
    if (!buckets.has(key)) {
      buckets.set(key, {
        storeyId: tag.storeyId,
        storeyIndex: tag.storeyIndex,
        partId: tag.partId,
        buildStage: tag.buildStage,
        buildSubGroup: tag.buildSubGroup,
        buildSubRank: tag.buildSubRank,
        buildMotion: tag.buildMotion,
        visLayer: tag.visLayer,
        isRoofOrCeiling: tag.isRoofOrCeiling,
        isFloorOrPlinth: tag.isFloorOrPlinth,
        isInteriorObject: tag.isInteriorObject,
        isInteriorPartition: tag.isInteriorPartition,
        isExteriorWallShell: tag.isExteriorWallShell,
        isUndergroundCore: tag.isUndergroundCore,
        isConcealedBimCore: tag.isConcealedBimCore,
        walkTag: tag.walkTag,
        material: mat,
        entries: [],
      });
    }
    buckets.get(key).entries.push({ geo: obj.geometry, mesh: obj });
  });

  const mergedGroup = new THREE.Group();
  mergedGroup.name = 'CadFabricOptimizedRoot';

  for (const bucket of buckets.values()) {
    const {
      storeyId,
      storeyIndex,
      partId,
      buildStage,
      buildSubGroup,
      buildSubRank,
      buildMotion,
      visLayer,
      isRoofOrCeiling,
      isFloorOrPlinth,
      isInteriorObject,
      isInteriorPartition,
      isExteriorWallShell,
      isUndergroundCore,
      isConcealedBimCore,
      walkTag,
      material,
      entries,
    } = bucket;
    const attachMeta = (m, basePos) => {
      m.userData = {
        ...m.userData,
        storeyId,
        storeyIndex,
        partId,
        buildStage,
        buildSubGroup,
        buildSubRank,
        buildMotion,
        visLayer,
        isRoofOrCeiling,
        isFloorOrPlinth,
        isInteriorObject,
        isInteriorPartition,
        isExteriorWallShell,
        isUndergroundCore,
        isConcealedBimCore,
        walkTag,
        basePos,
        pivotMinY: basePos.y,
        baseY: basePos.y,
        isCfPart: true,
      };
      return m;
    };

    if (entries.length === 1) {
      const { geo, mesh } = entries[0];
      const clonedGeo = geo.clone();
      clonedGeo.applyMatrix4(mesh.matrixWorld);
      const m = new THREE.Mesh(clonedGeo, material.clone());
      const basePos = centerMeshOnBottomPivot(clonedGeo, m);
      attachMeta(m, basePos);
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
      const m = new THREE.Mesh(merged, material.clone());
      const basePos = centerMeshOnBottomPivot(merged, m);
      attachMeta(m, basePos);
      m.name = `cf_merged_${storeyId}_${partId}_${buildSubGroup}_${mergedGroup.children.length}`;
      const r = merged.boundingSphere?.radius || 0;
      m.castShadow = !material.transparent && r >= 2.2;
      m.receiveShadow = true;
      mergedGroup.add(m);
    } else {
      geos.forEach((g) => g.dispose());
      entries.forEach(({ geo, mesh }) => {
        const c = geo.clone();
        c.applyMatrix4(mesh.matrixWorld);
        const m = new THREE.Mesh(c, material.clone());
        const basePos = centerMeshOnBottomPivot(c, m);
        attachMeta(m, basePos);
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
    const basePos = centerMeshOnBottomPivot(c, m);
    m.userData = {
      ...m.userData,
      storeyId: tag.storeyId,
      storeyIndex: tag.storeyIndex,
      partId: tag.partId,
      buildStage: tag.buildStage,
      buildSubGroup: tag.buildSubGroup,
      buildSubRank: tag.buildSubRank,
      buildMotion: tag.buildMotion,
      visLayer: tag.visLayer,
      isRoofOrCeiling: tag.isRoofOrCeiling,
      isFloorOrPlinth: tag.isFloorOrPlinth,
      isInteriorObject: tag.isInteriorObject,
      isInteriorPartition: tag.isInteriorPartition,
      isExteriorWallShell: tag.isExteriorWallShell,
      isUndergroundCore: tag.isUndergroundCore,
      isConcealedBimCore: tag.isConcealedBimCore,
      walkTag: tag.walkTag,
      basePos,
      pivotMinY: basePos.y,
      baseY: basePos.y,
      isCfPart: true,
    };
    m.castShadow = false;
    m.receiveShadow = true;
    mergedGroup.add(m);
  });

  mergedGroup.updateMatrixWorld(true);

  // Auto-detect already-centered Sovereign Studio GLB vs legacy [0..W, 0..-D] OpenBIM GLB
  const rawBox = new THREE.Box3().setFromObject(mergedGroup);
  const rawCenter = new THREE.Vector3();
  rawBox.getCenter(rawCenter);
  const alreadyCentered = rawBox.min.x < -0.5 && rawBox.max.x > 0.5 && rawBox.min.z < -0.5 && rawBox.max.z > 0.5;
  if (alreadyCentered) {
    mergedGroup.position.set(-rawCenter.x, 0, -rawCenter.z);
  } else {
    mergedGroup.position.set(-siteW / 2, 0, siteL / 2);
  }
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
      size: { x: size.x || siteW, y: Math.max(box.max.y || 0, size.y || 4.0, 3.2), z: size.z || siteL },
      center: { x: center.x, y: center.y, z: center.z },
    },
    drawCalls: mergedGroup.children.length,
    walkProfile: embeddedWalkProfile,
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
    if (obj.isMesh && obj.userData?.basePos) {
      obj.userData = {
        ...obj.userData,
        basePos: { ...obj.userData.basePos },
      };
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
    walkProfile: entry.walkProfile || null,
  }));
}

export function applyClippingPlaneToGroup(group, plane) {
  if (!group) return;
  const planes = Array.isArray(plane) ? plane.filter(Boolean) : (plane ? [plane] : []);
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
  const planes = Array.isArray(clipPlane) ? clipPlane.filter(Boolean) : (clipPlane ? [clipPlane] : []);
  const key = `${opacity.toFixed(2)}::${planes.length ? `clip${planes.length}` : 'none'}`;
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
      clippingPlanes: planes,
    });
    mat.userData._isSharedXray = true;
    xrayMaterialCache.set(key, mat);
  } else {
    mat.clippingPlanes = planes;
  }
  return mat;
}

/**
 * Toggles translucent structural/MEP X-Ray mode on a loaded CadFabric GLB group
 * while preserving original PBR materials for instant restoration on Stage 02/03/05/09.
 */
export function setCadFabricGlbXray(group, enabled, opacity = 0.16, clipPlane = null) {
  if (!group) return;
  const planes = Array.isArray(clipPlane) ? clipPlane.filter(Boolean) : (clipPlane ? [clipPlane] : []);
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
