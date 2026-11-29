// Mesh processing helpers + dedicated Web Worker for 60fps CAD viewing.
// Works both as an imported ES module (main thread fallback / BVH queries)
// and inside a module Worker (`new Worker("./mesh_worker.js", { type: "module" })`).

const _BVH_STACK = new Int32Array(128);

function _triNormal(ax, ay, az, bx, by, bz, cx, cy, cz) {
  const abx = bx - ax, aby = by - ay, abz = bz - az;
  const acx = cx - ax, acy = cy - ay, acz = cz - az;
  return [
    aby * acz - abz * acy,
    abz * acx - abx * acz,
    abx * acy - aby * acx,
  ];
}

function _computeBbox(posArr) {
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  for (let i = 0; i < posArr.length; i += 3) {
    const x = posArr[i], y = posArr[i + 1], z = posArr[i + 2];
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
    if (z < minZ) minZ = z;
    if (z > maxZ) maxZ = z;
  }
  return new Float32Array([minX, minY, minZ, maxX, maxY, maxZ]);
}

function _sphereFromBox(posArr, bbox) {
  const cx = 0.5 * (bbox[0] + bbox[3]);
  const cy = 0.5 * (bbox[1] + bbox[4]);
  const cz = 0.5 * (bbox[2] + bbox[5]);
  let maxR2 = 0;
  for (let i = 0; i < posArr.length; i += 3) {
    const dx = posArr[i] - cx;
    const dy = posArr[i + 1] - cy;
    const dz = posArr[i + 2] - cz;
    const r2 = dx * dx + dy * dy + dz * dz;
    if (r2 > maxR2) maxR2 = r2;
  }
  return new Float32Array([cx, cy, cz, Math.sqrt(maxR2)]);
}

/**
 * Extract crease and boundary line segment positions without allocating string keys.
 * Returns a flat Float32Array [x0,y0,z0, x1,y1,z1, ...].
 */
