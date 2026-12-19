import { aiStageRunner } from '../animation/aiStageRunner.js';
import { cadfabricService } from '../cadfabric/cadfabricService.js';
import { analyzeUploadedReferenceTemplate } from '../data/designTemplateLibrary.js';
import { HOUSE_TEMPLATES } from '../data/houseTemplates.js';
import { aiService, authService, uploadService } from '../services/platformServices.js';
import { architectStore } from '../state/store.js';
import { registerCustomMaterialFromFile, STUDIO_PARTS } from '../studio/materialLibrary.js';
import { ICONS } from './icons.js';

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function sanitizeVisibleBrandText(text) {
  return String(text ?? '')
    .replace(/\bCadFabric\b/gi, 'AI Architect')
    .replace(/Thuyết minh AI\s*\([^)]*?·\s*([\d.,]+s)\)/gi, 'Thuyết minh AI ($1)')
    .replace(/Thuyết minh AI\s*\((?![\d.,]+s\))[^)]+\)/gi, 'Thuyết minh AI')
    .replace(
      /\b(?:claude|openai|anthropic|gemini|qwen|deepseek|codex|agy)(?::[^\s)·,;]+)?(?:@[^\s)·,;]+)?(?:\s*->\s*(?:claude|openai|anthropic|gemini|qwen|deepseek|codex|agy|cv_only|cv_plan|nlp_rules)(?::[^\s)·,;]+)?(?:@[^\s)·,;]+)?)?/gi,
      'AI'
    )
    .replace(/\b(?:sonnet|opus|haiku|gpt-[\w.-]+|cv_only|cv_plan|nlp_rules)\b/gi, 'AI');
}

/**
 * Generates a crisp deterministic 21×21 QR-style SVG visual from the order's qrPayload
 * with 3 canonical finder patterns + deterministic hashed data modules (zero external CDN deps).
 */
function renderDeterministicQrSvg(payload = '') {
  const size = 21;
  let seed = 2166136261;
  for (let i = 0; i < payload.length; i += 1) {
    seed ^= payload.charCodeAt(i);
    seed = Math.imul(seed, 16777619);
  }
  const nextBit = () => {
    seed ^= seed << 13;
    seed ^= seed >>> 17;
    seed ^= seed << 5;
    return (seed >>> 0) & 1;
  };

  const isFinderZone = (r, c) =>
    (r < 8 && c < 8) || (r < 8 && c >= size - 8) || (r >= size - 8 && c < 8);

  const rects = [];
  // 3 Finder squares (top-left, top-right, bottom-left)
  const finderOrigins = [
    [0, 0],
    [0, size - 7],
    [size - 7, 0],
  ];
  finderOrigins.forEach(([or, oc]) => {
    rects.push(`<rect x="${oc}" y="${or}" width="7" height="7" rx="0.8" fill="#1F252C"/>`);
    rects.push(`<rect x="${oc + 1}" y="${or + 1}" width="5" height="5" rx="0.4" fill="#FAF6EE"/>`);
    rects.push(`<rect x="${oc + 2}" y="${or + 2}" width="3" height="3" rx="0.3" fill="#1F252C"/>`);
  });

  // Timing & deterministic data modules
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (isFinderZone(r, c)) continue;
      if (r === 6 || c === 6) {
        if ((r + c) % 2 === 0) {
          rects.push(`<rect x="${c}" y="${r}" width="1" height="1" fill="#1F252C"/>`);
        }
        continue;
      }
      if (nextBit() === 1) {
        rects.push(`<rect x="${c}" y="${r}" width="1" height="1" rx="0.15" fill="#1F252C"/>`);
      }
    }
  }

  return `
    <svg class="chat-qr-svg" viewBox="-1.5 -1.5 ${size + 3} ${size + 3}" role="img" aria-label="Mã QR thanh toán">
      <rect x="-1.5" y="-1.5" width="${size + 3}" height="${size + 3}" rx="1.6" fill="#FAF6EE" />
      ${rects.join('')}
    </svg>
  `;
}

/**
 * Controls the upward-expanding chat input, local reference attachments,
 * Vietnamese voice input, homepage category quick suggestions,
 * and rich interactive workspace AI chat (quick pills, comparison tables, next-stage CTAs).
 */
