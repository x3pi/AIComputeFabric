import fs from 'fs';
import path from 'path';
import type { Express, NextFunction, Request, Response } from 'express';
import { isAdminRequest } from '../adminAccess.ts';
import {
  ensureAutoSovereignForBuildJob,
  ensureCadFabricProjectOwnerRecord,
  getOptionalAuthedAccount,
  resolveProjectOwnerKey,
  sanitizeJobSnap,
} from '../authMiddleware.ts';
import { projectRepo } from '../billingStore.ts';
import {
  buildCadFabricDeltaPatch,
  buildCadFabricPresentationBundle,
  getRuntimeProjectsRootDir,
  resolveProjectDir,
  sanitizePublicAiSynthesis,
} from '../cadfabricAdapter.ts';
import { cadfabricRpc } from '../cadfabricRpc.ts';

function buildBundleResponseFields(projectId: string, rev: string, req: Request): Record<string, any> {
  const wantsDelta = req.body?.bundleMode === 'delta' || req.query?.bundleMode === 'delta';
  if (wantsDelta) {
    const bundlePatch = buildCadFabricDeltaPatch(projectId, rev);
    return bundlePatch ? { bundlePatch } : {};
  }
  const bundle = buildCadFabricPresentationBundle(projectId, rev);
  return bundle ? { bundle } : {};
}

function sanitizeGenerateAssetPath(rawPath: unknown, ext: string): string | undefined {
  const raw = String(rawPath || '').trim();
  if (!raw) return undefined;
  const base = path.basename(raw).replace(/[^a-zA-Z0-9._-]/g, '_');
  const safeName = base.toLowerCase().endsWith(ext) ? base : `${base}${ext}`;
  const assetsDir = path.join(getRuntimeProjectsRootDir(), '_assets_3d');
  fs.mkdirSync(assetsDir, { recursive: true });
  return path.join(assetsDir, safeName);
}

function resolveSafeHttpImagePath(rawPath: unknown): string {
  const raw = String(rawPath || '').trim();
  if (!raw) {
    throw new Error('Thiếu đường dẫn ảnh đầu vào (image_path).');
  }
  const lower = raw.toLowerCase();
  if (lower.startsWith('http://') || lower.startsWith('https://') || lower.startsWith('data:') || lower.startsWith('ftp://')) {
    throw new Error('Đường dẫn ảnh từ xa không được phép theo chính sách xử lý nội bộ.');
  }
  const resolved = path.resolve(raw);
  const allowedRoots = [
    path.resolve(getRuntimeProjectsRootDir()),
    path.resolve(process.cwd(), 'public', 'assets'),
  ];
  const isInside = allowedRoots.some((root) => resolved === root || resolved.startsWith(root + path.sep));
  if (!isInside) {
    throw new Error('Đường dẫn ảnh ngoài phạm vi cho phép của máy chủ.');
  }
  return resolved;
}

