"""Standalone zero-dependency HTML Admin Dashboard for AI Architect Backend."""
from __future__ import annotations

ADMIN_HTML = r"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Architect · Quản trị hệ thống</title>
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
    .banner.is-warn { background: var(--warn-bg); border-color: var(--warn-bd); color: var(--warn-fg); }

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
    .chip.is-err { background: var(--err-bg); border-color: var(--err-bd); color: var(--err-fg); }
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

    /* ===== Unified admin shell (sidebar layout) ===== */
    body { background: #0f141a; }
    .app-root { min-height: 100vh; }
    .shell { display: grid; grid-template-columns: 248px minmax(0, 1fr); min-height: 100vh; background: linear-gradient(90deg, #121921 248px, transparent 248px); }
    .side {
      position: sticky; top: 0; height: 100vh; display: flex; flex-direction: column; gap: 18px;
      padding: 20px 14px; background: #121921; border-right: 1px solid var(--border);
    }
    .brand { display: flex; align-items: center; gap: 10px; padding: 2px 8px 10px; border-bottom: 1px solid var(--border); }
    .brand-mark {
      width: 34px; height: 34px; border-radius: 9px; display: grid; place-items: center; font-weight: 800; font-size: 13px;
      color: #151920; background: linear-gradient(135deg, var(--champagne), var(--champagne-deep));
    }
    .brand b { display: block; font-size: 14px; }
    .brand small { color: var(--muted); font-size: 11px; }
    .nav { display: flex; flex-direction: column; gap: 2px; }
    .nav-label { font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: rgba(247,245,240,.45); padding: 10px 10px 4px; }
    .nav-item {
      display: flex; align-items: center; gap: 10px; width: 100%; padding: 9px 10px; border-radius: 9px;
      background: transparent; border: 1px solid transparent; color: var(--muted); font-size: 13.5px; font-weight: 600; text-align: left;
    }
    .nav-item svg { width: 17px; height: 17px; flex: none; opacity: .85; }
    .nav-item:hover { background: rgba(247,245,240,.05); color: var(--text); }
    .nav-item.is-active { background: rgba(244,217,174,.12); border-color: rgba(244,217,174,.32); color: var(--champagne); }
    .nav-badge { margin-left: auto; font-size: 11px; font-weight: 700; padding: 1px 7px; border-radius: 999px; background: rgba(247,245,240,.08); color: var(--muted); }
    .nav-item.is-active .nav-badge { background: rgba(244,217,174,.18); color: var(--champagne); }
    .side-foot { margin-top: auto; font-size: 11px; color: rgba(247,245,240,.5); padding: 10px 8px 0; border-top: 1px solid var(--border); line-height: 1.6; }
    .main { min-width: 0; padding: 22px 28px 48px; display: flex; flex-direction: column; gap: 18px; }
    .pagehead { display: flex; align-items: flex-end; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
    .pagehead h1 { margin: 0; font-size: 21px; }
    .pagehead p { margin: 4px 0 0; font-size: 13px; color: var(--muted); }
    .crumb { font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--champagne); font-weight: 700; }
    .kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
    .stat { padding: 14px 16px; border-radius: 12px; background: var(--card-2); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 4px; }
    .stat-label { font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
    .stat-value { font-size: 24px; font-weight: 700; letter-spacing: -.01em; font-variant-numeric: tabular-nums; }
    .stat-sub { font-size: 12px; color: var(--muted); }
    .stat.is-warn .stat-value { color: var(--warn-fg); }
    .stat.is-small .stat-value { font-size: 17px; padding-top: 6px; }
    .stat.is-bad .stat-value { color: var(--err-fg); }
    .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
    .card { padding: 16px 18px; border-radius: 12px; background: var(--card-2); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    .card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
    .card-head h2 { margin: 0; font-size: 14.5px; }
    .card-head span, .hint { font-size: 12px; color: var(--muted); }
    .tbl td.num, .tbl th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .tbl tbody tr:hover td { background: rgba(247,245,240,.025); }
    .tbl .muted { color: var(--muted); font-size: 11.5px; }
    .bar { height: 6px; border-radius: 999px; background: rgba(247,245,240,.08); overflow: hidden; min-width: 80px; }
    .bar > i { display: block; height: 100%; background: linear-gradient(90deg, var(--champagne-deep), var(--champagne)); }
    .filters { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; }
    .filters .field { min-width: 150px; }
    .t-err { color: var(--err-fg); }
    .empty-row { padding: 18px; text-align: center; color: var(--muted); font-size: 13px; }
    .chip.is-info { background: rgba(56, 189, 248, 0.14); border-color: rgba(56, 189, 248, 0.4); color: #bae6fd; }
    .phase-bar { display: flex; height: 10px; border-radius: 999px; overflow: hidden; background: rgba(247,245,240,.08); min-width: 120px; }
    .phase-seg { height: 100%; min-width: 2px; }
    .phase-legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: 11.5px; color: var(--muted); }
    .phase-dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; vertical-align: middle; }
    .detail-box { padding: 18px 20px; border-radius: 14px; background: rgba(244, 217, 174, 0.06); border: 1px solid var(--border-strong); display: flex; flex-direction: column; gap: 14px; }
    .insight-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 6px; font-size: 12.5px; line-height: 1.5; color: var(--text); }
    .artifact-grid { display: flex; flex-wrap: wrap; gap: 8px; }
    .delta-pos { color: #86efac; font-weight: 700; }
    .delta-flat { color: var(--muted); }
    .chat-log { max-height: 360px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding-right: 4px; }
    .chat-msg { padding: 10px 12px; border-radius: 10px; border: 1px solid var(--border); background: rgba(247,245,240,.03); font-size: 12.5px; line-height: 1.48; white-space: pre-wrap; }
    .chat-msg.is-user { border-color: rgba(56, 189, 248, 0.35); background: rgba(56, 189, 248, 0.08); }
    .chat-msg-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px; font-size: 11.5px; color: var(--muted); }
    @media (max-width: 1100px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .grid-2 { grid-template-columns: 1fr; } }
    @media (max-width: 820px) { .shell { grid-template-columns: 1fr; } .side { position: static; height: auto; } }
  </style>
</head>
<body>
  <div id="app" class="app-root">
    <div class="banner" style="margin:24px">Đang kết nối tới AI Architect Backend...</div>
  </div>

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
        activeTab: 'overview',
        loading: true,
        telemetry: null,
        telemetryLoading: false,
        projectsAnalytics: null,
        projectsAnalyticsLoading: false,
        projectDetail: null,
        projectDetailLoading: false,
        selectedDetailKey: '',
        perfProject: '',
        perfRev: 'rev1',
        perfWindowH: 0,
        trash: null,
        trashLoading: false,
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

        const modelsHtml = `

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
                  <input type="number" min="4" max="128" step="4" data-default="16" data-admin-field="roles.render.previewSamples" value="${esc(renderCfg.previewSamples ?? 16)}" />
                </label>
                <label class="check">
                  <input type="checkbox" data-admin-field="roles.render.autoCyclesOnBuild" ${renderCfg.autoCyclesOnBuild !== false ? 'checked' : ''} />
                  <span>Tự động render 3 góc phối cảnh Cycles ngay khi dựng 3D</span>
                </label>
              </div>

              <div class="panel-card">
                <div class="role-head">
                  <div>
                    <span class="role-tag">05 · SOVEREIGN AGENT STUDIO</span>
                    <h3>Vòng lặp render ↔ chấm điểm ảnh</h3>
                  </div>
                </div>
                <label class="field">
                  <span>Số vòng lặp tối đa (1–25) — người dùng không chỉnh được</span>
                  <input type="number" min="1" max="25" step="1" data-default="4" data-admin-field="roles.render.gauntletMaxRounds" value="${esc(renderCfg.gauntletMaxRounds ?? 4)}" />
                </label>
                <label class="field">
                  <span>Model điều phối (auto = tự chọn model mạnh nhất đang có)</span>
                  <input type="text" list="dl-sovereign" data-admin-field="roles.render.sovereignModel" value="${esc(renderCfg.sovereignModel || 'auto')}" />
                </label>
                <label class="field">
                  <span>Model chấm điểm (critic)</span>
                  <input type="text" list="dl-sovereign" data-admin-field="roles.render.sovereignCriticModel" value="${esc(renderCfg.sovereignCriticModel || 'auto')}" />
                </label>
                <label class="check">
                  <input type="checkbox" data-admin-field="roles.render.crossProviderFallback" ${renderCfg.crossProviderFallback !== false ? 'checked' : ''} />
                  <span>Tự động chuyển provider khi hết quota (HTTP 429 / 5h limit: agy ↔ claude ↔ codex)</span>
                </label>
                ${renderDatalist('dl-sovereign', ov.sovereign_models || ['auto'])}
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
        `;
        root.innerHTML = renderShell({ modelsHtml, noticeHtml: bannerHtml + testHtml, rt, ctx: { cfg, workers, fast, heavy, openaiList, planner, chatFast, renderCfg, blender } });
      }

      const ICON = {
        overview: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>',
        users: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><circle cx="17" cy="9" r="2.6"/><path d="M17.5 14.6c2 .4 3.4 2 4 4.4"/></svg>',
        projects: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 7.5 12 3l9 4.5-9 4.5z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/></svg>',
        perf: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="13" r="8"/><path d="M12 13V8.5M9.5 2.5h5"/></svg>',
        models: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="5" width="14" height="14" rx="2.5"/><path d="M9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/></svg>',
      };

      const PAGES = {
        overview: { title: 'Tổng quan hệ thống', sub: 'Người dùng, dự án, sức khỏe backend và hiệu năng gần đây trên một màn hình.' },
        users: { title: 'Người dùng', sub: 'Tài khoản, số dư credit, gói VIP và phiên đăng nhập. Thay đổi đồng bộ ngay sang web người dùng.' },
        projects: { title: 'Dự án & Thùng rác', sub: 'Dự án đã lưu của mọi tài khoản. Xóa sẽ chuyển vào Thùng rác và khôi phục được trong 7 ngày.' },
        perf: { title: 'Hiệu năng backend', sub: 'Thời gian xử lý từng lệnh RPC và thời gian từng vòng Sovereign của dự án. Chỉ hiển thị cho quản trị viên.' },
        models: { title: 'Model AI & Worker', sub: 'Phân bổ model theo vai trò, cài đặt Sovereign Agent Studio, LLM chuẩn OpenAI và worker Python.' },
      };

      const fmtMs = (v) => {
        const n = Number(v);
        if (v == null || !Number.isFinite(n)) return '—';
        if (n < 1000) return Math.round(n) + ' ms';
        if (n < 60000) return (n / 1000).toFixed(1) + ' s';
        return Math.floor(n / 60000) + 'p ' + Math.round((n % 60000) / 1000) + 's';
      };
      const fmtTime = (v) => {
        if (v == null || v === '') return '—';
        const d = typeof v === 'number' ? new Date(v) : new Date(String(v));
        return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('vi-VN');
      };
      const fmtInt = (v) => Number(v || 0).toLocaleString('vi-VN');
      const fmtVndM = (v) => {
        const n = Number(v);
        if (v == null || !Number.isFinite(n) || n <= 0) return '—';
        if (n >= 1e9) return (n / 1e9).toFixed(2).replace('.', ',') + ' tỷ đ';
        return Math.round(n / 1e6).toLocaleString('vi-VN') + ' tr đ';
      };
      const daysLeft = (iso) => Math.max(0, Math.ceil((Date.parse(iso) - Date.now()) / 86400000));
      const stat = (label, value, sub, cls = '') =>
        `<div class="stat ${cls}"><span class="stat-label">${label}</span><span class="stat-value">${value}</span>${sub ? `<span class="stat-sub">${sub}</span>` : ''}</div>`;

      const PHASE_COLORS = [
        ['openbim3dMs', 'Dựng 3D OpenBIM', '#38bdf8'],
        ['chatKitMs', 'Chat & Kit VN', '#a78bfa'],
        ['syncTechMs', 'Sync Kỹ thuật/BOQ', '#34d399'],
        ['sovereignMs', 'Sovereign 3D (Cycles)', '#f59e0b'],
        ['qaHandoverMs', 'Role 7 QA & ZIP', '#fb7185'],
      ];

      function renderPhaseBar(timings, showLegend = false) {
        const t = timings || {};
        const total = Math.max(1, Number(t.totalMs) || 0);
        const segs = PHASE_COLORS.map(([k, lbl, col]) => {
          const val = Number(t[k]) || 0;
          const pct = (val / total) * 100;
          if (val <= 0) return '';
          return `<div class="phase-seg" style="width:${Math.max(1.5, pct).toFixed(1)}%;background:${col}" title="${esc(lbl)}: ${esc(fmtMs(val))} (${pct.toFixed(1)}%)"></div>`;
        }).join('');
        const bar = `<div class="phase-bar">${segs || '<div class="phase-seg" style="width:100%;background:rgba(247,245,240,.12)"></div>'}</div>`;
        if (!showLegend) return bar;
        const legend = PHASE_COLORS.map(([k, lbl, col]) => {
          const val = Number(t[k]) || 0;
          const pct = total > 1 ? ((val / total) * 100).toFixed(1) : '0.0';
          return `<span><i class="phase-dot" style="background:${col}"></i>${esc(lbl)}: <strong>${fmtMs(val)}</strong> (${pct}%)</span>`;
        }).join('');
        return `${bar}<div class="phase-legend">${legend}</div>`;
      }

      function renderProjectDetailBox() {
        if (state.projectDetailLoading && !state.projectDetail) {
          return '<section class="detail-box"><div class="banner">Đang tải hồ sơ phân tích chi tiết dự án...</div></section>';
        }
        const det = state.projectDetail;
        if (!det || !det.ok || !det.project) return '';
        const p = det.project;
        const t = p.timings || {};
        const ss = det.sovereign || null;
        const qa = det.qa || {};
        const boq = det.boq || {};
        const spec = det.specSummary || {};
        const art = det.artifacts || {};
        const cmds = det.byCommand || [];
        const calls = det.recentCalls || [];
        const hints = det.optimizationHints || [];
        const rounds = ss?.rounds || [];
        const chats = det.chatMessages || [];
        const bimTxs = det.bimTransactions || [];
        return `
          <section class="detail-box">
            <div class="card-head">
              <div>
                <h2 style="margin:0;font-size:16px">Hồ sơ Thời gian & Kỹ thuật · <code>${esc(p.projectCode)}</code> · ${esc(p.projectTitle)}</h2>
                <span class="hint">Chủ sở hữu: ${esc(p.ownerEmail)} · Đất ${esc(p.lotSize)} · ${spec.floorsCount ?? '—'} tầng · ${spec.roomsCount ?? '—'} phòng · CAD ID: <code>${esc(p.cadfabricProjectId || '—')}</code> (${esc(p.activeRev || 'rev1')})</span>
              </div>
              <div class="head-actions">
                <button type="button" class="btn btn-sm" data-perf-project="${esc(p.cadfabricProjectId || '')}" data-perf-rev="${esc(p.activeRev || 'rev1')}" ${p.cadfabricProjectId ? '' : 'disabled'}>Mở tab Hiệu năng</button>
                <button type="button" class="btn btn-sm" data-action="close-project-detail">Đóng chi tiết</button>
              </div>
            </div>
            <section class="kpi-grid">
              ${stat('Tổng thời gian', fmtMs(t.totalMs), `${fmtInt(p.rpcCalls)} lượt RPC · ${fmtInt(p.rpcErrors)} lỗi`, p.rpcErrors ? 'is-warn' : '')}
              ${stat('Dựng 3D OpenBIM', fmtMs(t.openbim3dMs), `Chat & Kit: ${fmtMs(t.chatKitMs)}`)}
              ${stat('Sovereign 3D', fmtMs(t.sovereignMs), ss ? `Agent ${fmtMs(t.sovereignAgentMs)} · Render ${fmtMs(t.sovereignRenderMs)} (cuối ${fmtMs(t.sovereignFinalRenderMs)})` : 'Chưa chạy Sovereign')}
              ${stat('QA & Dự toán', qa.readinessScore != null ? esc(qa.readinessScore) + '/100' : '—', `${esc(qa.verdict || 'Chưa Audit')} · BOQ: ${fmtVndM(boq.knownVnd)}`)}
            </section>
            <div>
              <div class="hint" style="margin-bottom:6px">Phân bổ thời gian theo từng công đoạn (chờ hàng đợi tổng: <strong>${fmtMs(t.queueWaitMs)}</strong>):</div>
              ${renderPhaseBar(t, true)}
            </div>
            <div class="grid-2">
              <div class="card" style="background:rgba(15,20,26,.55)">
                <div class="card-head"><h2>Cấu hình Kit, Chất lượng & Tệp đầu ra</h2><span>${p.bbsApproved ? `<span class="chip is-ok">BBS Đã duyệt (${esc(p.bbsApprover)})</span>` : '<span class="chip is-warn">BBS Chờ Kỹ sư (Null != 0)</span>'}</span></div>
                <div class="artifact-grid">
                  <span class="chip ${art.hasGlb ? 'is-ok' : ''}">3D GLB ${art.hasGlb ? '✓' : '—'}</span>
                  <span class="chip ${art.hasIfc ? 'is-ok' : ''}">IFC4 ${art.hasIfc ? '✓' : '—'}</span>
                  <span class="chip ${art.hasMepPdf ? 'is-ok' : ''}">MEP PDF (${qa.mepPdfPages ?? '—'} tr)</span>
                  <span class="chip ${art.hasMepDxf ? 'is-ok' : ''}">MEP DXF ${art.hasMepDxf ? '✓' : '—'}</span>
                  <span class="chip ${art.hasStructPdf ? 'is-ok' : ''}">Kết cấu PDF (${qa.structPdfPages ?? '—'} tr)</span>
                  <span class="chip ${art.rendersCount ? 'is-ok' : ''}">Render Cycles: ${fmtInt(art.rendersCount)} ảnh</span>
                  <span class="chip ${art.hasZip ? 'is-ok' : ''}">Gói ZIP ${art.hasZip ? '✓' : '—'}</span>
                </div>
                <div class="hint">
                  Kit đã gắn: ${(p.parametricKits || []).length ? p.parametricKits.map((k) => `<code>${esc(k)}</code>`).join(' ') : 'Mặc định'}<br/>
                  BOQ sơ bộ: <strong>${fmtVndM(boq.knownVnd)}</strong> · Mesh QA: ${qa.meshErrors != null ? esc(qa.meshErrors) + ' lỗi' : '—'} · File Blend: ${qa.blendSizeMb != null ? esc(qa.blendSizeMb) + ' MB' : '—'}
                </div>
              </div>
              <div class="card" style="background:rgba(15,20,26,.55)">
                <div class="card-head"><h2>Gợi ý tối ưu cho dự án này</h2><span>Tự động phân tích từ log thực tế</span></div>
                ${hints.length ? `<ul class="insight-list">${hints.map((h) => `<li>${esc(h)}</li>`).join('')}</ul>` : '<div class="hint">Không phát hiện nút thắt bất thường hoặc chưa có dữ liệu log Sovereign.</div>'}
              </div>
            </div>
            ${rounds.length ? `
              <div class="card" style="background:rgba(15,20,26,.55)">
                <div class="card-head"><h2>Chi tiết từng vòng Sovereign 3D (${esc(ss.roundsExecuted)} vòng)</h2><span>Best R${esc(ss.bestRound)} (${esc(ss.bestScore)}/100) · Render cuối ${fmtMs((ss.finalRenderS || 0) * 1000)} · Model: <code>${esc(ss.orchestratorModel || 'auto')}</code> / <code>${esc(ss.criticModel || 'auto')}</code></span></div>
                <div class="table-wrap"><table class="tbl">
                  <thead><tr><th>Vòng</th><th>Nhãn</th><th class="num">AI Agent</th><th class="num">Render Cycles</th><th class="num">VLM Critic</th><th class="num">Tổng vòng</th><th class="num">Điểm VLM</th><th class="num">Δ điểm</th></tr></thead>
                  <tbody>${rounds.map((r) => {
                    const totR = (Number(r.agentS) || 0) + (Number(r.renderS) || 0) + (Number(r.criticS) || 0);
                    const d = r.deltaScore;
                    const dCls = d != null && d > 0 ? 'delta-pos' : 'delta-flat';
                    const dTxt = d == null ? '—' : (d > 0 ? '+' + d : String(d));
                    return `<tr><td><strong>R${esc(r.round)}</strong></td><td>${esc(r.label || '')}</td><td class="num">${fmtMs((r.agentS || 0) * 1000)}</td><td class="num">${fmtMs((r.renderS || 0) * 1000)}</td><td class="num">${fmtMs((r.criticS || 0) * 1000)}</td><td class="num"><strong>${fmtMs(totR * 1000)}</strong></td><td class="num"><strong>${r.score ?? '—'}</strong></td><td class="num ${dCls}">${esc(dTxt)}</td></tr>`;
                  }).join('')}</tbody>
                </table></div>
              </div>` : ''}
            ${cmds.length ? `
              <div class="card" style="background:rgba(15,20,26,.55)">
                <div class="card-head"><h2>Thống kê theo lệnh RPC của dự án (${fmtInt(calls.length)} lượt gần nhất)</h2><span>Dùng để soi lệnh chậm / hay lỗi trên riêng dự án này</span></div>
                <div class="table-wrap"><table class="tbl">
                  <thead><tr><th>Lệnh RPC</th><th>Công đoạn</th><th class="num">Số lần</th><th class="num">Lỗi</th><th class="num">TB</th><th class="num">Max</th><th class="num">Tổng</th></tr></thead>
                  <tbody>${cmds.map((c) => `<tr><td><code>${esc(c.cmd)}</code></td><td class="muted">${esc(c.phase)}</td><td class="num">${fmtInt(c.count)}</td><td class="num ${c.errorCount ? 't-err' : ''}">${fmtInt(c.errorCount)}</td><td class="num">${fmtMs(c.avgMs)}</td><td class="num">${fmtMs(c.maxMs)}</td><td class="num"><strong>${fmtMs(c.totalMs)}</strong></td></tr>`).join('')}</tbody>
                </table></div>
              </div>` : ''}
            <div class="grid-2">
              <div class="card" style="background:rgba(15,20,26,.55)">
                <div class="card-head"><h2>Lịch sử Chat người dùng ↔ AI (${fmtInt(chats.length)})</h2><span>Từ snapshot giao diện web (lưu trong SQLite)</span></div>
                ${chats.length ? `<div class="chat-log">${chats.map((m) => `
                  <div class="chat-msg ${m.role === 'user' ? 'is-user' : ''}">
                    <div class="chat-msg-head">
                      <span><strong>${m.role === 'user' ? '👤 Khách hàng' : '🤖 AI Architect'}</strong>${m.badge ? ` · <span class="chip is-info">${esc(m.badge)}</span>` : ''}</span>
                      <span>${esc(m.timeLabel || fmtTime(m.createdAt))}${m.mediaCardsCount ? ` · ${fmtInt(m.mediaCardsCount)} thẻ ảnh` : ''}${m.attachmentsCount ? ` · ${fmtInt(m.attachmentsCount)} tệp` : ''}</span>
                    </div>
                    <div>${esc(m.text || '')}</div>
                  </div>`).join('')}</div>` : '<div class="hint">Dự án chưa ghi nhận tin nhắn hội thoại nào.</div>'}
              </div>
              <div class="card" style="background:rgba(15,20,26,.55)">
                <div class="card-head"><h2>Nhật ký lệnh AI / BIM SQLite (${fmtInt(bimTxs.length)})</h2><span>Các lệnh Preview → Apply, Parametric Kit & Rollback</span></div>
                ${bimTxs.length ? `<div class="table-wrap" style="max-height:360px;overflow-y:auto"><table class="tbl">
                  <thead><tr><th>Lệnh / Prompt</th><th>Công cụ</th><th class="num">Δ BOQ</th><th>Trạng thái</th></tr></thead>
                  <tbody>${bimTxs.map((tx) => `<tr>
                    <td><strong>${esc(tx.prompt || tx.txUid)}</strong><div class="muted">${esc((tx.summaryVi || []).slice(0, 2).join(' · ') || tx.source)}</div></td>
                    <td>${(tx.tools || []).length ? tx.tools.map((tl) => `<code>${esc(tl)}</code>`).join(' ') : '—'}</td>
                    <td class="num">${tx.deltaCostVnd != null && tx.deltaCostVnd !== 0 ? fmtVndM(tx.deltaCostVnd) : '—'}</td>
                    <td><span class="chip ${tx.status === 'applied' ? 'is-ok' : 'is-warn'}">${esc(tx.status)}</span><div class="muted">${esc(fmtTime(tx.appliedAt || tx.createdAt))}</div></td>
                  </tr>`).join('')}</tbody>
                </table></div>` : '<div class="hint">Chưa có giao dịch BIM SQLite (hoặc chỉ mới dựng mô hình gốc).</div>'}
              </div>
            </div>
          </section>`;
      }

      function renderShell({ modelsHtml, noticeHtml, rt }) {
        const uo = state.usersOverview?.summary;
        const trashN = state.trash?.items?.length;
        const tel = state.telemetry?.summary;
        const navItem = (id, label, badge) =>
          `<button type="button" class="nav-item ${state.activeTab === id ? 'is-active' : ''}" data-tab="${id}">${ICON[id]}<span>${label}</span>${badge != null && badge !== '' ? `<span class="nav-badge">${esc(badge)}</span>` : ''}</button>`;
        const page = PAGES[state.activeTab] || PAGES.overview;
        let body = '';
        if (state.activeTab === 'users') body = renderUsersTab();
        else if (state.activeTab === 'projects') body = renderProjectsTab();
        else if (state.activeTab === 'perf') body = renderPerfTab();
        else if (state.activeTab === 'models') body = modelsHtml;
        else body = renderOverviewTab();
        const busy = state.loading || state.usersLoading || state.telemetryLoading || state.trashLoading || state.projectsAnalyticsLoading;
        return `
          <div class="shell">
            <aside class="side">
              <div class="brand"><div class="brand-mark">AA</div><div><b>AI Architect</b><small>Quản trị hệ thống</small></div></div>
              <nav class="nav" aria-label="Điều hướng quản trị">
                <div class="nav-label">Vận hành</div>
                ${navItem('overview', 'Tổng quan')}
                ${navItem('users', 'Người dùng', uo ? uo.totalAccounts : '')}
                ${navItem('projects', 'Dự án & Thùng rác', uo ? uo.totalProjects + (trashN ? ' · ' + trashN : '') : '')}
                <div class="nav-label">Kỹ thuật</div>
                ${navItem('perf', 'Hiệu năng', tel && tel.errors ? tel.errors + ' lỗi' : '')}
                ${navItem('models', 'Model AI & Worker')}
              </nav>
              <div class="side-foot">
                ${esc(window.location.host)} · PID ${esc(rt.pid || '—')}<br/>
                Python ${esc(rt.python || '—')} · Xác thực: ${esc(state.overview?.adminAuthMode === 'token' ? 'token' : 'chỉ máy chủ')}
              </div>
            </aside>
            <main class="main">
              <header class="pagehead">
                <div>
                  <span class="crumb">Quản trị · ${esc(page.title)}</span>
                  <h1>${esc(page.title)}</h1>
                  <p>${esc(page.sub)}</p>
                </div>
                <div class="head-actions">
                  <button type="button" class="btn" data-action="refresh" ${busy ? 'disabled' : ''}>${busy ? 'Đang tải...' : 'Làm mới'}</button>
                  ${state.activeTab === 'models' ? `<button type="button" class="btn" data-action="restart-workers" ${state.restarting ? 'disabled' : ''}>${state.restarting ? 'Đang khởi động lại...' : 'Khởi động lại Worker'}</button>` : ''}
                </div>
              </header>
              ${noticeHtml}
              ${body}
            </main>
          </div>`;
      }

      function renderOverviewTab() {
        const s = state.usersOverview?.summary || {};
        const tel = state.telemetry || {};
        const ts = tel.summary || {};
        const ov = state.overview || {};
        const w = ov.workers || {};
        const fast = w.fast || {};
        const heavy = w.heavy || {};
        const rcfg = (ov.config?.roles?.render) || {};
        const trash = state.trash?.items || [];
        const slow = (tel.byCommand || []).slice(0, 5);
        const maxTotal = Math.max(1, ...slow.map((c) => Number(c.totalMs) || 0));
        const errors = (tel.recentErrors || []).slice(0, 5);
        const errRate = ts.calls ? ((ts.errors / ts.calls) * 100).toFixed(1) + '%' : '—';
        const recentUsers = (state.usersOverview?.users || []).slice(0, 5);
        const llm = tel.llm || {};
        const llmBanner = llm.quotaEvents
          ? `<div class="banner ${llm.quotaExhausted ? 'is-err' : 'is-warn'}" style="margin-bottom:14px">
              <strong>Model LLM chạm hạn mức (HTTP 429)</strong> — ${fmtInt(llm.quotaEvents)} lần trong ${esc(llm.windowH)} giờ qua${llm.quotaExhausted ? `, <strong>${fmtInt(llm.quotaExhausted)} lần đã thử lại vẫn hết hạn mức</strong> (job dừng, chạy tiếp được)` : ', đã tự chờ rồi thử lại'}.
              Gần nhất: ${esc(fmtTime(llm.lastAt))} · ${esc(llm.lastRole || '—')} · <code>${esc(llm.lastModel || '—')}</code>
            </div>`
          : '';
        const llmCard = (llm.recent || []).length
          ? `<div class="card">
              <div class="card-head"><h2>Sự kiện model LLM (${esc(llm.windowH)} giờ)</h2><span>${(llm.byModel || []).map((m) => `${esc(m.model)}: ${fmtInt(m.count)}`).join(' · ')}</span></div>
              <div class="table-wrap"><table class="tbl"><thead><tr><th>Lúc</th><th>Bước</th><th>Model</th><th>Kết quả</th></tr></thead><tbody>
                ${(llm.recent || []).map((e) => `<tr><td class="muted">${esc(fmtTime(e.atMs))}</td><td>${esc(e.role || '—')}</td><td><code>${esc(e.model || e.provider || '—')}</code></td><td style="white-space:nowrap">${e.willRetry ? `<span class="chip">thử lại (lần ${esc(e.attempt)})</span>` : '<span class="chip is-err">hết hạn mức</span>'}</td></tr>`).join('')}
              </tbody></table></div>
            </div>`
          : '';
        return `
          ${llmBanner}
          <section class="kpi-grid">
            ${stat('Tài khoản', fmtInt(s.totalAccounts), `${fmtInt(s.activeSessions)} phiên đang đăng nhập · ${fmtInt(s.vipAccounts)} VIP`)}
            ${stat('Dự án đang lưu', fmtInt(s.totalProjects), trash.length ? `${trash.length} dự án trong Thùng rác` : 'Thùng rác trống')}
            ${stat('Tổng credit', fmtInt(s.totalCredits), `${fmtInt(s.totalOrders)} đơn thanh toán`)}
            ${stat('Lượt gọi backend', fmtInt(ts.calls), `Tỉ lệ lỗi ${errRate}`, ts.errors ? 'is-warn' : '')}
          </section>
          <section class="grid-2">
            <div class="card">
              <div class="card-head"><h2>Lệnh tốn thời gian nhất</h2><button type="button" class="btn btn-sm" data-tab="perf">Xem hiệu năng</button></div>
              ${slow.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Lệnh</th><th class="num">Số lần</th><th class="num">TB</th><th class="num">P95</th><th>Tổng thời gian</th></tr></thead><tbody>
                ${slow.map((c) => `<tr><td><code>${esc(c.cmd)}</code></td><td class="num">${fmtInt(c.count)}</td><td class="num">${fmtMs(c.avgMs)}</td><td class="num">${fmtMs(c.p95Ms)}</td><td><div class="bar"><i style="width:${Math.round((Number(c.totalMs) / maxTotal) * 100)}%"></i></div></td></tr>`).join('')}
              </tbody></table></div>` : '<div class="empty-box">Chưa có số đo nào.</div>'}
            </div>
            <div class="card">
              <div class="card-head"><h2>Lỗi gần nhất</h2><span>${fmtInt(ts.errors)} lỗi trong ${fmtInt(ts.calls)} lượt</span></div>
              ${errors.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Lệnh</th><th>Dự án</th><th class="num">Thời gian</th><th>Lúc</th></tr></thead><tbody>
                ${errors.map((r) => `<tr><td><code>${esc(r.cmd)}</code><div class="muted t-err">${esc(String(r.error || r.status).slice(0, 90))}</div></td><td class="muted">${esc(r.projectId || '—')}</td><td class="num">${fmtMs(r.totalMs)}</td><td class="muted">${esc(fmtTime(r.completedAt))}</td></tr>`).join('')}
              </tbody></table></div>` : '<div class="empty-box">Không có lỗi nào trong log.</div>'}
            </div>
            <div class="card">
              <div class="card-head"><h2>Backend &amp; cài đặt render</h2><button type="button" class="btn btn-sm" data-tab="models">Cấu hình</button></div>
              <div class="table-wrap"><table class="tbl"><tbody>
                <tr><td>Worker nhanh</td><td class="num">${esc(fast.busyWorkers ?? 0)}/${esc(fast.poolSize ?? 0)} bận · ${esc(fast.queued ?? 0)} chờ</td></tr>
                <tr><td>Worker nặng</td><td class="num">${esc(heavy.busyWorkers ?? 0)}/${esc(heavy.poolSize ?? 0)} bận · ${esc(heavy.queued ?? 0)} chờ</td></tr>
                <tr><td>Preset đang dùng</td><td class="num">${esc(ov.config?.activePreset || '—')}</td></tr>
                <tr><td>Sovereign: số vòng tối đa</td><td class="num">${esc(rcfg.gauntletMaxRounds ?? 4)}</td></tr>
                <tr><td>Sovereign: model điều phối / chấm</td><td class="num">${esc(rcfg.sovereignModel || 'auto')} / ${esc(rcfg.sovereignCriticModel || 'auto')}</td></tr>
                <tr><td>Tự động chuyển provider khi hết quota</td><td class="num">${rcfg.crossProviderFallback !== false ? '<span class="chip is-ok">Bật</span>' : '<span class="chip">Tắt</span>'}</td></tr>
              </tbody></table></div>
            </div>
            <div class="card">
              <div class="card-head"><h2>Tài khoản cập nhật gần đây</h2><button type="button" class="btn btn-sm" data-tab="users">Quản lý người dùng</button></div>
              ${recentUsers.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Email</th><th class="num">Credit</th><th class="num">Dự án</th><th>Gói</th></tr></thead><tbody>
                ${recentUsers.map((u) => `<tr><td>${esc(u.email)}</td><td class="num">${fmtInt(u.credits)}</td><td class="num">${esc(u.projectCount)}</td><td>${u.fullPackageActive ? '<span class="chip is-ok">VIP</span>' : '<span class="chip">Chuẩn</span>'}</td></tr>`).join('')}
              </tbody></table></div>` : '<div class="empty-box">Chưa có tài khoản.</div>'}
            </div>
            ${llmCard}
          </section>`;
      }

      function renderUsersTab() {
        const uo = state.usersOverview;
        if (state.usersLoading && !uo) return '<div class="banner">Đang tải dữ liệu người dùng...</div>';
        if (!uo || !uo.available) {
          return `<div class="empty-box">Chưa tìm thấy cơ sở dữ liệu người dùng tại <code>${esc(uo?.dbPath || 'ai-architect/.data/ai-architect.sqlite')}</code>.</div>`;
        }
        const s = uo.summary || {};
        const q = String(state.userSearch || '').trim().toLowerCase();
        const users = (uo.users || []).filter((u) => !q || u.email.toLowerCase().includes(q) || (u.phone || '').toLowerCase().includes(q));
        const eu = state.editingUser;
        const editBoxHtml = eu ? `
          <section class="edit-box">
            <div class="card-head">
              <h2>Chỉnh sửa tài khoản <code>${esc(eu.email)}</code></h2>
              <button type="button" class="btn btn-sm" data-action="cancel-user-edit">Đóng</button>
            </div>
            <div class="llm-form-grid">
              <label class="field"><span>Số dư credit mới</span><input type="number" min="0" data-user-edit-field="setCredits" value="${esc(eu.setCredits)}" /></label>
              <label class="field"><span>Ghi chú điều chỉnh (lưu vào lịch sử giao dịch)</span><input type="text" data-user-edit-field="note" value="${esc(eu.note || '')}" placeholder="vd: Cộng bù credit..." /></label>
            </div>
            <div class="card-head">
              <label class="check"><input type="checkbox" data-user-edit-field="fullPackageActive" ${eu.fullPackageActive ? 'checked' : ''} /><span>Kích hoạt gói Trọn gói / VIP</span></label>
              <button type="button" class="btn btn-primary" data-action="save-user-edit" ${state.saving ? 'disabled' : ''}>Lưu thay đổi</button>
            </div>
          </section>` : '';
        return `
          <section class="kpi-grid">
            ${stat('Tài khoản', fmtInt(s.totalAccounts), `${fmtInt(s.activeSessions)} phiên đang đăng nhập`)}
            ${stat('VIP / Trọn gói', fmtInt(s.vipAccounts), `${fmtInt(s.totalOrders)} đơn thanh toán`)}
            ${stat('Tổng credit', fmtInt(s.totalCredits), 'Đồng bộ với web người dùng')}
            ${stat('Dự án', fmtInt(s.totalProjects), 'Của mọi tài khoản')}
          </section>
          ${editBoxHtml}
          <section class="card">
            <div class="toolbar">
              <input type="search" id="user-search-input" class="search-input" value="${esc(state.userSearch)}" placeholder="Tìm theo email hoặc số điện thoại..." />
              <span class="hint">${fmtInt(users.length)} / ${fmtInt((uo.users || []).length)} tài khoản</span>
            </div>
            ${users.length ? `
              <div class="table-wrap">
                <table class="tbl">
                  <thead><tr><th>Tài khoản</th><th class="num">Credit</th><th>Gói</th><th class="num">Dự án</th><th class="num">Phiên</th><th>Thao tác</th></tr></thead>
                  <tbody>
                    ${users.map((u) => {
                      const isConfirm = state.confirmDeleteUser === u.email;
                      return `<tr>
                        <td><strong>${esc(u.email)}</strong><div class="muted">${esc(u.phone || '—')}</div></td>
                        <td class="num"><strong>${fmtInt(u.credits)}</strong></td>
                        <td>${u.fullPackageActive ? '<span class="chip is-ok">VIP / Trọn gói</span>' : '<span class="chip">Chuẩn</span>'}</td>
                        <td class="num">${esc(u.projectCount)}</td>
                        <td class="num">${esc(u.activeSessions)}</td>
                        <td><div class="row-actions">
                          <button type="button" class="btn btn-sm" data-user-delta="500" data-user-email="${esc(u.email)}">+500</button>
                          <button type="button" class="btn btn-sm" data-user-delta="-500" data-user-email="${esc(u.email)}">−500</button>
                          <button type="button" class="btn btn-sm" data-edit-user="${esc(u.email)}">Sửa</button>
                          ${u.activeSessions > 0 ? `<button type="button" class="btn btn-sm" data-revoke-user="${esc(u.email)}">Đăng xuất</button>` : ''}
                          ${isConfirm
                            ? `<button type="button" class="btn btn-sm btn-danger" data-confirm-delete-user="${esc(u.email)}">Xác nhận xóa tài khoản?</button><button type="button" class="btn btn-sm" data-action="cancel-delete-user">Hủy</button>`
                            : `<button type="button" class="btn btn-sm btn-danger" data-delete-user="${esc(u.email)}">Xóa</button>`}
                        </div></td>
                      </tr>`;
                    }).join('')}
                  </tbody>
                </table>
              </div>` : '<div class="empty-box">Không có tài khoản nào khớp bộ lọc.</div>'}
            <span class="hint">Xóa tài khoản sẽ chuyển các dự án của tài khoản đó vào Thùng rác (khôi phục được 7 ngày); tài khoản thì bị xóa hẳn.</span>
          </section>`;
      }

      function renderProjectsTab() {
        const uo = state.usersOverview;
        const pa = state.projectsAnalytics;
        if ((state.usersLoading && !uo) || (state.projectsAnalyticsLoading && !pa)) {
          return '<div class="banner">Đang tải danh sách & số đo thời gian các dự án...</div>';
        }
        const q = String(state.userSearch || '').trim().toLowerCase();
        const baseProjects = (pa?.projects && pa.projects.length) ? pa.projects : (uo?.projects || []);
        const projects = baseProjects.filter((p) =>
          !q ||
          String(p.projectCode || '').toLowerCase().includes(q) ||
          String(p.ownerEmail || '').toLowerCase().includes(q) ||
          String(p.projectTitle || '').toLowerCase().includes(q) ||
          String(p.cadfabricProjectId || '').toLowerCase().includes(q)
        );
        const ps = pa?.summary || {};
        const trash = state.trash?.items || [];
        const total = ps.totalProjects ?? uo?.summary?.totalProjects ?? 0;
        const maxTotMs = Math.max(1, ...projects.map((p) => Number(p.timings?.totalMs) || 0));
        return `
          <section class="kpi-grid">
            ${stat('Tổng dự án', fmtInt(total), `${fmtInt(ps.with3dCount || 0)} có 3D GLB · ${fmtInt(ps.withSovereignCount || 0)} có Sovereign`)}
            ${stat('TB Dựng 3D OpenBIM', fmtMs(ps.avgOpenbim3dMs), 'Bước khởi tạo 2D/3D ban đầu')}
            ${stat('TB Sovereign 3D', fmtMs(ps.avgSovereignMs), ps.avgBestScore != null ? `TB ${esc(ps.avgRounds ?? '—')} vòng · Điểm VLM ${esc(ps.avgBestScore)}/100` : 'Chưa có lượt Sovereign')}
            ${stat('TB Tổng / 1 Dự án', fmtMs(ps.avgTotalMs), `${fmtInt(ps.totalRpcCalls || 0)} RPC · ${fmtInt(ps.totalRpcErrors || 0)} lỗi`, (ps.totalRpcErrors || 0) ? 'is-warn' : '')}
          </section>
          ${renderProjectDetailBox()}
          <section class="card">
            <div class="toolbar">
              <input type="search" id="user-search-input" class="search-input" value="${esc(state.userSearch)}" placeholder="Tìm mã dự án, mã aa-arc, tên hoặc email chủ sở hữu..." />
              <div class="head-actions">
                <span class="hint">${fmtInt(projects.length)} / ${fmtInt(total)} dự án</span>
                <button type="button" class="btn btn-sm" data-action="export-analytics-csv">Tải CSV phân tích</button>
                <button type="button" class="btn btn-sm" data-action="export-analytics-json">Tải JSON</button>
                ${total > 0 ? (state.confirmPurgeProjects
                  ? '<button type="button" class="btn btn-sm btn-danger" data-action="confirm-purge">Xác nhận chuyển TẤT CẢ dự án vào Thùng rác?</button><button type="button" class="btn btn-sm" data-action="cancel-purge">Hủy</button>'
                  : '<button type="button" class="btn btn-sm btn-danger" data-action="arm-purge">Chuyển tất cả vào Thùng rác</button>') : ''}
              </div>
            </div>
            ${projects.length ? `
              <div class="table-wrap">
                <table class="tbl">
                  <thead><tr><th>Mã</th><th>Dự án & Quy mô</th><th>Chủ sở hữu</th><th class="num">3D OpenBIM</th><th class="num">Sovereign 3D</th><th>Tổng & Nút thắt</th><th>Chất lượng / BOQ</th><th>Thao tác</th></tr></thead>
                  <tbody>
                    ${projects.map((p) => {
                      const tim = p.timings || {};
                      const ss = p.sovereignSummary || null;
                      const qa = p.qa || {};
                      const boq = p.boq || {};
                      const tb = p.topBottleneck || {};
                      const isSel = state.selectedDetailKey && state.selectedDetailKey === p.projectCode;
                      return `<tr style="${isSel ? 'background:rgba(244,217,174,.08)' : ''}">
                        <td><code>${esc(p.projectCode)}</code><div class="muted">${esc(p.currentStage)}/10 · ${fmtInt(p.chatCount || 0)} chat</div></td>
                        <td><strong>${esc(p.projectTitle)}</strong><div class="muted">${esc(p.houseTypeId)} · ${esc(p.lotSize || '—')} · ${esc(p.activeRev)} · <code>${esc(p.cadfabricProjectId || '—')}</code></div></td>
                        <td>${esc(p.ownerEmail)}<div class="muted">${esc(fmtTime(p.updatedAt))}</div></td>
                        <td class="num"><strong>${fmtMs(tim.openbim3dMs)}</strong><div class="muted">Kit ${fmtMs(tim.chatKitMs)}</div></td>
                        <td class="num"><strong>${fmtMs(tim.sovereignMs)}</strong><div class="muted">${ss ? `${esc(ss.roundsExecuted)}v · ${esc(ss.bestScore ?? '—')}/100` : '—'}</div></td>
                        <td><strong>${fmtMs(tim.totalMs)}</strong>${renderPhaseBar(tim)}<div class="muted">${tb.ms ? `${esc(tb.label)} (${esc(tb.sharePct)}%)` : 'Chưa có log RPC'}</div></td>
                        <td><div class="muted">${qa.verdict ? `<span class="chip ${qa.verdict === 'READY_FOR_ENGINEER_SIGN_OFF' ? 'is-ok' : 'is-warn'}">${esc(qa.readinessScore ?? '—')}/100</span>` : '—'}</div><div class="muted">BOQ: ${fmtVndM(boq.knownVnd)} · ${p.bbsApproved ? 'BBS ✓' : 'BBS chờ'}</div></td>
                        <td><div class="row-actions">
                          <button type="button" class="btn btn-sm btn-primary" data-detail-project="${esc(p.projectCode)}" data-detail-cf="${esc(p.cadfabricProjectId || '')}" data-detail-rev="${esc(p.activeRev || 'rev1')}">Chi tiết</button>
                          <button type="button" class="btn btn-sm" data-perf-project="${esc(p.cadfabricProjectId || '')}" data-perf-rev="${esc(p.activeRev || 'rev1')}" ${p.cadfabricProjectId ? '' : 'disabled'}>RPC</button>
                          <button type="button" class="btn btn-sm btn-danger" data-delete-project="${esc(p.projectCode)}">Xóa</button>
                        </div></td>
                      </tr>`;
                    }).join('')}
                  </tbody>
                </table>
              </div>` : '<div class="empty-row">Không có dự án nào khớp bộ lọc.</div>'}
          </section>
          <section class="card">
            <div class="card-head">
              <h2>Thùng rác (${fmtInt(trash.length)})</h2>
              <span>Tự xóa vĩnh viễn sau ${esc(state.trash?.retentionDays ?? 7)} ngày · <code>${esc(state.trash?.trashDir || '')}</code></span>
            </div>
            ${trash.length ? `
              <div class="table-wrap">
                <table class="tbl">
                  <thead><tr><th>Mã</th><th>Dự án</th><th>Chủ sở hữu</th><th>Người xóa</th><th>Xóa lúc</th><th class="num">Còn lại</th><th>Thao tác</th></tr></thead>
                  <tbody>
                    ${trash.map((t) => `<tr>
                      <td><code>${esc(t.projectCode)}</code></td>
                      <td><strong>${esc(t.projectTitle)}</strong><div class="muted">${esc(t.houseTypeId)}${t.hasCadFolder ? ' · có thư mục 3D/BIM' : ''}</div></td>
                      <td>${esc(t.ownerEmail)}</td>
                      <td>${String(t.deletedBy || '').startsWith('admin') ? '<span class="chip is-warn">Quản trị viên</span>' : '<span class="chip">Người dùng</span>'}</td>
                      <td class="muted">${esc(fmtTime(t.deletedAt))}</td>
                      <td class="num">${daysLeft(t.expiresAt)} ngày</td>
                      <td><button type="button" class="btn btn-sm btn-primary" data-restore-trash="${esc(t.trashId)}" ${state.saving ? 'disabled' : ''}>Khôi phục</button></td>
                    </tr>`).join('')}
                  </tbody>
                </table>
              </div>` : '<div class="empty-box">Thùng rác trống.</div>'}
          </section>`;
      }

      function renderPerfTab() {
        const tel = state.telemetry;
        if (state.telemetryLoading && !tel) return '<div class="banner">Đang đọc số đo thời gian...</div>';
        if (!tel) return '<div class="empty-box">Chưa tải được số đo.</div>';
        const ts = tel.summary || {};
        const cmds = tel.byCommand || [];
        const maxTotal = Math.max(1, ...cmds.map((c) => Number(c.totalMs) || 0));
        const p = tel.project;
        const pa = state.projectsAnalytics || {};
        const paProjs = (pa.projects || []).filter((x) => (x.timings?.totalMs || 0) > 0 || x.hasCadFolder);
        const insights = pa.insights || [];
        const windows = [[0, 'Toàn bộ log'], [1, '1 giờ'], [24, '24 giờ'], [168, '7 ngày']];
        return `
          <section class="card">
            <div class="filters">
              <label class="field"><span>Dự án (mã aa-…)</span><input type="text" id="perf-project" value="${esc(state.perfProject)}" placeholder="Tất cả dự án" /></label>
              <label class="field" style="min-width:90px"><span>Phiên bản</span><input type="text" id="perf-rev" value="${esc(state.perfRev)}" /></label>
              <label class="field"><span>Khoảng thời gian</span><select id="perf-window">${windows.map(([v, l]) => `<option value="${v}" ${Number(state.perfWindowH) === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
              <button type="button" class="btn btn-primary" data-action="perf-apply">Áp dụng</button>
              ${state.perfProject ? '<button type="button" class="btn" data-action="perf-clear">Bỏ lọc dự án</button>' : ''}
              <button type="button" class="btn" data-action="export-analytics-csv">Tải CSV phân tích</button>
            </div>
          </section>
          <section class="kpi-grid">
            ${stat('Lượt gọi', fmtInt(ts.calls), ts.firstAt ? `Từ ${esc(fmtTime(ts.firstAt))}` : 'Chưa có dữ liệu')}
            ${stat('TB dựng 3D OpenBIM', fmtMs(pa.summary?.avgOpenbim3dMs), `TB Sovereign 3D: ${fmtMs(pa.summary?.avgSovereignMs)}`)}
            ${stat('Lỗi RPC', fmtInt(ts.errors), ts.calls ? `Tỉ lệ ${((ts.errors / ts.calls) * 100).toFixed(1)}%` : '', ts.errors ? 'is-bad' : '')}
            ${stat('Lượt gần nhất', esc(fmtTime(ts.lastAt)), '', 'is-small')}
          </section>
          ${insights.length ? `
          <section class="card">
            <div class="card-head"><h2>Gợi ý tối ưu hệ thống (từ dữ liệu đo thực tế)</h2><span>Cơ sở dữ liệu & telemetry giúp phát hiện nút thắt</span></div>
            <ul class="insight-list">${insights.map((ins) => `<li>${esc(ins)}</li>`).join('')}</ul>
          </section>` : ''}
          <section class="card">
            <div class="card-head"><h2>Thời gian tạo model 3D theo từng dự án (${fmtInt(paProjs.length)})</h2><span>Tự tổng hợp 3D OpenBIM + Sovereign 3D + Sync kỹ thuật (không cần gõ tay mã dự án)</span></div>
            ${paProjs.length ? `<div class="table-wrap"><table class="tbl">
              <thead><tr><th>Dự án</th><th class="num">3D OpenBIM</th><th class="num">Sovereign 3D</th><th class="num">Render cuối</th><th class="num">Vòng / Điểm</th><th class="num">Tổng</th><th>Nút thắt chính</th><th>Xem</th></tr></thead>
              <tbody>${paProjs.map((pr) => {
                const tim = pr.timings || {};
                const ss = pr.sovereignSummary || {};
                const tb = pr.topBottleneck || {};
                return `<tr>
                  <td><code>${esc(pr.projectCode)}</code> · <strong>${esc(pr.projectTitle)}</strong><div class="muted"><code>${esc(pr.cadfabricProjectId || '—')}</code> · ${esc(pr.lotSize || '—')}</div></td>
                  <td class="num">${fmtMs(tim.openbim3dMs)}</td>
                  <td class="num"><strong>${fmtMs(tim.sovereignMs)}</strong></td>
                  <td class="num">${fmtMs(tim.sovereignFinalRenderMs)}</td>
                  <td class="num">${ss.roundsExecuted ? `${esc(ss.roundsExecuted)}v (R${esc(ss.bestRound ?? '—')}: ${esc(ss.bestScore ?? '—')})` : '—'}</td>
                  <td class="num"><strong>${fmtMs(tim.totalMs)}</strong></td>
                  <td class="muted">${tb.ms ? `${esc(tb.label)} (${esc(tb.sharePct)}%)` : '—'}</td>
                  <td><div class="row-actions">
                    <button type="button" class="btn btn-sm" data-detail-project="${esc(pr.projectCode)}" data-detail-cf="${esc(pr.cadfabricProjectId || '')}" data-detail-rev="${esc(pr.activeRev || 'rev1')}">Hồ sơ</button>
                    <button type="button" class="btn btn-sm" data-perf-project="${esc(pr.cadfabricProjectId || '')}" data-perf-rev="${esc(pr.activeRev || 'rev1')}" ${pr.cadfabricProjectId ? '' : 'disabled'}>Lọc RPC</button>
                  </div></td>
                </tr>`;
              }).join('')}</tbody></table></div>` : '<div class="empty-box">Chưa có dự án nào ghi nhận số đo 3D.</div>'}
          </section>
          ${renderProjectDetailBox()}
          ${p ? `
          <section class="card">
            <div class="card-head"><h2>Sovereign / Gauntlet · <code>${esc(p.projectId)}</code> · ${esc(p.rev)}</h2>
              <span>${p.totalWallS != null ? `Tổng ${fmtMs(Number(p.totalWallS) * 1000)}` : ''}${p.finalRenderS != null ? ` · Render cuối ${fmtMs(Number(p.finalRenderS) * 1000)}` : ''}${p.bestScore != null ? ` · Điểm tốt nhất ${esc(p.bestScore)}/100${p.bestRound != null ? ' (R' + esc(p.bestRound) + ')' : ''}` : ''}</span></div>
            ${(p.rounds || []).length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Vòng</th><th>Nhãn</th><th class="num">Render</th><th class="num">Agent</th><th class="num">Chấm điểm</th><th class="num">Điểm</th></tr></thead><tbody>
              ${p.rounds.map((r) => `<tr><td>R${esc(r.round)}</td><td>${esc(r.label || '')}</td><td class="num">${r.renderS != null ? fmtMs(r.renderS * 1000) : '—'}</td><td class="num">${r.agentS != null ? fmtMs(r.agentS * 1000) : '—'}</td><td class="num">${r.criticS != null ? fmtMs(r.criticS * 1000) : '—'}</td><td class="num">${r.score ?? '—'}</td></tr>`).join('')}
            </tbody></table></div>` : '<div class="empty-box">Không có số đo từng vòng.</div>'}
          </section>` : (state.perfProject ? '<div class="empty-box">Dự án này chưa có số đo Sovereign/Gauntlet cho phiên bản đã chọn.</div>' : '')}
          <section class="card">
            <div class="card-head"><h2>Theo lệnh RPC</h2><span>Xếp theo tổng thời gian chiếm dụng</span></div>
            ${cmds.length ? `<div class="table-wrap"><table class="tbl">
              <thead><tr><th>Lệnh</th><th>Lane</th><th class="num">Số lần</th><th class="num">Lỗi</th><th class="num">TB</th><th class="num">P95</th><th class="num">Max</th><th>Tổng</th><th>Gần nhất</th></tr></thead>
              <tbody>${cmds.map((c) => `<tr>
                <td><code>${esc(c.cmd)}</code></td><td class="muted">${esc(c.lane || '')}</td>
                <td class="num">${fmtInt(c.count)}</td><td class="num ${c.errorCount ? 't-err' : ''}">${fmtInt(c.errorCount)}</td>
                <td class="num">${fmtMs(c.avgMs)}</td><td class="num">${fmtMs(c.p95Ms)}</td><td class="num">${fmtMs(c.maxMs)}</td>
                <td><div class="bar" title="${esc(fmtMs(c.totalMs))}"><i style="width:${Math.max(2, Math.round((Number(c.totalMs) / maxTotal) * 100))}%"></i></div></td>
                <td class="muted">${esc(fmtTime(c.lastAt))}</td></tr>`).join('')}</tbody></table></div>`
              : '<div class="empty-box">Chưa có lượt gọi nào trong khoảng đã chọn.</div>'}
          </section>
          <section class="card">
            <div class="card-head"><h2>Lượt gọi gần nhất</h2><span>Nguồn: <code>${esc(tel.logPath || '')}</code></span></div>
            ${(tel.recent || []).length ? `<div class="table-wrap"><table class="tbl">
              <thead><tr><th>Lệnh</th><th>Dự án</th><th>Trạng thái</th><th class="num">Tổng</th><th class="num">Python</th><th class="num">Chờ hàng đợi</th><th>Lúc</th></tr></thead>
              <tbody>${tel.recent.map((r) => `<tr>
                <td><code>${esc(r.cmd)}</code></td><td class="muted">${esc(r.projectId || '—')}</td>
                <td>${r.status === 'ok' ? '<span class="chip is-ok">ok</span>' : `<span class="chip is-fail" title="${esc(r.error || '')}">${esc(r.status)}</span>`}</td>
                <td class="num">${fmtMs(r.totalMs)}</td><td class="num">${fmtMs(r.pythonMs)}</td><td class="num">${fmtMs(r.queueWaitMs)}</td>
                <td class="muted">${esc(fmtTime(r.completedAt))}</td></tr>`).join('')}</tbody></table></div>`
              : '<div class="empty-box">Chưa có.</div>'}
          </section>`;
      }

      async function adminGet(url) {
        const resp = await fetch(url, { headers: authHeaders(), cache: 'no-store' });
        if (resp.status === 401) {
          state.needsToken = true;
          throw new Error('Token không hợp lệ hoặc chưa cung cấp.');
        }
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
        return data;
      }

      async function loadTelemetry() {
        state.telemetryLoading = true;
        render();
        try {
          const qs = new URLSearchParams({ limit: '60', rev: state.perfRev || 'rev1', windowH: String(state.perfWindowH || 0) });
          if (state.perfProject) qs.set('projectId', state.perfProject);
          state.telemetry = await adminGet('/admin/api/telemetry?' + qs.toString());
        } catch (err) {
          state.error = err?.message || 'Không đọc được số đo thời gian.';
        }
        state.telemetryLoading = false;
        render();
      }

      async function loadProjectsAnalytics() {
        state.projectsAnalyticsLoading = true;
        render();
        try {
          const qs = new URLSearchParams({ windowH: String(state.perfWindowH || 0) });
          state.projectsAnalytics = await adminGet('/admin/api/projects/analytics?' + qs.toString());
        } catch (err) {
          state.error = err?.message || 'Không đọc được phân tích hiệu năng dự án.';
        }
        state.projectsAnalyticsLoading = false;
        render();
      }

      async function loadProjectDetail({ code = '', projectId = '', rev = 'rev1' } = {}) {
        state.projectDetailLoading = true;
        state.selectedDetailKey = code || projectId || '';
        render();
        try {
          const qs = new URLSearchParams({ rev: rev || 'rev1' });
          if (code) qs.set('code', code);
          if (projectId) qs.set('projectId', projectId);
          state.projectDetail = await adminGet('/admin/api/projects/detail?' + qs.toString());
        } catch (err) {
          state.error = err?.message || 'Không đọc được hồ sơ chi tiết dự án.';
          state.projectDetail = null;
        }
        state.projectDetailLoading = false;
        render();
      }

      async function exportAnalyticsCsv() {
        try {
          const qs = new URLSearchParams({ windowH: String(state.perfWindowH || 0) });
          if (state.userSearch) qs.set('q', state.userSearch);
          const resp = await fetch('/admin/api/projects/analytics.csv?' + qs.toString(), { headers: authHeaders(), cache: 'no-store' });
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = 'ai_architect_projects_telemetry.csv';
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(url);
        } catch (err) {
          state.error = err?.message || 'Không thể tải CSV phân tích.';
          render();
        }
      }

      function exportAnalyticsJson() {
        const data = state.projectsAnalytics || {};
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'ai_architect_projects_telemetry.json';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      }

      async function loadTrash() {
        state.trashLoading = true;
        try {
          state.trash = await adminGet('/admin/api/trash');
        } catch (err) {
          state.error = err?.message || 'Không đọc được Thùng rác.';
        }
        state.trashLoading = false;
        render();
      }

      function loadAll() {
        loadOverview(true);
        loadUsersOverview(true);
        loadTelemetry();
        loadProjectsAnalytics();
        loadTrash();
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
          if (data.trash) state.trash = data.trash;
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
          loadAll();
          return;
        }
        if (t.closest('[data-action="refresh"]')) {
          state.error = '';
          state.banner = '';
          if (state.activeTab === 'users') loadUsersOverview();
          else if (state.activeTab === 'projects') { loadUsersOverview(); loadProjectsAnalytics(); loadTrash(); }
          else if (state.activeTab === 'perf') { loadTelemetry(); loadProjectsAnalytics(); }
          else if (state.activeTab === 'models') loadOverview();
          else loadAll();
          return;
        }
        const tabBtn = t.closest('[data-tab]');
        if (tabBtn) {
          const next = tabBtn.getAttribute('data-tab') || 'overview';
          state.activeTab = next;
          state.error = '';
          state.banner = '';
          window.scrollTo(0, 0);
          if ((next === 'users' || next === 'projects') && !state.usersOverview) loadUsersOverview(true);
          if ((next === 'projects' || next === 'perf') && !state.projectsAnalytics) loadProjectsAnalytics();
          else if (next === 'perf') loadTelemetry();
          else render();
          return;
        }
        const detailBtn = t.closest('[data-detail-project]');
        if (detailBtn) {
          const code = detailBtn.getAttribute('data-detail-project') || '';
          const cf = detailBtn.getAttribute('data-detail-cf') || '';
          const rev = detailBtn.getAttribute('data-detail-rev') || 'rev1';
          loadProjectDetail({ code, projectId: cf, rev });
          return;
        }
        if (t.closest('[data-action="close-project-detail"]')) {
          state.projectDetail = null;
          state.selectedDetailKey = '';
          render();
          return;
        }
        if (t.closest('[data-action="export-analytics-csv"]')) {
          exportAnalyticsCsv();
          return;
        }
        if (t.closest('[data-action="export-analytics-json"]')) {
          exportAnalyticsJson();
          return;
        }
        const perfProjBtn = t.closest('[data-perf-project]');
        if (perfProjBtn) {
          state.perfProject = perfProjBtn.getAttribute('data-perf-project') || '';
          state.perfRev = perfProjBtn.getAttribute('data-perf-rev') || 'rev1';
          state.activeTab = 'perf';
          window.scrollTo(0, 0);
          loadTelemetry();
          if (!state.projectsAnalytics) loadProjectsAnalytics();
          return;
        }
        if (t.closest('[data-action="perf-apply"]')) {
          state.perfProject = String(document.getElementById('perf-project')?.value || '').trim();
          state.perfRev = String(document.getElementById('perf-rev')?.value || 'rev1').trim() || 'rev1';
          state.perfWindowH = Number(document.getElementById('perf-window')?.value || 0);
          loadTelemetry();
          loadProjectsAnalytics();
          return;
        }
        if (t.closest('[data-action="perf-clear"]')) {
          state.perfProject = '';
          loadTelemetry();
          return;
        }
        const restoreBtn = t.closest('[data-restore-trash]');
        if (restoreBtn) {
          const tid = restoreBtn.getAttribute('data-restore-trash');
          if (tid) mutateUserOrProject('/admin/api/trash/restore', 'POST', { trashId: tid }, 'Đã khôi phục dự án ' + tid.replace(/-\d+$/, '') + ' về chủ sở hữu.');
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
          if (email) mutateUserOrProject('/admin/api/users/' + encodeURIComponent(email), 'DELETE', {}, `Đã xóa tài khoản ${email}; các dự án của tài khoản đã vào Thùng rác.`).then(loadTrash);
          return;
        }
        const delProjBtn = t.closest('[data-delete-project]');
        if (delProjBtn) {
          const code = delProjBtn.getAttribute('data-delete-project');
          if (code) mutateUserOrProject('/admin/api/projects/' + encodeURIComponent(code), 'DELETE', {}, `Đã chuyển dự án ${code} vào Thùng rác (khôi phục được trong 7 ngày).`).then(loadTrash);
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
          mutateUserOrProject('/admin/api/projects/purge', 'POST', {}, 'Đã chuyển toàn bộ dự án vào Thùng rác (tài khoản giữ nguyên, khôi phục được trong 7 ngày).').then(loadTrash);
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
        else if (t instanceof HTMLInputElement && t.type === 'number') {
          const n = Number(t.value);
          cur[leaf] = t.value !== '' && Number.isFinite(n) ? n : Number(t.getAttribute('data-default') || 0);
        }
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
      loadAll();
    })();
  </script>
</body>
</html>
"""


def render_admin_html() -> str:
    """Return the standalone AI Architect Backend Admin Dashboard HTML page."""
    return ADMIN_HTML