export function buildCreaseEdges(posArr, idxArr, bbox, thresholdDeg = 30) {
  if (!posArr || posArr.length < 9) return new Float32Array(0);
  const triCount = idxArr ? ((idxArr.length / 3) | 0) : ((posArr.length / 9) | 0);
  if (triCount < 1) return new Float32Array(0);

  const bb = (bbox && bbox.length >= 6) ? bbox : _computeBbox(posArr);
  const minX = bb[0], minY = bb[1], minZ = bb[2];
  const span = Math.max(bb[3] - minX, bb[4] - minY, bb[5] - minZ, 1e-6);
  const invSpan = 65535 / span;

  const vCount = (posArr.length / 3) | 0;
  const canonOfVert = new Uint32Array(vCount);
  const vertMap = new Map();
  let uCount = 0;
  for (let v = 0; v < vCount; v++) {
    const base = v * 3;
    const qx = Math.max(0, Math.min(65535, Math.round((posArr[base] - minX) * invSpan)));
    const qy = Math.max(0, Math.min(65535, Math.round((posArr[base + 1] - minY) * invSpan)));
    const qz = Math.max(0, Math.min(65535, Math.round((posArr[base + 2] - minZ) * invSpan)));
    const key = qx * 4294967296 + qy * 65536 + qz;
    let uid = vertMap.get(key);
    if (uid === undefined) {
      uid = uCount++;
      vertMap.set(key, uid);
    }
    canonOfVert[v] = uid;
  }
  vertMap.clear();

  const triNormals = new Float32Array(triCount * 3);
  const triDegenerate = new Uint8Array(triCount);
  const triU = new Uint32Array(triCount * 3);
  const triV = new Uint32Array(triCount * 3);

  for (let t = 0; t < triCount; t++) {
    let i0, i1, i2;
    if (idxArr) {
      const base = t * 3;
      i0 = idxArr[base];
      i1 = idxArr[base + 1];
      i2 = idxArr[base + 2];
    } else {
      i0 = t * 3;
      i1 = i0 + 1;
      i2 = i0 + 2;
    }
    triV[t * 3] = i0;
    triV[t * 3 + 1] = i1;
    triV[t * 3 + 2] = i2;
    const u0 = canonOfVert[i0];
    const u1 = canonOfVert[i1];
    const u2 = canonOfVert[i2];
    triU[t * 3] = u0;
    triU[t * 3 + 1] = u1;
    triU[t * 3 + 2] = u2;

    const p0 = i0 * 3, p1 = i1 * 3, p2 = i2 * 3;
    const nx_ny_nz = _triNormal(
      posArr[p0], posArr[p0 + 1], posArr[p0 + 2],
      posArr[p1], posArr[p1 + 1], posArr[p1 + 2],
      posArr[p2], posArr[p2 + 1], posArr[p2 + 2]
    );
    const nx = nx_ny_nz[0], ny = nx_ny_nz[1], nz = nx_ny_nz[2];
    const len = Math.hypot(nx, ny, nz);
    if (len <= 1e-12) {
      triDegenerate[t] = 1;
    } else {
      const inv = 1 / len;
      triNormals[t * 3] = nx * inv;
      triNormals[t * 3 + 1] = ny * inv;
      triNormals[t * 3 + 2] = nz * inv;
    }
  }

  const cosThresh = Math.cos((thresholdDeg * Math.PI) / 180) + 1e-4;
  const stride = uCount + 1;
  const edgeMap = new Map();
  const out = [];

  for (let t = 0; t < triCount; t++) {
    if (triDegenerate[t]) continue;
    const tb = t * 3;
    for (let e = 0; e < 3; e++) {
      const ua = triU[tb + e];
      const ub = triU[tb + ((e + 1) % 3)];
      if (ua === ub) continue;
      const uMin = ua < ub ? ua : ub;
      const uMax = ua < ub ? ub : ua;
      const eKey = uMin * stride + uMax;
      const prev = edgeMap.get(eKey);
      if (prev === undefined) {
        edgeMap.set(eKey, t * 4 + e);
      } else if (prev >= 0) {
        const pt = (prev / 4) | 0;
        const pe = prev & 3;
        const nA = pt * 3, nB = t * 3;
        const dot =
          triNormals[nA] * triNormals[nB] +
          triNormals[nA + 1] * triNormals[nB + 1] +
          triNormals[nA + 2] * triNormals[nB + 2];
        if (dot <= cosThresh) {
          const va = triV[pt * 3 + pe] * 3;
          const vb = triV[pt * 3 + ((pe + 1) % 3)] * 3;
          out.push(
            posArr[va], posArr[va + 1], posArr[va + 2],
            posArr[vb], posArr[vb + 1], posArr[vb + 2]
          );
        }
        edgeMap.set(eKey, -1);
      }
    }
  }

  for (const val of edgeMap.values()) {
    if (val >= 0) {
      const pt = (val / 4) | 0;
      const pe = val & 3;
      const va = triV[pt * 3 + pe] * 3;
      const vb = triV[pt * 3 + ((pe + 1) % 3)] * 3;
      out.push(
        posArr[va], posArr[va + 1], posArr[va + 2],
        posArr[vb], posArr[vb + 1], posArr[vb + 2]
      );
    }
  }
  edgeMap.clear();
  return new Float32Array(out);
}

/**
 * Build a flat binary AABB BVH for triangle picking.
 * For indexed geometries (`idxArr != null`), triangles in `idxArr` are reordered
 * in-place into BVH leaf order for contiguous traversal and GPU cache locality.
 */
