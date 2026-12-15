import {
  DEFAULT_HOME_HERO,
  getCategoryById,
  GLASS_CARD_LAYOUT_PRESETS,
  HOMEPAGE_SHOWCASE_SEQUENCE,
  HOUSE_TEMPLATES,
  SHOWCASE_INTERVAL_MS,
} from '../data/houseTemplates.js';
import { architectStore } from '../state/store.js';

const CARD_IDS = ['media', 'blueprint2d', 'ideas', 'model3d'];
const FLIP_EASE = 'cubic-bezier(0.22, 1, 0.36, 1)';

/**
 * Homepage Showcase & Transition Controller:
 * - Always starts at DEFAULT_HOME_HERO ("Trang chính") on load, reload, unselect,
 *   cycle completion, or return from workspace.
 * - Auto-advances every 5 seconds through all 10 house types and loops seamlessly back to "Trang chính".
 * - Pauses auto-advance when user selects a house type, focuses/types in chat, or attaches files.
 * - Preloads & decodes upcoming transparent PNG renders so smooth cross-fade has zero flicker or blank gap.
 */
export class ShowcaseAnimationController {
  constructor(elements) {
    this.els = elements;
    this.timerId = null;
    this.isAnimating = false;
    this.queuedTransition = null;
    this.currentPresetIndex = 0;
    this.activeAnimations = [];
    this.imageCache = new Map();
    this.isTabVisible = document.visibilityState === 'visible';
    this.reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    this.prefersReducedMotion = this.reducedMotionQuery.matches;

    this.handleVisibilityChange = this.handleVisibilityChange.bind(this);
    this.handleReducedMotionChange = this.handleReducedMotionChange.bind(this);
  }

  init() {
    // Always enforce "Trang chính" on initial visit / reload — never restore a previous selection.
    architectStore.setState({
      activeCategory: null,
      selectedTemplateId: null,
      currentIndex: 0,
      isAutoPlaying: true,
    });

    this.currentPresetIndex = DEFAULT_HOME_HERO.layoutPresetIndex ?? 0;
    this.renderHouseSlot(this.els.houseCurrentSlot, DEFAULT_HOME_HERO, true);
    this.applyAmbientStyle(DEFAULT_HOME_HERO);
    this.commitCardLayout(GLASS_CARD_LAYOUT_PRESETS[this.currentPresetIndex]);

    // Preload the next house image immediately and warm up subsequent frames cleanly.
    const list = architectStore.getActiveTemplates();
    if (list.length > 1) {
      this.preloadTemplateImage(list[1]);
    }
    if (list.length > 2) {
      window.setTimeout(() => this.preloadTemplateImage(list[2]), 1200);
    }

    document.addEventListener('visibilitychange', this.handleVisibilityChange);
    this.reducedMotionQuery.addEventListener('change', this.handleReducedMotionChange);

    this.unsubscribeStore = architectStore.subscribe((_state, changedKeys) => {
      if (
        changedKeys.includes('isAutoPlaying') ||
        changedKeys.includes('isPausedByInput') ||
        changedKeys.includes('selectedTemplateId') ||
        changedKeys.includes('activeCategory') ||
        changedKeys.includes('prompt') ||
        changedKeys.includes('attachments') ||
        changedKeys.includes('viewMode')
      ) {
        this.syncAutoTimer();
      }
    });

    this.syncAutoTimer();
  }

  destroy() {
    this.stopAutoTimer();
    this.cancelActiveAnimations();
    document.removeEventListener('visibilitychange', this.handleVisibilityChange);
    this.reducedMotionQuery.removeEventListener('change', this.handleReducedMotionChange);
    if (this.unsubscribeStore) this.unsubscribeStore();
  }

  handleVisibilityChange() {
    this.isTabVisible = document.visibilityState === 'visible';
    document.body.classList.toggle('tab-hidden', !this.isTabVisible);
    this.syncAutoTimer();
  }

  handleReducedMotionChange(event) {
    this.prefersReducedMotion = event.matches;
  }

