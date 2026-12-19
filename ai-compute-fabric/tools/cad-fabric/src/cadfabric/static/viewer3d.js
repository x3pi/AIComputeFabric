// Interactive 3D viewer for STEP meshes and animated Blender GLB scenes.
// Everything is served from this app (/static), nothing is loaded from the internet.
import * as THREE from "./vendor/three.module.js";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { TransformControls } from "./vendor/TransformControls.js";
import {
  buildStepPartsData,
  buildStlData,
  buildCreaseEdges,
  buildMeshBvh,
  raycastBvh,
} from "./mesh_worker.js";

const GLB_MAGIC = 0x46546C67;
const CHUNK_JSON = 0x4E4F534A;
const CHUNK_BIN = 0x004E4942;

const COMP_INFO = {
  5120: [Int8Array, 1, "getInt8", 127],
  5121: [Uint8Array, 1, "getUint8", 255],
  5122: [Int16Array, 2, "getInt16", 32767],
  5123: [Uint16Array, 2, "getUint16", 65535],
  5125: [Uint32Array, 4, "getUint32", 4294967295],
  5126: [Float32Array, 4, "getFloat32", 1],
};
const TYPE_COUNT = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };

let _meshWorker = null;
let _workerBroken = false;
let _workerSeq = 0;
const _workerPending = new Map();

function _getMeshWorker() {
  if (_workerBroken || typeof Worker === "undefined") return null;
  if (!_meshWorker) {
    try {
      _meshWorker = new Worker(new URL("./mesh_worker.js", import.meta.url), { type: "module" });
      _meshWorker.onmessage = (ev) => {
        const msg = ev.data || {};
        const job = _workerPending.get(msg.id);
        if (!job) return;
        _workerPending.delete(msg.id);
        if (msg.ok) job.resolve(msg.result);
        else job.reject(new Error(msg.error || "mesh worker error"));
      };
      _meshWorker.onerror = () => {
        _workerBroken = true;
        for (const job of _workerPending.values()) {
          job.reject(new Error("mesh worker failed"));
        }
        _workerPending.clear();
        try { _meshWorker.terminate(); } catch (_e) {}
        _meshWorker = null;
      };
    } catch (_e) {
      _workerBroken = true;
      _meshWorker = null;
    }
  }
  return _meshWorker;
}

async function _runMeshWorker(op, payload, syncFallback) {
  const w = _getMeshWorker();
  if (!w) return syncFallback(payload);
  try {
    return await new Promise((resolve, reject) => {
      const id = ++_workerSeq;
      _workerPending.set(id, { resolve, reject });
      // Do not transfer caller-owned buffers (tabs may retain raw STL ArrayBuffers in memory).
      w.postMessage({ id, op, payload });
    });
  } catch (_e) {
    return syncFallback(payload);
  }
}

function _readAccessor(gltf, binBuf, binOff, binLen, idx) {
  const acc = (gltf.accessors || [])[idx];
  if (!acc) return null;
  const info = COMP_INFO[acc.componentType];
  const nComp = TYPE_COUNT[acc.type];
  if (!info || !nComp) return null;
  const [Typed, bpe, getter, maxVal] = info;
  const bv = (gltf.bufferViews || [])[acc.bufferView || 0];
  if (!bv) return null;
  const relOff = (bv.byteOffset || 0) + (acc.byteOffset || 0);
  const absOff = binOff + relOff;
  const stride = bv.byteStride || (nComp * bpe);
  const count = acc.count || 0;
  let arr;
  if (relOff < 0 || absOff + Math.max(0, count - 1) * stride + nComp * bpe > binOff + binLen) {
    throw new Error("GLB accessor out of bounds");
  }
  if (stride === nComp * bpe) {
    const byteCount = count * nComp * bpe;
    if (absOff % bpe === 0) {
      arr = new Typed(binBuf, absOff, count * nComp);
    } else {
      arr = new Typed(binBuf.slice(absOff, absOff + byteCount));
    }
  } else {
    arr = new Typed(count * nComp);
    const dv = new DataView(binBuf);
    for (let i = 0; i < count; i++) {
      const row = absOff + i * stride;
      for (let c = 0; c < nComp; c++) {
        arr[i * nComp + c] = dv[getter](row + c * bpe, true);
      }
    }
  }
  if (acc.normalized && acc.componentType !== 5126) {
    const f = new Float32Array(arr.length);
    for (let i = 0; i < arr.length; i++) f[i] = Math.max(-1, arr[i] / maxVal);
    return f;
  }
  return arr;
}

export function parseGlb(buffer, opts = {}) {
  const ab = buffer instanceof ArrayBuffer ? buffer : buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  if (ab.byteLength < 12) throw new Error("Invalid GLB file (too short)");
  const dv = new DataView(ab);
  if (dv.getUint32(0, true) !== GLB_MAGIC || dv.getUint32(4, true) !== 2) {
    throw new Error("Invalid GLB header");
  }
  const totalLen = Math.min(dv.getUint32(8, true), ab.byteLength);
  let gltf = null;
  let binOff = 0;
  let binLen = 0;
  let off = 12;
  while (off + 8 <= totalLen) {
    const cLen = dv.getUint32(off, true);
    const cType = dv.getUint32(off + 4, true);
    const dataOff = off + 8;
    if (dataOff + cLen > totalLen) break;
    if (cType === CHUNK_JSON) {
      const txt = new TextDecoder("utf-8").decode(new Uint8Array(ab, dataOff, cLen));
      gltf = JSON.parse(txt);
    } else if (cType === CHUNK_BIN) {
      binOff = dataOff;
      binLen = cLen;
    }
    off = dataOff + cLen;
  }
  if (!gltf) throw new Error("GLB missing JSON chunk");

  const wrapMode = (w) => (w === 33071 ? THREE.ClampToEdgeWrapping : w === 33648 ? THREE.MirroredRepeatWrapping : THREE.RepeatWrapping);
  const textures = new Set();
  const texCache = new Map();
  const getTexture = (texIdx, isSRGB) => {
    const key = `${texIdx}:${isSRGB ? 1 : 0}`;
    if (texCache.has(key)) return texCache.get(key);
    const texDef = (gltf.textures || [])[texIdx];
    if (!texDef) return null;
    const srcIdx = texDef.source !== undefined ? texDef.source : texDef.extensions?.EXT_texture_webp?.source;
    const imgDef = srcIdx !== undefined ? (gltf.images || [])[srcIdx] : null;
    if (!imgDef || imgDef.bufferView === undefined) return null;
    const bv = (gltf.bufferViews || [])[imgDef.bufferView];
    if (!bv) return null;
    const absOff = binOff + (bv.byteOffset || 0);
    const byteLen = bv.byteLength || 0;
    if (absOff < binOff || byteLen <= 0 || absOff + byteLen > binOff + binLen) return null;
    const tex = new THREE.Texture();
    tex.flipY = false;
    tex.colorSpace = isSRGB ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    const smp = texDef.sampler !== undefined ? (gltf.samplers || [])[texDef.sampler] : null;
    tex.wrapS = wrapMode(smp && smp.wrapS);
    tex.wrapT = wrapMode(smp && smp.wrapT);
    textures.add(tex);
    texCache.set(key, tex);
    const blob = new Blob([new Uint8Array(ab, absOff, byteLen)], { type: imgDef.mimeType || "image/png" });
    const applyBmp = (img) => {
      tex.image = img;
      tex.needsUpdate = true;
      if (typeof opts.onTextureLoad === "function") opts.onTextureLoad(tex);
    };
    if (typeof createImageBitmap === "function") {
      createImageBitmap(blob).then(applyBmp).catch(() => {});
    } else if (typeof Image !== "undefined" && typeof URL !== "undefined" && URL.createObjectURL) {
      const u = URL.createObjectURL(blob);
      const im = new Image();
      im.onload = () => { try { URL.revokeObjectURL(u); } catch (_) {} applyBmp(im); };
      im.onerror = () => { try { URL.revokeObjectURL(u); } catch (_) {} };
      im.src = u;
    }
    return tex;
  };

  const materials = (gltf.materials || []).map((m) => {
    const pbr = m.pbrMetallicRoughness || {};
    const hasBaseTex = pbr.baseColorTexture && pbr.baseColorTexture.index !== undefined;
    const defBcf = hasBaseTex ? [1, 1, 1, 1] : [0.78, 0.80, 0.84, 1];
    const bcf = Array.isArray(pbr.baseColorFactor) ? pbr.baseColorFactor : defBcf;
    const col = new THREE.Color().setRGB(bcf[0] ?? defBcf[0], bcf[1] ?? defBcf[1], bcf[2] ?? defBcf[2], THREE.LinearSRGBColorSpace);
    const rawMetal = pbr.metallicFactor !== undefined ? pbr.metallicFactor : (opts.isAsset || hasBaseTex ? (pbr.metallicRoughnessTexture ? 0.0 : 0.1) : 1.0);
    const rawRough = pbr.roughnessFactor !== undefined ? pbr.roughnessFactor : (opts.isAsset || hasBaseTex ? 0.72 : 1.0);
    const matOpts = {
      color: col,
      metalness: (opts.isAsset || hasBaseTex) ? Math.min(rawMetal, 0.28) : Math.min(rawMetal, 0.58),
      roughness: (opts.isAsset || hasBaseTex) ? Math.max(rawRough, 0.25) : rawRough,
      side: THREE.DoubleSide,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    };
    if (hasBaseTex) {
      const tex = getTexture(pbr.baseColorTexture.index, true);
      if (tex) matOpts.map = tex;
    }
    const em = m.emissiveFactor;
    if (Array.isArray(em) && (em[0] > 0 || em[1] > 0 || em[2] > 0)) {
      matOpts.emissive = new THREE.Color().setRGB(em[0] || 0, em[1] || 0, em[2] || 0, THREE.LinearSRGBColorSpace);
      matOpts.emissiveIntensity = 1.5;
    }
    if (m.alphaMode === "MASK") {
      matOpts.alphaTest = m.alphaCutoff !== undefined ? m.alphaCutoff : 0.5;
    } else if (m.alphaMode === "BLEND") {
      matOpts.transparent = true;
      matOpts.opacity = bcf[3] ?? 1.0;
    }
    return new THREE.MeshStandardMaterial(matOpts);
  });
  const defaultMat = new THREE.MeshStandardMaterial({ color: 0x8d9db0, metalness: 0.15, roughness: 0.55, side: THREE.DoubleSide });
  const defaultVtxMat = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true, metalness: 0.08, roughness: 0.62, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  const vtxMatCache = new Map();
  const dark = typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches;
  const edgeMat = new THREE.LineBasicMaterial({ color: dark ? 0x0b0c0e : 0x1e2228, transparent: true, opacity: 0.32 });

  const isLargeScene = (gltf.meshes || []).length > 400;
  const meshData = (gltf.meshes || []).map((meshDef) => {
    const prims = [];
    for (const pr of (meshDef.primitives || [])) {
      if (pr.mode !== undefined && pr.mode !== 4) continue;
      const attrs = pr.attributes || {};
      if (attrs.POSITION === undefined) continue;
      const g = new THREE.BufferGeometry();
      const pos = _readAccessor(gltf, ab, binOff, binLen, attrs.POSITION);
      let idxArr = null;
      if (pr.indices !== undefined) {
        idxArr = _readAccessor(gltf, ab, binOff, binLen, pr.indices);
      }
      g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      const vCount = (pos.length / 3) | 0;
      const triCount = idxArr ? ((idxArr.length / 3) | 0) : ((vCount / 3) | 0);
      const bvh = (opts.skipBvh || (isLargeScene && triCount <= 64)) ? null : buildMeshBvh(pos, idxArr);
      if (idxArr) {
        g.setIndex(new THREE.BufferAttribute(idxArr, 1));
      }
      if (attrs.NORMAL !== undefined) {
        g.setAttribute("normal", new THREE.BufferAttribute(_readAccessor(gltf, ab, binOff, binLen, attrs.NORMAL), 3));
      } else {
        g.computeVertexNormals();
      }
      if (attrs.TEXCOORD_0 !== undefined) {
        const uv = _readAccessor(gltf, ab, binOff, binLen, attrs.TEXCOORD_0);
        if (uv) g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
      }
      let hasVtxColor = false;
      if (attrs.COLOR_0 !== undefined) {
        const cAcc = (gltf.accessors || [])[attrs.COLOR_0];
        const col = _readAccessor(gltf, ab, binOff, binLen, attrs.COLOR_0);
        if (col && cAcc) {
          const itemSize = cAcc.type === "VEC4" ? 4 : 3;
          const isInt = col instanceof Uint8Array || col instanceof Uint16Array;
          g.setAttribute("color", new THREE.BufferAttribute(col, itemSize, isInt));
          hasVtxColor = true;
        }
      }
      g.computeBoundingBox();
      g.computeBoundingSphere();
      g.userData.bvh = bvh;

      let edgeGeom = null;
      if (!opts.skipEdges && !isLargeScene && vCount > 0 && vCount <= 25000 && g.boundingBox) {
        const b = g.boundingBox;
        const edgeArr = buildCreaseEdges(pos, idxArr, [b.min.x, b.min.y, b.min.z, b.max.x, b.max.y, b.max.z], 34);
        if (edgeArr.length) {
          edgeGeom = new THREE.BufferGeometry();
          edgeGeom.setAttribute("position", new THREE.BufferAttribute(edgeArr, 3));
          edgeGeom.boundingBox = b.clone();
          edgeGeom.boundingSphere = g.boundingSphere ? g.boundingSphere.clone() : null;
        }
      }
      let mat = pr.material !== undefined && materials[pr.material] ? materials[pr.material] : defaultMat;
      if (hasVtxColor) {
        if (mat === defaultMat) {
          mat = defaultVtxMat;
        } else {
          let vc = vtxMatCache.get(pr.material);
          if (!vc) {
            vc = mat.clone();
            vc.vertexColors = true;
            vtxMatCache.set(pr.material, vc);
          }
          mat = vc;
        }
      }
      prims.push({ geometry: g, edgeGeom, material: mat, vCount, triCount });
    }
    return prims;
  });

  const partsMap = new Map();
  let totalTris = 0;
  const nodes = (gltf.nodes || []).map((nd, idx) => {
    const grp = new THREE.Group();
    grp.name = nd.name || ("node_" + idx);
    if (Array.isArray(nd.matrix) && nd.matrix.length === 16) {
      const m4 = new THREE.Matrix4().fromArray(nd.matrix);
      m4.decompose(grp.position, grp.quaternion, grp.scale);
    } else {
      if (Array.isArray(nd.translation)) grp.position.set(nd.translation[0], nd.translation[1], nd.translation[2]);
      if (Array.isArray(nd.rotation)) grp.quaternion.set(nd.rotation[0], nd.rotation[1], nd.rotation[2], nd.rotation[3]);
      if (Array.isArray(nd.scale)) grp.scale.set(nd.scale[0], nd.scale[1], nd.scale[2]);
    }
    if (nd.mesh !== undefined && meshData[nd.mesh]) {
      const wrap = new THREE.Group();
      wrap.name = grp.name + "__wrap";
      grp.add(wrap);
      let entry = partsMap.get(grp.name);
      if (!entry) {
        entry = {
          id: grp.name,
          node: grp,
          wrap,
          meshes: [],
          edges: [],
          hidden: false,
          localExplodeDir: new THREE.Vector3(),
          restCenterWorld: new THREE.Vector3(),
          restSizeMm: [0, 0, 0],
        };
        partsMap.set(grp.name, entry);
      }
      for (const pr of meshData[nd.mesh]) {
        totalTris += pr.triCount || 0;
        const origEm = pr.material.emissive ? pr.material.emissive.clone() : new THREE.Color(0x000000);
        const origEmI = pr.material.emissiveIntensity || 0;
        const m = new THREE.Mesh(pr.geometry, pr.material);
        m.name = grp.name;
        m.userData.partId = grp.name;
        m.userData.baseMat = pr.material;
        m.userData.origEm = origEm;
        m.userData.origEmI = origEmI;
        wrap.add(m);
        entry.meshes.push(m);
        if (pr.edgeGeom) {
          const ls = new THREE.LineSegments(pr.edgeGeom, edgeMat);
          ls.userData.baseMat = edgeMat;
          wrap.add(ls);
          entry.edges.push(ls);
        }
      }
    }
    return grp;
  });

  for (let i = 0; i < (gltf.nodes || []).length; i++) {
    for (const cIdx of (gltf.nodes[i].children || [])) {
      if (nodes[cIdx]) nodes[i].add(nodes[cIdx]);
    }
  }

  const root = new THREE.Group();
  const scDef = (gltf.scenes || [])[gltf.scene ?? 0];
  const rootIdxs = scDef && Array.isArray(scDef.nodes) ? scDef.nodes : nodes.map((_, i) => i).filter((i) => !gltf.nodes.some((n) => (n.children || []).includes(i)));
  for (const rIdx of rootIdxs) {
    if (nodes[rIdx]) root.add(nodes[rIdx]);
  }

  const tracks = [];
  let maxDuration = 0;
  for (const anim of (gltf.animations || [])) {
    const samplers = anim.samplers || [];
    for (const ch of (anim.channels || [])) {
      const sm = samplers[ch.sampler];
      const tgt = ch.target || {};
      const obj = tgt.node !== undefined ? nodes[tgt.node] : null;
      if (!sm || !obj || !tgt.path) continue;
      const times = _readAccessor(gltf, ab, binOff, binLen, sm.input);
      let vals = _readAccessor(gltf, ab, binOff, binLen, sm.output);
      if (!times || !vals || !times.length) continue;
      const dur = times[times.length - 1] || 0;
      if (dur > maxDuration) maxDuration = dur;
      const prop = tgt.path === "rotation" ? "quaternion" : tgt.path === "translation" ? "position" : tgt.path === "scale" ? "scale" : null;
      if (!prop) continue;
      const strideComp = prop === "quaternion" ? 4 : 3;
      if (sm.interpolation === "CUBICSPLINE") {
        const stripped = new Float32Array(times.length * strideComp);
        for (let k = 0; k < times.length; k++) {
          const base = k * 3 * strideComp + strideComp;
          for (let q = 0; q < strideComp; q++) stripped[k * strideComp + q] = vals[base + q];
        }
        vals = stripped;
      }
      const interp = sm.interpolation === "STEP" ? THREE.InterpolateDiscrete : THREE.InterpolateLinear;
      const track = prop === "quaternion"
        ? new THREE.QuaternionKeyframeTrack(obj.uuid + ".quaternion", times, vals, interp)
        : new THREE.VectorKeyframeTrack(obj.uuid + "." + prop, times, vals, interp);
      tracks.push(track);
    }
  }
  const clip = tracks.length ? new THREE.AnimationClip("motion", maxDuration || 1, tracks) : null;
  const partCount = partsMap.size || (gltf.meshes || []).length;
  return { root, clip, partCount, partsMap, materials, edgeMat, defaultMat, extraMaterials: [defaultVtxMat, ...vtxMatCache.values()], totalTris, textures };
}

function _geometryFromStlData(data) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(data.posArr, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(data.nrmArr, 3));
  g.boundingBox = new THREE.Box3(
    new THREE.Vector3(data.bbox[0], data.bbox[1], data.bbox[2]),
    new THREE.Vector3(data.bbox[3], data.bbox[4], data.bbox[5])
  );
  g.boundingSphere = new THREE.Sphere(
    new THREE.Vector3(data.bsphere[0], data.bsphere[1], data.bsphere[2]),
    data.bsphere[3]
  );
  g.userData.bvh = data.bvh || null;
  return { geometry: g, triangles: data.triangles, edgeArr: data.edgeArr || null };
}

export function parseStl(buffer) {
  return _geometryFromStlData(buildStlData(buffer));
}