export function buildMeshBvh(posArr, idxArr, leafSize = 16) {
  if (!posArr) return null;
  const triCount = idxArr ? ((idxArr.length / 3) | 0) : ((posArr.length / 9) | 0);
  if (triCount < 256) return null;

  const tMinX = new Float32Array(triCount);
  const tMinY = new Float32Array(triCount);
  const tMinZ = new Float32Array(triCount);
  const tMaxX = new Float32Array(triCount);
  const tMaxY = new Float32Array(triCount);
  const tMaxZ = new Float32Array(triCount);
  const tCenX = new Float32Array(triCount);
  const tCenY = new Float32Array(triCount);
  const tCenZ = new Float32Array(triCount);
  const triOrder = new Uint32Array(triCount);

  for (let t = 0; t < triCount; t++) {
    triOrder[t] = t;
    let p0, p1, p2;
    if (idxArr) {
      const b = t * 3;
      p0 = idxArr[b] * 3;
      p1 = idxArr[b + 1] * 3;
      p2 = idxArr[b + 2] * 3;
    } else {
      p0 = t * 9;
      p1 = p0 + 3;
      p2 = p0 + 6;
    }
    const x0 = posArr[p0], y0 = posArr[p0 + 1], z0 = posArr[p0 + 2];
    const x1 = posArr[p1], y1 = posArr[p1 + 1], z1 = posArr[p1 + 2];
    const x2 = posArr[p2], y2 = posArr[p2 + 1], z2 = posArr[p2 + 2];
    const mnx = x0 < x1 ? (x0 < x2 ? x0 : x2) : (x1 < x2 ? x1 : x2);
    const mny = y0 < y1 ? (y0 < y2 ? y0 : y2) : (y1 < y2 ? y1 : y2);
    const mnz = z0 < z1 ? (z0 < z2 ? z0 : z2) : (z1 < z2 ? z1 : z2);
    const mxx = x0 > x1 ? (x0 > x2 ? x0 : x2) : (x1 > x2 ? x1 : x2);
    const mxy = y0 > y1 ? (y0 > y2 ? y0 : y2) : (y1 > y2 ? y1 : y2);
    const mxz = z0 > z1 ? (z0 > z2 ? z0 : z2) : (z1 > z2 ? z1 : z2);
    tMinX[t] = mnx; tMinY[t] = mny; tMinZ[t] = mnz;
    tMaxX[t] = mxx; tMaxY[t] = mxy; tMaxZ[t] = mxz;
    tCenX[t] = 0.5 * (mnx + mxx);
    tCenY[t] = 0.5 * (mny + mxy);
    tCenZ[t] = 0.5 * (mnz + mxz);
  }

  let cap = Math.max(64, Math.ceil((triCount / Math.max(4, leafSize)) * 4));
  let bounds = new Float32Array(cap * 6);
  let meta = new Int32Array(cap * 2);
  let nextNode = 0;

  const allocNode = () => {
    if (nextNode >= cap) {
      const nextCap = cap * 2;
      const nb = new Float32Array(nextCap * 6);
      nb.set(bounds);
      bounds = nb;
      const nm = new Int32Array(nextCap * 2);
      nm.set(meta);
      meta = nm;
      cap = nextCap;
    }
    return nextNode++;
  };

  const build = (start, count, depth) => {
    const node = allocNode();
    let mnx = Infinity, mny = Infinity, mnz = Infinity;
    let mxx = -Infinity, mxy = -Infinity, mxz = -Infinity;
    let cmnx = Infinity, cmny = Infinity, cmnz = Infinity;
    let cmxx = -Infinity, cmxy = -Infinity, cmxz = -Infinity;

    const end = start + count;
    for (let k = start; k < end; k++) {
      const t = triOrder[k];
      if (tMinX[t] < mnx) mnx = tMinX[t];
      if (tMinY[t] < mny) mny = tMinY[t];
      if (tMinZ[t] < mnz) mnz = tMinZ[t];
      if (tMaxX[t] > mxx) mxx = tMaxX[t];
      if (tMaxY[t] > mxy) mxy = tMaxY[t];
      if (tMaxZ[t] > mxz) mxz = tMaxZ[t];
      const cx = tCenX[t], cy = tCenY[t], cz = tCenZ[t];
      if (cx < cmnx) cmnx = cx;
      if (cx > cmxx) cmxx = cx;
      if (cy < cmny) cmny = cy;
      if (cy > cmxy) cmxy = cy;
      if (cz < cmnz) cmnz = cz;
      if (cz > cmxz) cmxz = cz;
    }

    const bOff = node * 6;
    bounds[bOff] = mnx; bounds[bOff + 1] = mny; bounds[bOff + 2] = mnz;
    bounds[bOff + 3] = mxx; bounds[bOff + 4] = mxy; bounds[bOff + 5] = mxz;

    if (count <= leafSize || depth >= 22) {
      meta[node * 2] = -(start + 1);
      meta[node * 2 + 1] = count;
      return node;
    }

    const sx = cmxx - cmnx, sy = cmxy - cmny, sz = cmxz - cmnz;
    const cen = sx >= sy && sx >= sz ? tCenX : (sy >= sz ? tCenY : tCenZ);
    const splitVal = sx >= sy && sx >= sz ? 0.5 * (cmnx + cmxx) : (sy >= sz ? 0.5 * (cmny + cmxy) : 0.5 * (cmnz + cmxz));

    let i = start, j = end - 1;
    while (i <= j) {
      if (cen[triOrder[i]] < splitVal) {
        i++;
      } else {
        const tmp = triOrder[i];
        triOrder[i] = triOrder[j];
        triOrder[j] = tmp;
        j--;
      }
    }
    let leftCount = i - start;
    if (leftCount === 0 || leftCount === count) {
      leftCount = count >> 1;
    }

    const left = build(start, leftCount, depth + 1);
    const right = build(start + leftCount, count - leftCount, depth + 1);
    meta[node * 2] = left;
    meta[node * 2 + 1] = right;
    return node;
  };

  build(0, triCount, 0);

  const shrunkBounds = bounds.slice(0, nextNode * 6);
  const shrunkMeta = meta.slice(0, nextNode * 2);

  if (idxArr) {
    const copy = new idxArr.constructor(idxArr.length);
    for (let k = 0; k < triCount; k++) {
      const src = triOrder[k] * 3;
      const dst = k * 3;
      copy[dst] = idxArr[src];
      copy[dst + 1] = idxArr[src + 1];
      copy[dst + 2] = idxArr[src + 2];
    }
    idxArr.set(copy);
    return { bounds: shrunkBounds, meta: shrunkMeta, triOrder: null };
  }
  return { bounds: shrunkBounds, meta: shrunkMeta, triOrder };
}

