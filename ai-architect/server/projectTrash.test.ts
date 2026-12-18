// Run: npx tsx --test server/projectTrash.test.ts
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { ProjectRepository, StaleSnapshotConflictError, TRASH_RETENTION_MS } from './projectRepository.ts';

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

test('upsertSnapshot refuses stale state right after deleteProject; restoreProject clears tombstone', () => {
  const { root, cfRoot, repo, code } = setup();
  try {
    const t = repo.deleteProject(code, A, cfRoot)!;
    assert.equal(repo.isRecentlyDeleted(code, A), true);
    assert.throws(
      () => repo.upsertSnapshot(code, A, { snapshot: { projectCode: code, projectTitle: 'Zombie' } }),
      /PROJECT_RECENTLY_DELETED/
    );
    assert.equal(repo.getProject(code, A), null);
    const restored = repo.restoreProject(t.trashId, A, cfRoot);
    assert.equal(restored.projectCode, code);
    assert.equal(repo.isRecentlyDeleted(code, A), false);
    const updated = repo.upsertSnapshot(code, A, {
      snapshot: { projectCode: code, projectTitle: 'Restored Updated' },
    });
    assert.equal(updated.projectTitle, 'Restored Updated');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('claimGuestProjects skips empty Stage 1 drafts when skipEmptyDrafts is true', () => {
  const { root, repo } = setup();
  const guestKey = 'guest:1122334455667788';
  try {
    const emptyDraft = repo.createProject(guestKey, {
      projectTitle: 'Biệt thự Hồ bơi 10×20m',
      currentStage: 1,
      completedStages: [],
    } as any);
    const activeWork = repo.createProject(guestKey, {
      projectTitle: 'Nhà phố đang dựng 3D',
      currentStage: 2,
      completedStages: [1],
    } as any);

    const moved = repo.claimGuestProjects(guestKey, A, { skipEmptyDrafts: true });
    assert.equal(moved, 1);
    assert.equal(repo.getProject(emptyDraft.meta.projectCode, A), null);
    assert.equal(repo.getProject(activeWork.meta.projectCode, A)?.meta.projectTitle, 'Nhà phố đang dựng 3D');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('upsertSnapshot rejects stale baseUpdatedAt with StaleSnapshotConflictError and preserves server data', () => {
  const { root, repo, code } = setup();
  try {
    const t1 = '2026-12-17T10:00:00.000Z';
    const rich = repo.upsertSnapshot(code, A, {
      snapshot: {
        projectCode: code,
        completedStages: [1, 2, 5, 10],
        messages: [
          { id: 'm1', role: 'user', text: 'Tin 1' },
          { id: 'm2', role: 'assistant', text: 'Tin 2' },
          { id: 'm3', role: 'user', text: 'Tin 3' },
        ],
      },
    });
    assert.ok(Date.parse(rich.updatedAt) > Date.parse(t1) + 500);

    assert.throws(
      () =>
        repo.upsertSnapshot(code, A, {
          baseUpdatedAt: t1,
          snapshot: { projectCode: code, completedStages: [1], messages: [{ id: 'm1', role: 'user', text: 'Cũ' }] },
        }),
      (err: any) =>
        err instanceof StaleSnapshotConflictError &&
        err.code === 'STALE_SNAPSHOT_CONFLICT' &&
        err.serverSnapshot?.messages?.length === 3
    );

    const cur = repo.getProject(code, A)!;
    assert.equal(cur.snapshot.messages.length, 3);
    assert.deepEqual(cur.meta.completedStages, [1, 2, 5, 10]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('upsertSnapshot without baseUpdatedAt merges non-destructively unless allowShrink is true', () => {
  const { root, repo, code } = setup();
  try {
    repo.upsertSnapshot(code, A, {
      snapshot: {
        projectCode: code,
        completedStages: [1, 2, 4, 10],
        messages: [
          { id: 'm1', role: 'user', text: 'Prompt gốc' },
          { id: 'm2', role: 'assistant', text: 'Trả lời 1' },
          { id: 'm3', role: 'user', text: 'Thêm lam' },
          { id: 'm4', role: 'assistant', text: 'Xong lam' },
          { id: 'm5', role: 'assistant', text: 'Sovereign' },
        ],
      },
    });

    // Legacy tab sends only 2 messages (1 old + 1 genuinely new) without baseUpdatedAt
    const mergedMeta = repo.upsertSnapshot(code, A, {
      snapshot: {
        projectCode: code,
        completedStages: [1, 2],
        messages: [
          { id: 'm1', role: 'user', text: 'Prompt gốc' },
          { id: 'm6', role: 'user', text: 'Tin mới thêm từ tab cũ' },
        ],
      },
    });
    const saved = repo.getProject(code, A)!;
    assert.equal(saved.snapshot.messages.length, 6);
    assert.equal(saved.snapshot.messages[5].id, 'm6');
    assert.deepEqual(mergedMeta.completedStages, [1, 2, 4, 10]);

    // Explicit version restore with allowShrink: true
    repo.upsertSnapshot(code, A, {
      allowShrink: true,
      snapshot: {
        projectCode: code,
        completedStages: [1],
        messages: [{ id: 'm1', role: 'user', text: 'Prompt gốc' }],
      },
    });
    const shrunk = repo.getProject(code, A)!;
    assert.equal(shrunk.snapshot.messages.length, 1);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
