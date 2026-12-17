import * as THREE from 'three';

const F1_ENCLOSURE_PARTS = new Set(['wall', 'column', 'interior', 'stairs']);

/**
 * Computes the exact camera goal & bounds for a backend `blueprint3d` model
 * so CadGeometryEngine and House3DEngine frame the house identically.
 */
export function computeBlueprintFinalCamera(bp) {
  const floors = Math.max(1, Number(bp?.floors) || 1);
  const spanW = Math.max(4.0, Number(bp?.width) || 5.2);
  const spanL = Math.max(6.0, Number(bp?.depth) || 12.0);
  const flH = Math.max(2.7, Number(bp?.floorHeight) || 3.45);
  const totalH = floors * flH;

  const bounds = bp?.bounds || {
    min: [-spanW / 2, 0, -spanL / 2],
    max: [spanW / 2, totalH + 1.5, spanL / 2],
  };
  const bSpanX = Math.max(4.5, (bounds.max?.[0] ?? spanW / 2) - (bounds.min?.[0] ?? -spanW / 2));
  const bSpanY = Math.max(3.5, (bounds.max?.[1] ?? totalH) - (bounds.min?.[1] ?? 0));
  const bSpanZ = Math.max(6.0, (bounds.max?.[2] ?? spanL / 2) - (bounds.min?.[2] ?? -spanL / 2));

  const cam = bp?.camera;
  if (cam?.position && cam?.target) {
    const tgt = new THREE.Vector3(cam.target[0], cam.target[1], cam.target[2]);
    const pos = new THREE.Vector3(cam.position[0], cam.position[1], cam.position[2]);
    pos.sub(tgt).multiplyScalar(1.22).add(tgt);
    return {
      pos: [pos.x, pos.y, pos.z],
      target: [tgt.x, tgt.y, tgt.z],
      bounds,
      bSpanX,
      bSpanY,
      bSpanZ,
      floors,
      spanW,
      spanL,
      flH,
      totalH,
    };
  }

  const spanMax = Math.max(bSpanX, bSpanY * 1.45, bSpanZ);
  return {
    pos: [-spanMax * 0.84, Math.max(6.5, bSpanY * 0.85 + 3.4), spanMax * 1.32],
    target: [0, bSpanY * 0.44, 0.2],
    bounds,
    bSpanX,
    bSpanY,
    bSpanZ,
    floors,
    spanW,
    spanL,
    flH,
    totalH,
  };
}

/**
 * Pure non-mutating sanitizer guaranteeing no exterior tree (trunk or foliage)
 * sits inside the enclosed ground-floor house footprint or pokes through a pitched roof.
 */
