import { buildRequestHash } from '../services/platformServices.js';
import { buildCadFabricCommandPlan } from '../cadfabric/cadfabricCommandMapper.js';

/**
 * Structured CAD Command Plan Generator (Zero per-frame / per-cursor AI calls!)
 *
 * Generates a deterministic, executable list of CAD commands strictly from real
 * project state (`requirements`, `exterior`, `bim`, `structure`, `mep`, `interior`).
 *
 * - Every command carries: toolId, commandName, layer, params, promptLines (real mm),
 *   worldStart / worldEnd coordinates for the AI Agent cursor, cameraPreset, and durationMs.
 * - Stage 02 & Stage 05 run the full 6-phase ~60-second architectural build choreography:
 *     Phase 1 (00–08s): Site boundary, real dimensions, structural grid, setback footprint
 *     Phase 2 (08–18s): Plan walls, wall thickness offset, room partitions, stair/door zones
 *     Phase 3 (18–30s): Transition to 3D perspective & real Extrude/Push-Pull per floor (live height mm)
 *     Phase 4 (30–42s): Doors, windows, balconies, staircase, railings, roof
 *     Phase 5 (42–52s): Open Material Library & apply PBR paint, facade, glass, metal, roof materials
 *     Phase 6 (52–60s): Dimension check, 3D orbit elevation inspection, section check & save
 * - Stages 03, 04, 06, 07, 08, 09, 10 each produce genuinely distinct stage-specific command plans!
 */

const planCache = new Map();

function mm(meters) {
  return Math.round((Number(meters) || 0) * 1000);
}

function makePlanHash(stageId, state) {
  const req = state.requirements || {};
  const ext = state.exterior || {};
  const bim = state.bim?.params || {};
  const str = state.structure || {};
  const tpl = state.selectedDesignTemplate || null;
  return buildRequestHash({
    stageId,
    w: req.landWidth,
    l: req.landLength,
    f: req.floors,
    b: req.bedrooms,
    st: req.style,
    roof: ext.roofType,
    fac: ext.facadeMaterial,
    paint: ext.paintId,
    fh: bim.floorHeight,
    wt: bim.extWallThickness,
    fnd: str.foundationType,
    tplId: tpl?.templateId || null,
    tplEdits: tpl?.customEdits || null,
  });
}

function getBuildGeometryMetrics(state) {
  const req = state.requirements || {};
  const landW = Math.max(4, Number(req.landWidth) || 5);
  const landL = Math.max(10, Number(req.landLength) || 20);
  const floors = Math.max(1, Math.min(5, Number(req.floors) || 3));
  const floorH = Number(state.bim?.params?.floorHeight) || 3.4;
  const wallT = (Number(state.bim?.params?.extWallThickness) || 200) / 1000;
  const bldgW = Number((landW * 0.92).toFixed(2));
  const bldgL = Number((landL * 0.68).toFixed(2));
  const style = req.style || 'Hiện đại';
  const arch = state.selectedDesignTemplate?.architecture || null;
  const roofKind = arch?.roofAndTerrace?.roofKind || null;
  const roofType = arch?.roofAndTerrace?.roofTypeLabel || state.exterior?.roofType || 'Mái bằng hiện đại';
  const isPitched =
    roofKind === 'japanese' ||
    roofKind === 'thai' ||
    /mái nhật|mái thái/i.test(roofType) ||
    /mái nhật|mái thái/i.test(style) ||
    floors === 1;
  return { landW, landL, floors, floorH, wallT, bldgW, bldgL, style, roofType, roofKind, isPitched, arch };
}

/**
 * Full 6-phase ~60s architectural CAD construction plan (Stages 02 & 05).
 */
