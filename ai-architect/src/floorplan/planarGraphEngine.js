/**
 * 2D Half-Edge (DCEL) Planar Graph Engine & Minimal Cycle Extraction.
 *
 * Pure ESM (zero DOM/Three.js dependencies) shared between browser Floorplan Studio and Node tests:
 *  - Snaps endpoints & splits walls at X-junctions / T-junctions
 *  - Extracts closed interior Room polygons via Half-Edge Minimal Cycle Basis
 *  - Computes mitered 2D wall footprints with miter limit clamping
 *  - Reconciles new cycles against existing rooms (preserving IDs/metadata, auto-splitting rooms)
 */

const EPS = 1e-6;

function round3(v) {
  return Math.round(v * 1000) / 1000;
}

function signedArea2D(pts) {
  if (!Array.isArray(pts) || pts.length < 3) return 0;
  let a = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    a += x1 * y2 - x2 * y1;
  }
  return a * 0.5;
}

function polyBounds(pts) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const [x, y] of pts) {
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  }
  return { x: round3(minX), y: round3(minY), w: round3(maxX - minX), h: round3(maxY - minY) };
}

function polyCentroid(pts) {
  let area6 = 0;
  let cx = 0;
  let cy = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const [x0, y0] = pts[i];
    const [x1, y1] = pts[(i + 1) % pts.length];
    const cross = x0 * y1 - x1 * y0;
    area6 += cross;
    cx += (x0 + x1) * cross;
    cy += (y0 + y1) * cross;
  }
  if (Math.abs(area6) < 1e-7) {
    const sx = pts.reduce((s, p) => s + p[0], 0) / Math.max(1, pts.length);
    const sy = pts.reduce((s, p) => s + p[1], 0) / Math.max(1, pts.length);
    return [sx, sy];
  }
  return [cx / (3 * area6), cy / (3 * area6)];
}

export function pointInPolygon2D(px, py, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0];
    const yi = poly[i][1];
    const xj = poly[j][0];
    const yj = poly[j][1];
    const intersect = yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function segmentIntersectionT(ax, ay, bx, by, cx, cy, dx, dy) {
  const rdx = bx - ax;
  const rdy = by - ay;
  const sdx = dx - cx;
  const sdy = dy - cy;
  const denom = rdx * sdy - rdy * sdx;
  if (Math.abs(denom) < 1e-8) return null;
  const t = ((cx - ax) * sdy - (cy - ay) * sdx) / denom;
  const u = ((cx - ax) * rdy - (cy - ay) * rdx) / denom;
  if (t >= -1e-4 && t <= 1 + 1e-4 && u >= -1e-4 && u <= 1 + 1e-4) {
    return {
      t: Math.max(0, Math.min(1, t)),
      u: Math.max(0, Math.min(1, u)),
      x: ax + Math.max(0, Math.min(1, t)) * rdx,
      y: ay + Math.max(0, Math.min(1, t)) * rdy,
    };
  }
  return null;
}

function projectPointToSegment(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const len2 = dx * dx + dy * dy;
  if (len2 < 1e-9) return { t: 0, x: ax, y: ay, dist: Math.hypot(px - ax, py - ay) };
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2));
  const x = ax + t * dx;
  const y = ay + t * dy;
  return { t, x, y, dist: Math.hypot(px - x, py - y) };
}

