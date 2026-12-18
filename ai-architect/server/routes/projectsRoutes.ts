import type { Express, Request, Response } from 'express';
import {
  getOptionalAuthedAccount,
  resolveProjectOwnerKey,
} from '../authMiddleware.ts';
import { projectRepo } from '../billingStore.ts';
import {
  buildCadFabricPresentationBundle,
  getRuntimeProjectsRootDir,
  resolveProjectDir,
} from '../cadfabricAdapter.ts';
import { cadfabricRpc } from '../cadfabricRpc.ts';
import { StaleSnapshotConflictError, TRASH_RETENTION_MS } from '../projectRepository.ts';

export function registerProjectsRoutes(app: Express): void {
  // ---- Workspace Project Repository & Data Management APIs (Strict per-user isolation) ----
  app.get('/api/projects', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    const projects = ownerKey ? projectRepo.listProjects(ownerKey) : [];
    res.json({ ok: true, projects });
  });

  // Trash (soft delete, restorable for 7 days). Registered before /api/projects/:projectCode.
  app.get('/api/projects/trash', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    res.json({
      ok: true,
      retentionDays: TRASH_RETENTION_MS / 86400000,
      items: ownerKey ? projectRepo.listTrash(ownerKey) : [],
    });
  });

  app.post('/api/projects/trash/:trashId/restore', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    try {
      if (!ownerKey) throw new Error('Không tìm thấy dự án trong Thùng rác.');
      const project = projectRepo.restoreProject(
        String(req.params.trashId || ''),
        ownerKey,
        getRuntimeProjectsRootDir()
      );
      res.json({ ok: true, project });
    } catch (err) {
      res.status(409).json({ ok: false, error: err instanceof Error ? err.message : 'Không thể khôi phục dự án.' });
    }
  });

  app.post('/api/projects', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    try {
      const created = projectRepo.createProject(ownerKey, req.body || {});
      res.status(201).json({
        ok: true,
        project: created.meta,
        snapshot: created.snapshot,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo dự án mới.',
      });
    }
  });

  app.get('/api/projects/:projectCode', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    const found = ownerKey ? projectRepo.getProject(String(req.params.projectCode || ''), ownerKey) : null;
    if (!found) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án hoặc bạn không có quyền truy cập.' });
      return;
    }
    let bundle: ReturnType<typeof buildCadFabricPresentationBundle> | null = null;
    if (found.meta.cadfabricProjectId) {
      try {
        bundle = buildCadFabricPresentationBundle(
          found.meta.cadfabricProjectId,
          found.meta.activeRev || 'rev1'
        );
      } catch {
        bundle = null;
      }
    }
    res.json({
      ok: true,
      project: found.meta,
      snapshot: found.snapshot,
      bundle,
    });
  });

  app.put('/api/projects/:projectCode/state', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const snapshot = req.body?.snapshot;
    if (!snapshot || typeof snapshot !== 'object') {
      res.status(400).json({ ok: false, error: 'Thiếu dữ liệu snapshot cần lưu.' });
      return;
    }
    try {
      const meta = projectRepo.upsertSnapshot(String(req.params.projectCode || ''), ownerKey, {
        meta: req.body?.meta && typeof req.body.meta === 'object' ? req.body.meta : undefined,
        snapshot,
        baseUpdatedAt: typeof req.body?.baseUpdatedAt === 'string' ? req.body.baseUpdatedAt : undefined,
        allowShrink: Boolean(req.body?.allowShrink),
      });
      res.json({ ok: true, project: meta });
    } catch (err) {
      if (err instanceof StaleSnapshotConflictError) {
        res.status(409).json({
          ok: false,
          code: err.code,
          error: err.message,
          project: err.serverProject,
          snapshot: err.serverSnapshot,
        });
        return;
      }
      const msg = err instanceof Error ? err.message : 'Không thể lưu trạng thái dự án.';
      if (msg.startsWith('PROJECT_RECENTLY_DELETED')) {
        res.status(410).json({
          ok: false,
          code: 'PROJECT_RECENTLY_DELETED',
          error: 'Dự án vừa được chuyển vào Thùng rác.',
        });
        return;
      }
      res.status(403).json({
        ok: false,
        error: msg,
      });
    }
  });

  app.post('/api/projects/:projectCode/duplicate', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    try {
      const dup = projectRepo.duplicateProject(
        String(req.params.projectCode || ''),
        ownerKey,
        getRuntimeProjectsRootDir()
      );
      res.status(201).json({
        ok: true,
        project: dup.meta,
        snapshot: dup.snapshot,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể nhân bản dự án.',
      });
    }
  });

  app.post('/api/projects/:projectCode/revisions', async (req: Request, res: Response) => {
    const acc = getOptionalAuthedAccount(req);
    const ownerKey = resolveProjectOwnerKey(req, res);
    const code = String(req.params.projectCode || '').trim();
    const found = ownerKey ? projectRepo.getProject(code, ownerKey) : null;
    if (!found) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án hoặc bạn không có quyền tạo phiên bản.' });
      return;
    }
    const cfId = String(
      req.body?.cadfabricProjectId ||
        found.meta.cadfabricProjectId ||
        `aa-${code.toLowerCase().replace(/[^a-z0-9-]+/g, '-')}`
    ).trim();
    const projectDir = cfId ? resolveProjectDir(cfId) : null;
    if (!projectDir) {
      res.json({ ok: true, rev: null, bundle: null });
      return;
    }
    try {
      const sourceRev = String(req.body?.sourceRev || found.meta.activeRev || 'rev1').trim() || 'rev1';
      const label = String(req.body?.label || '').trim();
      const rpcRes = await cadfabricRpc.call('create_revision', {
        project_dir: projectDir,
        sourceRev,
        label,
        by: acc?.email || 'KTS Chủ trì',
      });
      const bundle = buildCadFabricPresentationBundle(cfId, rpcRes.rev);
      const updatedMeta = projectRepo.updateActiveRev(code, ownerKey, rpcRes.rev);
      res.json({
        ok: true,
        sourceRev: rpcRes.sourceRev,
        rev: rpcRes.rev,
        label: rpcRes.label,
        project: updatedMeta,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo phiên bản BIM mới.',
      });
    }
  });

  app.delete('/api/projects/:projectCode', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    try {
      const trashed = ownerKey
        ? projectRepo.deleteProject(
            String(req.params.projectCode || ''),
            ownerKey,
            getRuntimeProjectsRootDir()
          )
        : null;
      if (!trashed) {
        res.status(404).json({ ok: false, error: 'Không tìm thấy dự án để xóa.' });
        return;
      }
      res.json({ ok: true, trashed: true, trashId: trashed.trashId, restorableUntil: trashed.expiresAt });
    } catch (err) {
      res.status(403).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xóa dự án.',
      });
    }
  });
}
