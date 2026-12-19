import crypto from 'crypto';
import fs from 'fs';
import path from 'path';
import type { Express, NextFunction, Request, Response } from 'express';
import {
  appendCookie,
  ensureCadFabricProjectOwnerRecord,
  resolveProjectOwnerKey,
} from '../authMiddleware.ts';
import {
  ledger,
  persistLedger,
  persistSessions,
  projectRepo,
  sanitizeProjectId,
  serializeUser,
  sessions,
} from '../billingStore.ts';
import {
  buildCadFabricPresentationBundle,
  discoverCadFabricProjects,
  getMimeTypeForPath,
  getOrCreateWebpThumb,
  getRuntimeProjectsRootDir,
  resolveProjectAssetPath,
  resolveProjectDir,
} from '../cadfabricAdapter.ts';
import { cadfabricRpc } from '../cadfabricRpc.ts';
import { IS_PROD, SESSION_TTL_MS } from '../config.ts';
import type { AccountRecord } from '../types.ts';

export function registerCadFabricLegacyRoutes(app: Express): void {
  // ---- CadFabric Unified Backend Adapter Routes (Strict per-user ownership isolation) ----
  app.use('/api/cadfabric/projects/:projectId', (req: Request, res: Response, next: NextFunction) => {
    const projectId = String(req.params.projectId || '').trim();
    const ownerKey = resolveProjectOwnerKey(req, res);
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập tài nguyên dự án của tài khoản khác.' });
      return;
    }
    next();
  });

  app.get('/api/cadfabric/projects', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    const projects = discoverCadFabricProjects()
      .filter((p) => projectRepo.canAccessCadFabricProject(p.id, ownerKey))
      .map(({ dirPath: _dir, ...rest }) => rest);
    const preferred = projects[0] || null;
    res.json({
      ok: true,
      projects,
      defaultProjectId: preferred?.id || null,
    });
  });

  app.get('/api/cadfabric/projects/:projectId/bundle', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const rev = req.query.rev ? String(req.query.rev).trim() : undefined;
    const bundle = buildCadFabricPresentationBundle(projectId, rev);
    if (!bundle) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect hoặc thiếu design_spec.json.' });
      return;
    }
    res.json(bundle);
  });

  app.get('/api/cadfabric/projects/:projectId/asset', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const relPath = String(req.query.path || '').trim();
    if (!relPath) {
      res.status(400).json({ ok: false, error: 'Thiếu tham số path.' });
      return;
    }
    const resolved = resolveProjectAssetPath(projectId, relPath);
    if (!resolved) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy tệp tài nguyên hợp lệ.' });
      return;
    }
    res.setHeader('Content-Type', getMimeTypeForPath(resolved));
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    res.setHeader('Cache-Control', 'private, max-age=3600');
    if (String(req.query.download || '') === '1') {
      const filename = path.basename(resolved).replace(/"/g, '');
      res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
    }
    res.sendFile(resolved);
  });

  app.get('/api/cadfabric/projects/:projectId/thumb', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const relPath = String(req.query.path || '').trim();
    if (!relPath) {
      res.status(400).json({ ok: false, error: 'Thiếu tham số path.' });
      return;
    }
    const width = Number(req.query.w || 480);
    const thumb = await getOrCreateWebpThumb(projectId, relPath, width);
    if (!thumb) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy ảnh hợp lệ.' });
      return;
    }
    res.setHeader('Content-Type', thumb.contentType);
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    res.setHeader('Cache-Control', 'public, max-age=86400');
    res.sendFile(thumb.filePath);
  });

  app.post('/api/cadfabric/presenter-session', (req: Request, res: Response) => {
    if (IS_PROD && process.env.ALLOW_PRESENTER_SESSION !== '1') {
      res.status(403).json({
        ok: false,
        error: 'Presenter session bị vô hiệu hóa trong môi trường Production.',
      });
      return;
    }
    const projectId = sanitizeProjectId(req.body?.projectId || 'nha-hang-banh-cuon-cao-bang-new');
    const email = 'presenter@cadfabric.local';
    const now = new Date().toISOString();
    const existing = ledger.accounts[email];
    const account: AccountRecord = existing || {
      email,
      phone: '0900000000',
      credits: 10000,
      signupBonusGranted: true,
      fullPackageActive: true,
      fullPackageProjects: {},
      chargedTasks: {},
      heldTasks: {},
      ledgerHistory: [],
      createdAt: now,
      updatedAt: now,
    };
    account.fullPackageActive = true;
    account.fullPackageProjects = {
      ...(account.fullPackageProjects || {}),
      [projectId]: {
        projectId,
        active: true,
        orderId: `CADFABRIC_SHOWCASE_${projectId}`,
        activatedAt: now,
      },
    };
    account.updatedAt = now;
    ledger.accounts[email] = account;

    const token = crypto.randomBytes(32).toString('hex');
    sessions.set(token, { email, expiresAt: Date.now() + SESSION_TTL_MS });
    persistLedger();
    persistSessions();
    appendCookie(res, 'aa_auth_token', token, Math.floor(SESSION_TTL_MS / 1000));

    res.json({
      ok: true,
      token,
      user: serializeUser(account),
    });
  });

  app.post('/api/cadfabric/import-dxf', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      let cadPath = String(req.body?.cadPath || req.body?.dxfPath || '').trim();
      const dxfContent = typeof req.body?.dxfContent === 'string' ? req.body.dxfContent : '';
      if (!cadPath && dxfContent.trim()) {
        const uploadsDir = path.join(getRuntimeProjectsRootDir(), '_dxf_uploads');
        fs.mkdirSync(uploadsDir, { recursive: true });
        const safeBase = path
          .basename(String(req.body?.fileName || 'floorplan.dxf'))
          .replace(/[^a-zA-Z0-9._-]/g, '_');
        const safeFile = safeBase.toLowerCase().endsWith('.dxf') ? safeBase : `${safeBase}.dxf`;
        cadPath = path.join(uploadsDir, `${Date.now().toString(36)}_${safeFile}`);
        fs.writeFileSync(cadPath, dxfContent, 'utf-8');
      }
      if (!cadPath) {
        res.status(400).json({ ok: false, error: 'Thiếu đường dẫn hoặc nội dung file DXF/DWG.' });
        return;
      }
      const data = await cadfabricRpc.call(
        'import_dxf_floorplan',
        {
          projects_root: getRuntimeProjectsRootDir(),
          cad_path: cadPath,
          floors: Number(req.body?.floors || 1),
          storey_id: String(req.body?.storeyId || 'F1'),
          project_code: req.body?.projectCode,
        },
        { timeoutMs: 120000 }
      );
      const createdPid = String(data?.projectId || data?.project_id || '').trim();
      const rev = String(data?.rev || req.body?.rev || 'rev1').trim() || 'rev1';
      if (createdPid) {
        ensureCadFabricProjectOwnerRecord(ownerKey, createdPid, req.body || {}, rev);
      }
      const bundle = createdPid ? buildCadFabricPresentationBundle(createdPid, rev) : null;
      res.json({ ...data, ...(createdPid ? { projectId: createdPid } : {}), ...(bundle ? { bundle } : {}) });
    } catch (err: any) {
      res.status(500).json({ ok: false, error: String(err?.message || err) });
    }
  });

  app.get('/api/cadfabric/projects/:projectId/decoupled-manifest', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.query?.rev || 'rev1').trim();
    try {
      const data = await cadfabricRpc.call(
        'get_decoupled_scene_manifest',
        {
          project_dir: projectDir,
          rev,
          proxy_url_prefix: `/api/cadfabric/projects/${encodeURIComponent(projectId)}/asset?path=`,
        },
        { timeoutMs: 15000 }
      );
      res.json(data);
    } catch (err: any) {
      res.status(500).json({ ok: false, error: String(err?.message || err) });
    }
  });

  app.post('/api/cadfabric/projects/:projectId/fast-render', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    try {
      const data = await cadfabricRpc.call(
        'render_blueprint_archviz',
        {
          project_dir: projectDir,
          rev,
          samples: Number(req.body?.samples || 16),
          shots: Array.isArray(req.body?.shots) ? req.body.shots : ['01_'],
          mode: String(req.body?.mode || 'fast_preview'),
          upscale_2x: Boolean(req.body?.upscale2x ?? true),
          use_warm: Boolean(req.body?.useWarm ?? true),
          delta_ops: Array.isArray(req.body?.deltaOps) ? req.body.deltaOps : undefined,
        },
        { timeoutMs: 120000 }
      );
      res.json(data);
    } catch (err: any) {
      res.status(500).json({ ok: false, error: String(err?.message || err) });
    }
  });
}