function computeWallMiterFootprint(edge, nodeAdj, miterLimit = 2.5) {
  const { x1, y1, x2, y2, thickness } = edge;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy);
  if (len < 1e-4) return null;
  const halfT = (thickness || 0.11) * 0.5;
  const ux = dx / len;
  const uy = dy / len;
  const nx = -uy;
  const ny = ux;

  const miterPoint = (vx, vy, dirX, dirY, sideSign, deg) => {
    const basePx = vx + nx * halfT * sideSign;
    const basePy = vy + ny * halfT * sideSign;
    if (deg < 2) return [round3(basePx), round3(basePy)];
    // Find adjacent edge closest in turn to compute clean miter intersection
    const neighbors = nodeAdj.get(`${round3(vx)},${round3(vy)}`) || [];
    let bestPt = [round3(basePx), round3(basePy)];
    for (const nb of neighbors) {
      if (nb.edgeId === edge.id) continue;
      const ndx = nb.toX - vx;
      const ndy = nb.toY - vy;
      const nlen = Math.hypot(ndx, ndy);
      if (nlen < 1e-4) continue;
      const nux = ndx / nlen;
      const nuy = ndy / nlen;
      const cross = Math.abs(dirX * nuy - dirY * nux);
      if (cross < 0.15) continue; // Nearly collinear -> simple butt joint
      const dot = dirX * nux + dirY * nuy;
      if (Math.abs(dot) < 0.98) {
        const nnx = -nuy;
        const nny = nux;
        const nbHalf = (nb.thickness || 0.11) * 0.5;
        // Intersect offset lines
        const p2x = vx + nnx * nbHalf * -sideSign;
        const p2y = vy + nny * nbHalf * -sideSign;
        const denom = dirX * nuy - dirY * nux;
        if (Math.abs(denom) > 1e-5) {
          const t = ((p2x - basePx) * nuy - (p2y - basePy) * nux) / denom;
          const mx = basePx + t * dirX;
          const my = basePy + t * dirY;
          if (Math.hypot(mx - vx, my - vy) <= halfT * miterLimit) {
            bestPt = [round3(mx), round3(my)];
            break;
          }
        }
      }
    }
    return bestPt;
  };

  const degA = (nodeAdj.get(`${round3(x1)},${round3(y1)}`) || []).length;
  const degB = (nodeAdj.get(`${round3(x2)},${round3(y2)}`) || []).length;
  const pA1 = miterPoint(x1, y1, ux, uy, 1, degA);
  const pA2 = miterPoint(x1, y1, ux, uy, -1, degA);
  const pB1 = miterPoint(x2, y2, -ux, -uy, -1, degB);
  const pB2 = miterPoint(x2, y2, -ux, -uy, 1, degB);

  return {
    wallId: edge.sourceWallId || edge.id,
    edgeId: edge.id,
    thickness: thickness || 0.11,
    polygon: [pA1, pB2, pB1, pA2],
  };
}

/**
 * Build a 2D Half-Edge Planar Graph from wall segments, split X/T junctions,
 * extract closed interior room polygons, and compute mitered wall footprints.
 */
