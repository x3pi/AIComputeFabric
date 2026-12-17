import { buildRequestHash } from '../services/platformServices.js';
import {
  computeBlueprintFinalCamera,
  sanitizeExteriorTreesInBlueprint,
} from '../studio/blueprint3dMeshFactory.js';

const cfPlanCache = new Map();

function mm(meters) {
  return Math.round((Number(meters) || 0) * 1000);
}

const ORDERED_MOD_PARTS = [
  { id: 'walls', labelVi: 'Tường chính', toolId: 'material', layer: 'A-WALL' },
  { id: 'facade', labelVi: 'Mặt tiền & lam ốp', toolId: 'texture', layer: 'A-ARCH' },
  { id: 'roof', labelVi: 'Hệ mái', toolId: 'material', layer: 'A-ROOF' },
  { id: 'mainDoor', labelVi: 'Cửa chính', toolId: 'material', layer: 'A-OPEN' },
  { id: 'windows', labelVi: 'Cửa sổ & khung kính', toolId: 'material', layer: 'A-OPEN' },
  { id: 'balcony', labelVi: 'Ban công & sàn hiên', toolId: 'texture', layer: 'A-ARCH' },
  { id: 'railing', labelVi: 'Lan can', toolId: 'material', layer: 'A-ARCH' },
  { id: 'gateFence', labelVi: 'Cổng & hàng rào', toolId: 'material', layer: 'A-ARCH' },
  { id: 'garden', labelVi: 'Sân vườn & lát nền', toolId: 'texture', layer: 'A-SITE' },
];

export function collectModifiedMaterialParts(state, bundle) {
  const modFlags = state?.studio?.modifiedParts || {};
  const studioParts = state?.studio?.partMaterials || {};
  const beParts = bundle?.exteriorConfig?.part_materials || {};
  const tplParts = state?.selectedDesignTemplate?.customEdits?.partMaterials || {};
  const out = [];

  ORDERED_MOD_PARTS.forEach((meta) => {
    const isStudioMod = Boolean(modFlags[meta.id]);
    const beEntry = beParts[meta.id];
    const tplEntry = tplParts[meta.id];
    const hasBe = Boolean(beEntry && typeof beEntry === 'object' && (beEntry.colorHex || beEntry.materialId));
    const hasTpl = Boolean(tplEntry && typeof tplEntry === 'object' && (tplEntry.colorHex || tplEntry.materialId));
    if (!isStudioMod && !hasBe && !hasTpl) return;

    const stEntry = studioParts[meta.id] || {};
    const merged = isStudioMod
      ? { ...(tplEntry || {}), ...(beEntry || {}), ...stEntry }
      : { ...stEntry, ...(tplEntry || {}), ...(beEntry || {}) };

    out.push({
      partId: meta.id,
      labelVi: meta.labelVi,
      toolId: meta.toolId,
      layer: meta.layer,
      materialId: merged.materialId || null,
      colorHex: merged.colorHex ? String(merged.colorHex).trim().toUpperCase() : null,
      roughness: merged.roughness !== undefined ? Number(merged.roughness) : undefined,
      metalness: merged.metalness !== undefined ? Number(merged.metalness) : undefined,
      textureScale: merged.textureScale !== undefined ? Number(merged.textureScale) : undefined,
    });
  });
  return out;
}

/**
 * Compiles authentic CadFabric `design_spec.json` geometry + real BOQ/ArchViz metadata
 * into executable CadWorkspaceController commands for Stages 02–10.
 */