  shouldAutoAdvance() {
    const s = architectStore.getState();
    const list = architectStore.getActiveTemplates();
    const hasDraftInput = s.prompt.trim().length > 0 || s.attachments.length > 0;
    const hasSelectedHouse = Boolean(s.selectedTemplateId || s.activeCategory);
    return (
      s.viewMode === 'home' &&
      list.length > 1 &&
      this.isTabVisible &&
      s.isAutoPlaying &&
      !s.isPausedByInput &&
      !hasDraftInput &&
      !hasSelectedHouse
    );
  }

  syncAutoTimer() {
    this.stopAutoTimer();
    if (!this.shouldAutoAdvance() || this.isAnimating) return;

    const list = architectStore.getActiveTemplates();
    const currentIdx = architectStore.getState().currentIndex;
    const nextIdx = (currentIdx + 1) % list.length;
    this.preloadTemplateImage(list[nextIdx]);

    this.timerId = window.setTimeout(() => {
      if (!this.shouldAutoAdvance() || this.isAnimating) return;
      const latestList = architectStore.getActiveTemplates();
      const target = (architectStore.getState().currentIndex + 1) % latestList.length;
      this.transitionTo(target, 1, { triggeredByUser: false });
    }, SHOWCASE_INTERVAL_MS);
  }

  stopAutoTimer() {
    if (this.timerId !== null) {
      window.clearTimeout(this.timerId);
      this.timerId = null;
    }
  }

  preloadTemplateImage(template) {
    if (!template) return Promise.resolve();
    const src = template.image || template.imageWebp || template.imageFallback;
    if (!src) return Promise.resolve();
    if (this.imageCache.has(src)) {
      return this.imageCache.get(src);
    }

    const promise = new Promise((resolve) => {
      const img = new Image();
      img.decoding = 'async';
      img.referrerPolicy = 'no-referrer';
      img.onload = () => {
        if (typeof img.decode === 'function') {
          img.decode().catch(() => {}).finally(() => resolve(true));
        } else {
          resolve(true);
        }
      };
      img.onerror = () => resolve(false);
      img.src = src;
    });

    this.imageCache.set(src, promise);
    return promise;
  }

  renderHouseSlot(slotEl, template, eager = false) {
    slotEl.innerHTML = '';
    slotEl.dataset.houseId = template.id;
    slotEl.dataset.isHero = template.isDefaultHero ? 'true' : 'false';

    const picture = document.createElement('picture');
    picture.className = 'house-picture';

    const img = document.createElement('img');
    const src = template.image || template.imageWebp || template.imageFallback;
    img.src = src;
    img.alt = template.isDefaultHero ? 'AI Architect — Trang chính' : template.name;
    img.className = 'house-image';
    img.draggable = false;
    img.referrerPolicy = 'no-referrer';
    img.decoding = 'async';
    img.loading = eager ? 'eager' : 'lazy';
    if (eager) img.setAttribute('fetchpriority', 'high');

    picture.appendChild(img);
    slotEl.appendChild(picture);
  }

  applyAmbientStyle(template) {
    document.documentElement.style.setProperty(
      '--ambient-glow',
      template?.ambientGlow || DEFAULT_HOME_HERO.ambientGlow
    );
    document.documentElement.style.setProperty(
      '--ring-color',
      template?.ringColor || DEFAULT_HOME_HERO.ringColor
    );
  }

  commitCardLayout(preset) {
    CARD_IDS.forEach((id) => {
      const cardEl = this.els.cards[id];
      const pose = preset[id];
      if (!cardEl || !pose) return;
      cardEl.style.setProperty('--card-x', `${pose.x}px`);
      cardEl.style.setProperty('--card-y', `${pose.y}px`);
      cardEl.style.setProperty('--card-z', `${pose.z}px`);
      cardEl.style.setProperty('--card-rx', `${pose.rx}deg`);
      cardEl.style.setProperty('--card-ry', `${pose.ry}deg`);
      cardEl.style.setProperty('--card-rz', `${pose.rz}deg`);
      cardEl.style.setProperty('--card-scale', `${pose.scale}`);
      cardEl.style.setProperty('--card-opacity', `${pose.opacity}`);
    });
  }