export function buildPlanarGraphFromWalls(walls = [], { snapTol = 0.08, minFaceArea = 0.8 } = {}) {
  const t0 = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const validWalls = (walls || []).filter(
    (w) => w && Math.hypot((w.x2 || 0) - (w.x1 || 0), (w.y2 || 0) - (w.y1 || 0)) >= 0.12
  );

  // 1. Collect & snap endpoints into canonical nodes
  const nodes = [];
  const getOrAddNode = (x, y) => {
    for (let i = 0; i < nodes.length; i += 1) {
      if (Math.hypot(nodes[i].x - x, nodes[i].y - y) <= snapTol) {
        return i;
      }
    }
    nodes.push({ id: `n_${nodes.length + 1}`, x: round3(x), y: round3(y) });
    return nodes.length - 1;
  };

  const baseSegs = validWalls.map((w, idx) => {
    const a = getOrAddNode(Number(w.x1), Number(w.y1));
    const b = getOrAddNode(Number(w.x2), Number(w.y2));
    return {
      sourceWallId: w.id || `w_${idx + 1}`,
      a,
      b,
      thickness: Number(w.thickness) || (w.isExterior ? 0.22 : 0.11),
      isExterior: Boolean(w.isExterior),
    };
  }).filter((s) => s.a !== s.b);

  // 2. Find T-junctions & X-intersections and split segments cleanly
  const splitParams = baseSegs.map(() => [0, 1]);

  for (let i = 0; i < baseSegs.length; i += 1) {
    const sa = baseSegs[i];
    const ax = nodes[sa.a].x;
    const ay = nodes[sa.a].y;
    const bx = nodes[sa.b].x;
    const by = nodes[sa.b].y;

    // Snap any existing node lying on interior of segment i (T-junction)
    for (let nIdx = 0; nIdx < nodes.length; nIdx += 1) {
      if (nIdx === sa.a || nIdx === sa.b) continue;
      const proj = projectPointToSegment(nodes[nIdx].x, nodes[nIdx].y, ax, ay, bx, by);
      if (proj.dist <= snapTol && proj.t > 0.02 && proj.t < 0.98) {
        splitParams[i].push(proj.t);
      }
    }

    // X-intersections with segment j
    for (let j = i + 1; j < baseSegs.length; j += 1) {
      const sb = baseSegs[j];
      const inter = segmentIntersectionT(
        ax, ay, bx, by,
        nodes[sb.a].x, nodes[sb.a].y, nodes[sb.b].x, nodes[sb.b].y
      );
      if (!inter) continue;
      const interNode = getOrAddNode(inter.x, inter.y);
      const pi = projectPointToSegment(nodes[interNode].x, nodes[interNode].y, ax, ay, bx, by);
      if (pi.t > 0.02 && pi.t < 0.98) splitParams[i].push(pi.t);
      const pj = projectPointToSegment(
        nodes[interNode].x, nodes[interNode].y,
        nodes[sb.a].x, nodes[sb.a].y, nodes[sb.b].x, nodes[sb.b].y
      );
      if (pj.t > 0.02 && pj.t < 0.98) splitParams[j].push(pj.t);
    }
  }

  // Build deduplicated split edges
  const edgeMap = new Map();
  const edges = [];
  for (let i = 0; i < baseSegs.length; i += 1) {
    const s = baseSegs[i];
    const ax = nodes[s.a].x;
    const ay = nodes[s.a].y;
    const bx = nodes[s.b].x;
    const by = nodes[s.b].y;
    const ts = Array.from(new Set(splitParams[i].map((t) => Math.round(t * 10000) / 10000))).sort((u, v) => u - v);
    for (let k = 0; k < ts.length - 1; k += 1) {
      const t0s = ts[k];
      const t1s = ts[k + 1];
      if (t1s - t0s < 1e-3) continue;
      const u = t0s === 0 ? s.a : getOrAddNode(ax + (bx - ax) * t0s, ay + (by - ay) * t0s);
      const v = t1s === 1 ? s.b : getOrAddNode(ax + (bx - ax) * t1s, ay + (by - ay) * t1s);
      if (u === v) continue;
      if (Math.hypot(nodes[v].x - nodes[u].x, nodes[v].y - nodes[u].y) < 0.12) continue;
      const key = u < v ? `${u}|${v}` : `${v}|${u}`;
      if (edgeMap.has(key)) continue;
      const eid = `e_${edges.length + 1}`;
      edgeMap.set(key, eid);
      edges.push({
        id: eid,
        sourceWallId: s.sourceWallId,
        u,
        v,
        x1: nodes[u].x,
        y1: nodes[u].y,
        x2: nodes[v].x,
        y2: nodes[v].y,
        thickness: s.thickness,
        isExterior: s.isExterior,
      });
    }
  }

  // 3. Build Half-Edges & sort outgoing CCW at each node (iteratively pruning degree-1 spurs for cycle extraction)
  const degree = new Array(nodes.length).fill(0);
  edges.forEach((e) => {
    degree[e.u] += 1;
    degree[e.v] += 1;
  });
  const activeEdges = new Set(edges.map((_, i) => i));
  let pruned = true;
  while (pruned) {
    pruned = false;
    for (const ei of Array.from(activeEdges)) {
      const e = edges[ei];
      if (degree[e.u] <= 1 || degree[e.v] <= 1) {
        activeEdges.delete(ei);
        degree[e.u] -= 1;
        degree[e.v] -= 1;
        pruned = true;
      }
    }
  }

  const halfEdges = [];
  const outgoing = Array.from({ length: nodes.length }, () => []);
  for (const ei of activeEdges) {
    const e = edges[ei];
    const hFwd = halfEdges.length;
    const hRev = hFwd + 1;
    halfEdges.push({
      idx: hFwd,
      from: e.u,
      to: e.v,
      twin: hRev,
      angle: Math.atan2(nodes[e.v].y - nodes[e.u].y, nodes[e.v].x - nodes[e.u].x),
      visited: false,
    });
    halfEdges.push({
      idx: hRev,
      from: e.v,
      to: e.u,
      twin: hFwd,
      angle: Math.atan2(nodes[e.u].y - nodes[e.v].y, nodes[e.u].x - nodes[e.v].x),
      visited: false,
    });
    outgoing[e.u].push(hFwd);
    outgoing[e.v].push(hRev);
  }

  const outPos = new Array(halfEdges.length).fill(-1);
  outgoing.forEach((list) => {
    list.sort((a, b) => halfEdges[a].angle - halfEdges[b].angle);
    list.forEach((heIdx, pos) => {
      outPos[heIdx] = pos;
    });
  });

  // 4. Minimal Cycle Extraction
  const faces = [];
  for (let start = 0; start < halfEdges.length; start += 1) {
    if (halfEdges[start].visited) continue;
    const loop = [];
    let cur = start;
    let guard = 0;
    while (cur !== -1 && !halfEdges[cur].visited && guard <= halfEdges.length + 2) {
      halfEdges[cur].visited = true;
      loop.push(cur);
      const he = halfEdges[cur];
      const vList = outgoing[he.to];
      if (!vList || vList.length === 0) break;
      const twinPos = outPos[he.twin];
      const nextIdx = vList[(twinPos - 1 + vList.length) % vList.length];
      cur = nextIdx;
      guard += 1;
      if (cur === start) break;
    }

    if (cur !== start || loop.length < 3) continue;
    const pts = loop.map((heIdx) => [nodes[halfEdges[heIdx].from].x, nodes[halfEdges[heIdx].from].y]);
    const area = signedArea2D(pts);
    // Keep only bounded interior CCW cycles (area > minFaceArea); outer infinite boundary has negative area
    if (area > minFaceArea) {
      const bounds = polyBounds(pts);
      const [cx, cy] = polyCentroid(pts);
      faces.push({
        id: `face_${faces.length + 1}`,
        polygon: pts,
        area: round3(area),
        bounds,
        centroid: [round3(cx), round3(cy)],
      });
    }
  }

  faces.sort((a, b) => a.bounds.y - b.bounds.y || a.bounds.x - b.bounds.x);

  // 5. Build mitered 2D wall footprints
  const nodeAdj = new Map();
  edges.forEach((e) => {
    const k1 = `${round3(e.x1)},${round3(e.y1)}`;
    const k2 = `${round3(e.x2)},${round3(e.y2)}`;
    if (!nodeAdj.has(k1)) nodeAdj.set(k1, []);
    if (!nodeAdj.has(k2)) nodeAdj.set(k2, []);
    nodeAdj.get(k1).push({ edgeId: e.id, toX: e.x2, toY: e.y2, thickness: e.thickness });
    nodeAdj.get(k2).push({ edgeId: e.id, toX: e.x1, toY: e.y1, thickness: e.thickness });
  });
  const wallFootprints = edges.map((e) => computeWallMiterFootprint(e, nodeAdj)).filter(Boolean);

  const elapsedMs = round3((typeof performance !== 'undefined' ? performance.now() : Date.now()) - t0);

  return {
    nodes,
    edges,
    faces,
    wallFootprints,
    stats: {
      nodeCount: nodes.length,
      edgeCount: edges.length,
      faceCount: faces.length,
      elapsedMs,
    },
  };
}