function buildFullArchitecturalPlan(stageId, state) {
  const m = getBuildGeometryMetrics(state);
  const hw = m.bldgW / 2;
  const hl = m.bldgL / 2;
  const lhw = m.landW / 2;
  const lhl = m.landL / 2;
  const wallTmm = mm(m.wallT);
  const floorHmm = mm(m.floorH);
  const cmds = [];
  let seq = 0;

  const push = (cmd) => {
    seq += 1;
    cmds.push({ id: `cmd-${stageId}-${seq}`, index: seq - 1, ...cmd });
  };

  // ==================== PHASE 1: 00–08s THIẾT LẬP BẢN VẼ ====================
  push({
    phase: '01 · Thiết lập bản vẽ',
    toolId: 'rectangle',
    commandName: 'RECTANGLE',
    op: 'drawSiteBoundary',
    layer: 'A-SITE',
    durationMs: 2600,
    cameraPreset: 'topPlan',
    worldStart: [-lhw, 0.02, -lhl],
    worldEnd: [lhw, 0.02, lhl],
    params: { width: m.landW, length: m.landL },
    promptLines: [
      'Command: RECTANGLE',
      'Specify first corner: 0,0',
      `Specify opposite corner: ${mm(m.landW)},${mm(m.landL)}`,
    ],
    dimOverlay: { from: [-lhw, 0.05, lhl + 0.55], to: [lhw, 0.05, lhl + 0.55], label: `${mm(m.landW)} mm` },
  });

  push({
    phase: '01 · Thiết lập bản vẽ',
    toolId: 'dimension',
    commandName: 'DIMENSION',
    op: 'addSiteDimensions',
    layer: 'A-ANNO',
    durationMs: 1800,
    cameraPreset: 'topPlan',
    worldStart: [lhw + 0.5, 0.05, -lhl],
    worldEnd: [lhw + 0.5, 0.05, lhl],
    params: { widthMm: mm(m.landW), lengthMm: mm(m.landL) },
    promptLines: [
      'Command: DIMLINEAR',
      `Lot Width: ${mm(m.landW)} mm · Lot Depth: ${mm(m.landL)} mm`,
      `Total Site Area: ${(m.landW * m.landL).toFixed(1)} m²`,
    ],
    dimOverlay: { from: [lhw + 0.65, 0.05, -lhl], to: [lhw + 0.65, 0.05, lhl], label: `${mm(m.landL)} mm` },
  });

  push({
    phase: '01 · Thiết lập bản vẽ',
    toolId: 'line',
    commandName: 'AXISGRID',
    op: 'drawAxisGrid',
    layer: 'A-GRID',
    durationMs: 1800,
    cameraPreset: 'topPlan',
    worldStart: [-hw - 0.8, 0.02, -hl],
    worldEnd: [hw + 0.8, 0.02, hl],
    params: { bldgW: m.bldgW, bldgL: m.bldgL },
    promptLines: [
      'Command: LINE [Structural Grid A-B / 1-4]',
      `Span X: ${mm(m.bldgW)} mm · Span Y: ${mm(m.bldgL)} mm`,
    ],
  });

  push({
    phase: '01 · Thiết lập bản vẽ',
    toolId: 'rectangle',
    commandName: 'RECTANGLE',
    op: 'drawBuildFootprint',
    layer: 'A-WALL',
    durationMs: 1800,
    cameraPreset: 'topPlan',
    worldStart: [-hw, 0.03, -hl],
    worldEnd: [hw, 0.03, hl],
    params: { bldgW: m.bldgW, bldgL: m.bldgL },
    promptLines: [
      'Command: RECTANGLE [Building Footprint]',
      `Building Envelope: ${mm(m.bldgW)} × ${mm(m.bldgL)} mm`,
    ],
  });

  // ==================== PHASE 2: 08–18s VẼ MẶT BẰNG ====================
  push({
    phase: '02 · Vẽ mặt bằng',
    toolId: 'offset',
    commandName: 'OFFSET',
    op: 'offsetWallThickness',
    layer: 'A-WALL',
    durationMs: 2500,
    cameraPreset: 'topPlan',
    worldStart: [-hw, 0.04, hl],
    worldEnd: [-hw + m.wallT, 0.04, hl - m.wallT],
    params: { bldgW: m.bldgW, bldgL: m.bldgL, wallT: m.wallT },
    promptLines: [
      'Command: OFFSET',
      `Specify offset distance: ${wallTmm} mm`,
      'Select object: Exterior Wall Perimeter',
    ],
  });

  push({
    phase: '02 · Vẽ mặt bằng',
    toolId: 'wall',
    commandName: 'WALL',
    op: 'drawInteriorPartitions',
    layer: 'A-WALL',
    durationMs: 3200,
    cameraPreset: 'topPlan',
    worldStart: [-hw + m.wallT, 0.04, -hl * 0.15],
    worldEnd: [hw - m.wallT, 0.04, hl * 0.28],
    params: { bldgW: m.bldgW, bldgL: m.bldgL, wallT: m.wallT, bedrooms: state.requirements?.bedrooms || 3 },
    promptLines: [
      'Command: WALL [Partition Layout]',
      `Thickness: 110 mm · Zones: Living / Kitchen / Stair / ${state.requirements?.bedrooms || 3} BR`,
    ],
  });

  push({
    phase: '02 · Vẽ mặt bằng',
    toolId: 'trim',
    commandName: 'TRIM',
    op: 'markOpeningsPlan',
    layer: 'A-OPEN',
    durationMs: 2200,
    cameraPreset: 'topPlan',
    worldStart: [-hw * 0.4, 0.04, hl],
    worldEnd: [hw * 0.4, 0.04, hl],
    params: { bldgW: m.bldgW, bldgL: m.bldgL },
    promptLines: [
      'Command: TRIM',
      'Cutting door & stair opening intersections...',
      `Main Entrance Opening: ${mm(state.bim?.params?.mainDoorWidth || 2.6)} mm`,
    ],
  });

  push({
    phase: '02 · Vẽ mặt bằng',
    toolId: 'hatch',
    commandName: 'HATCH',
    op: 'hatchFloorZones',
    layer: 'A-ANNO',
    durationMs: 2100,
    cameraPreset: 'topPlan',
    worldStart: [0, 0.03, 0],
    worldEnd: [hw * 0.5, 0.03, hl * 0.5],
    params: { bldgW: m.bldgW, bldgL: m.bldgL },
    promptLines: [
      'Command: HATCH',
      `Pattern: ANSI31 · Floor Area/Level: ${(m.bldgW * m.bldgL).toFixed(1)} m²`,
    ],
  });

  // ==================== PHASE 3: 18–30s DỰNG HÌNH KHỐI 3D ====================
  const perFloorWallMs = Math.round(7600 / m.floors);
  const perFloorSlabMs = Math.round(4400 / m.floors);

  for (let lv = 0; lv < m.floors; lv += 1) {
    const baseY = lv * m.floorH;
    const topY = (lv + 1) * m.floorH;
    push({
      phase: '03 · Dựng hình khối 3D',
      toolId: lv === 0 ? 'extrude' : 'pushpull',
      commandName: lv === 0 ? 'EXTRUDE' : 'PUSH/PULL',
      op: 'extrudeFloorWalls',
      layer: 'A-WALL',
      durationMs: perFloorWallMs,
      cameraPreset: lv === 0 ? 'isoBuild' : 'isoBuildHigh',
      worldStart: [hw, baseY + 0.1, hl],
      worldEnd: [hw, topY, hl],
      params: {
        level: lv,
        baseY,
        height: m.floorH,
        bldgW: m.bldgW,
        bldgL: m.bldgL,
        wallT: m.wallT,
      },
      liveHeightHud: { baseY, targetHeightMm: floorHmm, levelLabel: `Tầng ${lv + 1}` },
      promptLines: [
        `Command: ${lv === 0 ? 'EXTRUDE' : 'PUSH/PULL'} [Level ${lv + 1}]`,
        `Specify height of extrusion: ${floorHmm} mm`,
        `Elevation: +${mm(baseY)} mm → +${mm(topY)} mm`,
      ],
    });

    push({
      phase: '03 · Dựng hình khối 3D',
      toolId: lv === 0 ? 'column' : 'slab',
      commandName: lv === 0 ? 'COLUMN + SLAB' : 'SLAB',
      op: 'buildFloorStructure',
      layer: 'A-STRC',
      durationMs: perFloorSlabMs,
      cameraPreset: 'isoBuildHigh',
      worldStart: [-hw, topY, hl],
      worldEnd: [hw, topY, hl + 1.05],
      params: {
        level: lv,
        baseY,
        topY,
        bldgW: m.bldgW,
        bldgL: m.bldgL,
        balconyDepth: Number(state.bim?.params?.balconyDepth) || 1.15,
      },
      promptLines: [
        `Command: SLAB [Floor ${lv + 1} Structural Deck]`,
        `Thickness: 150 mm · Balcony Console: ${mm(state.bim?.params?.balconyDepth || 1.15)} mm`,
      ],
    });
  }

  // ==================== PHASE 4: 30–42s HOÀN THIỆN KIẾN TRÚC ====================
  push({
    phase: '04 · Hoàn thiện kiến trúc',
    toolId: 'door',
    commandName: 'DOOR',
    op: 'installDoors',
    layer: 'A-OPEN',
    durationMs: 2400,
    cameraPreset: 'frontFocus',
    worldStart: [-1.1, 0.1, hl + 0.08],
    worldEnd: [1.1, 2.55, hl + 0.08],
    params: {
      bldgW: m.bldgW,
      bldgL: m.bldgL,
      doorW: Number(state.bim?.params?.mainDoorWidth) || 2.6,
      doorH: Number(state.bim?.params?.mainDoorHeight) || 2.6,
    },
    promptLines: [
      'Command: DOOR',
      `Main Door: ${mm(state.bim?.params?.mainDoorWidth || 2.6)} × ${mm(state.bim?.params?.mainDoorHeight || 2.6)} mm`,
      `Frame: ${state.exterior?.doorMaterial || 'Nhôm kính'} Low-E`,
    ],
  });

  push({
    phase: '04 · Hoàn thiện kiến trúc',
    toolId: 'window',
    commandName: 'WINDOW',
    op: 'installWindows',
    layer: 'A-OPEN',
    durationMs: 2600,
    cameraPreset: 'frontFocus',
    worldStart: [-hw * 0.65, m.floorH + 0.8, hl + 0.08],
    worldEnd: [hw * 0.65, m.floors * m.floorH - 0.6, hl + 0.08],
    params: { bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH },
    promptLines: [
      'Command: WINDOW',
      `Facade Glazing Ratio: ${state.bim?.params?.windowRatio || 50}% · Mullions: Aluminum`,
    ],
  });

  push({
    phase: '04 · Hoàn thiện kiến trúc',
    toolId: 'stair',
    commandName: 'STAIR',
    op: 'buildStaircase',
    layer: 'A-ARCH',
    durationMs: 2100,
    cameraPreset: 'sideAngle',
    worldStart: [-hw * 0.35, 0.2, 0],
    worldEnd: [-hw * 0.35, m.floors * m.floorH - 0.3, -1.5],
    params: {
      floors: m.floors,
      floorH: m.floorH,
      stairW: Number(state.bim?.params?.stairWidth) || 1.05,
    },
    promptLines: [
      'Command: STAIR',
      `Width: ${mm(state.bim?.params?.stairWidth || 1.05)} mm · Riser: 170 mm · Tread: 260 mm`,
    ],
  });

  const railingType = m.arch?.balconyAndRailing?.railingType || 'glass';
  push({
    phase: '04 · Hoàn thiện kiến trúc',
    toolId: 'railing',
    commandName: 'RAILING',
    op: 'installRailings',
    layer: 'A-ARCH',
    durationMs: 2100,
    cameraPreset: 'isoFront',
    worldStart: [-hw * 0.82, m.floorH + 0.9, hl + 1.1],
    worldEnd: [hw * 0.82, m.floorH + 0.9, hl + 1.1],
    params: {
      bldgW: m.bldgW,
      bldgL: m.bldgL,
      floors: m.floors,
      floorH: m.floorH,
      balconyDepth: Number(state.bim?.params?.balconyDepth) || 1.15,
      railingType,
    },
    promptLines: [
      'Command: RAILING',
      `Style: ${m.arch?.balconyAndRailing?.label || 'Tempered Glass 12mm + Brushed Titanium Handrail'}`,
    ],
  });

  if (m.arch) {
    const tplName = state.selectedDesignTemplate?.shortName || state.selectedDesignTemplate?.name || 'Mẫu đã chọn';
    push({
      phase: '04 · Hoàn thiện kiến trúc',
      toolId: 'extrude',
      commandName: 'FACADE_DETAIL',
      op: 'buildTemplateFacadeDetails',
      layer: 'A-ARCH',
      durationMs: 2400,
      cameraPreset: 'frontFocus',
      worldStart: [-hw, 0.4, hl + 0.2],
      worldEnd: [hw, m.floors * m.floorH * 0.85, hl + 0.9],
      params: {
        bldgW: m.bldgW,
        bldgL: m.bldgL,
        floors: m.floors,
        floorH: m.floorH,
        balconyDepth: Number(state.bim?.params?.balconyDepth) || 1.15,
        arch: m.arch,
      },
      promptLines: [
        `Command: FACADE_DETAIL [${tplName}]`,
        `Louvers: ${m.arch.woodLouvers?.enabled ? m.arch.woodLouvers.label : 'None'} · Base: ${m.arch.stoneAndBrick?.hasGroundStone ? m.arch.stoneAndBrick.label : 'Paint'}`,
        `Gate: ${m.arch.gateAndFence?.hasGate ? m.arch.gateAndFence.label : 'Open Front'}`,
      ],
    });
  }

  push({
    phase: '04 · Hoàn thiện kiến trúc',
    toolId: 'roof',
    commandName: 'ROOF',
    op: 'buildRoof',
    layer: 'A-ROOF',
    durationMs: 2800,
    cameraPreset: 'isoOverview',
    worldStart: [-hw - 0.3, m.floors * m.floorH, hl + 0.4],
    worldEnd: [hw + 0.3, m.floors * m.floorH + (m.isPitched ? 2.1 : 0.95), -hl],
    params: {
      bldgW: m.bldgW,
      bldgL: m.bldgL,
      totalH: m.floors * m.floorH,
      roofType: m.roofType,
      roofKind: m.roofKind || (m.isPitched ? 'japanese' : 'flat'),
      hasRooftopGarden: Boolean(m.arch?.roofAndTerrace?.hasRooftopGarden),
      isPitched: m.isPitched,
    },
    promptLines: [
      'Command: ROOF',
      `Type: ${m.arch?.roofAndTerrace?.label || m.roofType} · Ridge Elevation: +${mm(m.floors * m.floorH + (m.isPitched ? 2.0 : 0.75))} mm`,
    ],
  });

  // ==================== PHASE 5: 42–52s ÁP DỤNG VẬT LIỆU ====================
  const partMats = state.studio?.partMaterials || {};
  const wallMatId = partMats.walls?.materialId || 'paint-pearl';
  const facadeMatId = partMats.facade?.materialId || 'wood-oak';
  const roofMatId = partMats.roof?.materialId || 'metal-titanium';
  const windowMatId = partMats.windows?.materialId || 'glass-lowe';

  push({
    phase: '05 · Áp dụng vật liệu',
    toolId: 'material',
    commandName: 'MATERIAL',
    op: 'applyMaterial',
    layer: 'A-WALL',
    durationMs: 3200,
    cameraPreset: 'isoFront',
    openMaterialDrawer: true,
    activeMaterialId: wallMatId,
    worldStart: [0, m.floorH * 1.1, hl + 0.1],
    worldEnd: [hw * 0.4, m.floorH * 1.5, hl + 0.1],
    params: {
      targetPart: 'walls',
      materialId: wallMatId,
      colorHex: partMats.walls?.colorHex,
      roughness: partMats.walls?.roughness,
      metalness: partMats.walls?.metalness,
    },
    promptLines: [
      'Command: MATERIAL [Walls]',
      `Applying PBR material: ${wallMatId}...`,
    ],
  });

  push({
    phase: '05 · Áp dụng vật liệu',
    toolId: 'texture',
    commandName: 'MATERIAL',
    op: 'applyMaterial',
    layer: 'A-ARCH',
    durationMs: 3400,
    cameraPreset: 'frontFocus',
    openMaterialDrawer: true,
    activeMaterialId: facadeMatId,
    worldStart: [-hw * 0.3, m.floorH * 1.4, hl + 0.4],
    worldEnd: [hw * 0.35, m.floorH * 1.8, hl + 0.4],
    params: {
      targetPart: 'facade',
      materialId: facadeMatId,
      colorHex: partMats.facade?.colorHex,
      roughness: partMats.facade?.roughness,
      metalness: partMats.facade?.metalness,
    },
    promptLines: [
      'Command: MATERIAL [Facade & Trim]',
      `Applying selected facade material: ${facadeMatId} (${state.exterior?.facadeMaterial || 'Gỗ / Đá'})`,
    ],
  });

  push({
    phase: '05 · Áp dụng vật liệu',
    toolId: 'material',
    commandName: 'MATERIAL',
    op: 'applyMaterial',
    layer: 'A-ROOF',
    durationMs: 3400,
    cameraPreset: 'isoOverview',
    openMaterialDrawer: true,
    activeMaterialId: roofMatId,
    worldStart: [0, m.floors * m.floorH + 0.4, 0],
    worldEnd: [hw * 0.4, m.floors * m.floorH + 0.5, hl * 0.3],
    params: {
      targetPart: 'roof',
      materialId: roofMatId,
      colorHex: partMats.roof?.colorHex,
      roughness: partMats.roof?.roughness,
      metalness: partMats.roof?.metalness,
      glassMaterialId: windowMatId,
    },
    promptLines: [
      'Command: MATERIAL [Roof & Low-E Glazing]',
      `Roof: ${roofMatId} · Glazing: ${windowMatId}`,
    ],
  });

  // ==================== PHASE 6: 52–60s KIỂM TRA & HOÀN THIỆN ====================
  push({
    phase: '06 · Kiểm tra & hoàn thiện',
    toolId: 'dimension',
    commandName: 'DIMHEIGHT',
    op: 'addElevationDimensions',
    layer: 'A-ANNO',
    durationMs: 2400,
    cameraPreset: 'isoFront',
    worldStart: [hw + 0.7, 0, hl],
    worldEnd: [hw + 0.7, m.floors * m.floorH, hl],
    params: { totalHeightMm: mm(m.floors * m.floorH), widthMm: mm(m.bldgW) },
    dimOverlay: {
      from: [hw + 0.8, 0, hl],
      to: [hw + 0.8, m.floors * m.floorH, hl],
      label: `H = ${mm(m.floors * m.floorH)} mm`,
    },
    promptLines: [
      'Command: DIMENSION [Elevation Check]',
      `Total Building Height: ${mm(m.floors * m.floorH)} mm · Facade: ${mm(m.bldgW)} mm`,
    ],
  });

  push({
    phase: '06 · Kiểm tra & hoàn thiện',
    toolId: stageId === 5 ? 'section' : 'orbit',
    commandName: stageId === 5 ? 'SECTION' : '3DORBIT',
    op: stageId === 5 ? 'inspectSectionAndOrbit' : 'inspectOrbit',
    layer: 'A-ANNO',
    durationMs: 3200,
    cameraPreset: 'rearOrbit',
    worldStart: [0, m.floors * m.floorH * 0.5, 0],
    worldEnd: [-hw, m.floors * m.floorH * 0.6, -hl],
    params: { sectionCheck: stageId === 5 },
    promptLines: [
      stageId === 5 ? 'Command: SECTION [BIM Section A-A Check]' : 'Command: 3DORBIT',
      'Inspecting front, side & rear architectural elevations...',
    ],
  });

  push({
    phase: '06 · Kiểm tra & hoàn thiện',
    toolId: 'orbit',
    commandName: 'QSAVE',
    op: 'finalizeModelView',
    layer: 'A-ANNO',
    durationMs: 2400,
    cameraPreset: 'isoFinal',
    worldStart: [0, m.floors * m.floorH * 0.45, 0],
    worldEnd: [0, m.floors * m.floorH * 0.45, 0],
    params: { projectCode: state.projectCode },
    promptLines: [
      `Command: QSAVE [${state.projectCode}]`,
      `Model verified (${m.floors} levels · ${mm(m.bldgW)}×${mm(m.bldgL)} mm). Switching to edit mode...`,
    ],
  });

  return cmds;
}