  cancelActiveAnimations() {
    this.activeAnimations.forEach((anim) => {
      try {
        anim.cancel();
      } catch {
        // Ignore completed animations
      }
    });
    this.activeAnimations = [];
  }

  next(triggeredByUser = true) {
    const state = architectStore.getState();
    // If a single category filter was active, step through the full homepage cycle cleanly
    if (state.activeCategory) {
      const currentTemplate = architectStore.getCurrentTemplate();
      const fullIdx = Math.max(
        0,
        HOMEPAGE_SHOWCASE_SEQUENCE.findIndex((t) => t.id === currentTemplate.id)
      );
      architectStore.setState({ activeCategory: null, selectedTemplateId: null, isAutoPlaying: true });
      const nextIdx = (fullIdx + 1) % HOMEPAGE_SHOWCASE_SEQUENCE.length;
      return this.transitionTo(nextIdx, 1, {
        triggeredByUser,
        forcedList: HOMEPAGE_SHOWCASE_SEQUENCE,
      });
    }

    const list = architectStore.getActiveTemplates();
    if (list.length <= 1) return Promise.resolve();
    const nextIdx = (state.currentIndex + 1) % list.length;
    // Stepping past a locked selection unlocks it so user can browse freely
    if (triggeredByUser && state.selectedTemplateId) {
      architectStore.setState({ selectedTemplateId: null, isAutoPlaying: true });
    }
    return this.transitionTo(nextIdx, 1, { triggeredByUser });
  }

  prev(triggeredByUser = true) {
    const state = architectStore.getState();
    if (state.activeCategory) {
      const currentTemplate = architectStore.getCurrentTemplate();
      const fullIdx = Math.max(
        0,
        HOMEPAGE_SHOWCASE_SEQUENCE.findIndex((t) => t.id === currentTemplate.id)
      );
      architectStore.setState({ activeCategory: null, selectedTemplateId: null, isAutoPlaying: true });
      const prevIdx =
        (fullIdx - 1 + HOMEPAGE_SHOWCASE_SEQUENCE.length) % HOMEPAGE_SHOWCASE_SEQUENCE.length;
      return this.transitionTo(prevIdx, -1, {
        triggeredByUser,
        forcedList: HOMEPAGE_SHOWCASE_SEQUENCE,
      });
    }

    const list = architectStore.getActiveTemplates();
    if (list.length <= 1) return Promise.resolve();
    const prevIdx = (state.currentIndex - 1 + list.length) % list.length;
    if (triggeredByUser && state.selectedTemplateId) {
      architectStore.setState({ selectedTemplateId: null, isAutoPlaying: true });
    }
    return this.transitionTo(prevIdx, -1, { triggeredByUser });
  }

  /**
   * Selects a specific house category (e.g., "Nhà cấp 4", "Biệt thự", "Nhà phố"...),
   * pauses auto-cycling while selected, and appends a concise descriptor into the chat prompt.
   */
  async selectCategory(categoryId) {
    const category = getCategoryById(categoryId);
    const targetTemplate = HOUSE_TEMPLATES.find((t) => t.categories?.includes(categoryId));
    if (!targetTemplate) return;

    const targetIdx = HOMEPAGE_SHOWCASE_SEQUENCE.findIndex((t) => t.id === targetTemplate.id);
    if (targetIdx <= 0) return;

    if (category?.shortPrompt) {
      architectStore.appendPromptFragment(category.shortPrompt);
    }

    const currentTemplate = architectStore.getCurrentTemplate();
    architectStore.setState({
      activeCategory: categoryId,
      selectedTemplateId: targetTemplate.id,
      isAutoPlaying: false,
    });

    if (currentTemplate.id === targetTemplate.id) {
      architectStore.setState({ currentIndex: targetIdx });
      this.pulseSelectedHouse();
      this.stopAutoTimer();
      return;
    }

    await this.transitionTo(targetIdx, 1, {
      triggeredByUser: true,
      lockInContext: true,
      stopAuto: true,
      forcedList: HOMEPAGE_SHOWCASE_SEQUENCE,
    });
  }

