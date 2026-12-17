import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildPlanarGraphFromWalls,
  reconcileRoomsFromPlanarFaces,
} from '../src/floorplan/planarGraphEngine.js';
import { DecoupledAssetInstancer } from '../src/studio/decoupledAssetInstancer.js';

test('PlanarGraphEngine extracts closed rooms, splits diagonal walls, and builds miter footprints', () => {
  // 5m x 10m rectangle split into 2 rooms by a horizontal wall at y=4, then split again by a diagonal wall
  const baseWalls = [
    { id: 'w1', x1: 0, y1: 0, x2: 5, y2: 0, thickness: 0.22, isExterior: true },
    { id: 'w2', x1: 5, y1: 0, x2: 5, y2: 10, thickness: 0.22, isExterior: true },
    { id: 'w3', x1: 0, y1: 10, x2: 5, y2: 10, thickness: 0.22, isExterior: true },
    { id: 'w4', x1: 0, y1: 0, x2: 0, y2: 10, thickness: 0.22, isExterior: true },
    { id: 'w5', x1: 0, y1: 4, x2: 5, y2: 4, thickness: 0.11, isExterior: false },
  ];

  const g1 = buildPlanarGraphFromWalls(baseWalls);
  assert.equal(g1.faces.length, 2);
  assert.equal(g1.wallFootprints.length, g1.edges.length);
  assert.ok(g1.stats.elapsedMs < 25);

  const existingRooms = [
    { id: 'rm_rear', name: 'Bếp', kind: 'kitchen', x: 0, y: 0, w: 5, h: 4 },
    { id: 'rm_front', name: 'Phòng khách', kind: 'living', x: 0, y: 4, w: 5, h: 6 },
  ];

  // Add diagonal wall splitting the front room (0,4)->(5,10)
  const g2 = buildPlanarGraphFromWalls([
    ...baseWalls,
    { id: 'w_diag', x1: 0, y1: 4, x2: 5, y2: 10, thickness: 0.11, isExterior: false },
  ]);
  assert.equal(g2.faces.length, 3);
  const totalArea = g2.faces.reduce((s, f) => s + f.area, 0);
  assert.ok(Math.abs(totalArea - 50) < 0.05);

  const reconciled = reconcileRoomsFromPlanarFaces(g2.faces, existingRooms, 1);
  assert.equal(reconciled.length, 3);
  assert.ok(reconciled.some((r) => r.id === 'rm_rear'));
  assert.ok(reconciled.some((r) => r.polygon.length === 3)); // triangular half from diagonal split
});

test('PlanarGraphEngine supports L-shaped boundary without rectangular fallback', () => {
  const lWalls = [
    { id: 'l1', x1: 0, y1: 0, x2: 6, y2: 0, thickness: 0.22, isExterior: true },
    { id: 'l2', x1: 6, y1: 0, x2: 6, y2: 3, thickness: 0.22, isExterior: true },
    { id: 'l3', x1: 6, y1: 3, x2: 3, y2: 3, thickness: 0.22, isExterior: true },
    { id: 'l4', x1: 3, y1: 3, x2: 3, y2: 7, thickness: 0.22, isExterior: true },
    { id: 'l5', x1: 3, y1: 7, x2: 0, y2: 7, thickness: 0.22, isExterior: true },
    { id: 'l6', x1: 0, y1: 7, x2: 0, y2: 0, thickness: 0.22, isExterior: true },
  ];
  const g = buildPlanarGraphFromWalls(lWalls);
  assert.equal(g.faces.length, 1);
  assert.equal(g.faces[0].polygon.length, 6);
  // True L area: 6*3 + 3*4 = 30 m2
  assert.ok(Math.abs(g.faces[0].area - 30) < 0.05);
});

test('DecoupledAssetInstancer batches 100 instances into 4 InstancedMesh drawCalls and exports O(1) patch', async () => {
  const fakeParent = { children: [], add(o) { this.children.push(o); }, remove(o) { this.children = this.children.filter((x) => x !== o); } };
  const instancer = new DecoupledAssetInstancer(fakeParent);
  const assets = ['SOFA_01', 'CHAIR_02', 'BED_03', 'LAMP_04'];
  const instances = Array.from({ length: 100 }, (_, i) => ({
    id: `INST-${i + 1}`,
    asset_id: assets[i % 4],
    position_m: [i % 10, 0, Math.floor(i / 10)],
    rotation_rad: [0, 0, 0],
    scale: [1, 1, 1],
  }));
  const stats = await instancer.loadManifest({
    asset_catalog: Object.fromEntries(assets.map((a) => [a, { asset_id: a, dimensions_mm: [800, 600, 750] }])),
    instances,
  });
  assert.equal(stats.uniqueAssets, 4);
  assert.equal(stats.totalInstances, 100);
  assert.equal(stats.drawCalls, 4);

  const ok = instancer.updateInstanceTransform('INST-1', {
    position_m: [3.2, 0, 4.5],
    rotation_rad: [0, Math.PI / 2, 0],
  });
  assert.equal(ok, true);
  const patch = instancer.exportTransformPatch({ clearDirty: true });
  assert.equal(patch.length, 1);
  assert.deepEqual(patch[0].position_m, [3.2, 0, 4.5]);
  assert.equal(instancer.exportTransformPatch().length, 0);
});
