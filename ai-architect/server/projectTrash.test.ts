// Run: npx tsx --test server/projectTrash.test.ts
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { ProjectRepository, TRASH_RETENTION_MS } from './projectRepository.ts';

const A = 'a@x.vn';
const B = 'b@x.vn';

function setup() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'aa-trash-'));
  const dataDir = path.join(root, 'data');
  const cfRoot = path.join(root, 'projects');
  fs.mkdirSync(path.join(cfRoot, 'aa-test-1', 'revisions', 'rev1'), { recursive: true });
  fs.writeFileSync(path.join(cfRoot, 'aa-test-1', 'revisions', 'rev1', 'design_spec.json'), '{"x":1}');
  const repo = new ProjectRepository(dataDir);
  const { meta } = repo.createProject(A, { projectTitle: 'Nhà thử', cadfabricProjectId: 'aa-test-1' } as any);
  return { root, dataDir, cfRoot, repo, code: meta.projectCode };
}

test('delete moves project + CAD folder to trash; owner restores everything', () => {
  const { root, dataDir, cfRoot, repo, code } = setup();
  try {
    assert.throws(() => repo.deleteProject(code, B, cfRoot));
    const t = repo.deleteProject(code, A, cfRoot);
    assert.ok(t);
    assert.equal(repo.getProject(code, A), null);
    assert.equal(fs.existsSync(path.join(cfRoot, 'aa-test-1')), false);
    assert.ok(fs.existsSync(path.join(dataDir, '.trash', t.trashId, 'cadfabric', 'revisions', 'rev1', 'design_spec.json')));
    assert.equal(repo.listTrash(A).length, 1);
    assert.equal(repo.listTrash(B).length, 0);
    assert.throws(() => repo.restoreProject(t.trashId, B, cfRoot));

    const back = repo.restoreProject(t.trashId, A, cfRoot);
    assert.equal(back.projectCode, code);
    assert.equal(repo.getProject(code, A)?.meta.projectTitle, 'Nhà thử');
    assert.equal(
      fs.readFileSync(path.join(cfRoot, 'aa-test-1', 'revisions', 'rev1', 'design_spec.json'), 'utf8'),
      '{"x":1}'
    );
    assert.equal(repo.listTrash(A).length, 0);
    assert.equal(fs.existsSync(path.join(dataDir, '.trash', t.trashId)), false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('purge removes only expired entries it created', () => {
  const { root, dataDir, cfRoot, repo, code } = setup();
  try {
    const t = repo.deleteProject(code, A, cfRoot)!;
    fs.mkdirSync(path.join(dataDir, '.trash', 'foreign-dir'));
    assert.equal(repo.purgeExpiredTrash(), 0);
    assert.equal(repo.purgeExpiredTrash(Date.now() + TRASH_RETENTION_MS + 1000), 1);
    assert.equal(fs.existsSync(path.join(dataDir, '.trash', t.trashId)), false);
    assert.ok(fs.existsSync(path.join(dataDir, '.trash', 'foreign-dir')));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('restore refuses bad ids and an occupied project code', () => {
  const { root, cfRoot, repo, code } = setup();
  try {
    assert.throws(() => repo.restoreProject('../../etc', A, cfRoot));
    const t = repo.deleteProject(code, A, cfRoot)!;
    repo.createProject(A, { projectCode: code, projectTitle: 'Dự án mới cùng mã' } as any);
    assert.throws(() => repo.restoreProject(t.trashId, A, cfRoot), /đang được dùng/);
    assert.equal(repo.listTrash(A).length, 1, 'entry kept when restore is refused');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