  /**
   * Unselects the currently chosen house type / category and ALWAYS returns to "Trang chính",
   * resuming the 5-second auto-showcase cycle.
   */
  async clearSelection() {
    return this.resetToDefaultHero({ animate: true, resumeAuto: true });
  }

  async clearCategory() {
    return this.resetToDefaultHero({ animate: true, resumeAuto: true });
  }

  /**
   * Enforces displaying the default "Trang chính" image (index 0) and clearing any prior house selection.
   */
  async resetToDefaultHero({ animate = true, resumeAuto = true } = {}) {
    const state = architectStore.getState();
    const alreadyOnHero =
      state.currentIndex === 0 &&
      !state.activeCategory &&
      !state.selectedTemplateId &&
      architectStore.getCurrentTemplate().isDefaultHero;

    architectStore.setState({
      activeCategory: null,
      selectedTemplateId: null,
      isAutoPlaying: resumeAuto,
    });

    if (!animate) {
      this.stopAutoTimer();
      this.cancelActiveAnimations();
      this.isAnimating = false;
      this.queuedTransition = null;
      architectStore.setState({ currentIndex: 0, isTransitioning: false });
      this.renderHouseSlot(this.els.houseCurrentSlot, DEFAULT_HOME_HERO, true);
      this.els.houseCurrentSlot.style.opacity = '1';
      this.els.houseCurrentSlot.style.transform = 'translate3d(0, 0, 0) scale(1)';
      this.els.houseIncomingSlot.innerHTML = '';
      this.els.houseIncomingSlot.style.visibility = 'hidden';
      this.applyAmbientStyle(DEFAULT_HOME_HERO);
      this.currentPresetIndex = DEFAULT_HOME_HERO.layoutPresetIndex ?? 0;
      this.commitCardLayout(GLASS_CARD_LAYOUT_PRESETS[this.currentPresetIndex]);
      if (resumeAuto) this.syncAutoTimer();
      return;
    }

    if (alreadyOnHero) {
      if (resumeAuto) this.syncAutoTimer();
      return;
    }

    await this.transitionTo(0, -1, {
      triggeredByUser: true,
      lockInContext: false,
      stopAuto: !resumeAuto,
      forcedList: HOMEPAGE_SHOWCASE_SEQUENCE,
    });
  }

  selectById(templateId, { lockInContext = true, stopAuto = true, appendPrompt = true } = {}) {
    // Never allow selecting "Trang chính" as a house type
    if (!templateId || templateId === DEFAULT_HOME_HERO.id) {
      return Promise.resolve();
    }

    const list = HOMEPAGE_SHOWCASE_SEQUENCE;
    const targetIdx = list.findIndex((t) => t.id === templateId);
    if (targetIdx <= 0) return Promise.resolve();

    const targetTemplate = list[targetIdx];
    if (appendPrompt && targetTemplate?.shortPrompt) {
      architectStore.appendPromptFragment(targetTemplate.shortPrompt);
    }

    const state = architectStore.getState();
    architectStore.setState({ activeCategory: null });

    if (targetIdx === state.currentIndex && architectStore.getCurrentTemplate().id === templateId) {
      architectStore.setState({
        selectedTemplateId: lockInContext ? templateId : state.selectedTemplateId,
        isAutoPlaying: stopAuto ? false : state.isAutoPlaying,
      });
      this.pulseSelectedHouse();
      this.syncAutoTimer();
      return Promise.resolve();
    }

    const dir = targetIdx >= state.currentIndex ? 1 : -1;
    return this.transitionTo(targetIdx, dir, {
      triggeredByUser: true,
      lockInContext,
      stopAuto,
      forcedList: list,
    });
  }

  pulseSelectedHouse() {
    const slot = this.els.houseCurrentSlot;
    if (!slot || this.prefersReducedMotion) return;
    slot.animate(
      [
        { transform: 'translate3d(0,0,0) scale(1)' },
        { transform: 'translate3d(0,-4px,0) scale(1.015)' },
        { transform: 'translate3d(0,0,0) scale(1)' },
      ],
      { duration: 340, easing: FLIP_EASE }
    );
  }

