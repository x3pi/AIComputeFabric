/**
 * Lightweight HTTP Smoke Check for live AI Architect web endpoints.
 * Usage: node scripts/smoke_server_api.mjs [baseUrl]
 */
const base = process.argv[2] || 'http://127.0.0.1:3000';

async function check(path, expectedStatuses = [200]) {
  const res = await fetch(`${base}${path}`);
  const ok = expectedStatuses.includes(res.status);
  const body = await res.text();
  if (!ok) {
    throw new Error(`HTTP ${res.status} on ${path}: ${body.slice(0, 200)}`);
  }
  console.log(`PASS [${res.status}] ${path} (${body.length} bytes)`);
  return { status: res.status, body };
}

(async () => {
  await check('/api/cadfabric/projects');
  const bRes = await check('/api/cadfabric/projects/aa-arc-876751/bundle?rev=rev1');
  const bJson = JSON.parse(bRes.body);
  const delivIds = (bJson?.bundle?.assets?.deliverables || bJson?.assets?.deliverables || []).map((d) => d.id);
  const glbUrl = bJson?.bundle?.assets?.sovereignGlbUrl || bJson?.assets?.sovereignGlbUrl || null;
  const ttUrl = bJson?.bundle?.assets?.turntableVideoUrl || bJson?.assets?.turntableVideoUrl || null;
  console.log('BUNDLE_CHECK:', JSON.stringify({ deliverablesCount: delivIds.length, hasGlb: Boolean(glbUrl), hasTurntable: Boolean(ttUrl), hasDocTurntable: delivIds.includes('doc-turntable-video') }));
  await check('/api/cadfabric/v2/projects/aa-arc-876751/boq/pricebook-template.csv?rev=rev1');
  console.log('ALL_HTTP_SMOKE_OK');
})().catch((err) => {
  console.error('HTTP_SMOKE_FAIL:', err?.message || err);
  process.exit(1);
});
