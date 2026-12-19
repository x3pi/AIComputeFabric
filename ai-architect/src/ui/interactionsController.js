import { aiStageRunner } from '../animation/aiStageRunner.js';
import {
  HOUSE_CATEGORIES,
  HOUSE_TEMPLATES,
} from '../data/houseTemplates.js';
import { authService } from '../services/platformServices.js';
import { architectStore } from '../state/store.js';
import { ICONS } from './icons.js';

const CARD_IDS = ['media', 'blueprint2d', 'ideas', 'model3d'];

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

/**
 * Coordinates interactive controls:
 * - Click house / caption to select template & append concise prompt
 * - Prev / Next buttons on homepage AND inside right 65% workspace 2D design frame
 * - Category collection filter inside "Ý tưởng thiết kế" & Menu
 * - Swipe on mobile & ArrowLeft/ArrowRight on desktop
 * - Click shrunk top-left logo in workspace mode to FLIP smoothly back to homepage
 */
export function initInteractionsController(els, showcaseController) {
  let touchStartX = null;

  const DEFAULT_HERO_SUBTITLE = 'Thiết kế ngôi nhà của bạn với AI';
  let lastHeroSubtitleKey = '';
  let shimmerTimer = null;

  const updateHeroSubtitle = (animate = true) => {
    const template = architectStore.getCurrentTemplate();
    const isDefaultHero = !template || Boolean(template.isDefaultHero);
    const nextText = isDefaultHero ? DEFAULT_HERO_SUBTITLE : template.name;
    const nextKey = `${isDefaultHero ? 'default' : template.id}:${nextText}`;

    if (!els.heroSubtitleText || !els.heroSubtitleWrap) return;

    const changed = lastHeroSubtitleKey !== '' && lastHeroSubtitleKey !== nextKey;
    lastHeroSubtitleKey = nextKey;

    els.heroSubtitleWrap.dataset.mode = isDefaultHero ? 'default' : 'house-type';
    els.heroSubtitleText.textContent = nextText;

    if (animate && changed) {
      els.heroSubtitleWrap.classList.remove('is-shimmering');
      els.heroSubtitleText.classList.remove('is-entering');
      // Trigger clean reflow so both fade/slide and line shimmer replay smoothly
      void els.heroSubtitleText.offsetWidth;
      els.heroSubtitleWrap.classList.add('is-shimmering');
      els.heroSubtitleText.classList.add('is-entering');

      if (shimmerTimer) window.clearTimeout(shimmerTimer);
      shimmerTimer = window.setTimeout(() => {
        els.heroSubtitleWrap?.classList.remove('is-shimmering');
      }, 950);
    }
  };

  const renderCardPopovers = () => {
    const state = architectStore.getState();
    const currentTemplate = architectStore.getCurrentTemplate();

    CARD_IDS.forEach((id) => {
      const btn = els.cards[id];
      const anchor = els.cardAnchors[id];
      const pop = els.cardPopovers[id];
      if (!btn || !anchor || !pop) return;

      const isOpen = state.activeCardId === id;
      const isSelected =
        (id === 'blueprint2d' && state.preferences.include2DBlueprint) ||
        (id === 'model3d' && state.preferences.include3DModel) ||
        (id === 'media' && state.attachments.length > 0);

      btn.setAttribute('aria-expanded', String(isOpen));
      btn.setAttribute('data-selected', String(isSelected));
      anchor.classList.toggle('is-open', isOpen);
      pop.hidden = !isOpen;

      if (!isOpen) return;

      if (id === 'media') {
        pop.innerHTML = `
          <div class="popover-head">
            <span class="popover-title">Ảnh ý tưởng Ngoại thất / Nội thất (${state.attachments.length})</span>
            <button type="button" class="popover-close" data-close-card aria-label="Đóng">${ICONS.close}</button>
          </div>
          <p style="margin:0 0 8px;font-size:11.5px;line-height:1.45;color:rgba(247,245,240,0.75)">
            Tải ảnh ý tưởng lên và nhắn LLM đổi chất liệu, kiểu dáng, màu sắc tùy ý → dựng 3D đầy đủ.
          </p>
          <div class="popover-action-grid">
            <button type="button" class="popover-action-btn" data-trigger-upload="image">Tải ảnh ý tưởng</button>
            <button type="button" class="popover-action-btn" data-trigger-upload="drawing2d">Nạp bản vẽ 2D</button>
          </div>
        `;
      } else if (id === 'blueprint2d') {
        pop.innerHTML = `
          <div class="popover-head">
            <span class="popover-title">Bản vẽ 2D & Mặt cắt kỹ thuật</span>
            <button type="button" class="popover-close" data-close-card aria-label="Đóng">${ICONS.close}</button>
          </div>
          <p style="margin:0 0 8px;font-size:11.5px;line-height:1.45;color:rgba(247,245,240,0.75)">
            Chạy độc lập: nạp trực tiếp bản vẽ 2D (DXF / Ảnh mặt bằng) để dựng 3D & xuất đủ hồ sơ, không cần ảnh ý tưởng.
          </p>
          <button type="button" class="popover-action-btn is-active" data-trigger-upload="drawing2d" style="margin-bottom:6px;width:100%">
            📐 Nạp bản vẽ 2D (DXF / Ảnh) → Dựng 3D ngay
          </button>
          <button type="button" class="popover-action-btn ${
            state.preferences.include2DBlueprint ? 'is-active' : ''
          }" data-toggle-pref="include2DBlueprint" style="width:100%">
            ${state.preferences.include2DBlueprint ? '✓ Đã chọn tạo kèm bản vẽ 2D & mặt cắt' : 'Tạo kèm bản vẽ 2D & mặt cắt kỹ thuật'}
          </button>
        `;
      } else if (id === 'ideas') {
        pop.innerHTML = `
          <div class="popover-head">
            <span class="popover-title">Bộ sưu tập mẫu nhà</span>
            <button type="button" class="popover-close" data-close-card aria-label="Đóng">${ICONS.close}</button>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:10px">
            <button type="button" class="caption-clear-cat" style="opacity:${
              !state.activeCategory ? 1 : 0.65
            }" data-pick-category="">Tất cả</button>
            ${HOUSE_CATEGORIES.map(
              (cat) => `
                <button type="button" class="caption-clear-cat" style="opacity:${
                  state.activeCategory === cat.id ? 1 : 0.65
                }" data-pick-category="${cat.id}">${escapeHtml(cat.label)}</button>
              `
            ).join('')}
          </div>
          <div class="popover-list">
            ${HOUSE_TEMPLATES.map((tpl) => {
              const active = tpl.id === currentTemplate.id;
              return `
                <button type="button" class="popover-template-item ${
                  active ? 'is-active' : ''
                }" data-pick-template="${tpl.id}">
                  <img src="${escapeHtml(tpl.imageWebpSmall || tpl.image)}" data-fb="${escapeHtml(tpl.imageFallback || tpl.image)}" alt="" class="popover-thumb" width="96" height="32" loading="lazy" decoding="async" onerror="if(this.dataset.fb&&this.getAttribute('src')!==this.dataset.fb){this.src=this.dataset.fb;this.removeAttribute('data-fb');}" />
                  <span>${escapeHtml(tpl.name)}</span>
                </button>
              `;
            }).join('')}
          </div>
        `;
      } else if (id === 'model3d') {
        pop.innerHTML = `
          <div class="popover-head">
            <span class="popover-title">Xuất 3D & Hồ sơ thiết kế</span>
            <button type="button" class="popover-close" data-close-card aria-label="Đóng">${ICONS.close}</button>
          </div>
          <p style="margin:0 0 8px;font-size:11.5px;line-height:1.45;color:rgba(247,245,240,0.75)">
            Dựng mô hình 3D đầy đủ + Kết cấu, MEP, Dự toán BOQ & Bản vẽ A3 từ ảnh ý tưởng HOẶC bản vẽ 2D kỹ thuật.
          </p>
          <button type="button" class="popover-action-btn ${
            state.preferences.include3DModel ? 'is-active' : ''
          }" data-toggle-pref="include3DModel" style="width:100%">
            ${state.preferences.include3DModel ? '✓ Đã chọn xuất 3D & Đầy đủ hồ sơ' : 'Xuất 3D & Đầy đủ tài liệu thiết kế'}
          </button>
        `;
      }
    });
  };

  const renderHeaderPanels = () => {
    const state = architectStore.getState();
    const currentTemplate = architectStore.getCurrentTemplate();
    els.panelAuth.hidden = !state.isAuthOpen;
    els.panelMenu.hidden = !state.isMenuOpen;
    els.btnAuth.setAttribute('aria-expanded', String(state.isAuthOpen));
    els.btnMenu.setAttribute('aria-expanded', String(state.isMenuOpen));

    if (state.isMenuOpen) {
      els.panelMenu.innerHTML = `
        <div class="popover-head">
          <span class="popover-title">Danh mục mẫu nhà</span>
          <button type="button" class="popover-close" data-close-panels aria-label="Đóng">${ICONS.close}</button>
        </div>
        <div style="margin-bottom:10px">
          <button type="button" class="popover-action-btn ${
            state.isAutoPlaying ? 'is-active' : ''
          }" data-toggle-autoplay>
            ${state.isAutoPlaying ? 'Tự động chuyển mẫu (5s) · Tạm dừng' : 'Bật lại tự động chuyển mẫu (5s)'}
          </button>
        </div>
        <div class="popover-list">
          ${HOUSE_TEMPLATES.map((tpl) => {
            const active = tpl.id === currentTemplate.id;
            return `
              <button type="button" class="popover-template-item ${
                active ? 'is-active' : ''
              }" data-menu-template="${tpl.id}">
                <img src="${escapeHtml(tpl.imageWebpSmall || tpl.image)}" data-fb="${escapeHtml(tpl.imageFallback || tpl.image)}" alt="" class="popover-thumb" width="96" height="32" loading="lazy" decoding="async" onerror="if(this.dataset.fb&&this.getAttribute('src')!==this.dataset.fb){this.src=this.dataset.fb;this.removeAttribute('data-fb');}" />
                <span>${escapeHtml(tpl.name)}</span>
              </button>
            `;
          }).join('')}
        </div>
      `;
    }
  };

  // Click house or caption name: never select "Trang chính" as a house type;
  // clicking a house type selects it (pausing auto-cycle), clicking again unselects back to "Trang chính".
  const selectCurrentHouse = () => {
    const state = architectStore.getState();
    const template = architectStore.getCurrentTemplate();
    if (!template || template.isDefaultHero) {
      showcaseController.next(true);
      return;
    }
    if (state.selectedTemplateId === template.id) {
      showcaseController.clearSelection();
      return;
    }
    showcaseController.selectById(template.id, {
      lockInContext: true,
      stopAuto: true,
      appendPrompt: true,
    });
  };

  els.houseTrigger?.addEventListener('click', selectCurrentHouse);
  els.btnHouseName?.addEventListener('click', selectCurrentHouse);
  els.btnPrevHouse?.addEventListener('click', () => showcaseController.prev(true));
  els.btnNextHouse?.addEventListener('click', () => showcaseController.next(true));
  els.btnNextHouseOrb?.addEventListener('click', (event) => {
    event.stopPropagation();
    const orb = els.btnNextHouseOrb;
    orb.classList.remove('is-pulsing');
    void orb.offsetWidth;
    orb.classList.add('is-pulsing');
    showcaseController.next(true);
  });
  els.btnFramePrev?.addEventListener('click', () => showcaseController.prev(true));
  els.btnFrameNext?.addEventListener('click', () => showcaseController.next(true));
  els.btnClearCategory?.addEventListener('click', () => showcaseController.clearSelection());

  // Click top-left brand or shrunk workspace logo to return smoothly to Homepage showing "Trang chính"
  els.headerBrand?.addEventListener('click', (event) => {
    event.preventDefault();
    showcaseController.returnToHomeWithFLIP();
  });

  els.heroHeader?.addEventListener('click', () => {
    if (architectStore.getState().viewMode === 'workspace') {
      showcaseController.returnToHomeWithFLIP();
    }
  });

  // Touch swipe on mobile showcase
  els.houseShowcase.addEventListener(
    'touchstart',
    (event) => {
      touchStartX = event.touches[0]?.clientX ?? null;
    },
    { passive: true }
  );

  els.houseShowcase.addEventListener(
    'touchend',
    (event) => {
      if (touchStartX === null) return;
      const endX = event.changedTouches[0]?.clientX ?? touchStartX;
      const delta = endX - touchStartX;
      touchStartX = null;
      if (Math.abs(delta) > 46) {
        if (delta < 0) showcaseController.next(true);
        else showcaseController.prev(true);
      }
    },
    { passive: true }
  );

  // Desktop ArrowLeft / ArrowRight navigation (Homepage only)
  window.addEventListener('keydown', (event) => {
    const target = event.target;
    const isInput =
      target &&
      (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);
    if (isInput) return;

    if (event.key === 'Escape') {
      architectStore.setState({ activeCardId: null, isAuthOpen: false, isMenuOpen: false });
      return;
    }

    if (architectStore.getState().viewMode !== 'home') return;

    if (event.key === 'ArrowRight') {
      event.preventDefault();
      showcaseController.next(true);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      showcaseController.prev(true);
    }
  });

  // Floating glass card click + popover actions
  els.cardsLayer.addEventListener('click', (event) => {
    const cardBtn = event.target.closest('[data-card-btn]');
    if (cardBtn) {
      const id = cardBtn.dataset.cardBtn;
      const current = architectStore.getState().activeCardId;
      architectStore.setState({
        activeCardId: current === id ? null : id,
        isAuthOpen: false,
        isMenuOpen: false,
      });
      return;
    }

    if (event.target.closest('[data-close-card]')) {
      architectStore.setState({ activeCardId: null });
      return;
    }

    const uploadBtn = event.target.closest('[data-trigger-upload]');
    if (uploadBtn) {
      const type = uploadBtn.dataset.triggerUpload;
      architectStore.setState({ activeCardId: null });
      if (type === 'image') els.inputUploadImage?.click();
      else if (type === 'drawing2d') els.inputUpload2DDrawing?.click();
      else els.inputUploadVideo?.click();
      return;
    }

    const prefBtn = event.target.closest('[data-toggle-pref]');
    if (prefBtn) {
      const key = prefBtn.dataset.togglePref;
      const wasEnabled = architectStore.getState().preferences[key];
      architectStore.togglePreference(key);
      if (!wasEnabled) {
        architectStore.appendPromptFragment(
          key === 'include2DBlueprint' ? 'kèm bản vẽ mặt bằng 2D' : 'kèm mô hình phối cảnh 3D'
        );
      }
      return;
    }

    const catBtn = event.target.closest('[data-pick-category]');
    if (catBtn) {
      const catId = catBtn.dataset.pickCategory;
      architectStore.setState({ activeCardId: null });
      if (catId) showcaseController.selectCategory(catId);
      else showcaseController.clearCategory();
      return;
    }

    const tplBtn = event.target.closest('[data-pick-template]');
    if (tplBtn) {
      architectStore.setState({ activeCardId: null });
      showcaseController.selectById(tplBtn.dataset.pickTemplate, {
        lockInContext: true,
        stopAuto: true,
        appendPrompt: true,
      });
    }
  });

  // Header account button (`👤 vip` / `👤 Đăng nhập`) -> opens dedicated Tài khoản hub cleanly from Home or Workspace
  els.btnAuth.addEventListener('click', () => {
    const st = architectStore.getState();
    if (st.viewMode === 'workspace' && st.activeTopNav === 'account') {
      return;
    }
    architectStore.setState({
      viewMode: 'workspace',
      activeTopNav: 'account',
      isAuthOpen: false,
      isMenuOpen: false,
      activeCardId: null,
    });
    architectStore.refreshSavedProjects?.();
  });

  els.btnMenu.addEventListener('click', () => {
    const open = !architectStore.getState().isMenuOpen;
    architectStore.setState({ isMenuOpen: open, isAuthOpen: false, activeCardId: null });
  });

  els.authForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const email = els.authEmail.value.trim();
    if (!email) return;
    architectStore.setState({ isAuthOpen: false });
    architectStore.showToast('Đăng ký & xác thực OTP được thực hiện trực tiếp trong khung chat khi bắt đầu dựng 3D.');
  });

  els.panelMenu.addEventListener('click', (event) => {
    if (event.target.closest('[data-close-panels]')) {
      architectStore.setState({ isMenuOpen: false, isAuthOpen: false });
      return;
    }
    if (event.target.closest('[data-toggle-autoplay]')) {
      const nextPlaying = !architectStore.getState().isAutoPlaying;
      if (nextPlaying) {
        architectStore.setState({ selectedTemplateId: null, activeCategory: null, isAutoPlaying: true });
      } else {
        architectStore.setState({ isAutoPlaying: false });
      }
      return;
    }
    const tplBtn = event.target.closest('[data-menu-template]');
    if (tplBtn) {
      architectStore.setState({ isMenuOpen: false });
      showcaseController.selectById(tplBtn.dataset.menuTemplate, {
        lockInContext: true,
        stopAuto: true,
        appendPrompt: true,
      });
    }
  });

  els.panelAuth.addEventListener('click', (event) => {
    if (event.target.closest('[data-close-panels]')) {
      architectStore.setState({ isAuthOpen: false });
    }
  });

  document.addEventListener('mousedown', (event) => {
    const state = architectStore.getState();
    if (state.activeCardId && !els.cardsLayer.contains(event.target)) {
      architectStore.setState({ activeCardId: null });
    }
    if (
      (state.isAuthOpen || state.isMenuOpen) &&
      !els.panelAuth.contains(event.target) &&
      !els.panelMenu.contains(event.target) &&
      !els.btnAuth.contains(event.target) &&
      !els.btnMenu.contains(event.target)
    ) {
      architectStore.setState({ isAuthOpen: false, isMenuOpen: false });
    }
  });

  architectStore.subscribe((_state, changedKeys) => {
    if (
      changedKeys.includes('currentIndex') ||
      changedKeys.includes('selectedTemplateId') ||
      changedKeys.includes('activeCategory') ||
      changedKeys.includes('viewMode')
    ) {
      updateHeroSubtitle(true);
    }
    if (
      changedKeys.includes('activeCardId') ||
      changedKeys.includes('currentIndex') ||
      changedKeys.includes('activeCategory') ||
      changedKeys.includes('preferences') ||
      changedKeys.includes('attachments')
    ) {
      renderCardPopovers();
    }
    if (
      changedKeys.includes('isAuthOpen') ||
      changedKeys.includes('isMenuOpen') ||
      changedKeys.includes('isAutoPlaying') ||
      changedKeys.includes('currentIndex')
    ) {
      renderHeaderPanels();
    }
  });

  updateHeroSubtitle(false);
  renderCardPopovers();
  renderHeaderPanels();
}