function _hitAabb(bounds, off, ox, oy, oz, dx, dy, dz, maxT) {
  let tmin = 0;
  let tmax = maxT;

  const minX = bounds[off], maxX = bounds[off + 3];
  if (Math.abs(dx) < 1e-12) {
    if (ox < minX || ox > maxX) return Infinity;
  } else {
    const invX = 1 / dx;
    let t1 = (minX - ox) * invX;
    let t2 = (maxX - ox) * invX;
    if (t1 > t2) { const tmp = t1; t1 = t2; t2 = tmp; }
    if (t1 > tmin) tmin = t1;
    if (t2 < tmax) tmax = t2;
    if (tmin > tmax) return Infinity;
  }

  const minY = bounds[off + 1], maxY = bounds[off + 4];
  if (Math.abs(dy) < 1e-12) {
    if (oy < minY || oy > maxY) return Infinity;
  } else {
    const invY = 1 / dy;
    let t1 = (minY - oy) * invY;
    let t2 = (maxY - oy) * invY;
    if (t1 > t2) { const tmp = t1; t1 = t2; t2 = tmp; }
    if (t1 > tmin) tmin = t1;
    if (t2 < tmax) tmax = t2;
    if (tmin > tmax) return Infinity;
  }

  const minZ = bounds[off + 2], maxZ = bounds[off + 5];
  if (Math.abs(dz) < 1e-12) {
    if (oz < minZ || oz > maxZ) return Infinity;
  } else {
    const invZ = 1 / dz;
    let t1 = (minZ - oz) * invZ;
    let t2 = (maxZ - oz) * invZ;
    if (t1 > t2) { const tmp = t1; t1 = t2; t2 = tmp; }
    if (t1 > tmin) tmin = t1;
    if (t2 < tmax) tmax = t2;
    if (tmin > tmax) return Infinity;
  }

  return tmin;
}

/**
 * Raycast a local-space ray against a BVH built with `buildMeshBvh`.
 * Returns closest positive hit parameter `t` (in ray direction units), or `Infinity`.
 */