export function buildCadFabricCommandPlan(stageId, state) {
  const bundle = state.cadfabric?.bundle;
  if (!bundle || !bundle.cadModel) return null;

  const cm = bundle.cadModel;
  const projectId = bundle.project?.id || 'cadfabric';
  const rev = bundle.project?.rev || 'rev1';
  const bp = cm.blueprint3d || null;
  const modifiedParts = collectModifiedMaterialParts(state, bundle);
  const modSig = modifiedParts.map((m) => `${m.partId}:${m.materialId || ''}:${m.colorHex || ''}`).join(',');
  const hash = buildRequestHash({
    kind: 'cadfabric',
    projectId,
    rev,
    stageId,
    generatedAt: bundle.generatedAt || bundle.project?.updatedAt || '',
    glbUrl: bundle.assets?.glbUrl || '',
    houseTypeId: state.requirements?.houseTypeId || '',
    w: cm.site?.widthM,
    l: cm.site?.depthM,
    storeys: (cm.storeys || []).length,
    walls: (cm.walls || []).length,
    openings: (cm.openings || []).length,
    columns: (cm.columns || []).length,
    mepRuns: (cm.mepRuns || []).length,
    boqM: bundle.budget?.detailedBoqM || 0,
    bpElemCount: bp?.elements?.length || 0,
    bpArch: bp?.archetypeId || '',
    bpFloors: bp?.floors || 0,
    tplId: state.selectedDesignTemplate?.templateId || '',
    roof: state.exterior?.roofType || '',
    modSig,
  });
  if (cfPlanCache.has(hash)) {
    return { ...cfPlanCache.get(hash), fromCache: true };
  }

  const sw = cm.site.widthM || 5;
  const sl = cm.site.depthM || 18;
  const hw = sw / 2;
  const hl = sl / 2;
  const nonRoofStoreys = (cm.storeys || []).filter((s) => !s.isRoof);
  const totalHeightM = nonRoofStoreys.reduce((sum, s) => sum + (s.heightM || 3.4), 0) || 14.1;
  const gfa = bundle.areas?.gross_floor_area_m2 || Number((sw * sl * Math.max(1, nonRoofStoreys.length)).toFixed(1));
  const boqM = bundle.budget?.detailedBoqM || 0;
  const quickM = bundle.budget?.quickReferenceM || boqM;
  const wallHex = bundle.project?.palette?.wall_hex || '#FBF4E6';

  const cmds = [];
  let seq = 0;
  const push = (cmd) => {
    seq += 1;
    cmds.push({ id: `cf-cmd-${stageId}-${seq}`, index: seq - 1, ...cmd });
  };

  const toWorld = (xM, yM, zM = 0) => [xM - hw, zM, hl - yM];
  const hasSovereignGlb = Boolean(
    bundle.assets?.gauntlet?.sovereignGlbUrl ||
    String(bundle.assets?.glbUrl || '').includes('sovereign_scene.glb')
  );

  if ((stageId === 2 || stageId === 5) && hasSovereignGlb && bundle.assets?.glbUrl) {
    const floorSpan = Math.max(9.6, totalHeightM);
    push({
      phase: '01 · Khởi tạo mặt bằng & lưới trục OpenBIM',
      toolId: 'line',
      commandName: 'AXISGRID_OPENBIM',
      op: 'drawCadFabricGrids',
      layer: 'A-GRID',
      durationMs: 1600,
      cameraPreset: 'topPlan',
      worldStart: toWorld(0.1, 0.1, 0.03),
      worldEnd: toWorld(sw - 0.1, sl - 0.1, 0.03),
      params: {
        siteW: sw,
        siteL: sl,
        xAxes: cm.grids?.xAxes || [],
        yAxes: cm.grids?.yAxes || [],
        preloadGlbUrl: bundle.assets.glbUrl,
      },
      promptLines: [
        `Command: AXISGRID [${bundle.project?.name || 'AI Architect'} · ${rev}]`,
        `Preloading Sovereign GLB + OpenBIM Grids (${mm(sw)} × ${mm(sl)} mm)`,
      ],
      dimOverlay: { from: [-hw, 0.05, hl + 0.5], to: [hw, 0.05, hl + 0.5], label: `${mm(sw)} × ${mm(sl)} mm` },
    });

    push({
      phase: '02 · Dựng bệ đá, tầng 1 & không gian phòng khách',
      toolId: 'extrude',
      commandName: 'SOVEREIGN_F1_BUILD',
      op: 'revealSovereignGlbPhase',
      layer: 'A-WALL',
      durationMs: 2400,
      cameraPreset: 'isoBuild',
      worldStart: toWorld(hw, sl * 0.5, 0.2),
      worldEnd: toWorld(hw, sl * 0.5, floorSpan * 0.36),
      liveHeightHud: { levelLabel: 'Tầng 1 (F1)', targetHeightMm: 3600 },
      params: {
        siteW: sw,
        siteL: sl,
        glbUrl: bundle.assets.glbUrl,
        yFromFrac: 0.0,
        yToFrac: 0.36,
      },
      promptLines: [
        'Command: SOVEREIGN_EXTRUDE [F1 · Phòng khách, Cột đá, Bậc thềm]',
        `Đùn tầng 1 + nội thất OpenBIM · GFA ${gfa} m²`,
      ],
    });

    push({
      phase: '03 · Dựng tầng 2, lam gỗ dọc & ban công cây xanh',
      toolId: 'door',
      commandName: 'SOVEREIGN_F2_BUILD',
      op: 'revealSovereignGlbPhase',
      layer: 'A-ARCH',
      durationMs: 2400,
      cameraPreset: 'isoFront',
      worldStart: toWorld(hw, sl * 0.5, floorSpan * 0.36),
      worldEnd: toWorld(hw, sl * 0.5, floorSpan * 0.68),
      liveHeightHud: { levelLabel: 'Tầng 2 (F2)', targetHeightMm: 7200 },
      params: {
        siteW: sw,
        siteL: sl,
        glbUrl: bundle.assets.glbUrl,
        yFromFrac: 0.36,
        yToFrac: 0.68,
      },
      promptLines: [
        'Command: SOVEREIGN_FACADE [F2 · Cửa kính 4 cánh, Lam gỗ Teak, Lan can]',
        'Hoàn thiện tầng 2, dây leo rủ & phòng ngủ Master',
      ],
    });

    push({
      phase: '04 · Dựng tầng 3, mái văng gỗ & thiết bị mái OpenBIM',
      toolId: 'stair',
      commandName: 'SOVEREIGN_F3_ROOF',
      op: 'revealSovereignGlbPhase',
      layer: 'A-ROOF',
      durationMs: 2400,
      cameraPreset: 'isoBuildHigh',
      worldStart: toWorld(hw, sl * 0.5, floorSpan * 0.68),
      worldEnd: toWorld(hw, sl * 0.5, floorSpan * 1.05),
      liveHeightHud: { levelLabel: 'Tầng 3 & Mái', targetHeightMm: mm(totalHeightM) },
      params: {
        siteW: sw,
        siteL: sl,
        glbUrl: bundle.assets.glbUrl,
        yFromFrac: 0.68,
        yToFrac: 1.05,
      },
      promptLines: [
        'Command: SOVEREIGN_ROOF [F3 · Trần nan gỗ, Đèn LED âm, Bồn nước & Solar]',
        `Đạt cao độ hoàn thiện +${mm(totalHeightM)} mm · Lõi OpenBIM`,
      ],
    });

    push({
      phase: '05 · Đồng bộ vật liệu PBR 5-kênh & hệ chiếu sáng',
      toolId: 'material',
      commandName: 'PBR_SHADER_SYNC',
      op: 'revealSovereignGlbPhase',
      layer: 'A-ROOF',
      openMaterialDrawer: true,
      durationMs: 2000,
      cameraPreset: 'frontFocus',
      worldStart: toWorld(hw, 0.2, floorSpan * 0.5),
      worldEnd: toWorld(hw, sl * 0.5, floorSpan * 0.5),
      params: {
        siteW: sw,
        siteL: sl,
        glbUrl: bundle.assets.glbUrl,
        finishReveal: true,
      },
      promptLines: [
        'Command: MATERIAL_SYNC [sovereign_scene.glb · 5-Ch PBR]',
        `Synced 100% Sovereign Studio + OpenBIM Core · Wall ${wallHex}`,
      ],
    });

    push({
      phase: '06 · Hoàn tất góc nhìn & bàn giao tương tác 3D',
      toolId: 'orbit',
      commandName: 'HERO_ORBIT_HANDOFF',
      op: 'revealSovereignGlbPhase',
      layer: 'A-ANNO',
      durationMs: 1600,
      cameraPreset: 'isoFinal',
      worldStart: [0, floorSpan * 0.45, 0],
      worldEnd: [0, floorSpan * 0.45, 0],
      params: {
        siteW: sw,
        siteL: sl,
        glbUrl: bundle.assets.glbUrl,
        finishReveal: true,
        syncHeroCamera: true,
      },
      promptLines: [
        'Command: 3DORBIT [Seamless Interaction Lock]',
        `Khớp 100% mô hình WebGL 3D · GFA ${gfa} m²`,
      ],
    });
  } else if ((stageId === 2 || stageId === 5) && bp && Array.isArray(bp.elements) && bp.elements.length > 0) {
    const bpElems = sanitizeExteriorTreesInBlueprint(bp);
    const camMeta = computeBlueprintFinalCamera(bp);
    const bpMeta = {
      width: bp.width || sw,
      depth: bp.depth || sl,
      floors: bp.floors || nonRoofStoreys.length || 1,
      floorHeight: bp.floorHeight || 3.45,
      archetypeId: bp.archetypeId || '',
      palette: bp.palette || {},
      footprintPts: bp.footprintPts || null,
      rawDeferredParts: modifiedParts.map((m) => m.partId),
    };
    const bpW = bpMeta.width;
    const bpL = bpMeta.depth;
    const bpFlH = bpMeta.floorHeight;
    const bpFloors = Math.max(1, Number(bpMeta.floors) || 1);
    const roofTopY = bpFloors * bpFlH + 0.18;

    const clampNum = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
    const elPos = (el) => {
      const pos = Array.isArray(el?.pos) ? el.pos : [0, 0, 0];
      return [Number(pos[0]) || 0, Number(pos[1]) || 0, Number(pos[2]) || 0];
    };
    const elFootprintArea = (el) => {
      const sz = Array.isArray(el?.size) ? el.size : [1, 1, 1];
      return (Number(sz[0]) || 1) * (Number(sz[2]) || 1);
    };
    const sortClockwise = (arr) =>
      [...arr].sort((a, b) => {
        const [ax, , az] = elPos(a);
        const [bx, , bz] = elPos(b);
        return Math.atan2(az, ax) - Math.atan2(bz, bx);
      });
    const sortLeftToRight = (arr) =>
      [...arr].sort((a, b) => {
        const [ax, ay, az] = elPos(a);
        const [bx, by, bz] = elPos(b);
        return ax - bx || az - bz || ay - by;
      });
    const sortBackToFront = (arr) =>
      [...arr].sort((a, b) => {
        const [ax, ay, az] = elPos(a);
        const [bx, by, bz] = elPos(b);
        return az - bz || ax - bx || ay - by;
      });
    const sortBottomToTop = (arr) =>
      [...arr].sort((a, b) => {
        const [ax, ay, az] = elPos(a);
        const [bx, by, bz] = elPos(b);
        return ay - by || az - bz || ax - bx;
      });
    const camArc = (angleDeltaDeg, elevScale, distScale, targetY = camMeta.target[1]) => {
      const tx = camMeta.target[0] || 0;
      const tz = camMeta.target[2] || 0;
      const dx = (camMeta.pos[0] || 0) - tx;
      const dy = Math.max(3.5, (camMeta.pos[1] || 10) - (camMeta.target[1] || 0));
      const dz = (camMeta.pos[2] || 16) - tz;
      const rad = (angleDeltaDeg * Math.PI) / 180;
      const cos = Math.cos(rad);
      const sin = Math.sin(rad);
      const rx = (dx * cos - dz * sin) * distScale;
      const rz = (dx * sin + dz * cos) * distScale;
      const ty = Math.max(0.3, Number(targetY) || 0.3);
      return {
        pos: [
          Number((tx + rx).toFixed(2)),
          Number((ty + dy * elevScale).toFixed(2)),
          Number((tz + rz).toFixed(2)),
        ],
        target: [Number(tx.toFixed(2)), Number(ty.toFixed(2)), Number(tz.toFixed(2))],
      };
    };

    // Partition 100% of sanitized blueprint3d elements into fine per-floor, per-system CAD phases
    const assigned = new Set();
    const takeWhere = (pred) => {
      const picked = [];
      bpElems.forEach((el, idx) => {
        if (!assigned.has(idx) && pred(el)) {
          assigned.add(idx);
          picked.push(el);
        }
      });
      return picked;
    };

    const siteElems = takeWhere(
      (el) =>
        el.matKind === 'yard' ||
        (Number(el.floor ?? 0) <= 0 && (el.partId === 'plinth' || el.partId === 'slab'))
    ).sort((a, b) => elFootprintArea(b) - elFootprintArea(a));

    const floorStages = [];
    for (let f = 1; f <= bpFloors; f += 1) {
      const flSlabsCols = sortBackToFront(
        takeWhere((el) => {
          const fl = Number(el.floor ?? 1);
          const pid = String(el.partId || '');
          return (
            (fl === f || (f === 1 && fl <= 0 && pid === 'column')) &&
            (pid === 'slab' || pid === 'column' || pid === 'plinth')
          );
        })
      );

      const flWallsRaw = takeWhere((el) => {
        const fl = Number(el.floor ?? 1);
        const belongsToFloor = fl === f || (f === 1 && fl <= 0);
        return belongsToFloor && el.partId === 'wall';
      });
      const flExtWalls = sortClockwise(flWallsRaw.filter((el) => el.tag !== 'interior_partition'));
      const flIntWalls = sortBackToFront(flWallsRaw.filter((el) => el.tag === 'interior_partition'));
      const flWalls = [...flExtWalls, ...flIntWalls];

      const flStairs = sortBottomToTop(
        takeWhere((el) => {
          const fl = Number(el.floor ?? 1);
          return (fl === f || (f === 1 && fl <= 0)) && el.partId === 'stairs';
        })
      );

      const flOpenings = sortClockwise(
        takeWhere((el) => {
          const fl = Number(el.floor ?? 1);
          const pid = String(el.partId || '');
          return fl === f && (pid === 'door' || pid === 'window' || pid === 'frame');
        })
      );

      const flInterior = sortBackToFront(
        takeWhere((el) => {
          const fl = Number(el.floor ?? 1);
          return (fl === f || (f === 1 && fl <= 0)) && el.partId === 'interior';
        })
      );

      const flFacade = sortLeftToRight(
        takeWhere((el) => {
          const fl = Number(el.floor ?? 1);
          const pid = String(el.partId || '');
          const tag = String(el.tag || '');
          if (fl !== f) return false;
          if (pid === 'gate' || pid === 'water') return false;
          if (pid === 'greenery' && tag === 'exterior_tree') return false;
          return true;
        })
      );

      floorStages.push({
        floor: f,
        slabsCols: flSlabsCols,
        walls: flWalls,
        stairs: flStairs,
        openings: flOpenings,
        interior: flInterior,
        facade: flFacade,
      });
    }

    const roofElems = sortBottomToTop(
      takeWhere(
        (el) =>
          Number(el.floor ?? 1) >= 99 ||
          el.partId === 'roof' ||
          el.kind === 'hip_roof' ||
          el.kind === 'gable_roof'
      )
    );

    const remainingExterior = takeWhere(() => true);
    const hardscapeElems = sortBackToFront(
      remainingExterior.filter((el) => el.partId !== 'greenery')
    );
    const treeElems = sortLeftToRight(
      remainingExterior.filter((el) => el.partId === 'greenery')
    );
    const exteriorElems = [...hardscapeElems, ...treeElems];

    push({
      phase: '01 · Khởi tạo khu đất & nền sân vườn',
      toolId: 'rectangle',
      commandName: 'RECTANGLE',
      op: 'buildBlueprint3DPhase',
      layer: 'A-SITE',
      durationMs: 1650,
      cameraGoal: camArc(-14, 1.38, 1.14, 0.4),
      worldStart: [-bpW * 0.5, 0.04, -bpL * 0.5],
      worldEnd: [bpW * 0.5, 0.04, bpL * 0.5],
      params: {
        animMode: 'staggerGrowXZ',
        footprintPts: bpMeta.footprintPts,
        elements: siteElems,
        bpMeta,
      },
      promptLines: [
        `Command: RECTANGLE [${bundle.project?.name || 'AI Architect'}]`,
        `Site & Plinth: ${mm(sw)} × ${mm(sl)} mm · Base layers: ${siteElems.length}`,
      ],
      dimOverlay: { from: [-hw, 0.05, hl + 0.5], to: [hw, 0.05, hl + 0.5], label: `${mm(sw)} × ${mm(sl)} mm` },
    });

    push({
      phase: '01 · Lưới trục định vị BIM',
      toolId: 'line',
      commandName: 'AXISGRID',
      op: 'drawCadFabricGrids',
      layer: 'A-GRID',
      durationMs: 1250,
      cameraGoal: camArc(-10, 1.32, 1.12, 0.5),
      worldStart: [-bpW * 0.48, 0.04, bpL * 0.48],
      worldEnd: [bpW * 0.48, 0.04, -bpL * 0.48],
      params: { siteW: sw, siteL: sl, xAxes: cm.grids?.xAxes || [], yAxes: cm.grids?.yAxes || [] },
      promptLines: [
        'Command: AXISGRID [AI Architect DesignSpec]',
        `Axes X: ${(cm.grids?.xAxes || []).map((a) => a.label).join('-')} · Axes Y: ${(cm.grids?.yAxes || []).map((a) => a.label).join('-')}`,
      ],
    });

    floorStages.forEach((st, idx) => {
      const fNum = st.floor;
      const baseY = 0.16 + (fNum - 1) * bpFlH;
      const floorT = bpFloors <= 1 ? 0.5 : idx / Math.max(1, bpFloors - 1);
      const baseAngle = -8 + floorT * 12;
      const targetY = Number(((fNum - 0.4) * bpFlH).toFixed(2));
      const elevScale = Number(Math.max(0.95, 1.24 - floorT * 0.14).toFixed(2));
      const distScale = Number((1.08 - floorT * 0.04).toFixed(2));

      if (st.slabsCols.length > 0) {
        push({
          phase: `02 · Dựng sàn & cột kết cấu Tầng ${fNum}`,
          toolId: 'rectangle',
          commandName: `SLAB_F${fNum}`,
          op: 'buildBlueprint3DPhase',
          layer: 'A-WALL',
          durationMs: 1350,
          cameraGoal: camArc(baseAngle - 1, elevScale, distScale, targetY),
          worldStart: [-bpW * 0.4, baseY, -bpL * 0.4],
          worldEnd: [bpW * 0.4, baseY + 0.25, bpL * 0.4],
          params: {
            animMode: 'staggerGrowXZ',
            baseY,
            elements: st.slabsCols,
            bpMeta,
          },
          promptLines: [
            `Command: SLAB_STRUCTURE [F${fNum} · Tầng ${fNum}]`,
            `Floor plate & columns: ${st.slabsCols.length} structural parts`,
          ],
        });
      }

      if (st.walls.length > 0) {
        push({
          phase: `03 · Đùn hệ tường bao & tường ngăn Tầng ${fNum}`,
          toolId: 'extrude',
          commandName: 'EXTRUDE',
          op: 'buildBlueprint3DPhase',
          layer: 'A-WALL',
          durationMs: clampNum(1900 + st.walls.length * 25, 2000, 2900),
          cameraGoal: camArc(baseAngle + 2, elevScale, distScale, targetY),
          worldStart: [-bpW * 0.4, baseY, 0],
          worldEnd: [bpW * 0.4, baseY + bpFlH, 0],
          liveHeightHud: { levelLabel: `F${fNum}`, targetHeightMm: mm(bpFlH) },
          params: {
            animMode: 'staggerExtrudeUp',
            baseY,
            elements: st.walls,
            bpMeta,
          },
          promptLines: [
            `Command: EXTRUDE [F${fNum} · Walls]`,
            `Sequential perimeter & partitions: ${st.walls.length} segments · +${mm(bpFlH)} mm`,
          ],
        });
      }

      if (st.stairs.length > 0) {
        push({
          phase: `04 · Dựng cầu thang kết nối Tầng ${fNum}`,
          toolId: 'stair',
          commandName: 'STAIRWAY',
          op: 'buildBlueprint3DPhase',
          layer: 'A-ARCH',
          durationMs: 1400,
          cameraGoal: camArc(baseAngle + 4, elevScale, distScale, targetY),
          worldStart: [0, baseY, 0],
          worldEnd: [0, baseY + bpFlH, 0],
          params: {
            animMode: 'staggerRise',
            baseY,
            elements: st.stairs,
            bpMeta,
          },
          promptLines: [
            `Command: STAIRWAY [F${fNum} · Treads]`,
            `Assembled ${st.stairs.length} sequential stair steps`,
          ],
        });
      }

      if (st.openings.length > 0) {
        push({
          phase: `05 · Lắp hệ cửa đi, cửa sổ & vách kính Tầng ${fNum}`,
          toolId: 'door',
          commandName: 'INSERT_OPENINGS',
          op: 'buildBlueprint3DPhase',
          layer: 'A-OPEN',
          durationMs: clampNum(1600 + st.openings.length * 18, 1700, 2500),
          cameraGoal: camArc(baseAngle + 6, Math.max(0.92, elevScale - 0.04), distScale, targetY),
          worldStart: [-bpW * 0.35, baseY + 1.1, bpL * 0.45],
          worldEnd: [bpW * 0.35, baseY + 2.3, bpL * 0.45],
          params: {
            animMode: 'staggerFitIn',
            baseY,
            elements: st.openings,
            bpMeta,
          },
          promptLines: [
            `Command: INSERT [F${fNum} · Doors & Windows]`,
            `Fitted ${st.openings.length} doors, windows & mullions around perimeter`,
          ],
        });
      }

      if (st.interior.length > 0) {
        push({
          phase: `06 · Bố trí không gian nội thất Tầng ${fNum}`,
          toolId: 'move',
          commandName: 'FURNISH_FLOOR',
          op: 'buildBlueprint3DPhase',
          layer: 'A-ARCH',
          durationMs: 1450,
          cameraGoal: camArc(baseAngle + 8, Math.max(0.96, elevScale), distScale, targetY),
          worldStart: [-bpW * 0.3, baseY + 0.5, -bpL * 0.3],
          worldEnd: [bpW * 0.3, baseY + 1.0, bpL * 0.3],
          params: {
            animMode: 'staggerRise',
            baseY,
            elements: st.interior,
            bpMeta,
          },
          promptLines: [
            `Command: FURNISH [F${fNum} · Interior Zones]`,
            `Placed ${st.interior.length} room fixtures & furniture elements`,
          ],
        });
      }

      if (st.facade.length > 0) {
        push({
          phase: `07 · Lắp chi tiết mặt tiền, lam gỗ & lan can Tầng ${fNum}`,
          toolId: 'extrude',
          commandName: 'ASSEMBLY_FACADE',
          op: 'buildBlueprint3DPhase',
          layer: 'A-ARCH',
          durationMs: 1750,
          cameraGoal: camArc(baseAngle + 5, elevScale, distScale, targetY),
          worldStart: [-bpW * 0.4, baseY + 0.8, bpL * 0.5],
          worldEnd: [bpW * 0.4, baseY + 2.6, bpL * 0.5],
          params: {
            animMode: 'staggerSlideIn',
            baseY,
            elements: st.facade,
            bpMeta,
          },
          promptLines: [
            `Command: ASSEMBLY [F${fNum} · Facade & Louvers]`,
            `Mounted ${st.facade.length} architectural facade details sequentially`,
          ],
        });
      }
    });

    if (roofElems.length > 0) {
      push({
        phase: '08 · Lắp dựng diềm mái & hệ mái hoàn thiện',
        toolId: 'extrude',
        commandName: 'BUILD_ROOF',
        op: 'buildBlueprint3DPhase',
        layer: 'A-ROOF',
        durationMs: 2100,
        cameraGoal: camArc(6, 1.16, 1.06, roofTopY * 0.65),
        worldStart: [0, roofTopY, 0],
        worldEnd: [0, roofTopY + 1.4, 0],
        params: {
          animMode: 'staggerRoofAssemble',
          elements: roofElems,
          bpMeta,
        },
        promptLines: [
          `Command: ROOF_ASSEMBLY [${bpMeta.archetypeId || state.exterior?.roofType || 'Roof'}]`,
          `Assembled ${roofElems.length} cornice & roof slope components onto crown`,
        ],
      });
    }

    if (exteriorElems.length > 0) {
      push({
        phase: '09 · Hoàn thiện cổng, sân vườn & cây xanh ngoại thất',
        toolId: 'orbit',
        commandName: 'LANDSCAPE_EXTERIOR',
        op: 'buildBlueprint3DPhase',
        layer: 'A-ARCH',
        durationMs: 1850,
        cameraGoal: camArc(2, 1.04, 1.02, camMeta.target[1]),
        worldStart: [-bpW * 0.55, 0.4, bpL * 0.55],
        worldEnd: [bpW * 0.55, 2.2, bpL * 0.55],
        params: {
          animMode: 'staggerGrowFromGround',
          elements: exteriorElems,
          bpMeta,
        },
        promptLines: [
          'Command: LANDSCAPE_EXTERIOR [Gate & Exterior Trees]',
          `Placed ${exteriorElems.length} perimeter gate, hardscape & garden elements`,
        ],
      });
    }

    if (modifiedParts.length > 0) {
      modifiedParts.forEach((item) => {
        let camGoal;
        let worldStart;
        let worldEnd;
        if (item.partId === 'roof') {
          camGoal = camArc(8, 1.24, 1.04, roofTopY * 0.72);
          worldStart = [-bpW * 0.35, roofTopY + 0.3, -bpL * 0.25];
          worldEnd = [bpW * 0.35, roofTopY + 0.6, bpL * 0.25];
        } else if (['facade', 'mainDoor', 'gateFence', 'railing'].includes(item.partId)) {
          camGoal = camArc(2, 0.96, 0.98, Math.min(roofTopY * 0.55, bpFlH * 1.1));
          worldStart = [-bpW * 0.38, bpFlH * 0.8, bpL * 0.48];
          worldEnd = [bpW * 0.38, bpFlH * 1.6, bpL * 0.48];
        } else if (item.partId === 'garden') {
          camGoal = camArc(-8, 1.18, 1.08, 0.45);
          worldStart = [-bpW * 0.45, 0.08, bpL * 0.3];
          worldEnd = [bpW * 0.45, 0.15, bpL * 0.55];
        } else {
          camGoal = camArc(-10, 1.05, 1.04, roofTopY * 0.45);
          worldStart = [-bpW * 0.38, bpFlH * 0.7, bpL * 0.38];
          worldEnd = [bpW * 0.38, bpFlH * 1.8, -bpL * 0.25];
        }

        push({
          phase: '10 · Đổ màu & áp vật liệu hoàn thiện',
          toolId: item.toolId,
          commandName: 'MATERIAL_POUR',
          op: 'applyMaterial',
          layer: item.layer,
          durationMs: 1850,
          cameraGoal: camGoal,
          openMaterialDrawer: true,
          activeMaterialId: item.materialId || null,
          worldStart,
          worldEnd,
          params: {
            targetPart: item.partId,
            labelVi: item.labelVi,
            materialId: item.materialId,
            colorHex: item.colorHex,
            roughness: item.roughness,
            metalness: item.metalness,
            textureScale: item.textureScale,
          },
          promptLines: [
            `Command: MATERIAL_POUR [${item.labelVi}${item.colorHex ? ` · ${item.colorHex}` : ''}]`,
            `Đổ màu & áp vật liệu ${item.materialId || 'tùy chỉnh'} lên ${item.labelVi.toLowerCase()}...`,
          ],
        });
      });
    }

    push({
      phase: modifiedParts.length > 0 ? '11 · Đồng bộ góc nhìn hoàn chỉnh' : '10 · Đồng bộ góc nhìn hoàn chỉnh',
      toolId: 'orbit',
      commandName: '3DORBIT',
      op: 'setExactCameraGoal',
      layer: 'A-ANNO',
      durationMs: 1100,
      cameraGoal: {
        pos: camMeta.pos,
        target: camMeta.target,
      },
      worldStart: [0, roofTopY * 0.45, 0],
      worldEnd: [0, roofTopY * 0.45, 0],
      params: {
        cameraPos: camMeta.pos,
        cameraTarget: camMeta.target,
      },
      promptLines: [
        'Command: VIEW_SYNC [Camera Lock]',
        `Completed 100% BIM presentation · GFA ${gfa} m² · Ready for interactive editing`,
      ],
    });
  } else if (stageId === 2 || stageId === 5) {
    push({
      phase: '01 · Khởi tạo ranh giới khu đất',
      toolId: 'rectangle',
      commandName: 'RECTANGLE',
      op: 'drawSiteBoundary',
      layer: 'A-SITE',
      durationMs: 1700,
      cameraPreset: 'topPlan',
      worldStart: toWorld(0, 0, 0.03),
      worldEnd: toWorld(sw, sl, 0.03),
      params: { width: sw, length: sl },
      promptLines: [
        `Command: RECTANGLE [${bundle.project.name}]`,
        `Site Envelope: ${mm(sw)} × ${mm(sl)} mm (${(sw * sl).toFixed(1)} m²)`,
      ],
      dimOverlay: { from: [-hw, 0.05, hl + 0.5], to: [hw, 0.05, hl + 0.5], label: `${mm(sw)} × ${mm(sl)} mm` },
    });

    push({
      phase: '01 · Lưới trục định vị BIM',
      toolId: 'line',
      commandName: 'AXISGRID',
      op: 'drawCadFabricGrids',
      layer: 'A-GRID',
      durationMs: 1600,
      cameraPreset: 'topPlan',
      worldStart: toWorld(0.1, 0.1, 0.03),
      worldEnd: toWorld(sw - 0.1, sl, 0.03),
      params: { siteW: sw, siteL: sl, xAxes: cm.grids.xAxes, yAxes: cm.grids.yAxes },
      promptLines: [
        'Command: AXISGRID [AI Architect DesignSpec]',
        `Axes X: ${(cm.grids.xAxes || []).map((a) => a.label).join('-')} · Axes Y: ${(cm.grids.yAxes || []).map((a) => a.label).join('-')}`,
      ],
    });

    (cm.storeys || []).forEach((st, idx) => {
      const storeyWalls = (cm.walls || []).filter((w) => w.storeyId === st.id);
      const storeySlabs = (cm.slabs || []).filter((slb) => slb.storeyId === st.id);
      push({
        phase: st.isRoof ? '02 · Hoàn thiện tầng mái' : `02 · Dựng kết cấu & tường ${st.id}`,
        toolId: 'extrude',
        commandName: 'EXTRUDE',
        op: 'extrudeCadFabricStorey',
        layer: st.isRoof ? 'A-ROOF' : 'A-WALL',
        durationMs: st.isRoof ? 1600 : 2100,
        cameraPreset: idx === 0 ? 'isoBuild' : idx >= 2 ? 'isoBuildHigh' : 'isoFront',
        worldStart: toWorld(hw, sl * 0.5, st.elevationM),
        worldEnd: toWorld(hw, sl * 0.5, st.elevationM + st.heightM),
        liveHeightHud: { levelLabel: st.id, targetHeightMm: mm(st.heightM) },
        params: {
          siteW: sw,
          siteL: sl,
          elevationM: st.elevationM,
          heightM: st.heightM,
          isRoof: st.isRoof,
          wallHex,
          slabs: storeySlabs,
          walls: storeyWalls,
        },
        promptLines: [
          `Command: EXTRUDE [${st.id} · ${st.name}]`,
          `Elevation: +${mm(st.elevationM)} mm · Height: ${mm(st.heightM)} mm · Walls: ${storeyWalls.length}`,
        ],
      });
    });

    push({
      phase: '03 · Lắp ghép hệ cửa & mặt tiền kính',
      toolId: 'door',
      commandName: 'INSERT_OPENINGS',
      op: 'placeCadFabricOpenings',
      layer: 'A-OPEN',
      durationMs: 2200,
      cameraPreset: 'frontFocus',
      worldStart: toWorld(0.4, 0.1, 0.2),
      worldEnd: toWorld(4.6, 0.1, 10.5),
      params: { siteW: sw, siteL: sl, openings: cm.openings || [] },
      promptLines: [
        'Command: INSERT [DOOR-SHOP-4PANEL-4200x3000 + Windows]',
        `Placed ${(cm.openings || []).length} openings across ${nonRoofStoreys.length} storeys`,
      ],
    });

    push({
      phase: '04 · Lắp cầu thang, lan can & chi tiết mặt tiền',
      toolId: 'stair',
      commandName: 'ASSEMBLY_FACADE',
      op: 'buildCadFabricStairsAndFacade',
      layer: 'A-ARCH',
      durationMs: 2200,
      cameraPreset: 'isoFront',
      worldStart: toWorld(3.1, 6.0, 0),
      worldEnd: toWorld(2.5, 0.2, 13.8),
      params: {
        siteW: sw,
        siteL: sl,
        stairs: cm.stairs || [],
        railings: cm.railings || [],
        facadeElements: cm.facadeElements || [],
      },
      promptLines: [
        'Command: ASSEMBLY [Stairs + Glass Railings + Planter + Soffit]',
        `Stairs: ${(cm.stairs || []).length} · Railings: ${(cm.railings || []).length} · Facade items: ${(cm.facadeElements || []).length}`,
      ],
    });

    if (state.cadfabric?.preferGlb && bundle.assets?.glbUrl) {
      push({
        phase: '05 · Áp vật liệu & đồng bộ mô hình BIM GLB',
        toolId: 'material',
        commandName: 'LOAD_OPENBIM_GLB',
        op: 'loadCadFabricGlb',
        layer: 'A-ROOF',
        openMaterialDrawer: true,
        durationMs: 2800,
        cameraPreset: 'isoFinal',
        worldStart: toWorld(hw, 0.2, 2.0),
        worldEnd: toWorld(hw, hl, totalHeightM * 0.6),
        params: { siteW: sw, siteL: sl, glbUrl: bundle.assets.glbUrl },
        promptLines: [
          'Command: RENDER_SYNC [building_visual_full.glb]',
          `Synced 100% AI Architect ${rev} · Wall ${wallHex} · GFA ${gfa} m²`,
        ],
      });
    } else {
      push({
        phase: '05 · Kiểm tra góc nhìn toàn khối 3D',
        toolId: 'orbit',
        commandName: '3DORBIT',
        op: 'inspectOrbit',
        layer: 'A-ANNO',
        durationMs: 2000,
        cameraPreset: 'isoFinal',
        worldStart: [0, totalHeightM * 0.5, 0],
        worldEnd: [0, totalHeightM * 0.5, 0],
        params: {},
        promptLines: ['Command: 3DORBIT', `Completed BIM build for ${bundle.project.name}`],
      });
    }
  } else if (stageId === 6) {
    push({
      phase: '01 · Khung vỏ công trình tham chiếu',
      toolId: 'layers',
      commandName: 'GHOST_ENVELOPE',
      op: 'buildGhostArchitecture',
      layer: 'A-WALL',
      durationMs: 1400,
      cameraPreset: 'isoOverview',
      worldStart: [-hw, 0, -hl],
      worldEnd: [hw, totalHeightM, hl],
      params: { bldgW: sw, bldgL: sl, floors: nonRoofStoreys.length, floorH: 3.4 },
      promptLines: [
        'Command: XREF [Architectural Shell]',
        `Loaded ${cm.counts?.spaces ?? (cm.spaces || []).length} spaces across ${nonRoofStoreys.length} levels`,
      ],
    });

    nonRoofStoreys.forEach((st, idx) => {
      const stSpaces = (cm.spaces || []).filter((s) => s.storeyId === st.id);
      const stFixtures = (cm.fixtures || []).filter((f) => f.storeyId === st.id);
      const stInterior = (cm.interiorElements || []).filter((ie) => ie.storeyId === st.id);
      push({
        phase: `02 · Bố trí nội thất ${st.id}`,
        toolId: 'furniture',
        commandName: 'FURNISH_FLOOR',
        op: 'placeCadFabricInterior',
        layer: 'A-FURN',
        durationMs: 2100,
        cameraPreset: idx === 0 ? 'interiorCutaway' : 'isoBuildHigh',
        worldStart: toWorld(0.4, 1.5, st.elevationM + 0.4),
        worldEnd: toWorld(sw - 0.4, sl - 2.0, st.elevationM + 1.2),
        params: {
          siteW: sw,
          siteL: sl,
          spaces: stSpaces,
          fixtures: stFixtures,
          interiorElements: stInterior,
        },
        promptLines: [
          `Command: FURNISH [${st.id} · ${st.name}]`,
          `Spaces: ${stSpaces.length} · Fixtures: ${stFixtures.length} · Millwork/Cove: ${stInterior.length}`,
        ],
      });
    });

    push({
      phase: '03 · Hoàn tất đồng bộ phối cảnh nội thất',
      toolId: 'orbit',
      commandName: '3DORBIT',
      op: 'inspectOrbit',
      layer: 'A-ANNO',
      durationMs: 1600,
      cameraPreset: 'isoFinal',
      worldStart: [0, 4, 0],
      worldEnd: [0, 4, 0],
      params: {},
      promptLines: [
        `Command: INTERIOR_SYNC [${bundle.project?.style || bundle.project?.name || 'Interior'}]`,
        'Ready: 4 ArchViz interior renders + 3D interactive model.',
      ],
    });
  } else if (stageId === 7) {
    if (state.cadfabric?.preferGlb && bundle.assets?.glbUrl) {
      push({
        phase: '01 · Nạp vỏ BIM X-Ray kiểm tra kết cấu',
        toolId: 'sectionView',
        commandName: 'XRAY_GLB_BIM',
        op: 'loadCadFabricGlb',
        layer: 'A-WALL',
        durationMs: 1400,
        cameraPreset: 'isoOverview',
        worldStart: [-hw, 0, -hl],
        worldEnd: [hw, totalHeightM, hl],
        params: { siteW: sw, siteL: sl, glbUrl: bundle.assets.glbUrl, xray: true, opacity: 0.14 },
        promptLines: ['Command: XRAY_SHELL [GLB]', `Loaded ${bundle.project.name} structural X-Ray`],
      });
    } else {
      push({
        phase: '01 · Khung kiến trúc mờ kiểm tra kết cấu',
        toolId: 'sectionView',
        commandName: 'GHOST_BIM',
        op: 'buildGhostArchitecture',
        layer: 'A-WALL',
        durationMs: 1300,
        cameraPreset: 'isoOverview',
        worldStart: [-hw, 0, -hl],
        worldEnd: [hw, totalHeightM, hl],
        params: { bldgW: sw, bldgL: sl, floors: nonRoofStoreys.length, floorH: 3.4 },
        promptLines: ['Command: XRAY_SHELL', 'Switched architecture envelope to structural X-Ray'],
      });
    }

    push({
      phase: '02 · Bố trí đài móng & hệ cọc',
      toolId: 'extrude',
      commandName: 'FOOTING_PILECAP',
      op: 'buildCadFabricStructure',
      layer: 'A-STRC',
      durationMs: 1900,
      cameraPreset: 'isoBuild',
      worldStart: toWorld(0.1, 0.1, -0.5),
      worldEnd: toWorld(sw - 0.1, sl - 0.1, 0),
      params: { siteW: sw, siteL: sl, footings: cm.footings || [], columns: [], beams: [] },
      promptLines: [
        'Command: STRUCTURE_FOUNDATION',
        `Placed ${(cm.footings || []).length} pile-cap footings (Presized)`,
      ],
    });

    push({
      phase: '03 · Dựng hệ cột bê tông cốt thép',
      toolId: 'extrude',
      commandName: 'COLUMNS_RC',
      op: 'buildCadFabricStructure',
      layer: 'A-STRC',
      durationMs: 2100,
      cameraPreset: 'isoBuildHigh',
      worldStart: toWorld(0.1, 0.1, 0),
      worldEnd: toWorld(sw - 0.1, sl - 0.1, totalHeightM),
      params: { siteW: sw, siteL: sl, footings: [], columns: cm.columns || [], beams: [] },
      promptLines: [
        'Command: STRUCTURE_COLUMNS',
        `Extruded ${(cm.columns || []).length} RC columns (200×300mm)`,
      ],
    });

    push({
      phase: '04 · Nối hệ dầm khung chịu lực các tầng',
      toolId: 'beam',
      commandName: 'BEAMS_FRAME',
      op: 'buildCadFabricStructure',
      layer: 'A-STRC',
      durationMs: 2200,
      cameraPreset: 'isoFinal',
      worldStart: toWorld(0.1, 0.1, 3.9),
      worldEnd: toWorld(sw - 0.1, sl - 0.1, totalHeightM),
      params: { siteW: sw, siteL: sl, footings: [], columns: [], beams: cm.beams || [] },
      promptLines: [
        'Command: STRUCTURE_BEAMS',
        `Connected ${(cm.beams || []).length} RC beams (200×400mm) · Verified equilibrium`,
      ],
    });
  } else if (stageId === 8) {
    if (state.cadfabric?.preferGlb && bundle.assets?.glbUrl) {
      push({
        phase: '01 · Nạp vỏ BIM X-Ray định tuyến MEP',
        toolId: 'sectionView',
        commandName: 'XRAY_GLB_MEP',
        op: 'loadCadFabricGlb',
        layer: 'A-WALL',
        durationMs: 1400,
        cameraPreset: 'isoOverview',
        worldStart: [-hw, 0, -hl],
        worldEnd: [hw, totalHeightM, hl],
        params: { siteW: sw, siteL: sl, glbUrl: bundle.assets.glbUrl, xray: true, opacity: 0.18 },
        promptLines: ['Command: MEP_UNDERLAY [GLB]', `Activated MEP coordination X-Ray for ${bundle.project.name}`],
      });
    } else {
      push({
        phase: '01 · Khung kiến trúc mờ định tuyến MEP',
        toolId: 'sectionView',
        commandName: 'GHOST_MEP',
        op: 'buildGhostArchitecture',
        layer: 'A-WALL',
        durationMs: 1300,
        cameraPreset: 'isoOverview',
        worldStart: [-hw, 0, -hl],
        worldEnd: [hw, totalHeightM, hl],
        params: { bldgW: sw, bldgL: sl, floors: nonRoofStoreys.length, floorH: 3.4 },
        promptLines: ['Command: MEP_UNDERLAY', 'Activated MEP coordination X-Ray shell'],
      });
    }

    push({
      phase: '02 · Dựng trục hộp kỹ thuật & cấp thoát nước',
      toolId: 'mepPipe',
      commandName: 'ROUTE_PLUMBING',
      op: 'routeCadFabricMep',
      layer: 'A-MEP',
      durationMs: 2200,
      cameraPreset: 'isoBuildHigh',
      worldStart: toWorld(0.3, 8.2, 0),
      worldEnd: toWorld(1.5, 16.0, totalHeightM),
      params: { siteW: sw, siteL: sl, mepShafts: cm.mepShafts || [], mepRuns: cm.mepRuns || [], elecRuns: [], subsystemRuns: [] },
      promptLines: [
        'Command: MEP_PLUMBING [SHAFT-WET-01 + PPR/PVC]',
        `Routed ${(cm.mepRuns || []).length} water & drainage pipes`,
      ],
    });

    push({
      phase: '03 · Đi tuyến điện động lực, chiếu sáng & MSB',
      toolId: 'mepPipe',
      commandName: 'ROUTE_ELECTRICAL',
      op: 'routeCadFabricMep',
      layer: 'A-MEP',
      durationMs: 2200,
      cameraPreset: 'isoFront',
      worldStart: toWorld(1.15, 8.5, 1.5),
      worldEnd: toWorld(4.5, 2.0, 12.0),
      params: { siteW: sw, siteL: sl, mepShafts: [], mepRuns: [], elecRuns: cm.elecRuns || [], elecPanels: cm.elecPanels || [], subsystemRuns: [] },
      promptLines: [
        `Command: MEP_ELEC [${(cm.elecPanels || []).length} Panels · MSB 80A]`,
        `Synced ${cm.counts?.elecRuns ?? (cm.elecRuns || []).length} conduit runs & ${cm.counts?.elecDevices ?? 0} devices`,
      ],
    });

    const isFnb = bundle.project?.buildingType === 'fnb_shophouse';
    push({
      phase: isFnb ? '04 · Hút khói bếp F&B & báo cháy liên tầng' : '04 · Thông gió điều hòa (HVAC) & an toàn PCCC',
      toolId: 'mepPipe',
      commandName: 'ROUTE_HVAC_FIRE',
      op: 'routeCadFabricMep',
      layer: 'A-MEP',
      durationMs: 2000,
      cameraPreset: 'isoFinal',
      worldStart: toWorld(0.3, 15.8, 1.5),
      worldEnd: toWorld(2.5, 2.5, 14.0),
      params: { siteW: sw, siteL: sl, mepShafts: [], mepRuns: [], elecRuns: [], subsystemRuns: cm.subsystemRuns || [] },
      promptLines: [
        'Command: MEP_SUBSYSTEMS [SHAFT-EXHAUST-01 + Fire Alarm]',
        `Routed ${(cm.subsystemRuns || []).length} HVAC exhaust & fire signal runs`,
      ],
    });
  } else {
    // Stages 03, 09, 10: Load real GLB (or compact massing) + Measure / BOQ / Publish docs
    if (state.cadfabric?.preferGlb && bundle.assets?.glbUrl) {
      push({
        phase: stageId === 10 ? '01 · Nạp mô hình BIM xuất hồ sơ' : '01 · Nạp mô hình BIM đo bóc khối lượng',
        toolId: stageId === 10 ? 'rectangle' : 'measure',
        commandName: stageId === 10 ? 'BIM_PUBLISH_LOAD' : 'BIM_QTO_LOAD',
        op: 'loadCadFabricGlb',
        layer: 'A-ROOF',
        durationMs: 2000,
        cameraPreset: 'isoOverview',
        worldStart: toWorld(0, 0, 0),
        worldEnd: toWorld(sw, sl, totalHeightM),
        params: { siteW: sw, siteL: sl, glbUrl: bundle.assets.glbUrl },
        promptLines: [
          `Command: BIM_LOAD [${bundle.project.projectCode} · ${rev}]`,
          `Site ${mm(sw)}×${mm(sl)}mm · GFA ${gfa} m²`,
        ],
      });
    } else {
      push({
        phase: '01 · Nạp hình khối BIM',
        toolId: 'measure',
        commandName: 'BIM_LOAD',
        op: 'buildCompactReferenceHouse',
        layer: 'A-WALL',
        durationMs: 1600,
        cameraPreset: 'isoOverview',
        worldStart: [-hw, 0, -hl],
        worldEnd: [hw, totalHeightM, hl],
        params: { bldgW: sw, bldgL: sl, floors: nonRoofStoreys.length, floorH: 3.4 },
        promptLines: [`Command: MEASUREGEOM`, `GFA: ${gfa} m²`],
      });
    }

    push({
      phase:
        stageId === 9
          ? `02 · Bóc tách ${bundle.budget?.totalBoqLines || (bundle.budget?.boqLines || []).length || 0} dòng BOQ từ IFC4`
          : stageId === 10
            ? '02 · Đóng gói bản vẽ A3, DXF, IFC4 & XLSX'
            : '02 · Đối chiếu Mode 1 & Mode 2',
      toolId: 'dimension',
      commandName: stageId === 9 ? 'IFC_QTO' : 'DIMENSION',
      op: 'addElevationDimensions',
      layer: 'A-ANNO',
      durationMs: 1900,
      cameraPreset: 'isoFront',
      worldStart: [hw + 0.6, 0, hl],
      worldEnd: [hw + 0.6, totalHeightM, hl],
      params: { totalHeightMm: mm(totalHeightM), widthMm: mm(sw) },
      dimOverlay: {
        from: [hw + 0.7, 0, hl],
        to: [hw + 0.7, totalHeightM, hl],
        label: stageId === 9 ? `${bundle.budget?.totalBoqLines || 0} dòng BOQ · ${(boqM / 1000).toFixed(2)} tỷ` : `${gfa} m² GFA`,
      },
      promptLines: [
        stageId === 9 ? 'Command: QUANTITY_TAKEOFF [IFC4]' : 'Command: PUBLISH_PACKAGE',
        `Mode 2 BOQ: ${(boqM / 1000).toFixed(2)} tỷ · Mode 1 (m²): ${(quickM / 1000).toFixed(2)} tỷ`,
      ],
    });

    push({
      phase: '03 · Hoàn tất kiểm tra',
      toolId: 'properties',
      commandName: stageId === 10 ? 'EXPORT_ALL' : 'PROPERTIES',
      op: 'inspectOrbit',
      layer: 'A-ANNO',
      durationMs: 1500,
      cameraPreset: 'isoFinal',
      worldStart: [0, totalHeightM * 0.5, 0],
      worldEnd: [0, totalHeightM * 0.5, 0],
      params: {},
      promptLines: [
        `Command: ${stageId === 10 ? 'EXPORT [IFC4 + GLB + DXF + PDF]' : 'SYNC_COMPLETE'}`,
        'Dữ liệu thật từ AI Architect đã sẵn sàng.',
      ],
    });
  }

  const totalDurationMs = cmds.reduce((sum, c) => sum + (c.durationMs || 1500), 0);
  const plan = {
    hash,
    stageId,
    commands: cmds,
    totalDurationMs,
    fromCache: false,
    source: 'server-bundle',
    projectCode: bundle.project?.projectCode || bundle.project?.id || '',
  };
  cfPlanCache.set(hash, plan);
  return plan;
}
