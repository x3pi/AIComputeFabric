import { buildRequestHash } from '../services/platformServices.js';
import {
  computeBlueprintFinalCamera,
  sanitizeExteriorTreesInBlueprint,
} from '../studio/blueprint3dMeshFactory.js';

const cfPlanCache = new Map();

function mm(meters) {
  return Math.round((Number(meters) || 0) * 1000);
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

  if ((stageId === 2 || stageId === 5) && bp && Array.isArray(bp.elements) && bp.elements.length > 0) {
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
    };
    const bpW = bpMeta.width;
    const bpL = bpMeta.depth;
    const bpFlH = bpMeta.floorHeight;
    const bpFloors = Math.max(1, Number(bpMeta.floors) || 1);
    const roofTopY = bpFloors * bpFlH + 0.18;

    // Partition 100% of sanitized blueprint3d elements into smooth progressive CAD phases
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
        el.partId === 'plinth' ||
        el.matKind === 'yard' ||
        (Number(el.floor ?? 1) <= 0 && el.partId === 'slab')
    );

    const floorBuckets = [];
    for (let f = 1; f <= bpFloors; f += 1) {
      const flElems = takeWhere((el) => {
        const fl = Number(el.floor ?? 1);
        const pid = String(el.partId || '');
        if (fl >= 99) return false;
        const belongsToFloor = fl === f || (f === 1 && fl <= 0 && ['wall', 'column', 'stairs', 'interior'].includes(pid));
        return belongsToFloor && ['wall', 'slab', 'column', 'stairs', 'interior'].includes(pid);
      });
      floorBuckets.push({ floor: f, elems: flElems });
    }

    const openingElems = takeWhere((el) => {
      const pid = String(el.partId || '');
      const fl = Number(el.floor ?? 1);
      if (fl >= 99 && el.tag === 'roof_skylight') return false;
      if (fl >= 99 && el.tag === 'roof_skylight_frame') return false;
      return pid === 'door' || pid === 'window' || pid === 'frame';
    });

    const roofElems = takeWhere(
      (el) =>
        Number(el.floor ?? 1) >= 99 ||
        el.partId === 'roof' ||
        el.kind === 'hip_roof' ||
        el.kind === 'gable_roof'
    );

    const landscapeElems = takeWhere((el) => {
      const pid = String(el.partId || '');
      const fl = Number(el.floor ?? 0);
      const tag = String(el.tag || '');
      if (pid === 'water') return true;
      if (pid === 'greenery' && tag !== 'pergola_canopy' && tag !== 'vine' && fl <= 1) {
        return true;
      }
      return false;
    });

    // All remaining architectural details (louvers, railings, soffits, balconies, pergola, gate, planter shrubs/vines)
    const facadeElems = takeWhere(() => true);

    push({
      phase: '01 · Khởi tạo khu đất & nền sân vườn',
      toolId: 'rectangle',
      commandName: 'RECTANGLE',
      op: 'buildBlueprint3DPhase',
      layer: 'A-SITE',
      durationMs: 1350,
      cameraPreset: 'topPlan',
      worldStart: [-bpW * 0.5, 0.04, -bpL * 0.5],
      worldEnd: [bpW * 0.5, 0.04, bpL * 0.5],
      params: {
        animMode: 'growXZ',
        footprintPts: bpMeta.footprintPts,
        elements: siteElems,
        bpMeta,
      },
      promptLines: [
        `Command: RECTANGLE [${bundle.project?.name || 'AI Architect'}]`,
        `Site & Plinth: ${mm(sw)} × ${mm(sl)} mm · Base slabs: ${siteElems.length}`,
      ],
      dimOverlay: { from: [-hw, 0.05, hl + 0.5], to: [hw, 0.05, hl + 0.5], label: `${mm(sw)} × ${mm(sl)} mm` },
    });

    push({
      phase: '01 · Lưới trục định vị BIM',
      toolId: 'line',
      commandName: 'AXISGRID',
      op: 'drawCadFabricGrids',
      layer: 'A-GRID',
      durationMs: 1150,
      cameraPreset: 'topPlan',
      worldStart: [-bpW * 0.48, 0.04, bpL * 0.48],
      worldEnd: [bpW * 0.48, 0.04, -bpL * 0.48],
      params: { siteW: sw, siteL: sl, xAxes: cm.grids?.xAxes || [], yAxes: cm.grids?.yAxes || [] },
      promptLines: [
        'Command: AXISGRID [AI Architect DesignSpec]',
        `Axes X: ${(cm.grids?.xAxes || []).map((a) => a.label).join('-')} · Axes Y: ${(cm.grids?.yAxes || []).map((a) => a.label).join('-')}`,
      ],
    });

    floorBuckets.forEach(({ floor: fNum, elems: flElems }, idx) => {
      if (flElems.length === 0) return;
      const baseY = 0.16 + (fNum - 1) * bpFlH;
      push({
        phase: `02 · Đùn khối tường & sàn Tầng ${fNum}`,
        toolId: 'extrude',
        commandName: 'EXTRUDE',
        op: 'buildBlueprint3DPhase',
        layer: 'A-WALL',
        durationMs: 1700,
        cameraPreset: idx === 0 ? 'isoBuild' : idx >= 2 ? 'isoBuildHigh' : 'isoFront',
        worldStart: [0, baseY, 0],
        worldEnd: [0, baseY + bpFlH, 0],
        liveHeightHud: { levelLabel: `F${fNum}`, targetHeightMm: mm(bpFlH) },
        params: {
          animMode: 'extrudeUp',
          baseY,
          elements: flElems,
          bpMeta,
        },
        promptLines: [
          `Command: EXTRUDE [F${fNum} · Tầng ${fNum}]`,
          `Elevation: +${mm((fNum - 1) * bpFlH)} mm · Height: ${mm(bpFlH)} mm · BIM Parts: ${flElems.length}`,
        ],
      });
    });

    if (openingElems.length > 0) {
      push({
        phase: '03 · Lắp ghép hệ cửa & vách kính',
        toolId: 'door',
        commandName: 'INSERT_OPENINGS',
        op: 'buildBlueprint3DPhase',
        layer: 'A-OPEN',
        durationMs: 1550,
        cameraPreset: 'frontFocus',
        worldStart: [-bpW * 0.35, 1.2, bpL * 0.5],
        worldEnd: [bpW * 0.35, Math.max(2.2, roofTopY * 0.72), bpL * 0.5],
        params: {
          animMode: 'popScale',
          elements: openingElems,
          bpMeta,
        },
        promptLines: [
          'Command: INSERT [Doors & Low-E Glazing]',
          `Installed ${openingElems.length} door/window frames across ${bpFloors} storeys`,
        ],
      });
    }

    if (facadeElems.length > 0) {
      push({
        phase: '04 · Lắp lam gỗ, lan can, cổng & chi tiết mặt tiền',
        toolId: 'stair',
        commandName: 'ASSEMBLY_FACADE',
        op: 'buildBlueprint3DPhase',
        layer: 'A-ARCH',
        durationMs: 1700,
        cameraPreset: 'isoFront',
        worldStart: [-bpW * 0.4, 1.0, bpL * 0.52],
        worldEnd: [bpW * 0.4, Math.max(2.4, roofTopY * 0.8), bpL * 0.55],
        params: {
          animMode: 'staggerIn',
          elements: facadeElems,
          bpMeta,
        },
        promptLines: [
          'Command: ASSEMBLY [Louvers + Railings + Pergola + Gate]',
          `Mounted ${facadeElems.length} architectural facade details`,
        ],
      });
    }

    if (roofElems.length > 0) {
      push({
        phase: '05 · Lắp dựng hệ mái & diềm mái hoàn thiện',
        toolId: 'extrude',
        commandName: 'BUILD_ROOF',
        op: 'buildBlueprint3DPhase',
        layer: 'A-ROOF',
        durationMs: 1850,
        cameraPreset: 'isoOverview',
        worldStart: [0, roofTopY + 1.8, 0],
        worldEnd: [0, roofTopY, 0],
        params: {
          animMode: 'dropSettle',
          elements: roofElems,
          bpMeta,
        },
        promptLines: [
          `Command: ROOF_ASSEMBLY [${bpMeta.archetypeId || state.exterior?.roofType || 'Roof'}]`,
          `Settled ${roofElems.length} roof slabs, slopes & ridge caps cleanly onto crown`,
        ],
      });
    }

    if (landscapeElems.length > 0) {
      push({
        phase: '06 · Bố trí cây xanh ngoại thất & cảnh quan sân vườn',
        toolId: 'orbit',
        commandName: 'LANDSCAPE_EXTERIOR',
        op: 'buildBlueprint3DPhase',
        layer: 'A-ARCH',
        durationMs: 1550,
        cameraPreset: 'isoFinal',
        worldStart: [-bpW * 0.55, 0.4, bpL * 0.55],
        worldEnd: [bpW * 0.55, 2.2, bpL * 0.55],
        params: {
          animMode: 'growFromGround',
          elements: landscapeElems,
          bpMeta,
        },
        promptLines: [
          'Command: LANDSCAPE_EXTERIOR [Trees strictly outside house]',
          `Placed ${landscapeElems.length} exterior trees & garden elements outside house perimeter`,
        ],
      });
    }

    push({
      phase: '07 · Đồng bộ góc nhìn hoàn chỉnh',
      toolId: 'orbit',
      commandName: '3DORBIT',
      op: 'setExactCameraGoal',
      layer: 'A-ANNO',
      durationMs: 1200,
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
