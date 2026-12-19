import type { Express, Request, Response } from 'express';
import {
  ensureAutoSovereignForBuildJob,
  ensureCadFabricProjectOwnerRecord,
  registerAutoSovereignJobMeta,
  resolveProjectOwnerKey,
} from '../authMiddleware.ts';
import { projectRepo } from '../billingStore.ts';
import {
  buildCadFabricPresentationBundle,
  getRuntimeProjectsRootDir,
  resolveProjectDir,
  sanitizePublicAiSynthesis,
} from '../cadfabricAdapter.ts';
import { cadfabricRpc } from '../cadfabricRpc.ts';

export function registerAiArchitectRoutes(app: Express): void {
  // ---- AI Architect Unified Workflow Routes (Backed by Sovereign Studio + OpenBIM) ----
  app.post('/api/ai/architect/exterior-2d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const payload = req.body || {};
      const requestedCfId = String(payload?.cadfabricProjectId || '').trim();
      if (requestedCfId && resolveProjectDir(requestedCfId) && !projectRepo.canAccessCadFabricProject(requestedCfId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
        return;
      }
      const result = await cadfabricRpc.call('ui_upsert_project', {
        projects_root: getRuntimeProjectsRootDir(),
        payload,
        build3d: false,
      });
      ensureCadFabricProjectOwnerRecord(ownerKey, result.projectId, payload, result.rev || 'rev1');
      const bundle = buildCadFabricPresentationBundle(result.projectId, result.rev || 'rev1');
      res.json({
        ok: true,
        projectId: result.projectId,
        rev: result.rev || 'rev1',
        houseTypeId: result.houseTypeId,
        imageUrl:
          payload?.exterior?.previewImageUrl ||
          payload?.previewImageUrl ||
          bundle?.project?.previewImageUrl ||
          bundle?.assets?.heroExterior ||
          null,
        templateId: payload?.templateId || payload?.selectedDesignTemplate?.templateId || null,
        summary: 'Đã đồng bộ phương án mặt tiền 2D với hệ thống kỹ thuật AI Architect.',
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể khởi tạo phương án 2D.',
      });
    }
  });

  app.post('/api/ai/architect/exterior-3d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const payload = req.body || {};
      const requestedCfId = String(payload?.cadfabricProjectId || '').trim();
      if (requestedCfId && resolveProjectDir(requestedCfId) && !projectRepo.canAccessCadFabricProject(requestedCfId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
        return;
      }
      const useAi = payload?.useAi !== false;
      if (payload?.async === true) {
        const job = cadfabricRpc.startAsyncJob(
          'ui_upsert_project',
          {
            projects_root: getRuntimeProjectsRootDir(),
            payload,
            build3d: true,
            useAi,
          },
          {
            rev: String(payload?.rev || 'rev1'),
            step: 'ai_build_3d',
            ownerKey,
            timeoutMs: 300000,
            onDone: (doneJob) => {
              ensureAutoSovereignForBuildJob(doneJob);
            },
          }
        );
        registerAutoSovereignJobMeta(job.jobId, ownerKey, payload);
        res.status(202).json({ ok: true, async: true, jobId: job.jobId, job });
        return;
      }

      const result = await cadfabricRpc.call(
        'ui_upsert_project',
        {
          projects_root: getRuntimeProjectsRootDir(),
          payload,
          build3d: true,
          useAi,
        },
        { timeoutMs: 300000 }
      );
      ensureCadFabricProjectOwnerRecord(ownerKey, result.projectId, payload, result.rev || 'rev1');
      const rev = result.rev || 'rev1';
      const bundle = buildCadFabricPresentationBundle(result.projectId, rev);
      let sovereignJob: any = null;
      const wantsAutoSovereign =
        payload?.autoSovereign === true || process.env.AI_ARCHITECT_AUTO_SOVEREIGN === '1';
      if (wantsAutoSovereign) {
        const projDir = resolveProjectDir(result.projectId);
        if (projDir) {
          sovereignJob = cadfabricRpc.startAsyncJob(
            'gauntlet_run_full_pipeline',
            {
              project_dir: projDir,
              rev,
              mode: 'sovereign',
              image_provider: 'agy_cli',
              agy_model: 'auto',
              samples: 16,
              force_regen_refs: false,
            },
            {
              projectId: result.projectId,
              rev,
              step: 'gauntlet_run_full_pipeline',
              timeoutMs: 5400000,
            }
          );
        }
      }
      res.json({
        ok: true,
        ready3D: true,
        projectId: result.projectId,
        rev,
        houseTypeId: result.houseTypeId,
        glbUrl: bundle?.assets?.glbUrl || null,
        aiSynthesis: sanitizePublicAiSynthesis(result.aiSynthesis) || bundle?.aiSynthesis || null,
        sovereignJobId: sovereignJob?.jobId || null,
        sovereignJob,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng mô hình 3D trên AI Architect.',
      });
    }
  });

  app.post('/api/ai/architect/stages/:stageId/run', async (req: Request, res: Response) => {
    const stageId = Math.max(1, Math.min(10, Number(req.params.stageId || req.body?.stageId) || 1));
    const payload = req.body || {};
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      let projectId = String(payload.cadfabricProjectId || '').trim();
      let rev = String(payload.rev || 'rev1').trim() || 'rev1';
      let projectDir = projectId ? resolveProjectDir(projectId) : null;
      if (projectDir && !projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án của tài khoản khác.' });
        return;
      }

      if (!projectDir) {
        const upserted = await cadfabricRpc.call(
          'ui_upsert_project',
          {
            projects_root: getRuntimeProjectsRootDir(),
            payload,
            build3d: stageId >= 2,
          },
          { timeoutMs: 90000 }
        );
        projectId = upserted.projectId;
        rev = upserted.rev || 'rev1';
        projectDir = upserted.projectDir || resolveProjectDir(projectId);
        ensureCadFabricProjectOwnerRecord(ownerKey, projectId, payload, rev);
      }

      if (!projectDir) {
        res.status(404).json({ ok: false, error: 'Không tìm thấy thư mục dự án AI Architect.' });
        return;
      }

      const stageResult = await cadfabricRpc.call(
        'ui_run_stage',
        {
          project_dir: projectDir,
          rev,
          stageId,
          payload,
        },
        { timeoutMs: 120000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({
        ok: true,
        stageId,
        projectId,
        rev,
        result: stageResult,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : `Không thể chạy Giai đoạn ${stageId} trên AI Architect.`,
      });
    }
  });

  app.post('/api/ai/architect/jobs', async (req: Request, res: Response) => {
    const payload = req.body || {};
    const stageId = Math.max(2, Math.min(10, Number(payload.stageId) || 2));
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      let projectId = String(payload.cadfabricProjectId || '').trim();
      let rev = String(payload.rev || 'rev1').trim() || 'rev1';
      let projectDir = projectId ? resolveProjectDir(projectId) : null;
      if (projectDir && !projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án của tài khoản khác.' });
        return;
      }
      const promptText = String(payload.prompt || '').trim();

      if (!projectDir) {
        const upserted = await cadfabricRpc.call(
          'ui_upsert_project',
          {
            projects_root: getRuntimeProjectsRootDir(),
            payload,
            build3d: true,
          },
          { timeoutMs: 90000 }
        );
        projectId = upserted.projectId;
        rev = upserted.rev || 'rev1';
        projectDir = upserted.projectDir || resolveProjectDir(projectId);
        ensureCadFabricProjectOwnerRecord(ownerKey, projectId, payload, rev);
      } else if (promptText) {
        await cadfabricRpc.call(
          'chat_edit',
          {
            project_dir: projectDir,
            rev,
            message: promptText,
            stageId,
          },
          { timeoutMs: 90000 }
        );
      }

      if (projectDir && stageId >= 4) {
        await cadfabricRpc.call(
          'ui_run_stage',
          {
            project_dir: projectDir,
            rev,
            stageId,
            payload,
          },
          { timeoutMs: 120000 }
        );
      }

      const bundle = projectId ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({
        ok: true,
        mode: 'live',
        jobId: `cf_job_${Date.now().toString(36)}`,
        draftId: payload.draftId || null,
        projectId,
        rev,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xử lý tác vụ thiết kế chuyên sâu.',
      });
    }
  });
}
