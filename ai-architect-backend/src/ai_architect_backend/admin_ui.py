"""Standalone zero-dependency HTML Admin Dashboard for AI Architect Backend."""
from __future__ import annotations

ADMIN_HTML = r"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Architect Backend · Quản trị Model &amp; Worker</title>
  <style>
    :root {
      color-scheme: dark;
      --bg-0: #11161d;
      --bg-1: #18202a;
      --card: rgba(30, 38, 48, 0.86);
      --card-2: rgba(23, 29, 37, 0.92);
      --border: rgba(247, 245, 240, 0.14);
      --border-strong: rgba(244, 217, 174, 0.45);
      --text: #f7f5f0;
      --muted: rgba(247, 245, 240, 0.72);
      --champagne: #f4d9ae;
      --champagne-deep: #dcb574;
      --ok-bg: rgba(34, 197, 94, 0.16);
      --ok-bd: rgba(74, 222, 128, 0.45);
      --ok-fg: #bbf7d0;
      --warn-bg: rgba(245, 158, 11, 0.16);
      --warn-bd: rgba(251, 191, 36, 0.45);
      --warn-fg: #fde68a;
      --err-bg: rgba(239, 68, 68, 0.18);
      --err-bd: rgba(248, 113, 113, 0.48);
      --err-fg: #fecaca;
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      min-height: 100vh;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      color: var(--text);
      background:
        radial-gradient(1200px 600px at 12% -10%, rgba(244, 217, 174, 0.12), transparent 60%),
        radial-gradient(900px 520px at 88% 8%, rgba(114, 168, 216, 0.12), transparent 55%),
        linear-gradient(180deg, var(--bg-0) 0%, var(--bg-1) 100%);
      line-height: 1.45;
    }

    .wrap {
      max-width: 1220px;
      margin: 0 auto;
      padding: 26px 22px 46px;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }

    .topbar {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
      padding: 18px 20px;
      border-radius: 16px;
      background: var(--card);
      border: 1px solid var(--border);
      backdrop-filter: blur(16px);
    }

    .eyebrow {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--champagne);
    }

    h1 {
      margin: 4px 0 6px;
      font-size: 22px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }

    .sub {
      margin: 0;
      font-size: 13px;
      color: var(--muted);
      max-width: 740px;
    }

    .head-actions {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }

    button { font-family: inherit; cursor: pointer; }

    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 9px 14px;
      border-radius: 10px;
      font-size: 13px;
      font-weight: 600;
      color: var(--text);
      background: rgba(247, 245, 240, 0.09);
      border: 1px solid rgba(247, 245, 240, 0.22);
      transition: background 0.16s ease, border-color 0.16s ease, transform 0.12s ease;
    }

    .btn:hover:not(:disabled) {
      background: rgba(247, 245, 240, 0.16);
      border-color: var(--border-strong);
      transform: translateY(-1px);
    }

    .btn:disabled { opacity: 0.55; cursor: not-allowed; }

    .btn-primary {
      background: linear-gradient(135deg, var(--champagne) 0%, var(--champagne-deep) 100%);
      border-color: rgba(244, 217, 174, 0.9);
      color: #151920;
    }

    .btn-primary:hover:not(:disabled) {
      background: linear-gradient(135deg, #faebd0 0%, var(--champagne) 100%);
      border-color: #ffffff;
    }

    .btn-sm { padding: 6px 11px; font-size: 12px; border-radius: 8px; }

    .btn-danger {
      background: var(--err-bg);
      border-color: var(--err-bd);
      color: var(--err-fg);
    }

    .btn-danger:hover:not(:disabled) {
      background: rgba(239, 68, 68, 0.28);
      border-color: #fca5a5;
    }

    .banner {
      padding: 11px 15px;
      border-radius: 12px;
      font-size: 13px;
      border: 1px solid var(--border);
      background: var(--card);
    }

    .banner.is-ok { background: var(--ok-bg); border-color: var(--ok-bd); color: var(--ok-fg); }
    .banner.is-err { background: var(--err-bg); border-color: var(--err-bd); color: var(--err-fg); }

    .test-box {
      padding: 13px 16px;
      border-radius: 12px;
      background: var(--card-2);
      border: 1px solid var(--border-strong);
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .test-box.is-ok { border-color: var(--ok-bd); }
    .test-box.is-fail { border-color: var(--err-bd); }

    .test-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 13px; }
    .latency { margin-left: auto; font-size: 12px; font-weight: 600; color: var(--champagne); }
    .test-msg { margin: 0; font-size: 12.5px; color: rgba(247, 245, 240, 0.88); }

    .kpis {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
    }

    .kpi-card {
      padding: 14px 16px;
      border-radius: 14px;
      background: var(--card);
      border: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .kpi-label {
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
    }

    .kpi-val { font-size: 14.5px; font-weight: 700; color: var(--champagne); }
    .kpi-meta { font-size: 11.5px; color: var(--muted); }

    .cli-list { display: flex; flex-direction: column; gap: 5px; }
    .cli-row { display: flex; align-items: center; justify-content: space-between; font-size: 12px; }
    .py-chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 2px; }

    .chip {
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      font-style: normal;
      background: rgba(247, 245, 240, 0.08);
      border: 1px solid rgba(247, 245, 240, 0.16);
      color: var(--text);
    }

    .chip.is-ok { background: var(--ok-bg); border-color: var(--ok-bd); color: var(--ok-fg); }
    .chip.is-warn { background: var(--warn-bg); border-color: var(--warn-bd); color: var(--warn-fg); }
    .chip.is-off, .chip.is-fail { background: var(--err-bg); border-color: var(--err-bd); color: var(--err-fg); }

    .section { display: flex; flex-direction: column; gap: 10px; }

    .sec-head {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }

    .sec-head h2 { margin: 0; font-size: 16px; font-weight: 700; }
    .sec-head span { font-size: 12px; color: var(--muted); }

    .presets-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
    }

    .preset-card {
      text-align: left;
      padding: 14px 16px;
      border-radius: 14px;
      background: var(--card);
      border: 1px solid var(--border);
      color: var(--text);
      transition: border-color 0.16s ease, background 0.16s ease, transform 0.14s ease;
    }

    .preset-card:hover:not(:disabled) { border-color: var(--border-strong); transform: translateY(-1px); }
    .preset-card.is-active { background: rgba(244, 217, 174, 0.13); border-color: rgba(244, 217, 174, 0.65); }
    .preset-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
    .preset-card p { margin: 0; font-size: 12px; color: var(--muted); }

    .roles-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }

    .panel-card {
      padding: 16px 18px;
      border-radius: 14px;
      background: var(--card);
      border: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 11px;
    }

    .role-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
    .role-tag { font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; color: var(--champagne); }
    .role-head h3 { margin: 2px 0 0; font-size: 14.5px; font-weight: 700; }

    .field { display: flex; flex-direction: column; gap: 5px; }
    .field > span { font-size: 11.5px; color: var(--muted); }

    .field input,
    .field select {
      width: 100%;
      padding: 8px 10px;
      border-radius: 9px;
      border: 1px solid rgba(247, 245, 240, 0.2);
      background: var(--card-2);
      color: var(--text);
      font-size: 13px;
      font-family: inherit;
    }

    .field input:focus,
    .field select:focus { outline: none; border-color: var(--champagne); }

    .check {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 12.5px;
      color: rgba(247, 245, 240, 0.88);
      cursor: pointer;
    }

    .roles-save-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      padding: 12px 16px;
      border-radius: 12px;
      background: var(--card-2);
      border: 1px solid var(--border);
    }

    .roles-save-bar span { font-size: 12px; color: var(--muted); }

    .providers-list {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }

    .prov-item {
      padding: 13px 15px;
      border-radius: 12px;
      background: var(--card-2);
      border: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }

    .prov-top {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 8px;
    }

    .prov-title { font-size: 14px; font-weight: 700; color: var(--text); }
    .prov-meta { font-size: 12px; color: var(--muted); word-break: break-all; }
    .prov-badges { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .prov-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 2px; }

    .empty-box {
      padding: 14px 16px;
      border-radius: 12px;
      border: 1px dashed rgba(247, 245, 240, 0.22);
      background: rgba(20, 26, 34, 0.55);
      font-size: 13px;
      color: var(--muted);
    }

    .llm-form-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }

    .llm-form-actions {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      padding-top: 4px;
    }

    .llm-form-left { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }

    .auth-card {
      max-width: 480px;
      margin: 60px auto;
      padding: 22px;
      border-radius: 16px;
      background: var(--card);
      border: 1px solid var(--border-strong);
      display: flex;
      flex-direction: column;
      gap: 12px;
    }

    .tabs {
      display: inline-flex;
      gap: 6px;
      padding: 5px;
      border-radius: 12px;
      background: rgba(20, 26, 34, 0.72);
      border: 1px solid var(--border);
      align-self: flex-start;
      flex-wrap: wrap;
    }

    .tab-btn {
      padding: 8px 15px;
      border-radius: 9px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--muted);
      font-size: 13px;
      font-weight: 600;
      transition: all 0.15s ease;
    }

    .tab-btn:hover { color: var(--text); background: rgba(247, 245, 240, 0.06); }
    .tab-btn.is-active {
      background: rgba(244, 217, 174, 0.16);
      border-color: rgba(244, 217, 174, 0.5);
      color: var(--champagne);
    }

    .toolbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }

    .search-input {
      min-width: 280px;
      flex: 1;
      max-width: 420px;
      padding: 8px 12px;
      border-radius: 9px;
      border: 1px solid rgba(247, 245, 240, 0.2);
      background: var(--card-2);
      color: var(--text);
      font-size: 13px;
      font-family: inherit;
    }

    .table-wrap {
      overflow-x: auto;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: var(--card-2);
    }

    table.tbl {
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
    }

    .tbl th, .tbl td {
      text-align: left;
      padding: 10px 12px;
      border-bottom: 1px solid rgba(247, 245, 240, 0.08);
      vertical-align: middle;
    }

    .tbl th {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      background: rgba(255, 255, 255, 0.02);
    }

    .tbl tr:last-child td { border-bottom: none; }
    .row-actions { display: flex; flex-wrap: wrap; gap: 6px; }

    .edit-box {
      padding: 15px 16px;
      border-radius: 12px;
      background: rgba(244, 217, 174, 0.07);
      border: 1px solid var(--border-strong);
      display: flex;
      flex-direction: column;
      gap: 10px;
    }

    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 11.5px;
      padding: 1px 5px;
      border-radius: 5px;
      background: rgba(247, 245, 240, 0.08);
      color: var(--champagne);
    }

    @media (max-width: 1020px) {
      .kpis, .presets-grid, .providers-list { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }

    @media (max-width: 720px) {
      .kpis, .presets-grid, .roles-grid, .providers-list, .llm-form-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <main class="wrap" id="app">
    <div class="banner">Đang kết nối tới AI Architect Backend...</div>
  </main>

  <script>
    (() => {
      const PROVIDER_LABELS = {
        auto: 'Tự động (Ưu tiên CLI / OpenAI LLM khả dụng)',
        agy: 'Antigravity CLI (agy)',
        claude: 'Claude Code CLI (claude — hỗ trợ haiku nhẹ)',
        codex: 'Codex CLI (codex)',
        nlp_rules: 'NLP Nội bộ (0ms, Offline)',
        cv_only: 'OpenCV Cục bộ (Offline)',
        off: 'Tắt AI Planner (Chỉ dùng thông số BIM)',
      };

      const EFFORT_OPTIONS = [
        { value: '', label: 'Mặc định' },
        { value: 'low', label: 'Thấp / Nhanh (low)' },
        { value: 'medium', label: 'Trung bình (medium)' },
        { value: 'high', label: 'Cao (high)' },
        { value: 'xhigh', label: 'Rất cao (xhigh)' },
        { value: 'max', label: 'Tối đa (max)' },
        { value: 'think', label: 'Bật suy luận (think)' },
        { value: 'nothink', label: 'Tắt suy luận (nothink)' },
      ];

      const esc = (v) =>
        String(v ?? '')
          .replace(/&/g, '&amp;')
          .replace(/</g, '&lt;')
          .replace(/>/g, '&gt;')
          .replace(/"/g, '&quot;')
          .replace(/'/g, '&#39;');

      const emptyProviderForm = () => ({
        editingId: '',
        name: '',
        url: '',
        model: '',
        apiKey: '',
        vision: false,
        enabled: true,
        hasExistingKey: false,
        maskedKey: '',
      });

      const state = {
        activeTab: 'models',
        loading: true,
        usersLoading: false,
        saving: false,
        restarting: false,
        testingRole: '',
        needsToken: false,
        tokenInput: '',
        overview: null,
        usersOverview: null,
        dirtyRoles: false,
        userSearch: '',
        editingUser: null,
        confirmDeleteUser: '',
        confirmPurgeProjects: false,
        draft: null,
        providerForm: emptyProviderForm(),
        testResult: null,
        banner: '',
        error: '',
      };

      const clone = (x) => {
        try { return x ? JSON.parse(JSON.stringify(x)) : null; } catch { return x || null; }
      };

      const getToken = () => {
        try { return window.sessionStorage.getItem('aa_backend_admin_token') || ''; } catch { return ''; }
      };

      const setToken = (tok) => {
        try {
          if (tok) window.sessionStorage.setItem('aa_backend_admin_token', tok);
          else window.sessionStorage.removeItem('aa_backend_admin_token');
        } catch {}
      };

      const authHeaders = () => {
        const h = { 'Content-Type': 'application/json' };
        const tok = getToken();
        if (tok) h['Authorization'] = 'Bearer ' + tok;
        return h;
      };

      function formatProviderLabel(prov, openaiProviders) {
        if (PROVIDER_LABELS[prov]) return PROVIDER_LABELS[prov];
        if (String(prov || '').startsWith('openai:')) {
          const id = prov.slice(7);
          const found = (openaiProviders || []).find((p) => p.id === id);
          return found ? `${found.name} (OpenAI · ${id})` : prov;
        }
        return prov || 'auto';
      }

      function buildModelSuggestions(catalog, provider) {
        const seen = new Set();
        const out = [];
        const addAll = (arr) => {
          for (const it of arr || []) {
            const s = String(it || '').trim();
            if (s && !seen.has(s)) { seen.add(s); out.push(s); }
          }
        };
        const cli = catalog?.cliTools || {};
        const openaiCat = catalog?.openaiProviders || {};
        if (String(provider || '').startsWith('openai:')) {
          const pid = provider.slice(7);
          if (openaiCat[pid]?.model) addAll([openaiCat[pid].model]);
          addAll(openaiCat[pid]?.models);
        } else if (provider && cli[provider]?.models) {
          addAll(cli[provider].models);
        } else {
          addAll(cli.agy?.models);
          addAll(cli.claude?.models);
          addAll(cli.codex?.models);
          for (const p of Object.values(openaiCat)) addAll(p?.models);
        }
        return out;
      }

      function renderRoleSelectOptions(builtinList, selected, openaiProviders) {
        const baseOpts = (builtinList || [])
          .map((v) => `<option value="${esc(v)}" ${v === selected ? 'selected' : ''}>${esc(PROVIDER_LABELS[v] || v)}</option>`)
          .join('');
        const customList = openaiProviders || [];
        if (!customList.length) return baseOpts;
        const customOpts = customList
          .map((p) => {
            const val = `openai:${p.id}`;
            return `<option value="${esc(val)}" ${val === selected ? 'selected' : ''}>${esc(p.name)} (${esc(p.model || p.id)})</option>`;
          })
          .join('');
        return `${baseOpts}<optgroup label="LLM chuẩn OpenAI đã thêm">${customOpts}</optgroup>`;
      }

      const renderEfforts = (selected) =>
        EFFORT_OPTIONS.map((o) => `<option value="${esc(o.value)}" ${o.value === (selected || '') ? 'selected' : ''}>${esc(o.label)}</option>`).join('');

      const renderDatalist = (id, models) =>
        `<datalist id="${esc(id)}">${(models || []).map((m) => `<option value="${esc(m)}"></option>`).join('')}</datalist>`;

      function render() {
        const root = document.getElementById('app');
        if (!root) return;

        if (state.needsToken) {
          root.innerHTML = `
            <section class="auth-card">
              <span class="eyebrow">AI ARCHITECT BACKEND · BẢO MẬT ADMIN</span>
              <h1 style="margin:0;font-size:19px">Nhập Admin / Backend Token</h1>
              <p class="sub">Server backend đang bật xác thực Bearer Token (<code>AI_ARCHITECT_ADMIN_TOKEN</code> hoặc <code>AI_ARCHITECT_BACKEND_TOKEN</code>).</p>
              ${state.error ? `<div class="banner is-err">${esc(state.error)}</div>` : ''}
              <label class="field">
                <span>Bearer Token</span>
                <input type="password" id="admin-token-input" value="${esc(state.tokenInput)}" placeholder="Dán token quản trị..." />
              </label>
              <button type="button" class="btn btn-primary" data-action="submit-token">Mở khóa Dashboard</button>
            </section>
          `;
          return;
        }

        const ov = state.overview || {};
        const cfg = state.draft || ov.config || {};
        const cat = ov.catalog || {};
        const rt = ov.runtime || {};
        const workers = ov.workers || {};
        const fast = workers.fast || { poolSize: 0, activeWorkers: 0, busyWorkers: 0, queued: 0, completed: 0 };
        const heavy = workers.heavy || { poolSize: 0, activeWorkers: 0, busyWorkers: 0, queued: 0, completed: 0 };
        const cli = cat.cliTools || {};
        const openaiCat = cat.openaiProviders || {};
        const openaiList = cfg.openaiProviders || [];
        const engines = cat.engines || {};
        const blender = engines.blender || {};
        const py = engines.python || {};
        const roles = cfg.roles || {};
        const planner = roles.planner || { provider: 'claude', model: 'sonnet', effort: 'medium' };
        const vision = roles.vision || { provider: 'claude', model: 'sonnet', effort: '', enabled: true };
        const chatFast = roles.chat_fast || { provider: 'claude', model: 'haiku', effort: 'low' };
        const renderCfg = roles.render || { engine: 'blender_cycles', previewSamples: 16, autoCyclesOnBuild: true };
        const presets = cat.presets || [
          { id: 'fast', label: 'Nhanh & Tiết kiệm', description: 'Claude nhẹ (haiku) cho Planner + OpenCV cục bộ + Standalone GLB tức thì.' },
          { id: 'balanced', label: 'Cân bằng khuyên dùng', description: 'Claude Sonnet (medium) cho Planner/Vision + Claude Haiku cho Chat nhanh + Cycles 16 samples.' },
          { id: 'quality', label: 'Chất lượng cao', description: 'Claude Sonnet suy luận sâu (high) + Vision Claude + Claude Haiku chat + Cycles 32 samples.' },
        ];

        const onlineOpenaiCount = Object.values(openaiCat).filter((p) => p?.reachable).length;

        const bannerHtml = state.error
          ? `<div class="banner is-err"><strong>Lỗi:</strong> ${esc(state.error)}</div>`
          : state.banner
            ? `<div class="banner is-ok">${esc(state.banner)}</div>`
            : '';

        const testHtml = state.testingRole
          ? `<div class="test-box">Đang kiểm tra kết nối tới <strong>${esc(state.testingRole)}</strong>...</div>`
          : state.testResult
            ? `<div class="test-box ${state.testResult.ok ? 'is-ok' : 'is-fail'}">
                 <div class="test-head">
                   <span class="chip ${state.testResult.ok ? 'is-ok' : 'is-fail'}">${state.testResult.ok ? 'KẾT NỐI THÀNH CÔNG' : 'KẾT NỐI THẤT BẠI'}</span>
                   <strong>${esc(state.testResult.provider || '')}${state.testResult.model ? ' · ' + esc(state.testResult.model) : ''}</strong>
                   <span class="latency">${esc(state.testResult.latencyMs ?? 0)} ms</span>
                 </div>
                 <p class="test-msg">${esc(state.testResult.ok ? state.testResult.replyPreview : state.testResult.error)}</p>
               </div>`
            : '';

        const cliRows = ['agy', 'claude', 'codex'].map((id) => {
          const t = cli[id] || {};
          const cls = t.installed ? (t.authOk ? 'is-ok' : 'is-warn') : 'is-off';
          const txt = t.installed ? (t.authOk ? 'Sẵn sàng' : 'Chưa đăng nhập') : 'Chưa cài';
          return `<div class="cli-row"><span>${esc(id.toUpperCase())}</span><em class="chip ${cls}">${esc(txt)}</em></div>`;
        }).join('');

        const pyChips = Object.entries(py).map(([k, ok]) => `<span class="chip ${ok ? 'is-ok' : 'is-off'}">${esc(k)}</span>`).join('');
        const pf = state.providerForm;

        const providerCardsHtml = openaiList.length
          ? `<div class="providers-list">
              ${openaiList.map((p) => {
                const info = openaiCat[p.id] || {};
                const online = Boolean(info.reachable);
                const statusChip = !p.enabled
                  ? '<span class="chip is-off">Đang tắt</span>'
                  : online
                    ? `<span class="chip is-ok">Online (${(info.models || []).length} model)</span>`
                    : `<span class="chip is-warn">Chưa kết nối / Lỗi probe</span>`;
                return `
                  <article class="prov-item">
                    <div class="prov-top">
                      <div>
                        <div class="prov-title">${esc(p.name)}</div>
                        <div class="prov-meta"><code>openai:${esc(p.id)}</code> · Model: <strong>${esc(p.model || '(mặc định server)')}</strong></div>
                        <div class="prov-meta">${esc(p.url)}</div>
                      </div>
                      <div class="prov-badges">
                        ${statusChip}
                        ${p.vision ? '<span class="chip is-ok">Vision</span>' : ''}
                        <span class="chip">${p.hasKey ? 'Key: ' + esc(p.maskedKey) : 'Không cần key'}</span>
                      </div>
                    </div>
                    <div class="prov-actions">
                      <button type="button" class="btn btn-sm" data-test-provider="${esc(p.id)}">Kiểm tra</button>
                      <button type="button" class="btn btn-sm" data-edit-provider="${esc(p.id)}">Sửa</button>
                      <button type="button" class="btn btn-sm btn-danger" data-delete-provider="${esc(p.id)}">Xóa</button>
                    </div>
                  </article>
                `;
              }).join('')}
            </div>`
          : `<div class="empty-box">Chưa có LLM chuẩn OpenAI nào được thêm. Hiện hệ thống dùng Claude nhẹ (<code>claude:haiku</code>) và các CLI có sẵn; bạn có thể thêm bất kỳ LLM chuẩn OpenAI nào (OpenAI, DeepSeek, Groq, vLLM, Ollama, LiteLLM...) ở biểu mẫu bên dưới.</div>`;

        root.innerHTML = `
          <header class="topbar">
            <div>
              <span class="eyebrow">AI ARCHITECT BACKEND · ${esc(window.location.host)} · PID ${esc(rt.pid || '—')} · Python ${esc(rt.python || '—')}</span>
              <h1>Bảng điều khiển Backend &amp; Điều phối Model AI</h1>
              <p class="sub">Trang quản trị độc lập tách khỏi Web người dùng. Quản lý Model AI, danh sách LLM chuẩn OpenAI, tài khoản người dùng &amp; dự án trên cùng một địa chỉ backend.</p>
            </div>
            <div class="head-actions">
              <button type="button" class="btn" data-action="refresh" ${state.loading || state.usersLoading ? 'disabled' : ''}>${state.loading || state.usersLoading ? 'Đang tải...' : 'Làm mới trạng thái'}</button>
              <button type="button" class="btn" data-action="restart-workers" ${state.restarting ? 'disabled' : ''}>${state.restarting ? 'Đang khởi động lại...' : 'Khởi động lại Worker Python'}</button>
            </div>
          </header>

          <nav class="tabs" aria-label="Phân hệ quản trị">
            <button type="button" class="tab-btn ${state.activeTab === 'models' ? 'is-active' : ''}" data-tab="models">Model AI &amp; Worker</button>
            <button type="button" class="tab-btn ${state.activeTab === 'users' ? 'is-active' : ''}" data-tab="users">Người dùng &amp; Dự án${state.usersOverview?.summary ? ` (${esc(state.usersOverview.summary.totalAccounts)} user · ${esc(state.usersOverview.summary.totalProjects)} dự án)` : ''}</button>
          </nav>

          ${bannerHtml}
          ${testHtml}

          ${state.activeTab === 'users' ? renderUsersTab() : `

          <section class="kpis">
            <article class="kpi-card">
              <span class="kpi-label">Preset &amp; Planner Active</span>
              <strong class="kpi-val">${esc(formatProviderLabel(planner.provider, openaiList))}</strong>
              <small class="kpi-meta">Preset: <b>${esc(cfg.activePreset || 'balanced')}</b> · Chat nhanh: <b>${esc(formatProviderLabel(chatFast.provider, openaiList))}${chatFast.model ? ' (' + esc(chatFast.model) + ')' : ''}</b></small>
            </article>
            <article class="kpi-card">
              <span class="kpi-label">Worker Pool (${esc(workers.mode || 'http-backend')})</span>
              <strong class="kpi-val">Fast ${esc(fast.busyWorkers)}/${esc(fast.poolSize)} · Heavy ${esc(heavy.busyWorkers)}/${esc(heavy.poolSize)}</strong>
              <small class="kpi-meta">Live: ${esc((fast.activeWorkers || 0) + (heavy.activeWorkers || 0))} tiến trình · Xong: ${esc((fast.completed || 0) + (heavy.completed || 0))} · Hàng đợi: ${esc((fast.queued || 0) + (heavy.queued || 0))}</small>
            </article>
            <article class="kpi-card">
              <span class="kpi-label">AI CLI &amp; LLM chuẩn OpenAI</span>
              <div class="cli-list">${cliRows}</div>
              <small class="kpi-meta">OpenAI-compatible đã thêm: <b>${esc(openaiList.length)}</b> (${esc(onlineOpenaiCount)} online)</small>
            </article>
            <article class="kpi-card">
              <span class="kpi-label">Blender &amp; Engine BIM Python</span>
              <strong class="kpi-val">${blender.installed ? esc(blender.version || 'Blender sẵn sàng') : 'Chưa tìm thấy Blender'}</strong>
              <div class="py-chips">${pyChips || '<span class="chip is-off">Đang dò...</span>'}</div>
            </article>
          </section>

          <section class="section">
            <div class="sec-head">
              <h2>Chế độ điều phối nhanh (1-Click Presets)</h2>
              <span>File cấu hình: <code>${esc(cfg._configPath || '~/.config/ai-architect/models.json')}</code></span>
            </div>
            <div class="presets-grid">
              ${presets.map((p) => {
                const act = (cfg.activePreset || 'balanced') === p.id;
                return `
                  <button type="button" class="preset-card ${act ? 'is-active' : ''}" data-preset="${esc(p.id)}" ${state.saving ? 'disabled' : ''}>
                    <div class="preset-top">
                      <strong>${esc(p.label)}</strong>
                      <span class="chip ${act ? 'is-ok' : ''}">${act ? 'Đang dùng' : 'Áp dụng'}</span>
                    </div>
                    <p>${esc(p.description)}</p>
                  </button>
                `;
              }).join('')}
            </div>
          </section>

          <section class="section">
            <div class="sec-head">
              <h2>Phân bổ Model theo từng vai trò hệ thống</h2>
              <span>Chọn CLI, Claude nhẹ (<code>haiku</code>), hoặc bất kỳ LLM chuẩn OpenAI nào bạn đã thêm bên dưới</span>
            </div>
            <div class="roles-grid">
              <div class="panel-card">
                <div class="role-head">
                  <div>
                    <span class="role-tag">01 · PLANNER</span>
                    <h3>Kiến trúc sư trưởng 3D (GĐ 01–02)</h3>
                  </div>
                  <button type="button" class="btn btn-sm" data-test-role="planner">Kiểm tra</button>
                </div>
                <label class="field">
                  <span>Nhà cung cấp (Provider)</span>
                  <select data-admin-field="roles.planner.provider">
                    ${renderRoleSelectOptions(cat.allowed?.planner || ['auto', 'agy', 'claude', 'codex', 'nlp_rules', 'off'], planner.provider, openaiList)}
                  </select>
                </label>
                <label class="field">
                  <span>Tên Model cụ thể (để trống = mặc định)</span>
                  <input type="text" list="dl-planner" data-admin-field="roles.planner.model" value="${esc(planner.model || '')}" placeholder="vd: haiku, sonnet, gemini-3-pro, deepseek-chat..." />
                  ${renderDatalist('dl-planner', buildModelSuggestions(cat, planner.provider))}
                </label>
                <label class="field">
                  <span>Mức suy luận (Effort)</span>
                  <select data-admin-field="roles.planner.effort">
                    ${renderEfforts(planner.effort)}
                  </select>
                </label>
              </div>

              <div class="panel-card">
                <div class="role-head">
                  <div>
                    <span class="role-tag">02 · VISION VLM</span>
                    <h3>Phân tích ảnh tham chiếu 2D → 3D</h3>
                  </div>
                  <button type="button" class="btn btn-sm" data-test-role="vision">Kiểm tra</button>
                </div>
                <label class="field">
                  <span>Engine thị giác (Vision Provider)</span>
                  <select data-admin-field="roles.vision.provider">
                    ${renderRoleSelectOptions(cat.allowed?.vision || ['auto', 'agy', 'claude', 'codex', 'cv_only'], vision.provider, openaiList)}
                  </select>
                </label>
                <label class="field">
                  <span>Model Vision (để trống = mặc định)</span>
                  <input type="text" list="dl-vision" data-admin-field="roles.vision.model" value="${esc(vision.model || '')}" placeholder="vd: gemini-2.5-pro, gpt-4o, sonnet..." />
                  ${renderDatalist('dl-vision', buildModelSuggestions(cat, vision.provider))}
                </label>
                <label class="check">
                  <input type="checkbox" data-admin-field="roles.vision.enabled" ${vision.enabled !== false && vision.provider !== 'cv_only' ? 'checked' : ''} />
                  <span>Bật AI VLM đọc ảnh phối cảnh (tắt để chỉ dùng OpenCV nhanh)</span>
                </label>
              </div>

              <div class="panel-card">
                <div class="role-head">
                  <div>
                    <span class="role-tag">03 · CHAT NHANH</span>
                    <h3>Phân tích hội thoại &amp; lệnh chỉnh sửa</h3>
                  </div>
                  <button type="button" class="btn btn-sm" data-test-role="chat_fast">Kiểm tra</button>
                </div>
                <label class="field">
                  <span>Provider xử lý câu lệnh (mặc định Claude nhẹ)</span>
                  <select data-admin-field="roles.chat_fast.provider">
                    ${renderRoleSelectOptions(cat.allowed?.chat_fast || ['claude', 'nlp_rules', 'agy', 'codex'], chatFast.provider, openaiList)}
                  </select>
                </label>
                <label class="field">
                  <span>Model Chat (khuyên dùng: <code>haiku</code> / model nhanh)</span>
                  <input type="text" list="dl-chat" data-admin-field="roles.chat_fast.model" value="${esc(chatFast.model || '')}" placeholder="vd: haiku, claude-haiku-4-5-20251001, gpt-4o-mini..." />
                  ${renderDatalist('dl-chat', buildModelSuggestions(cat, chatFast.provider))}
                </label>
                <label class="field">
                  <span>Mức suy luận</span>
                  <select data-admin-field="roles.chat_fast.effort">
                    ${renderEfforts(chatFast.effort)}
                  </select>
                </label>
              </div>

              <div class="panel-card">
                <div class="role-head">
                  <div>
                    <span class="role-tag">04 · RENDER PBR</span>
                    <h3>Blender 4.2 Cycles &amp; Standalone GLB</h3>
                  </div>
                </div>
                <label class="field">
                  <span>Engine kết xuất mặc định</span>
                  <select data-admin-field="roles.render.engine">
                    <option value="blender_cycles" ${renderCfg.engine !== 'standalone_glb' ? 'selected' : ''}>Blender 4.2 Cycles + OpenImageDenoise</option>
                    <option value="standalone_glb" ${renderCfg.engine === 'standalone_glb' ? 'selected' : ''}>Standalone GLB tức thì (Bỏ qua Cycles)</option>
                  </select>
                </label>
                <label class="field">
                  <span>Số mẫu Cycles khi dựng mới (Preview Samples: 4–128)</span>
                  <input type="number" min="4" max="128" step="4" data-admin-field="roles.render.previewSamples" value="${esc(renderCfg.previewSamples ?? 16)}" />
                </label>
                <label class="check">
                  <input type="checkbox" data-admin-field="roles.render.autoCyclesOnBuild" ${renderCfg.autoCyclesOnBuild !== false ? 'checked' : ''} />
                  <span>Tự động render 3 góc phối cảnh Cycles ngay khi dựng 3D</span>
                </label>
              </div>
            </div>
            <div class="roles-save-bar">
              <span>${state.dirtyRoles ? '<strong style="color:var(--warn-fg)">Có thay đổi chưa lưu!</strong> Nhấn nút bên phải để ghi cấu hình xuống backend.' : 'Nhấn lưu sau khi điều chỉnh các thẻ vai trò phía trên (không cần thêm lại LLM).'}</span>
              <button type="button" class="btn btn-primary" data-action="save-roles" ${state.saving ? 'disabled' : ''}>${state.saving ? 'Đang lưu...' : (state.dirtyRoles ? 'Lưu phân bổ vai trò *' : 'Lưu phân bổ vai trò')}</button>
            </div>
          </section>

          <section class="panel-card">
            <div class="sec-head">
              <h2>Danh sách LLM chuẩn OpenAI (Thêm / Sửa / Xóa)</h2>
              <span>Mọi endpoint OpenAI-compatible (OpenAI, DeepSeek, Groq, Ollama, vLLM, OpenRouter...) — API key lưu tách riêng tại <code>secrets.json</code> (chmod 0600)</span>
            </div>

            ${providerCardsHtml}

            <div style="border-top:1px solid var(--border); padding-top:12px; margin-top:4px;">
              <div class="sec-head" style="margin-bottom:10px;">
                <h2 style="font-size:14.5px;">${pf.editingId ? `Đang sửa LLM: ${esc(pf.name || pf.editingId)}` : 'Thêm LLM chuẩn OpenAI mới'}</h2>
                ${pf.editingId ? '<button type="button" class="btn btn-sm" data-action="cancel-edit-provider">Hủy sửa</button>' : ''}
              </div>
              <div class="llm-form-grid">
                <label class="field">
                  <span>Tên hiển thị (vd: OpenAI GPT-4o Mini, DeepSeek V3...)</span>
                  <input type="text" data-prov-field="name" value="${esc(pf.name)}" placeholder="vd: DeepSeek V3" />
                </label>
                <label class="field">
                  <span>Endpoint URL (hỗ trợ .../v1 hoặc .../v1/chat/completions)</span>
                  <input type="url" data-prov-field="url" value="${esc(pf.url)}" placeholder="https://api.openai.com/v1" />
                </label>
                <label class="field">
                  <span>Tên Model mặc định</span>
                  <input type="text" data-prov-field="model" value="${esc(pf.model)}" placeholder="vd: gpt-4o-mini, deepseek-chat, llama-3.3-70b..." />
                </label>
                <label class="field">
                  <span>API Key (tùy chọn${pf.hasExistingKey ? ' — đang lưu: ' + esc(pf.maskedKey) : ''})</span>
                  <input type="password" autocomplete="off" data-prov-field="apiKey" value="${esc(pf.apiKey)}" placeholder="${pf.hasExistingKey ? 'Bỏ trống nếu giữ key hiện tại' : 'sk-...'}" />
                </label>
              </div>
              <div class="llm-form-actions" style="margin-top:10px;">
                <div class="llm-form-left">
                  <label class="check">
                    <input type="checkbox" data-prov-field="vision" ${pf.vision ? 'checked' : ''} />
                    <span>Hỗ trợ Vision (ảnh 2D → 3D)</span>
                  </label>
                  <label class="check">
                    <input type="checkbox" data-prov-field="enabled" ${pf.enabled !== false ? 'checked' : ''} />
                    <span>Đang bật</span>
                  </label>
                  ${pf.editingId && pf.hasExistingKey ? '<button type="button" class="btn btn-sm btn-danger" data-action="clear-provider-key">Xóa API Key</button>' : ''}
                </div>
                <button type="button" class="btn btn-primary" data-action="save-provider" ${state.saving ? 'disabled' : ''}>${pf.editingId ? 'Cập nhật LLM' : 'Thêm LLM chuẩn OpenAI'}</button>
              </div>
            </div>
          </section>
        `}
        `;
      }

      function renderUsersTab() {
        const uo = state.usersOverview;
        if (state.usersLoading && !uo) {
          return '<div class="banner">Đang tải dữ liệu người dùng &amp; dự án từ SQLite...</div>';
        }
        if (!uo || !uo.available) {
          return `<div class="empty-box">Chưa tìm thấy cơ sở dữ liệu SQLite người dùng tại <code>${esc(uo?.dbPath || 'ai-architect/.data/ai-architect.sqlite')}</code>.</div>`;
        }
        const s = uo.summary || { totalAccounts: 0, totalCredits: 0, vipAccounts: 0, activeSessions: 0, totalProjects: 0, totalOrders: 0 };
        const q = String(state.userSearch || '').trim().toLowerCase();
        const users = (uo.users || []).filter((u) => !q || u.email.toLowerCase().includes(q) || (u.phone || '').toLowerCase().includes(q));
        const projects = (uo.projects || []).filter((p) => !q || p.projectCode.toLowerCase().includes(q) || p.ownerEmail.toLowerCase().includes(q) || p.projectTitle.toLowerCase().includes(q));
        const eu = state.editingUser;

        const editBoxHtml = eu ? `
          <section class="edit-box">
            <div class="sec-head">
              <h2>Chỉnh sửa tài khoản: <code>${esc(eu.email)}</code></h2>
              <button type="button" class="btn btn-sm" data-action="cancel-user-edit">Đóng</button>
            </div>
            <div class="llm-form-grid">
              <label class="field">
                <span>Số dư Credit mới</span>
                <input type="number" min="0" data-user-edit-field="setCredits" value="${esc(eu.setCredits)}" />
              </label>
              <label class="field">
                <span>Ghi chú điều chỉnh (lưu lịch sử giao dịch)</span>
                <input type="text" data-user-edit-field="note" value="${esc(eu.note || '')}" placeholder="vd: Cộng bù credit test..." />
              </label>
            </div>
            <div class="gw-actions">
              <label class="check">
                <input type="checkbox" data-user-edit-field="fullPackageActive" ${eu.fullPackageActive ? 'checked' : ''} />
                <span>Kích hoạt gói Trọn gói / VIP (Full Package)</span>
              </label>
              <button type="button" class="btn btn-primary" data-action="save-user-edit" ${state.saving ? 'disabled' : ''}>Lưu thay đổi tài khoản</button>
            </div>
          </section>
        ` : '';

        return `
          <section class="kpis">
            <article class="kpi-card">
              <span class="kpi-label">Tổng tài khoản</span>
              <strong class="kpi-val">${esc(s.totalAccounts)}</strong>
              <small class="kpi-meta">Phiên đăng nhập còn hạn: <b>${esc(s.activeSessions)}</b></small>
            </article>
            <article class="kpi-card">
              <span class="kpi-label">Tài khoản VIP / Trọn gói</span>
              <strong class="kpi-val">${esc(s.vipAccounts)}</strong>
              <small class="kpi-meta">Đơn thanh toán đã ghi nhận: <b>${esc(s.totalOrders)}</b></small>
            </article>
            <article class="kpi-card">
              <span class="kpi-label">Tổng Credit hệ thống</span>
              <strong class="kpi-val">${esc(Number(s.totalCredits || 0).toLocaleString('vi-VN'))} credit</strong>
              <small class="kpi-meta">Đồng bộ tức thì với server web (:3000)</small>
            </article>
            <article class="kpi-card">
              <span class="kpi-label">Dự án đang lưu</span>
              <strong class="kpi-val">${esc(s.totalProjects)} dự án</strong>
              <small class="kpi-meta">DB: <code>${esc(uo.dbPath || '')}</code></small>
            </article>
          </section>

          <section class="panel-card">
            <div class="toolbar">
              <input type="search" id="user-search-input" class="search-input" value="${esc(state.userSearch)}" placeholder="Tìm email, SĐT hoặc mã dự án..." />
              <div class="head-actions">
                <button type="button" class="btn btn-sm" data-action="refresh-users">Tải lại danh sách</button>
                ${s.totalProjects > 0 ? (state.confirmPurgeProjects
                  ? '<button type="button" class="btn btn-sm btn-danger" data-action="confirm-purge">Xác nhận xóa HẾT dự án cũ?</button><button type="button" class="btn btn-sm" data-action="cancel-purge">Hủy</button>'
                  : '<button type="button" class="btn btn-sm btn-danger" data-action="arm-purge">Xóa toàn bộ dự án cũ</button>') : ''}
              </div>
            </div>

            ${editBoxHtml}

            <div class="sec-head" style="margin-top:4px;">
              <h2>Danh sách tài khoản (${esc(users.length)})</h2>
              <span>Các thay đổi Credit / VIP / Phiên đồng bộ tức thì sang Web người dùng</span>
            </div>

            ${users.length ? `
              <div class="table-wrap">
                <table class="tbl">
                  <thead>
                    <tr>
                      <th>Email / SĐT</th>
                      <th>Số dư Credit</th>
                      <th>Gói</th>
                      <th>Dự án</th>
                      <th>Phiên</th>
                      <th>Hành động</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${users.map((u) => {
                      const isConfirm = state.confirmDeleteUser === u.email;
                      return `
                        <tr>
                          <td>
                            <strong>${esc(u.email)}</strong><br/>
                            <span style="color:var(--muted);font-size:11.5px;">${esc(u.phone || '—')}</span>
                          </td>
                          <td><strong>${esc(Number(u.credits || 0).toLocaleString('vi-VN'))}</strong></td>
                          <td>${u.fullPackageActive ? '<span class="chip is-ok">VIP / Full</span>' : '<span class="chip">Chuẩn</span>'}</td>
                          <td>${esc(u.projectCount)}</td>
                          <td>${esc(u.activeSessions)}</td>
                          <td>
                            <div class="row-actions">
                              <button type="button" class="btn btn-sm" data-user-delta="500" data-user-email="${esc(u.email)}">+500</button>
                              <button type="button" class="btn btn-sm" data-user-delta="-500" data-user-email="${esc(u.email)}">-500</button>
                              <button type="button" class="btn btn-sm" data-edit-user="${esc(u.email)}">Sửa</button>
                              ${u.activeSessions > 0 ? `<button type="button" class="btn btn-sm" data-revoke-user="${esc(u.email)}">Đăng xuất</button>` : ''}
                              ${isConfirm
                                ? `<button type="button" class="btn btn-sm btn-danger" data-confirm-delete-user="${esc(u.email)}">Xác nhận xóa?</button><button type="button" class="btn btn-sm" data-action="cancel-delete-user">Hủy</button>`
                                : `<button type="button" class="btn btn-sm btn-danger" data-delete-user="${esc(u.email)}">Xóa</button>`}
                            </div>
                          </td>
                        </tr>
                      `;
                    }).join('')}
                  </tbody>
                </table>
              </div>
            ` : '<div class="empty-box">Không có tài khoản nào khớp bộ lọc.</div>'}

            <div class="sec-head" style="margin-top:8px;">
              <h2>Danh sách dự án đã lưu (${esc(projects.length)})</h2>
              <span>Thư mục BIM/3D: <code>${esc(uo.projectsRoot || '')}</code></span>
            </div>

            ${projects.length ? `
              <div class="table-wrap">
                <table class="tbl">
                  <thead>
                    <tr>
                      <th>Mã dự án</th>
                      <th>Tiêu đề &amp; Loại nhà</th>
                      <th>Chủ sở hữu</th>
                      <th>GĐ</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${projects.map((p) => `
                      <tr>
                        <td><code>${esc(p.projectCode)}</code></td>
                        <td><strong>${esc(p.projectTitle)}</strong><br/><span style="color:var(--muted);font-size:11.5px;">${esc(p.houseTypeId)} · ${esc(p.activeRev)}</span></td>
                        <td>${esc(p.ownerEmail)}</td>
                        <td>${esc(p.currentStage)}/10</td>
                        <td><button type="button" class="btn btn-sm btn-danger" data-delete-project="${esc(p.projectCode)}">Xóa dự án</button></td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
            ` : '<div class="empty-box">Chưa có dự án nào trong cơ sở dữ liệu.</div>'}
          </section>
        `;
      }

      async function loadUsersOverview(silentBanner = false) {
        state.usersLoading = true;
        if (!silentBanner) {
          state.error = '';
          state.banner = '';
        }
        render();
        try {
          const resp = await fetch('/admin/api/users', { headers: authHeaders(), cache: 'no-store' });
          if (resp.status === 401) {
            state.usersLoading = false;
            state.needsToken = true;
            state.error = 'Token không hợp lệ hoặc chưa cung cấp.';
            render();
            return;
          }
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
          state.usersLoading = false;
          state.usersOverview = data;
        } catch (err) {
          state.usersLoading = false;
          state.error = err?.message || 'Không thể tải danh sách người dùng.';
        }
        render();
      }

      async function mutateUserOrProject(url, method, body, okMsg) {
        state.saving = true;
        state.error = '';
        state.banner = '';
        render();
        try {
          const resp = await fetch(url, {
            method,
            headers: authHeaders(),
            body: JSON.stringify(body || {}),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
          state.saving = false;
          state.confirmDeleteUser = '';
          state.confirmPurgeProjects = false;
          if (data.usersOverview) state.usersOverview = data.usersOverview;
          state.banner = okMsg;
        } catch (err) {
          state.saving = false;
          state.error = err?.message || 'Thao tác thất bại.';
        }
        render();
      }

      async function loadOverview(silentBanner = false) {
        state.loading = true;
        state.error = '';
        if (!silentBanner) state.banner = '';
        render();
        try {
          const resp = await fetch('/admin/api/overview', { headers: authHeaders(), cache: 'no-store' });
          if (resp.status === 401) {
            state.loading = false;
            state.needsToken = true;
            state.error = 'Token không hợp lệ hoặc chưa cung cấp.';
            render();
            return;
          }
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
          state.loading = false;
          state.needsToken = false;
          state.overview = data;
          state.draft = clone(data.config);
          state.dirtyRoles = false;
        } catch (err) {
          state.loading = false;
          state.error = err?.message || 'Không thể tải trạng thái backend.';
        }
        render();
      }

      async function saveRolesOrPreset(patch, okMsg) {
        state.saving = true;
        state.error = '';
        state.banner = '';
        render();
        try {
          const resp = await fetch('/admin/api/models', {
            method: 'PUT',
            headers: authHeaders(),
            body: JSON.stringify(patch || {}),
          });
          if (resp.status === 401) {
            state.saving = false;
            state.needsToken = true;
            state.error = 'Phiên token không hợp lệ.';
            render();
            return;
          }
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
          state.saving = false;
          state.overview = {
            ...(state.overview || {}),
            ok: true,
            config: data.config,
            catalog: data.catalog || state.overview?.catalog,
            workers: data.workers || state.overview?.workers,
          };
          state.draft = clone(data.config);
          state.dirtyRoles = false;
          state.banner = okMsg || 'Đã lưu cấu hình AI & Backend thành công.';
        } catch (err) {
          state.saving = false;
          state.error = err?.message || 'Lưu cấu hình thất bại.';
        }
        render();
      }

      async function upsertProvider(payload, okMsg) {
        state.saving = true;
        state.error = '';
        state.banner = '';
        render();
        try {
          const resp = await fetch('/admin/api/providers', {
            method: 'POST',
            headers: authHeaders(),
            body: JSON.stringify(payload || {}),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
          state.saving = false;
          state.providerForm = emptyProviderForm();
          state.overview = {
            ...(state.overview || {}),
            ok: true,
            config: data.config,
            catalog: data.catalog || state.overview?.catalog,
            workers: data.workers || state.overview?.workers,
          };
          state.draft = clone(data.config);
          state.banner = okMsg || 'Đã cập nhật danh sách LLM chuẩn OpenAI.';
        } catch (err) {
          state.saving = false;
          state.error = err?.message || 'Không thể lưu LLM.';
        }
        render();
      }

      async function deleteProvider(id) {
        state.saving = true;
        state.error = '';
        state.banner = '';
        render();
        try {
          const resp = await fetch('/admin/api/providers/' + encodeURIComponent(id), {
            method: 'DELETE',
            headers: authHeaders(),
            body: '{}',
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
          state.saving = false;
          if (state.providerForm.editingId === id) state.providerForm = emptyProviderForm();
          state.overview = {
            ...(state.overview || {}),
            ok: true,
            config: data.config,
            catalog: data.catalog || state.overview?.catalog,
            workers: data.workers || state.overview?.workers,
          };
          state.draft = clone(data.config);
          state.banner = `Đã xóa LLM "${id}" và dọn key liên quan khỏi secrets.json.`;
        } catch (err) {
          state.saving = false;
          state.error = err?.message || 'Không thể xóa LLM.';
        }
        render();
      }

      async function testModel(label, payload) {
        state.testingRole = label;
        state.testResult = null;
        state.error = '';
        render();
        try {
          const resp = await fetch('/admin/api/models/test', {
            method: 'POST',
            headers: authHeaders(),
            body: JSON.stringify(payload || {}),
          });
          const data = await resp.json().catch(() => ({}));
          state.testingRole = '';
          state.testResult = data && typeof data === 'object' ? data : { ok: false, error: 'HTTP ' + resp.status };
        } catch (err) {
          state.testingRole = '';
          state.testResult = { ok: false, provider: payload?.provider || '', latencyMs: 0, error: err?.message || 'Lỗi kết nối' };
        }
        render();
      }

      document.addEventListener('click', (ev) => {
        const t = ev.target;
        if (!(t instanceof Element)) return;

        if (t.closest('[data-action="submit-token"]')) {
          const inp = document.getElementById('admin-token-input');
          const val = String(inp?.value || '').trim();
          state.tokenInput = val;
          setToken(val);
          state.needsToken = false;
          loadOverview();
          return;
        }
        if (t.closest('[data-action="refresh"]')) {
          if (state.activeTab === 'users') loadUsersOverview();
          else loadOverview();
          return;
        }
        const tabBtn = t.closest('[data-tab]');
        if (tabBtn) {
          const next = tabBtn.getAttribute('data-tab') || 'models';
          state.activeTab = next;
          state.error = '';
          state.banner = '';
          if (next === 'users') loadUsersOverview(true);
          else render();
          return;
        }
        if (t.closest('[data-action="refresh-users"]')) {
          loadUsersOverview();
          return;
        }
        const deltaBtn = t.closest('[data-user-delta]');
        if (deltaBtn) {
          const email = deltaBtn.getAttribute('data-user-email');
          const delta = Number(deltaBtn.getAttribute('data-user-delta') || 0);
          if (email && delta) {
            mutateUserOrProject('/admin/api/users/update', 'POST', { email, creditDelta: delta }, `Đã điều chỉnh ${delta > 0 ? '+' : ''}${delta} credit cho ${email}.`);
          }
          return;
        }
        const editUserBtn = t.closest('[data-edit-user]');
        if (editUserBtn) {
          const email = editUserBtn.getAttribute('data-edit-user');
          const u = (state.usersOverview?.users || []).find((x) => x.email === email);
          if (u) {
            state.editingUser = { email: u.email, setCredits: u.credits, fullPackageActive: Boolean(u.fullPackageActive), note: '' };
            render();
          }
          return;
        }
        if (t.closest('[data-action="cancel-user-edit"]')) {
          state.editingUser = null;
          render();
          return;
        }
        if (t.closest('[data-action="save-user-edit"]')) {
          const eu = state.editingUser;
          if (eu) {
            state.editingUser = null;
            mutateUserOrProject(
              '/admin/api/users/update',
              'POST',
              { email: eu.email, setCredits: Number(eu.setCredits || 0), fullPackageActive: Boolean(eu.fullPackageActive), note: eu.note || '' },
              `Đã cập nhật tài khoản ${eu.email}.`
            );
          }
          return;
        }
        const revokeBtn = t.closest('[data-revoke-user]');
        if (revokeBtn) {
          const email = revokeBtn.getAttribute('data-revoke-user');
          if (email) mutateUserOrProject('/admin/api/users/revoke-sessions', 'POST', { email }, `Đã đăng xuất toàn bộ phiên của ${email}.`);
          return;
        }
        const delUserBtn = t.closest('[data-delete-user]');
        if (delUserBtn) {
          state.confirmDeleteUser = delUserBtn.getAttribute('data-delete-user') || '';
          render();
          return;
        }
        if (t.closest('[data-action="cancel-delete-user"]')) {
          state.confirmDeleteUser = '';
          render();
          return;
        }
        const confirmDelUserBtn = t.closest('[data-confirm-delete-user]');
        if (confirmDelUserBtn) {
          const email = confirmDelUserBtn.getAttribute('data-confirm-delete-user');
          if (email) mutateUserOrProject('/admin/api/users/' + encodeURIComponent(email), 'DELETE', {}, `Đã xóa tài khoản ${email} và các dự án liên quan.`);
          return;
        }
        const delProjBtn = t.closest('[data-delete-project]');
        if (delProjBtn) {
          const code = delProjBtn.getAttribute('data-delete-project');
          if (code) mutateUserOrProject('/admin/api/projects/' + encodeURIComponent(code), 'DELETE', {}, `Đã xóa dự án ${code}.`);
          return;
        }
        if (t.closest('[data-action="arm-purge"]')) {
          state.confirmPurgeProjects = true;
          render();
          return;
        }
        if (t.closest('[data-action="cancel-purge"]')) {
          state.confirmPurgeProjects = false;
          render();
          return;
        }
        if (t.closest('[data-action="confirm-purge"]')) {
          mutateUserOrProject('/admin/api/projects/purge', 'POST', {}, 'Đã xóa sạch toàn bộ dữ liệu dự án cũ (tài khoản được giữ nguyên).');
          return;
        }
        if (t.closest('[data-action="restart-workers"]')) {
          state.restarting = true;
          state.error = '';
          state.banner = '';
          render();
          fetch('/admin/api/workers/restart', { method: 'POST', headers: authHeaders(), body: '{}' })
            .then(async (r) => {
              const d = await r.json().catch(() => ({}));
              if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
              state.restarting = false;
              state.banner = `Đã khởi động lại ${d.restarted ?? 0} tiến trình Python worker (${d.mode || 'http-backend'}).`;
              return loadOverview(true);
            })
            .catch((err) => {
              state.restarting = false;
              state.error = err?.message || 'Không thể khởi động lại Worker.';
              render();
            });
          return;
        }
        const presetBtn = t.closest('[data-preset]');
        if (presetBtn) {
          const id = presetBtn.getAttribute('data-preset');
          if (id) saveRolesOrPreset({ applyPreset: id }, `Đã áp dụng preset "${id}" thành công.`);
          return;
        }
        const testRoleBtn = t.closest('[data-test-role]');
        if (testRoleBtn) {
          const rk = testRoleBtn.getAttribute('data-test-role');
          const rcfg = (state.draft?.roles || {})[rk] || {};
          testModel(rk, { provider: rcfg.provider || 'auto', model: rcfg.model || '', effort: rcfg.effort || '' });
          return;
        }
        if (t.closest('[data-action="save-roles"]')) {
          const d = state.draft || {};
          saveRolesOrPreset({ roles: d.roles || {} }, 'Đã lưu phân bổ Model cho các vai trò AI.');
          return;
        }
        const testProvBtn = t.closest('[data-test-provider]');
        if (testProvBtn) {
          const pid = testProvBtn.getAttribute('data-test-provider');
          if (pid) testModel(`openai:${pid}`, { provider: `openai:${pid}` });
          return;
        }
        const editProvBtn = t.closest('[data-edit-provider]');
        if (editProvBtn) {
          const pid = editProvBtn.getAttribute('data-edit-provider');
          const found = (state.draft?.openaiProviders || []).find((p) => p.id === pid);
          if (found) {
            state.providerForm = {
              editingId: found.id,
              name: found.name || '',
              url: found.url || '',
              model: found.model || '',
              apiKey: '',
              vision: Boolean(found.vision),
              enabled: found.enabled !== false,
              hasExistingKey: Boolean(found.hasKey),
              maskedKey: found.maskedKey || '',
            };
            render();
          }
          return;
        }
        const delProvBtn = t.closest('[data-delete-provider]');
        if (delProvBtn) {
          const pid = delProvBtn.getAttribute('data-delete-provider');
          if (pid) deleteProvider(pid);
          return;
        }
        if (t.closest('[data-action="cancel-edit-provider"]')) {
          state.providerForm = emptyProviderForm();
          render();
          return;
        }
        if (t.closest('[data-action="clear-provider-key"]')) {
          const pf = state.providerForm;
          if (pf.editingId) {
            upsertProvider(
              {
                id: pf.editingId,
                name: pf.name,
                url: pf.url,
                model: pf.model,
                vision: pf.vision,
                enabled: pf.enabled,
                clearKey: true,
              },
              `Đã xóa API Key của LLM "${pf.name || pf.editingId}".`
            );
          }
          return;
        }
        if (t.closest('[data-action="save-provider"]')) {
          const pf = state.providerForm;
          const payload = {
            name: pf.name,
            url: pf.url,
            model: pf.model,
            vision: Boolean(pf.vision),
            enabled: Boolean(pf.enabled),
          };
          if (pf.editingId) payload.id = pf.editingId;
          if (pf.apiKey.trim()) payload.apiKey = pf.apiKey.trim();
          upsertProvider(
            payload,
            pf.editingId
              ? `Đã cập nhật LLM "${pf.name || pf.editingId}" thành công.`
              : `Đã thêm LLM "${pf.name}" vào hệ thống.`
          );
        }
      });

      document.addEventListener('input', (ev) => {
        const t = ev.target;
        if (!(t instanceof HTMLInputElement || t instanceof HTMLSelectElement)) return;
        if (t.id === 'admin-token-input') { state.tokenInput = t.value; return; }
        if (t.id === 'user-search-input') {
          state.userSearch = t.value;
          const pos = t.selectionStart;
          render();
          const inp = document.getElementById('user-search-input');
          if (inp instanceof HTMLInputElement) {
            inp.focus();
            if (typeof pos === 'number') inp.setSelectionRange(pos, pos);
          }
          return;
        }
        const ueKey = t.getAttribute('data-user-edit-field');
        if (ueKey && state.editingUser) {
          if (t instanceof HTMLInputElement && t.type === 'checkbox') state.editingUser[ueKey] = Boolean(t.checked);
          else if (t instanceof HTMLInputElement && t.type === 'number') state.editingUser[ueKey] = Math.max(0, Number(t.value) || 0);
          else state.editingUser[ueKey] = String(t.value || '');
          return;
        }

        const pfKey = t.getAttribute('data-prov-field');
        if (pfKey) {
          if (t instanceof HTMLInputElement && t.type === 'checkbox') state.providerForm[pfKey] = Boolean(t.checked);
          else state.providerForm[pfKey] = String(t.value || '');
          return;
        }

        const path = t.getAttribute('data-admin-field');
        if (!path) return;
        state.dirtyRoles = true;
        if (!state.draft) state.draft = clone(state.overview?.config) || {};
        const parts = path.split('.');
        let cur = state.draft;
        for (let i = 0; i < parts.length - 1; i++) {
          if (!cur[parts[i]] || typeof cur[parts[i]] !== 'object') cur[parts[i]] = {};
          cur = cur[parts[i]];
        }
        const leaf = parts[parts.length - 1];
        if (t instanceof HTMLInputElement && t.type === 'checkbox') cur[leaf] = Boolean(t.checked);
        else if (t instanceof HTMLInputElement && t.type === 'number') cur[leaf] = Number(t.value) || 16;
        else cur[leaf] = String(t.value || '');
        if (path === 'roles.vision.provider' && cur[leaf] === 'cv_only') cur.enabled = false;
      });

      document.addEventListener('change', (ev) => {
        const t = ev.target;
        if (!(t instanceof HTMLInputElement || t instanceof HTMLSelectElement)) return;
        const path = t.getAttribute('data-admin-field');
        if (path === 'roles.planner.provider' || path === 'roles.vision.provider' || path === 'roles.chat_fast.provider') {
          render();
        }
      });

      render();
      loadOverview();
    })();
  </script>
</body>
</html>
"""


def render_admin_html() -> str:
    """Return the standalone AI Architect Backend Admin Dashboard HTML page."""
    return ADMIN_HTML