  /**
   * Gentle, flicker-free Cross-Fade Transition:
   * - Waits until the next PNG is preloaded & decoded before touching the DOM
   * - Cross-fades outgoing (1 -> 0) and incoming (0 -> 1) smoothly with zero white gap
   * - Preloads the following image in the cycle immediately after completion
   */
  async transitionTo(targetIndex, direction = 1, options = {}) {
    const {
      triggeredByUser = false,
      lockInContext = false,
      stopAuto = false,
      forcedList = null,
    } = options;

    const list = forcedList || architectStore.getActiveTemplates();
    const nextTemplate = list[targetIndex];
    if (!nextTemplate) return;

    const currentTemplate = architectStore.getCurrentTemplate();
    if (
      nextTemplate.id === currentTemplate.id &&
      targetIndex === architectStore.getState().currentIndex
    ) {
      return;
    }

    if (this.isAnimating) {
      this.queuedTransition = { targetIndex, direction, options };
      return;
    }

    // Ensure next image is fully downloaded & decoded before starting transition (no blank frame)
    await this.preloadTemplateImage(nextTemplate);

    this.isAnimating = true;
    this.stopAutoTimer();
    this.cancelActiveAnimations();

    const nextPatch = {
      currentIndex: targetIndex,
      isTransitioning: true,
    };
    if (lockInContext && !nextTemplate.isDefaultHero) {
      nextPatch.selectedTemplateId = nextTemplate.id;
    }
    if (stopAuto) {
      nextPatch.isAutoPlaying = false;
    }
    architectStore.setState(nextPatch);

    const outgoingSlot = this.els.houseCurrentSlot;
    const incomingSlot = this.els.houseIncomingSlot;
    const ringEls = this.els.champagneRings || [];

    this.renderHouseSlot(incomingSlot, nextTemplate, true);
    incomingSlot.style.opacity = '0';
    incomingSlot.style.visibility = 'visible';
    this.applyAmbientStyle(nextTemplate);

    const fadeDuration = this.prefersReducedMotion ? 260 : 680;

    // Gentle synchronized cross-fade (no harsh jump or white flash)
    const outgoingAnim = outgoingSlot.animate(
      [
        { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
        {
          opacity: 0,
          transform: this.prefersReducedMotion
            ? 'translate3d(0, 0, 0) scale(1)'
            : 'translate3d(0, 2px, 0) scale(0.992)',
        },
      ],
      {
        duration: fadeDuration,
        easing: FLIP_EASE,
        fill: 'forwards',
      }
    );

    const incomingAnim = incomingSlot.animate(
      [
        {
          opacity: 0,
          transform: this.prefersReducedMotion
            ? 'translate3d(0, 0, 0) scale(1)'
            : 'translate3d(0, -2px, 0) scale(1.008)',
        },
        { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
      ],
      {
        duration: fadeDuration,
        easing: FLIP_EASE,
        fill: 'forwards',
      }
    );

    this.activeAnimations.push(outgoingAnim, incomingAnim);

    // Subtle champagne ring shimmer during cross-fade
    if (architectStore.getState().viewMode === 'home' && ringEls.length > 0 && !this.prefersReducedMotion) {
      ringEls.forEach((ringEl) => {
        const ringAnim = ringEl.animate(
          [
            { opacity: 0.88, transform: 'translate3d(-50%, 0, 0) scale(1)' },
            { opacity: 1, transform: 'translate3d(-50%, 0, 0) scale(1.012)' },
            { opacity: 0.9, transform: 'translate3d(-50%, 0, 0) scale(1)' },
          ],
          { duration: fadeDuration, easing: FLIP_EASE }
        );
        this.activeAnimations.push(ringAnim);
      });
    }

    await Promise.allSettled(this.activeAnimations.map((a) => a.finished));

    // Swap decoded incoming DOM node cleanly into current slot without re-fetching
    outgoingSlot.innerHTML = '';
    while (incomingSlot.firstChild) {
      outgoingSlot.appendChild(incomingSlot.firstChild);
    }
    outgoingSlot.dataset.houseId = nextTemplate.id;
    outgoingSlot.dataset.isHero = nextTemplate.isDefaultHero ? 'true' : 'false';
    outgoingSlot.style.opacity = '1';
    outgoingSlot.style.transform = 'translate3d(0, 0, 0) scale(1)';

    incomingSlot.style.visibility = 'hidden';
    incomingSlot.style.opacity = '0';

    const nextPresetIndex = nextTemplate.layoutPresetIndex ?? 0;
    this.currentPresetIndex = nextPresetIndex;
    this.commitCardLayout(GLASS_CARD_LAYOUT_PRESETS[nextPresetIndex]);
    this.cancelActiveAnimations();

    this.isAnimating = false;
    architectStore.setState({ isTransitioning: false });

    // Preload the next image in sequence right away so the upcoming transition is instant
    const activeList = architectStore.getActiveTemplates();
    if (activeList.length > 1) {
      this.preloadTemplateImage(activeList[(targetIndex + 1) % activeList.length]);
    }

    if (this.queuedTransition) {
      const nextQueued = this.queuedTransition;
      this.queuedTransition = null;
      this.transitionTo(nextQueued.targetIndex, nextQueued.direction, nextQueued.options);
    } else if (!triggeredByUser || !stopAuto) {
      this.syncAutoTimer();
    }
  }

  /**
   * Seamless FLIP + 3D Spatial Transition after the user's first prompt.
   */
  async enterWorkspaceWithFLIP() {
    if (architectStore.getState().viewMode === 'workspace') return;

    this.stopAutoTimer();
    this.cancelActiveAnimations();

    const {
      app,
      heroHeader,
      houseShowcase,
      chatZone,
      workspaceLeftShell,
      workspaceRightShell,
      cards,
    } = this.els;
    const duration = this.prefersReducedMotion ? 320 : 1120;

    const firstHero = heroHeader.getBoundingClientRect();
    const firstHouse = houseShowcase.getBoundingClientRect();
    const firstChat = chatZone.getBoundingClientRect();

    const cardExitAnims = [];
    if (!this.prefersReducedMotion && window.innerWidth >= 1024) {
      const exitVectors = {
        media: 'translate3d(-240px, -90px, -180px) rotateY(34deg) rotateZ(-8deg) scale(0.76)',
        blueprint2d: 'translate3d(-260px, 80px, -160px) rotateY(32deg) rotateZ(7deg) scale(0.76)',
        ideas: 'translate3d(240px, -90px, -180px) rotateY(-34deg) rotateZ(8deg) scale(0.76)',
        model3d: 'translate3d(260px, 80px, -160px) rotateY(-32deg) rotateZ(-7deg) scale(0.76)',
      };
      CARD_IDS.forEach((id) => {
        const el = cards[id];
        if (!el) return;
        cardExitAnims.push(
          el.animate(
            [
              { opacity: 1 },
              { transform: exitVectors[id], opacity: 0 },
            ],
            { duration: 540, easing: 'cubic-bezier(0.4, 0, 0.2, 1)', fill: 'forwards' }
          )
        );
      });
    }

    architectStore.setState({ viewMode: 'workspace', isAutoPlaying: false });
    app.classList.add('is-workspace');

    if (window.innerWidth >= 1024 && this.els.workspaceChatDock && chatZone.parentElement !== this.els.workspaceChatDock) {
      this.els.workspaceChatDock.appendChild(chatZone);
    }

    const lastHero = heroHeader.getBoundingClientRect();
    const lastRight = workspaceRightShell.getBoundingClientRect();
    const lastChat = chatZone.getBoundingClientRect();

    const runFlip = (el, first, last, extraStartTransform = '') => {
      if (!el || !last.width || !last.height) return null;
      const dx = first.left + first.width / 2 - (last.left + last.width / 2);
      const dy = first.top + first.height / 2 - (last.top + last.height / 2);
      const sx = Math.max(0.25, Math.min(2.5, first.width / last.width));
      const sy = Math.max(0.25, Math.min(2.5, first.height / last.height));

      return el.animate(
        [
          {
            transform: `translate3d(${dx}px, ${dy}px, 0px) scale(${sx}, ${sy}) ${extraStartTransform}`,
            opacity: 0.85,
          },
          {
            transform: 'translate3d(0px, 0px, 0px) scale(1, 1) rotateY(0deg)',
            opacity: 1,
          },
        ],
        {
          duration,
          easing: FLIP_EASE,
        }
      );
    };

    const flipAnims = [
      runFlip(heroHeader, firstHero, lastHero),
      runFlip(workspaceRightShell, firstHouse, lastRight, this.prefersReducedMotion ? '' : 'rotateY(8deg)'),
      runFlip(chatZone, firstChat, lastChat),
      workspaceLeftShell?.animate(
        [
          { opacity: 0, transform: 'translate3d(-28px, 14px, 0px) scale(0.98)' },
          { opacity: 1, transform: 'translate3d(0px, 0px, 0px) scale(1)' },
        ],
        {
          delay: this.prefersReducedMotion ? 0 : 180,
          duration: this.prefersReducedMotion ? 260 : 820,
          easing: FLIP_EASE,
          fill: 'backwards',
        }
      ),
    ].filter(Boolean);

    await Promise.allSettled([...cardExitAnims, ...flipAnims].map((a) => a.finished));
    cardExitAnims.forEach((a) => a.cancel());
  }

  /**
   * Smooth FLIP return from Workspace back to Homepage.
   * ALWAYS resets homepage showcase to the default "Trang chính" image without persisting any prior selection.
   */
  async returnToHomeWithFLIP() {
    if (architectStore.getState().viewMode === 'home') {
      await this.resetToDefaultHero({ animate: true, resumeAuto: true });
      return;
    }

    const { app, heroHeader, houseShowcase, workspaceRightShell, chatZone } = this.els;
    const duration = this.prefersReducedMotion ? 280 : 960;

    const firstHero = heroHeader.getBoundingClientRect();
    const firstRight = workspaceRightShell.getBoundingClientRect();
    const firstChat = chatZone.getBoundingClientRect();

    // Reset immediately to "Trang chính" before revealing the homepage
    await this.resetToDefaultHero({ animate: false, resumeAuto: true });

    architectStore.setState({
      viewMode: 'home',
      isAutoPlaying: true,
      activeTopNav: 'chat',
      activeCategory: null,
      selectedTemplateId: null,
      currentIndex: 0,
    });
    app.classList.remove('is-workspace');

    if (this.els.spatialStage && chatZone.parentElement !== this.els.spatialStage) {
      if (this.els.suggestionsZone && this.els.suggestionsZone.parentElement === this.els.spatialStage) {
        this.els.spatialStage.insertBefore(chatZone, this.els.suggestionsZone);
      } else {
        this.els.spatialStage.appendChild(chatZone);
      }
    }

    const lastHero = heroHeader.getBoundingClientRect();
    const lastHouse = houseShowcase.getBoundingClientRect();
    const lastChat = chatZone.getBoundingClientRect();

    const runFlip = (el, first, last) => {
      if (!el || !last.width || !last.height) return null;
      const dx = first.left + first.width / 2 - (last.left + last.width / 2);
      const dy = first.top + first.height / 2 - (last.top + last.height / 2);
      const sx = Math.max(0.25, Math.min(2.5, first.width / last.width));
      const sy = Math.max(0.25, Math.min(2.5, first.height / last.height));

      return el.animate(
        [
          { transform: `translate3d(${dx}px, ${dy}px, 0px) scale(${sx}, ${sy})`, opacity: 0.9 },
          { transform: 'translate3d(0px, 0px, 0px) scale(1, 1)', opacity: 1 },
        ],
        { duration, easing: FLIP_EASE }
      );
    };

    const anims = [
      runFlip(heroHeader, firstHero, lastHero),
      runFlip(houseShowcase, firstRight, lastHouse),
      runFlip(chatZone, firstChat, lastChat),
    ].filter(Boolean);

    await Promise.allSettled(anims.map((a) => a.finished));
    this.syncAutoTimer();
  }
}