export function initChatController(els, showcaseController, onStartDesign) {
  let recognition = null;
  let isListening = false;
  let isUserNearBottom = true;
  let lastRenderedMessageCount = 0;
  let lastHighlightNonce = 0;
  let highlightTimer = null;

  const autoResizeTextarea = () => {
    const el = els.chatTextarea;
    el.style.height = 'auto';
    const maxH = architectStore.getState().viewMode === 'workspace' ? 140 : 190;
    const nextHeight = Math.min(el.scrollHeight, maxH);
    el.style.height = `${nextHeight}px`;
    els.chatCapsule.classList.toggle('is-multiline', nextHeight > 44);
  };

  /**
   * Keeps #chat-zone docked inside #workspace-left-shell (#ws-chat-dock) as a real flex child
   * on Desktop Workspace (preventing ANY overlap with messages), and moves it to .spatial-stage
   * on Mobile Workspace (order: 2 between House and History), Homepage, or Floating Design Mode.
   */
  const syncChatZoneMount = () => {
    if (!els.chatZone || !els.spatialStage || !els.workspaceChatDock) return;
    const st = architectStore.getState();
    const isDesktop = window.innerWidth >= 1024;
    const isFloatingDesignBar =
      st.viewMode === 'workspace' &&
      st.activeTopNav === 'chat' &&
      Boolean(st.designMode) &&
      !st.chatDrawerOpen;
    const shouldDockInLeftShell =
      st.viewMode === 'workspace' && isDesktop && !isFloatingDesignBar;

    if (shouldDockInLeftShell) {
      if (els.chatZone.parentElement !== els.workspaceChatDock) {
        els.workspaceChatDock.appendChild(els.chatZone);
      }
    } else if (els.chatZone.parentElement !== els.spatialStage) {
      if (els.suggestionsZone && els.suggestionsZone.parentElement === els.spatialStage) {
        els.spatialStage.insertBefore(els.chatZone, els.suggestionsZone);
      } else {
        els.spatialStage.appendChild(els.chatZone);
      }
    }
  };

  const scrollHistoryToBottom = (smooth = false) => {
    const box = els.workspaceChatHistory;
    if (!box) return;
    if (smooth) {
      box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' });
    } else {
      box.scrollTop = box.scrollHeight;
    }
  };

  const triggerMessageHighlight = (messageId) => {
    if (!messageId || !els.workspaceChatHistory) return;
    const targetEl = els.workspaceChatHistory.querySelector(`[data-msg-id="${CSS.escape(messageId)}"]`);
    if (!targetEl) return;

    targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    targetEl.classList.remove('is-champagne-highlight');
    // Force reflow so repeat focus re-triggers the crisp 0.8s border highlight cleanly
    void targetEl.offsetWidth;
    targetEl.classList.add('is-champagne-highlight');

    if (highlightTimer) window.clearTimeout(highlightTimer);
    highlightTimer = window.setTimeout(() => {
      targetEl.classList.remove('is-champagne-highlight');
    }, 820);
  };

  const setNotice = (message = '') => {
    els.chatNotice.textContent = message;
  };

  const renderContextBar = () => {
    const { selectedTemplateId, preferences, attachments, studio } = architectStore.getState();
    const selectedTemplate = HOUSE_TEMPLATES.find((t) => t.id === selectedTemplateId);

    const parts = [];

    if (studio?.penAnnotation) {
      const partMeta = STUDIO_PARTS.find((p) => p.id === studio.selectedPart) || STUDIO_PARTS[0];
      parts.push(`
        <span class="context-tag context-tag-pen">
          <span>Vùng bút vẽ · ${escapeHtml(partMeta.label)} (${escapeHtml(studio.penAnnotation)})</span>
          <button type="button" class="context-tag-remove" data-clear-pen-annotation aria-label="Xóa vùng khoanh vẽ">
            ${ICONS.close}
          </button>
        </span>
      `);
    }

    if (selectedTemplate) {
      parts.push(`
        <span class="context-tag">
          <span>Mẫu: ${escapeHtml(selectedTemplate.name)}</span>
          <button type="button" class="context-tag-remove" data-clear-template aria-label="Bỏ chọn mẫu nhà">
            ${ICONS.close}
          </button>
        </span>
      `);
    }

    if (preferences.include2DBlueprint) {
      parts.push(`
        <span class="context-tag">
          <span>Kèm bản vẽ 2D</span>
          <button type="button" class="context-tag-remove" data-remove-pref="include2DBlueprint" aria-label="Bỏ bản vẽ 2D">
            ${ICONS.close}
          </button>
        </span>
      `);
    }

    if (preferences.include3DModel) {
      parts.push(`
        <span class="context-tag">
          <span>Kèm mô hình 3D</span>
          <button type="button" class="context-tag-remove" data-remove-pref="include3DModel" aria-label="Bỏ mô hình 3D">
            ${ICONS.close}
          </button>
        </span>
      `);
    }

    attachments.forEach((file) => {
      const thumb =
        file.kind === 'image' && file.previewUrl
          ? `<img src="${file.previewUrl}" alt="${escapeHtml(file.name)}" class="attachment-thumb" />`
          : `<span style="display:inline-flex;width:24px;height:24px;align-items:center;justify-content:center;color:#F4D9AE">${ICONS.uploadVideo}</span>`;
      parts.push(`
        <span class="attachment-chip">
          ${thumb}
          <span class="attachment-name">${escapeHtml(file.name)}</span>
          <button type="button" class="context-tag-remove" data-remove-file="${file.id}" aria-label="Xóa tệp ${escapeHtml(file.name)}">
            ${ICONS.close}
          </button>
        </span>
      `);
    });

    els.chatContextBar.innerHTML = parts.join('');
    els.chatCapsule.classList.toggle('has-context', parts.length > 0);
  };

  const renderChatHistory = () => {
    const stateSnap = architectStore.getState();
    const { messages } = stateSnap;
    if (!els.workspaceChatHistory) return;

    const prevScrollTop = els.workspaceChatHistory.scrollTop;
    const prevCount = lastRenderedMessageCount;
    const hasNewMessages = messages.length > prevCount;
    const lastMsg = messages[messages.length - 1];

    // Snapshot focused inline form input state (OTP / auth / custom top-up) before re-rendering
    let savedInlineFocus = null;
    const activeEl = document.activeElement;
    if (
      activeEl &&
      els.workspaceChatHistory.contains(activeEl) &&
      (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA')
    ) {
      const msgEl = activeEl.closest('[data-msg-id]');
      const formEl = activeEl.closest('form');
      const keyAttr = activeEl.hasAttribute('data-otp-digit')
        ? `[data-otp-digit="${activeEl.getAttribute('data-otp-digit')}"]`
        : activeEl.getAttribute('name')
        ? `${activeEl.tagName.toLowerCase()}[name="${activeEl.getAttribute('name')}"]`
        : null;
      if (msgEl?.dataset?.msgId && keyAttr) {
        const draftValues = [];
        if (formEl) {
          formEl.querySelectorAll('input, textarea').forEach((inp) => {
            const k = inp.hasAttribute('data-otp-digit')
              ? `[data-otp-digit="${inp.getAttribute('data-otp-digit')}"]`
              : inp.getAttribute('name')
              ? `${inp.tagName.toLowerCase()}[name="${inp.getAttribute('name')}"]`
              : null;
            if (k && inp.value) draftValues.push([k, inp.value]);
          });
        }
        savedInlineFocus = {
          msgId: msgEl.dataset.msgId,
          selector: keyAttr,
          selectionStart: activeEl.selectionStart,
          selectionEnd: activeEl.selectionEnd,
          draftValues,
        };
      }
    }

    els.workspaceChatHistory.innerHTML = messages
      .map((msg) => {
        const isUser = msg.role === 'user';
        const isResolved = Boolean(msg.resolved);
        const attachmentsHtml =
          msg.attachments && msg.attachments.length > 0
            ? `<div class="chat-msg-attachments">
                ${msg.attachments
                  .map((file) => {
                    if (file.kind === 'image' && (file.previewUrl || file.fullUrl || file.url)) {
                      const imgSrc = file.previewUrl || file.fullUrl || file.url;
                      const href = file.fullUrl || file.url || imgSrc;
                      const label = file.roleLabel || file.name || 'Ảnh mẫu';
                      return `<a class="chat-ref-thumb-card" href="${escapeHtml(href)}" target="_blank" rel="noopener" title="${escapeHtml(label)}">
                        <img src="${escapeHtml(imgSrc)}" alt="${escapeHtml(label)}" class="chat-msg-thumb" loading="lazy" />
                        <span class="chat-ref-thumb-caption">${escapeHtml(label)}</span>
                      </a>`;
                    }
                    return `<span class="context-tag" style="font-size:11px">${escapeHtml(file.name)}</span>`;
                  })
                  .join('')}
              </div>`
            : '';

        const mediaCardsHtml =
          Array.isArray(msg.mediaCards) && msg.mediaCards.length > 0
            ? `<div class="chat-media-cards-grid">
                ${msg.mediaCards
                  .filter((mc) => mc && (mc.thumbUrl || mc.url))
                  .map((mc) => {
                    const href = mc.url || mc.thumbUrl;
                    const src = mc.thumbUrl || mc.url;
                    const isPlan =
                      mc.kind === 'plan2d' ||
                      /mặt bằng 2d|floorplan|concept_2d/i.test(String(mc.title || '')) ||
                      String(src).startsWith('data:image/png');
                    return `<a class="chat-media-card ${isPlan ? 'is-plan' : ''}" href="${escapeHtml(href)}" target="_blank" rel="noopener">
                      <img src="${escapeHtml(src)}" alt="${escapeHtml(mc.title || 'Kết quả Sovereign Studio')}" loading="lazy" />
                      <div class="chat-media-card-meta">
                        <strong>${escapeHtml(mc.title || 'Xem ảnh đầy đủ')}</strong>
                        ${mc.subtitle ? `<span>${escapeHtml(mc.subtitle)}</span>` : ''}
                      </div>
                    </a>`;
                  })
                  .join('')}
              </div>`
            : '';

        const quickPillsHtml =
          msg.quickPills && msg.quickPills.length > 0
            ? `<div class="chat-quick-pills ${isResolved ? 'is-resolved' : ''}">
                ${msg.quickPills
                  .map((p) => {
                    const isPicked = isResolved && msg.selectedOptionId === p.value;
                    const disAttr = isResolved ? 'disabled' : '';
                    const cls = `chat-inline-pill ${isPicked ? 'is-selected' : ''} ${isResolved ? 'is-locked' : ''}`;
                    if (p.type === 's1-reply') {
                      return `<button type="button" class="${cls}" data-s1-reply="${escapeHtml(p.value)}" data-source-msg="${msg.id}" ${disAttr}>${escapeHtml(p.label)}</button>`;
                    }
                    if (p.type === 'req-size') {
                      return `<button type="button" class="${cls}" data-s1-size="${p.value}" data-source-msg="${msg.id}" ${disAttr}>${escapeHtml(p.label)}</button>`;
                    }
                    if (p.type === 'req-floors') {
                      return `<button type="button" class="${cls}" data-s1-floors="${p.value}" data-source-msg="${msg.id}" ${disAttr}>${escapeHtml(p.label)}</button>`;
                    }
                    if (p.type === 'req-style') {
                      return `<button type="button" class="${cls}" data-s1-style="${p.value}" data-source-msg="${msg.id}" ${disAttr}>${escapeHtml(p.label)}</button>`;
                    }
                    return '';
                  })
                  .join('')}
              </div>`
            : '';

        const comparisonTableHtml =
          msg.comparisonTable && msg.comparisonTable.length > 0
            ? `<div class="chat-comp-table-wrap">
                <table class="chat-comp-table">
                  <thead>
                    <tr>
                      <th>Loại móng</th>
                      <th>Ưu điểm</th>
                      <th>Hạn chế</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${msg.comparisonTable
                      .map(
                        (row) => `
                        <tr>
                          <td><strong>${escapeHtml(row.name)}</strong></td>
                          <td>${escapeHtml(row.pros)}</td>
                          <td>${escapeHtml(row.cons)}</td>
                        </tr>
                      `
                      )
                      .join('')}
                  </tbody>
                </table>
              </div>`
            : '';

        const activeChoice = msg.selectedOptionId || stateSnap.stage1Flow?.choiceMode;
        const activePreviewTpl = stateSnap.stage1Flow?.previewTemplateId;

        const choiceButtonsHtml =
          msg.choiceButtons && msg.choiceButtons.length > 0
            ? `<div class="chat-choice-grid ${isResolved ? 'is-resolved' : ''}">
                ${msg.choiceButtons
                  .map(
                    (c) => `
                  <button
                    type="button"
                    class="chat-choice-btn ${activeChoice === c.id ? 'is-selected' : ''} ${isResolved ? 'is-locked' : ''}"
                    data-s1-choice="${c.id}"
                    data-source-msg="${msg.id}"
                    ${isResolved ? 'disabled' : ''}
                  >
                    <strong>${escapeHtml(c.label)}</strong>
                    <span>${escapeHtml(c.sub || '')}</span>
                  </button>
                `
                  )
                  .join('')}
              </div>`
            : '';

        const templatePickerHtml =
          msg.templatePicker && Array.isArray(msg.templatePicker.items)
            ? `<div class="chat-tpl-picker">
                <div class="chat-tpl-grid">
                  ${msg.templatePicker.items
                    .map(
                      (tpl) => `
                    <button
                      type="button"
                      class="chat-tpl-thumb ${activePreviewTpl === tpl.id ? 'is-active' : ''}"
                      data-s1-preview-tpl="${tpl.id}"
                      title="Xem trước mẫu ${escapeHtml(tpl.name)}"
                    >
                      <div class="chat-tpl-img-wrap">
                        <img src="${tpl.image}" alt="${escapeHtml(tpl.name)}" loading="lazy" />
                      </div>
                      <span class="chat-tpl-name">${escapeHtml(tpl.name)}</span>
                    </button>
                  `
                    )
                    .join('')}
                </div>
                <button
                  type="button"
                  class="chat-stage-cta"
                  data-s1-proceed-stage2="${activePreviewTpl || msg.templatePicker.items[0]?.id || ''}"
                >
                  Chọn mẫu này & sang Giai đoạn 2 →
                </button>
              </div>`
            : '';

        const authCard = msg.inlineAuthCard;
        let inlineAuthHtml = '';
        if (authCard) {
          if (authCard.step === 'completed') {
            inlineAuthHtml = `<div class="chat-inline-login is-done">
              <span class="chat-inline-login-ok">${ICONS.check} Đã xác thực: <strong>${escapeHtml(authCard.email || '')}</strong></span>
            </div>`;
          } else if (authCard.step === 'otp') {
            inlineAuthHtml = `<form class="chat-inline-login chat-inline-otp" data-inline-otp-form data-msg-id="${msg.id}" data-challenge-id="${escapeHtml(authCard.challengeId || '')}">
              <div class="chat-otp-head">
                <span class="chat-inline-login-lbl">Mã xác thực OTP (6 chữ số)</span>
                ${authCard.demoMode ? '<span class="chat-qr-mode is-demo">Chế độ thử nghiệm</span>' : ''}
              </div>
              <p class="chat-inline-login-hint">
                Gửi tới: <strong>${escapeHtml(authCard.maskedTarget || authCard.email || '')}</strong>
              </p>
              ${
                authCard.demoMode && authCard.demoOtpCode
                  ? `<div class="chat-otp-demo-banner">
                      Chưa kết nối cổng gửi OTP thật — chế độ thử nghiệm. Mã OTP test: <strong>${escapeHtml(authCard.demoOtpCode)}</strong>
                    </div>`
                  : ''
              }
              <div class="chat-otp-boxes" role="group" aria-label="Nhập 6 chữ số mã OTP">
                ${[0, 1, 2, 3, 4, 5]
                  .map(
                    (idx) => `<input
                      type="text"
                      inputmode="numeric"
                      pattern="[0-9]*"
                      maxlength="1"
                      autocomplete="${idx === 0 ? 'one-time-code' : 'off'}"
                      class="chat-otp-digit"
                      data-otp-digit="${idx}"
                      aria-label="Chữ số OTP thứ ${idx + 1}"
                    />`
                  )
                  .join('')}
              </div>
              <div class="chat-otp-actions">
                <button type="submit" class="chat-inline-login-submit">Xác nhận OTP →</button>
                <button type="button" class="chat-otp-link" data-otp-resend="${msg.id}">Gửi lại mã</button>
                <button type="button" class="chat-otp-link" data-otp-edit-info="${msg.id}">Đổi thông tin</button>
              </div>
              <p class="chat-inline-login-err" data-inline-auth-error>${escapeHtml(authCard.error || '')}</p>
            </form>`;
          } else if (authCard.mode === 'login') {
            inlineAuthHtml = `<form class="chat-inline-login" data-inline-auth-form data-auth-mode="login" data-msg-id="${msg.id}">
              <label class="chat-inline-login-lbl" for="inline-auth-id-${msg.id}">Email hoặc số điện thoại</label>
              <div class="chat-inline-login-row">
                <input
                  id="inline-auth-id-${msg.id}"
                  type="text"
                  class="chat-inline-login-input"
                  name="identifier"
                  value="${escapeHtml(authCard.identifier || authCard.email || '')}"
                  placeholder="email@cuaban.vn hoặc 09xx..."
                  autocomplete="username"
                  required
                />
                <button type="submit" class="chat-inline-login-submit">Tiếp tục →</button>
              </div>
              <div class="chat-auth-switch-row">
                <button type="button" class="chat-otp-link" data-auth-switch-mode="register" data-msg-id="${msg.id}">
                  Chưa có tài khoản? Tạo mới & nhận 500.000đ
                </button>
              </div>
              <p class="chat-inline-login-err" data-inline-auth-error>${escapeHtml(authCard.error || '')}</p>
            </form>`;
          } else {
            inlineAuthHtml = `<form class="chat-inline-login" data-inline-auth-form data-auth-mode="register" data-msg-id="${msg.id}">
              <div class="chat-auth-field">
                <label class="chat-inline-login-lbl" for="inline-reg-email-${msg.id}">Email</label>
                <input
                  id="inline-reg-email-${msg.id}"
                  type="email"
                  class="chat-inline-login-input"
                  name="email"
                  value="${escapeHtml(authCard.email || '')}"
                  placeholder="email@cuaban.vn"
                  autocomplete="email"
                  required
                />
              </div>
              <div class="chat-auth-field">
                <label class="chat-inline-login-lbl" for="inline-reg-phone-${msg.id}">Số điện thoại</label>
                <input
                  id="inline-reg-phone-${msg.id}"
                  type="tel"
                  class="chat-inline-login-input"
                  name="phone"
                  value="${escapeHtml(authCard.phone || '')}"
                  placeholder="09xx xxx xxx"
                  autocomplete="tel"
                  required
                />
              </div>
              <div class="chat-otp-actions">
                <button type="submit" class="chat-inline-login-submit">Tiếp tục →</button>
                <button type="button" class="chat-otp-link" data-auth-switch-mode="login" data-msg-id="${msg.id}">
                  Đã có tài khoản
                </button>
              </div>
              <p class="chat-inline-login-hint">Tặng 500.000đ (1.000 credit) miễn phí một lần duy nhất cho tài khoản mới.</p>
              <p class="chat-inline-login-err" data-inline-auth-error>${escapeHtml(authCard.error || '')}</p>
            </form>`;
          }
        }

        const heavyTaskHtml = msg.heavyTaskCard
          ? `<div class="chat-heavy-card">
              <div class="chat-heavy-head">
                <span class="chat-heavy-kicker">${escapeHtml(msg.heavyTaskCard.tierLabel || 'Tác vụ chuyên sâu – Heavy Task')}</span>
              </div>
              <div class="chat-heavy-grid">
                <div class="chat-heavy-row">
                  <span>Credit dự kiến</span>
                  <strong>${Number(msg.heavyTaskCard.estimatedCredits || 0).toLocaleString('vi-VN')} credit</strong>
                </div>
                <div class="chat-heavy-row">
                  <span>Thời gian dự kiến</span>
                  <strong>${escapeHtml(msg.heavyTaskCard.estimatedDuration || '45–60 giây')}</strong>
                </div>
                <div class="chat-heavy-row">
                  <span>Số dư hiện tại</span>
                  <strong>${Number(stateSnap.credits ?? msg.heavyTaskCard.currentBalance ?? 0).toLocaleString('vi-VN')} credit</strong>
                </div>
              </div>
              <button
                type="button"
                class="chat-stage-cta is-highlight ${isResolved ? 'is-locked' : ''}"
                data-confirm-heavy-task="${escapeHtml(msg.heavyTaskCard.taskId || '')}"
                data-source-msg="${msg.id}"
                ${isResolved ? 'disabled' : ''}
              >
                ${escapeHtml(msg.heavyTaskCard.buttonLabel || 'Xác nhận & thực hiện →')}
              </button>
            </div>`
          : '';

        const fullPackageHtml = msg.fullPackageCard
          ? `<div class="chat-fullpkg-card">
              <div class="chat-fullpkg-head">
                <span class="chat-fullpkg-kicker">${ICONS.coins} ${escapeHtml(msg.fullPackageCard.title)}</span>
                <strong class="chat-fullpkg-price">${escapeHtml(msg.fullPackageCard.priceText)}</strong>
              </div>
              <div class="chat-fullpkg-sub">Bao gồm toàn bộ 6 giai đoạn tiêu chuẩn:</div>
              <ul class="chat-fullpkg-list">
                ${(msg.fullPackageCard.items || [])
                  .map((item) => `<li>${ICONS.check}<span>${escapeHtml(item)}</span></li>`)
                  .join('')}
              </ul>
              ${
                msg.fullPackageCard.disclaimer
                  ? `<p class="chat-fullpkg-note">${escapeHtml(msg.fullPackageCard.disclaimer)}</p>`
                  : ''
              }
              ${
                architectStore.hasCurrentProjectFullPackage()
                  ? `<div class="chat-fullpkg-active">${ICONS.check} Đã bao gồm trong gói thiết kế</div>`
                  : `<button
                      type="button"
                      class="chat-stage-cta is-highlight ${isResolved ? 'is-locked' : ''}"
                      data-chat-action="billing-create-full-package-order"
                      data-source-msg="${msg.id}"
                      ${isResolved ? 'disabled' : ''}
                    >
                      ${escapeHtml(msg.fullPackageCard.buttonLabel || 'Kích hoạt gói thiết kế →')}
                    </button>`
              }
            </div>`
          : '';

        const topupPacksHtml =
          msg.topupPacksCard && Array.isArray(msg.topupPacksCard.packs)
            ? `<div class="chat-topup-wrap ${isResolved ? 'is-resolved' : ''}">
                <div class="chat-topup-grid">
                  ${msg.topupPacksCard.packs
                    .map(
                      (pack) => `
                    <button
                      type="button"
                      class="chat-topup-pack ${msg.selectedOptionId === pack.id ? 'is-selected' : ''} ${isResolved ? 'is-locked' : ''}"
                      data-topup-pack="${escapeHtml(pack.id)}"
                      data-source-msg="${msg.id}"
                      ${isResolved ? 'disabled' : ''}
                    >
                      <span>${pack.amountVnd.toLocaleString('vi-VN')}đ</span>
                      <strong>${pack.credits.toLocaleString('vi-VN')} credit →</strong>
                    </button>
                  `
                    )
                    .join('')}
                </div>
                ${
                  msg.topupPacksCard.allowCustomAmount && !isResolved
                    ? `<form class="chat-custom-topup" data-custom-topup-form data-source-msg="${msg.id}">
                        <input
                          type="number"
                          class="chat-inline-login-input"
                          name="customAmountVnd"
                          min="${msg.topupPacksCard.minVnd || 50000}"
                          max="${msg.topupPacksCard.maxVnd || 50000000}"
                          step="10000"
                          placeholder="Số tiền khác (từ 50.000đ)..."
                          aria-label="Nhập số tiền muốn nạp (VNĐ)"
                        />
                        <button type="submit" class="chat-inline-login-submit">Tạo QR →</button>
                      </form>
                      <p class="chat-inline-login-err" data-custom-topup-error></p>`
                    : ''
                }
              </div>`
            : '';

        let qrPaymentHtml = '';
        if (msg.qrPaymentCard?.orderId) {
          const order = stateSnap.activePaymentOrders?.[msg.qrPaymentCard.orderId];
          if (order) {
            const isPaid = order.status === 'paid';
            const statusText = isPaid
              ? order.confirmedVia === 'demo'
                ? 'Đã xác nhận thanh toán (Chế độ thử nghiệm)'
                : 'Thanh toán thành công'
              : 'Đang chờ xác nhận thanh toán...';

            qrPaymentHtml = `
              <div class="chat-qr-card ${isPaid ? 'is-paid' : ''}">
                <div class="chat-qr-head">
                  <strong>${escapeHtml(order.label)}</strong>
                  <span class="chat-qr-mode ${order.demoMode ? 'is-demo' : 'is-live'}">
                    ${order.demoMode ? 'Chế độ thử nghiệm' : 'Cổng thanh toán thật'}
                  </span>
                </div>
                <div class="chat-qr-body">
                  <div class="chat-qr-code-box">
                    ${
                      order.qrImageUrl && !order.demoMode
                        ? `<img src="${escapeHtml(order.qrImageUrl)}" alt="Mã VietQR thanh toán" style="width:140px;height:140px;object-fit:contain;border-radius:8px;background:#fff;padding:4px;" />`
                        : renderDeterministicQrSvg(order.qrPayload)
                    }
                  </div>
                  <div class="chat-qr-meta">
                    <div class="chat-qr-row">
                      <span>Số tiền</span>
                      <strong>${order.amountVnd.toLocaleString('vi-VN')}đ</strong>
                    </div>
                    <div class="chat-qr-row">
                      <span>${order.kind === 'full_package' ? 'Dịch vụ' : 'Credit nhận được'}</span>
                      <strong>${
                        order.kind === 'full_package'
                          ? 'Gói thiết kế hoàn chỉnh (GĐ 05–10)'
                          : `${order.creditsGranted.toLocaleString('vi-VN')} credit`
                      }</strong>
                    </div>
                    <div class="chat-qr-row">
                      <span>Nội dung chuyển khoản</span>
                      <div class="chat-qr-memo-wrap">
                        <code>${escapeHtml(order.transferMemo)}</code>
                        <button type="button" class="chat-qr-copy" data-qr-copy-memo="${escapeHtml(order.transferMemo)}" title="Sao chép nội dung chuyển khoản">Chép</button>
                      </div>
                    </div>
                    <div class="chat-qr-status ${isPaid ? 'is-paid' : 'is-pending'}">
                      <span class="chat-qr-dot" aria-hidden="true"></span>
                      <span>${escapeHtml(statusText)}</span>
                    </div>
                  </div>
                </div>
                ${
                  order.demoMode && !isPaid
                    ? `<p class="chat-qr-demo-note">
                        Chế độ thử nghiệm: chưa kết nối cổng ngân hàng thật, không trừ tiền thật và không tự xác nhận giả lập.
                      </p>`
                    : ''
                }
                ${
                  !isPaid
                    ? `<div class="chat-qr-actions">
                        <button type="button" class="chat-qr-btn-ghost" data-qr-check-status="${escapeHtml(order.orderId)}">
                          Kiểm tra trạng thái
                        </button>
                        ${
                          order.demoMode
                            ? `<button type="button" class="chat-qr-btn-demo" data-qr-demo-confirm="${escapeHtml(order.orderId)}">
                                [Thử nghiệm] Xác nhận đã thanh toán
                              </button>`
                            : ''
                        }
                      </div>`
                    : ''
                }
              </div>
            `;
          }
        }

        const actionButtonsHtml =
          Array.isArray(msg.actionButtons) && msg.actionButtons.length > 0
            ? `<div class="chat-action-btn-row">
                ${msg.actionButtons
                  .map(
                    (btn) => `<button
                      type="button"
                      class="${btn.highlight ? 'chat-stage-cta is-highlight' : 'chat-inline-pill chat-secondary-cta'} ${
                        msg.selectedOptionId === btn.id ? 'is-selected' : ''
                      } ${isResolved ? 'is-locked' : ''}"
                      data-chat-action="${escapeHtml(btn.actionType)}"
                      data-option-id="${escapeHtml(btn.id || '')}"
                      data-value="${escapeHtml(btn.value || '')}"
                      data-source-msg="${msg.id}"
                      ${isResolved ? 'disabled' : ''}
                    >
                      ${escapeHtml(btn.label)}
                    </button>`
                  )
                  .join('')}
              </div>`
            : '';

        const actionCtaHtml = msg.actionCta
          ? `<button
              type="button"
              class="chat-stage-cta ${
                msg.actionCta.highlight ||
                msg.actionCta.actionType === 's2-start-3d' ||
                msg.actionCta.actionType === 's2-confirm-3d-cost' ||
                msg.actionCta.actionType === 'create-missing-2d' ||
                msg.actionCta.actionType === 'inline-login-open' ||
                msg.actionCta.actionType === 'billing-open-topup' ||
                msg.actionCta.actionType === 'open-signup-continue'
                  ? 'is-highlight'
                  : ''
              } ${isResolved ? 'is-locked' : ''}"
              data-chat-action="${msg.actionCta.actionType}"
              data-source-msg="${msg.id}"
              ${isResolved ? 'disabled' : ''}
            >
              ${escapeHtml(sanitizeVisibleBrandText(msg.actionCta.label))}
            </button>`
          : '';

        const ctaHtml = msg.cta
          ? `<button
              type="button"
              class="chat-stage-cta ${isResolved ? 'is-locked' : ''}"
              data-go-stage="${msg.cta.targetStage}"
              data-source-msg="${msg.id}"
              ${isResolved ? 'disabled' : ''}
            >
              ${escapeHtml(sanitizeVisibleBrandText(msg.cta.label))}
            </button>`
          : '';

        const metaLineHtml = msg.metaLine
          ? `<div class="chat-receipt-line">${escapeHtml(sanitizeVisibleBrandText(msg.metaLine))}</div>`
          : '';

        const badgeHtml =
          !isUser && msg.badge
            ? `<div class="chat-msg-badge">${escapeHtml(sanitizeVisibleBrandText(msg.badge))}</div>`
            : '';
        const formattedBodyHtml = escapeHtml(sanitizeVisibleBrandText(msg.text))
          .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
          .replaceAll('\n', '<br />');

        return `
          <article class="chat-msg ${isUser ? 'chat-msg-user' : 'chat-msg-assistant'} ${isResolved ? 'is-resolved' : ''}" data-msg-id="${msg.id}">
            ${badgeHtml}
            <div class="chat-msg-body">${formattedBodyHtml}</div>
            ${attachmentsHtml}
            ${comparisonTableHtml}
            ${mediaCardsHtml}
            ${quickPillsHtml}
            ${choiceButtonsHtml}
            ${templatePickerHtml}
            ${inlineAuthHtml}
            ${heavyTaskHtml}
            ${fullPackageHtml}
            ${topupPacksHtml}
            ${qrPaymentHtml}
            ${actionButtonsHtml}
            ${actionCtaHtml}
            ${ctaHtml}
            ${metaLineHtml}
          </article>
        `;
      })
      .join('');

    lastRenderedMessageCount = messages.length;

    if (savedInlineFocus) {
      const msgNode = els.workspaceChatHistory.querySelector(`[data-msg-id="${savedInlineFocus.msgId}"]`);
      if (msgNode) {
        for (const [sel, val] of savedInlineFocus.draftValues || []) {
          const el = msgNode.querySelector(sel);
          if (el && el.value !== val) el.value = val;
        }
        const focusEl = msgNode.querySelector(savedInlineFocus.selector);
        if (focusEl && typeof focusEl.focus === 'function') {
          focusEl.focus({ preventScroll: true });
          if (
            typeof savedInlineFocus.selectionStart === 'number' &&
            typeof focusEl.setSelectionRange === 'function'
          ) {
            try {
              focusEl.setSelectionRange(savedInlineFocus.selectionStart, savedInlineFocus.selectionEnd ?? savedInlineFocus.selectionStart);
            } catch {
              // ignore non-selectable input types
            }
          }
        }
      }
    }

    // Respect user reading older messages: ONLY auto-scroll on new messages when pinned near bottom (or user just replied)
    if (hasNewMessages && (isUserNearBottom || lastMsg?.role === 'user')) {
      window.requestAnimationFrame(() => scrollHistoryToBottom(false));
    } else {
      els.workspaceChatHistory.scrollTop = prevScrollTop;
    }
  };

  const renderSuggestions = () => {
    const template = architectStore.getCurrentTemplate();
    const items = template.quickSuggestions.slice(0, 4);

    els.suggestionsZone.innerHTML = `
      <span class="suggestions-prefix">Gợi ý:</span>
      ${items
        .map(
          (item, index) => `
            <button type="button" class="suggestion-pill" data-suggestion-idx="${index}">
              ${ICONS.suggestion(item.icon)}
              <span>${escapeHtml(item.label)}</span>
            </button>
          `
        )
        .join('')}
    `;
  };

  let isSubmitting = false;
  let lastSubmitSig = '';
  let lastSubmitAt = 0;

  const inferReferenceRole = (fileName, idx) => {
    const fn = String(fileName || '').toLowerCase();
    if (/ngoai|facade|ext|front|mat_tien|mattien/.test(fn)) return 'exterior';
    if (/noi|int|living|kitchen|phong|bep/.test(fn)) return 'interior';
    if (/mat_bang|matbang|plan|cutaway|iso|3d_cut|mb/.test(fn)) return 'floorplan_cutaway';
    if (idx === 0) return 'exterior';
    if (idx === 1) return 'interior';
    if (idx === 2) return 'floorplan_cutaway';
    return 'reference';
  };

  const encodeImageFileToJpegDataUrl = async (file, maxDim = 1440, quality = 0.85) => {
    if (!file) return null;
    try {
      const bitmap = await createImageBitmap(file);
      const scale = Math.min(1, maxDim / Math.max(bitmap.width || 1, bitmap.height || 1));
      const w = Math.max(32, Math.round((bitmap.width || 1) * scale));
      const h = Math.max(32, Math.round((bitmap.height || 1) * scale));
      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.drawImage(bitmap, 0, 0, w, h);
        bitmap.close?.();
        return canvas.toDataURL('image/jpeg', quality);
      }
      bitmap.close?.();
    } catch {
      // fallback to FileReader
    }
    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(file);
    });
  };

  const handleFiles = (fileList) => {
    setNotice('');
    const { validFiles, rejectedNames } = uploadService.validateFiles(fileList);
    if (validFiles.length > 0) {
      // Independent Track 2: if user attaches a .dxf / .dwg 2D technical CAD drawing, import directly to 3D OpenBIM!
      const cad2dFile = validFiles.find((f) => {
        const ln = String(f.name || '').toLowerCase();
        return ln.endsWith('.dxf') || ln.endsWith('.dwg') || ln.endsWith('.pdf');
      });
      if (cad2dFile) {
        if (architectStore.getState().viewMode !== 'workspace') {
          showcaseController.enterWorkspaceWithFLIP();
        }
        aiStageRunner.import2DDrawingFile(cad2dFile, { buildFullDocs: false });
        return;
      }

      architectStore.addAttachments(validFiles);
      const addedItems = architectStore.getState().attachments.slice(-validFiles.length);
      const existingRefCount = architectStore.getUploadedReferenceImages().length;
      const imagePairs = validFiles
        .map((vf, idx) => {
          const att = addedItems[idx];
          const fileObj = att?.file || (vf instanceof File ? vf : null);
          const isImage = att?.kind === 'image' || String(vf?.type || '').startsWith('image/');
          return { vf, att, fileObj, isImage, idx: existingRefCount + idx };
        })
        .filter((pair) => pair.isImage && pair.fileObj);

      if (imagePairs.length > 0) {
        setNotice(
          imagePairs.length > 1
            ? `Đang mã hóa ${imagePairs.length} ảnh tham khảo & phân tích phong cách kiến trúc...`
            : 'Đang phân tích cục bộ phong cách & chi tiết kiến trúc từ ảnh...'
        );
        Promise.all(
          imagePairs.map(async ({ att, fileObj, idx }) => {
            const dataUrl = await encodeImageFileToJpegDataUrl(fileObj);
            if (!dataUrl) return null;
            return {
              id: att?.id || `${Date.now()}-${idx}`,
              name: fileObj.name,
              role: inferReferenceRole(fileObj.name, idx),
              mimeType: 'image/jpeg',
              size: fileObj.size,
              dataUrl,
            };
          })
        )
          .then((encoded) => {
            const clean = encoded.filter(Boolean);
            if (clean.length > 0) {
              architectStore.appendUploadedReferenceImages(clean);
            }
          })
          .catch(() => {});

        const primaryFile = imagePairs[0].fileObj;
        analyzeUploadedReferenceTemplate(primaryFile, architectStore.getState().requirements)
          .then((customTpl) => {
            if (!customTpl) return;
            architectStore.applyUploadedDesignTemplate(customTpl);
            const totalRefs = Math.max(imagePairs.length, architectStore.getUploadedReferenceImages().length);
            const styleLbl = customTpl.style || 'Hiện đại';
            const elsTxt = (customTpl.customFacadeSpec?.detectedElementsVi || []).slice(0, 3).join(', ');
            if (totalRefs >= 2) {
              setNotice(
                `Đã nhận ${totalRefs} ảnh tham khảo (Ngoại thất · Nội thất · Mặt bằng cắt 3D) · ${styleLbl} — sẵn sàng gửi đồng bộ lên AI Architect!`
              );
            } else {
              setNotice(
                elsTxt
                  ? `Đã nhận diện cục bộ: ${styleLbl} (${elsTxt})`
                  : `Đã phân tích cục bộ phong cách ${styleLbl} từ ảnh tham khảo.`
              );
            }
          })
          .catch(() => {});
      }
      els.chatTextarea?.focus();
    }
    if (rejectedNames.length > 0) {
      setNotice(`Tệp chưa được hỗ trợ hoặc quá 50MB: ${rejectedNames.slice(0, 2).join(', ')}`);
    }
  };

  const handleSubmit = (event) => {
    if (event && typeof event.preventDefault === 'function') {
      event.preventDefault();
    }
    if (isSubmitting) return;

    setNotice('');
    // Always sync live textarea text into store before submitting (prevents IME/autofill desync)
    const liveValue = els.chatTextarea?.value ?? '';
    if (liveValue !== architectStore.getState().prompt) {
      architectStore.setPrompt(liveValue);
    }

    const preState = architectStore.getState();
    const submitSig = `${preState.viewMode}|${preState.currentStage}|${liveValue.trim()}|${preState.selectedTemplateId || ''}|${preState.attachments.length}`;
    const now = Date.now();
    if (submitSig === lastSubmitSig && now - lastSubmitAt < 650) {
      return;
    }

    isSubmitting = true;
    try {
      if (preState.feasibilityGate?.consultationActive && !preState.feasibilityGate?.approved && liveValue.trim()) {
        const msgText = liveValue.trim();
        architectStore.addUserMessage(msgText);
        architectStore.appendConsultationUserTurn(msgText);
        architectStore.setPrompt('');
        els.chatTextarea.value = '';
        autoResizeTextarea();
        lastSubmitSig = submitSig;
        lastSubmitAt = now;
        aiStageRunner.runConsultation2DTurn(msgText);
        return;
      }

      if (preState.feasibilityGate?.awaitingRevisionText && liveValue.trim()) {
        const revText = liveValue.trim();
        architectStore.addUserMessage(revText);
        architectStore.applyFeasibilityRevisionNotes(revText);
        architectStore.setPrompt('');
        els.chatTextarea.value = '';
        autoResizeTextarea();
        lastSubmitSig = submitSig;
        lastSubmitAt = now;
        return;
      }

      const hadPen = Boolean(preState.studio?.penAnnotation);
      const activePart = preState.studio?.selectedPart || 'facade';

      const result = architectStore.submitPrompt((saved) => {
        aiService.createProjectDraftSession(saved);
        if (typeof onStartDesign === 'function') {
          onStartDesign(saved);
        }
      });

      if (!result) {
        setNotice('Hãy mô tả ngôi nhà mong muốn hoặc chọn một mẫu thiết kế trước khi gửi.');
        els.chatTextarea.focus();
        return;
      }

      lastSubmitSig = submitSig;
      lastSubmitAt = now;

      els.chatTextarea.value = '';
      autoResizeTextarea();

      const isLiveCfTextChat =
        !result.isFirstPrompt &&
        !result.triggerHeavyTaskPrompt &&
        preState.cadfabric?.active &&
        preState.cadfabric?.projectId &&
        preState.viewMode === 'workspace' &&
        preState.currentStage >= 2 &&
        liveValue.trim() &&
        !(result.attachments && result.attachments.length > 0);

      if (isLiveCfTextChat) {
        if (preState.studio?.pendingSovereign3dRefine && preState.currentStage === 2) {
          architectStore.updateStudio({ pendingSovereign3dRefine: false });
          cadfabricService
            .refineSovereign3D(preState.cadfabric.projectId, {
              rev: preState.cadfabric.rev || 'rev1',
              instruction: liveValue.trim(),
            })
            .then((res) => {
              if (!res?.jobId) throw new Error('Không khởi tạo được tiến trình sửa 3D.');
              window.dispatchEvent(
                new CustomEvent('cadfabric:attach-sovereign-job', {
                  detail: {
                    jobId: res.jobId,
                    projectId: preState.cadfabric.projectId,
                    rev: preState.cadfabric.rev || 'rev1',
                  },
                })
              );
            })
            .catch((err) => {
              architectStore.showToast(err?.message || 'Không thể chạy vòng sửa 3D theo góp ý.');
            });
          return;
        }
        const pendingMsg = architectStore.addAssistantMessage(
          'Đang phân tích yêu cầu và cập nhật mô hình BIM...',
          { badge: 'AI Architect', allowRepeat: true }
        );
        cadfabricService
          .chatEdit(preState.cadfabric.projectId, {
            rev: preState.cadfabric.rev || 'rev1',
            message: liveValue.trim(),
            stageId: preState.currentStage,
            targetGuid: preState.studio?.selectedIfcElement?.globalId || null,
            selectedPart: preState.studio?.selectedPart || null,
            penAnnotation: hadPen ? preState.studio?.penAnnotation : null,
            executionMode: 'auto',
          })
          .then((res) => {
            if (res?.requiresConfirm && res?.txUid) {
              const replyText = res?.replyVi || 'Đề xuất thay đổi trọng yếu (chưa ghi vào mô hình).';
              if (res?.previewBlueprint3d) {
                architectStore.setStudioPreviewOverlay({
                  txUid: res.txUid,
                  summaryText: (res.diffSummary || []).join(' · ') || 'Xem thử thay đổi 3D',
                  deltaCostVnd: Number(res.metrics?.deltaCostVnd || 0),
                  deltaCostPct: Number(res.metrics?.deltaCostPct || 0),
                  blueprint3d: res.previewBlueprint3d,
                  partMaterials: res.previewPartMaterials || null,
                });
              }
              const actionButtons = [
                {
                  id: res.txUid,
                  label: '✓ Giữ thay đổi (Áp dụng)',
                  actionType: 'cf-tx-apply',
                  highlight: true,
                },
                {
                  id: res.txUid,
                  label: '✕ Hủy xem thử',
                  actionType: 'cf-tx-cancel',
                },
              ];
              if (pendingMsg?.id) {
                architectStore.updateMessage(pendingMsg.id, {
                  text: replyText,
                  badge: 'AI Architect · Live 3D Preview',
                  actionButtons,
                });
              } else {
                architectStore.addAssistantMessage(replyText, {
                  badge: 'AI Architect · Live 3D Preview',
                  actionButtons,
                });
              }
              return;
            }

            const hasMutation =
              !res?.isQuestion &&
              ((res?.diffSummary?.length || 0) > 0 ||
                (res?.appliedOps?.length || 0) > 0 ||
                Boolean(res?.applied) ||
                Boolean(res?.createdRevision));
            if (hasMutation) {
              architectStore.setStudioPreviewOverlay(null);
              architectStore.setLastEditFeedback({
                txUid: res?.txUid || null,
                summaryText: (res?.diffSummary || []).slice(0, 2).join(' · ') || 'Đã cập nhật mô hình 3D',
                deltaCostVnd: Number(res?.metrics?.deltaCostVnd || 0),
                createdAt: Date.now(),
              });
            }
            const nextBundle =
              res?.bundle ||
              (res?.bundlePatch ? architectStore.mergeCadFabricDeltaPatch(res.bundlePatch) : null);
            if (nextBundle && hasMutation) {
              architectStore.syncCadFabricMutation(nextBundle);
            }
            if (hasMutation) {
              window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
            }
            if (res?.createdRevision) {
              window.dispatchEvent(new CustomEvent('cadfabric:revisions-changed'));
            }
            const replyText =
              res?.replyVi || 'Đã xử lý yêu cầu trên mô hình OpenBIM AI Architect.';
            const badgeText = res?.ok === false ? 'AI Architect · Khóa BIM' : 'AI Architect';
            const undoButtons =
              res?.ok !== false && hasMutation && res?.txUid
                ? [{ id: res.txUid, label: 'Hoàn tác (Undo)', actionType: 'cf-history-undo' }]
                : [];
            if (pendingMsg?.id) {
              architectStore.updateMessage(pendingMsg.id, {
                text: replyText,
                badge: badgeText,
                ...(undoButtons.length ? { actionButtons: undoButtons } : {}),
              });
            } else {
              architectStore.addAssistantMessage(replyText, {
                badge: badgeText,
                ...(undoButtons.length ? { actionButtons: undoButtons } : {}),
              });
            }
            if (res?.ok !== false && hasMutation) {
              window.dispatchEvent(new CustomEvent('studio:pulse-part-scan', { detail: { partId: activePart } }));
            }
          })
          .catch((err) => {
            const errMsg = err?.message || 'Không thể xử lý lệnh chat AI Architect';
            if (pendingMsg?.id) {
              architectStore.updateMessage(pendingMsg.id, {
                text: `Không thể xử lý yêu cầu: ${errMsg}`,
                badge: 'AI Architect',
              });
            }
            architectStore.showToast(errMsg);
          });
      }

      if (result.triggerHeavyTaskPrompt) {
        aiStageRunner.requestHeavyTaskInChat(result.triggerHeavyTaskPrompt);
      } else if (result.triggerConceptLlmConsult && !isLiveCfTextChat) {
        aiStageRunner.runConceptConsultTurn(result.customPrompt, { phase: 'auto' });
      } else if (result.triggerStage4ChatEdit) {
        window.dispatchEvent(
          new CustomEvent('stage4:chat-edit', {
            detail: { text: result.triggerStage4ChatEdit },
          })
        );
      } else if ((result.triggerCustomStage2 || result.triggerStage2Edit) && !isLiveCfTextChat) {
        aiStageRunner.runStage2CustomExterior({
          customPrompt: result.customPrompt,
          attachments: result.attachments,
        });
      } else if (hadPen) {
        window.dispatchEvent(new CustomEvent('studio:clear-pen'));
        window.dispatchEvent(new CustomEvent('studio:pulse-part-scan', { detail: { partId: activePart } }));
      } else if (!result.isFirstPrompt && preState.viewMode === 'workspace') {
        window.dispatchEvent(new CustomEvent('studio:pulse-part-scan', { detail: { partId: activePart } }));
      }

      if (result.isFirstPrompt) {
        showcaseController.enterWorkspaceWithFLIP();
      }

      window.requestAnimationFrame(() => {
        els.chatTextarea.focus();
      });
    } finally {
      window.setTimeout(() => {
        isSubmitting = false;
      }, 120);
    }
  };

  els.chatTextarea.addEventListener('input', (event) => {
    architectStore.setPrompt(event.target.value);
    autoResizeTextarea();
    if (els.chatNotice.textContent) setNotice('');
  });

  els.chatTextarea.addEventListener('focus', () => {
    els.chatCapsule.classList.add('is-focused');
    architectStore.setState({ isPausedByInput: true });
    if (window.innerWidth < 1024 && els.chatZone) {
      window.setTimeout(() => {
        els.chatZone.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }, 220);
    }
  });

  els.chatTextarea.addEventListener('blur', () => {
    els.chatCapsule.classList.remove('is-focused');
    architectStore.setState({ isPausedByInput: false });
  });

  let allowNewlineOnce = false;

  els.chatTextarea.addEventListener('keydown', (event) => {
    const isEnterKey =
      event.key === 'Enter' ||
      event.code === 'Enter' ||
      event.code === 'NumpadEnter' ||
      event.keyCode === 13;
    if (!isEnterKey) {
      allowNewlineOnce = false;
      return;
    }
    if (event.shiftKey) {
      allowNewlineOnce = true;
      return; // Shift + Enter inserts a newline
    }
    if (event.isComposing || event.keyCode === 229) return; // Wait for IME composition commit
    allowNewlineOnce = false;
    event.preventDefault();
    event.stopPropagation();
    handleSubmit(event);
  });

  // Fallback for mobile virtual keyboards (e.g. Android Gboard) that fire beforeinput instead of keydown Enter
  els.chatTextarea.addEventListener('beforeinput', (event) => {
    if (event.inputType !== 'insertLineBreak') return;
    if (allowNewlineOnce) {
      allowNewlineOnce = false;
      return;
    }
    event.preventDefault();
    handleSubmit(event);
  });

  els.chatTextarea.addEventListener('paste', (event) => {
    const pastedFiles = [];
    Array.from(event.clipboardData?.items || []).forEach((item) => {
      if (item.kind === 'file') {
        const file = item.getAsFile();
        if (file) pastedFiles.push(file);
      }
    });
    if (pastedFiles.length > 0) {
      event.preventDefault();
      handleFiles(pastedFiles);
    }
  });

  els.chatCapsule.addEventListener('dragover', (event) => {
    event.preventDefault();
    els.chatCapsule.classList.add('is-dragging');
  });

  els.chatCapsule.addEventListener('dragleave', (event) => {
    if (els.chatCapsule.contains(event.relatedTarget)) return;
    els.chatCapsule.classList.remove('is-dragging');
  });

  els.chatCapsule.addEventListener('drop', (event) => {
    event.preventDefault();
    els.chatCapsule.classList.remove('is-dragging');
    handleFiles(event.dataTransfer?.files);
  });

  els.btnUploadImage?.addEventListener('click', () => els.inputUploadImage?.click());
  els.btnUploadVideo?.addEventListener('click', () => els.inputUploadVideo?.click());
  els.btnUploadMaterial?.addEventListener('click', () => els.inputUploadMaterial?.click());
  els.btnUploadDoc?.addEventListener('click', () => els.inputUploadDoc?.click());

  els.inputUploadImage?.addEventListener('change', (event) => {
    handleFiles(event.target.files);
    event.target.value = '';
  });

  els.inputUploadVideo?.addEventListener('change', (event) => {
    handleFiles(event.target.files);
    event.target.value = '';
  });

  els.inputUpload2DDrawing?.addEventListener('change', (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (architectStore.getState().viewMode !== 'workspace') {
      showcaseController.enterWorkspaceWithFLIP();
    }
    aiStageRunner.import2DDrawingFile(file, { buildFullDocs: false });
  });

  els.inputUploadMaterial?.addEventListener('change', (event) => {
    const file = event.target.files?.[0];
    if (file) {
      const mat = registerCustomMaterialFromFile(file);
      if (mat) {
        const partId = architectStore.getState().studio?.selectedPart || 'facade';
        const partMeta = STUDIO_PARTS.find((p) => p.id === partId) || STUDIO_PARTS[0];
        architectStore.applyPartMaterial(
          partId,
          {
            materialId: mat.id,
            colorHex: '#FFFFFF',
            roughness: mat.roughness,
            metalness: mat.metalness,
            textureScale: mat.textureScale,
          },
          `Áp mẫu vật liệu ${mat.label}`
        );
        const cfSt = architectStore.getState().cadfabric;
        if (cfSt?.active && cfSt?.projectId) {
          cadfabricService
            .mutateSpec(cfSt.projectId, {
              rev: cfSt.rev || 'rev1',
              operations: [
                {
                  op: 'set_part_material',
                  part_id: partId,
                  materialId: mat.id,
                  hex: '#FFFFFF',
                },
              ],
              rebuildFastGlb: true,
            })
            .then((res) => {
              if (res?.bundle) architectStore.syncCadFabricMutation(res.bundle);
            })
            .catch(() => {});
        }
        architectStore.showToast(`Đã áp vật liệu "${mat.label}" lên ${partMeta.label}`);
        window.dispatchEvent(new CustomEvent('studio:pulse-part-scan', { detail: { partId } }));
      }
    }
    event.target.value = '';
  });

  els.inputUploadDoc?.addEventListener('change', async (event) => {
    const files = Array.from(event.target.files || []);
    if (files.length > 0) {
      const dxfFile = files.find((f) => /\.dxf$/i.test(f.name || ''));
      if (dxfFile) {
        await aiStageRunner.importUploaded2DDrawing(dxfFile);
      }
      const otherFiles = files.filter((f) => f !== dxfFile);
      if (otherFiles.length > 0) {
        const docItems = await Promise.all(
          otherFiles.map(async (file) => {
            const isImg = file.type.startsWith('image/');
            let dataUrl = null;
            if (isImg) {
              dataUrl = await new Promise((resolve) => {
                const reader = new FileReader();
                reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : null);
                reader.onerror = () => resolve(null);
                reader.readAsDataURL(file);
              });
            }
            return {
              id: `doc-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
              name: file.name,
              kind: isImg ? 'image' : 'doc',
              size: file.size,
              previewUrl: isImg ? dataUrl || URL.createObjectURL(file) : null,
              dataUrl,
            };
          })
        );
        const prev = architectStore.getState().attachments;
        architectStore.setState({ attachments: [...prev, ...docItems] });
        architectStore.showToast(`Đã đính kèm ${otherFiles.length} tài liệu tham khảo`);
        els.chatTextarea?.focus();
      }
    }
    event.target.value = '';
  });

  els.btnVoiceInput.addEventListener('click', () => {
    setNotice('');
    if (isListening && recognition) {
      recognition.stop();
      isListening = false;
      els.btnVoiceInput.classList.remove('is-listening');
      return;
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setNotice('Trình duyệt hiện chưa hỗ trợ nhập giọng nói.');
      return;
    }

    recognition = new SpeechRecognition();
    recognition.lang = 'vi-VN';
    recognition.continuous = false;
    recognition.interimResults = false;

    recognition.onresult = (event) => {
      const last = event.results[event.results.length - 1];
      const text = last?.[0]?.transcript?.trim();
      if (text) {
        architectStore.appendPromptFragment(text);
        els.chatTextarea.value = architectStore.getState().prompt;
        autoResizeTextarea();
        els.chatTextarea.focus();
      }
    };

    recognition.onerror = () => {
      isListening = false;
      els.btnVoiceInput.classList.remove('is-listening');
      setNotice('Không thể ghi nhận giọng nói. Vui lòng thử lại.');
    };

    recognition.onend = () => {
      isListening = false;
      els.btnVoiceInput.classList.remove('is-listening');
    };

    isListening = true;
    els.btnVoiceInput.classList.add('is-listening');
    try {
      recognition.start();
    } catch {
      isListening = false;
      els.btnVoiceInput.classList.remove('is-listening');
    }
  });

  els.btnSendPrompt.addEventListener('click', handleSubmit);

  els.chatContextBar.addEventListener('click', (event) => {
    if (event.target.closest('[data-clear-pen-annotation]')) {
      window.dispatchEvent(new CustomEvent('studio:clear-pen'));
      return;
    }
    const clearTpl = event.target.closest('[data-clear-template]');
    if (clearTpl) {
      showcaseController.clearSelection();
      return;
    }
    const prefBtn = event.target.closest('[data-remove-pref]');
    if (prefBtn) {
      architectStore.togglePreference(prefBtn.dataset.removePref);
      return;
    }
    const fileBtn = event.target.closest('[data-remove-file]');
    if (fileBtn) {
      architectStore.removeAttachment(fileBtn.dataset.removeFile);
    }
  });

  els.suggestionsZone.addEventListener('click', (event) => {
    const pill = event.target.closest('[data-suggestion-idx]');
    if (!pill) return;
    const idx = Number(pill.dataset.suggestionIdx);
    const activeTemplate = architectStore.getCurrentTemplate();
    const item = activeTemplate.quickSuggestions[idx];
    if (!item) return;

    if (item.categoryId) {
      showcaseController.selectCategory(item.categoryId);
    } else if (item.prompt) {
      architectStore.appendPromptFragment(item.prompt);
    }
    els.chatTextarea.value = architectStore.getState().prompt;
    autoResizeTextarea();
    els.chatTextarea.focus();
  });

  els.workspaceChatHistory?.addEventListener('scroll', () => {
    const box = els.workspaceChatHistory;
    if (!box) return;
    isUserNearBottom = box.scrollHeight - box.scrollTop - box.clientHeight <= 48;
  }, { passive: true });

  // Keep latest message visible above Chat Input whenever Chat Input grows (multiline/attachments)
  if (typeof ResizeObserver !== 'undefined' && els.chatZone) {
    const chatInputResizeObserver = new ResizeObserver(() => {
      if (isUserNearBottom && architectStore.getState().viewMode === 'workspace') {
        scrollHistoryToBottom(false);
      }
    });
    chatInputResizeObserver.observe(els.chatZone);
  }

  els.workspaceChatHistory?.addEventListener('click', (event) => {
    const replyPill = event.target.closest('[data-s1-reply]');
    if (!replyPill || replyPill.disabled) return;
    const text = replyPill.dataset.s1Reply;
    const sourceMsgId = replyPill.dataset.sourceMsg || null;
    if (!text) return;
    if (sourceMsgId) {
      architectStore.resolveMessages({ messageId: sourceMsgId, selectedOptionId: text });
    }
    architectStore.setPrompt(text);
    els.chatTextarea.value = text;
    handleSubmit();
  });

  // Inline 6-digit OTP box auto-advance, backspace, and paste support
  els.workspaceChatHistory?.addEventListener('input', (event) => {
    const digitInput = event.target.closest('[data-otp-digit]');
    if (!digitInput) return;
    const cleaned = digitInput.value.replace(/\D+/g, '').slice(0, 1);
    digitInput.value = cleaned;
    if (cleaned) {
      const form = digitInput.closest('[data-inline-otp-form]');
      const idx = Number(digitInput.dataset.otpDigit);
      const next = form?.querySelector(`[data-otp-digit="${idx + 1}"]`);
      if (next) next.focus();
    }
  });

  els.workspaceChatHistory?.addEventListener('keydown', (event) => {
    const digitInput = event.target.closest('[data-otp-digit]');
    if (!digitInput) return;
    if (event.key === 'Backspace' && !digitInput.value) {
      const form = digitInput.closest('[data-inline-otp-form]');
      const idx = Number(digitInput.dataset.otpDigit);
      const prev = form?.querySelector(`[data-otp-digit="${idx - 1}"]`);
      if (prev) {
        prev.focus();
        prev.select();
      }
    }
  });

  els.workspaceChatHistory?.addEventListener('paste', (event) => {
    const digitInput = event.target.closest('[data-otp-digit]');
    if (!digitInput) return;
    const pasted = (event.clipboardData?.getData('text') || '').replace(/\D+/g, '').slice(0, 6);
    if (!pasted) return;
    event.preventDefault();
    const form = digitInput.closest('[data-inline-otp-form]');
    const inputs = Array.from(form?.querySelectorAll('[data-otp-digit]') || []);
    inputs.forEach((inp, i) => {
      inp.value = pasted[i] || '';
    });
    const focusIdx = Math.min(pasted.length, inputs.length - 1);
    inputs[focusIdx]?.focus();
  });

  // Inline chat auth controls: switch register/login, resend OTP, edit credentials
  els.workspaceChatHistory?.addEventListener('click', async (event) => {
    const switchBtn = event.target.closest('[data-auth-switch-mode]');
    if (switchBtn) {
      const nextMode = switchBtn.dataset.authSwitchMode === 'login' ? 'login' : 'register';
      const msgId = switchBtn.dataset.msgId;
      architectStore.updateInlineAuthCard(
        msgId,
        { mode: nextMode, step: 'credentials', error: '' },
        nextMode === 'login'
          ? 'Nhập email hoặc số điện thoại để đăng nhập ngay trong khung chat:'
          : 'Nhập email và số điện thoại để tạo tài khoản nhận 1.000 credit miễn phí:'
      );
      return;
    }

    const editBtn = event.target.closest('[data-otp-edit-info]');
    if (editBtn) {
      const msgId = editBtn.dataset.otpEditInfo;
      const curMsg = architectStore.getState().messages.find((m) => m.id === msgId);
      const mode = curMsg?.inlineAuthCard?.mode || 'register';
      architectStore.updateInlineAuthCard(
        msgId,
        { step: 'credentials', challengeId: null, demoOtpCode: '', error: '' },
        mode === 'login'
          ? 'Nhập email hoặc số điện thoại để đăng nhập ngay trong khung chat:'
          : 'Nhập email và số điện thoại để tạo tài khoản nhận 1.000 credit miễn phí:'
      );
      return;
    }

    const resendBtn = event.target.closest('[data-otp-resend]');
    if (resendBtn) {
      const msgId = resendBtn.dataset.otpResend;
      const curMsg = architectStore.getState().messages.find((m) => m.id === msgId);
      const challengeId = curMsg?.inlineAuthCard?.challengeId;
      if (!challengeId) return;
      resendBtn.disabled = true;
      const res = await authService.resendOtp(challengeId);
      if (!res.ok) {
        architectStore.updateInlineAuthCard(msgId, { error: res.error || 'Chưa thể gửi lại mã OTP.' });
        return;
      }
      architectStore.updateInlineAuthCard(msgId, {
        demoMode: Boolean(res.demoMode),
        demoOtpCode: res.demoOtpCode || '',
        error: '',
      });
      architectStore.showToast('Đã gửi lại mã OTP mới.');
      return;
    }
  });

  // Inline chat forms: Register/Login Step 1, 6-Digit OTP Step 2, and Custom VND Top-up (ZERO popup/modal!)
  els.workspaceChatHistory?.addEventListener('submit', async (event) => {
    const authForm = event.target.closest('[data-inline-auth-form]');
    if (authForm) {
      event.preventDefault();
      const msgId = authForm.dataset.msgId;
      const mode = authForm.dataset.authMode === 'login' ? 'login' : 'register';
      const errEl = authForm.querySelector('[data-inline-auth-error]');
      const submitBtn = authForm.querySelector('button[type="submit"]');

      const email = authForm.querySelector('input[name="email"]')?.value?.trim() || '';
      const phone = authForm.querySelector('input[name="phone"]')?.value?.trim() || '';
      const identifier = authForm.querySelector('input[name="identifier"]')?.value?.trim() || '';

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Đang gửi OTP...';
      }
      if (errEl) errEl.textContent = '';

      const res = await authService.requestOtp({ mode, email, phone, identifier });
      if (!res.ok) {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = 'Tiếp tục →';
        }
        architectStore.updateInlineAuthCard(msgId, {
          email,
          phone,
          identifier,
          error: res.error || 'Thông tin chưa hợp lệ.',
        });
        return;
      }

      architectStore.updateInlineAuthCard(
        msgId,
        {
          mode,
          step: 'otp',
          email,
          phone,
          identifier,
          challengeId: res.challengeId,
          maskedTarget: res.maskedTarget || email || identifier,
          demoMode: Boolean(res.demoMode),
          demoOtpCode: res.demoOtpCode || '',
          error: '',
        },
        mode === 'login'
          ? 'Vui lòng nhập mã xác thực để hoàn tất đăng nhập.'
          : 'Vui lòng nhập mã xác thực để hoàn tất đăng ký.'
      );
      window.requestAnimationFrame(() => {
        els.workspaceChatHistory?.querySelector(`[data-inline-otp-form][data-msg-id="${msgId}"] [data-otp-digit="0"]`)?.focus();
      });
      return;
    }

    const otpForm = event.target.closest('[data-inline-otp-form]');
    if (otpForm) {
      event.preventDefault();
      const msgId = otpForm.dataset.msgId;
      const challengeId = otpForm.dataset.challengeId;
      const submitBtn = otpForm.querySelector('button[type="submit"]');
      const digits = Array.from(otpForm.querySelectorAll('[data-otp-digit]'))
        .map((inp) => inp.value.replace(/\D+/g, ''))
        .join('');

      if (digits.length < 6) {
        architectStore.updateInlineAuthCard(msgId, { error: 'Vui lòng nhập đủ 6 chữ số OTP.' });
        return;
      }

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Đang xác thực...';
      }

      const res = await authService.verifyOtp({ challengeId, code: digits });
      if (!res.ok) {
        architectStore.updateInlineAuthCard(msgId, { error: res.error || 'Mã OTP chưa chính xác.' });
        return;
      }

      const outcome = architectStore.activateAccountWithBonus(res);
      architectStore.refreshSavedProjects?.();
      if (outcome.resumeAction) {
        aiStageRunner.resumeAfterLogin(outcome.resumeAction);
      }
      return;
    }

    const customTopupForm = event.target.closest('[data-custom-topup-form]');
    if (customTopupForm) {
      event.preventDefault();
      const sourceMessageId = customTopupForm.dataset.sourceMsg || null;
      const amountInput = customTopupForm.querySelector('input[name="customAmountVnd"]');
      const errEl = customTopupForm.parentElement?.querySelector('[data-custom-topup-error]');
      const amount = Math.floor(Number(amountInput?.value || 0));
      if (!Number.isFinite(amount) || amount < 50000) {
        if (errEl) errEl.textContent = 'Vui lòng nhập số tiền tối thiểu 50.000đ.';
        return;
      }
      if (errEl) errEl.textContent = '';
      const credits = Math.floor(amount / 500);
      architectStore.recordUserChoice(
        `Nạp ${amount.toLocaleString('vi-VN')}đ (${credits.toLocaleString('vi-VN')} credit)`,
        {
          sourceMessageId,
          resolvesActionKeys: ['billing-topup-packs'],
        }
      );
      aiStageRunner.createPaymentOrderInChat({
        kind: 'topup',
        customAmountVnd: amount,
      });
    }
  });

  const syncChatPlaceholder = (state) => {
    if (!els.chatTextarea) return;
    const isStage01Ws = state.viewMode === 'workspace' && state.currentStage === 1;
    els.chatTextarea.placeholder = isStage01Ws
      ? 'Nhập trả lời hoặc mô tả...'
      : 'Mô tả ngôi nhà bạn muốn thiết kế...';
  };

  window.addEventListener('resize', () => {
    syncChatZoneMount();
  });

  architectStore.subscribe((state, changedKeys) => {
    if (changedKeys.includes('prompt') && els.chatTextarea.value !== state.prompt) {
      els.chatTextarea.value = state.prompt;
      autoResizeTextarea();
    }
    if (
      changedKeys.includes('viewMode') ||
      changedKeys.includes('currentStage') ||
      changedKeys.includes('designMode') ||
      changedKeys.includes('chatDrawerOpen') ||
      changedKeys.includes('stageMode') ||
      changedKeys.includes('activeTopNav')
    ) {
      syncChatPlaceholder(state);
      syncChatZoneMount();
    }
    if (
      changedKeys.includes('selectedTemplateId') ||
      changedKeys.includes('preferences') ||
      changedKeys.includes('attachments') ||
      changedKeys.includes('studio')
    ) {
      renderContextBar();
    }
    if (changedKeys.includes('currentIndex') || changedKeys.includes('activeCategory')) {
      renderSuggestions();
    }
    if (
      changedKeys.includes('messages') ||
      changedKeys.includes('stage1Flow') ||
      changedKeys.includes('activePaymentOrders') ||
      changedKeys.includes('account')
    ) {
      renderChatHistory();
    }
    if (changedKeys.includes('chatFocus') && state.chatFocus?.nonce && state.chatFocus.nonce !== lastHighlightNonce) {
      lastHighlightNonce = state.chatFocus.nonce;
      window.requestAnimationFrame(() => triggerMessageHighlight(state.chatFocus.messageId));
    }
  });

  syncChatPlaceholder(architectStore.getState());
  syncChatZoneMount();
  renderContextBar();
  renderSuggestions();
  renderChatHistory();
}