export function raycastBvh(bvh, posArr, idxArr, ox, oy, oz, dx, dy, dz, maxT = Infinity) {
  if (!bvh || !bvh.bounds || !bvh.meta) return Infinity;
  const { bounds, meta, triOrder } = bvh;
  let bestT = maxT;
  const rootNear = _hitAabb(bounds, 0, ox, oy, oz, dx, dy, dz, bestT);
  if (rootNear >= bestT) return Infinity;

  let sp = 0;
  _BVH_STACK[sp++] = 0;

  while (sp > 0) {
    const node = _BVH_STACK[--sp];
    const m0 = meta[node * 2];
    if (m0 < 0) {
      const start = -m0 - 1;
      const count = meta[node * 2 + 1];
      const end = start + count;
      for (let k = start; k < end; k++) {
        let p0, p1, p2;
        if (idxArr) {
          const b = k * 3;
          p0 = idxArr[b] * 3;
          p1 = idxArr[b + 1] * 3;
          p2 = idxArr[b + 2] * 3;
        } else {
          const tIdx = triOrder ? triOrder[k] : k;
          p0 = tIdx * 9;
          p1 = p0 + 3;
          p2 = p0 + 6;
        }

        const ax = posArr[p0], ay = posArr[p0 + 1], az = posArr[p0 + 2];
        const e1x = posArr[p1] - ax, e1y = posArr[p1 + 1] - ay, e1z = posArr[p1 + 2] - az;
        const e2x = posArr[p2] - ax, e2y = posArr[p2 + 1] - ay, e2z = posArr[p2 + 2] - az;

        const px = dy * e2z - dz * e2y;
        const py = dz * e2x - dx * e2z;
        const pz = dx * e2y - dy * e2x;
        const det = e1x * px + e1y * py + e1z * pz;
        if (det > -1e-10 && det < 1e-10) continue;

        const invDet = 1 / det;
        const tx = ox - ax, ty = oy - ay, tz = oz - az;
        const u = (tx * px + ty * py + tz * pz) * invDet;
        if (u < 0 || u > 1) continue;

        const qx = ty * e1z - tz * e1y;
        const qy = tz * e1x - tx * e1z;
        const qz = tx * e1y - ty * e1x;
        const v = (dx * qx + dy * qy + dz * qz) * invDet;
        if (v < 0 || u + v > 1) continue;

        const tHit = (e2x * qx + e2y * qy + e2z * qz) * invDet;
        if (tHit > 1e-7 && tHit < bestT) bestT = tHit;
      }
    } else {
      const left = m0;
      const right = meta[node * 2 + 1];
      const tL = _hitAabb(bounds, left * 6, ox, oy, oz, dx, dy, dz, bestT);
      const tR = _hitAabb(bounds, right * 6, ox, oy, oz, dx, dy, dz, bestT);
      if (tL < bestT && tR < bestT) {
        if (tL <= tR) {
          _BVH_STACK[sp++] = right;
          _BVH_STACK[sp++] = left;
        } else {
          _BVH_STACK[sp++] = left;
          _BVH_STACK[sp++] = right;
        }
      } else if (tL < bestT) {
        _BVH_STACK[sp++] = left;
      } else if (tR < bestT) {
        _BVH_STACK[sp++] = right;
      }
    }
  }
  return bestT;
}

/**
 * Convert raw `/api/stepmesh` JSON into GPU-ready typed arrays, crease edges, and BVH.
 */