/**
 * Reconcile extracted planar faces against existing rooms so metadata (`id`, `name`, `kind`)
 * is preserved across wall edits, and newly split rooms automatically receive fresh IDs.
 */
export function reconcileRoomsFromPlanarFaces(faces = [], existingRooms = [], floorNumber = 1) {
  const usedRoomIds = new Set();
  const sortedFaces = [...faces].sort((a, b) => b.area - a.area);
  const reconciled = [];

  for (let i = 0; i < sortedFaces.length; i += 1) {
    const f = sortedFaces[i];
    const [cx, cy] = f.centroid;
    let bestMatch = null;
    let bestScore = -1;

    for (const r of existingRooms) {
      if (usedRoomIds.has(r.id)) continue;
      const inBbox = cx >= r.x - 0.05 && cx <= r.x + r.w + 0.05 && cy >= r.y - 0.05 && cy <= r.y + r.h + 0.05;
      const ox = Math.max(0, Math.min(f.bounds.x + f.bounds.w, r.x + r.w) - Math.max(f.bounds.x, r.x));
      const oy = Math.max(0, Math.min(f.bounds.y + f.bounds.h, r.y + r.h) - Math.max(f.bounds.y, r.y));
      const inter = ox * oy;
      const union = f.bounds.w * f.bounds.h + r.w * r.h - inter + EPS;
      const iou = inter / union + (inBbox ? 0.35 : 0);
      if (iou > 0.25 && iou > bestScore) {
        bestScore = iou;
        bestMatch = r;
      }
    }

    if (bestMatch) {
      usedRoomIds.add(bestMatch.id);
      reconciled.push({
        ...bestMatch,
        x: f.bounds.x,
        y: f.bounds.y,
        w: f.bounds.w,
        h: f.bounds.h,
        polygon: f.polygon,
        area: f.area,
      });
    } else {
      reconciled.push({
        id: `fp_room_f${floorNumber}_${i + 1}_${Math.random().toString(36).slice(2, 5)}`,
        name: f.area < 4.5 ? 'WC / Kho mới' : 'Phòng mới',
        kind: f.area < 4.5 ? 'wc' : 'bedroom',
        x: f.bounds.x,
        y: f.bounds.y,
        w: f.bounds.w,
        h: f.bounds.h,
        polygon: f.polygon,
        area: f.area,
      });
    }
  }

  reconciled.sort((a, b) => a.y - b.y || a.x - b.x);
  return reconciled;
}
