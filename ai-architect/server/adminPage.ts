/**
 * Self-contained admin dashboard page (no bundler entry needed, works in dev and prod).
 * Shows backend timing telemetry that must not be shown to end users.
 */
export const ADMIN_DASHBOARD_HTML = `<!doctype html>
<html lang="vi">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta name="robots" content="noindex" />
<title>AI Architect — Admin</title>
<style>
  :root { color-scheme: dark; --bg:#10161e; --card:#18212c; --line:rgba(255,255,255,.09); --fg:#e8edf2; --mut:#93a1b0; --acc:#f4d9ae; --bad:#ff8a80; }
  * { box-sizing: border-box; }
  body { margin:0; font:13px/1.45 system-ui,-apple-system,Segoe UI,sans-serif; background:var(--bg); color:var(--fg); }
  header { display:flex; flex-wrap:wrap; gap:10px; align-items:center; padding:14px 20px; border-bottom:1px solid var(--line); }
  h1 { font-size:16px; margin:0 12px 0 0; color:var(--acc); }
  h2 { font-size:13px; margin:0 0 8px; color:var(--acc); }
  input, button { font:inherit; color:var(--fg); background:#0c1117; border:1px solid var(--line); border-radius:7px; padding:5px 9px; }
  button { cursor:pointer; background:#233041; }
  main { padding:16px 20px; display:grid; gap:14px; }
  section { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 14px; overflow:auto; }
  table { border-collapse:collapse; width:100%; }
  th, td { text-align:left; padding:5px 8px; border-bottom:1px solid var(--line); white-space:nowrap; }
  th { color:var(--mut); font-weight:600; }
  td.num { text-align:right; font-variant-numeric:tabular-nums; }
  .mut { color:var(--mut); } .bad { color:var(--bad); }
  .pills { display:flex; flex-wrap:wrap; gap:6px; }
  .pill { padding:3px 9px; border-radius:999px; background:rgba(244,217,174,.1); border:1px solid rgba(244,217,174,.3); }
  #err { color:var(--bad); }
</style>
</head>
<body>
<header>
  <h1>AI Architect · Admin</h1>
  <label>Project <input id="pid" placeholder="(tất cả)" size="22" /></label>
  <label>Rev <input id="rev" value="rev1" size="6" /></label>
  <label>Số bản ghi <input id="limit" type="number" value="50" min="1" max="100" style="width:70px" /></label>
  <button id="go">↻ Làm mới</button>
  <span id="err"></span>
  <span class="mut" id="gen"></span>
</header>
<main>
  <section>
    <h2>Cài đặt Sovereign Agent Studio</h2>
    <div class="pills" style="align-items:center">
      <label>Số vòng lặp tối đa <input id="cfgRounds" type="number" min="1" max="25" style="width:70px" /></label>
      <label>Model điều phối <input id="cfgModel" list="cfgModels" size="26" /></label>
      <label>Model chấm (critic) <input id="cfgCritic" list="cfgModels" size="26" /></label>
      <datalist id="cfgModels"></datalist>
      <button id="cfgSave">Lưu cài đặt</button>
      <span id="cfgMsg" class="mut"></span>
    </div>
    <div class="mut" style="margin-top:6px">Áp dụng cho mọi lần người dùng bấm "Chạy Sovereign Agent Studio". "auto" = tự chọn model mạnh nhất đang có.</div>
  </section>
  <section id="sov"><h2>Sovereign / Gauntlet của project</h2><div class="mut">Nhập Project để xem thời gian từng vòng.</div></section>
  <section><h2>Theo lệnh RPC</h2><div id="cmds" class="mut">Đang tải…</div></section>
  <section><h2>Job đang chạy</h2><div id="jobs" class="mut">—</div></section>
  <section><h2>Lượt RPC gần nhất</h2><div id="runs" class="mut">—</div></section>
</main>
<script>
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]; }); };
  var ms = function (v) {
    var n = Number(v); if (v == null || !isFinite(n)) return '—';
    if (n < 1000) return Math.round(n) + 'ms';
    if (n < 60000) return (n / 1000).toFixed(1) + 's';
    return Math.floor(n / 60000) + 'p ' + Math.round((n % 60000) / 1000) + 's';
  };
  var when = function (t) { return t ? new Date(t).toLocaleString('vi-VN') : '—'; };
  var qs = new URLSearchParams(location.search);
  if (qs.get('projectId')) $('pid').value = qs.get('projectId');
  if (qs.get('rev')) $('rev').value = qs.get('rev');
  var token = sessionStorage.getItem('aa_admin_token') || '';

  function table(head, rows) {
    return '<table><thead><tr>' + head.map(function (h) { return '<th>' + h + '</th>'; }).join('') + '</tr></thead><tbody>' +
      rows.join('') + '</tbody></table>';
  }

  function render(d) {
    $('gen').textContent = 'Cập nhật ' + when(d.generatedAt) + ' · ' + (d.totalRecorded || 0) + ' bản ghi';
    var cmds = d.byCommand || [];
    $('cmds').innerHTML = cmds.length ? table(
      ['Lệnh', 'Lane', 'Số lần', 'Lỗi', 'TB', 'P95', 'Min', 'Max', 'Gần nhất', 'Python', 'Lúc'],
      cmds.map(function (c) {
        return '<tr><td>' + esc(c.cmd) + '</td><td>' + esc(c.lane) + '</td><td class="num">' + c.count + '</td><td class="num' + (c.errorCount ? ' bad' : '') + '">' + c.errorCount +
          '</td><td class="num">' + ms(c.avgMs) + '</td><td class="num">' + ms(c.p95Ms) + '</td><td class="num">' + ms(c.minMs) + '</td><td class="num">' + ms(c.maxMs) +
          '</td><td class="num">' + ms(c.lastMs) + '</td><td class="num">' + ms(c.lastPythonMs) + '</td><td>' + when(c.lastAt) + '</td></tr>';
      })) : 'Chưa có log RPC.';
    var jobs = d.activeJobs || [];
    $('jobs').innerHTML = jobs.length ? table(['Job', 'Bước', 'Project', '%', 'Thông điệp'], jobs.map(function (j) {
      return '<tr><td>' + esc(j.jobId) + '</td><td>' + esc(j.step || j.cmd) + '</td><td>' + esc(j.projectId) + '</td><td class="num">' + esc(j.percent) + '</td><td>' + esc(j.message) + '</td></tr>';
    })) : 'Không có job nào đang chạy.';
    var runs = d.recentRuns || [];
    $('runs').innerHTML = runs.length ? table(['Lệnh', 'Project', 'Trạng thái', 'Tổng', 'Python', 'Chờ hàng đợi', 'Lúc'], runs.map(function (r) {
      return '<tr><td>' + esc(r.cmd) + '</td><td>' + esc(r.projectId || '') + '</td><td class="' + (r.status === 'ok' ? '' : 'bad') + '">' + esc(r.status) +
        '</td><td class="num">' + ms(r.totalMs) + '</td><td class="num">' + ms(r.pythonMs) + '</td><td class="num">' + ms(r.queueWaitMs) + '</td><td>' + when(r.completedAt) + '</td></tr>';
    })) : 'Chưa có.';
    var s = d.projectSovereignTimings;
    var sov = '<h2>Sovereign / Gauntlet của project</h2>';
    if (!s) {
      sov += '<div class="mut">' + ($('pid').value.trim() ? 'Project này chưa có số đo Sovereign/Gauntlet.' : 'Nhập Project để xem thời gian từng vòng.') + '</div>';
    } else {
      sov += '<div class="pills">' +
        (s.totalWallS != null ? '<span class="pill">Tổng: ' + esc(s.totalWallMin) + ' phút (' + Number(s.totalWallS).toFixed(1) + 's)</span>' : '') +
        (s.finalRenderS != null ? '<span class="pill">Render cuối: ' + Number(s.finalRenderS).toFixed(1) + 's</span>' : '') +
        (s.roundsExecuted != null ? '<span class="pill">Số vòng: ' + esc(s.roundsExecuted) + '</span>' : '') +
        (s.bestScore != null ? '<span class="pill">Điểm tốt nhất: ' + esc(s.bestScore) + '/100 (R' + esc(s.bestRound) + ')</span>' : '') +
        '</div>';
      var rt = s.roundTimings || [];
      if (rt.length) {
        sov += '<div style="margin-top:8px">' + table(['Vòng', 'Nhãn', 'Render', 'Agent', 'Critic', 'Điểm'], rt.map(function (r) {
          return '<tr><td>R' + esc(r.round) + '</td><td>' + esc(r.label) + '</td><td class="num">' + (r.renderS != null ? r.renderS + 's' : '—') + '</td><td class="num">' +
            (r.agentS != null ? r.agentS + 's' : '—') + '</td><td class="num">' + (r.criticS != null ? r.criticS + 's' : '—') + '</td><td class="num">' + (r.score != null ? r.score : '—') + '</td></tr>';
        })) + '</div>';
      }
    }
    $('sov').innerHTML = sov;
  }

  function load() {
    $('err').textContent = '';
    var p = new URLSearchParams();
    if ($('pid').value.trim()) p.set('projectId', $('pid').value.trim());
    p.set('rev', $('rev').value.trim() || 'rev1');
    p.set('limit', $('limit').value || '50');
    var headers = token ? { 'X-Admin-Token': token } : {};
    return fetch('/api/cadfabric/v2/admin/telemetry?' + p.toString(), { headers: headers, credentials: 'same-origin' })
      .then(function (r) {
        if (r.status === 403) {
          var t = prompt('Nhập mã quản trị (AA_ADMIN_TOKEN):') || '';
          if (t && t !== token) { token = t; sessionStorage.setItem('aa_admin_token', t); return load(); }
          throw new Error('Không có quyền quản trị.');
        }
        return r.json();
      })
      .then(function (d) { if (d === true || d === false) return d; if (d) { if (!d.ok) throw new Error(d.error || 'Lỗi'); render(d); } return true; })
      .catch(function (e) { $('err').textContent = e.message || String(e); return false; });
  }
  function adminFetch(url, opts) {
    opts = opts || {};
    opts.credentials = 'same-origin';
    opts.headers = Object.assign({ 'Content-Type': 'application/json' }, token ? { 'X-Admin-Token': token } : {}, opts.headers || {});
    return fetch(url, opts).then(function (r) {
      if (r.status === 403) throw new Error('Không có quyền quản trị.');
      return r.json();
    }).then(function (d) { if (!d || !d.ok) throw new Error((d && d.error) || 'Lỗi'); return d; });
  }
  function fillSettings(d) {
    $('cfgRounds').value = d.gauntletMaxRounds;
    $('cfgModel').value = d.sovereignModel || 'auto';
    $('cfgCritic').value = d.sovereignCriticModel || 'auto';
    if (Array.isArray(d.availableModels)) {
      $('cfgModels').innerHTML = d.availableModels.map(function (m) { return '<option value="' + esc(m) + '"></option>'; }).join('');
    }
  }
  function loadSettings() {
    $('cfgMsg').textContent = 'Đang tải…';
    adminFetch('/api/cadfabric/v2/admin/gauntlet-settings')
      .then(function (d) { fillSettings(d); $('cfgMsg').textContent = ''; })
      .catch(function (e) { $('cfgMsg').textContent = e.message; });
  }
  $('cfgSave').addEventListener('click', function () {
    var rounds = Math.max(1, Math.min(25, Math.round(Number($('cfgRounds').value) || 3)));
    $('cfgMsg').textContent = 'Đang lưu…';
    adminFetch('/api/cadfabric/v2/admin/gauntlet-settings', {
      method: 'PATCH',
      body: JSON.stringify({
        gauntletMaxRounds: rounds,
        sovereignModel: $('cfgModel').value.trim() || 'auto',
        sovereignCriticModel: $('cfgCritic').value.trim() || 'auto'
      })
    }).then(function (d) {
      $('cfgRounds').value = d.gauntletMaxRounds;
      $('cfgModel').value = d.sovereignModel;
      $('cfgCritic').value = d.sovereignCriticModel;
      $('cfgMsg').textContent = 'Đã lưu ' + new Date().toLocaleTimeString('vi-VN');
    }).catch(function (e) { $('cfgMsg').textContent = e.message; });
  });
  $('go').addEventListener('click', load);
  // Settings after telemetry so a token prompt (403) happens once.
  load().then(loadSettings);
})();
</script>
</body>
</html>`;