export async function showStl(host, buffer) {
  const stlData = await _runMeshWorker("stl", buffer, buildStlData);
  const { geometry, triangles, edgeArr } = _geometryFromStlData(stlData);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  renderer.setClearColor(dark ? 0x1b1d21 : 0xf4f5f7, 1);
  const baseDpr = Math.min(devicePixelRatio || 1, 2);
  let curDpr = baseDpr;
  renderer.setPixelRatio(baseDpr);
  host.replaceChildren(renderer.domElement);
  renderer.domElement.style.cssText = "display:block;width:100%;height:100%";

  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x6f7580, 1.3));
  const key = new THREE.DirectionalLight(0xffffff, 1.75); key.position.set(3, -4, 6); scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.85); fill.position.set(-4, 3, 2); scene.add(fill);
  const group = new THREE.Group();
  const mat = new THREE.MeshStandardMaterial({ color: 0x8d9db0, metalness: 0.2, roughness: 0.5, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  const lineMat = new THREE.LineBasicMaterial({ color: dark ? 0x0b0c0e : 0x20242a, transparent: true, opacity: 0.35 });
  group.add(new THREE.Mesh(geometry, mat));
  let edgeGeom = null;
  if (edgeArr && edgeArr.length) {
    edgeGeom = new THREE.BufferGeometry();
    edgeGeom.setAttribute("position", new THREE.BufferAttribute(edgeArr, 3));
    edgeGeom.boundingBox = geometry.boundingBox.clone();
    edgeGeom.boundingSphere = geometry.boundingSphere.clone();
    group.add(new THREE.LineSegments(edgeGeom, lineMat));
  }
  scene.add(group);
  scene.updateMatrixWorld(true);
  scene.matrixWorldAutoUpdate = false;

  const box = geometry.boundingBox.clone();
  const size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
  const radius = Math.max(size.x, size.y, size.z, 1e-3);
  const camera = new THREE.PerspectiveCamera(35, 1, Math.max(radius / 200, 1e-4), radius * 100);
  camera.up.set(0, 0, 1);
  camera.position.copy(center).add(new THREE.Vector3(1, -1.25, 0.9).normalize().multiplyScalar(radius * 2.5));

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(center); controls.enableDamping = true; controls.update();

  const hostDialog = (host && typeof host.closest === "function") ? host.closest("dialog") : null;
  const hasOpenDialog = () => {
    if (typeof document === "undefined") return false;
    for (const d of document.querySelectorAll("dialog[open]")) if (d !== hostDialog) return true;
    return false;
  };
  let alive = true, paused = false, raf = 0, interacting = false, activeUntil = performance.now() + 200;
  let inControlsUpdate = false;
  let canvasW = 300, canvasH = 300;
  const setDpr = (next) => {
    if (Math.abs(next - curDpr) > 0.02) {
      curDpr = next;
      renderer.setPixelRatio(next);
      renderer.setSize(canvasW, canvasH, false);
    }
  };
  const fit = () => {
    canvasW = host.clientWidth || 300;
    canvasH = host.clientHeight || 300;
    renderer.setSize(canvasW, canvasH, false);
    camera.aspect = canvasW / canvasH;
    camera.updateProjectionMatrix();
    if (alive && !paused && !hasOpenDialog()) kickLoop(120);
  };
  const ro = new ResizeObserver(fit); ro.observe(host); fit();

  const renderFrame = (forceFull = false) => {
    inControlsUpdate = true;
    const moved = controls.update();
    inControlsUpdate = false;
    const moving = !forceFull && (interacting || moved || performance.now() < activeUntil);
    if (!forceFull && moving && triangles > 65000 && baseDpr > 1.25) {
      setDpr(Math.min(baseDpr, 1.25));
    } else if (curDpr !== baseDpr) {
      setDpr(baseDpr);
    }
    renderer.render(scene, camera);
    return moved;
  };
  const loop = () => {
    raf = 0;
    if (!alive || paused || hasOpenDialog()) return;
    const moved = renderFrame(false);
    if (moved || interacting || performance.now() < activeUntil) {
      raf = requestAnimationFrame(loop);
    } else if (curDpr !== baseDpr) {
      setDpr(baseDpr);
      renderer.render(scene, camera);
    }
  };
  const kickLoop = (ms = 80) => {
    if (ms > 0) activeUntil = Math.max(activeUntil, performance.now() + ms);
    if (alive && !paused && !hasOpenDialog() && !raf) raf = requestAnimationFrame(loop);
  };
  const onStart = () => { interacting = true; kickLoop(80); };
  const onEnd = () => { interacting = false; kickLoop(80); };
  const onChange = () => { if (!inControlsUpdate) kickLoop(80); };
  controls.addEventListener("start", onStart);
  controls.addEventListener("end", onEnd);
  controls.addEventListener("change", onChange);
  const detachVis = _attachRenderPause(host, (p) => { paused = p; if (!p && alive && !hasOpenDialog() && !raf) kickLoop(120); });
  renderFrame(true);

  let thumbCanvas = null, thumbCtx = null;
  return {
    size: [size.x, size.y, size.z],
    parts: triangles,
    snapshotDataUrl(maxWidth = 0) {
      renderFrame(true);
      const src = renderer.domElement;
      if (maxWidth > 0 && src.width > maxWidth && typeof document !== "undefined") {
        const s = maxWidth / src.width;
        const w = Math.max(1, Math.round(src.width * s));
        const h = Math.max(1, Math.round(src.height * s));
        if (!thumbCanvas) {
          thumbCanvas = document.createElement("canvas");
          thumbCtx = thumbCanvas.getContext("2d");
        }
        if (thumbCanvas.width !== w) thumbCanvas.width = w;
        if (thumbCanvas.height !== h) thumbCanvas.height = h;
        if (thumbCtx) {
          thumbCtx.clearRect(0, 0, w, h);
          thumbCtx.drawImage(src, 0, 0, w, h);
          try { return thumbCanvas.toDataURL("image/jpeg", 0.82); } catch (_e) {}
        }
      }
      try { return src.toDataURL("image/png"); } catch (_e) { return ""; }
    },
    dispose() {
      alive = false;
      if (raf) cancelAnimationFrame(raf);
      detachVis();
      ro.disconnect();
      controls.removeEventListener("start", onStart);
      controls.removeEventListener("end", onEnd);
      controls.removeEventListener("change", onChange);
      controls.dispose();
      renderer.dispose();
      geometry.dispose();
      if (edgeGeom) edgeGeom.dispose();
      mat.dispose();
      lineMat.dispose();
      renderer.domElement.remove();
    },
  };
}

function _attachRenderPause(host, setPaused) {
  let offscreen = false;
  const update = () => setPaused(offscreen || (typeof document !== "undefined" && document.hidden));
  const onCv = (ev) => { offscreen = !!ev.skipped; update(); };
  host.addEventListener("contentvisibilityautostatechange", onCv);
  let io = null;
  if (typeof document !== "undefined" && !("contentVisibility" in document.documentElement.style) && typeof IntersectionObserver !== "undefined") {
    io = new IntersectionObserver((entries) => {
      offscreen = entries.some((e) => !e.isIntersecting);
      update();
    }, { rootMargin: "150px" });
    io.observe(host);
  }
  const onDoc = () => update();
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", onDoc);
  return () => {
    host.removeEventListener("contentvisibilityautostatechange", onCv);
    if (io) io.disconnect();
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", onDoc);
  };
}

function _assembleStepScene(data) {
  const dark = typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches;
  const edgeMat = new THREE.LineBasicMaterial({ color: dark ? 0x0b0c0e : 0x20242a, transparent: true, opacity: 0.34 });
  const defaultMat = new THREE.MeshStandardMaterial({ color: 0x8d9db0, metalness: 0.22, roughness: 0.52, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  const matCache = new Map();
  const root = new THREE.Group();
  const partsMap = new Map();

  for (const pd of (data.partsData || [])) {
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.BufferAttribute(pd.posArr, 3));
    geom.setAttribute("normal", new THREE.BufferAttribute(pd.nrmArr, 3));
    geom.setIndex(new THREE.BufferAttribute(pd.idxArr, 1));
    geom.boundingBox = new THREE.Box3(
      new THREE.Vector3(pd.bbox[0], pd.bbox[1], pd.bbox[2]),
      new THREE.Vector3(pd.bbox[3], pd.bbox[4], pd.bbox[5])
    );
    geom.boundingSphere = new THREE.Sphere(
      new THREE.Vector3(pd.bsphere[0], pd.bsphere[1], pd.bsphere[2]),
      pd.bsphere[3]
    );
    geom.userData.bvh = pd.bvh || null;

    const colKey = String(pd.color || "#8d9db0").toLowerCase();
    let mat = matCache.get(colKey);
    if (!mat) {
      mat = new THREE.MeshStandardMaterial({
        color: new THREE.Color(colKey),
        metalness: 0.22,
        roughness: 0.52,
        side: THREE.DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      });
      matCache.set(colKey, mat);
    }

    const grp = new THREE.Group();
    grp.name = pd.id;
    const wrap = new THREE.Group();
    wrap.name = pd.id + "__wrap";
    grp.add(wrap);

    const m = new THREE.Mesh(geom, mat);
    m.name = pd.id;
    m.userData.partId = pd.id;
    m.userData.baseMat = mat;
    m.userData.origEm = new THREE.Color(0x000000);
    m.userData.origEmI = 0;
    wrap.add(m);

    const edges = [];
    if (pd.edgeArr && pd.edgeArr.length) {
      const eg = new THREE.BufferGeometry();
      eg.setAttribute("position", new THREE.BufferAttribute(pd.edgeArr, 3));
      eg.boundingBox = geom.boundingBox.clone();
      eg.boundingSphere = geom.boundingSphere.clone();
      const ls = new THREE.LineSegments(eg, edgeMat);
      ls.userData.baseMat = edgeMat;
      wrap.add(ls);
      edges.push(ls);
    }

    root.add(grp);
    partsMap.set(pd.id, {
      id: pd.id,
      node: grp,
      wrap,
      meshes: [m],
      edges,
      hidden: false,
      localBox: geom.boundingBox.clone(),
      localExplodeDir: new THREE.Vector3(),
      restCenterWorld: new THREE.Vector3(),
      restSizeMm: pd.sizeMm || [0, 0, 0],
    });
  }

  return {
    root,
    clip: null,
    partCount: partsMap.size,
    partsMap,
    materials: [...matCache.values()],
    edgeMat,
    defaultMat,
    totalTris: data.totalTris || 0,
  };
}

export function parseStepMesh(mesh) {
  return _assembleStepScene(buildStepPartsData(mesh));
}

export async function showStep(host, mesh, opts = {}) {
  if (!mesh || !mesh.faces || !mesh.faces.length) throw new Error("this STEP file has no solid shapes to draw");
  const built = await _runMeshWorker("step", mesh, buildStepPartsData);
  const parsed = _assembleStepScene(built);
  return _mountInteractiveScene(host, parsed, opts, { zUp: true, unitScale: 1, sizeOverride: mesh.size });
}

function _createStudioEnv(renderer) {
  try {
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color(0xdbe2ec);
    const specs = [
      [[3, 4, 3], [5, 5], 0xffffff],
      [[-3, 3, -2], [5, 5], 0xeaf2ff],
      [[0, 5, -3], [6, 6], 0xfff5e8],
      [[0, -3, 2], [6, 6], 0xd8e0ea],
    ];
    const meshes = [];
    for (const [pos, sz, hex] of specs) {
      const geom = new THREE.PlaneGeometry(sz[0], sz[1]);
      const mat = new THREE.MeshBasicMaterial({ color: hex, side: THREE.DoubleSide });
      const plane = new THREE.Mesh(geom, mat);
      plane.position.set(pos[0], pos[1], pos[2]);
      plane.lookAt(0, 0, 0);
      envScene.add(plane);
      meshes.push([geom, mat]);
    }
    const envRT = pmrem.fromScene(envScene, 0.04);
    for (const [geom, mat] of meshes) {
      geom.dispose();
      mat.dispose();
    }
    pmrem.dispose();
    return envRT;
  } catch (_e) {
    return null;
  }
}

export async function showGlb(host, buffer, opts = {}) {
  const parsed = parseGlb(buffer, opts);
  return _mountInteractiveScene(host, parsed, opts, { zUp: false, unitScale: Number(opts.unitScale) > 0 ? Number(opts.unitScale) : 1000 });   // opts.unitScale = millimetres per model unit (project GLBs are already in mm -> 1)
}

function _mountInteractiveScene(host, parsed, opts = {}, cfg = {}) {
  const zUp = !!cfg.zUp;
  const unitScale = cfg.unitScale || 1000;
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.localClippingEnabled = true;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const isAssetView = !!opts.isAsset;
  renderer.setClearColor(isAssetView ? (dark ? 0x262b33 : 0xf6f7fb) : (dark ? 0x1b1d21 : 0xf4f5f7), 1);
  const baseDpr = Math.min(devicePixelRatio || 1, 2);
  let curDpr = baseDpr;
  renderer.setPixelRatio(baseDpr);
  if ("outputColorSpace" in renderer && THREE.SRGBColorSpace) renderer.outputColorSpace = THREE.SRGBColorSpace;
  // Five lights + studio env summed linearly clipped light walls to white (glare). Neutral tone mapping compresses
  // highlights while keeping material colours; asset previews default brighter so timber/leather/metal read clearly.
  if (THREE.NeutralToneMapping !== undefined) {
    renderer.toneMapping = THREE.NeutralToneMapping;
    const storedExp = isAssetView ? NaN : parseFloat((() => { try { return localStorage.getItem("cf.v3.exposure"); } catch (_) { return null; } })());
    renderer.toneMappingExposure = Number.isFinite(opts.exposure) ? opts.exposure : (Number.isFinite(storedExp) ? storedExp : (isAssetView ? 1.32 : 0.8));
  }
  host.replaceChildren(renderer.domElement);
  renderer.domElement.style.cssText = "display:block;width:100%;height:100%";
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", "Khung xem 3D tương tác");

  const scene = new THREE.Scene();
  const envRT = _createStudioEnv(renderer);
  if (envRT) {
    scene.environment = envRT.texture;
    if ("environmentIntensity" in scene) scene.environmentIntensity = isAssetView ? 1.45 : 0.9;
  }
  if (isAssetView) {
    scene.add(new THREE.HemisphereLight(0xffffff, 0xc8d0dc, 2.0));
    const key = new THREE.DirectionalLight(0xffffff, 2.35); key.position.set(zUp ? 2.8 : 2.8, zUp ? -3.6 : 4.2, zUp ? 4.6 : 3.2); scene.add(key);
    const fill = new THREE.DirectionalLight(0xffffff, 1.65); fill.position.set(-3.2, 2.6, zUp ? 2.4 : -2.2); scene.add(fill);
    const rim = new THREE.DirectionalLight(0xffffff, 1.55); rim.position.set(0.0, zUp ? 3.8 : 2.6, -4.0); scene.add(rim);
    const bounce = new THREE.DirectionalLight(0xfffaf2, 1.05); bounce.position.set(0.5, zUp ? -2.2 : -1.8, zUp ? -1.5 : 3.0); scene.add(bounce);
  } else {
    scene.add(new THREE.HemisphereLight(0xffffff, 0x6f7580, 1.35));
    const key = new THREE.DirectionalLight(0xffffff, 1.85); key.position.set(zUp ? 2.5 : 2.5, zUp ? -3.5 : 4.0, zUp ? 4.5 : 3.0); scene.add(key);
    const fill = new THREE.DirectionalLight(0xffffff, 0.95); fill.position.set(-3.0, 2.0, zUp ? 2.0 : -2.0); scene.add(fill);
    const rim = new THREE.DirectionalLight(0xffffff, 0.75); rim.position.set(0.0, zUp ? 3.5 : 1.5, -4.0); scene.add(rim);
  }
  scene.add(parsed.root);
  scene.updateMatrixWorld(true);

  let worldVersion = 1;
  let helperBoxesDirty = true;
  const sceneBox = new THREE.Box3();
  const tmpBox = new THREE.Box3();
  const tmpSubBox = new THREE.Box3();
  const tmpSz = new THREE.Vector3();
  const invWrap = new THREE.Matrix4();
  const relMat = new THREE.Matrix4();
  const invLinear = new THREE.Matrix4();

  for (const entry of parsed.partsMap.values()) {
    if (!entry.localBox) {
      entry.localBox = new THREE.Box3();
      invWrap.copy(entry.wrap.matrixWorld).invert();
      for (const m of entry.meshes) {
        if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
        if (m.geometry.boundingBox && !m.geometry.boundingBox.isEmpty()) {
          relMat.multiplyMatrices(invWrap, m.matrixWorld);
          tmpSubBox.copy(m.geometry.boundingBox).applyMatrix4(relMat);
          entry.localBox.union(tmpSubBox);
        }
      }
    }
    entry.localCenter = entry.localBox.isEmpty() ? new THREE.Vector3() : entry.localBox.getCenter(new THREE.Vector3());
    entry.worldBox = entry.localBox.clone().applyMatrix4(entry.wrap.matrixWorld);
    entry.worldBoxVer = worldVersion;
    if (!entry.worldBox.isEmpty()) sceneBox.union(entry.worldBox);
  }

  const size = sceneBox.isEmpty() ? new THREE.Vector3(1, 1, 1) : sceneBox.getSize(new THREE.Vector3());
  const center = sceneBox.isEmpty() ? new THREE.Vector3(0, 0, 0) : sceneBox.getCenter(new THREE.Vector3());
  const radius = Math.max(size.x, size.y, size.z, zUp ? 1e-3 : 0.1);

  for (const entry of parsed.partsMap.values()) {
    entry.worldBox.getCenter(entry.restCenterWorld);
    entry.worldBox.getSize(tmpSz);
    if (!entry.restSizeMm || (entry.restSizeMm[0] === 0 && entry.restSizeMm[1] === 0 && entry.restSizeMm[2] === 0)) {
      entry.restSizeMm = [
        Math.round(tmpSz.x * unitScale * 10) / 10,
        Math.round((zUp ? tmpSz.y : tmpSz.z) * unitScale * 10) / 10,
        Math.round((zUp ? tmpSz.z : tmpSz.y) * unitScale * 10) / 10,
      ];
    }
    invLinear.copy(entry.node.matrixWorld).setPosition(0, 0, 0).invert();
    entry.localExplodeDir.copy(entry.restCenterWorld).sub(center).applyMatrix4(invLinear);
  }

  const grid = new THREE.GridHelper(radius * 2.2, 12, dark ? 0x3b4048 : 0xc5c9d0, dark ? 0x2a2d33 : 0xe0e3e8);
  if (zUp) {
    grid.rotation.x = Math.PI / 2;
    grid.position.set(center.x, center.y, isFinite(sceneBox.min.z) ? sceneBox.min.z - radius * 0.001 : 0);
  } else {
    grid.position.set(center.x, isFinite(sceneBox.min.y) ? sceneBox.min.y - radius * 0.001 : 0, center.z);
  }
  scene.add(grid);

  const perspCam = new THREE.PerspectiveCamera(35, 1, Math.max(radius / 200, 0.001), radius * 100);
  const orthoCam = new THREE.OrthographicCamera(-radius, radius, radius, -radius, -radius * 50, radius * 100);
  perspCam.up.set(0, zUp ? 0 : 1, zUp ? 1 : 0);
  orthoCam.up.set(0, zUp ? 0 : 1, zUp ? 1 : 0);
  let camera = perspCam;
  let projMode = "persp";
  const homeDir = (zUp ? new THREE.Vector3(1.0, -1.25, 0.9) : new THREE.Vector3(1.15, 0.72, 1.35)).normalize();
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = isAssetView ? 0.08 : 0.055;
  controls.rotateSpeed = isAssetView ? 0.9 : 1.0;
  controls.autoRotate = !!opts.autoRotate;
  controls.autoRotateSpeed = 2.2;
  // navigation: wheel zooms toward the point under the cursor (not the orbit centre), arrow keys pan
  // (Shift/Ctrl + arrows orbit) once the canvas has focus
  controls.zoomToCursor = !isAssetView;
  controls.keyPanSpeed = 28;
  renderer.domElement.tabIndex = 0;
  renderer.domElement.style.outline = "none";
  controls.listenToKeyEvents(renderer.domElement);
  const updateOrthoFrustum = () => {
    const aspect = Math.max(0.1, canvasW / Math.max(1, canvasH));
    const dist = Math.max(radius * 0.05, camera.position.distanceTo(controls.target));
    const halfH = dist * Math.tan(THREE.MathUtils.degToRad(perspCam.fov * 0.5));
    orthoCam.left = -halfH * aspect;
    orthoCam.right = halfH * aspect;
    orthoCam.top = halfH;
    orthoCam.bottom = -halfH;
    orthoCam.zoom = 1;
    orthoCam.updateProjectionMatrix();
  };
  const resetView = () => {
    camera.position.copy(center).addScaledVector(homeDir, radius * 2.35);
    controls.target.copy(center);
    if (projMode === "ortho") updateOrthoFrustum();
    controls.update();
  };
  resetView();

  const mixer = parsed.clip ? new THREE.AnimationMixer(parsed.root) : null;
  const action = mixer ? mixer.clipAction(parsed.clip) : null;
  const duration = parsed.clip ? parsed.clip.duration : 0;
  const hasAnimation = !!(action && duration > 0);
  // Rest-pose default: keep motion paused on load until the user clicks Play or scrubs.
  let playing = hasAnimation && !!opts.autoplay;
  if (action) {
    action.setLoop(THREE.LoopRepeat, Infinity);
    action.play();
    mixer.setTime(0);
    mixer.update(0);
  }

  let selectedId = null, hoveredId = null, isolatedId = null, explodeAmt = 0;
  let shadingMode = "shaded";
  const selEdgeMat = new THREE.LineBasicMaterial({ color: 0xff9f1c, transparent: true, opacity: 1.0 });
  const hovEdgeMat = new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.85 });
  const hlMeshMats = new Map(); // cached highlight material clones keyed by baseMat.uuid + mode

  const getHighlightMat = (m, isSel) => {
    const baseMat = m.userData.colorMat || m.userData.baseMat || m.material;
    const hexKey = m.userData.colorHex || "";
    const key = baseMat.uuid + ":" + hexKey + (isSel ? ":s" : ":h");
    let hm = hlMeshMats.get(key);
    if (!hm) {
      hm = baseMat.clone();
      if (m.userData.origEmI > 0) {
        hm.emissive.copy(m.userData.origEm);
        hm.emissiveIntensity = m.userData.origEmI;
      } else {
        const lum = 0.2126 * hm.color.r + 0.7152 * hm.color.g + 0.0722 * hm.color.b;
        if (lum < 0.06) {
          hm.emissive.setHex(0x60a5fa);
          hm.emissiveIntensity = isSel ? 0.20 : 0.09;
        } else {
          hm.emissive.copy(hm.color);
          hm.emissiveIntensity = isSel ? 0.22 : 0.09;
        }
      }
      hlMeshMats.set(key, hm);
    }
    return hm;
  };

  const selBox = new THREE.Box3();
  const selHelper = new THREE.Box3Helper(selBox, 0xff9f1c);
  selHelper.visible = false;
  selHelper.renderOrder = 2;
  selHelper.material.depthTest = false;
  selHelper.material.transparent = true;
  selHelper.material.opacity = 0.92;
  scene.add(selHelper);
  const hovBox = new THREE.Box3();
  const hovHelper = new THREE.Box3Helper(hovBox, 0x38bdf8);
  hovHelper.visible = false;
  hovHelper.renderOrder = 1;
  hovHelper.material.depthTest = false;
  hovHelper.material.transparent = true;
  hovHelper.material.opacity = 0.65;
  scene.add(hovHelper);

  // Sync static transforms once, then freeze automatic per-frame scene graph traversal during orbit.
  scene.updateMatrixWorld(true);
  parsed.root.updateMatrixWorld(true);
  scene.matrixWorldAutoUpdate = false;

  const updateSceneMatrices = () => {
    parsed.root.updateMatrixWorld(true);
    worldVersion++;
    helperBoxesDirty = true;
  };

  const updateEntryMatrices = (entry) => {
    if (!entry || !entry.wrap) return;
    entry.wrap.updateMatrixWorld(true);
    entry.worldBox.copy(entry.localBox).applyMatrix4(entry.wrap.matrixWorld);
    entry.worldBoxVer = worldVersion;
    helperBoxesDirty = true;
  };

  const getEntryWorldBox = (entry) => {
    if (entry.worldBoxVer !== worldVersion) {
      entry.worldBox.copy(entry.localBox).applyMatrix4(entry.wrap.matrixWorld);
      entry.worldBoxVer = worldVersion;
    }
    return entry.worldBox;
  };

  const syncHelperBoxes = () => {
    if (!helperBoxesDirty) return;
    helperBoxesDirty = false;
    const selEntry = selectedId ? parsed.partsMap.get(selectedId) : null;
    const hovEntry = (hoveredId && hoveredId !== selectedId) ? parsed.partsMap.get(hoveredId) : null;
    if (selEntry && selEntry.wrap.visible) {
      selBox.copy(getEntryWorldBox(selEntry));
      if (!selBox.isEmpty()) { selBox.expandByScalar(radius * 0.003); selHelper.visible = true; }
      else selHelper.visible = false;
    } else {
      selHelper.visible = false;
    }
    if (hovEntry && hovEntry.wrap.visible) {
      hovBox.copy(getEntryWorldBox(hovEntry));
      if (!hovBox.isEmpty()) { hovBox.expandByScalar(radius * 0.002); hovHelper.visible = true; }
      else hovHelper.visible = false;
    } else {
      hovHelper.visible = false;
    }
  };

  let highlightedIds = new Set();
  let visVersion = 0;
  const applyVisibility = () => {
    visVersion++;
    for (const entry of parsed.partsMap.values()) {
      entry.wrap.visible = isolatedId ? (entry.id === isolatedId) : (!entry.hidden && !entry.layerHidden);
    }
    helperBoxesDirty = true;
  };
  const applyHighlight = () => {
    const nextIds = new Set();
    if (selectedId) nextIds.add(selectedId);
    if (hoveredId) nextIds.add(hoveredId);

    for (const pid of highlightedIds) {
      if (!nextIds.has(pid)) {
        const entry = parsed.partsMap.get(pid);
        if (!entry) continue;
        for (const m of entry.meshes) {
          const restMat = m.userData.colorMat || m.userData.baseMat;
          if (restMat) m.material = restMat;
        }
        for (const e of entry.edges) {
          if (e.userData.baseMat) e.material = e.userData.baseMat;
        }
      }
    }
    for (const pid of nextIds) {
      const entry = parsed.partsMap.get(pid);
      if (!entry) continue;
      const isSel = pid === selectedId;
      for (const m of entry.meshes) {
        m.material = getHighlightMat(m, isSel);
      }
      const em = isSel ? selEdgeMat : hovEdgeMat;
      for (const e of entry.edges) {
        e.material = em;
      }
    }
    highlightedIds = nextIds;
    helperBoxesDirty = true;
  };

  // ---- Static batching. A building is thousands of tiny parts (one mesh each): a 12-storey tower is 136k triangles but ~11,800 draw calls per frame, so the
  // frame cost is the draw calls, not the triangles. While nothing part-specific is going on (all parts shown, nothing isolated, not exploded, normal shading,
  // no animation) the OPAQUE parts are drawn as one merged mesh per material (about 40 draw calls). Picking, hover and selection boxes keep using the
  // per-part data (they never look at mesh.visible); a selected/hovered part is drawn over the merged copy with its highlight material.
  const BATCH_MIN_PARTS = 300;
  const batchable = !(hasAnimation || opts.batch === false || parsed.partsMap.size <= BATCH_MIN_PARTS);
  const movedPartIds = new Set();
  const isEntryModified = (entry) => !!(entry && (
    (entry.userOff && entry.userOff.lengthSq() > 1e-9) ||
    Math.abs(entry.userRot || 0) > 1e-6 ||
    !!entry.userColor
  ));
  const syncMovedPart = (id, entry) => {
    if (!id) return;
    if (isEntryModified(entry)) movedPartIds.add(id);
    else movedPartIds.delete(id);
  };
  // Rebuilt only from the parts that are shown (floor filter / layers / hidden parts), whenever that set changes.
  const buildProxy = () => {
    scene.updateMatrixWorld(true);
    const groups = new Map();
    for (const entry of parsed.partsMap.values()) {
      if (!entry.wrap.visible || isEntryModified(entry)) continue;
      for (const m of entry.meshes) {
        const bm = m.userData.baseMat;
        if (!bm || bm.transparent || !m.geometry.attributes.position) continue;      // glass keeps its own order: merged transparency would sort wrongly
        if (!groups.has(bm)) groups.set(bm, []);
        groups.get(bm).push(m);
      }
    }
    const group = new THREE.Group();
    group.name = "__batched";
    const merged = [];
    const partSlices = new Map();
    const mergedByPart = new Map();
    const nrm = new THREE.Matrix3(), v = new THREE.Vector3();
    for (const [bm, list] of groups) {
      if (list.length < 2) continue;
      let nv = 0, ni = 0;
      for (const m of list) { const g = m.geometry; nv += g.attributes.position.count; ni += g.index ? g.index.count : g.attributes.position.count; }
      const pos = new Float32Array(nv * 3), nor = new Float32Array(nv * 3), idx = new Uint32Array(ni);
      let vo = 0, io = 0;
      const pidRanges = [];
      for (const m of list) {
        const g = m.geometry, pa = g.attributes.position, na = g.attributes.normal, n = pa.count;
        nrm.getNormalMatrix(m.matrixWorld);
        for (let i = 0; i < n; i++) {
          v.fromBufferAttribute(pa, i).applyMatrix4(m.matrixWorld);
          pos[(vo + i) * 3] = v.x; pos[(vo + i) * 3 + 1] = v.y; pos[(vo + i) * 3 + 2] = v.z;
          if (na) { v.fromBufferAttribute(na, i).applyMatrix3(nrm).normalize(); nor[(vo + i) * 3] = v.x; nor[(vo + i) * 3 + 1] = v.y; nor[(vo + i) * 3 + 2] = v.z; }
        }
        const ioStart = io;
        if (g.index) { const ia = g.index.array; for (let i = 0; i < ia.length; i++) idx[io++] = ia[i] + vo; }
        else for (let i = 0; i < n; i++) idx[io++] = vo + i;
        const pid = m.userData.partId;
        if (pid) {
          pidRanges.push({ pid, start: ioStart, count: io - ioStart });
          if (!mergedByPart.has(pid)) mergedByPart.set(pid, []);
          mergedByPart.get(pid).push(m);
        }
        vo += n;
        merged.push(m);
      }
      const origIdx = new Uint32Array(idx);
      const mg = new THREE.BufferGeometry();
      mg.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      mg.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
      const indexAttr = new THREE.BufferAttribute(idx, 1);
      mg.setIndex(indexAttr);
      mg.computeBoundingSphere();
      for (const r of pidRanges) {
        if (!partSlices.has(r.pid)) partSlices.set(r.pid, []);
        partSlices.get(r.pid).push({ indexAttr, origIdx, start: r.start, count: r.count });
      }
      const mesh = new THREE.Mesh(mg, bm);
      mesh.name = "__batch";
      mesh.raycast = () => {};
      group.add(mesh);
    }
    group.visible = false;
    scene.add(group);
    return { group, merged, partSlices, mergedByPart, masked: new Set(), visSet: new Set(), ver: visVersion };
  };
  let proxy = null, proxyKey = "", dragState = null, gizState = null, partDragging = false;
  const syncProxyMask = (nextMask) => {
    if (!proxy) return;
    const dirtyAttrs = new Set();
    for (const pid of proxy.masked) {
      if (nextMask.has(pid)) continue;
      for (const sl of proxy.partSlices.get(pid) || []) {
        sl.indexAttr.array.set(sl.origIdx.subarray(sl.start, sl.start + sl.count), sl.start);
        if (typeof sl.indexAttr.addUpdateRange === "function") sl.indexAttr.addUpdateRange(sl.start, sl.count);
        dirtyAttrs.add(sl.indexAttr);
      }
    }
    for (const pid of nextMask) {
      if (proxy.masked.has(pid)) continue;
      for (const sl of proxy.partSlices.get(pid) || []) {
        sl.indexAttr.array.fill(0, sl.start, sl.start + sl.count);
        if (typeof sl.indexAttr.addUpdateRange === "function") sl.indexAttr.addUpdateRange(sl.start, sl.count);
        dirtyAttrs.add(sl.indexAttr);
      }
    }
    for (const attr of dirtyAttrs) attr.needsUpdate = true;
    proxy.masked = nextMask;
  };
  const dropProxy = () => {
    if (!proxy) return;
    for (const m of proxy.merged) m.visible = true;
    scene.remove(proxy.group);
    for (const c of proxy.group.children) c.geometry.dispose();
    proxy = null; proxyKey = "";
  };
  const syncProxy = () => {
    if (!batchable) return;
    const on = !isolatedId && explodeAmt === 0 && shadingMode === "shaded";
    if (!on) {
      if (proxy && proxy.group.visible) {
        for (const m of proxy.merged) m.visible = true;
        proxy.visSet.clear();
        proxy.group.visible = false;
        proxyKey = "";
      }
      return;
    }
    if (proxy && proxy.ver !== visVersion) dropProxy();
    if (!proxy) proxy = buildProxy();
    if (!proxy) return;
    const maskSet = new Set(movedPartIds);
    if (dragState && dragState.moved) {
      maskSet.add(dragState.id);
      for (const p of dragState.peers || []) maskSet.add(p.id);
    }
    if (gizState && gizState.id) maskSet.add(gizState.id);
    syncProxyMask(maskSet);
    const visSet = new Set(highlightedIds);
    for (const pid of maskSet) visSet.add(pid);
    const key = visSet.size ? [...visSet].sort().join(",") : "";
    if (key === proxyKey && proxy.group.visible) return;
    const wasVisible = proxy.group.visible;
    proxyKey = key;
    proxy.group.visible = true;
    if (!wasVisible) {
      for (const m of proxy.merged) m.visible = visSet.has(m.userData.partId);
    } else {
      for (const pid of proxy.visSet) {
        if (!visSet.has(pid)) for (const m of proxy.mergedByPart.get(pid) || []) m.visible = false;
      }
      for (const pid of visSet) {
        if (!proxy.visSet.has(pid)) for (const m of proxy.mergedByPart.get(pid) || []) m.visible = true;
      }
    }
    proxy.visSet = visSet;
  };

  const hostDialog = (host && typeof host.closest === "function") ? host.closest("dialog") : null;
  const hasOpenDialog = () => {
    if (typeof document === "undefined") return false;
    for (const d of document.querySelectorAll("dialog[open]")) if (d !== hostDialog) return true;
    return false;
  };
  let alive = true, visPaused = false, raf = 0, lastT = performance.now(), activeUntil = performance.now() + 200;
  let interacting = false, camMoving = false, inControlsUpdate = false;
  let avgRenderMs = 8;
  const heavyScene = (parsed.totalTris || 0) > 65000 || (parsed.partCount || 0) > 90;
  let canvasW = 320, canvasH = 240;
  let cachedCanvasRect = null, cachedHostRect = null;
  const invalidateRects = () => { cachedCanvasRect = null; cachedHostRect = null; };
  const getCanvasRect = () => cachedCanvasRect || (cachedCanvasRect = renderer.domElement.getBoundingClientRect());
  const getHostRect = () => cachedHostRect || (cachedHostRect = host.getBoundingClientRect());

  const setDpr = (next) => {
    if (Math.abs(next - curDpr) > 0.02) {
      curDpr = next;
      renderer.setPixelRatio(next);
      renderer.setSize(canvasW, canvasH, false);
    }
  };

  const fit = () => {
    canvasW = host.clientWidth || 320;
    canvasH = host.clientHeight || 240;
    renderer.setSize(canvasW, canvasH, false);
    perspCam.aspect = canvasW / canvasH;
    perspCam.updateProjectionMatrix();
    if (projMode === "ortho") updateOrthoFrustum();
    invalidateRects();
    if (alive && !visPaused && !hasOpenDialog()) kickLoop(120);
  };
  const ro = new ResizeObserver(fit);
  ro.observe(host);
  window.addEventListener("scroll", invalidateRects, { capture: true, passive: true });

  const emitTick = () => {
    if (typeof opts.onTick === "function" && action && duration > 0) {
      opts.onTick((action.time % duration) / duration);
    }
  };

  let pendingHoverMove = false;
  let lastPointerX = 0, lastPointerY = 0;
  let scheduleHoverPick = null;

  const renderNow = (forceFull = false) => {
    inControlsUpdate = true;
    const moved = controls.update();
    inControlsUpdate = false;
    const moving = !forceFull && (interacting || partDragging || moved || performance.now() < activeUntil);
    camMoving = moving;
    if (!forceFull && moving && (heavyScene || avgRenderMs > 16) && baseDpr > 1.1) {
      setDpr(avgRenderMs > 20 ? 1 : Math.min(baseDpr, 1.25));
    } else if (curDpr !== baseDpr) {
      setDpr(baseDpr);
    }
    syncHelperBoxes();
    syncProxy();
    const t0 = performance.now();
    renderer.render(scene, camera);
    avgRenderMs = avgRenderMs * 0.8 + (performance.now() - t0) * 0.2;
    return moved;
  };

  const loop = (now) => {
    raf = 0;
    if (!alive || visPaused || hasOpenDialog()) return;
    const curNow = now || performance.now();
    const dt = Math.min(0.05, Math.max(0, (curNow - lastT) / 1000));
    lastT = curNow;
    if (mixer && playing) {
      mixer.update(dt);
      updateSceneMatrices();
      emitTick();
    }
    const moved = renderNow(false);
    if ((mixer && playing) || controls.autoRotate || moved || interacting || partDragging || curNow < activeUntil) {
      raf = requestAnimationFrame(loop);
    } else {
      camMoving = false;
      if (curDpr !== baseDpr) {
        setDpr(baseDpr);
        syncHelperBoxes();
        renderer.render(scene, camera);
      }
      if (pendingHoverMove && typeof scheduleHoverPick === "function") {
        pendingHoverMove = false;
        scheduleHoverPick();
      }
    }
  };
  const kickLoop = (ms = 60) => {
    if (ms > 0) activeUntil = Math.max(activeUntil, performance.now() + ms);
    if (alive && !visPaused && !hasOpenDialog() && !raf) {
      lastT = performance.now();
      raf = requestAnimationFrame(loop);
    }
  };
  const onStart = () => { interacting = true; camMoving = true; closeDepthMenu(); kickLoop(180); };
  const onEnd = () => { interacting = false; kickLoop(220); };
  const onCtrl = () => { if (!inControlsUpdate) kickLoop(180); };
  controls.addEventListener("start", onStart);
  controls.addEventListener("end", onEnd);
  controls.addEventListener("change", onCtrl);
  fit();
  const detachVis = _attachRenderPause(host, (p) => {
    visPaused = p;
    if (!p && alive && !hasOpenDialog() && !raf) kickLoop(120);
  });

  if (getComputedStyle(host).position === "static") host.style.position = "relative";
  const tip = document.createElement("div");
  tip.className = "v3-tip";
  tip.hidden = true;
  tip.style.cssText = "position:absolute;left:0;top:0;will-change:transform;pointer-events:none;z-index:5;padding:3px 8px;border-radius:6px;background:rgba(24,25,28,.88);color:#fff;font:12px/1.35 ui-monospace,Consolas,monospace;white-space:nowrap;box-shadow:0 3px 10px #0004";
  host.appendChild(tip);

  const viewerLayerApi = {};
  // one-line mouse/keyboard help; closing it is remembered (localStorage cf.v3.navhint=off)
  const navHint = document.createElement("div");
  navHint.className = "v3-navhint";
  navHint.style.cssText = "position:absolute;inset-block-start:8px;inset-inline-end:8px;z-index:5;display:flex;align-items:center;gap:8px;padding:4px 8px;border-radius:8px;background:rgba(24,25,28,.72);color:#fff;font:12px/1.35 system-ui,sans-serif;max-inline-size:calc(100% - 16px)";
  const navHintText = document.createElement("span");
  navHintText.textContent = isAssetView
    ? "Kéo trái: xoay 360° · Lăn: phóng to/nhỏ · Kéo phải: dịch chuyển"
    : "Kéo trái: xoay quanh vật ở giữa màn hình · Kéo phải/Shift+kéo: trượt ngang · Lăn: tiến tới con trỏ (đi xuyên được) · W A S D / mũi tên: bay theo hướng nhìn · Q/E: xuống/lên · Shift: nhanh · Nháy đúp: bay tới chỗ đó";
  const navHintClose = document.createElement("button");
  navHintClose.type = "button";
  navHintClose.textContent = "×";
  navHintClose.title = "Ẩn hướng dẫn";
  navHintClose.style.cssText = "border:0;background:transparent;color:#fff;font:14px/1 system-ui,sans-serif;cursor:pointer;padding:0 2px";
  const HUD_BTN_CSS = "border:1px solid #fff6;border-radius:6px;background:#ffffff1a;color:#fff;font:12px/1.4 system-ui,sans-serif;cursor:pointer;padding:1px 8px;white-space:nowrap";
  const navHintBox = document.createElement("span");
  navHintBox.style.cssText = "display:flex;align-items:center;gap:6px";
  navHintBox.append(navHintText, navHintClose);
  navHint.append(navHintBox);
  for (const evName of ["pointerdown", "pointerup", "click", "dblclick"]) {
    navHint.addEventListener(evName, (ev) => ev.stopPropagation());
  }
  let navHintOff = false;
  try { navHintOff = localStorage.getItem("cf.v3.navhint") === "off"; } catch (_) { /* storage blocked */ }
  navHintClose.addEventListener("click", () => {
    navHintOff = true;
    navHintBox.style.display = "none";
    try { localStorage.setItem("cf.v3.navhint", "off"); } catch (_) { /* storage blocked */ }
  });
  if (navHintOff) navHintBox.style.display = "none";
  host.appendChild(navHint);

  // --- Display layers: hide render-only context (neighbours, street, trees), MEP, structure... by name rules.
  // Rules = opts.layerGroups ([{id, label, re}]) or the defaults below; first match on the part's node name or any
  // ancestor name wins. Kept apart from per-part hide (entry.hidden); choices remembered (localStorage cf.v3.layers).
  const LAYER_DEFAULTS = [
    { id: "context", label: "Bối cảnh: nhà bên, đường, cây (chỉ phục vụ render)", re: "^(AVZ_)?CTX_" },
    { id: "dressing", label: "Đồ trang trí diễn hoạ (ArchViz)", re: "^AVZ_" },
    { id: "mep", label: "MEP: điện, nước, PCCC, điều hoà", re: "^(COND|EL|PIPE|FIT|FIRE|FIRERUN|DUCT|HVAC|LTG|LTGRUN|PLB|DB|MSB)[-_]" },
    { id: "structure", label: "Kết cấu: cột, dầm, móng", re: "^(COL|BMX|BMY|FTG)[-_]" },
    { id: "interior", label: "Nội thất, thiết bị", re: "^(INT|FX)[-_]" },
  ];
  const layerDefs = (Array.isArray(opts.layerGroups) && opts.layerGroups.length ? opts.layerGroups : LAYER_DEFAULTS)
    .map((g) => { try { return { id: String(g.id), label: String(g.label || g.id), rx: new RegExp(g.re) }; } catch (_) { return null; } })
    .filter(Boolean);
  const layerOf = (entry) => {
    for (let o = entry.node; o && o !== parsed.root; o = o.parent) {
      const nm = o.name || "";
      for (const g of layerDefs) if (g.rx.test(nm)) return g.id;
    }
    return null;
  };
  const layerParts = new Map(layerDefs.map((g) => [g.id, []]));
  for (const entry of parsed.partsMap.values()) {
    const lid = layerOf(entry);
    if (lid) layerParts.get(lid).push(entry);
  }
  let layerHidden = {};
  try { layerHidden = JSON.parse(localStorage.getItem("cf.v3.layers") || "{}") || {}; } catch (_) { layerHidden = {}; }
  const applyLayers = () => {
    for (const [lid, list] of layerParts) for (const e of list) e.layerHidden = !!layerHidden[lid];
    applyVisibility();
    applyHighlight();
    renderNow(true);
  };
  const setLayerHidden = (lid, hidden) => {
    if (!layerParts.has(lid)) return;
    layerHidden[lid] = !!hidden;
    try { localStorage.setItem("cf.v3.layers", JSON.stringify(layerHidden)); } catch (_) { /* storage blocked */ }
    applyLayers();
  };
  const usedLayers = layerDefs.filter((g) => layerParts.get(g.id).length);
  if (usedLayers.length) {
    const layerBtn = document.createElement("button");
    layerBtn.type = "button";
    layerBtn.textContent = "👁 Ẩn/hiện";
    layerBtn.title = "Ẩn/hiện nhóm vật thể (bối cảnh render, MEP, kết cấu, nội thất)";
    layerBtn.setAttribute("aria-expanded", "false");
    layerBtn.style.cssText = HUD_BTN_CSS;
    const panel = document.createElement("div");
    panel.setAttribute("role", "group");
    panel.setAttribute("aria-label", "Nhóm vật thể hiển thị");
    panel.style.cssText = "position:absolute;inset-block-start:40px;inset-inline-end:8px;z-index:6;display:none;flex-direction:column;gap:4px;padding:8px 10px;border-radius:8px;background:rgba(24,25,28,.86);color:#fff;font:12px/1.4 system-ui,sans-serif;max-inline-size:calc(100% - 16px)";
    for (const evName of ["pointerdown", "wheel", "keydown", "dblclick"]) panel.addEventListener(evName, (ev) => ev.stopPropagation());
    const boxes = [];
    for (const g of usedLayers) {
      const lab = document.createElement("label");
      lab.style.cssText = "display:flex;align-items:center;gap:6px;cursor:pointer;white-space:nowrap";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = !layerHidden[g.id];
      cb.addEventListener("change", () => setLayerHidden(g.id, !cb.checked));
      const tx = document.createElement("span");
      tx.textContent = `${g.label} (${layerParts.get(g.id).length})`;
      lab.append(cb, tx);
      panel.appendChild(lab);
      boxes.push([g.id, cb]);
    }
    const allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.textContent = "Hiện tất cả";
    allBtn.style.cssText = HUD_BTN_CSS + ";align-self:flex-start;margin-block-start:2px";
    allBtn.addEventListener("click", () => {
      for (const [lid, cb] of boxes) { cb.checked = true; layerHidden[lid] = false; }
      try { localStorage.setItem("cf.v3.layers", JSON.stringify(layerHidden)); } catch (_) { /* storage blocked */ }
      applyLayers();
    });
    const fitBtn = document.createElement("button");
    fitBtn.type = "button";
    fitBtn.textContent = "⤢ Vừa khung phần đang hiện";
    fitBtn.dataset.cfAction = "fit-visible";
    fitBtn.style.cssText = allBtn.style.cssText;
    fitBtn.addEventListener("click", () => {
      // frame the visible parts only (same view direction as the home view)
      const vb = new THREE.Box3();
      parsed.root.updateMatrixWorld(true);
      for (const e of parsed.partsMap.values()) {
        if (!e.wrap.visible) continue;
        for (const m of e.meshes) vb.expandByObject(m);
      }
      if (vb.isEmpty()) return;
      const c = vb.getCenter(new THREE.Vector3());
      const r = Math.max(vb.getSize(new THREE.Vector3()).length() * 0.5, radius * 0.01);
      const dir = camera.position.clone().sub(controls.target);
      if (dir.lengthSq() < 1e-8) dir.copy(homeDir); else dir.normalize();
      controls.target.copy(c);
      // whole bounding sphere inside the narrower field of view, small margin
      const vFov = THREE.MathUtils.degToRad(perspCam.fov);
      const hFov = 2 * Math.atan(Math.tan(vFov / 2) * Math.max(0.1, canvasW / Math.max(1, canvasH)));
      camera.position.copy(c).addScaledVector(dir, (r / Math.sin(Math.min(vFov, hFov) / 2)) * 1.05);
      if (projMode === "ortho") updateOrthoFrustum();
      controls.update();
      renderNow(true);
    });
    const btnRow = document.createElement("div");
    btnRow.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;margin-block-start:2px";
    allBtn.style.marginBlockStart = "0";
    btnRow.append(allBtn, fitBtn);
    panel.appendChild(btnRow);
    layerBtn.addEventListener("click", () => {
      const open = panel.style.display === "none";
      panel.style.display = open ? "flex" : "none";
      layerBtn.setAttribute("aria-expanded", String(open));
    });
    navHint.appendChild(layerBtn);
    host.appendChild(panel);
    viewerLayerApi.sync = () => { for (const [lid, cb] of boxes) cb.checked = !layerHidden[lid]; };
  }
  viewerLayerApi.layers = () => layerDefs.map((g) => ({ id: g.id, label: g.label, count: layerParts.get(g.id).length, hidden: !!layerHidden[g.id] }));
  viewerLayerApi.set = (lid, hidden) => { setLayerHidden(lid, hidden); viewerLayerApi.sync?.(); };
  if (Object.values(layerHidden).some(Boolean)) applyLayers();

  const selHud = document.createElement("div");
  selHud.className = "v3-sel";
  selHud.hidden = true;
  selHud.style.cssText = `position:absolute;inset-block-start:${opts.selHudTop || "8px"};inset-inline-start:8px;z-index:5;display:none;align-items:center;gap:6px;flex-wrap:wrap;padding:4px 8px;border-radius:8px;background:rgba(24,25,28,.86);color:#fff;font:12px/1.35 system-ui,sans-serif;max-inline-size:calc(100% - 16px);box-shadow:0 3px 10px #0004`;
  for (const evName of ["pointerdown", "pointerup", "click", "dblclick"]) {
    selHud.addEventListener(evName, (ev) => ev.stopPropagation());
  }
  host.appendChild(selHud);
  renderer.domElement.style.cursor = "grab";

  const focusPart = (id) => {
    const entry = parsed.partsMap.get(id);
    if (!entry) return;
    const b = getEntryWorldBox(entry);
    if (b.isEmpty()) return;
    const partCenter = b.getCenter(new THREE.Vector3());
    const partSize = b.getSize(new THREE.Vector3());
    const partRad = Math.max(partSize.x, partSize.y, partSize.z, radius * 0.01) * 0.5;
    const dir = camera.position.clone().sub(controls.target);
    if (dir.lengthSq() < 1e-8) dir.copy(homeDir);
    else dir.normalize();
    const dist = Math.max(partRad * 4.2, radius * 0.18);
    controls.target.copy(partCenter);
    camera.position.copy(partCenter).addScaledVector(dir, dist);
    controls.update();
    renderNow(true);
  };

  let selectPart;
  const _mkHudBtn = (label, ariaLabel, onClick) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    b.setAttribute("aria-label", ariaLabel);
    b.title = ariaLabel;
    b.style.cssText = "border:1px solid rgba(255,255,255,.28);background:rgba(255,255,255,.12);color:#fff;border-radius:5px;min-inline-size:24px;min-block-size:24px;padding:1px 6px;font:12px inherit;cursor:pointer";
    b.onclick = onClick;
    return b;
  };
  const updateSelHud = () => {
    if (opts.hideSelHud || !selectedId) {
      selHud.hidden = true;
      selHud.style.display = "none";
      return;
    }
    const entry = parsed.partsMap.get(selectedId);
    selHud.replaceChildren();
    const colHex = opts.partColors?.[selectedId];
    if (colHex && /^#[0-9a-fA-F]{6}$/.test(colHex)) {
      const sw = document.createElement("span");
      sw.style.cssText = "display:inline-block;inline-size:10px;block-size:10px;border-radius:2px;border:1px solid rgba(255,255,255,.45);forced-color-adjust:none";
      sw.style.backgroundColor = colHex;
      selHud.appendChild(sw);
    }
    const bId = document.createElement("b");
    bId.style.cssText = "font-family:ui-monospace,Consolas,monospace;color:#7dd3fc";
    bId.textContent = selectedId;
    selHud.appendChild(bId);
    if (entry && Array.isArray(entry.restSizeMm)) {
      const dm = document.createElement("span");
      dm.style.cssText = "opacity:.82;font-variant-numeric:tabular-nums";
      dm.textContent = entry.restSizeMm.map((v) => Math.round(v * 10) / 10).join("×") + " mm";
      selHud.appendChild(dm);
    }
    selHud.appendChild(_mkHudBtn("🎯", "Phóng tới chi tiết", () => focusPart(selectedId)));
    if (typeof opts.onEdit === "function") {
      selHud.appendChild(_mkHudBtn("✏ Sửa", "Sửa chi tiết này", () => opts.onEdit(selectedId)));
    }
    selHud.appendChild(_mkHudBtn("✕", "Bỏ chọn chi tiết", () => selectPart(null)));
    selHud.hidden = false;
    selHud.style.display = "flex";
  };

  let gizSyncHook = null;
  selectPart = (id, silent = false, meta = null) => {
    selectedId = (id && parsed.partsMap.has(id)) ? id : null;
    applyHighlight();
    if (gizSyncHook) gizSyncHook();
    updateSelHud();
    renderNow(true);
    if (!silent && typeof opts.onSelect === "function") opts.onSelect(selectedId, meta || { shiftKey: false });
    return selectedId;
  };

  const multiBoxGroup = new THREE.Group();
  multiBoxGroup.name = "__multi_sel";
  scene.add(multiBoxGroup);
  const clearMultiBoxes = () => {
    for (const c of multiBoxGroup.children.slice()) {
      multiBoxGroup.remove(c);
      if (c.geometry) c.geometry.dispose();
      if (c.material) c.material.dispose();
    }
  };
  const setMultiSelected = (ids) => {
    clearMultiBoxes();
    if (!Array.isArray(ids)) { renderNow(true); return; }
    for (const id of ids) {
      if (!id || id === selectedId) continue;
      const entry = parsed.partsMap.get(id);
      if (!entry || !entry.wrap.visible) continue;
      const box = getEntryWorldBox(entry);
      if (box.isEmpty()) continue;
      const h = new THREE.Box3Helper(box, 0x06b6d4);
      h.renderOrder = 6;
      h.raycast = () => {};
      multiBoxGroup.add(h);
    }
    renderNow(true);
  };

  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const invWorld = new THREE.Matrix4();
  const localOrigin = new THREE.Vector3();
  const localDir = new THREE.Vector3();
  const localEnd = new THREE.Vector3();
  const hitWorld = new THREE.Vector3();

  const raycastParts = (clientX, clientY) => {
    const rect = getCanvasRect();
    if (!rect.width || !rect.height) return { hits: [], rect };
    ndc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    ndc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    camera.updateMatrixWorld();
    raycaster.setFromCamera(ndc, camera);
    return { hits: castCurrentRay(), rect };
  };
  // cast an arbitrary world ray (walk mode looks for the floor under the eye with it)
  const castRay = (origin, dir) => {
    raycaster.ray.origin.copy(origin);
    raycaster.ray.direction.copy(dir).normalize();
    return castCurrentRay();
  };
  const castCurrentRay = () => {
    const hits = [];

    for (const entry of parsed.partsMap.values()) {
      if (!entry.wrap.visible) continue;
      if (!raycaster.ray.intersectsBox(getEntryWorldBox(entry))) continue;
      for (const m of entry.meshes) {
        const bvh = m.geometry && m.geometry.userData && m.geometry.userData.bvh;
        if (bvh) {
          invWorld.copy(m.matrixWorld).invert();
          localOrigin.copy(raycaster.ray.origin).applyMatrix4(invWorld);
          localEnd.copy(raycaster.ray.origin).add(raycaster.ray.direction).applyMatrix4(invWorld);
          localDir.subVectors(localEnd, localOrigin);
          const posArr = m.geometry.attributes.position.array;
          const idxArr = m.geometry.index ? m.geometry.index.array : null;
          const tHit = raycastBvh(bvh, posArr, idxArr, localOrigin.x, localOrigin.y, localOrigin.z, localDir.x, localDir.y, localDir.z);
          if (tHit < Infinity) {
            hitWorld.copy(localOrigin).addScaledVector(localDir, tHit).applyMatrix4(m.matrixWorld);
            hits.push({ object: m, distance: hitWorld.distanceTo(raycaster.ray.origin), point: hitWorld.clone() });
          }
        } else {
          m.raycast(raycaster, hits);
        }
      }
    }
    hits.sort((a, b) => a.distance - b.distance);
    return hits;
  };
  const uniqueHitIds = (hits) => {
    const ids = [];
    for (const hit of hits) {
      const pid = hit.object?.userData?.partId;
      if (pid && !ids.includes(pid)) ids.push(pid);
    }
    return ids;
  };
  let lastTipText = "";
  const labelOf = (pid) => (typeof opts.labelFor === "function" ? opts.labelFor(pid) : null) || opts.partLabels?.[pid] || pid;
  const showTip = (pid, clientX, clientY, _rect, depthInfo = "") => {
    if (!pid) { tip.hidden = true; return; }
    const base = labelOf(pid);
    const text = depthInfo ? `${base} ${depthInfo}` : base;
    if (text !== lastTipText) {
      tip.textContent = text;
      lastTipText = text;
    }
    tip.hidden = false;
    const hr = getHostRect();
    const x = Math.round(Math.min(Math.max(8, clientX - hr.left), Math.max(8, hr.width - 180)));
    const y = Math.round(Math.max(28, clientY - hr.top));
    tip.style.transform = `translate3d(${x}px,${y}px,0) translate(10px,-115%)`;
  };

  // Depth-pick popup menu for occluded objects (Right-click or Alt+Click)
  const depthMenu = document.createElement("div");
  depthMenu.className = "v3-depth-menu";
  depthMenu.setAttribute("role", "menu");
  depthMenu.hidden = true;
  depthMenu.style.cssText = "position:absolute;left:0;top:0;z-index:8;display:none;flex-direction:column;gap:2px;min-width:220px;max-width:300px;max-height:260px;overflow:auto;padding:5px;border-radius:8px;background:rgba(24,25,28,.94);color:#fff;font:12.5px/1.35 system-ui,sans-serif;box-shadow:0 8px 24px #0006;border:1px solid rgba(255,255,255,.16)";
  for (const evName of ["pointerdown", "pointerup", "click", "dblclick", "wheel", "contextmenu"]) {
    depthMenu.addEventListener(evName, (ev) => {
      if (evName === "contextmenu") ev.preventDefault();
      ev.stopPropagation();
    });
  }
  host.appendChild(depthMenu);
  let suppressCtxUntil = 0;
  let lastClickX = 0, lastClickY = 0, noClickUntil = 0;
  let hoverDepthIdx = 0, lastHoverIds = [], lastHoverSig = "", pointerInCanvas = false;
  const closeDepthMenu = () => {
    if (depthMenu.hidden) return;
    depthMenu.hidden = true;
    depthMenu.style.display = "none";
    depthMenu.replaceChildren();
    if (hoveredId !== null) {
      hoveredId = null;
      applyHighlight();
      kickLoop(0);
    }
  };
  const openDepthMenu = (ids, clientX, clientY, ev) => {
    if (!Array.isArray(ids) || !ids.length) {
      closeDepthMenu();
      return false;
    }
    const list = ids.slice(0, 12);
    depthMenu.replaceChildren();
    const hd = document.createElement("div");
    hd.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;padding:3px 6px 5px;border-bottom:1px solid rgba(255,255,255,.14);font-size:11.5px;color:#cbd5e1";
    const hTitle = document.createElement("span");
    hTitle.textContent = `Chọn theo chiều sâu (${ids.length} lớp)`;
    const hClose = document.createElement("button");
    hClose.type = "button";
    hClose.textContent = "✕";
    hClose.setAttribute("aria-label", "Đóng danh sách");
    hClose.style.cssText = "border:0;background:transparent;color:#cbd5e1;cursor:pointer;font:13px/1 system-ui,sans-serif;padding:0 2px";
    hClose.onclick = () => closeDepthMenu();
    hd.append(hTitle, hClose);
    depthMenu.appendChild(hd);

    list.forEach((pid, i) => {
      const row = document.createElement("div");
      row.setAttribute("role", "menuitem");
      row.dataset.pid = pid;
      const isSel = pid === selectedId;
      row.style.cssText = `display:flex;align-items:center;gap:6px;padding:4px 6px;border-radius:6px;cursor:pointer;background:${isSel ? "rgba(255,159,28,.22)" : "transparent"}`;
      const num = document.createElement("span");
      num.textContent = String(i + 1);
      num.style.cssText = "display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;border-radius:4px;background:rgba(255,255,255,.14);font-size:11px;font-weight:700;color:#7dd3fc";
      const pickBtn = document.createElement("button");
      pickBtn.type = "button";
      pickBtn.style.cssText = "flex:1;min-width:0;border:0;background:transparent;color:#fff;text-align:left;cursor:pointer;padding:0;font:inherit";
      const lbl = labelOf(pid);
      const tDiv = document.createElement("div");
      tDiv.textContent = lbl;
      tDiv.style.cssText = "font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis";
      pickBtn.appendChild(tDiv);
      if (lbl !== pid) {
        const sub = document.createElement("div");
        sub.textContent = pid;
        sub.style.cssText = "font:10.5px ui-monospace,Consolas,monospace;color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis";
        pickBtn.appendChild(sub);
      }
      const doPick = () => {
        closeDepthMenu();
        hoveredId = pid;
        selectPart(pid, false, { shiftKey: !!(ev && ev.shiftKey) });
        tip.hidden = true;
      };
      pickBtn.onclick = doPick;
      const hideBtn = document.createElement("button");
      hideBtn.type = "button";
      hideBtn.textContent = "🙈";
      hideBtn.title = "Tạm ẩn vật này để thấy vật phía sau";
      hideBtn.style.cssText = "border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.08);color:#fff;border-radius:5px;padding:2px 6px;cursor:pointer;font-size:12px";
      hideBtn.onclick = (e) => {
        e.stopPropagation();
        closeDepthMenu();
        if (typeof opts.onTempHide === "function") {
          opts.onTempHide(pid);
        } else {
          const ent = parsed.partsMap.get(pid);
          if (ent) { ent.hidden = true; if (selectedId === pid) selectPart(null, true); applyVisibility(); applyHighlight(); renderNow(true); }
        }
      };
      row.addEventListener("pointerenter", () => {
        row.style.background = isSel ? "rgba(255,159,28,.32)" : "rgba(56,189,248,.18)";
        hoveredId = pid;
        applyHighlight();
        kickLoop(0);
      });
      row.addEventListener("pointerleave", () => {
        row.style.background = isSel ? "rgba(255,159,28,.22)" : "transparent";
      });
      row.onclick = (e) => { if (e.target === row || e.target === num) doPick(); };
      row.append(num, pickBtn, hideBtn);
      depthMenu.appendChild(row);
    });

    depthMenu.hidden = false;
    depthMenu.style.display = "flex";
    const hr = getHostRect();
    const mw = depthMenu.offsetWidth || 240;
    const mh = depthMenu.offsetHeight || 180;
    const px = Math.round(Math.min(Math.max(8, clientX - hr.left), Math.max(8, hr.width - mw - 8)));
    const py = Math.round(Math.min(Math.max(8, clientY - hr.top), Math.max(8, hr.height - mh - 8)));
    depthMenu.style.transform = `translate3d(${px}px,${py}px,0)`;
    hoveredId = list[0];
    applyHighlight();
    kickLoop(0);
    return true;
  };

  // --- Engineering CAD tools: Section Plane, Shading, Standard Views, Ortho, Point-to-Point Measure ---
  const clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 1e9);
  let secAxis = "off", secNorm = 0.5;
  const secHelperMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false });
  const secHelperGeo = new THREE.PlaneGeometry(radius * 2.4, radius * 2.4);
  const secHelper = new THREE.Mesh(secHelperGeo, secHelperMat);
  secHelper.visible = false;
  scene.add(secHelper);

  const allSceneMats = () => {
    const out = new Set();
    for (const entry of parsed.partsMap.values()) {
      for (const m of entry.meshes) {
        if (m.userData.baseMat) out.add(m.userData.baseMat);
        if (m.material) out.add(m.material);
      }
    }
    for (const hm of hlMeshMats.values()) out.add(hm);
    return out;
  };

  let clipActive = false;
  const activeClipPlanes = [clipPlane];
  const _secNormal = new THREE.Vector3();
  const applySection = () => {
    if (secAxis === "off" || sceneBox.isEmpty()) {
      secHelper.visible = false;
      if (clipActive) {
        clipActive = false;
        for (const mat of allSceneMats()) {
          mat.clippingPlanes = null;
          mat.needsUpdate = true;
        }
      }
      kickLoop(0);
      return;
    }
    const ax = secAxis;
    const minV = sceneBox.min[ax], maxV = sceneBox.max[ax];
    const span = Math.max(1e-6, maxV - minV);
    const val = minV + span * secNorm;
    _secNormal.set(ax === "x" ? -1 : 0, ax === "y" ? -1 : 0, ax === "z" ? -1 : 0);
    clipPlane.set(_secNormal, val);
    if (!clipActive) {
      clipActive = true;
      for (const mat of allSceneMats()) {
        mat.clippingPlanes = activeClipPlanes;
        mat.clipShadows = true;
        mat.needsUpdate = true;
      }
    }
    secHelper.position.copy(center);
    secHelper.position[ax] = val;
    secHelper.rotation.set(0, 0, 0);
    if (ax === "x") secHelper.rotation.y = Math.PI / 2;
    else if (ax === "y") secHelper.rotation.x = Math.PI / 2;
    secHelper.updateMatrix();
    secHelper.updateMatrixWorld(true);
    secHelper.visible = true;
    kickLoop(60);
  };

  const setShadingMode = (mode) => {
    shadingMode = (mode === "xray" || mode === "wireframe") ? mode : "shaded";
    for (const mat of allSceneMats()) {
      if (!mat.userData.__cadOrig) {
        mat.userData.__cadOrig = {
          transparent: !!mat.transparent,
          opacity: mat.opacity !== undefined ? mat.opacity : 1,
          depthWrite: mat.depthWrite !== undefined ? mat.depthWrite : true,
          wireframe: !!mat.wireframe,
        };
      }
      const o = mat.userData.__cadOrig;
      if (shadingMode === "xray") {
        mat.transparent = true;
        mat.opacity = 0.28;
        mat.depthWrite = false;
        mat.wireframe = false;
      } else if (shadingMode === "wireframe") {
        mat.transparent = o.transparent;
        mat.opacity = o.opacity;
        mat.depthWrite = o.depthWrite;
        mat.wireframe = true;
      } else {
        mat.transparent = o.transparent;
        mat.opacity = o.opacity;
        mat.depthWrite = o.depthWrite;
        mat.wireframe = o.wireframe;
      }
      mat.needsUpdate = true;
    }
    renderNow(true);
  };

  let measureMode = false;
  const measPts = [];
  const measDotGeo = new THREE.SphereGeometry(Math.max(radius * 0.012, 0.002), 12, 12);
  const measDotMat = new THREE.MeshBasicMaterial({ color: 0xf97316, depthTest: false });
  const measLineMat = new THREE.LineBasicMaterial({ color: 0xf97316, depthTest: false });
  const measDots = [new THREE.Mesh(measDotGeo, measDotMat), new THREE.Mesh(measDotGeo, measDotMat)];
  measDots.forEach((d) => { d.visible = false; d.renderOrder = 9; scene.add(d); });
  const measLineGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
  const measLine = new THREE.Line(measLineGeo, measLineMat);
  measLine.visible = false;
  measLine.renderOrder = 9;
  scene.add(measLine);

  const measHud = document.createElement("div");
  measHud.hidden = true;
  measHud.style.cssText = "position:absolute;inset-block-end:10px;inset-inline-start:10px;z-index:6;padding:5px 10px;border-radius:8px;background:rgba(24,25,28,.9);color:#fff;font:12px/1.35 ui-monospace,Consolas,monospace;pointer-events:none;box-shadow:0 3px 10px #0005";
  host.appendChild(measHud);

  const updateMeasureVisual = () => {
    measDots.forEach((d, i) => {
      if (measPts[i]) {
        d.position.copy(measPts[i]);
        d.updateMatrix();
        d.updateMatrixWorld(true);
        d.visible = true;
      } else {
        d.visible = false;
      }
    });
    if (measPts.length === 2) {
      const a = measPts[0], b = measPts[1];
      measLine.geometry.setFromPoints([a, b]);
      measLine.visible = true;
      const dx = (b.x - a.x) * unitScale;
      const dy = ((zUp ? b.y - a.y : b.z - a.z)) * unitScale;
      const dz = ((zUp ? b.z - a.z : b.y - a.y)) * unitScale;
      const dist = Math.hypot(dx, dy, dz);
      const txt = `📏 ${dist.toFixed(2)} mm (ΔX ${dx.toFixed(1)}, ΔY ${dy.toFixed(1)}, ΔZ ${dz.toFixed(1)})`;
      measHud.textContent = txt;
      measHud.hidden = false;
      if (typeof opts.onMeasure === "function") opts.onMeasure({ dist_mm: dist, dx_mm: dx, dy_mm: dy, dz_mm: dz });
    } else {
      measLine.visible = false;
      measHud.textContent = measPts.length === 1 ? "📏 Bấm điểm thứ 2 để đo…" : "📏 Chế độ đo: bấm 2 điểm trên chi tiết";
      measHud.hidden = !measureMode;
      if (typeof opts.onMeasure === "function") opts.onMeasure(null);
    }
    renderNow(true);
  };

  let downX = 0, downY = 0, downBtn = -1, dragging = false, lastUpAt = 0;
  let hoverRaf = 0, lastHoverAt = 0;
  const moveTol = (ev) => (ev && ev.pointerType === "touch" ? 14 : 9);
  const pickAt = (clientX, clientY, ev) => {
    if (pickGate && pickGate()) return;            // the app is waiting for a tap on the floor (tap to place)
    const { hits, rect } = raycastParts(clientX, clientY);
    if (measureMode) {
      if (hits.length && hits[0].point) {
        if (measPts.length >= 2) measPts.length = 0;
        measPts.push(hits[0].point.clone());
        updateMeasureVisual();
      }
      return;
    }
    const ids = uniqueHitIds(hits);
    if (!ids.length) {
      hoverDepthIdx = 0;
      selectPart(null, false, { shiftKey: !!(ev && ev.shiftKey) });
      tip.hidden = true;
      return;
    }
    // Same-spot repeat clicks (or Tab-preselected depth) cycle cleanly through occluded parts behind the front mesh.
    const tabTarget = hoverDepthIdx > 0 && Math.hypot(clientX - lastPointerX, clientY - lastPointerY) < 12 ? lastHoverIds[hoverDepthIdx] : null;
    const sameSpot = Math.hypot(clientX - lastClickX, clientY - lastClickY) < 10;
    let pid = ids[0];
    if (tabTarget && ids.includes(tabTarget)) {
      pid = tabTarget;
    } else if (sameSpot && selectedId && ids.includes(selectedId) && ids.length > 1) {
      pid = ids[(ids.indexOf(selectedId) + 1) % ids.length];
    }
    hoverDepthIdx = 0;
    lastClickX = clientX;
    lastClickY = clientY;
    hoveredId = pid;
    selectPart(pid, false, { shiftKey: !!(ev && ev.shiftKey) });
    renderer.domElement.style.cursor = "pointer";
    const idx = ids.indexOf(pid);
    const depthInfo = ids.length > 1 ? `[${idx + 1}/${ids.length}]` : "";
    showTip(pid, clientX, clientY, rect, depthInfo);
  };

  const runHoverPick = () => {
    hoverRaf = 0;
    if (!alive || dragging || camMoving) return;
    if (!depthMenu.hidden) return;
    lastHoverAt = performance.now();
    const { hits, rect } = raycastParts(lastPointerX, lastPointerY);
    const ids = uniqueHitIds(hits);
    const sig = ids.join("|");
    if (sig !== lastHoverSig) {
      lastHoverSig = sig;
      lastHoverIds = ids;
      hoverDepthIdx = 0;
    }
    const hid = ids.length ? ids[Math.min(hoverDepthIdx, ids.length - 1)] : null;
    if (hid !== hoveredId) {
      hoveredId = hid;
      applyHighlight();
      kickLoop(0);
      if (typeof opts.onHover === "function") opts.onHover(hoveredId);
    }
    renderer.domElement.style.cursor = (moveCfg && hid && moveCfg.canMove(hid)) ? "move" : (hid ? "pointer" : "grab");
    const depthInfo = (hid && ids.length > 1) ? `[${Math.min(hoverDepthIdx, ids.length - 1) + 1}/${ids.length}] · Tab / Chuột phải` : "";
    showTip(hid, lastPointerX, lastPointerY, rect, depthInfo);
  };
  const hoverMinMs = parsed.partsMap.size > 400 ? 90 : 32;
  scheduleHoverPick = () => {
    if (hoverRaf || dragging || camMoving || !depthMenu.hidden) return;
    const due = Math.max(0, hoverMinMs - (performance.now() - lastHoverAt));
    if (due > 0) {
      hoverRaf = requestAnimationFrame(() => {
        hoverRaf = 0;
        if (!alive || dragging || camMoving || !depthMenu.hidden) return;
        if (performance.now() - lastHoverAt >= hoverMinMs - 4) runHoverPick();
        else scheduleHoverPick();
      });
    } else {
      hoverRaf = requestAnimationFrame(runHoverPick);
    }
  };

  const onDown = (ev) => {
    if (!depthMenu.hidden && !depthMenu.contains(ev.target)) closeDepthMenu();
    if (document.activeElement !== renderer.domElement) renderer.domElement.focus({ preventScroll: true });
    downX = ev.clientX; downY = ev.clientY; downBtn = ev.button;
    dragging = ev.button === 0 || ev.button === 2;
    pendingHoverMove = false;
    if (hoverRaf) { cancelAnimationFrame(hoverRaf); hoverRaf = 0; }
  };
  const onMove = (ev) => {
    pointerInCanvas = true;
    lastPointerX = ev.clientX;
    lastPointerY = ev.clientY;
    if (dragging) {
      if (Math.hypot(ev.clientX - downX, ev.clientY - downY) >= moveTol(ev)) {
        renderer.domElement.style.cursor = "grabbing";
        tip.hidden = true;
      }
      return;
    }
    if (camMoving) {
      pendingHoverMove = true;
      return;
    }
    pendingHoverMove = false;
    scheduleHoverPick();
  };
  const onLeave = () => {
    pointerInCanvas = false;
    dragging = false;
    pendingHoverMove = false;
    if (hoverRaf) { cancelAnimationFrame(hoverRaf); hoverRaf = 0; }
    tip.hidden = true;
    renderer.domElement.style.cursor = "grab";
    if (depthMenu.hidden && hoveredId !== null) {
      hoveredId = null;
      applyHighlight();
      kickLoop(0);
      if (typeof opts.onHover === "function") opts.onHover(null);
    }
  };
  const onUp = (ev) => {
    const wasBtn = downBtn;
    dragging = false;
    downBtn = -1;
    const dist = Math.hypot(ev.clientX - downX, ev.clientY - downY);
    if (wasBtn === 2 && dist < 6 && !(pickGate && pickGate()) && !measureMode) {
      const { hits } = raycastParts(ev.clientX, ev.clientY);
      const ids = uniqueHitIds(hits);
      if (ids.length && openDepthMenu(ids, ev.clientX, ev.clientY, ev)) {
        suppressCtxUntil = performance.now() + 450;
        noClickUntil = performance.now() + 400;
        return;
      }
    }
    if (wasBtn === 0 && ev.altKey && dist < moveTol(ev) && !(pickGate && pickGate()) && !measureMode) {
      const { hits } = raycastParts(ev.clientX, ev.clientY);
      const ids = uniqueHitIds(hits);
      if (ids.length && openDepthMenu(ids, ev.clientX, ev.clientY, ev)) {
        noClickUntil = performance.now() + 400;
        return;
      }
    }
    if (wasBtn !== 0 || dist >= moveTol(ev)) {
      renderer.domElement.style.cursor = hoveredId ? "pointer" : "grab";
      return;
    }
    lastUpAt = performance.now();
    pickAt(ev.clientX, ev.clientY, ev);
  };
  const onContextMenu = (ev) => {
    if (performance.now() < suppressCtxUntil || !depthMenu.hidden) ev.preventDefault();
  };
  const onDepthKey = (ev) => {
    if (!alive) return;
    if (ev.key === "Escape" && !depthMenu.hidden) {
      closeDepthMenu();
      ev.preventDefault();
      ev.stopPropagation();
      return;
    }
    if (ev.key === "Tab" && pointerInCanvas && lastHoverIds.length > 1 && !(pickGate && pickGate()) && !(ev.target && ev.target.matches && ev.target.matches("input,textarea,select,button"))) {
      ev.preventDefault();
      hoverDepthIdx = (hoverDepthIdx + (ev.shiftKey ? lastHoverIds.length - 1 : 1)) % lastHoverIds.length;
      const pid = lastHoverIds[hoverDepthIdx];
      hoveredId = pid;
      applyHighlight();
      kickLoop(0);
      showTip(pid, lastPointerX, lastPointerY, getCanvasRect(), `[${hoverDepthIdx + 1}/${lastHoverIds.length}] · Bấm chọn · Tab tiếp`);
    }
  };
  const onClick = (ev) => {
    if (performance.now() < noClickUntil) return;           // the click that ends a part drag is not a selection
    if (!depthMenu.hidden) { closeDepthMenu(); return; }
    if (performance.now() - lastUpAt <= 120) return;
    pickAt(ev.clientX, ev.clientY, ev);
  };
  // ---- one navigation for everything (no modes): orbit around what is in the middle of the screen, wheel that
  // never gets stuck (flies through), keys fly along the view, double-click flies to a point ----
  const mm = (v) => v / unitScale;                       // millimetres -> scene units
  const upVec = zUp ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0);
  perspCam.near = Math.min(perspCam.near, mm(50));       // get close to walls and furniture without clipping
  perspCam.updateProjectionMatrix();
  controls.stopListenToKeyEvents();                      // keys are ours (fly), not OrbitControls' pan
  const viewDir = () => {
    const f = controls.target.clone().sub(camera.position);
    if (f.lengthSq() < 1e-12) f.copy(homeDir).negate();
    return f.normalize();
  };
  // keep the view, move the pivot ALONG the view axis (the camera always looks at the target, so nothing jumps)
  const setPivotDepth = (dist) => {
    const dir = viewDir();                       // before touching the target (viewDir reads it)
    controls.target.copy(camera.position).addScaledVector(dir, Math.max(dist, mm(100)));
    controls.update();
  };
  // backdrop = a part about as big as the whole scene (ground plane, road): never a place to fly to or pivot on
  const _bdSize = new THREE.Vector3();
  const isBackdropHit = (h) => {
    const e = parsed.partsMap.get(h.object?.userData?.partId);
    if (!e) return false;
    if (e.__bd === undefined) e.__bd = getEntryWorldBox(e).getSize(_bdSize).length() > radius * 0.9;
    return e.__bd;
  };
  const firstRealHit = (hits) => hits.find((h) => !isBackdropHit(h)) || null;
  const centerHitDistance = () => {
    raycaster.setFromCamera(new THREE.Vector2(0, 0), camera);
    const h = firstRealHit(castCurrentRay());
    return h ? h.distance : null;
  };
  // left-drag: orbit around whatever is in the middle of the screen (a wall in a room, the whole building outside)
  // pressing the mouse stops any coasting left over from the last drag (damping inertia): a click never turns the view
  const stopInertia = () => {
    if (controls._sphericalDelta) controls._sphericalDelta.set(0, 0, 0);
    if (controls._panOffset) controls._panOffset.set(0, 0, 0);
    if (typeof controls._scale === "number") controls._scale = 1;
  };
  // click dead zone: until the pointer has travelled 4 px the press is a click, so OrbitControls does not see the
  // moves (a hand that shakes 1-3 px while clicking no longer turns or slides the view)
  let dzDown = null;
  renderer.domElement.addEventListener("pointermove", (ev) => {
    if (!dzDown || ev.pointerId !== dzDown.id) return;
    if (Math.hypot(ev.clientX - dzDown.x, ev.clientY - dzDown.y) < 4) ev.stopImmediatePropagation();
    else dzDown = null;
  }, { capture: true });
  const dzEnd = (ev) => { if (dzDown && ev.pointerId === dzDown.id) dzDown = null; };
  renderer.domElement.addEventListener("pointerup", dzEnd, { capture: true });
  renderer.domElement.addEventListener("pointercancel", dzEnd, { capture: true });
  renderer.domElement.addEventListener("pointerdown", (ev) => {
    dzDown = { id: ev.pointerId, x: ev.clientX, y: ev.clientY };
    stopInertia();
    if (ev.button !== 0 || ev.shiftKey || ev.ctrlKey || ev.metaKey) return;
    const d = centerHitDistance();
    if (d !== null) setPivotDepth(d);
  }, { capture: true });
  // wheel in: when close to the pivot, push the pivot further along the view so the dolly keeps its pace and
  // passes through (OrbitControls otherwise slows to a stop in front of the target)
  renderer.domElement.addEventListener("wheel", (ev) => {
    if (ev.deltaY >= 0) return;
    const dist = camera.position.distanceTo(controls.target);
    if (dist < Math.max(mm(3000), radius * 0.05)) setPivotDepth(dist + Math.max(mm(4000), radius * 0.08));
  }, { capture: true, passive: true });
  // keys: held = continuous flight along the view (W/S), sideways (A/D), down/up (Q/E); Shift = x4
  const held = new Set();
  let flyRaf = 0, flyLast = 0, flyBase = 0;
  // speed follows what is ahead: slow in a room (wall 3 m away), fast outside; refreshed every ~0.3 s
  let flySpeedAt = 0;
  const refreshFlySpeed = () => {
    const d = centerHitDistance();
    const room = d === null ? radius * 0.12 : d * 0.6;
    flyBase = Math.min(Math.max(mm(1200), room), Math.max(mm(1200), radius * 0.12));
    flySpeedAt = performance.now();
  };
  const FLY_KEYS = { w: 1, s: 1, a: 1, d: 1, q: 1, e: 1, ArrowUp: 1, ArrowDown: 1, ArrowLeft: 1, ArrowRight: 1, PageUp: 1, PageDown: 1 };
  const flyStep = () => {
    flyRaf = 0;
    if (!held.size || !alive) return;
    const now = performance.now();               // one clock (rAF timestamps can precede performance.now())
    const dt = Math.min(0.05, Math.max(0, (now - flyLast) / 1000));
    flyLast = now;
    if (now - flySpeedAt > 300) refreshFlySpeed();
    const speed = flyBase * (held.has("Shift") ? 4 : 1);
    const f = viewDir();
    const r = new THREE.Vector3().crossVectors(f, upVec);
    if (r.lengthSq() < 1e-12) r.set(1, 0, 0);
    r.normalize();
    const v = new THREE.Vector3();
    if (held.has("w") || held.has("ArrowUp")) v.add(f);
    if (held.has("s") || held.has("ArrowDown")) v.sub(f);
    if (held.has("d") || held.has("ArrowRight")) v.add(r);
    if (held.has("a") || held.has("ArrowLeft")) v.sub(r);
    if (held.has("e") || held.has("PageUp")) v.add(upVec);
    if (held.has("q") || held.has("PageDown")) v.sub(upVec);
    if (v.lengthSq() > 0) {
      v.normalize().multiplyScalar(speed * dt);
      camera.position.add(v);
      controls.target.add(v);
      controls.update();
      kickLoop(120);
    }
    flyRaf = requestAnimationFrame(flyStep);
  };
  const keyName = (ev) => (ev.key.length === 1 ? ev.key.toLowerCase() : ev.key);
  const onFlyKeyDown = (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const k = keyName(ev);
    if (k === "Shift") { held.add("Shift"); return; }
    if (!FLY_KEYS[k]) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (ev.shiftKey) held.add("Shift");
    held.add(k);
    if (!flyRaf) { refreshFlySpeed(); flyLast = performance.now(); flyRaf = requestAnimationFrame(flyStep); }
  };
  const onFlyKeyUp = (ev) => {
    const k = keyName(ev);
    held.delete(k);
    if (k === "Shift" || !ev.shiftKey) held.delete("Shift");
  };
  const onFlyBlur = () => held.clear();
  renderer.domElement.addEventListener("keydown", onFlyKeyDown);
  renderer.domElement.addEventListener("keyup", onFlyKeyUp);
  renderer.domElement.addEventListener("blur", onFlyBlur);
  // double-click: fly smoothly to the clicked point (stop a short way in front of it, same heading)
  let flyToRaf = 0;
  const flyTo = (point) => {
    const dir = point.clone().sub(camera.position);
    const dist = dir.length();
    if (dist < 1e-9) return;
    dir.normalize();
    // travel at most 60 % of the way, never closer than 1.5 m: the point stays in view, no leap across the site
    const stopAt = Math.min(dist * 0.6, Math.max(mm(1500), dist * 0.4));
    const p0 = camera.position.clone(), t0 = controls.target.clone();
    const p1 = point.clone().addScaledVector(dir, -stopAt), t1 = point.clone();
    const start = performance.now(), dur = 450;
    if (flyToRaf) cancelAnimationFrame(flyToRaf);
    const stepTo = () => {
      const u = Math.min(1, Math.max(0, (performance.now() - start) / dur));
      const e = u * u * (3 - 2 * u);
      camera.position.lerpVectors(p0, p1, e);
      controls.target.lerpVectors(t0, t1, e);
      controls.update();
      kickLoop(60);
      flyToRaf = u < 1 ? requestAnimationFrame(stepTo) : 0;
    };
    flyToRaf = requestAnimationFrame(stepTo);
  };
  // kept for callers of the old API: there is no separate walk mode any more
  const setWalkMode = () => false;
  const walkMode = false;

  const onWinUp = () => { dragging = false; downBtn = -1; };
  const onDblClick = (ev) => {
    const { hits } = raycastParts(ev.clientX, ev.clientY);
    if (!hits.length) return;
    const real = firstRealHit(hits);
    if (real) flyTo(real.point);                    // only ground/road under the cursor: select, do not fly
    const pid = (real || hits[0]).object?.userData?.partId;
    if (pid) selectPart(pid);
    ev.preventDefault();
    ev.stopPropagation();
  };
  // ---- direct manipulation (drag a part on the floor; ghosts for pending additions; 60fps reusable preview & snap guides)
  let moveCfg = null, pickGate = null;
  const applyEntryTransform = (entry) => {
    const rr = entry.userRot || 0;
    if (zUp) { entry.wrap.rotation.set(0, 0, rr); }
    else { entry.wrap.rotation.set(0, rr, 0); }
    let px = 0, py = 0, pz = 0;
    if (rr !== 0 && entry.localCenter) {
      const c = Math.cos(rr), s = Math.sin(rr);
      const lx = entry.localCenter.x, ly = entry.localCenter.y, lz = entry.localCenter.z;
      if (zUp) { px = lx - (lx * c - ly * s); py = ly - (lx * s + ly * c); }
      else { px = lx - (lx * c + lz * s); pz = lz - (-lx * s + lz * c); }
    }
    entry.wrap.position.copy(entry.localExplodeDir).multiplyScalar(explodeAmt * 0.9);
    entry.wrap.position.x += px;
    entry.wrap.position.y += py;
    entry.wrap.position.z += pz;
    if (entry.userOff) entry.wrap.position.add(entry.userOff);
  };
  const ghostGroup = new THREE.Group();
  ghostGroup.name = "__ghosts";
  scene.add(ghostGroup);
  const ghostMat = new THREE.MeshStandardMaterial({ color: 0xf59e0b, transparent: true, opacity: 0.85, depthWrite: true });
  const ghostEdge = new THREE.LineBasicMaterial({ color: 0xb45309 });
  const ghostOk = new THREE.MeshStandardMaterial({ color: 0x22c55e, transparent: true, opacity: 0.6, depthWrite: false });
  const ghostBad = new THREE.MeshStandardMaterial({ color: 0xef4444, transparent: true, opacity: 0.6, depthWrite: false });
  const ghostOkEdge = new THREE.LineBasicMaterial({ color: 0x15803d });
  const ghostBadEdge = new THREE.LineBasicMaterial({ color: 0xb91c1c });

  // Offline glTF .glb prototype cache for instant box -> real 3D mesh upgrade during drag/drop & draft ghosts
  const glbProtoCache = new Map();
  const glbProtoReady = new Map();
  const replacedBimParts = new Map();
  const disposeGlbProto = (proto) => {
    if (!proto || !proto.wrap) return;
    proto.wrap.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m && m.dispose && m.dispose());
    });
    if (proto.textures) {
      proto.textures.forEach((t) => t && t.dispose && t.dispose());
      proto.textures.clear();
    }
  };
  const loadGlbProto = (url) => {
    if (!url || typeof fetch !== "function") return Promise.resolve(null);
    if (glbProtoCache.has(url)) return glbProtoCache.get(url);
    const p = fetch(url, { credentials: "same-origin" })
      .then((r) => (r.ok ? r.arrayBuffer() : null))
      .then((ab) => {
        if (!ab || !alive) return null;
        const parsedGlb = parseGlb(ab, { skipEdges: true, skipBvh: true, isAsset: true, onTextureLoad: () => { if (alive) kickLoop(40); } });
        const box = new THREE.Box3().setFromObject(parsedGlb.root);
        if (box.isEmpty()) return null;
        const size = box.getSize(new THREE.Vector3());
        const ctr = box.getCenter(new THREE.Vector3());
        const wrap = new THREE.Group();
        parsedGlb.root.position.set(-ctr.x, -ctr.y, -ctr.z);
        wrap.add(parsedGlb.root);
        wrap.updateMatrixWorld(true);
        const proto = { wrap, size, textures: parsedGlb.textures };
        glbProtoReady.set(url, proto);
        return proto;
      })
      .catch(() => null);
    glbProtoCache.set(url, p);
    return p;
  };
  const buildGlbVisual = (proto, wMm, dMm, hMm, k, opts = {}) => {
    const grp = proto.wrap.clone(true);
    const sx = Math.max(proto.size.x, 1e-4);
    const sy = Math.max(proto.size.y, 1e-4);
    const sz = Math.max(proto.size.z, 1e-4);
    grp.scale.set((wMm * k) / sx, (hMm * k) / sy, (dMm * k) / sz);
    const mats = [];
    const meshes = [];
    grp.traverse((o) => {
      if (!o.isMesh) return;
      const baseMat = Array.isArray(o.material) ? o.material[0] : o.material;
      const mat = baseMat && baseMat.clone ? baseMat.clone() : new THREE.MeshStandardMaterial({ color: 0xb8bfc7, roughness: 0.6 });
      if (opts.transparent) {
        mat.transparent = true;
        mat.opacity = Math.min(baseMat && baseMat.opacity !== undefined ? baseMat.opacity : 1, opts.opacity !== undefined ? opts.opacity : 0.62);
        mat.depthWrite = opts.depthWrite !== undefined ? opts.depthWrite : false;
      } else {
        mat.transparent = !!(baseMat && baseMat.transparent);
        mat.opacity = mat.transparent ? (baseMat.opacity ?? 1) : 1.0;
        mat.depthWrite = opts.depthWrite !== undefined ? opts.depthWrite : !mat.transparent;
      }
      o.material = mat;
      o.userData.ownMat = true;
      o.userData.sharedGeo = true;
      o.userData.baseColor = mat.color ? mat.color.clone() : new THREE.Color(0xb8bfc7);
      if (opts.noRaycast) o.raycast = () => {};
      if (opts.renderOrder) o.renderOrder = opts.renderOrder;
      mats.push({ mat, eMat: null, baseColor: o.userData.baseColor });
      meshes.push(o);
    });
    return { grp, mats, meshes };
  };

  // Reusable 60fps placement/drag preview hologram + floor footprint + front arrow + snap guide lines
  const previewRoot = new THREE.Group();
  previewRoot.name = "__preview";
  previewRoot.visible = false;
  const previewBody = new THREE.Group();
  const previewMeshGroup = new THREE.Group();
  previewBody.add(previewMeshGroup);
  previewRoot.add(previewBody);
  scene.add(previewRoot);
  const snapGuideGroup = new THREE.Group();
  snapGuideGroup.name = "__snap_guides";
  snapGuideGroup.visible = false;
  scene.add(snapGuideGroup);
  let previewSig = "", previewFootprint = null, previewDropLine = null, previewParts = [], previewSpecH = 0;
  let previewGlbUrl = "", previewGlbApplied = false, previewLastSpec = null;
  const PREVIEW_TINTS = {
    ok: { tint: 0x16a34a, edge: 0x15803d, op: 0.56, em: 0.28 },
    snapped: { tint: 0x16a34a, edge: 0x15803d, op: 0.56, em: 0.28 },
    warn: { tint: 0xf59e0b, edge: 0xb45309, op: 0.56, em: 0.30 },
    bad: { tint: 0xef4444, edge: 0xb91c1c, op: 0.56, em: 0.35 },
    saving: { tint: 0xea580c, edge: 0xc2410c, op: 0.72, em: 0.26 },
    placing: { tint: 0x0284c7, edge: 0x0369a1, op: 0.52, em: 0.22 },
  };
  const clearPreviewMeshes = () => {
    while (previewMeshGroup.children.length) {
      const ch = previewMeshGroup.children[0];
      previewMeshGroup.remove(ch);
      ch.traverse((o) => { if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose(); if (o.material) o.material.dispose(); });
    }
    previewParts = [];
    previewGlbApplied = false;
  };
  const clearPreviewGeo = () => {
    clearPreviewMeshes();
    while (previewBody.children.length) {
      const ch = previewBody.children[0];
      if (ch === previewMeshGroup) break;
      previewBody.remove(ch);
      ch.traverse((o) => { if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose(); if (o.material) o.material.dispose(); });
    }
    for (const ch of previewBody.children.slice()) {
      if (ch === previewMeshGroup) continue;
      previewBody.remove(ch);
      ch.traverse((o) => { if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose(); if (o.material) o.material.dispose(); });
    }
    previewFootprint = null; previewDropLine = null; previewSig = ""; previewGlbUrl = ""; previewLastSpec = null;
  };
  const tintPreviewParts = (spec) => {
    const style = PREVIEW_TINTS[(spec && spec.state)] || PREVIEW_TINTS.placing;
    const tintCol = new THREE.Color(style.tint);
    for (const pr of previewParts) {
      pr.mat.color.copy(pr.baseColor).lerp(tintCol, spec && spec.state === "saving" ? 0.35 : 0.45);
      pr.mat.emissive.setHex(style.tint);
      pr.mat.emissiveIntensity = style.em;
      pr.mat.opacity = spec && spec.ghostOnly ? 0.0 : style.op;
      if (pr.eMat) pr.eMat.color.setHex(style.edge);
    }
    if (previewFootprint) {
      const u = previewFootprint.userData;
      u.fLineMat.color.setHex(style.edge);
      u.fQuadMat.color.setHex(style.tint);
      u.arrMat.color.setHex(style.edge);
    }
    if (previewDropLine) previewDropLine.userData.dMat.color.setHex(style.edge);
  };
  const snapGuidePool = [];
  let snapGuidesSig = "";
  const clearSnapGuides = () => {
    for (const line of snapGuidePool) line.visible = false;
    snapGuidesSig = "";
    snapGuideGroup.visible = false;
  };
  const disposeSnapGuidePool = () => {
    for (const line of snapGuidePool) {
      snapGuideGroup.remove(line);
      if (line.geometry) line.geometry.dispose();
      if (line.material) line.material.dispose();
    }
    snapGuidePool.length = 0;
    snapGuidesSig = "";
  };
  const applyPreview = (spec) => {
    if (!spec) {
      previewLastSpec = null;
      previewRoot.visible = false;
      clearSnapGuides();
      kickLoop(0);
      return;
    }
    previewLastSpec = spec;
    const k = 1 / unitScale;
    const w = Math.max(Number(spec.w) || 400, 10), d = Math.max(Number(spec.d) || 400, 10), h = Math.max(Number(spec.h) || 400, 10);
    const parts = Array.isArray(spec.parts) && spec.parts.length ? spec.parts : [[0, 0, 0, 1, 1, 1, "#94a3b8"]];
    const glbUrl = String(spec.glb_url || "");
    const sig = JSON.stringify([Math.round(w), Math.round(d), Math.round(h), parts, glbUrl]);
    if (sig !== previewSig) {
      clearPreviewGeo();
      previewSig = sig;
      previewSpecH = h;
      previewGlbUrl = glbUrl;
      const readyProto = glbUrl ? glbProtoReady.get(glbUrl) : null;
      if (readyProto) {
        const vis = buildGlbVisual(readyProto, w, d, h, k, { transparent: true, opacity: 0.62, depthWrite: false, noRaycast: true, renderOrder: 3 });
        previewMeshGroup.add(vis.grp);
        previewParts = vis.mats;
        previewGlbApplied = true;
      } else {
        for (const p of parts) {
          const [x0, y0, z0, x1, y1, z1] = p.map(Number);
          const geo = new THREE.BoxGeometry(Math.max(x1 - x0, 0.01) * w * k, Math.max(z1 - z0, 0.01) * h * k, Math.max(y1 - y0, 0.01) * d * k);
          const baseHex = String(p[6] || "#94a3b8");
          const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(baseHex), roughness: 0.55, metalness: 0.05, transparent: true, opacity: 0.54, depthWrite: false });
          const mesh = new THREE.Mesh(geo, mat);
          mesh.position.set(((x0 + x1) / 2 - 0.5) * w * k, ((z0 + z1) / 2 - 0.5) * h * k, -((y0 + y1) / 2 - 0.5) * d * k);
          mesh.renderOrder = 3;
          mesh.raycast = () => {};
          const eMat = new THREE.LineBasicMaterial({ color: 0x0369a1, transparent: true, opacity: 0.9, depthWrite: false });
          const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo), eMat);
          edges.position.copy(mesh.position);
          edges.renderOrder = 4;
          edges.raycast = () => {};
          previewMeshGroup.add(mesh); previewMeshGroup.add(edges);
          previewParts.push({ mat, eMat, baseColor: new THREE.Color(baseHex) });
        }
        if (glbUrl) {
          loadGlbProto(glbUrl).then((proto) => {
            if (!proto || !alive || previewSig !== sig || previewGlbUrl !== glbUrl) return;
            clearPreviewMeshes();
            const vis = buildGlbVisual(proto, w, d, h, k, { transparent: true, opacity: 0.62, depthWrite: false, noRaycast: true, renderOrder: 3 });
            previewMeshGroup.add(vis.grp);
            previewParts = vis.mats;
            previewGlbApplied = true;
            tintPreviewParts(previewLastSpec);
            previewRoot.updateMatrixWorld(true);
            kickLoop(40);
          });
        }
      }
      // Floor footprint outline + front-direction chevron (front is -z in previewBody local space)
      previewFootprint = new THREE.Group();
      const hw = (w * k) * 0.5, hd = (d * k) * 0.5;
      const rectPts = [
        new THREE.Vector3(-hw, 0, -hd), new THREE.Vector3(hw, 0, -hd),
        new THREE.Vector3(hw, 0, hd), new THREE.Vector3(-hw, 0, hd),
      ];
      const fLineMat = new THREE.LineBasicMaterial({ color: 0x0369a1, transparent: true, opacity: 0.95, depthTest: false });
      const fLine = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(rectPts), fLineMat);
      fLine.renderOrder = 5; fLine.raycast = () => {};
      const fQuadMat = new THREE.MeshBasicMaterial({ color: 0x0284c7, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false });
      const fQuad = new THREE.Mesh(new THREE.PlaneGeometry(w * k, d * k), fQuadMat);
      fQuad.rotation.x = -Math.PI / 2; fQuad.renderOrder = 3; fQuad.raycast = () => {};
      const arrSpan = Math.min(hw * 0.6, Math.max(80 * k, hd * 0.35));
      const arrTip = -hd - Math.max(120 * k, hd * 0.25);
      const arrPts = [
        new THREE.Vector3(-arrSpan * 0.7, 0, -hd),
        new THREE.Vector3(0, 0, arrTip),
        new THREE.Vector3(arrSpan * 0.7, 0, -hd),
      ];
      const arrMat = new THREE.LineBasicMaterial({ color: 0x0369a1, transparent: true, opacity: 0.98, depthTest: false });
      const arrLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(arrPts), arrMat);
      arrLine.renderOrder = 6; arrLine.raycast = () => {};
      previewFootprint.add(fLine, fQuad, arrLine);
      previewFootprint.userData = { fLineMat, fQuadMat, arrMat };
      previewBody.add(previewFootprint);

      const dMat = new THREE.LineBasicMaterial({ color: 0x0369a1, transparent: true, opacity: 0.65, depthWrite: false });
      previewDropLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, -1, 0)]), dMat);
      previewDropLine.visible = false; previewDropLine.renderOrder = 4; previewDropLine.raycast = () => {};
      previewDropLine.userData = { dMat };
      previewBody.add(previewDropLine);
    }

    const zVal = Number(spec.z) || 0;
    const floorZ = spec.floorZ !== undefined ? Number(spec.floorZ) : zVal;
    const dropGap = Math.max(0, zVal - floorZ);
    if (zUp) {
      previewRoot.position.set(spec.x * k, spec.y * k, (zVal + previewSpecH / 2) * k);
      previewBody.rotation.set(Math.PI / 2, 0, (spec.rot || 0) * Math.PI / 180);
    } else {
      previewRoot.position.set(spec.x * k, (zVal + previewSpecH / 2) * k, -spec.y * k);
      previewBody.rotation.set(0, (spec.rot || 0) * Math.PI / 180, 0);
    }
    if (previewFootprint) {
      previewFootprint.position.y = -(previewSpecH / 2 + dropGap - 4) * k;
    }
    if (previewDropLine) {
      if (dropGap > 40) {
        previewDropLine.position.y = -(previewSpecH / 2) * k;
        previewDropLine.scale.y = dropGap * k;
        previewDropLine.visible = true;
      } else {
        previewDropLine.visible = false;
      }
    }
    tintPreviewParts(spec);
    previewRoot.visible = true;
    previewRoot.updateMatrixWorld(true);
    kickLoop(40);
  };
  const applySnapGuides = (guides) => {
    if (!Array.isArray(guides) || !guides.length) {
      if (snapGuideGroup.visible || snapGuidesSig) { clearSnapGuides(); kickLoop(0); }
      return;
    }
    const sig = guides.map((g) => `${Math.round(g.x1)},${Math.round(g.y1)},${Math.round(g.x2)},${Math.round(g.y2)},${Math.round(g.z || 0)},${g.color || ""}`).join(";");
    if (sig === snapGuidesSig && snapGuideGroup.visible) return;
    snapGuidesSig = sig;
    const k = 1 / unitScale;
    while (snapGuidePool.length < guides.length) {
      const geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
      const mat = new THREE.LineBasicMaterial({ color: 0x10b981, transparent: true, opacity: 0.92, depthTest: false });
      const line = new THREE.Line(geom, mat);
      line.renderOrder = 7;
      line.frustumCulled = false;
      line.raycast = () => {};
      line.visible = false;
      snapGuideGroup.add(line);
      snapGuidePool.push(line);
    }
    for (let i = 0; i < guides.length; i++) {
      const g = guides[i];
      const line = snapGuidePool[i];
      const posAttr = line.geometry.getAttribute("position");
      const arr = posAttr.array;
      const zMm = (Number(g.z) || 0) + 18;
      if (zUp) {
        arr[0] = g.x1 * k; arr[1] = g.y1 * k; arr[2] = zMm * k;
        arr[3] = g.x2 * k; arr[4] = g.y2 * k; arr[5] = zMm * k;
      } else {
        arr[0] = g.x1 * k; arr[1] = zMm * k; arr[2] = -g.y1 * k;
        arr[3] = g.x2 * k; arr[4] = zMm * k; arr[5] = -g.y2 * k;
      }
      posAttr.needsUpdate = true;
      line.material.color.set(g.color || "#10b981");
      line.visible = true;
    }
    for (let i = guides.length; i < snapGuidePool.length; i++) snapGuidePool[i].visible = false;
    snapGuideGroup.visible = true;
    snapGuideGroup.updateMatrixWorld(true);
    kickLoop(40);
  };

  const dragPlane = new THREE.Plane();
  const dragPt = new THREE.Vector3(), dragStart = new THREE.Vector3();
  const groundAt = (clientX, clientY, out) => {
    const rect = getCanvasRect();
    ndc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    ndc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    camera.updateMatrixWorld();
    raycaster.setFromCamera(ndc, camera);
    return raycaster.ray.intersectPlane(dragPlane, out);
  };
  const onMoveDown = (ev) => {
    if (!moveCfg || ev.button !== 0 || measureMode || dragState || gizBusy() || (pickGate && pickGate())) return;
    const { hits } = raycastParts(ev.clientX, ev.clientY);
    const ids = uniqueHitIds(hits);
    // the selected part can be dragged even when glass or a wall is in front of it; otherwise the part under the pointer
    const pid = (selectedId && ids.includes(selectedId) && moveCfg.canMove(selectedId)) ? selectedId : ids[0];
    if (!pid || !moveCfg.canMove(pid)) return;
    const entry = parsed.partsMap.get(pid);
    if (!entry) return;
    const wb = getEntryWorldBox(entry);
    dragPlane.setFromNormalAndCoplanarPoint(upVec, zUp ? new THREE.Vector3(0, 0, wb.min.z) : new THREE.Vector3(0, wb.min.y, 0));
    if (!groundAt(ev.clientX, ev.clientY, dragStart)) return;
    const rawPeers = (typeof moveCfg.getGroupIds === "function") ? (moveCfg.getGroupIds(pid) || []) : [];
    const peers = [];
    for (const oid of rawPeers) {
      if (!oid || oid === pid || !moveCfg.canMove(oid)) continue;
      const oe = parsed.partsMap.get(oid);
      if (oe) peers.push({ id: oid, entry: oe, base: (oe.userOff || new THREE.Vector3()).clone() });
    }
    dragState = { id: pid, entry, base: (entry.userOff || new THREE.Vector3()).clone(), rot0: entry.userRot || 0, peers, moved: false, dx: 0, dy: 0, dz: 0, drot: 0, manualDrot: 0, rawDx: 0, rawDy: 0, x0: ev.clientX, y0: ev.clientY, lastClientX: ev.clientX, lastClientY: ev.clientY, lastAlt: !!ev.altKey, pointerId: ev.pointerId };
    try { renderer.domElement.setPointerCapture(ev.pointerId); } catch (_) { /* synthetic pointer */ }
    ev.stopImmediatePropagation();               // the orbit controls must not start a camera drag
  };
  let dragRaf = 0;
  const applyFloorDrag = (d, clientX, clientY, altKey) => {
    const k = 1 / unitScale;
    if (typeof moveCfg.resolveMove === "function") {
      const r = moveCfg.resolveMove(d.id, d.rawDx, d.rawDy, 0, { alt: !!altKey, rotDelta: d.manualDrot || 0 });
      d.dx = r.dx; d.dy = r.dy; d.dz = r.dz || 0; d.drot = r.drot || 0;
    } else {
      const snap = Number(moveCfg && moveCfg.snap_mm) || 1;
      d.dx = Math.round(d.rawDx / snap) * snap;
      d.dy = Math.round(d.rawDy / snap) * snap;
      d.dz = 0;
      d.drot = d.manualDrot || 0;
    }
    if (!d.entry.userOff) d.entry.userOff = new THREE.Vector3();
    d.entry.userOff.copy(d.base);
    if (zUp) { d.entry.userOff.x += d.dx * k; d.entry.userOff.y += d.dy * k; d.entry.userOff.z += d.dz * k; }
    else { d.entry.userOff.x += d.dx * k; d.entry.userOff.z -= d.dy * k; d.entry.userOff.y += d.dz * k; }
    d.entry.userRot = d.rot0 + (d.drot * Math.PI / 180);
    applyEntryTransform(d.entry);
    updateEntryMatrices(d.entry);
    for (const p of d.peers || []) {
      if (!p.entry.userOff) p.entry.userOff = new THREE.Vector3();
      p.entry.userOff.copy(p.base);
      if (zUp) { p.entry.userOff.x += d.dx * k; p.entry.userOff.y += d.dy * k; p.entry.userOff.z += d.dz * k; }
      else { p.entry.userOff.x += d.dx * k; p.entry.userOff.z -= d.dy * k; p.entry.userOff.y += d.dz * k; }
      applyEntryTransform(p.entry);
      updateEntryMatrices(p.entry);
    }
    renderer.domElement.style.cursor = "grabbing";
    showTip(d.id, clientX, clientY, getCanvasRect(), (d.dx || d.dy) ? `· dời ${Math.abs(Math.round(d.dx) / 10)} cm ${d.dx >= 0 ? "đông" : "tây"}, ${Math.abs(Math.round(d.dy) / 10)} cm ${d.dy >= 0 ? "bắc" : "nam"}` : "");
    tip.hidden = false;
    kickLoop(80);
    if (typeof moveCfg.onLive === "function") moveCfg.onLive(d.id, d.dx, d.dy, { alt: !!altKey, x: clientX, y: clientY });
  };
  const flushFloorDrag = () => {
    dragRaf = 0;
    const d = dragState;
    if (!d || d.pendingX === undefined) return;
    if (!groundAt(d.pendingX, d.pendingY, dragPt)) return;
    d.rawDx = (dragPt.x - dragStart.x) * unitScale;
    d.rawDy = (zUp ? dragPt.y - dragStart.y : -(dragPt.z - dragStart.z)) * unitScale;
    d.lastClientX = d.pendingX; d.lastClientY = d.pendingY; d.lastAlt = d.pendingAlt;
    if (!d.moved) {
      d.moved = true;
      partDragging = true;
      helperBoxesDirty = true;
      if (gizmo) gizmo.getHelper().visible = false;
      if (selectedId !== d.id) {
        selectedId = d.id;
        applyHighlight();
        d.needSelectNotify = true;
      }
    }
    applyFloorDrag(d, d.pendingX, d.pendingY, d.pendingAlt);
  };
  const onMoveMove = (ev) => {
    if (!dragState) return;
    const d = dragState;
    const tol = (ev && ev.pointerType === "touch") ? 10 : 4;
    if (!d.moved && Math.hypot(ev.clientX - d.x0, ev.clientY - d.y0) < tol) return;
    d.pendingX = ev.clientX;
    d.pendingY = ev.clientY;
    d.pendingAlt = !!ev.altKey;
    if (!dragRaf) dragRaf = requestAnimationFrame(flushFloorDrag);
    ev.stopImmediatePropagation();
  };
  const onMoveUp = (ev) => {
    const d = dragState;
    if (!d) return;
    if (dragRaf) { cancelAnimationFrame(dragRaf); flushFloorDrag(); }
    dragState = null;
    partDragging = false;
    if (gizmo) gizmo.getHelper().visible = true;
    try { renderer.domElement.releasePointerCapture(d.pointerId); } catch (_) { /* not captured */ }
    if (!d.moved) return;                         // a plain click: the normal selection runs
    dragging = false; downBtn = -1;
    renderer.domElement.style.cursor = "grab";
    tip.hidden = true;
    noClickUntil = performance.now() + 400;
    if (typeof moveCfg.onLive === "function") moveCfg.onLive(d.id, 0, 0, { end: true });
    if (d.dx || d.dy || d.dz || d.drot) {
      syncMovedPart(d.id, d.entry);
      for (const p of d.peers || []) syncMovedPart(p.id, p.entry);
      if (typeof moveCfg.onMove === "function") moveCfg.onMove(d.id, d.dx, d.dy, { alt: true, exact: true, dz: d.dz, drot: d.drot });
    } else {
      d.entry.userOff.copy(d.base);
      d.entry.userRot = d.rot0;
      applyEntryTransform(d.entry);
      updateEntryMatrices(d.entry);
      syncMovedPart(d.id, d.entry);
      for (const p of d.peers || []) {
        p.entry.userOff.copy(p.base);
        applyEntryTransform(p.entry);
        updateEntryMatrices(p.entry);
        syncMovedPart(p.id, p.entry);
      }
    }
    if (d.needSelectNotify) {
      updateSelHud();
      if (typeof opts.onSelect === "function") opts.onSelect(selectedId, { shiftKey: false });
    }
    gizSync();
    kickLoop(80);
    ev.stopImmediatePropagation();
  };
  const onDragKey = (ev) => {
    if (!dragState) return;
    const d = dragState;
    if (ev.key === "Escape") {
      if (dragRaf) { cancelAnimationFrame(dragRaf); dragRaf = 0; }
      dragState = null;
      partDragging = false;
      if (gizmo) gizmo.getHelper().visible = true;
      try { renderer.domElement.releasePointerCapture(d.pointerId); } catch (_) {}
      d.entry.userOff.copy(d.base);
      d.entry.userRot = d.rot0;
      applyEntryTransform(d.entry);
      updateEntryMatrices(d.entry);
      syncMovedPart(d.id, d.entry);
      for (const p of d.peers || []) {
        p.entry.userOff.copy(p.base);
        applyEntryTransform(p.entry);
        updateEntryMatrices(p.entry);
        syncMovedPart(p.id, p.entry);
      }
      tip.hidden = true;
      renderer.domElement.style.cursor = "grab";
      if (moveCfg && typeof moveCfg.onLive === "function") moveCfg.onLive(d.id, 0, 0, { end: true });
      gizSync();
      kickLoop(40);
      ev.stopPropagation();
      return;
    }
    if ((ev.key === "r" || ev.key === "R") && d.moved && !ev.ctrlKey && !ev.metaKey) {
      d.manualDrot = (d.manualDrot || 0) + (ev.shiftKey ? 15 : 90);
      applyFloorDrag(d, d.lastClientX, d.lastClientY, d.lastAlt);
      ev.preventDefault();
      ev.stopPropagation();
    }
  };
  // ---- handles for the selected part: arrows (move on the floor) / ring (turn) = three.js TransformControls (MIT), smooth continuous move
  let gizmo = null, gizPivot = null, gizMode = "translate";
  gizSyncHook = () => gizSync();
  const gizBusy = () => !!(gizmo && (gizmo.axis || gizmo.dragging));
  const gizEnsure = () => {
    if (gizmo) return gizmo;
    gizPivot = new THREE.Object3D();
    scene.add(gizPivot);
    gizmo = new TransformControls(camera, renderer.domElement);
    gizmo.setSize(0.85);
    scene.add(gizmo.getHelper());
    gizmo.addEventListener("dragging-changed", (e) => { controls.enabled = !e.value; if (e.value) gizBegin(); else gizEnd(); });
    gizmo.addEventListener("objectChange", gizChange);
    gizmo.addEventListener("change", () => kickLoop(80));
    return gizmo;
  };
  const gizSync = () => {
    const entry = moveCfg && selectedId && gizMode !== "off" && moveCfg.canMove(selectedId) ? parsed.partsMap.get(selectedId) : null;
    if (!entry) { if (gizmo) { gizmo.detach(); kickLoop(40); } return; }
    if (gizmo && gizmo.dragging) return;
    const g = gizEnsure();
    const wb = getEntryWorldBox(entry), c = wb.getCenter(new THREE.Vector3());
    gizPivot.position.set(c.x, zUp ? c.y : wb.min.y, zUp ? wb.min.z : c.z);
    gizPivot.rotation.set(0, 0, 0);
    gizPivot.updateMatrixWorld(true);
    g.setMode(gizMode);
    g.setSpace("world");
    g.showX = g.showY = g.showZ = gizMode === "translate";            // move: floor axes + the vertical one (height above the floor)
    if (gizMode !== "translate") { g.showY = !zUp; g.showZ = zUp; }   // turn: only the vertical ring
    g.translationSnap = null;
    g.rotationSnap = Math.PI / 36;
    g.attach(gizPivot);
    kickLoop(40);
  };
  const gizBegin = () => {
    const id = selectedId, entry = id && parsed.partsMap.get(id);
    if (!entry) return;
    if (!entry.userOff) entry.userOff = new THREE.Vector3();
    gizState = { id, entry, p0: gizPivot.position.clone(), base: entry.userOff.clone(), rot0: entry.userRot || 0, dx: 0, dy: 0, dz: 0, rot: 0, moved: false };
    partDragging = true;
    helperBoxesDirty = true;
    kickLoop(40);
  };
  const gizChange = () => {
    const d = gizState;
    if (!d) return;
    const k = 1 / unitScale;
    if (gizMode === "translate") {
      const dxm = (gizPivot.position.x - d.p0.x) * unitScale;
      const dym = zUp ? (gizPivot.position.y - d.p0.y) * unitScale : -(gizPivot.position.z - d.p0.z) * unitScale;
      const dzm = (zUp ? gizPivot.position.z - d.p0.z : gizPivot.position.y - d.p0.y) * unitScale;
      d.dx = Math.round(dxm); d.dy = Math.round(dym); d.dz = Math.round(dzm);
      d.entry.userOff.copy(d.base);
      if (zUp) d.entry.userOff.x += d.dx * k, d.entry.userOff.y += d.dy * k, d.entry.userOff.z += d.dz * k; else d.entry.userOff.x += d.dx * k, d.entry.userOff.z -= d.dy * k, d.entry.userOff.y += d.dz * k;
    } else {
      const r = zUp ? gizPivot.rotation.z : gizPivot.rotation.y;
      d.rot = Math.round(r * 180 / Math.PI / 5) * 5;
      d.entry.userRot = d.rot * Math.PI / 180 + d.rot0;
    }
    applyEntryTransform(d.entry);
    d.moved = true;
    updateEntryMatrices(d.entry);
    kickLoop(80);
    if (gizMode === "translate" && typeof moveCfg.onLive === "function") moveCfg.onLive(d.id, d.dx, d.dy, { alt: true, gizmo: true, dz: d.dz });
  };
  const gizEnd = () => {
    const d = gizState;
    gizState = null;
    partDragging = false;
    if (!d) return;
    tip.hidden = true;
    noClickUntil = performance.now() + 400;
    if (gizMode === "translate") {
      if (typeof moveCfg.onLive === "function") moveCfg.onLive(d.id, 0, 0, { end: true });
      if (d.moved && (d.dx || d.dy || d.dz)) {
        syncMovedPart(d.id, d.entry);
        if (typeof moveCfg.onMove === "function") moveCfg.onMove(d.id, d.dx, d.dy, { alt: true, exact: true, gizmo: true, dz: d.dz });
      } else {
        d.entry.userOff.copy(d.base);
        applyEntryTransform(d.entry);
        updateEntryMatrices(d.entry);
        syncMovedPart(d.id, d.entry);
      }
    } else if (d.moved && d.rot) {
      d.entry.userRotated = Math.abs(d.entry.userRot || 0) > 1e-6;
      syncMovedPart(d.id, d.entry);
      if (typeof moveCfg.onRotate === "function") moveCfg.onRotate(d.id, d.rot);
    } else {
      d.entry.userRot = d.rot0;
      applyEntryTransform(d.entry);
      updateEntryMatrices(d.entry);
      syncMovedPart(d.id, d.entry);
    }
    setTimeout(gizSync, 0);
    kickLoop(80);
  };
  renderer.domElement.addEventListener("pointerdown", onDown, { capture: true });
  renderer.domElement.addEventListener("pointerdown", onMoveDown, { capture: true });
  renderer.domElement.addEventListener("pointermove", onMoveMove, { capture: true });
  renderer.domElement.addEventListener("pointerup", onMoveUp, { capture: true });
  renderer.domElement.addEventListener("pointermove", onMove, { passive: true });
  renderer.domElement.addEventListener("pointerleave", onLeave);
  renderer.domElement.addEventListener("pointerup", onUp, { capture: true });
  renderer.domElement.addEventListener("click", onClick);
  renderer.domElement.addEventListener("contextmenu", onContextMenu);
  renderer.domElement.addEventListener("dblclick", onDblClick, { capture: true });
  window.addEventListener("pointerup", onWinUp);
  window.addEventListener("keydown", onDragKey);
  window.addEventListener("keydown", onDepthKey, { capture: true });
  renderNow(true);

  let thumbCanvas = null, thumbCtx = null;
  const makeSnapshot = (maxWidth = 0) => {
    renderNow(true);
    const src = renderer.domElement;
    if (maxWidth > 0 && src.width > maxWidth && typeof document !== "undefined") {
      const s = maxWidth / src.width;
      const w = Math.max(1, Math.round(src.width * s));
      const h = Math.max(1, Math.round(src.height * s));
      if (!thumbCanvas) {
        thumbCanvas = document.createElement("canvas");
        thumbCtx = thumbCanvas.getContext("2d");
      }
      if (thumbCanvas.width !== w) thumbCanvas.width = w;
      if (thumbCanvas.height !== h) thumbCanvas.height = h;
      if (thumbCtx) {
        thumbCtx.clearRect(0, 0, w, h);
        thumbCtx.drawImage(src, 0, 0, w, h);
        try { return thumbCanvas.toDataURL("image/jpeg", 0.82); } catch (_e) {}
      }
    }
    try { return src.toDataURL("image/png"); } catch (_e) { return ""; }
  };

  return {
    size: cfg.sizeOverride || [size.x * unitScale, (zUp ? size.y : size.z) * unitScale, (zUp ? size.z : size.y) * unitScale],
    isZUp: !!zUp,
    get batched() { return !!(proxy && proxy.group.visible); },
    get drawCalls() { return renderer.info.render.calls; },
    parts: parsed.partCount,
    partIds: [...parsed.partsMap.keys()],
    hasAnimation,
    duration,
    get playing() { return playing; },
    get selected() { return selectedId; },
    get isolated() { return isolatedId; },
    get explode() { return explodeAmt; },
    getPartBoxMm(id) {
      const e = parsed.partsMap.get(id);
      return e ? e.restSizeMm : null;
    },
    selectPart,
    setMultiSelected,
    focusPart,
    raycastIdsAt(clientX, clientY) {
      return uniqueHitIds(raycastParts(clientX, clientY).hits);
    },
    openDepthMenuAt(clientX, clientY) {
      const ids = uniqueHitIds(raycastParts(clientX, clientY).hits);
      return openDepthMenu(ids, clientX, clientY, null);
    },
    closeDepthMenu,
    isDepthMenuOpen() { return !depthMenu.hidden; },
    getCameraState() {
      return { pos: camera.position.toArray(), target: controls.target.toArray() };
    },
    setCameraState(st) {
      if (!st || !Array.isArray(st.pos) || !Array.isArray(st.target)) return;
      camera.position.fromArray(st.pos);
      controls.target.fromArray(st.target);
      controls.update();
      renderNow(true);
    },
    layers() { return viewerLayerApi.layers ? viewerLayerApi.layers() : []; },
    setLayerHidden(id, hidden) { viewerLayerApi.set?.(id, hidden); },
    // ---- direct manipulation: drag a part along the floor, ghosts for items the app has not built yet
    partScreenPos(id) {                         // where a part's centre is on the page (client px), or null when it is off screen
      const entry = parsed.partsMap.get(id);
      if (!entry) return null;
      const c = getEntryWorldBox(entry).getCenter(new THREE.Vector3()).project(camera);
      if (c.z > 1 || Math.abs(c.x) > 1 || Math.abs(c.y) > 1) return null;
      const r = getCanvasRect();
      return { x: r.left + (c.x + 1) / 2 * r.width, y: r.top + (1 - c.y) / 2 * r.height };
    },
    pickPoint(clientX, clientY) {               // first surface under the pointer, in mm with plan axes (x east, y north, z up), or null
      const { hits } = raycastParts(clientX, clientY);
      const h = hits.find((x) => x.point);
      if (!h) return null;
      const p = h.point, k = unitScale;
      return zUp ? { x: p.x * k, y: p.y * k, z: p.z * k } : { x: p.x * k, y: -p.z * k, z: p.y * k };
    },
    floorPoint(clientX, clientY, zmm) {         // where the pointer's ray meets the horizontal plane at height zmm (mm), plan axes
      const rect = getCanvasRect();
      if (!rect.width || !rect.height) return null;
      ndc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      ndc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      camera.updateMatrixWorld();
      raycaster.setFromCamera(ndc, camera);
      const pl = new THREE.Plane(upVec, -(zmm / unitScale));
      const out = new THREE.Vector3();
      if (!raycaster.ray.intersectPlane(pl, out)) return null;
      if (out.distanceTo(center) > Math.max(radius * 12, mm(250000))) return null;   // reject grazing rays to infinity
      return zUp ? { x: out.x * unitScale, y: out.y * unitScale } : { x: out.x * unitScale, y: -out.z * unitScale };
    },
    setPreview(spec) { applyPreview(spec); },
    setSnapGuides(guides) { applySnapGuides(guides); },
    setPickGate(fn) { pickGate = typeof fn === "function" ? fn : null; },
    setMoveMode(cfg) { moveCfg = cfg && typeof cfg.canMove === "function" ? cfg : null; gizSync(); },
    setGizmo(mode) { gizMode = mode === "rotate" || mode === "off" ? mode : "translate"; gizSync(); return gizMode; },     // handles on the selected part: "translate" | "rotate" | "off"
    getGizmo() { return gizMode; },
    gizmoInfo() { return { mode: gizMode, attached: !!(gizmo && gizmo.object), axis: gizmo ? gizmo.axis : null, dragging: !!(gizmo && gizmo.dragging) }; },
    isBusy() { return !!(dragState || gizBusy()); },
    ghostIds() { return ghostGroup.children.map((c) => c.userData && c.userData.ghostId).filter(Boolean); },
    ghostNodeUuid(id) { const n = ghostGroup.children.find((c) => c.userData && c.userData.ghostId === id); return n ? n.uuid : null; },
    ghostMeshInfo(id) {
      const ent = id ? parsed.partsMap.get(id) : null;
      if (!ent) return { exists: false, ghost: false, meshCount: 0, sharedGeoCount: 0, texturedCount: 0 };
      const ms = ent.meshes || [];
      return {
        exists: true,
        ghost: !!ent.ghost,
        meshCount: ms.length,
        sharedGeoCount: ms.filter((m) => m.userData && m.userData.sharedGeo).length,
        texturedCount: ms.filter((m) => m.material && m.material.map).length,
      };
    },
    setPartOffsets(map) {                       // {id: {dx, dy}} in mm, plan axes (x east, y north) from the part's built position
      const k = 1 / unitScale;
      const heldId = dragState ? dragState.id : (gizState && gizBusy() ? gizState.id : null);
      let anyChanged = false;
      for (const [id, entry] of parsed.partsMap) {
        if (entry.ghost || (heldId && id === heldId)) continue;
        const o = (map && map[id]) || null;
        if (!entry.userOff) entry.userOff = new THREE.Vector3();
        const dx = o ? o.dx * k : 0, dy = o ? o.dy * k : 0, dz = o ? (o.dz || 0) * k : 0;
        const tx = dx, ty = zUp ? dy : dz, tz = zUp ? dz : -dy;
        const rr = ((o && o.drot) || 0) * Math.PI / 180;
        const rotChanged = Math.abs((entry.userRot || 0) - rr) > 1e-6;
        const offChanged = Math.abs(entry.userOff.x - tx) > 1e-6 || Math.abs(entry.userOff.y - ty) > 1e-6 || Math.abs(entry.userOff.z - tz) > 1e-6;
        if (!offChanged && !rotChanged) {
          syncMovedPart(id, entry);
          continue;
        }
        anyChanged = true;
        entry.userOff.set(tx, ty, tz);
        entry.userRot = rr;
        entry.userRotated = Math.abs(rr) > 1e-6;
        applyEntryTransform(entry);
        updateEntryMatrices(entry);
        syncMovedPart(id, entry);
      }
      if (!anyChanged) return;
      kickLoop(0);
      gizSync();
    },
    setGhosts(list) {                           // [{id, x, y, z, w, d, h, rot}] mm: x,y = centre on the plan, z = floor level
      // Incremental diff: keep unchanged ghosts in place (no flicker or async GLB teardown) and upgrade cached GLBs synchronously
      const heldId = dragState ? dragState.id : (typeof gizState !== "undefined" && gizState && gizBusy() ? gizState.id : null);
      const nextIds = new Set((list || []).map((g) => g && g.id).filter(Boolean));
      const existingById = new Map();
      const disposeGhostNode = (node) => {
        ghostGroup.remove(node);
        const gid = node.userData && node.userData.ghostId;
        if (gid) {
          const ent = parsed.partsMap.get(gid);
          if (ent && ent.ghost) {
            parsed.partsMap.delete(gid);
            const orig = replacedBimParts.get(gid);
            if (orig) {
              replacedBimParts.delete(gid);
              orig.node.visible = true;
              parsed.partsMap.set(gid, orig);
              applyVisibility();
              applyHighlight();
            }
          }
        }
        node.traverse((o) => { if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose(); if (o.userData && o.userData.ownMat && o.material) o.material.dispose(); });
      };
      for (const g of ghostGroup.children.slice()) {
        const gid = g.userData && g.userData.ghostId;
        if (heldId && gid === heldId) { existingById.set(gid, g); continue; }
        if (!gid || !nextIds.has(gid)) { disposeGhostNode(g); continue; }
        existingById.set(gid, g);
      }
      const k = 1 / unitScale;
      for (const g of list || []) {
        if (!g) continue;
        if (heldId && g.id === heldId && !g.state) continue;
        const tint = g.state === "ok" ? 0x22c55e : g.state === "bad" ? 0xef4444 : 0;
        const parts = Array.isArray(g.parts) && g.parts.length ? g.parts : [[0, 0, 0, 1, 1, 1, "#f59e0b"]];
        const glbUrl = g.glb_url ? String(g.glb_url) : "";
        const gColor = g.color ? String(g.color).toUpperCase() : "";
        const sig = JSON.stringify([Math.round(g.w), Math.round(g.d), Math.round(g.h), parts, glbUrl, String(g.state || ""), gColor]);
        const prevNode = g.id ? existingById.get(g.id) : null;
        if (prevNode && prevNode.userData && prevNode.userData.ghostSig === sig && (!g.id || g.id === "preview" || g.state || parsed.partsMap.has(g.id))) {
          const prevBody = prevNode.userData.body;
          if (zUp) { prevNode.position.set(g.x * k, g.y * k, (g.z + g.h / 2) * k); if (prevBody) prevBody.rotation.set(Math.PI / 2, 0, (g.rot || 0) * Math.PI / 180); }
          else { prevNode.position.set(g.x * k, (g.z + g.h / 2) * k, -g.y * k); if (prevBody) prevBody.rotation.set(0, (g.rot || 0) * Math.PI / 180, 0); }
          const ent = g.id ? parsed.partsMap.get(g.id) : null;
          if (ent && ent.ghost) {
            if (!ent.userOff) ent.userOff = new THREE.Vector3();
            ent.userOff.set(0, 0, 0);
            ent.userRot = 0;
            ent.userRotated = false;
            applyEntryTransform(ent);
            prevNode.updateMatrixWorld(true);
            ent.restSizeMm = [g.w, g.d, g.h];
            ent.worldBox = ent.localBox.clone().applyMatrix4(ent.wrap.matrixWorld);
            ent.worldBoxVer = worldVersion;
            ent.worldBox.getCenter(ent.restCenterWorld);
          } else {
            prevNode.updateMatrixWorld(true);
          }
          continue;
        }
        if (prevNode) disposeGhostNode(prevNode);
        const node = new THREE.Group();           // at the item's centre, never turned
        const wrap = new THREE.Group();           // the part's offset while it is dragged
        const body = new THREE.Group();           // the item's own turn
        node.name = "ghost:" + g.id;
        node.userData.ghostId = g.id;
        node.userData.ghostSig = sig;
        node.userData.body = body;
        node.position.set(g.x * k, (g.z + g.h / 2) * k, -g.y * k);
        body.rotation.y = (g.rot || 0) * Math.PI / 180;
        if (zUp) { node.position.set(g.x * k, g.y * k, (g.z + g.h / 2) * k); body.rotation.set(Math.PI / 2, 0, (g.rot || 0) * Math.PI / 180); }
        let meshes = [], edgesL = [];
        const readyProto = glbUrl ? glbProtoReady.get(glbUrl) : null;
        if (readyProto && g.id && g.id !== "preview" && !g.state) {
          const vis = buildGlbVisual(readyProto, g.w, g.d, g.h, k, { transparent: !!tint, opacity: tint ? 0.78 : 1.0, depthWrite: !tint });
          body.add(vis.grp);
          meshes = vis.meshes;
          if (gColor) {
            for (const m of meshes) { if (m.material && m.material.color) m.material.color.set(gColor); }
          }
        } else {
          for (const p of parts) {                  // a small model made of coloured boxes in the item's real proportions
            const [x0, y0, z0, x1, y1, z1] = p.map(Number);
            const geo = new THREE.BoxGeometry(Math.max(x1 - x0, 0.01) * g.w * k, Math.max(z1 - z0, 0.01) * g.h * k, Math.max(y1 - y0, 0.01) * g.d * k);
            const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(gColor || String(p[6] || "#b8bfc7")), roughness: 0.7, metalness: 0.05, transparent: !!tint || g.id === "preview", opacity: g.id === "preview" ? 0.5 : tint ? 0.78 : 1 });
            if (tint) { mat.emissive = new THREE.Color(tint); mat.emissiveIntensity = 0.35; }
            const mesh = new THREE.Mesh(geo, mat);
            mesh.position.set(((x0 + x1) / 2 - 0.5) * g.w * k, ((z0 + z1) / 2 - 0.5) * g.h * k, -((y0 + y1) / 2 - 0.5) * g.d * k);
            mesh.userData.ownMat = true;
            const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo), tint ? (g.state === "ok" ? ghostOkEdge : ghostBadEdge) : ghostEdge);
            edges.position.copy(mesh.position); edges.raycast = () => {};
            body.add(mesh); body.add(edges); meshes.push(mesh); edgesL.push(edges);
          }
        }
        wrap.add(body); node.add(wrap);
        ghostGroup.add(node);
        node.updateMatrixWorld(true);
        if (g.id && g.id !== "preview" && !g.state && (!parsed.partsMap.has(g.id) || (g.replaceBim && !parsed.partsMap.get(g.id).ghost))) {
          if (g.replaceBim && parsed.partsMap.has(g.id) && !parsed.partsMap.get(g.id).ghost) {
            const orig = parsed.partsMap.get(g.id);
            orig.node.visible = false;
            replacedBimParts.set(g.id, orig);
          }
          const entry = { id: g.id, node, wrap, meshes, edges: edgesL, hidden: false, ghost: true, localExplodeDir: new THREE.Vector3(),
                          restCenterWorld: new THREE.Vector3(), restSizeMm: [g.w, g.d, g.h] };
          const inv = new THREE.Matrix4().copy(wrap.matrixWorld).invert();
          entry.localBox = new THREE.Box3();
          for (const m of meshes) {
            m.name = g.id; m.userData.partId = g.id; m.userData.baseMat = m.material;
            m.userData.origEm = m.material.emissive ? m.material.emissive.clone() : new THREE.Color(0);
            m.userData.origEmI = m.material.emissiveIntensity || 0;
            m.geometry.computeBoundingBox();
            entry.localBox.union(m.geometry.boundingBox.clone().applyMatrix4(new THREE.Matrix4().multiplyMatrices(inv, m.matrixWorld)));
          }
          entry.localCenter = entry.localBox.isEmpty() ? new THREE.Vector3() : entry.localBox.getCenter(new THREE.Vector3());
          entry.worldBox = entry.localBox.clone().applyMatrix4(wrap.matrixWorld);
          entry.worldBoxVer = worldVersion;
          entry.worldBox.getCenter(entry.restCenterWorld);
          parsed.partsMap.set(g.id, entry);
          if (glbUrl && !readyProto) {
            const gUrl = glbUrl, gItem = g;
            loadGlbProto(gUrl).then((proto) => {
              if (!proto || !alive || node.parent !== ghostGroup) return;
              while (body.children.length) {
                const ch = body.children[0];
                body.remove(ch);
                ch.traverse((o) => { if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose(); if (o.userData && o.userData.ownMat && o.material) o.material.dispose(); });
              }
              const vis = buildGlbVisual(proto, gItem.w, gItem.d, gItem.h, k, { transparent: !!tint, opacity: tint ? 0.78 : 1.0, depthWrite: !tint });
              for (const m of vis.meshes) {
                m.name = gItem.id; m.userData.partId = gItem.id;
                if (gItem.color && m.material && m.material.color) m.material.color.set(String(gItem.color));
                m.userData.baseMat = m.material;
                m.userData.origEm = m.material.emissive ? m.material.emissive.clone() : new THREE.Color(0);
                m.userData.origEmI = m.material.emissiveIntensity || 0;
              }
              body.add(vis.grp);
              entry.meshes = vis.meshes;
              entry.edges = [];
              if (entry.userColor) {
                for (const m of entry.meshes) {
                  const cm = m.userData.baseMat.clone();
                  cm.color.set(entry.userColor);
                  m.userData.colorMat = cm;
                  m.userData.colorHex = entry.userColor;
                  m.material = cm;
                }
              }
              applyVisibility();
              applyHighlight();
              worldVersion++; helperBoxesDirty = true;
              kickLoop(40);
            });
          }
        } else { for (const m of meshes) m.raycast = () => {}; }
      }
      worldVersion++; visVersion++; helperBoxesDirty = true;
      if (selectedId && !parsed.partsMap.has(selectedId)) selectedId = null;
      if (gizSyncHook) gizSyncHook();
      kickLoop(0);
    },
    setPartColors(map) {                        // {id: "#RRGGBB"} per-part finish color override ("" clears)
      let changed = false;
      const m = map && typeof map === "object" ? map : {};
      for (const [id, entry] of parsed.partsMap) {
        const raw = Object.prototype.hasOwnProperty.call(m, id) ? String(m[id] || "").trim().toUpperCase() : "";
        const hex = /^#[0-9A-F]{6}$/.test(raw) ? raw : "";
        if ((entry.userColor || "") === hex) continue;
        entry.userColor = hex;
        changed = true;
        for (const mesh of entry.meshes) {
          if (hex) {
            if (!mesh.userData.colorMat) mesh.userData.colorMat = mesh.userData.baseMat.clone();
            mesh.userData.colorMat.color.set(hex);
            mesh.userData.colorHex = hex;
            mesh.material = mesh.userData.colorMat;
          } else {
            if (mesh.userData.colorMat) { mesh.userData.colorMat.dispose(); mesh.userData.colorMat = null; }
            mesh.userData.colorHex = "";
            mesh.material = mesh.userData.baseMat;
          }
        }
      }
      if (!changed) return;
      for (const [id, entry] of parsed.partsMap) syncMovedPart(id, entry);
      applyHighlight();
      kickLoop(0);
    },
    setPartHidden(id, hidden) {
      const entry = parsed.partsMap.get(id);
      if (!entry) return;
      entry.hidden = !!hidden;
      if (isolatedId === id && entry.hidden) isolatedId = null;
      applyVisibility();
      applyHighlight();
      renderNow(true);
    },
    setPartsHiddenBatch(predicateOrMap) {
      let changed = false;
      const isFn = typeof predicateOrMap === "function";
      for (const [id, entry] of parsed.partsMap) {
        const next = isFn
          ? !!predicateOrMap(id)
          : (predicateOrMap && Object.prototype.hasOwnProperty.call(predicateOrMap, id) ? !!predicateOrMap[id] : entry.hidden);
        if (entry.hidden !== next) {
          entry.hidden = next;
          changed = true;
          if (isolatedId === id && next) isolatedId = null;
        }
      }
      if (!changed) return;
      applyVisibility();
      applyHighlight();
      kickLoop(0);
    },
    isPartHidden(id) {
      return !!parsed.partsMap.get(id)?.hidden;
    },
    setIsolated(id) {
      isolatedId = (id && parsed.partsMap.has(id)) ? id : null;
      if (isolatedId) parsed.partsMap.get(isolatedId).hidden = false;
      applyVisibility();
      applyHighlight();
      renderNow(true);
    },
    showAllParts() {
      isolatedId = null;
      for (const entry of parsed.partsMap.values()) entry.hidden = false;
      applyVisibility();
      applyHighlight();
      renderNow(true);
    },
    setExplode(norm) {
      explodeAmt = Math.max(0, Math.min(1, Number(norm) || 0));
      for (const entry of parsed.partsMap.values()) {
        applyEntryTransform(entry);
      }
      updateSceneMatrices();
      kickLoop(0);
    },
    setPlaying(b) {
      if (!hasAnimation) return;
      playing = !!b;
      lastT = performance.now();
      renderNow(false);
      if (playing) kickLoop(60);
    },
    seek(norm) {
      if (!mixer || !duration) return;
      const clamped = Math.max(0, Math.min(1, Number(norm) || 0));
      mixer.setTime(clamped * duration);
      updateSceneMatrices();
      emitTick();
      renderNow(true);
    },
    resetView() {
      resetView();
      renderNow(true);
    },
    setStandardView(viewName) {
      const dirs = zUp ? {
        iso: homeDir,
        front: new THREE.Vector3(0, -1, 0),
        back: new THREE.Vector3(0, 1, 0),
        right: new THREE.Vector3(1, 0, 0),
        left: new THREE.Vector3(-1, 0, 0),
        top: new THREE.Vector3(0, -0.001, 1).normalize(),
        bottom: new THREE.Vector3(0, -0.001, -1).normalize(),
      } : {
        iso: homeDir,
        front: new THREE.Vector3(0, 0, 1),
        back: new THREE.Vector3(0, 0, -1),
        right: new THREE.Vector3(1, 0, 0),
        left: new THREE.Vector3(-1, 0, 0),
        top: new THREE.Vector3(0, 1, 0.001).normalize(),
        bottom: new THREE.Vector3(0, -1, 0.001).normalize(),
      };
      const d = dirs[String(viewName || "iso").toLowerCase()] || homeDir;
      camera.position.copy(center).addScaledVector(d, radius * 2.35);
      controls.target.copy(center);
      if (projMode === "ortho") updateOrthoFrustum();
      controls.update();
      renderNow(true);
    },
    setProjection(mode) {
      const next = (mode === "ortho") ? "ortho" : "persp";
      if (next === projMode) return projMode;
      const oldPos = camera.position.clone();
      const oldTgt = controls.target.clone();
      projMode = next;
      camera = (projMode === "ortho") ? orthoCam : perspCam;
      camera.position.copy(oldPos);
      controls.object = camera;
      controls.target.copy(oldTgt);
      if (projMode === "ortho") updateOrthoFrustum();
      else { perspCam.aspect = canvasW / Math.max(1, canvasH); perspCam.updateProjectionMatrix(); }
      if (gizmo) gizmo.camera = camera;
      controls.update();
      renderNow(true);
      return projMode;
    },
    get projection() { return projMode; },
    setWalkMode(on) { return setWalkMode(on); },
    get walkMode() { return walkMode; },
    setSection(axis, norm = 0.5) {
      const a = String(axis || "off").toLowerCase();
      secAxis = (a === "x" || a === "y" || a === "z") ? a : "off";
      secNorm = Math.max(0, Math.min(1, Number(norm)));
      applySection();
    },
    get section() { return { axis: secAxis, norm: secNorm }; },
    setShadingMode(mode) { setShadingMode(mode); },
    get shadingMode() { return shadingMode; },
    setExposure(val) {
      const next = Math.max(0.4, Math.min(2.5, Number(val) || 1.3));
      renderer.toneMappingExposure = next;
      renderNow(true);
      return next;
    },
    setAutoRotate(on) {
      controls.autoRotate = !!on;
      controls.autoRotateSpeed = 2.2;
      if (controls.autoRotate) kickLoop(120);
      else renderNow(true);
      return controls.autoRotate;
    },
    setMeasureMode(on) {
      measureMode = !!on;
      if (!measureMode) measPts.length = 0;
      updateMeasureVisual();
    },
    clearMeasure() { measPts.length = 0; updateMeasureVisual(); },
    get measureMode() { return measureMode; },
    snapshotDataUrl: makeSnapshot,
    dispose() {
      alive = false;
      if (raf) cancelAnimationFrame(raf);
      if (hoverRaf) cancelAnimationFrame(hoverRaf);
      if (dragRaf) cancelAnimationFrame(dragRaf);
      detachVis();
      ro.disconnect();
      window.removeEventListener("scroll", invalidateRects, { capture: true });
      controls.removeEventListener("start", onStart);
      controls.removeEventListener("end", onEnd);
      controls.removeEventListener("change", onCtrl);
      renderer.domElement.removeEventListener("pointerdown", onDown, { capture: true });
      renderer.domElement.removeEventListener("pointerdown", onMoveDown, { capture: true });
      renderer.domElement.removeEventListener("pointermove", onMoveMove, { capture: true });
      renderer.domElement.removeEventListener("pointerup", onMoveUp, { capture: true });
      renderer.domElement.removeEventListener("pointermove", onMove, { passive: true });
      renderer.domElement.removeEventListener("pointerleave", onLeave);
      renderer.domElement.removeEventListener("pointerup", onUp, { capture: true });
      renderer.domElement.removeEventListener("click", onClick);
      renderer.domElement.removeEventListener("contextmenu", onContextMenu);
      renderer.domElement.removeEventListener("dblclick", onDblClick, { capture: true });
      window.removeEventListener("pointerup", onWinUp);
      window.removeEventListener("keydown", onDragKey);
      window.removeEventListener("keydown", onDepthKey, { capture: true });
      if (gizmo) {
        gizmo.detach();
        scene.remove(gizmo.getHelper());
        gizmo.dispose();
        gizmo = null;
      }
      clearPreviewGeo();
      clearSnapGuides();
      disposeSnapGuidePool();
      clearMultiBoxes();
      scene.remove(multiBoxGroup);
      for (const pr of glbProtoCache.values()) {
        if (pr && typeof pr.then === "function") pr.then(disposeGlbProto).catch(() => {});
      }
      glbProtoCache.clear();
      glbProtoReady.clear();
      scene.remove(previewRoot);
      scene.remove(snapGuideGroup);
      for (const g of ghostGroup.children.slice()) {
        ghostGroup.remove(g);
        g.traverse((o) => { if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose(); if (o.userData && o.userData.ownMat) o.material.dispose(); });
      }
      scene.remove(ghostGroup);
      ghostMat.dispose(); ghostEdge.dispose(); ghostOk.dispose(); ghostBad.dispose(); ghostOkEdge.dispose(); ghostBadEdge.dispose();
      controls.stopListenToKeyEvents();
      renderer.domElement.removeEventListener("keydown", onFlyKeyDown);
      renderer.domElement.removeEventListener("keyup", onFlyKeyUp);
      renderer.domElement.removeEventListener("blur", onFlyBlur);
      if (flyRaf) cancelAnimationFrame(flyRaf);
      if (flyToRaf) cancelAnimationFrame(flyToRaf);
      tip.remove();
      depthMenu.remove();
      navHint.remove();
      selHud.remove();
      measHud.remove();
      secHelperGeo.dispose();
      secHelperMat.dispose();
      measDotGeo.dispose();
      measDotMat.dispose();
      measLineGeo.dispose();
      measLineMat.dispose();
      controls.dispose();
      if (envRT) envRT.dispose();
      selHelper.geometry.dispose();
      selHelper.material.dispose();
      hovHelper.geometry.dispose();
      hovHelper.material.dispose();
      selEdgeMat.dispose();
      hovEdgeMat.dispose();
      for (const hm of hlMeshMats.values()) hm.dispose();
      hlMeshMats.clear();
      renderer.dispose();
      parsed.root.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.userData && o.userData.colorMat) o.userData.colorMat.dispose(); });
      grid.geometry.dispose();
      grid.material.dispose();
      parsed.materials.forEach((m) => m.dispose());
      if (parsed.extraMaterials) parsed.extraMaterials.forEach((m) => m && m.dispose && m.dispose());
      if (parsed.textures) parsed.textures.forEach((t) => t && t.dispose && t.dispose());
      parsed.edgeMat.dispose();
      parsed.defaultMat.dispose();
      renderer.domElement.remove();
    },
  };
}