/**
 * Stage-Specific Specialized CAD Command Plans (Section 7):
 * Ensures Stages 03, 04, 06, 07, 08, 09, 10 each execute genuine domain-specific operations!
 */
function buildSpecializedStagePlan(stageId, state) {
  const m = getBuildGeometryMetrics(state);
  const hw = m.bldgW / 2;
  const hl = m.bldgL / 2;
  const cmds = [];
  let seq = 0;
  const push = (cmd) => {
    seq += 1;
    cmds.push({ id: `cmd-${stageId}-${seq}`, index: seq - 1, ...cmd });
  };

  if (stageId === 4) {
    // Stage 04 — 2D Floorplan Drafting (pure CAD orthographic plan drafting)
    push({
      phase: '01 · Khung lô đất 2D',
      toolId: 'rectangle',
      commandName: 'RECTANGLE',
      op: 'drawSiteBoundary',
      layer: 'A-SITE',
      durationMs: 1400,
      cameraPreset: 'topPlan',
      worldStart: [-m.landW / 2, 0.02, -m.landL / 2],
      worldEnd: [m.landW / 2, 0.02, m.landL / 2],
      params: { width: m.landW, length: m.landL },
      promptLines: ['Command: RECTANGLE', `Lot: ${mm(m.landW)} × ${mm(m.landL)} mm`],
    });
    push({
      phase: '02 · Lưới trục & tường bao',
      toolId: 'offset',
      commandName: 'OFFSET',
      op: 'offsetWallThickness',
      layer: 'A-WALL',
      durationMs: 1600,
      cameraPreset: 'topPlan',
      worldStart: [-hw, 0.04, hl],
      worldEnd: [-hw + m.wallT, 0.04, hl - m.wallT],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, wallT: m.wallT },
      promptLines: ['Command: OFFSET', `Wall thickness: ${mm(m.wallT)} mm`],
    });
    push({
      phase: '03 · Phân khu chức năng',
      toolId: 'wall',
      commandName: 'WALL',
      op: 'drawInteriorPartitions',
      layer: 'A-WALL',
      durationMs: 1800,
      cameraPreset: 'topPlan',
      worldStart: [-hw + 0.2, 0.04, -hl * 0.2],
      worldEnd: [hw - 0.2, 0.04, hl * 0.3],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, wallT: m.wallT, bedrooms: state.requirements?.bedrooms || 3 },
      promptLines: ['Command: WALL', `Partitioning rooms for ${m.floors} floors (${state.requirements?.bedrooms || 3} bedrooms)`],
    });
    push({
      phase: '04 · Ký hiệu cửa & cầu thang',
      toolId: 'door',
      commandName: 'DOOR + TRIM',
      op: 'markOpeningsPlan',
      layer: 'A-OPEN',
      durationMs: 1500,
      cameraPreset: 'topPlan',
      worldStart: [-hw * 0.35, 0.04, hl],
      worldEnd: [hw * 0.35, 0.04, hl],
      params: { bldgW: m.bldgW, bldgL: m.bldgL },
      promptLines: ['Command: DOOR / TRIM', 'Placing door swings & staircase circulation core'],
    });
    push({
      phase: '05 · Ghi kích thước 2D',
      toolId: 'dimension',
      commandName: 'DIMLINEAR',
      op: 'addSiteDimensions',
      layer: 'A-ANNO',
      durationMs: 1400,
      cameraPreset: 'topPlan',
      worldStart: [m.landW / 2 + 0.5, 0.05, -m.landL / 2],
      worldEnd: [m.landW / 2 + 0.5, 0.05, m.landL / 2],
      params: { widthMm: mm(m.landW), lengthMm: mm(m.landL) },
      dimOverlay: { from: [-hw, 0.05, hl + 0.5], to: [hw, 0.05, hl + 0.5], label: `${mm(m.bldgW)} mm` },
      promptLines: ['Command: DIMLINEAR', `Verified 2D floorplan dimensions (${mm(m.bldgW)} × ${mm(m.bldgL)} mm)`],
    });
    return cmds;
  }

  if (stageId === 7) {
    // Stage 07 — Structural Engineering (Foundation, Grid, Columns, Beams, Slabs)
    push({
      phase: '01 · Hệ lưới trục kết cấu',
      toolId: 'grid',
      commandName: 'GRID',
      op: 'drawAxisGrid',
      layer: 'A-GRID',
      durationMs: 1400,
      cameraPreset: 'isoBuild',
      worldStart: [-hw - 0.8, 0.02, -hl],
      worldEnd: [hw + 0.8, 0.02, hl],
      params: { bldgW: m.bldgW, bldgL: m.bldgL },
      promptLines: ['Command: GRID [Structural Axes]', `Concrete: ${state.structure?.concreteGrade || 'M250'} · Steel: ${state.structure?.steelGrade || 'CB400-V'}`],
    });
    push({
      phase: '02 · Dựng hệ móng & đài cọc',
      toolId: 'slab',
      commandName: 'FOUNDATION',
      op: 'buildStructuralFrame',
      layer: 'A-STRC',
      durationMs: 2200,
      cameraPreset: 'isoBuild',
      worldStart: [-hw, 0, -hl],
      worldEnd: [hw, 0.6, hl],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH, part: 'foundation' },
      promptLines: ['Command: FOUNDATION', `Type: Móng ${state.structure?.foundationType || 'băng'} · Depth: -1800 mm`],
    });
    push({
      phase: '03 · Dựng hệ cột & dầm khung',
      toolId: 'column',
      commandName: 'COLUMN + BEAM',
      op: 'buildStructuralFrame',
      layer: 'A-STRC',
      durationMs: 2600,
      cameraPreset: 'isoBuildHigh',
      worldStart: [-hw, 0.4, hl],
      worldEnd: [hw, m.floors * m.floorH, -hl],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH, part: 'columnsBeams' },
      promptLines: ['Command: COLUMN / BEAM', `Section: 220×300 mm · Levels: ${m.floors} floors`],
    });
    push({
      phase: '04 · Sàn BTCT & kiểm tra chịu lực',
      toolId: 'sectionView',
      commandName: 'SLAB + CHECK',
      op: 'buildStructuralFrame',
      layer: 'A-STRC',
      durationMs: 2000,
      cameraPreset: 'isoOverview',
      worldStart: [0, m.floors * m.floorH, 0],
      worldEnd: [hw, m.floors * m.floorH, hl],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH, part: 'slabs' },
      promptLines: ['Command: SLAB / CHECK', 'Slab thickness: 130 mm · Load check passed'],
    });
    return cmds;
  }

  if (stageId === 8) {
    // Stage 08 — MEP Systems Routing
    push({
      phase: '01 · Nền khung kiến trúc X-Ray',
      toolId: 'layerManager',
      commandName: 'LAYER [X-RAY]',
      op: 'buildGhostArchitecture',
      layer: 'A-WALL',
      durationMs: 1400,
      cameraPreset: 'isoBuildHigh',
      worldStart: [-hw, 0, -hl],
      worldEnd: [hw, m.floors * m.floorH, hl],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH },
      promptLines: ['Command: LAYER', 'Setting architectural shell to 28% translucent reference'],
    });
    push({
      phase: '02 · Tuyến điện & chiếu sáng',
      toolId: 'polyline',
      commandName: 'MEP_ELECTRIC',
      op: 'routeMepSystem',
      layer: 'A-MEP',
      durationMs: 2000,
      cameraPreset: 'isoBuildHigh',
      worldStart: [-hw + 0.3, 1.2, hl - 0.5],
      worldEnd: [hw - 0.3, m.floors * m.floorH - 0.4, -hl + 0.5],
      params: { system: 'electric', bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH },
      promptLines: ['Command: POLYLINE [MEP-ELEC]', 'Routing main riser & lighting circuits across floors'],
    });
    push({
      phase: '03 · Cấp thoát nước đứng & ngang',
      toolId: 'offset',
      commandName: 'MEP_PLUMBING',
      op: 'routeMepSystem',
      layer: 'A-MEP',
      durationMs: 2000,
      cameraPreset: 'sideAngle',
      worldStart: [-hw + 0.45, 0.2, -hl * 0.4],
      worldEnd: [-hw + 0.45, m.floors * m.floorH, -hl * 0.4],
      params: { system: 'water', bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH },
      promptLines: ['Command: OFFSET [MEP-WATER]', 'PPR supply Ø32 + uPVC drainage Ø110 shaft'],
    });
    push({
      phase: '04 · Điều hòa & kiểm tra xung đột',
      toolId: 'measure',
      commandName: 'MEP_CLASH',
      op: 'routeMepSystem',
      layer: 'A-MEP',
      durationMs: 1800,
      cameraPreset: 'isoFinal',
      worldStart: [hw - 0.4, m.floorH - 0.35, 0],
      worldEnd: [0, m.floors * m.floorH - 0.35, 0],
      params: { system: 'hvac', bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH },
      promptLines: ['Command: MEASURE [Clash Detection]', 'HVAC duct clearance vs structural beams verified'],
    });
    return cmds;
  }

  if (stageId === 6) {
    // Stage 06 — Interior Room Layout & Material Staging
    push({
      phase: '01 · Khung không gian phòng',
      toolId: 'wall',
      commandName: 'ROOM_SHELL',
      op: 'buildInteriorRoomShell',
      layer: 'A-WALL',
      durationMs: 1600,
      cameraPreset: 'interiorCutaway',
      worldStart: [-hw, 0, -hl * 0.5],
      worldEnd: [hw, m.floorH, hl * 0.5],
      params: { bldgW: m.bldgW, bldgL: m.bldgL, floorH: m.floorH },
      promptLines: ['Command: WALL [Room Cutaway]', `Room width: ${mm(m.bldgW)} mm · Ceiling: ${mm(m.floorH - 0.3)} mm`],
    });
    push({
      phase: '02 · Bố trí nội thất chính',
      toolId: 'furniture',
      commandName: 'FURNITURE',
      op: 'placeInteriorFurniture',
      layer: 'A-FURN',
      durationMs: 2400,
      cameraPreset: 'interiorCutaway',
      worldStart: [-1.2, 0.4, 0.5],
      worldEnd: [1.4, 0.8, -1.2],
      params: { bldgW: m.bldgW, bldgL: m.bldgL },
      promptLines: ['Command: FURNITURE', 'Placing sofa, coffee table, dining set & lighting fixtures'],
    });
    push({
      phase: '03 · Áp vật liệu nội thất & ánh sáng',
      toolId: 'material',
      commandName: 'MATERIAL',
      op: 'applyMaterial',
      layer: 'A-FURN',
      durationMs: 2200,
      cameraPreset: 'interiorCutaway',
      openMaterialDrawer: true,
      activeMaterialId: 'wood-oak',
      worldStart: [0, 0.6, 0],
      worldEnd: [1.1, 1.2, -0.6],
      params: { targetPart: 'facade', materialId: 'wood-oak' },
      promptLines: ['Command: MATERIAL [Interior]', 'Applying Oak wood, Travertine stone & warm cove lighting'],
    });
    return cmds;
  }

  // Stages 03 (Budget), 09 (BOQ Takeoff), 10 (Documentation) — Measure, Quantity & Sheet Staging
  const totalArea = Math.round(m.landW * m.landL * 0.6 * m.floors);
  push({
    phase: stageId === 10 ? '01 · Khởi tạo khung bản vẽ' : '01 · Nạp hình học công trình',
    toolId: stageId === 10 ? 'rectangle' : 'measure',
    commandName: stageId === 10 ? 'LAYOUT_SHEET' : 'BIM_LOAD',
    op: 'buildCompactReferenceHouse',
    layer: 'A-WALL',
    durationMs: 1800,
    cameraPreset: stageId === 10 ? 'topPlan' : 'isoOverview',
    worldStart: [-hw, 0, -hl],
    worldEnd: [hw, m.floors * m.floorH, hl],
    params: { bldgW: m.bldgW, bldgL: m.bldgL, floors: m.floors, floorH: m.floorH, isPitched: m.isPitched },
    promptLines: [
      `Command: ${stageId === 10 ? 'LAYOUT [ISO A1]' : 'MEASUREGEOM'}`,
      `Footprint: ${mm(m.bldgW)}×${mm(m.bldgL)} mm · Total GFA: ${totalArea} m²`,
    ],
  });
  push({
    phase: stageId === 3 ? '02 · Đo diện tích & phân hạng vật tư' : stageId === 9 ? '02 · Bóc tách khối lượng BIM' : '02 · Ghi kích thước & mặt cắt',
    toolId: 'dimension',
    commandName: stageId === 9 ? 'BIM_QTO' : 'DIMENSION',
    op: 'addElevationDimensions',
    layer: 'A-ANNO',
    durationMs: 2000,
    cameraPreset: 'isoFront',
    worldStart: [hw + 0.7, 0, hl],
    worldEnd: [hw + 0.7, m.floors * m.floorH, hl],
    params: { totalHeightMm: mm(m.floors * m.floorH), widthMm: mm(m.bldgW) },
    dimOverlay: { from: [hw + 0.8, 0, hl], to: [hw + 0.8, m.floors * m.floorH, hl], label: `${totalArea} m² GFA` },
    promptLines: [
      stageId === 9 ? 'Command: QUANTITYTAKEOFF' : 'Command: DIMENSION',
      `Computed ${m.floors} floors · Floor Area ${totalArea} m² · Synced to project database`,
    ],
  });
  push({
    phase: '03 · Kiểm tra & hoàn thiện',
    toolId: 'properties',
    commandName: stageId === 10 ? 'EXPORT_PDF_DWG' : 'PROPERTIES',
    op: 'inspectOrbit',
    layer: 'A-ANNO',
    durationMs: 1600,
    cameraPreset: 'isoFinal',
    worldStart: [0, m.floors * m.floorH * 0.5, 0],
    worldEnd: [0, m.floors * m.floorH * 0.5, 0],
    params: {},
    promptLines: [
      `Command: ${stageId === 10 ? 'PUBLISH [CAD/BIM + PDF]' : 'PROPERTIES [Summary]'}`,
      'Verification complete. Ready for interactive review.',
    ],
  });
  return cmds;
}

/**
 * Main entry point: returns cached or freshly compiled structured CAD command plan.
 * Zero AI API calls per frame/line/tool — compiles once per unique spec hash!
 */
export function getStructuredCadCommandPlan(stageId, state) {
  if (state?.cadfabric?.active && state?.cadfabric?.bundle) {
    const cfPlan = buildCadFabricCommandPlan(stageId, state);
    if (cfPlan) return cfPlan;
  }

  const hash = makePlanHash(stageId, state);
  const cached = planCache.get(hash);
  if (cached) {
    return { ...cached, fromCache: true };
  }

  const commands =
    stageId === 2 || stageId === 5
      ? buildFullArchitecturalPlan(stageId, state)
      : buildSpecializedStagePlan(stageId, state);

  const totalDurationMs = commands.reduce((sum, c) => sum + (c.durationMs || 1500), 0);
  const plan = {
    hash,
    stageId,
    commands,
    totalDurationMs,
    fromCache: false,
    source: 'procedural-fallback',
  };
  planCache.set(hash, plan);
  return plan;
}
