import 'dotenv/config';
import path from 'path';
import express, { type NextFunction, type Request, type Response } from 'express';
import { performance } from 'perf_hooks';
import { createServer as createViteServer } from 'vite';
import { isAdminRequest } from './server/adminAccess.ts';
import { getOptionalAuthedAccount } from './server/authMiddleware.ts';
import {
  startTrashPurgeTimer,
  syncMemoryFromSqliteIfChanged,
} from './server/billingStore.ts';
import { cadfabricRpc } from './server/cadfabricRpc.ts';
import { APP_ROOT, IS_LIVE_OTP_PROVIDER, IS_LIVE_PAYMENT_GATEWAY, IS_PROD, PORT } from './server/config.ts';
import { registerAiArchitectRoutes } from './server/routes/aiArchitectRoutes.ts';
import { registerAuthRoutes } from './server/routes/authRoutes.ts';
import { registerBillingRoutes } from './server/routes/billingRoutes.ts';
import { registerCadFabricLegacyRoutes } from './server/routes/cadfabricLegacyRoutes.ts';
import { registerCadFabricV2Routes } from './server/routes/cadfabricV2Routes.ts';
import { registerProjectsRoutes } from './server/routes/projectsRoutes.ts';
import { registerSystemRoutes } from './server/routes/systemRoutes.ts';

async function startServer() {
  startTrashPurgeTimer();

  const app = express();
  app.disable('x-powered-by');
  app.use((_req: Request, res: Response, next: NextFunction) => {
    res.setHeader('Cross-Origin-Opener-Policy', 'same-origin');
    res.setHeader('Cross-Origin-Embedder-Policy', 'require-corp');
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    next();
  });

  app.use('/api/projects', express.json({ limit: '5mb' }));
  app.use('/api/cadfabric', express.json({ limit: '25mb' }));
  app.use('/api/ai/architect', express.json({ limit: '25mb' }));
  app.use(express.json({ limit: '100kb' }));

  app.use(['/api/auth', '/api/billing', '/api/projects', '/api/ai/architect', '/api/cadfabric'], (_req: Request, _res: Response, next: NextFunction) => {
    syncMemoryFromSqliteIfChanged();
    next();
  });

  app.use(['/api/projects', '/api/billing', '/api/cadfabric/v2', '/api/cadfabric/projects'], (req: Request, res: Response, next: NextFunction) => {
    if (!req.path.endsWith('/asset') && !req.path.endsWith('/thumb')) {
      res.setHeader('Cache-Control', 'no-store');
    }
    next();
  });

  app.use('/api/cadfabric', (req: Request, res: Response, next: NextFunction) => {
    // Timing header is debug data: only for admins (see /admin dashboard).
    if (!isAdminRequest(req)) {
      next();
      return;
    }
    const startMs = performance.now();
    const origJson = res.json.bind(res);
    res.json = ((body: any) => {
      if (!res.headersSent) {
        res.setHeader('X-Backend-Duration-Ms', (performance.now() - startMs).toFixed(1));
      }
      return origJson(body);
    }) as Response['json'];
    next();
  });

  // Register domain API routes in strict mount order
  registerSystemRoutes(app);
  registerAuthRoutes(app);
  registerBillingRoutes(app);
  registerAiArchitectRoutes(app);
  registerCadFabricLegacyRoutes(app);
  registerProjectsRoutes(app);
  registerCadFabricV2Routes(app);

  app.get('/favicon.ico', (_req: Request, res: Response) => {
    res.status(204).end();
  });

  // ---- Direct URL Stage Access Guard (prevents guests bypassing stage 03–10 via direct path) ----
  app.get(
    ['/stage/:stageId', '/stages/:stageId', '/giai-doan/:stageId', '/workspace/stage/:stageId'],
    (req: Request, res: Response) => {
      const stageId = Number(req.params.stageId);
      if (Number.isInteger(stageId) && stageId >= 1 && stageId <= 10) {
        const account = getOptionalAuthedAccount(req);
        if (stageId >= 3 && !account) {
          res.redirect(302, `/?requestedStage=${stageId}`);
          return;
        }
        res.redirect(302, `/?requestedStage=${stageId}`);
        return;
      }
      res.redirect(302, '/');
    }
  );

  // ---- Vite Dev Middleware or Static Production Build ----
  const publicDir = path.resolve(APP_ROOT, 'public');
  const distDir = path.resolve(APP_ROOT, 'dist');
  const wasmStaticOpts = {
    maxAge: IS_PROD ? '1d' : '1h',
    fallthrough: true,
    setHeaders: (res: Response, filePath: string) => {
      if (filePath.endsWith('.wasm')) {
        res.setHeader('Content-Type', 'application/wasm');
      }
      res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    },
  };
  app.use('/wasm', express.static(path.join(IS_PROD ? distDir : publicDir, 'wasm'), wasmStaticOpts));
  if (IS_PROD) {
    app.use('/wasm', express.static(path.join(publicDir, 'wasm'), wasmStaticOpts));
  }
  app.use('/wasm', (_req: Request, res: Response) => {
    res.status(404).end();
  });
  app.use('/assets', (_req: Request, res: Response, next: NextFunction) => {
    res.setHeader('Cross-Origin-Resource-Policy', 'cross-origin');
    next();
  });

  if (!IS_PROD) {
    app.use('/assets', express.static(path.join(publicDir, 'assets'), { maxAge: '1h', fallthrough: true }));
    app.use('/api', (_req: Request, res: Response) => {
      res.status(404).json({ ok: false, error: 'Không tìm thấy API endpoint.' });
    });
    const vite = await createViteServer({
      root: APP_ROOT,
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    app.use('/assets', express.static(path.join(distDir, 'assets'), { maxAge: '1d', fallthrough: true }));
    app.use('/assets', express.static(path.join(publicDir, 'assets'), { maxAge: '1d', fallthrough: true }));
    app.use('/assets', (_req: Request, res: Response) => {
      res.status(404).end();
    });
    app.use('/api', (_req: Request, res: Response) => {
      res.status(404).json({ ok: false, error: 'Không tìm thấy API endpoint.' });
    });
    app.use(express.static(distDir));
    app.get('*', (_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const httpServer = app.listen(PORT, '0.0.0.0', () => {
    console.log(
      `AI Architect server running on http://0.0.0.0:${PORT} (otp: ${IS_LIVE_OTP_PROVIDER ? 'live' : 'demo'}, payment: ${IS_LIVE_PAYMENT_GATEWAY ? 'live' : 'demo'})`
    );
  });
  httpServer.requestTimeout = 0;
  httpServer.keepAliveTimeout = 65000;
  const handleShutdown = () => {
    cadfabricRpc.shutdown();
    httpServer.close(() => process.exit(0));
  };
  process.once('SIGTERM', handleShutdown);
  process.once('SIGINT', handleShutdown);
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
