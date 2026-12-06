(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function ago(sec) {
    if (sec < 60) return sec + " giây trước";
    if (sec < 3600) return Math.floor(sec / 60) + " phút trước";
    return Math.floor(sec / 3600) + " giờ trước";
  }
  // Names are tenant-chosen text: only ever put into the page with textContent, never as HTML.
  function cell(text, cls) {
    var td = document.createElement("td");
    if (cls) td.className = cls;
    td.textContent = text;
    return td;
  }
  function renderUsers(u, min) {
    var tb = $("who"), list = u.users || [];
    $("whoT").textContent = "Ai đang dùng (" + list.length + " người trong " + min + " phút qua hoặc đang chạy)";
    $("whoReqH").textContent = "Yêu cầu / " + min + " phút";
    tb.textContent = "";
    if (!list.length) {
      var tr0 = document.createElement("tr"), td0 = cell("Không có ai dùng trong " + min + " phút qua.", "mut");
      td0.colSpan = 5; tr0.appendChild(td0); tb.appendChild(tr0);
      return;
    }
    list.forEach(function (x) {
      var tr = document.createElement("tr"), name = document.createElement("td");
      var dot = document.createElement("span");
      dot.className = "dot" + (x.inflight > 0 ? " on" : "");
      name.appendChild(dot);
      name.appendChild(document.createTextNode(x.name || x.id));
      if (x.inflight > 0 || x.queued > 0) name.className = "who-busy";
      tr.appendChild(name);
      tr.appendChild(cell(x.inflight, "num"));
      tr.appendChild(cell(x.queued, "num"));
      tr.appendChild(cell(x.requests, "num"));
      tr.appendChild(cell(x.last_request_unix ? ago(Math.max(0, u.now_unix - x.last_request_unix)) : "–"));
      tb.appendChild(tr);
    });
  }
  function render(u) {
    var st = $("state"), min = Math.round(u.window_seconds / 60);
    var cls, emoji, label, sub;
    if (u.slots === 0) {
      cls = "down"; emoji = "⚪"; label = "Không có máy phục vụ"; sub = "Chưa có máy chạy model nào sẵn sàng.";
    } else if (u.queued > 0) {
      cls = "full"; emoji = "🔴"; label = "Đang đông, có hàng đợi";
      sub = u.queued + " yêu cầu đang chờ tới lượt.";
    } else if (u.inflight >= u.slots) {
      cls = "full"; emoji = "🟠"; label = "Đã kín chỗ";
      sub = "Mọi luồng đều bận, yêu cầu mới có thể phải chờ.";
    } else if (u.inflight > 0) {
      cls = "busy"; emoji = "🟡"; label = "Đang có người dùng";
      sub = "Còn " + (u.slots - u.inflight) + " luồng trống.";
    } else {
      cls = "idle"; emoji = "🟢"; label = "Đang rảnh";
      sub = u.last_request_unix ? "Yêu cầu gần nhất: " + ago(Math.max(0, u.now_unix - u.last_request_unix)) : "Chưa có yêu cầu nào kể từ lúc khởi động.";
    }
    st.className = "state " + cls;
    $("emoji").textContent = emoji; $("label").textContent = label; $("sub").textContent = sub;
    var sl = $("slots"); sl.textContent = "";
    for (var i = 0; i < u.slots; i++) {
      var d = document.createElement("div");
      d.className = "slot" + (i < u.inflight ? " on" : "");
      sl.appendChild(d);
    }
    $("busy").textContent = u.users_busy; $("queued").textContent = u.queued;
    $("recent").textContent = u.users_recent; $("reqs").textContent = u.requests_recent;
    renderUsers(u, min);
    $("recentT").textContent = "người dùng trong " + min + " phút qua";
    $("reqsT").textContent = "yêu cầu trong " + min + " phút qua";
    $("foot").textContent = "Cập nhật " + new Date().toLocaleTimeString("vi-VN") + " · tự làm mới mỗi 3 giây · " + u.inflight + "/" + u.slots + " luồng đang bận";
  }
  function fail() {
    $("state").className = "state down"; $("emoji").textContent = "⚠️";
    $("label").textContent = "Không đọc được trạng thái"; $("sub").textContent = "Gateway không phản hồi.";
  }
  var asked = false;
  function needLogin(code) {
    // Neutral placeholder (not an error page): the login dialog from common.js is what the visitor should act on.
    $("state").className = "state idle"; $("emoji").textContent = "🔐";
    $("label").textContent = code === 403 ? "Chỉ dành cho quản trị viên" : "Cần đăng nhập quản trị";
    $("sub").textContent = code === 403 ? "Tài khoản hiện tại không có quyền admin." : "Đăng nhập bằng tài khoản admin để xem trạng thái hệ thống.";
    $("slots").textContent = "";
    $("foot").textContent = "";
  }
  function tick() {
    if (!store.get("aicf_admin")) {
      needLogin(401);
      if (!asked) { asked = true; api("/api/usage").catch(function () {}); } // opens the login dialog once
      return;
    }
    var c = new AbortController(), t = setTimeout(function () { c.abort(); }, 4000);
    api("/api/usage", { cache: "no-store", signal: c.signal })
      .then(function (r) {
        if (r.status === 401 || r.status === 403) { needLogin(r.status); return null; }
        if (!r.ok) throw new Error(r.status);
        return r.json();
      })
      .then(function (u) { if (u) render(u); }, fail)
      .then(function () { clearTimeout(t); });
  }
  tick(); setInterval(tick, 3000);
})();