export function buildStepPartsData(mesh) {
  const partDefs = Array.isArray(mesh.parts) && mesh.parts.length ? mesh.parts : [{ id: "part_1", color: "#8d9db0" }];
  const grouped = partDefs.map(() => []);
  let totalTris = 0;
  for (const f of (mesh.faces || [])) {
    const idx = (Number.isInteger(f.part) && f.part >= 0 && f.part < grouped.length) ? f.part : 0;
    grouped[idx].push(f);
    totalTris += ((f.i && f.i.length) || 0) / 3;
  }

  const edgeVertLimit = totalTris > 120000 ? 8000 : 32000;
  const MAX_SCENE_EDGE_FLOATS = 900000;
  let sceneEdgeFloats = 0;
  const partsData = [];

  for (let pIdx = 0; pIdx < partDefs.length; pIdx++) {
    const faceList = grouped[pIdx];
    if (!faceList || !faceList.length) continue;
    const def = partDefs[pIdx] || {};
    const pid = def.id || ("part_" + (pIdx + 1));

    let totalVerts = 0, totalIdx = 0;
    for (const f of faceList) {
      const vp = f.p || [], fi = f.i || [];
      if (!vp.length || !fi.length) continue;
      totalVerts += (vp.length / 3) | 0;
      totalIdx += fi.length;
    }
    if (!totalIdx || !totalVerts) continue;

    const posArr = new Float32Array(totalVerts * 3);
    const nrmArr = new Float32Array(totalVerts * 3);
    const idxArr = totalVerts > 65535 ? new Uint32Array(totalIdx) : new Uint16Array(totalIdx);
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    let vOff = 0, iOff = 0;

    for (const f of faceList) {
      const vp = f.p || [], fi = f.i || [];
      if (!vp.length || !fi.length) continue;
      const fVerts = (vp.length / 3) | 0;
      const vBase = vOff * 3;
      for (let k = 0; k < vp.length; k += 3) {
        const x = vp[k], y = vp[k + 1], z = vp[k + 2];
        posArr[vBase + k] = x;
        posArr[vBase + k + 1] = y;
        posArr[vBase + k + 2] = z;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
        if (z < minZ) minZ = z;
        if (z > maxZ) maxZ = z;
      }

      // Accumulate area-weighted normals per B-Rep face slice so sharp CAD edges stay crisp.
      for (let k = 0; k < fi.length; k += 3) {
        const i0 = vOff + fi[k];
        const i1 = vOff + fi[k + 1];
        const i2 = vOff + fi[k + 2];
        idxArr[iOff++] = i0;
        idxArr[iOff++] = i1;
        idxArr[iOff++] = i2;

        const p0 = i0 * 3, p1 = i1 * 3, p2 = i2 * 3;
        const abx = posArr[p1] - posArr[p0], aby = posArr[p1 + 1] - posArr[p0 + 1], abz = posArr[p1 + 2] - posArr[p0 + 2];
        const acx = posArr[p2] - posArr[p0], acy = posArr[p2 + 1] - posArr[p0 + 1], acz = posArr[p2 + 2] - posArr[p0 + 2];
        const nx = aby * acz - abz * acy;
        const ny = abz * acx - abx * acz;
        const nz = abx * acy - aby * acx;
        nrmArr[p0] += nx; nrmArr[p0 + 1] += ny; nrmArr[p0 + 2] += nz;
        nrmArr[p1] += nx; nrmArr[p1 + 1] += ny; nrmArr[p1 + 2] += nz;
        nrmArr[p2] += nx; nrmArr[p2 + 1] += ny; nrmArr[p2 + 2] += nz;
      }

      const vEnd = vOff + fVerts;
      for (let v = vOff; v < vEnd; v++) {
        const vb = v * 3;
        const nx = nrmArr[vb], ny = nrmArr[vb + 1], nz = nrmArr[vb + 2];
        const len = Math.hypot(nx, ny, nz);
        if (len > 1e-12) {
          const inv = 1 / len;
          nrmArr[vb] = nx * inv;
          nrmArr[vb + 1] = ny * inv;
          nrmArr[vb + 2] = nz * inv;
        } else {
          nrmArr[vb] = 0;
          nrmArr[vb + 1] = 0;
          nrmArr[vb + 2] = 1;
        }
      }
      vOff = vEnd;
    }

    const bbox = new Float32Array([minX, minY, minZ, maxX, maxY, maxZ]);
    const bsphere = _sphereFromBox(posArr, bbox);
    const bvh = buildMeshBvh(posArr, idxArr);
    let edgeArr = null;
    if (vOff <= edgeVertLimit && sceneEdgeFloats < MAX_SCENE_EDGE_FLOATS) {
      const built = buildCreaseEdges(posArr, idxArr, bbox, 30);
      if (built.length) {
        edgeArr = built;
        sceneEdgeFloats += built.length;
      }
    }

    partsData.push({
      id: pid,
      color: def.color || "#8d9db0",
      sizeMm: Array.isArray(def.size) && def.size.length === 3 ? def.size : [0, 0, 0],
      posArr,
      nrmArr,
      idxArr,
      bbox,
      bsphere,
      bvh,
      edgeArr,
      triCount: (totalIdx / 3) | 0,
    });
  }

  return { partsData, totalTris };
}

/**
 * Parse binary or ASCII STL ArrayBuffer into typed arrays, flat normals, edges, and BVH.
 */