export function sanitizeExteriorTreesInBlueprint(bp) {
  const rawElems = Array.isArray(bp?.elements) ? bp.elements : [];
  if (rawElems.length === 0) return [];

  const cloned = rawElems.map((el) => ({
    ...el,
    pos: Array.isArray(el.pos) ? [...el.pos] : [0, 0, 0],
    size: Array.isArray(el.size) ? [...el.size] : el.size,
  }));

  const fallbackW = Math.max(4.0, Number(bp?.width) || 5.2);
  const fallbackL = Math.max(6.0, Number(bp?.depth) || 12.0);
  let minX = Infinity;
  let maxX = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;

  cloned.forEach((el) => {
    const fl = Number(el.floor ?? 1);
    if (fl !== 1) return;
    if (!F1_ENCLOSURE_PARTS.has(String(el.partId || ''))) return;
    if (el.tag === 'party_wall' || el.tag === 'front_wall') return;
    const pos = el.pos || [0, 0, 0];
    const sz = el.size;
    if (!Array.isArray(sz) || sz.length < 3) return;
    minX = Math.min(minX, Number(pos[0]) - Number(sz[0]) * 0.5);
    maxX = Math.max(maxX, Number(pos[0]) + Number(sz[0]) * 0.5);
    minZ = Math.min(minZ, Number(pos[2]) - Number(sz[2]) * 0.5);
    maxZ = Math.max(maxZ, Number(pos[2]) + Number(sz[2]) * 0.5);
  });

  if (!Number.isFinite(minX) || maxX - minX < 1.5) {
    minX = -fallbackW * 0.5;
    maxX = fallbackW * 0.5;
  }
  if (!Number.isFinite(minZ) || maxZ - minZ < 1.5) {
    minZ = -fallbackL * 0.5;
    maxZ = fallbackL * 0.5;
  }

  const hasPitchedRoof = cloned.some(
    (el) => el.kind === 'hip_roof' || el.kind === 'gable_roof'
  );

  // Cluster ground exterior tree elements & any rooftop trees colliding with pitched roofs
  const clusters = new Map();
  const untaggedWood = [];
  let untaggedParts = [];

  cloned.forEach((el) => {
    if (el.partId !== 'greenery') return;
    const tag = String(el.tag || '');
    if (tag === 'pergola_canopy' || tag === 'vine') return;
    const fl = Number(el.floor ?? 0);
    const py = Number(el.pos?.[1] || 0);
    const isGroundTree = fl <= 1 && py < 3.2;
    const isClippedRoofTree = hasPitchedRoof && fl >= 99;
    if (!isGroundTree && !isClippedRoofTree) return;

    if (el.treeId) {
      const k = String(el.treeId);
      if (!clusters.has(k)) clusters.set(k, []);
      clusters.get(k).push(el);
    } else if (el.matKind === 'wood') {
      untaggedWood.push(el);
    } else {
      untaggedParts.push(el);
    }
  });

  untaggedWood.forEach((wEl, idx) => {
    const wx = Number(wEl.pos[0] || 0);
    const wz = Number(wEl.pos[2] || 0);
    const grp = [wEl];
    const nextRemaining = [];
    untaggedParts.forEach((pEl) => {
      const px = Number(pEl.pos[0] || 0);
      const pz = Number(pEl.pos[2] || 0);
      if (Math.hypot(px - wx, pz - wz) <= 1.45) {
        grp.push(pEl);
      } else {
        nextRemaining.push(pEl);
      }
    });
    untaggedParts = nextRemaining;
    clusters.set(`_untagged_${idx}`, grp);
  });

  clusters.forEach((grp) => {
    const trunks = grp.filter((e) => e.matKind === 'wood');
    const anchor = trunks[0] || grp[0];
    if (!anchor) return;
    const tx = Number(anchor.pos[0] || 0);
    const tz = Number(anchor.pos[2] || 0);
    const maxRad = grp.reduce((acc, e) => Math.max(acc, Number(e.rBot) || 0.45), 0.75);
    const clearance = Math.max(1.05, maxRad + 0.22);
    const wasRooftop = Number(anchor.floor ?? 0) >= 99;

    const inX = tx > minX - clearance && tx < maxX + clearance;
    const inZ = tz > minZ - clearance && tz < maxZ + clearance;
    if (!wasRooftop && !(inX && inZ)) return;

    const candidates = [
      { x: tx, z: maxZ + clearance + 0.18, w: 0.85 },
      { x: maxX + clearance + 0.18, z: tz, w: 0.9 },
      { x: minX - clearance - 0.18, z: tz, w: 0.9 },
      { x: tx, z: minZ - clearance - 0.18, w: 1.15 },
    ];
    let best = candidates[0];
    let bestScore = Infinity;
    candidates.forEach((c) => {
      const sc = Math.hypot(c.x - tx, c.z - tz) * c.w;
      if (sc < bestScore) {
        bestScore = sc;
        best = c;
      }
    });

    const dx = best.x - tx;
    const dz = best.z - tz;
    const minElemBottomY = wasRooftop
      ? grp.reduce((m, e) => Math.min(m, Number(e.pos[1] || 0) - Number(e.h || 0) * 0.5), Infinity)
      : 0;
    const dy = wasRooftop && Number.isFinite(minElemBottomY) ? -minElemBottomY : 0;

    grp.forEach((e) => {
      e.pos = [
        Number((Number(e.pos[0] || 0) + dx).toFixed(4)),
        Number((Number(e.pos[1] || 0) + dy).toFixed(4)),
        Number((Number(e.pos[2] || 0) + dz).toFixed(4)),
      ];
      e.floor = 0;
    });
  });

  // Runtime vertical gap sealer for legacy saved blueprints (floor-to-floor & top-floor-to-roof)
  const ignoreGapTags = new Set(['veranda_awning', 'sloped_awning', 'left_blade_fin', 'party_wall', 'yard_turf', 'front_court', 'driveway']);
  let maxFloorNum = 1;
  cloned.forEach((el) => {
    const fl = Number(el.floor ?? 1);
    if (fl >= 1 && fl < 99 && fl > maxFloorNum) maxFloorNum = fl;
  });

  for (let f = 1; f < maxFloorNum; f += 1) {
    let prevTop = -Infinity;
    let nextBot = Infinity;
    cloned.forEach((el) => {
      const fl = Number(el.floor ?? 1);
      const pid = String(el.partId || '');
      if ((pid !== 'wall' && pid !== 'slab') || ignoreGapTags.has(String(el.tag || ''))) return;
      if (!Array.isArray(el.size) || el.size.length < 3) return;
      const py = Number(el.pos?.[1] || 0);
      const sy = Number(el.size[1] || 0);
      if (fl === f) prevTop = Math.max(prevTop, py + sy * 0.5);
      else if (fl === f + 1) nextBot = Math.min(nextBot, py - sy * 0.5);
    });
    const flGap = nextBot - prevTop;
    if (Number.isFinite(prevTop) && Number.isFinite(nextBot) && flGap > 0.015 && flGap < 0.4) {
      cloned.forEach((el) => {
        if (Number(el.floor ?? 1) !== f || String(el.partId || '') !== 'wall') return;
        if (ignoreGapTags.has(String(el.tag || '')) || !Array.isArray(el.size) || el.size.length < 3) return;
        const py = Number(el.pos?.[1] || 0);
        const sy = Number(el.size[1] || 0);
        if (py + sy * 0.5 >= prevTop - 0.05) {
          el.size[1] = Number((sy + flGap).toFixed(4));
          el.pos[1] = Number((py + flGap * 0.5).toFixed(4));
        }
      });
    }
  }

  let topStructY = -Infinity;
  let minRoofY = Infinity;
  cloned.forEach((el) => {
    const fl = Number(el.floor ?? 1);
    const pid = String(el.partId || '');
    const tag = String(el.tag || '');
    if (ignoreGapTags.has(tag)) return;
    if (fl < 99 && (pid === 'wall' || pid === 'slab' || pid === 'cornice')) {
      if (Array.isArray(el.size) && el.size.length >= 2) {
        topStructY = Math.max(topStructY, Number(el.pos?.[1] || 0) + Number(el.size[1] || 0) * 0.5);
      }
    } else if (fl >= 99 && (pid === 'roof' || pid === 'cornice')) {
      const k = String(el.kind || '');
      const py = Number(el.pos?.[1] || 0);
      const sy = Array.isArray(el.size) && el.size.length >= 2 ? Number(el.size[1] || 0) : 0;
      const ymin = k === 'hip_roof' || k === 'gable_roof' ? py : py - sy * 0.5;
      minRoofY = Math.min(minRoofY, ymin);
    }
  });
  const roofGap = minRoofY - topStructY;
  if (Number.isFinite(topStructY) && Number.isFinite(minRoofY) && roofGap > 0.015 && roofGap < 0.65) {
    cloned.forEach((el) => {
      if (Number(el.floor ?? 1) >= 99 && Array.isArray(el.pos)) {
        el.pos[1] = Number((Number(el.pos[1] || 0) - roofGap).toFixed(4));
      }
    });
  }

  return cloned;
}

