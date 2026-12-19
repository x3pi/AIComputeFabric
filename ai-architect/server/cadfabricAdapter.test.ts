import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

test('buildCadFabricPresentationBundle uses mtime+size cache and buildCadFabricDeltaPatch omits heavy asset arrays', async () => {
  const prevRoot = process.env.AI_ARCHITECT_PROJECTS_ROOT;
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'aa_adapter_cache_'));
  process.env.AI_ARCHITECT_PROJECTS_ROOT = tmpRoot;
  try {
    const { buildCadFabricDeltaPatch, buildCadFabricPresentationBundle } = await import('./cadfabricAdapter.ts');
    const pid = 'aa-cache-test-01';
    const revDir = path.join(tmpRoot, pid, 'revisions', 'rev1');
    fs.mkdirSync(revDir, { recursive: true });
    const specPath = path.join(revDir, 'design_spec.json');
    const baseSpec = {
      project_id: pid,
      name: 'Cache Test House',
      schema_stage: 'CONCEPT_SEED',
      site: { width_mm: 5000, depth_mm: 16000 },
      storeys: [
        { id: 'F1', name: 'Tầng 1', elevation_mm: 0, height_mm: 3600 },
        { id: 'F2', name: 'Tầng 2', elevation_mm: 3600, height_mm: 3300 },
      ],
      spaces: [],
      walls: [],
      openings: [],
    };
    fs.writeFileSync(specPath, JSON.stringify(baseSpec), 'utf8');

    const b1 = buildCadFabricPresentationBundle(pid, 'rev1');
    assert.ok(b1 && b1.ok);
    assert.equal(b1.project.name, 'Cache Test House');

    // Second call with unchanged mtime/size hits cache and returns same reference
    const b2 = buildCadFabricPresentationBundle(pid, 'rev1');
    assert.strictEqual(b1, b2);

    // Mutate spec -> cache invalidates immediately
    const updatedSpec = { ...baseSpec, name: 'Cache Test House Updated Name' };
    fs.writeFileSync(specPath, JSON.stringify(updatedSpec), 'utf8');
    const b3 = buildCadFabricPresentationBundle(pid, 'rev1');
    assert.notStrictEqual(b2, b3);
    assert.equal(b3.project.name, 'Cache Test House Updated Name');

    // Delta patch omits heavy deliverable/drawing arrays while keeping cadModel/budget/project
    const patch = buildCadFabricDeltaPatch(pid, 'rev1');
    assert.ok(patch && patch.isDeltaPatch === true);
    assert.equal(patch.project.name, 'Cache Test House Updated Name');
    assert.ok(patch.cadModel);
    assert.ok(patch.budget);
    assert.equal((patch as any).assets, undefined);
  } finally {
    if (prevRoot === undefined) {
      delete process.env.AI_ARCHITECT_PROJECTS_ROOT;
    } else {
      process.env.AI_ARCHITECT_PROJECTS_ROOT = prevRoot;
    }
    fs.rmSync(tmpRoot, { recursive: true, force: true });
  }
});
