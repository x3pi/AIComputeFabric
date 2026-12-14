// Shared offline form validation, unit formatting, IME-safe Enter, and accessible error helpers.

let errSeq = 0;
let liveAnnouncer = null;
let announceTimer = 0;

function ensureAnnouncer() {
  if (typeof document === "undefined") return null;
  if (liveAnnouncer && liveAnnouncer.isConnected) return liveAnnouncer;
  liveAnnouncer = document.createElement("div");
  liveAnnouncer.setAttribute("aria-live", "polite");
  liveAnnouncer.className = "visually-hidden";
  document.body.appendChild(liveAnnouncer);
  return liveAnnouncer;
}

export function isImeEnter(ev) {
  return !!ev && ev.key === "Enter" && !ev.isComposing && ev.keyCode !== 229;
}

export function parseNum(raw, opts = {}) {
  const label = opts.label || "Giá trị";
  const unit = opts.unit ? " " + opts.unit : "";
  const s = String(raw == null ? "" : raw).trim().replace(/\s+/g, "").replace(",", ".");
  if (!s) {
    if (opts.required) {
      return { ok: false, empty: true, value: null, error: `Nhập ${label}${unit ? " (" + opts.unit + ")" : ""}.` };
    }
    return { ok: true, empty: true, value: null, error: "" };
  }
  if (!/^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(s)) {
    return { ok: false, empty: false, value: null, error: `${label}: chỉ nhập số${opts.unit ? " (" + opts.unit + ")" : ""}.` };
  }
  const n = Number(s);
  if (!Number.isFinite(n)) {
    return { ok: false, empty: false, value: null, error: `${label}: số không hợp lệ.` };
  }
  if (opts.integer && !Number.isInteger(n)) {
    return { ok: false, empty: false, value: null, error: `${label}: nhập số nguyên${unit}.` };
  }
  if (opts.min != null && n < opts.min) {
    return {
      ok: false, empty: false, value: null,
      error: opts.max != null ? `${label}: từ ${opts.min} đến ${opts.max}${unit}.` : `${label}: tối thiểu ${opts.min}${unit}.`,
    };
  }
  if (opts.max != null && n > opts.max) {
    return {
      ok: false, empty: false, value: null,
      error: opts.min != null ? `${label}: từ ${opts.min} đến ${opts.max}${unit}.` : `${label}: tối đa ${opts.max}${unit}.`,
    };
  }
  return { ok: true, empty: false, value: n, error: "" };
}

export function parseFieldNum(el, opts = {}) {
  const label = opts.label || "Giá trị";
  if (el && el.validity && el.validity.badInput) {
    return { ok: false, empty: false, value: null, error: `${label}: chỉ nhập số${opts.unit ? " (" + opts.unit + ")" : ""}.` };
  }
  return parseNum(el ? el.value : "", opts);
}

export function parseDims3(raw) {
  const s = String(raw == null ? "" : raw).trim();
  if (!s) return { ok: true, empty: true, normalized: "", error: "" };
  const m = s.match(/^\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*$/i);
  if (!m) {
    return { ok: false, empty: false, normalized: "", error: "Nhập 3 cạnh mm theo dạng Dài×Rộng×Cao, vd: 450×520×820." };
  }
  const dims = [m[1], m[2], m[3]].map((p) => Number(p.replace(",", ".")));
  if (dims.some((v) => !Number.isFinite(v) || v <= 0 || v > 50000)) {
    return { ok: false, empty: false, normalized: "", error: "Mỗi cạnh phải lớn hơn 0 và ≤ 50.000 mm." };
  }
  return { ok: true, empty: false, normalized: dims.map((v) => Math.round(v)).join("x"), dims, error: "" };
}

function findOrMakeErrorNode(el) {
  if (!el) return null;
  let id = el.dataset.error;
  let node = id ? document.getElementById(id) : null;
  if (!node) {
    id = "fux-err-" + (++errSeq);
    el.dataset.error = id;
    node = document.createElement("div");
    node.id = id;
    node.className = "field-err";
    const host = el.closest(".unit-wrap") || el;
    host.insertAdjacentElement("afterend", node);
  }
  return node;
}

function linkError(el, shown) {
  const errorId = el && el.dataset ? el.dataset.error : "";
  if (!errorId) return;
  const ids = (el.getAttribute("aria-describedby") || "").split(/\s+/).filter((x) => x && x !== errorId);
  if (shown) ids.push(errorId);
  if (ids.length) el.setAttribute("aria-describedby", ids.join(" "));
  else el.removeAttribute("aria-describedby");
}

export function setFieldError(el, msg, announce = true) {
  if (!el) return;
  const text = String(msg || "").trim();
  const node = findOrMakeErrorNode(el);
  if (!text) {
    clearFieldError(el);
    return;
  }
  el.classList.add("is-invalid");
  el.setAttribute("aria-invalid", "true");
  if (typeof el.setCustomValidity === "function" && el.validity && !el.validity.badInput) {
    el.setCustomValidity(text);
  }
  if (node) {
    node.textContent = "⚠ " + text;
    node.style.display = "block";
    linkError(el, true);
  }
  if (announce) {
    const region = ensureAnnouncer();
    if (region) {
      clearTimeout(announceTimer);
      region.textContent = "";
      announceTimer = setTimeout(() => { region.textContent = text; }, 200);
    }
  }
}

export function clearFieldError(el) {
  if (!el) return;
  el.classList.remove("is-invalid");
  el.setAttribute("aria-invalid", "false");
  if (typeof el.setCustomValidity === "function") el.setCustomValidity("");
  const id = el.dataset ? el.dataset.error : "";
  if (id) {
    const node = document.getElementById(id);
    if (node) {
      node.textContent = "";
      node.style.display = "none";
    }
    linkError(el, false);
  }
}

export function initFormAria(root = document) {
  if (!root || typeof root.querySelectorAll !== "function") return;
  root.querySelectorAll("input, select, textarea").forEach((el) => {
    if (!el.hasAttribute("aria-invalid")) el.setAttribute("aria-invalid", "false");
  });
  if (root.__fuxWired) return;
  root.__fuxWired = true;
  const syncNative = (el) => {
    if (!el || !el.matches || !el.matches("input, select, textarea")) return;
    if (el.classList.contains("is-invalid")) return;
    const bad = el.matches(":user-invalid");
    el.setAttribute("aria-invalid", bad ? "true" : "false");
  };
  root.addEventListener("blur", (e) => syncNative(e.target), true);
  root.addEventListener("change", (e) => syncNative(e.target), true);
  root.addEventListener("input", (e) => {
    const el = e.target;
    if (el && el.matches && el.matches("input, select, textarea")) clearFieldError(el);
  }, true);
}