export function createBlueprintTexture(kind, maxAnisotropy = 4) {
  if (!['wall', 'wood', 'soffit', 'stone', 'roof'].includes(String(kind || ''))) return null;
  if (typeof document === 'undefined') return null;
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
  tex.anisotropy = maxAnisotropy || 4;
  return tex;
}

export function createBlueprintMaterial(matKind, palette, { colorOverride = null, textureGetter = null } = {}) {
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
    stone: 0.7,
    wood: 0.54,
    soffit: 0.5,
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
  const tex = typeof textureGetter === 'function' ? textureGetter(matKind) : null;
  return new THREE.MeshStandardMaterial({
    color: hex,
    map: tex || null,
    roughness: roughnessMap[matKind] ?? 0.65,
    metalness: metalnessMap[matKind] ?? 0.06,
  });
}

export function makeSegmentCylinderGeo(a, b, radius, radialSegs = 7) {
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

export function createTrueHipRoofGeometry(w, l, h) {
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
        [fl, fr, rA],
        [fr, br, rA],
        [br, rB, rA],
        [br, bl, rB],
        [bl, fl, rB],
        [fl, rA, rB],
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

export function buildJapaneseHipRoofGroup(
  targetGroup,
  spanW,
  spanL,
  ridgeH,
  roofMat,
  { addSecondaryFront = false, registerMesh = null } = {}
) {
  const reg = typeof registerMesh === 'function' ? registerMesh : () => {};
  const eaveW = spanW + 1.05;
  const eaveL = spanL + 1.05;
  const { geo, rA, rB, fl, fr, br, bl } = createTrueHipRoofGeometry(eaveW, eaveL, ridgeH);
  const mainRoof = new THREE.Mesh(geo, roofMat);
  mainRoof.position.y = 0.08;
  mainRoof.castShadow = true;
  mainRoof.receiveShadow = true;
  reg('roof', mainRoof, true);
  targetGroup.add(mainRoof);

  const soffitMesh = new THREE.Mesh(
    new THREE.BoxGeometry(eaveW - 0.14, 0.08, eaveL - 0.14),
    new THREE.MeshStandardMaterial({ color: 0xba8856, roughness: 0.56, metalness: 0.04 })
  );
  soffitMesh.position.y = 0.04;
  reg('facade', soffitMesh, true);
  targetGroup.add(soffitMesh);

  const fasciaMat = new THREE.MeshStandardMaterial({ color: 0x2c323b, roughness: 0.42, metalness: 0.35 });
  const fascia = new THREE.Mesh(new THREE.BoxGeometry(eaveW + 0.08, 0.16, eaveL + 0.08), fasciaMat);
  fascia.position.y = 0.08;
  reg('roof', fascia, true, true);
  targetGroup.add(fascia);

  const ledRim = new THREE.Mesh(
    new THREE.BoxGeometry(eaveW - 0.36, 0.04, eaveL - 0.36),
    new THREE.MeshBasicMaterial({ color: 0xffd79c })
  );
  ledRim.position.y = 0.02;
  reg('roof', ledRim, false, true);
  targetGroup.add(ledRim);

  const capMat = new THREE.MeshStandardMaterial({ color: 0x323942, roughness: 0.38, metalness: 0.42 });
  const addRidgeSeg = (p1, p2, rad = 0.08) => {
    const segGeo = makeSegmentCylinderGeo(
      new THREE.Vector3(p1[0], p1[1] + 0.09, p1[2]),
      new THREE.Vector3(p2[0], p2[1] + 0.09, p2[2]),
      rad,
      8
    );
    if (segGeo) {
      const seg = new THREE.Mesh(segGeo, capMat);
      reg('roof', seg, true, true);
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
    const sub = createTrueHipRoofGeometry(subW + 0.65, subL + 0.65, ridgeH * 0.66);
    const subMesh = new THREE.Mesh(sub.geo, roofMat.clone());
    subMesh.position.set(spanW * 0.18, 0.0, spanL * 0.3);
    subMesh.castShadow = true;
    reg('roof', subMesh, true);
    targetGroup.add(subMesh);
  }
}

export function buildPitchedGableRoofGroup(
  targetGroup,
  spanW,
  spanL,
  ridgeH,
  roofMat,
  {
    overhangX = 0.48,
    overhangZ = 0.48,
    addFrontSubGable = false,
    standingSeam = false,
    registerMesh = null,
  } = {}
) {
  const reg = typeof registerMesh === 'function' ? registerMesh : () => {};
  const halfSpan = spanW * 0.5 + overhangX;
  const totalDepth = spanL + overhangZ * 2;
  const slopeAngle = Math.atan2(ridgeH, halfSpan);
  const slopeLen = Math.hypot(halfSpan, ridgeH) + 0.08;

  const wallShape = new THREE.Shape();
  wallShape.moveTo(-spanW * 0.5, 0);
  wallShape.lineTo(0, ridgeH - 0.04);
  wallShape.lineTo(spanW * 0.5, 0);
  wallShape.closePath();
  const gableWallGeo = new THREE.ExtrudeGeometry(wallShape, { depth: spanL, bevelEnabled: false });
  gableWallGeo.translate(0, 0, -spanL * 0.5);
  const gableWall = new THREE.Mesh(
    gableWallGeo,
    new THREE.MeshStandardMaterial({ color: 0xf2eee7, roughness: 0.76, metalness: 0.02 })
  );
  gableWall.castShadow = true;
  reg('walls', gableWall, true);
  targetGroup.add(gableWall);

  const soffitMat = new THREE.MeshStandardMaterial({ color: 0xb98654, roughness: 0.54, metalness: 0.04 });
  [-1, 1].forEach((side) => {
    const slopeWing = new THREE.Mesh(new THREE.BoxGeometry(slopeLen, 0.13, totalDepth), roofMat.clone());
    slopeWing.position.set(side * halfSpan * 0.5, ridgeH * 0.5 + 0.02, 0);
    slopeWing.rotation.z = -side * slopeAngle;
    slopeWing.castShadow = true;
    slopeWing.receiveShadow = true;
    reg('roof', slopeWing, true);
    targetGroup.add(slopeWing);

    const soffit = new THREE.Mesh(new THREE.BoxGeometry(slopeLen - 0.12, 0.05, totalDepth - 0.12), soffitMat);
    soffit.position.set(side * halfSpan * 0.5, ridgeH * 0.5 - 0.04, 0);
    soffit.rotation.z = -side * slopeAngle;
    reg('facade', soffit, true);
    targetGroup.add(soffit);

    const ribCount = standingSeam ? 7 : 6;
    const ribMat = new THREE.MeshStandardMaterial({ color: 0x2c333c, roughness: 0.42, metalness: 0.38 });
    for (let r = 0; r < ribCount; r += 1) {
      const rz = -totalDepth * 0.44 + (r / Math.max(1, ribCount - 1)) * (totalDepth * 0.88);
      const rib = new THREE.Mesh(new THREE.BoxGeometry(slopeLen - 0.06, 0.045, 0.065), ribMat);
      rib.position.set(side * halfSpan * 0.5, ridgeH * 0.5 + 0.10, rz);
      rib.rotation.z = -side * slopeAngle;
      reg('roof', rib, true, true);
      targetGroup.add(rib);
    }
  });

  const ridgeCap = new THREE.Mesh(
    new THREE.CylinderGeometry(0.11, 0.11, totalDepth + 0.08, 12),
    new THREE.MeshStandardMaterial({ color: 0x2c333c, roughness: 0.36, metalness: 0.45 })
  );
  ridgeCap.rotation.x = Math.PI / 2;
  ridgeCap.position.set(0, ridgeH + 0.06, 0);
  reg('roof', ridgeCap, true, true);
  targetGroup.add(ridgeCap);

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
    subWallGeo.translate(0, 0, subZ - (subDepth * 0.86) * 0.5);
    const subWall = new THREE.Mesh(
      subWallGeo,
      new THREE.MeshStandardMaterial({ color: 0xf2eee7, roughness: 0.76, metalness: 0.02 })
    );
    subWall.castShadow = true;
    reg('walls', subWall, true);
    targetGroup.add(subWall);

    [-1, 1].forEach((side) => {
      const wing = new THREE.Mesh(new THREE.BoxGeometry(subSlopeLen, 0.12, subDepth), roofMat.clone());
      wing.position.set(side * subHalf * 0.5, subH * 0.5 + 0.02, subZ);
      wing.rotation.z = -side * subAngle;
      wing.castShadow = true;
      reg('roof', wing, true);
      targetGroup.add(wing);

      const subSoffit = new THREE.Mesh(new THREE.BoxGeometry(subSlopeLen - 0.1, 0.045, subDepth - 0.1), soffitMat);
      subSoffit.position.set(side * subHalf * 0.5, subH * 0.5 - 0.04, subZ);
      subSoffit.rotation.z = -side * subAngle;
      reg('facade', subSoffit, true);
      targetGroup.add(subSoffit);
    });

    const subRidge = new THREE.Mesh(
      new THREE.CylinderGeometry(0.085, 0.085, subDepth + 0.06, 10),
      new THREE.MeshStandardMaterial({ color: 0x2c333c, roughness: 0.36, metalness: 0.45 })
    );
    subRidge.rotation.x = Math.PI / 2;
    subRidge.position.set(0, subH + 0.05, subZ);
    reg('roof', subRidge, true, true);
    targetGroup.add(subRidge);
  }
}

export function buildCurvedCornerSlabGeo(sx, sy, sz, cornerR, corners = {}) {
  const hw = sx * 0.5;
  const hd = sz * 0.5;
  const r = Math.min(cornerR || 0.7, hw * 0.45, hd * 0.45);
  const shape = new THREE.Shape();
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

/**
 * Instantiates any single element from `blueprint3d.elements` as an identical Three.js Object3D.
 */
export function buildBlueprintElementObject(
  el,
  bp,
  { makeMaterial, onSubMesh = null, onElementMesh = null } = {}
) {
  const pal = bp?.palette || {};
  const pos = el.pos || [0, 0, 0];
  const matFn =
    typeof makeMaterial === 'function'
      ? makeMaterial
      : (kind, override) => createBlueprintMaterial(kind, pal, { colorOverride: override });

  if (el.kind === 'hip_roof') {
    const baseSz = el.baseSize || [el.size?.[0] || 4, el.size?.[2] || 4];
    const ridgeH = Number(el.size?.[1]) || 1.5;
    const sub = new THREE.Group();
    sub.position.set(pos[0], pos[1], pos[2]);
    const mat = matFn('roof', el.colorHex || null);
    buildJapaneseHipRoofGroup(sub, baseSz[0], baseSz[1], ridgeH, mat, {
      addSecondaryFront: false,
      registerMesh: onSubMesh,
    });
    return sub;
  }

  if (el.kind === 'gable_roof') {
    const baseSz = el.baseSize || [el.size?.[0] || 4, el.size?.[2] || 4];
    const ridgeH = Number(el.size?.[1]) || 1.6;
    const ov = Number(el.overhang ?? 0.45);
    const ridgeAxis = String(el.ridgeAxis || 'x').toLowerCase();
    const sub = new THREE.Group();
    sub.position.set(pos[0], pos[1], pos[2]);
    const mat = matFn('roof', el.colorHex || null);
    if (ridgeAxis === 'x') {
      sub.rotation.y = Math.PI / 2;
      buildPitchedGableRoofGroup(sub, baseSz[1], baseSz[0], ridgeH, mat, {
        overhangX: ov,
        overhangZ: ov,
        standingSeam: Boolean(bp?.archetypeId?.includes('prefab')),
        registerMesh: onSubMesh,
      });
    } else {
      buildPitchedGableRoofGroup(sub, baseSz[0], baseSz[1], ridgeH, mat, {
        overhangX: ov,
        overhangZ: ov,
        standingSeam: Boolean(bp?.archetypeId?.includes('prefab')),
        registerMesh: onSubMesh,
      });
    }
    return sub;
  }

  let geo;
  if (el.kind === 'cylinder') {
    geo = new THREE.CylinderGeometry(
      Number(el.rTop) || 0.2,
      Number(el.rBot) || 0.2,
      Number(el.h) || 0.5,
      Math.max(6, Number(el.radial) || 10)
    );
  } else if (el.kind === 'curved_corner_slab') {
    const s = el.size || [4, 0.25, 4];
    geo = buildCurvedCornerSlabGeo(s[0], s[1], s[2], el.cornerR, el.corners || {});
  } else {
    const s = el.size || [1, 1, 1];
    geo = new THREE.BoxGeometry(s[0], s[1], s[2]);
  }

  const matKind = String(el.matKind || 'wall');
  const mat = matFn(matKind, el.colorHex || null);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.set(pos[0], pos[1], pos[2]);
  if (el.rotY) mesh.rotation.y = el.rotY;
  if (el.rotZ) mesh.rotation.z = el.rotZ;
  if (el.pitchDeg && el.rotX == null) {
    mesh.rotation.x = (-Number(el.pitchDeg) * Math.PI) / 180;
  }
  if (el.rotX) mesh.rotation.x = el.rotX;
  mesh.castShadow = matKind !== 'railing_glass' && matKind !== 'water' && matKind !== 'yard';
  mesh.receiveShadow = true;
  if (typeof onElementMesh === 'function') {
    onElementMesh(el, mesh);
  }
  return mesh;
}