export function registerCadFabricV2Routes(app: Express): void {
  // ---- CadFabric V2 Two-Way Studio API Routes (Per-user ownership enforced) ----
  app.use('/api/cadfabric/v2/projects/:projectId', (req: Request, res: Response, next: NextFunction) => {
    const projectId = String(req.params.projectId || '').trim();
    const ownerKey = resolveProjectOwnerKey(req, res);
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập mô hình của tài khoản khác.' });
      return;
    }
    next();
  });

  app.post('/api/cadfabric/v2/references/audit', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const body = req.body || {};
      const reqProjId = String(body.projectId || '').trim();
      let projectDir: string | null = null;
      if (reqProjId) {
        if (!projectRepo.canAccessCadFabricProject(reqProjId, ownerKey)) {
          res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
          return;
        }
        projectDir = resolveProjectDir(reqProjId);
      }
      const rpcRes = await cadfabricRpc.call(
        'audit_references',
        {
          ...(projectDir ? { project_dir: projectDir } : {}),
          rev: String(body.rev || 'rev1').trim(),
          landWidth: Number(body.landWidth || 8),
          landLength: Number(body.landLength || 8),
          floors: Number(body.floors || 1),
          reference_images: Array.isArray(body.referenceImages) ? body.referenceImages : [],
        },
        { timeoutMs: 120000 }
      );
      let suggestedAlternativeUrl: string | null = null;
      if (reqProjId && projectDir && rpcRes?.suggestedAlternativePath && typeof rpcRes.suggestedAlternativePath === 'string') {
        const prefix = projectDir.endsWith('/') ? projectDir : `${projectDir}/`;
        if (rpcRes.suggestedAlternativePath.startsWith(prefix)) {
          const rel = rpcRes.suggestedAlternativePath.slice(prefix.length);
          suggestedAlternativeUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(rel)}`;
        }
      }
      res.json({
        ok: true,
        feasibilityReport: rpcRes?.feasibilityReport || { has_conflicts: false, contradictions: [] },
        suggestedAlternativeUrl,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra tính khả thi ảnh tham chiếu.',
      });
    }
  });

  app.post('/api/cadfabric/v2/references/consult-2d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const body = req.body || {};
      const reqProjId = String(body.projectId || '').trim();
      let projectDir: string | null = null;
      if (reqProjId) {
        if (!projectRepo.canAccessCadFabricProject(reqProjId, ownerKey)) {
          res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
          return;
        }
        projectDir = resolveProjectDir(reqProjId);
      }
      const rpcRes = await cadfabricRpc.call(
        'consult_2d_concept',
        {
          ...(projectDir ? { project_dir: projectDir } : {}),
          rev: String(body.rev || 'rev1').trim(),
          landWidth: Number(body.landWidth || 8),
          landLength: Number(body.landLength || 8),
          floors: Number(body.floors || 1),
          prompt: String(body.prompt || ''),
          reference_images: Array.isArray(body.referenceImages) ? body.referenceImages : [],
          chat_history: Array.isArray(body.chatHistory) ? body.chatHistory : [],
          current_contract: body.currentContract || null,
          user_message: String(body.userMessage || ''),
          round_idx: Number(body.roundIdx || 1),
          generate_visual_2d: Boolean(body.generateVisual2d),
          generate_3d_preview: body.generate3dPreview !== false,
        },
        { timeoutMs: 240000 }
      );
      let plan2dAssetUrl: string | null = null;
      let plan2dThumbUrl: string | null = null;
      let section2dAssetUrl: string | null = null;
      let section2dThumbUrl: string | null = null;
      let concept3dAssetUrl: string | null = null;
      let concept3dThumbUrl: string | null = null;
      if (reqProjId && projectDir) {
        const roundNum = Math.max(1, Number(rpcRes?.round || body.roundIdx || 1));
        const candRels = [`inputs/concept_2d_plan_v${roundNum}.png`, 'inputs/concept_2d_plan_approved.png'];
        const foundRel = candRels.find((r) => fs.existsSync(path.join(projectDir, r)));
        const ts = Date.now();
        if (foundRel) {
          plan2dAssetUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(foundRel)}&v=${ts}`;
          plan2dThumbUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/thumb?path=${encodeURIComponent(foundRel)}&w=640&v=${ts}`;
        }
        const candSecRels = [`inputs/concept_2d_section_v${roundNum}.png`, 'inputs/concept_2d_section_v1.png'];
        const foundSecRel = candSecRels.find((r) => fs.existsSync(path.join(projectDir, r)));
        if (foundSecRel) {
          section2dAssetUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(foundSecRel)}&v=${ts}`;
          section2dThumbUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/thumb?path=${encodeURIComponent(foundSecRel)}&w=640&v=${ts}`;
        }
        const cand3dRels = [`inputs/concept_3d_preview_v${roundNum}.png`, 'inputs/concept_3d_preview_approved.png'];
        const found3dRel = cand3dRels.find((r) => fs.existsSync(path.join(projectDir, r)));
        if (found3dRel) {
          concept3dAssetUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(found3dRel)}&v=${ts}`;
          concept3dThumbUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/thumb?path=${encodeURIComponent(found3dRel)}&w=640&v=${ts}`;
        }
      }
      res.json({
        ...rpcRes,
        ...(plan2dAssetUrl ? { plan2dAssetUrl, plan2dThumbUrl } : {}),
        ...(section2dAssetUrl ? { section2dAssetUrl, section2dThumbUrl } : {}),
        ...(concept3dAssetUrl ? { concept3dAssetUrl, concept3dThumbUrl } : {}),
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể trao đổi với Kiến trúc sư Tư vấn 2D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/concept/consult', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const body = req.body || {};
      const reqProjId = String(body.projectId || '').trim();
      let projectDir: string | null = null;
      if (reqProjId) {
        if (!projectRepo.canAccessCadFabricProject(reqProjId, ownerKey)) {
          res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
          return;
        }
        projectDir = resolveProjectDir(reqProjId);
      }
      const rpcRes = await cadfabricRpc.call(
        'concept_consult',
        {
          ...(projectDir ? { project_dir: projectDir } : {}),
          user_message: String(body.userMessage || body.message || ''),
          phase: String(body.phase || 'auto'),
          current_phase: String(body.currentPhase || 'exterior'),
          room_id: String(body.roomId || body.room_id || 'living'),
          requirements: body.requirements && typeof body.requirements === 'object' ? body.requirements : {},
          exterior: body.exterior && typeof body.exterior === 'object' ? body.exterior : {},
          interior: body.interior && typeof body.interior === 'object' ? body.interior : {},
          reference_images: Array.isArray(body.referenceImages) ? body.referenceImages : [],
          base_image_data_url: typeof body.baseImageDataUrl === 'string' ? body.baseImageDataUrl : undefined,
          chat_history: Array.isArray(body.chatHistory) ? body.chatHistory : [],
          generate_visual: body.generateVisual !== false,
          timeout_s: Number(body.timeoutS || 55),
        },
        { timeoutMs: 120000 }
      );
      let previewImageAssetUrl: string | null = null;
      const relPreview = String(rpcRes?.previewImageRelPath || '').trim();
      if (reqProjId && relPreview) {
        previewImageAssetUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(relPreview)}&v=${Date.now()}`;
      }
      res.json({
        ...rpcRes,
        ...(previewImageAssetUrl ? { previewImageAssetUrl } : {}),
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tư vấn ý tưởng với LLM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/import/2d-drawing', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const body = req.body || {};
      const rpcRes = await cadfabricRpc.call(
        'import_2d_drawing_to_bim',
        {
          projects_root: getRuntimeProjectsRootDir(),
          file_name: String(body.fileName || 'drawing_2d.dxf'),
          mime_type: String(body.mimeType || ''),
          dxf_text: typeof body.textContent === 'string' ? body.textContent : undefined,
          file_base64: typeof body.fileBase64 === 'string' ? body.fileBase64 : undefined,
          data_url: typeof body.dataUrl === 'string' ? body.dataUrl : undefined,
          floors: Number(body.floors || 2),
          landWidth: Number(body.landWidth || 5),
          landLength: Number(body.landLength || 16),
          storey_id: String(body.storeyId || 'F1'),
          project_code: body.projectCode ? String(body.projectCode) : undefined,
          build_full_docs: Boolean(body.buildFullDocs),
        },
        { timeoutMs: 240000 }
      );
      const projectId = String(rpcRes?.projectId || '').trim();
      const rev = String(rpcRes?.rev || 'rev1').trim();
      if (projectId) {
        ensureCadFabricProjectOwnerRecord(
          ownerKey,
          projectId,
          {
            projectCode: body.projectCode,
            projectTitle: body.projectTitle || `Dự án từ bản vẽ 2D (${String(body.fileName || 'CAD')})`,
            requirements: {
              landWidth: rpcRes?.parsedSummary?.siteWidthM || body.landWidth || 5,
              landLength: rpcRes?.parsedSummary?.siteLengthM || body.landLength || 16,
              floors: rpcRes?.parsedSummary?.floors || body.floors || 2,
            },
          },
          rev
        );
      }
      const bundle = projectId ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.status(201).json({
        ...rpcRes,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng mô hình 3D từ bản vẽ 2D đầu vào.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/feasibility/decide', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('save_feasibility_decision', {
        project_dir: projectDir,
        rev,
        mode: String(req.body?.mode || 'approve_harmonized').trim(),
        user_notes: String(req.body?.userNotes || req.body?.user_notes || '').trim(),
        approved_spatial_contract: req.body?.approvedSpatialContract || null,
        plan2d_data_url: req.body?.plan2dDataUrl || null,
        concept3d_data_url: req.body?.concept3dDataUrl || null,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, decision: result?.decision || null, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể lưu quyết định duyệt phương án.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const result = await cadfabricRpc.call('create_project', {
        projects_root: getRuntimeProjectsRootDir(),
        payload: req.body || {},
      });
      if (req.body?.feasibilityDecision?.approved) {
        const pdir = resolveProjectDir(result.projectId);
        if (pdir) {
          await cadfabricRpc.call('save_feasibility_decision', {
            project_dir: pdir,
            rev: result.rev || 'rev1',
            mode: String(req.body.feasibilityDecision.mode || 'approve_harmonized'),
            user_notes: String(req.body.feasibilityDecision.userNotes || ''),
            approved_spatial_contract: req.body?.approvedSpatialContract || null,
            plan2d_data_url: req.body?.plan2dDataUrl || null,
            concept3d_data_url: req.body?.concept3dDataUrl || null,
          }).catch(() => {});
        }
      }
      ensureCadFabricProjectOwnerRecord(ownerKey, result.projectId, req.body || {}, result.rev || 'rev1');
      const bundle = buildCadFabricPresentationBundle(result.projectId, result.rev || 'rev1');
      res.status(201).json({
        ok: true,
        projectId: result.projectId,
        rev: result.rev || 'rev1',
        schemaStage: result.schema_stage || 'CONCEPT_SEED',
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể khởi tạo dự án AI Architect.',
      });
    }
  });

  app.patch('/api/cadfabric/v2/projects/:projectId/spec/mutate', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('spec_mutate', {
        project_dir: projectDir,
        rev,
        operations: Array.isArray(req.body?.operations) ? req.body.operations : [],
        createRevision: Boolean(req.body?.createRevision),
        ackWarnings: req.body?.ackWarnings !== false,
        rebuildFastGlb: req.body?.rebuildFastGlb !== false,
        by: String(req.body?.by || ''),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, result.rev || rev);
      res.json({
        ok: true,
        projectId,
        rev: result.rev || rev,
        diffSummary: result.diffSummary || [],
        diff: result.diff || {},
        bundle,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không thể cập nhật thiết kế AI Architect.';
      if (msg.includes('đang bị khóa')) {
        res.json({
          ok: false,
          projectId,
          rev: String(req.body?.rev || 'rev1').trim(),
          lockedConflicts: [{ ids: [msg.replace(/^.*:\s*/, '')] }],
          error: msg,
        });
        return;
      }
      res.status(400).json({
        ok: false,
        error: msg,
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/budget/simulate', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const targetBudgetM = Number(req.body?.targetBudgetM || (Number(req.body?.targetVnd || 0) / 1_000_000) || 0);
      const result = await cadfabricRpc.call('budget_simulate', {
        project_dir: projectDir,
        rev,
        tierId: String(req.body?.tierId || 'standard'),
        targetBudgetM,
        autoFit: Boolean(req.body?.autoFit),
        apply: Boolean(req.body?.apply ?? req.body?.autoFit),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({
        ...result,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tính khái toán AI Architect.',
      });
    }
  });

  app.put('/api/cadfabric/v2/projects/:projectId/floorplan', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('floorplan_sync', {
        project_dir: projectDir,
        rev,
        floorplan: req.body?.floorplan || {},
        freeze: req.body?.freeze !== false,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không thể đồng bộ mặt bằng 2D AI Architect.';
      if (msg.includes('đang bị khóa')) {
        res.status(200).json({ ok: false, error: msg, lockedConflicts: [{ ids: [msg] }] });
        return;
      }
      res.status(400).json({ ok: false, error: msg });
    }
  });

  app.patch('/api/cadfabric/v2/projects/:projectId/bim-params', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('bim_params', {
        project_dir: projectDir,
        rev,
        params: req.body?.params || {},
        rebuildIfc: Boolean(req.body?.rebuildIfc),
      });
      res.json({ ...result, ...buildBundleResponseFields(projectId, rev, req) });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không thể cập nhật tham số BIM AI Architect.';
      if (msg.includes('đang bị khóa')) {
        res.status(200).json({ ok: false, error: msg, lockedConflicts: [{ ids: [msg] }] });
        return;
      }
      res.status(400).json({ ok: false, error: msg });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/interior/action', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('interior_action', {
        project_dir: projectDir,
        rev,
        fixtureId: req.body?.fixtureId,
        action: req.body?.action || 'move',
        viewId: req.body?.viewId || 'cf-int-f1',
        dxMm: Number(req.body?.dxMm || 0),
        dyMm: Number(req.body?.dyMm || 0),
        rotDelta: Number(req.body?.rotDelta || 15),
        newSku: req.body?.newSku || null,
        finishHex: req.body?.finishHex || null,
        posNorm: Array.isArray(req.body?.posNorm) ? req.body.posNorm : null,
      });
      res.json({ ...result, ...buildBundleResponseFields(projectId, rev, req) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể cập nhật nội thất AI Architect.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/interior/rerender', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const job = cadfabricRpc.startAsyncJob(
      'interior_rerender_shot',
      {
        project_dir: projectDir,
        rev,
        shotPrefix: String(req.body?.shotPrefix || '05_'),
        samples: Number(req.body?.samples || 48),
      },
      { projectId, rev, step: 'interior_rerender_shot' }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.post('/api/cadfabric/v2/projects/:projectId/archviz/render', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const job = cadfabricRpc.startAsyncJob(
      'gauntlet_run_full_pipeline',
      {
        project_dir: projectDir,
        rev,
        mode: 'sovereign',
        image_provider: 'agy_cli',
        agy_model: isAdminRequest(req) ? String(req.body?.agyModel || 'auto') : 'auto',
        samples: Number(req.body?.samples || 16),
      },
      { projectId, rev, step: 'gauntlet_run_full_pipeline', timeoutMs: 5400000 }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  // Resume support: is the last Sovereign run of this project interrupted and continuable?
  const sovereignResumeInfo = async (projectId: string, projectDir: string, rev: string) => {
    const running = cadfabricRpc.findRunningJob(projectId, 'gauntlet_run_full_pipeline');
    if (running) {
      return { ok: true, running: true, resumable: false, jobId: running.jobId, reason: 'Đang chạy trên server này.' };
    }
    try {
      const info = await cadfabricRpc.call('sovereign_resume_info', { project_dir: projectDir, rev }, { timeoutMs: 15000 });
      const { sovereignDir: _dir, lockPid: _pid, ...pub } = info || {};
      return { ok: true, ...pub };
    } catch {
      return { ok: true, running: false, resumable: false, reason: 'Backend chưa hỗ trợ chạy tiếp — cần khởi động lại backend.' };
    }
  };

  app.get('/api/cadfabric/v2/projects/:projectId/gauntlet/resume-info', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = typeof req.query.rev === 'string' && req.query.rev.trim() ? req.query.rev.trim() : 'rev1';
    res.json(await sovereignResumeInfo(projectId, projectDir, rev));
  });

  app.post('/api/cadfabric/v2/projects/:projectId/gauntlet/run', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const resume = Boolean(req.body?.resume);
    if (cadfabricRpc.findRunningJob(projectId, 'gauntlet_run_full_pipeline')) {
      res.status(409).json({ ok: false, error: 'Dự án này đang có một lượt Sovereign chạy.' });
      return;
    }
    if (resume) {
      const info: any = await sovereignResumeInfo(projectId, projectDir, rev);
      if (!info?.resumable) {
        res.status(409).json({ ok: false, error: info?.reason || 'Không có lượt chạy nào để chạy tiếp.', info });
        return;
      }
    }
    const adminCaller = isAdminRequest(req);
    const maxRoundsRaw = adminCaller ? (req.body?.maxRounds ?? req.body?.max_rounds) : undefined;
    const mode = 'sovereign';
    const timeoutMs = 5400000;
    const job = cadfabricRpc.startAsyncJob(
      'gauntlet_run_full_pipeline',
      {
        project_dir: projectDir,
        rev,
        mode,
        image_provider: String(req.body?.imageProvider || req.body?.image_provider || 'agy_cli'),
        agy_model: adminCaller ? String(req.body?.agyModel || req.body?.agy_model || 'auto') : 'auto',
        samples: Number(req.body?.samples || 16),
        max_rounds: maxRoundsRaw != null ? Math.max(1, Math.min(25, Number(maxRoundsRaw) || 4)) : undefined,
        force_regen_refs: Boolean(req.body?.forceRegenRefs ?? req.body?.force_regen_refs ?? false),
        resume,
      },
      { projectId, rev, step: 'gauntlet_run_full_pipeline', timeoutMs }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.post('/api/cadfabric/v2/projects/:projectId/sovereign/refine', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const instruction = String(req.body?.instruction || req.body?.message || '').trim();
    if (!instruction) {
      res.status(400).json({ ok: false, error: 'Vui lòng nhập nội dung góp ý cần AI sửa trên mô hình 3D.' });
      return;
    }
    const job = cadfabricRpc.startAsyncJob(
      'sovereign_targeted_refine',
      {
        project_dir: projectDir,
        rev,
        instruction,
        agy_model: isAdminRequest(req) ? String(req.body?.agyModel || 'auto') : 'auto',
      },
      { projectId, rev, step: 'sovereign_targeted_refine', timeoutMs: 1800000 }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.patch('/api/cadfabric/v2/projects/:projectId/structure', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('structure_sync', {
        project_dir: projectDir,
        rev,
        foundationType: req.body?.foundationType || '',
        concreteGrade: req.body?.concreteGrade || '',
        steelGrade: req.body?.steelGrade || '',
      });
      const bundleField = buildBundleResponseFields(projectId, rev, req);
      res.json({ ...result, ...bundleField });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm định kết cấu TCVN.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/structure/handoff', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('export_structural_handoff', {
        project_dir: projectDir,
        rev,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({
        ...result,
        rev,
        csvUrl: `/api/cadfabric/projects/${encodeURIComponent(projectId)}/asset?path=${encodeURIComponent(`revisions/${rev}/build/structure_handoff/structure_handoff_template.csv`)}&download=1`,
        jsonUrl: `/api/cadfabric/projects/${encodeURIComponent(projectId)}/asset?path=${encodeURIComponent(`revisions/${rev}/build/structure_handoff/approved_rebar_template.json`)}&download=1`,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xuất gói thẩm tra kết cấu.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/structure/approve-bbs', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('apply_engineer_rebar_approval', {
        project_dir: projectDir,
        rev,
        approverName: String(req.body?.approverName || req.body?.approver_name || ''),
        approvalId: String(req.body?.approvalId || req.body?.approval_id || ''),
        approvedDate: String(req.body?.approvedDate || req.body?.approved_date || ''),
        bars: Array.isArray(req.body?.bars) ? req.body.bars : undefined,
        barsJson: req.body?.barsJson || req.body?.bars_json || undefined,
        confirmDraftBars: Boolean(req.body?.confirmDraftBars ?? req.body?.confirm_draft_bars ?? false),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, rev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể ký duyệt bảng thống kê thép BBS.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/mep/clash-check', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const autoResolve = req.body?.autoResolve !== false;
      let result = await cadfabricRpc.call('clash_check', {
        project_dir: projectDir,
        rev,
        force: req.body?.force !== false,
      });
      const beforeClashCount = Number(result?.total_count || (Array.isArray(result?.clashes) ? result.clashes.length : 0) || 0);
      let autoResolved = false;
      if (autoResolve && beforeClashCount > 0) {
        result = await cadfabricRpc.call(
          'clash_resolve',
          {
            project_dir: projectDir,
            rev,
            clashIds: null,
          },
          { timeoutMs: 90000 }
        );
        autoResolved = true;
      }
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, autoResolved, beforeClashCount, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra & xử lý xung đột MEP 3D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/mep/clash-resolve', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'clash_resolve',
        {
          project_dir: projectDir,
          rev,
          clashIds: Array.isArray(req.body?.clashIds) ? req.body.clashIds : null,
        },
        { timeoutMs: 90000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tự động xử lý xung đột MEP.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/boq/optimize', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('boq_optimize', {
        project_dir: projectDir,
        rev,
        tierId: String(req.body?.tierId || 'saving'),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tối ưu BOQ AI Architect.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/approvals', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('record_approval', {
        project_dir: projectDir,
        rev,
        role: String(req.body?.role || 'architect'),
        approverName: String(req.body?.approverName || ''),
        licenseId: String(req.body?.licenseId || ''),
        note: String(req.body?.note || ''),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể ghi nhận phê duyệt kỹ sư.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/sync', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const staleStages = Array.isArray(req.body?.staleStages) ? req.body.staleStages : [];
      const uiPayload =
        req.body?.uiPayload && typeof req.body.uiPayload === 'object' ? req.body.uiPayload : null;
      const result = await cadfabricRpc.call(
        'sync_all_stages',
        { project_dir: projectDir, rev, staleStages, uiPayload },
        { timeoutMs: 90000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      const uiCode = String(uiPayload?.projectCode || bundle?.project?.projectCode || '').trim();
      if (uiCode && bundle) {
        const ownerKey = resolveProjectOwnerKey(req, res) || getOptionalAuthedAccount(req)?.email || null;
        const existingRec = projectRepo.getProject(uiCode, ownerKey);
        if (existingRec) {
          const boqM = Number(bundle.budget?.detailedBoqM || 0);
          const budgetLbl = boqM > 0 ? `${(boqM / 1000).toFixed(2).replace('.', ',')} tỷ đ` : undefined;
          const nextSnap = {
            ...existingRec.snapshot,
            projectTitle: uiPayload?.projectTitle || bundle.project.name || existingRec.meta.projectTitle,
            requirements: uiPayload?.requirements || existingRec.snapshot.requirements,
          };
          const nonRoofCount = (bundle.cadModel?.storeys || []).filter((s: any) => !s.isRoof).length;
          projectRepo.upsertSnapshot(uiCode, ownerKey, {
            meta: {
              projectTitle: nextSnap.projectTitle,
              ...(budgetLbl ? { estimatedBudgetLabel: budgetLbl } : {}),
              floors: nonRoofCount || existingRec.meta.floors,
              landWidth: bundle.cadModel?.site?.widthM || existingRec.meta.landWidth,
              landLength: bundle.cadModel?.site?.depthM || existingRec.meta.landLength,
              activeRev: rev,
            },
            snapshot: nextSnap,
          });
        }
      }
      const bundleFields = buildBundleResponseFields(projectId, rev, req);
      res.json({ ...result, ...bundleFields });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đồng bộ toàn bộ giai đoạn AI Architect.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/handover/audit', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const autoFix = req.body?.autoFix !== false;
      let audit = await cadfabricRpc.call(
        'audit_construction_readiness',
        { project_dir: projectDir, rev, write_reports: true },
        { timeoutMs: 120000 }
      );
      const hasAiBlockers =
        Number(audit?.boq_audit?.ai_fixable_count || 0) > 0 ||
        audit?.parity?.ok === false ||
        audit?.pdf_audit?.ok === false;
      let autoFixed = false;
      if (autoFix && hasAiBlockers) {
        const fixRes = await cadfabricRpc.call(
          'autofix_handover_blockers',
          { project_dir: projectDir, rev, rebuild_zip: true },
          { timeoutMs: 240000 }
        );
        if (fixRes?.audit) {
          audit = fixRes.audit;
        }
        autoFixed = true;
      }
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, audit, autoFixed, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chạy Role 7 thẩm tra hồ sơ thi công.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/handover/autofix', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'autofix_handover_blockers',
        { project_dir: projectDir, rev, rebuild_zip: req.body?.rebuildZip !== false },
        { timeoutMs: 240000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, result, audit: result?.audit || null, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tự động đồng bộ & vá lỗi hồ sơ bàn giao.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/video/export', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const videoMode = String(req.body?.videoMode || 'slideshow').trim().toLowerCase();
      const isTurntable = videoMode === 'hero_arc' || videoMode === 'orbit_360' || videoMode === 'turntable';
      const video = isTurntable
        ? await cadfabricRpc.call(
            'export_3d_turntable_video',
            {
              project_dir: projectDir,
              rev,
              mode: videoMode === 'orbit_360' ? 'orbit_360' : 'hero_arc',
              frames: Number(req.body?.frames || 30),
              fps: Number(req.body?.fps || 24),
              samples: Number(req.body?.samples || 12),
              width: Number(req.body?.width || 960),
              height: Number(req.body?.height || 540),
              lighting: String(req.body?.lighting || 'auto'),
            },
            { timeoutMs: 420000 }
          )
        : await cadfabricRpc.call(
            'export_showcase_video',
            {
              project_dir: projectDir,
              rev,
              fps: Number(req.body?.fps || 30),
              seconds_per_slide: Number(req.body?.secondsPerSlide || 3.0),
              width: Number(req.body?.width || 1280),
              height: Number(req.body?.height || 720),
            },
            { timeoutMs: 240000 }
          );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, video, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xuất video trình diễn kiến trúc.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/boq/pricebook', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'apply_project_pricebook',
        {
          project_dir: projectDir,
          rev,
          preset_id: req.body?.presetId ?? req.body?.preset_id ?? null,
          source_id: req.body?.sourceId ?? req.body?.source_id ?? null,
          effective_from: req.body?.effectiveFrom ?? req.body?.effective_from ?? null,
          effective_to: req.body?.effectiveTo ?? req.body?.effective_to ?? null,
          vat_included: Boolean(req.body?.vatIncluded ?? req.body?.vat_included ?? false),
          status: req.body?.status ?? null,
          regional_multiplier:
            req.body?.regionalMultiplier != null ? Number(req.body.regionalMultiplier) : undefined,
          csv_text: req.body?.csvText ?? req.body?.csv_text ?? null,
          custom_rates: req.body?.customRates ?? req.body?.custom_rates ?? null,
        },
        { timeoutMs: 120000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, pricebook: result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể áp dụng bảng đơn giá cho dự toán BOQ.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/boq/pricebook-template.csv', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query.rev || 'rev1').trim();
      const tpl = await cadfabricRpc.call(
        'get_pricebook_template',
        { project_dir: projectDir, rev },
        { timeoutMs: 30000 }
      );
      res.setHeader('Content-Type', 'text/csv; charset=utf-8');
      res.setHeader('Content-Disposition', `attachment; filename="Mau_Don_Gia_${projectId}.csv"`);
      res.send('\ufeff' + String(tpl?.csv_text || 'work_code,description,unit,current_price_vnd,custom_price_vnd\n'));
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo mẫu CSV đơn giá.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/package.zip', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'package_zip',
        { project_dir: projectDir, rev },
        { timeoutMs: 120000 }
      );
      if (!result?.zip_path || !fs.existsSync(result.zip_path)) {
        res.status(404).json({ ok: false, error: 'Chưa tạo được gói ZIP hồ sơ bàn giao.' });
        return;
      }
      res.download(result.zip_path, path.basename(result.zip_path));
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đóng gói ZIP AI Architect.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/revisions', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const result = await cadfabricRpc.call('list_revisions', { project_dir: projectDir });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải danh sách phiên bản.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/revisions/compare', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const revA = String(req.query.a || 'rev1').trim();
      const revB = String(req.query.b || 'rev2').trim();
      const result = await cadfabricRpc.call('compare_revisions', {
        project_dir: projectDir,
        revA,
        revB,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể so sánh 2 phiên bản.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/locks', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const result = await cadfabricRpc.call('get_locks', { project_dir: projectDir });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đọc danh sách khóa phần tử.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/locks', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('set_lock', {
        project_dir: projectDir,
        elementId: String(req.body?.elementId || ''),
        locked: req.body?.unlock === true ? false : req.body?.locked !== false,
        by: String(req.body?.by || 'KTS Chủ trì'),
        reason: String(req.body?.reason || ''),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể cập nhật khóa phần tử.',
      });
    }
  });

  app.get('/api/cadfabric/v2/bim-cad/tools', async (_req: Request, res: Response) => {
    try {
      const result = await cadfabricRpc.call('bim_cad_tools_list', {});
      res.json(result);
    } catch (err) {
      res.status(500).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải danh sách công cụ BIM-CAD.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/bim-cad/preview', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('bim_cad_preview', {
        project_dir: projectDir,
        rev,
        prompt: req.body?.prompt != null ? String(req.body.prompt) : undefined,
        toolCalls: Array.isArray(req.body?.toolCalls) ? req.body.toolCalls : undefined,
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể mô phỏng B-Rep BIM-CAD.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/bim-cad/apply', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('bim_cad_apply', {
        project_dir: projectDir,
        rev,
        previewId: req.body?.previewId ? String(req.body.previewId) : undefined,
        prompt: req.body?.prompt != null ? String(req.body.prompt) : undefined,
        toolCalls: Array.isArray(req.body?.toolCalls) ? req.body.toolCalls : undefined,
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const activeRev = String(result?.rev || rev);
      const bundle = buildCadFabricPresentationBundle(projectId, activeRev);
      res.json({ ...result, rev: activeRev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể áp dụng B-Rep BIM-CAD vào OpenBIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/chat-edit', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('chat_edit', {
        project_dir: projectDir,
        rev,
        message: String(req.body?.message || ''),
        stageId: Number(req.body?.stageId || 2),
        createRevision: Boolean(req.body?.createRevision),
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
        selectedPart: req.body?.selectedPart ? String(req.body.selectedPart) : undefined,
        penAnnotation: req.body?.penAnnotation || undefined,
        executionMode: req.body?.executionMode ? String(req.body.executionMode) : 'apply',
      });
      const activeRev = String(result?.rev || rev);
      const shouldAttachBundle = Boolean(
        !result?.requiresConfirm &&
          !result?.isQuestion &&
          ((result?.diffSummary?.length || 0) > 0 ||
            (result?.appliedOps?.length || 0) > 0 ||
            result?.applied ||
            result?.createdRevision)
      );
      const bundleFields = shouldAttachBundle ? buildBundleResponseFields(projectId, activeRev, req) : {};
      res.json({ ...result, rev: activeRev, ...bundleFields });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể thực thi lệnh chat BIM AI Architect.',
      });
    }
  });

  app.get('/api/cadfabric/v2/bim-families', async (req: Request, res: Response) => {
    try {
      const result = await cadfabricRpc.call('list_bim_families', {
        category: req.query?.category ? String(req.query.category) : undefined,
        subtype: req.query?.subtype ? String(req.query.subtype) : undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải danh mục BIM Families.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/validate', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('spatial_validate', { project_dir: projectDir, rev });
      res.json({ ...result, rev });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra hình học mặt bằng.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/repair', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('spatial_repair', {
        project_dir: projectDir,
        rev,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const activeRev = String(result?.rev || rev);
      const bundle = buildCadFabricPresentationBundle(projectId, activeRev);
      res.json({ ...result, rev: activeRev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tự sửa bố trí mặt bằng & nội thất.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/audit-3d', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('audit_3d_scene', {
        project_dir: projectDir,
        rev,
        autoSanitize: Boolean(req.body?.autoSanitize),
      });
      res.json({ ...result, rev });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm định hình học 3D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/visual-qa', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('visual_qa_critic', {
        project_dir: projectDir,
        rev,
        useVlm: Boolean(req.body?.useVlm),
      });
      res.json({ ...result, rev });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chạy kiểm định thị giác đa góc.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/sanity/audit', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const autoRepair = req.body?.autoRepair !== false && req.body?.auto_repair !== false;
      const rebuildIfc = req.body?.rebuildIfc !== false && req.body?.rebuild_ifc !== false;
      const result = await cadfabricRpc.call(
        'bim_audit_design_sanity',
        { project_dir: projectDir, rev, auto_repair: autoRepair, rebuild_ifc: rebuildIfc },
        { timeoutMs: 90000 }
      );
      const bundle = autoRepair ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ok: true, ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra công năng S1–S8.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/text-to-bim', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const result = await cadfabricRpc.call('multimodal_text_to_bim', {
        ...(req.body || {}),
        projects_root: getRuntimeProjectsRootDir(),
      });
      const pid = String(result?.projectId || result?.project_id || '').trim();
      const rev = String(result?.rev || 'rev1').trim() || 'rev1';
      if (pid) ensureCadFabricProjectOwnerRecord(ownerKey, pid, req.body || {}, rev);
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo dự án BIM từ văn bản.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/image-to-bim', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const mode = String(req.body?.mode || 'facade').toLowerCase();
      const cmd = mode === 'floorplan' ? 'multimodal_floorplan_image_to_bim' : 'multimodal_facade_image_to_bim';
      const safeImagePath = resolveSafeHttpImagePath(req.body?.image_path);
      const result = await cadfabricRpc.call(cmd, {
        ...(req.body || {}),
        image_path: safeImagePath,
        projects_root: getRuntimeProjectsRootDir(),
      });
      const pid = String(result?.projectId || result?.project_id || '').trim();
      const rev = String(result?.rev || 'rev1').trim() || 'rev1';
      if (pid) ensureCadFabricProjectOwnerRecord(ownerKey, pid, req.body || {}, rev);
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng mô hình BIM từ ảnh đầu vào.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/text-to-3d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res);
      const projectId = String(req.body?.projectId || '').trim();
      if (projectId && !projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền ghi vào dự án này.' });
        return;
      }
      const projectDir = projectId ? resolveProjectDir(projectId) : undefined;
      const result = await cadfabricRpc.call('multimodal_text_to_3d_brep', {
        ...(req.body || {}),
        out_glb_path: sanitizeGenerateAssetPath(req.body?.out_glb_path, '.glb'),
        out_step_path: sanitizeGenerateAssetPath(req.body?.out_step_path, '.step'),
        project_dir: projectDir || undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo mô hình 3D B-Rep từ văn bản.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/image-to-3d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res);
      const projectId = String(req.body?.projectId || '').trim();
      if (projectId && !projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền ghi vào dự án này.' });
        return;
      }
      const projectDir = projectId ? resolveProjectDir(projectId) : undefined;
      const safeImagePath = resolveSafeHttpImagePath(req.body?.image_path);
      const result = await cadfabricRpc.call('multimodal_image_to_3d_asset', {
        ...(req.body || {}),
        image_path: safeImagePath,
        out_glb_path: sanitizeGenerateAssetPath(req.body?.out_glb_path, '.glb'),
        project_dir: projectDir || undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chuyển ảnh sang tài nguyên 3D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/refine-to-image', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const safeImagePath = resolveSafeHttpImagePath(req.body?.image_path);
      const result = await cadfabricRpc.call('multimodal_refine_3d_to_image', {
        project_dir: projectDir,
        rev,
        image_path: safeImagePath,
        max_iters: Number(req.body?.max_iters || 3),
        target_score: Number(req.body?.target_score || 85),
        rebuild_ifc: req.body?.rebuildIfc !== false,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, rev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tinh chỉnh 3D theo ảnh tham chiếu.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/history', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query?.rev || 'rev1').trim();
      const limit = Math.max(1, Math.min(200, Number(req.query?.limit || 50)));
      const includePreviews = req.query?.includePreviews === '1' || req.query?.includePreviews === 'true';
      const result = await cadfabricRpc.call('history_list', {
        project_dir: projectDir,
        rev,
        limit,
        includePreviews,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải lịch sử giao dịch SQLite.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/history/undo', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('history_undo', {
        project_dir: projectDir,
        rev,
        rebuildIfc: req.body?.rebuildIfc === true,
      });
      const bundleFields = result?.ok ? buildBundleResponseFields(projectId, rev, req) : {};
      res.json({ ...result, rev, ...bundleFields });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể hoàn tác (Undo) mô hình BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/history/redo', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('history_redo', {
        project_dir: projectDir,
        rev,
        rebuildIfc: req.body?.rebuildIfc === true,
      });
      const bundleFields = result?.ok ? buildBundleResponseFields(projectId, rev, req) : {};
      res.json({ ...result, rev, ...bundleFields });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể làm lại (Redo) mô hình BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/history/rollback', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const txUid = String(req.body?.txUid || req.body?.targetTxUid || '').trim();
      const result = await cadfabricRpc.call('history_rollback', {
        project_dir: projectDir,
        rev,
        txUid,
        rebuildIfc: req.body?.rebuildIfc === true,
      });
      const bundleFields = result?.ok ? buildBundleResponseFields(projectId, rev, req) : {};
      res.json({ ...result, rev, ...bundleFields });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể khôi phục về mốc lịch sử đã chọn.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/history/diff', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const txA = String(req.query?.txA || '').trim();
      const txB = String(req.query?.txB || '').trim();
      const result = await cadfabricRpc.call('history_diff', {
        project_dir: projectDir,
        txA,
        txB,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể so sánh 2 mốc lịch sử BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/parametric/louver', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('add_louver_system', {
        ...(req.body || {}),
        project_dir: projectDir,
        rev,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể bố trí hệ lam chắn nắng tự động.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/parametric/smart-roof', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('build_vn_smart_roof', {
        ...(req.body || {}),
        project_dir: projectDir,
        rev,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng mái nhà Việt tham số.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/parametric/gate-fence', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('build_vn_gate_fence', {
        ...(req.body || {}),
        project_dir: projectDir,
        rev,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng cổng và hàng rào tham số.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/parametric/kitchen-cabinet', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('build_vn_kitchen_cabinet', {
        ...(req.body || {}),
        project_dir: projectDir,
        rev,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể bố trí tủ bếp và đảo bếp tham số.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/tx/preview', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('tx_preview', {
        project_dir: projectDir,
        rev,
        prompt: String(req.body?.prompt || req.body?.message || ''),
        stageId: Number(req.body?.stageId || 2),
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể mô phỏng Preview giao dịch BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/tx/apply', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const txUid = String(req.body?.txUid || req.body?.previewId || '').trim();
      const result = await cadfabricRpc.call('tx_apply', {
        project_dir: projectDir,
        rev,
        txUid,
        rebuildIfc: req.body?.rebuildIfc === true,
        rebuildDrawings: req.body?.rebuildDrawings === true,
      });
      const activeRev = String(result?.rev || rev);
      const bundleFields = result?.ok ? buildBundleResponseFields(projectId, activeRev, req) : {};
      res.json({ ...result, rev: activeRev, ...bundleFields });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể áp dụng giao dịch BIM vào IFC4.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/tx/cancel', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const txUid = String(req.body?.txUid || req.body?.previewId || '').trim();
      const result = await cadfabricRpc.call('tx_cancel', {
        project_dir: projectDir,
        txUid,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể hủy bản xem trước BIM.',
      });
    }
  });

  const canAccessAsyncJob = (req: Request, res: Response, job: any): boolean => {
    if (!job) return false;
    if (isAdminRequest(req)) return true;
    const ownerKey = resolveProjectOwnerKey(req, res);
    const pid = job.projectId || job.result?.projectId;
    if (pid && projectRepo.canAccessCadFabricProject(pid, ownerKey)) return true;
    if (job.ownerKey) {
      return Boolean(ownerKey && job.ownerKey === ownerKey);
    }
    return !pid || projectRepo.canAccessCadFabricProject(pid, ownerKey);
  };

  app.get('/api/cadfabric/v2/jobs/:jobId', (req: Request, res: Response) => {
    const jobId = String(req.params.jobId || '').trim();
    const job = cadfabricRpc.getJob(jobId);
    if (!job) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy tiến trình jobId.' });
      return;
    }
    if (!canAccessAsyncJob(req, res, job)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập tiến trình này.' });
      return;
    }
    const pid = job.projectId || job.result?.projectId;
    const rev = job.rev || job.result?.rev || 'rev1';
    const sovereignJob = ensureAutoSovereignForBuildJob(job);
    const bundle = job.status === 'done' && pid ? buildCadFabricPresentationBundle(pid, rev) : null;
    const cleanJob = sanitizeJobSnap(job);
    res.json({
      ok: true,
      ...cleanJob,
      projectId: pid,
      rev,
      aiSynthesis: sanitizePublicAiSynthesis(job.result?.aiSynthesis) || bundle?.aiSynthesis || null,
      sovereignJobId: sovereignJob?.jobId || null,
      sovereignJob,
      bundle,
    });
  });

  app.get('/api/cadfabric/v2/jobs/:jobId/stream', (req: Request, res: Response) => {
    const jobId = String(req.params.jobId || '').trim();
    const job = cadfabricRpc.getJob(jobId);
    if (!job) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy tiến trình jobId.' });
      return;
    }
    if (!canAccessAsyncJob(req, res, job)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền theo dõi tiến trình này.' });
      return;
    }

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');
    res.flushHeaders?.();
    req.setTimeout(0);
    res.setTimeout(0);

    let closed = false;
    let heartbeat: ReturnType<typeof setInterval> | null = null;
    let unsub: (() => void) | null = null;

    const cleanupStream = () => {
      if (closed) return;
      closed = true;
      if (heartbeat) {
        clearInterval(heartbeat);
        heartbeat = null;
      }
      unsub?.();
      unsub = null;
    };

    const sendEv = (payload: any) => {
      if (closed || res.writableEnded) return;
      try {
        res.write(`data: ${JSON.stringify(payload)}\n\n`);
      } catch {
        cleanupStream();
      }
    };

    const safeEnd = () => {
      cleanupStream();
      if (!res.writableEnded) {
        try {
          res.end();
        } catch {
          // ignore already-ended stream
        }
      }
    };

    const emitBundleIfDone = (snap: any) => {
      if (closed || res.writableEnded) return;
      const pid = snap.projectId || snap.result?.projectId;
      const rev = snap.rev || snap.result?.rev || 'rev1';
      const cleanSnap = sanitizeJobSnap(snap);
      if (snap.status === 'done' && pid) {
        const sovereignJob = ensureAutoSovereignForBuildJob(snap);
        const bundle = buildCadFabricPresentationBundle(pid, rev);
        sendEv({
          ...cleanSnap,
          projectId: pid,
          rev,
          done: true,
          aiSynthesis: sanitizePublicAiSynthesis(snap.result?.aiSynthesis) || bundle?.aiSynthesis || null,
          sovereignJobId: sovereignJob?.jobId || null,
          sovereignJob,
          bundle,
        });
        safeEnd();
      } else if (snap.status === 'done') {
        sendEv({ ...cleanSnap, done: true, aiSynthesis: sanitizePublicAiSynthesis(snap.result?.aiSynthesis) });
        safeEnd();
      } else if (snap.status === 'error') {
        sendEv({ ...cleanSnap, done: true });
        safeEnd();
      } else {
        sendEv({ ...cleanSnap, done: false });
      }
    };

    emitBundleIfDone(job);
    if (job.status !== 'running' || closed) return;

    heartbeat = setInterval(() => {
      if (closed || res.writableEnded) {
        cleanupStream();
        return;
      }
      const live = cadfabricRpc.getJob(jobId);
      if (!live) {
        safeEnd();
        return;
      }
      if (live.status === 'running') {
        sendEv({ ...sanitizeJobSnap(live), done: false });
      } else {
        emitBundleIfDone(live);
      }
    }, 2000);

    unsub = cadfabricRpc.subscribeJob(jobId, (snap) => {
      if (closed || res.writableEnded) return;
      emitBundleIfDone(snap);
    });
    req.on('close', cleanupStream);
  });

  app.get('/api/cadfabric/v2/projects/:projectId/dossier/plan', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query?.rev || 'rev1').trim();
      const mode = String(req.query?.mode || 'full').trim();
      const plan = await cadfabricRpc.call('dossier_plan_sheets', { project_dir: projectDir, rev, mode }, { timeoutMs: 60000 });
      res.json({ ok: true, plan });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể lập danh mục bản vẽ A3 đa bộ môn.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/dossier/build-parallel', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const mode = String(req.body?.mode || 'full').trim();
      const result = await cadfabricRpc.call(
        'dossier_run_parallel_agents',
        {
          project_dir: projectDir,
          rev,
          mode,
          parallel: req.body?.parallel !== false,
          assemble_master: req.body?.assembleMaster !== false,
          run_grader: req.body?.runGrader !== false,
        },
        { timeoutMs: 240000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, result, scorecard: result?.scorecard || null, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chạy 4 luồng agent xuất hồ sơ song song.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/dossier/grade', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const scorecard = await cadfabricRpc.call(
        'dossier_grade_quality',
        {
          project_dir: projectDir,
          rev,
          run_cold_sla_check: req.body?.runColdSlaCheck !== false,
          write_reports: req.body?.writeReports !== false,
          run_visual_critic: req.body?.runVisualCritic !== false,
          enable_vlm: req.body?.enableVlm !== false,
        },
        { timeoutMs: 240000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, scorecard, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chấm điểm chất lượng hồ sơ.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/dossier/sovereign/run', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const executionMode = String(req.body?.executionMode || 'agent_qa').trim();
    const maxRounds = Number.isFinite(Number(req.body?.maxRounds)) ? Number(req.body?.maxRounds) : 2;
    const job = cadfabricRpc.startAsyncJob(
      'dossier_run_sovereign_studio',
      {
        project_dir: projectDir,
        rev,
        execution_mode: executionMode,
        max_rounds: maxRounds,
        disciplines: Array.isArray(req.body?.disciplines) ? req.body.disciplines : ['KT', 'KC', 'MEP', 'DT'],
        custom_instruction: String(req.body?.customInstruction || '').trim(),
        enable_vlm: req.body?.enableVlm !== false,
        provider: isAdminRequest(req) ? String(req.body?.provider || 'auto') : 'auto',
        model: isAdminRequest(req) ? String(req.body?.model || 'auto') : 'auto',
        resume: Boolean(req.body?.resume),
        run_cold_sla_check: req.body?.runColdSlaCheck !== false,
      },
      { projectId, rev, step: 'dossier_run_sovereign_studio', timeoutMs: 1800000 }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.get('/api/cadfabric/v2/projects/:projectId/dossier/sovereign/status', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query?.rev || 'rev1').trim();
      const status = await cadfabricRpc.call('dossier_sovereign_status', { project_dir: projectDir, rev }, { timeoutMs: 30000 });
      const safeStatus = status && typeof status === 'object' ? { ...status } : status;
      if (safeStatus && typeof safeStatus === 'object') {
        delete (safeStatus as any).project_dir;
        delete (safeStatus as any).projectDir;
      }
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, status: safeStatus, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đọc trạng thái Sovereign Dossier.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/dossier/sheet-preview', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const sheetCode = String(req.body?.sheetCode || 'KT-02').trim();
      const r = await cadfabricRpc.call(
        'dossier_render_sheet',
        { project_dir: projectDir, rev, sheet_code: sheetCode, render_png: true },
        { timeoutMs: 60000 }
      );
      const toRelUrl = (absP: unknown) => {
        const s = String(absP || '');
        if (!s) return null;
        const rel = path.isAbsolute(s) ? path.relative(projectDir, s) : s;
        if (!rel || rel.startsWith('..')) return null;
        return `/api/cadfabric/projects/${encodeURIComponent(projectId)}/asset?path=${encodeURIComponent(rel.replace(/\\/g, '/'))}&v=${Date.now()}`;
      };
      res.json({
        ok: Boolean(r?.ok),
        sheetCode,
        pngUrl: toRelUrl(r?.png_path),
        pdfUrl: toRelUrl(r?.pdf_path),
        elapsed_s: r?.elapsed_s ?? null,
        source: r?.source || '',
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể render ảnh bản vẽ đơn tờ.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/dossier/refine', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const sheetCode = String(req.body?.sheetCode || '').trim();
    const instruction = String(req.body?.instruction || req.body?.message || '').trim();
    if (!instruction) {
      res.status(400).json({ ok: false, error: 'Vui lòng nhập yêu cầu tinh chỉnh bản vẽ.' });
      return;
    }
    const job = cadfabricRpc.startAsyncJob(
      'dossier_targeted_refine',
      {
        project_dir: projectDir,
        rev,
        sheet_code: sheetCode,
        instruction,
        discipline: req.body?.discipline || null,
        enable_vlm: req.body?.enableVlm !== false,
        provider: isAdminRequest(req) ? String(req.body?.provider || 'auto') : 'auto',
        model: isAdminRequest(req) ? String(req.body?.model || 'auto') : 'auto',
      },
      { projectId, rev, step: 'dossier_targeted_refine', timeoutMs: 900000 }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });
}