export function buildStlData(buffer) {
  const ab = buffer instanceof ArrayBuffer
    ? buffer
    : buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  if (ab.byteLength < 15) throw new Error("Invalid STL file");
  const dv = new DataView(ab);
  let posArr = null;

  if (ab.byteLength >= 84) {
    const triCount = dv.getUint32(80, true);
    if (84 + triCount * 50 === ab.byteLength) {
      posArr = new Float32Array(triCount * 9);
      let k = 0;
      for (let i = 0; i < triCount; i++) {
        const base = 84 + i * 50;
        for (let v = 0; v < 3; v++) {
          const vo = base + 12 + v * 12;
          posArr[k++] = dv.getFloat32(vo, true);
          posArr[k++] = dv.getFloat32(vo + 4, true);
          posArr[k++] = dv.getFloat32(vo + 8, true);
        }
      }
    }
  }
  if (!posArr) {
    const txt = new TextDecoder("utf-8").decode(new Uint8Array(ab));
    const coords = [];
    const re = /vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)/g;
    let m;
    while ((m = re.exec(txt))) {
      coords.push(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]));
    }
    if (coords.length < 9) throw new Error("Empty or unreadable STL file");
    posArr = new Float32Array(coords);
  }

  const triangles = (posArr.length / 9) | 0;
  const nrmArr = new Float32Array(posArr.length);
  for (let t = 0; t < triangles; t++) {
    const p = t * 9;
    const ax = posArr[p], ay = posArr[p + 1], az = posArr[p + 2];
    const abx = posArr[p + 3] - ax, aby = posArr[p + 4] - ay, abz = posArr[p + 5] - az;
    const acx = posArr[p + 6] - ax, acy = posArr[p + 7] - ay, acz = posArr[p + 8] - az;
    let nx = aby * acz - abz * acy;
    let ny = abz * acx - abx * acz;
    let nz = abx * acy - aby * acx;
    const len = Math.hypot(nx, ny, nz);
    if (len > 1e-12) {
      const inv = 1 / len;
      nx *= inv; ny *= inv; nz *= inv;
    } else {
      nx = 0; ny = 0; nz = 1;
    }
    nrmArr[p] = nx; nrmArr[p + 1] = ny; nrmArr[p + 2] = nz;
    nrmArr[p + 3] = nx; nrmArr[p + 4] = ny; nrmArr[p + 5] = nz;
    nrmArr[p + 6] = nx; nrmArr[p + 7] = ny; nrmArr[p + 8] = nz;
  }

  const bbox = _computeBbox(posArr);
  const bsphere = _sphereFromBox(posArr, bbox);
  const bvh = buildMeshBvh(posArr, null);
  const edgeArr = triangles <= 60000 ? buildCreaseEdges(posArr, null, bbox, 32) : null;

  return { posArr, nrmArr, bbox, bsphere, bvh, edgeArr, triangles };
}

function _collectTransfer(obj, list = [], seen = new Set()) {
  if (!obj || typeof obj !== "object") return list;
  if (ArrayBuffer.isView(obj)) {
    if (obj.buffer && !seen.has(obj.buffer)) {
      seen.add(obj.buffer);
      list.push(obj.buffer);
    }
    return list;
  }
  if (Array.isArray(obj)) {
    for (const item of obj) _collectTransfer(item, list, seen);
    return list;
  }
  for (const val of Object.values(obj)) _collectTransfer(val, list, seen);
  return list;
}

const _isWorker = typeof WorkerGlobalScope !== "undefined" && typeof self !== "undefined" && self instanceof WorkerGlobalScope;
if (_isWorker) {
  self.onmessage = (ev) => {
    const { id, op, payload } = ev.data || {};
    try {
      let result;
      if (op === "step") {
        result = buildStepPartsData(payload);
      } else if (op === "stl") {
        result = buildStlData(payload);
      } else {
        throw new Error("Unknown mesh_worker op: " + op);
      }
      const transfer = _collectTransfer(result);
      self.postMessage({ id, ok: true, result }, transfer);
    } catch (err) {
      self.postMessage({ id, ok: false, error: err && err.message ? err.message : String(err) });
    }
  };
}

