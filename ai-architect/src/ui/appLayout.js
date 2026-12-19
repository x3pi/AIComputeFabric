import { ICONS } from './icons.js';

const BACKDROP_PATH = '/assets/aistudio/Abstract_Gray-Blue_Waves_with_Warm_Glow_73c4591a.png';

/**
 * Renders the unified Spatial Glassmorphism application shell:
 * - Homepage view (exact reference proportions: 4 3D glass cards, large central house + split champagne ring, upward chat capsule)
 * - Workspace 10-Stage view (35% Left AI Chat / 65% Right Interactive 10-Stage Studio + Top Nav + Glowing 1/10 -> 10/10 Progress Bar)
 * Transitions smoothly via FLIP animation without page reload.
 */
export function mountHomepageLayout(rootEl) {
  rootEl.innerHTML = `
    <div class="spatial-app" id="spatial-app">
      <!-- User Uploaded Spatial Wave Backdrop -->
      <div class="spatial-backdrop" aria-hidden="true">
        <img
          src="${BACKDROP_PATH}"
          alt=""
          class="spatial-backdrop-img"
          fetchpriority="high"
          decoding="async"
        />
        <div class="spatial-ambient-tint"></div>
      </div>

      <!-- Minimal Floating Header (adapts cleanly into Workspace Top Nav) -->
      <header class="minimal-header">
        <a href="/" class="header-brand" aria-label="AI Architect Trang chủ">
          ${ICONS.brandLogo}
          <span>AI Architect</span>
        </a>

        <!-- Center Glass Navigation Pill (visible in Workspace mode) -->
        <nav class="ws-top-nav" id="ws-top-nav" aria-label="Điều hướng không gian làm việc">
          <button type="button" class="ws-nav-pill is-active" data-ws-nav="chat" aria-current="page">
            ${ICONS.chatBubble} <span>Chat thiết kế</span>
          </button>
          <button type="button" class="ws-nav-pill" data-ws-nav="templates">
            ${ICONS.grid} <span>Mẫu nhà</span>
          </button>
          <button type="button" class="ws-nav-pill" data-ws-nav="projects">
            ${ICONS.folder} <span>Dự án của tôi</span>
          </button>
          <button type="button" class="ws-nav-pill" data-ws-nav="versions">
            ${ICONS.history} <span>Phiên bản</span>
          </button>
          <button type="button" class="ws-nav-pill" data-ws-nav="account">
            ${ICONS.user} <span>Tài khoản</span>
          </button>
        </nav>

        <div class="header-actions">
          <button type="button" id="btn-enter-workspace" class="header-btn header-btn-home-only">
            ${ICONS.layers}
            <span>Mở Studio thiết kế</span>
          </button>
          <div class="ws-credit-pill" id="ws-credit-pill" title="Tín dụng thiết kế AI">
            ${ICONS.coins}
            <div class="ws-credit-copy">
              <span class="ws-credit-lbl">Số dư</span>
              <strong id="ws-credit-val">0 credit</strong>
            </div>
          </div>
          <button type="button" id="btn-auth" class="header-btn" aria-expanded="false">
            ${ICONS.user}
            <span>Đăng nhập</span>
          </button>
          <button type="button" id="btn-menu" class="header-btn header-btn-icon" aria-label="Mở menu mẫu nhà" aria-expanded="false">
            ${ICONS.menu}
          </button>
        </div>
      </header>

      <!-- Main Full-Viewport Spatial Composition -->
      <main class="spatial-stage">
        <!-- 1. Hero Logo & Title (FLIPs to top-left in workspace mode; click to return home) -->
        <section class="hero-header" id="hero-header" aria-label="AI Architect">
          <div class="hero-logo-wrap">${ICONS.brandLogo}</div>
          <div class="hero-text-group">
            <h1 class="hero-title">AI Architect</h1>
            <div class="hero-subtitle-line-wrap" id="hero-subtitle-wrap" data-mode="default" aria-live="polite">
              <span class="hero-deco-line hero-deco-line-left" aria-hidden="true"></span>
              <p class="hero-subtitle" id="hero-subtitle-text">Thiết kế ngôi nhà của bạn với AI</p>
              <span class="hero-deco-line hero-deco-line-right" aria-hidden="true"></span>
            </div>
          </div>
        </section>

        <!-- Workspace Left 35% Panel Header + Scrollable Conversation History -->
        <aside class="workspace-left-shell" id="workspace-left-shell" aria-label="Khung tư vấn AI Architect">
          <div class="ws-left-head">
            <span class="ws-live-dot" aria-hidden="true"></span>
            <div class="ws-left-head-copy">
              <strong id="ws-left-title">Nhà phố 3 tầng hiện đại</strong>
              <span id="ws-left-sub">Dự án #ARC-000128 · GĐ 01/10: Phân tích yêu cầu</span>
            </div>
            <button type="button" class="ws-icon-btn" data-save-version title="Lưu phương án hiện tại">
              ${ICONS.save}
            </button>
          </div>

          <section
            class="workspace-chat-history"
            id="workspace-chat-history"
            aria-label="Lịch sử hội thoại thiết kế"
            aria-live="polite"
          ></section>

          <!-- Dedicated Flex-Column Bottom Dock for Chat Input in Desktop Workspace (ZERO overlap!) -->
          <div class="ws-chat-dock" id="ws-chat-dock"></div>
        </aside>

        <!-- 2. Central Architecture Showcase + Next Orb (display: contents on desktop, flex row on mobile) -->
        <div class="home-house-stage" id="home-house-stage">
          <section class="house-showcase" id="house-showcase" aria-label="Trình diễn mẫu kiến trúc">
            <div class="champagne-ring champagne-ring-back" id="champagne-ring-back" aria-hidden="true">
              <div class="champagne-ring-glow"></div>
              <div class="champagne-ring-inner"></div>
            </div>

            <button
              type="button"
              id="house-trigger"
              class="house-interactive-trigger"
              aria-label="Chọn mẫu nhà đang hiển thị"
            >
              <div class="house-slot house-slot-current" id="house-slot-current"></div>
              <div class="house-slot house-slot-incoming" id="house-slot-incoming" aria-hidden="true"></div>
            </button>

            <div class="champagne-ring champagne-ring-front" id="champagne-ring-front" aria-hidden="true">
              <div class="champagne-ring-inner"></div>
            </div>
          </section>

          <!-- Futuristic 3D Circular Glass Next Button (elevated above glass cards so never obscured) -->
          <button
            type="button"
            id="btn-next-house-orb"
            class="house-next-orb"
            aria-label="Xem mẫu nhà tiếp theo"
          >
            <span class="house-next-orb-ring" aria-hidden="true"></span>
            <span class="house-next-orb-core" aria-hidden="true">
              ${ICONS.futuristicNext}
            </span>
          </button>
        </div>

        <!-- Right 65% Interactive 10-Stage Design Workspace -->
        <section class="workspace-right-shell" id="workspace-right-shell" aria-label="Không gian thiết kế 10 giai đoạn">
          <!-- Workspace Right Top Toolbar -->
          <div class="ws-right-topbar">
            <div class="ws-stage-badge" id="ws-stage-badge">
              <span class="ws-stage-num">01/10</span>
              <span class="ws-stage-title">Phân tích yêu cầu</span>
              <span class="ws-stage-tools">AI Agent</span>
            </div>

            <div class="ws-view-tabs" id="ws-view-tabs" role="tablist" aria-label="Chế độ xem">
              <button type="button" class="ws-view-tab" data-view-tab="image">Hình ảnh</button>
              <button type="button" class="ws-view-tab" data-view-tab="2d">2D</button>
              <button type="button" class="ws-view-tab is-active" data-view-tab="3d">3D</button>
              <button type="button" class="ws-view-tab" data-view-tab="docs">Tài liệu</button>
            </div>

            <div class="ws-right-tools">
              <button
                type="button"
                class="ws-design-chat-btn"
                id="btn-toggle-chat-drawer"
                data-toggle-chat-drawer
                title="Mở / đóng lịch sử hội thoại AI"
              >
                ${ICONS.chatBubble}
                <span>Lịch sử chat</span>
              </button>
              <button type="button" class="ws-icon-btn" data-ws-undo title="Hoàn tác thao tác gần nhất">
                ${ICONS.undo}
              </button>
              <button type="button" class="ws-icon-btn" data-ws-redo title="Làm lại thao tác vừa hoàn tác">
                ${ICONS.redo}
              </button>
              <button type="button" class="ws-icon-btn" data-save-version title="Lưu phiên bản thiết kế">
                ${ICONS.save}
              </button>
              <button
                type="button"
                class="ws-design-mode-btn"
                id="btn-toggle-design-mode"
                data-toggle-design-mode
                title="Phóng to không gian AI Design Studio"
              >
                ${ICONS.expand}
                <span>Design Mode</span>
              </button>
              <button
                type="button"
                class="ws-return-design-btn"
                id="btn-return-to-design"
                data-ws-nav="chat"
                hidden
                title="Quay lại giai đoạn thiết kế đang mở"
              >
                ← Quay lại thiết kế
              </button>
            </div>
          </div>

          <!-- Modular 3-Track Flow Rail (Each track can run independently or sequentially) -->
          <div class="ws-flow-tracks" id="ws-flow-tracks" aria-label="Luồng thiết kế 3 chặng độc lập"></div>

          <!-- Cross-stage sync warning banner -->
          <div class="ws-sync-banner" id="ws-sync-banner" hidden></div>

          <!-- Persistent Interactive 3D AI Design Studio Viewport (mounted once, never destroyed on tool clicks) -->
          <section class="studio-3d-shell" id="studio-3d-shell" aria-label="Không gian thiết kế 3D tương tác" hidden>
            <div class="studio-webgl-mount" id="studio-webgl-mount"></div>
            <div class="studio-openbim-mount" id="studio-openbim-mount" hidden></div>

            <!-- Transparent Direct Pen / Brush Annotation Layer -->
            <canvas class="studio-pen-canvas" id="studio-pen-canvas" aria-label="Lớp bút vẽ chỉnh sửa trực tiếp"></canvas>

            <!-- Before / After Comparison Split Overlay -->
            <div class="studio-compare-overlay" id="studio-compare-overlay" hidden>
              <div class="studio-compare-before-wrap" id="studio-compare-before-wrap">
                <img class="studio-compare-before-img" id="studio-compare-before-img" alt="Ảnh trước chỉnh sửa" />
                <span class="studio-compare-tag studio-compare-tag-before">Trước chỉnh sửa</span>
              </div>
              <span class="studio-compare-tag studio-compare-tag-after">Sau chỉnh sửa</span>
              <div class="studio-compare-divider" id="studio-compare-divider"></div>
              <input
                type="range"
                min="8"
                max="92"
                value="50"
                class="studio-compare-slider"
                id="studio-compare-slider"
                aria-label="Thanh trượt so sánh trước và sau chỉnh sửa"
              />
            </div>

            <!-- Top Floating HUD (Selected 3D part + Camera angle presets) -->
            <div class="studio-hud-top" id="studio-hud-top"></div>

            <!-- Stage 03 3D Financial Analysis HUD Overlay (SVG leader lines + 9 floating component callouts) -->
            <div class="studio-budget-hud" id="studio-budget-hud" hidden></div>

            <!-- Interactive 2-Point 3D Distance Measurement Overlay (labels + clear/exit controls) -->
            <div class="studio-measure-overlay" id="studio-measure-overlay" hidden></div>

            <!-- Game-Inspired Left & Right Floating Icon Rails -->
            <div class="studio-rails-layer" id="studio-rails-layer"></div>

            <!-- Collapsible Compact Floating Inspector Popover -->
            <div class="studio-popover-host" id="studio-popover-host"></div>

            <!-- Compact Stage-Specific Quick Controls Dock -->
            <div class="studio-stage-hud" id="studio-stage-hud"></div>

            <!-- Live 10-Step AI Build & Scan HUD Overlay (shown over live WebGL during AI construction) -->
            <div class="studio-build-hud" id="studio-build-hud" hidden></div>
          </section>

          <!-- Dynamic Stage 01..10 Content & Stage-Specific Panels -->
          <div class="ws-stage-content" id="ws-stage-content"></div>

          <!-- Bottom Glowing Champagne Progress Line (1/10 -> 10/10) -->
          <div class="stage-progress-bar" id="stage-progress-bar" aria-label="Tiến trình 10 giai đoạn thiết kế"></div>
        </section>

        <!-- 3. Four Floating Spatial Glass Cards (Homepage) -->
        <div class="glass-cards-layer" id="glass-cards-layer">
          <div class="glass-card-anchor" data-card="media">
            <button type="button" class="glass-card glass-card-row" data-card-btn="media" aria-expanded="false">
              ${ICONS.mediaGallery}
              <span class="glass-card-label">Ảnh / Video<br />tham khảo</span>
            </button>
            <div class="card-popover" data-popover="media" hidden></div>
          </div>

          <div class="glass-card-anchor" data-card="blueprint2d">
            <button type="button" class="glass-card glass-card-col" data-card-btn="blueprint2d" aria-expanded="false">
              ${ICONS.floorplan2D}
              <span class="glass-card-label">Bản vẽ 2D</span>
            </button>
            <div class="card-popover" data-popover="blueprint2d" hidden></div>
          </div>

          <div class="glass-card-anchor" data-card="ideas">
            <button type="button" class="glass-card glass-card-row" data-card-btn="ideas" aria-expanded="false">
              ${ICONS.designIdeas}
              <span class="glass-card-label">Ý tưởng<br />thiết kế</span>
            </button>
            <div class="card-popover" data-popover="ideas" hidden></div>
          </div>

          <div class="glass-card-anchor" data-card="model3d">
            <button type="button" class="glass-card glass-card-col" data-card-btn="model3d" aria-expanded="false">
              ${ICONS.model3DCube}
              <span class="glass-card-label">Mô hình 3D</span>
            </button>
            <div class="card-popover" data-popover="model3d" hidden></div>
          </div>
        </div>

        <!-- 4. Fixed Horizontal Main AI Chat Input (anchored by bottom edge to expand upward) -->
        <section class="chat-zone" id="chat-zone" aria-label="Mô tả ngôi nhà mong muốn">
          <div class="chat-capsule" id="chat-capsule">
            <div class="chat-context-bar" id="chat-context-bar"></div>

            <div class="chat-main-row">
              <textarea
                id="chat-textarea"
                class="chat-textarea"
                rows="1"
                enterkeyhint="send"
                placeholder="Mô tả ý tưởng, đổi chất liệu/kiểu dáng hoặc thả ảnh / bản vẽ 2D (DXF)..."
                aria-label="Mô tả ngôi nhà hoặc nhập lệnh LLM thiết kế"
              ></textarea>

              <div class="chat-right-actions">
                <input type="file" id="input-upload-image" accept="image/*" multiple hidden />
                <input type="file" id="input-upload-video" accept="video/*,image/*" multiple hidden />
                <input type="file" id="input-upload-material" accept="image/*" hidden />
                <input type="file" id="input-upload-doc" accept=".pdf,.dxf,.dwg,.ifc,.txt,.doc,.docx,image/*" multiple hidden />
                <input type="file" id="input-upload-2d-drawing" accept=".dxf,.dwg,.pdf,image/*" hidden />

                <button type="button" id="btn-upload-image" class="chat-tool-btn" data-tool="image" aria-label="Tải hình ảnh" title="Tải hình ảnh">
                  ${ICONS.uploadImage}
                </button>
                <button type="button" id="btn-upload-doc" class="chat-tool-btn" data-tool="doc" aria-label="Đính kèm file" title="Đính kèm file">
                  ${ICONS.paperclip}
                </button>
                <button type="button" id="btn-voice-input" class="chat-tool-btn" data-tool="voice" aria-label="Nhập giọng nói" title="Nhập giọng nói">
                  ${ICONS.mic}
                </button>
                <button type="button" id="btn-send-prompt" class="chat-send-btn" aria-label="Gửi" title="Gửi">
                  ${ICONS.sendArrow}
                </button>
              </div>
            </div>

            <div class="chat-drop-overlay">Thả hình ảnh hoặc video tham khảo vào đây</div>
          </div>
          <div class="chat-footer-bar" id="chat-footer-bar">
            <button
              type="button"
              class="chat-credit-badge"
              id="chat-credit-badge"
              title="Số dư tín dụng thiết kế AI (1 tín dụng = 500đ)"
            >
              ${ICONS.coins}
              <span id="chat-credit-badge-text">0 credit</span>
            </button>
            <p class="chat-notice" id="chat-notice" role="status" aria-live="polite"></p>
          </div>
        </section>

        <!-- 5. Quick Suggestions Row (Homepage) -->
        <div class="suggestions-zone" id="suggestions-zone" aria-label="Gợi ý nhanh"></div>
      </main>

      <!-- Transparent Credit Confirmation Modal -->
      <div class="ws-modal-backdrop" id="ws-credit-modal" hidden></div>

      <!-- Stage 10 Document Preview Modal -->
      <div class="ws-modal-backdrop" id="ws-doc-preview-modal" hidden></div>

      <!-- Minimal Auth Panel -->
      <div class="floating-panel" id="panel-auth" hidden>
        <div class="popover-head">
          <span class="popover-title">Đăng nhập</span>
          <button type="button" class="popover-close" data-close-panels aria-label="Đóng">${ICONS.close}</button>
        </div>
        <p style="margin:0 0 12px;font-size:12.5px;line-height:1.5;color:rgba(247,245,240,0.82)">
          Lưu bản nháp kiến trúc và đồng bộ hồ sơ thiết kế 10 giai đoạn của bạn.
        </p>
        <form id="auth-form">
          <input type="email" id="auth-email" class="auth-input" placeholder="email@cuaban.vn" required />
          <button type="submit" class="auth-submit">Tiếp tục với Email</button>
        </form>
        <p id="auth-status" style="margin:10px 0 0;font-size:12px;color:#F4D9AE"></p>
      </div>

      <!-- Minimal Menu Panel -->
      <aside class="floating-panel" id="panel-menu" hidden aria-label="Danh sách mẫu kiến trúc"></aside>

      <!-- Toast Notification -->
      <div class="draft-toast" id="draft-toast" role="status" aria-live="polite" hidden></div>
    </div>
  `;

  return {
    app: rootEl.querySelector('#spatial-app'),
    spatialStage: rootEl.querySelector('.spatial-stage'),
    headerBrand: rootEl.querySelector('.header-brand'),
    heroHeader: rootEl.querySelector('#hero-header'),
    workspaceTopNav: rootEl.querySelector('#ws-top-nav'),
    workspaceCreditVal: rootEl.querySelector('#ws-credit-val'),
    workspaceLeftShell: rootEl.querySelector('#workspace-left-shell'),
    workspaceLeftHeaderTitle: rootEl.querySelector('#ws-left-title'),
    workspaceLeftHeaderSub: rootEl.querySelector('#ws-left-sub'),
    workspaceChatHistory: rootEl.querySelector('#workspace-chat-history'),
    workspaceChatDock: rootEl.querySelector('#ws-chat-dock'),
    workspaceRightShell: rootEl.querySelector('#workspace-right-shell'),
    wsStageBadge: rootEl.querySelector('#ws-stage-badge'),
    wsViewTabs: rootEl.querySelector('#ws-view-tabs'),
    wsFlowTracks: rootEl.querySelector('#ws-flow-tracks'),
    wsSyncBanner: rootEl.querySelector('#ws-sync-banner'),
    wsStageContent: rootEl.querySelector('#ws-stage-content'),
    stageProgressBar: rootEl.querySelector('#stage-progress-bar'),
    wsCreditModal: rootEl.querySelector('#ws-credit-modal'),
    wsDocPreviewModal: rootEl.querySelector('#ws-doc-preview-modal'),
    btnToggleDesignMode: rootEl.querySelector('#btn-toggle-design-mode'),
    btnToggleChatDrawer: rootEl.querySelector('#btn-toggle-chat-drawer'),
    btnReturnToDesign: rootEl.querySelector('#btn-return-to-design'),
    wsRightTools: rootEl.querySelector('.ws-right-tools'),
    studio3DShell: rootEl.querySelector('#studio-3d-shell'),
    studioWebglMount: rootEl.querySelector('#studio-webgl-mount'),
    studioOpenBimMount: rootEl.querySelector('#studio-openbim-mount'),
    studioPenCanvas: rootEl.querySelector('#studio-pen-canvas'),
    studioCompareOverlay: rootEl.querySelector('#studio-compare-overlay'),
    studioCompareBeforeWrap: rootEl.querySelector('#studio-compare-before-wrap'),
    studioCompareBeforeImg: rootEl.querySelector('#studio-compare-before-img'),
    studioCompareDivider: rootEl.querySelector('#studio-compare-divider'),
    studioCompareSlider: rootEl.querySelector('#studio-compare-slider'),
    studioHudTop: rootEl.querySelector('#studio-hud-top'),
    studioBudgetHud: rootEl.querySelector('#studio-budget-hud'),
    studioMeasureOverlay: rootEl.querySelector('#studio-measure-overlay'),
    studioRailsLayer: rootEl.querySelector('#studio-rails-layer'),
    studioPopoverHost: rootEl.querySelector('#studio-popover-host'),
    studioStageHud: rootEl.querySelector('#studio-stage-hud'),
    studioBuildHud: rootEl.querySelector('#studio-build-hud'),
    houseShowcase: rootEl.querySelector('#house-showcase'),
    houseTrigger: rootEl.querySelector('#house-trigger'),
    houseCurrentSlot: rootEl.querySelector('#house-slot-current'),
    houseIncomingSlot: rootEl.querySelector('#house-slot-incoming'),
    champagneRings: [
      rootEl.querySelector('#champagne-ring-back'),
      rootEl.querySelector('#champagne-ring-front'),
    ].filter(Boolean),
    heroSubtitleWrap: rootEl.querySelector('#hero-subtitle-wrap'),
    heroSubtitleText: rootEl.querySelector('#hero-subtitle-text'),
    btnNextHouseOrb: rootEl.querySelector('#btn-next-house-orb'),
    houseCaptionBar: null,
    btnPrevHouse: null,
    btnNextHouse: null,
    btnHouseName: null,
    btnClearCategory: null,
    houseNameText: null,
    houseIndexText: null,
    cardsLayer: rootEl.querySelector('#glass-cards-layer'),
    cards: {
      media: rootEl.querySelector('[data-card-btn="media"]'),
      blueprint2d: rootEl.querySelector('[data-card-btn="blueprint2d"]'),
      ideas: rootEl.querySelector('[data-card-btn="ideas"]'),
      model3d: rootEl.querySelector('[data-card-btn="model3d"]'),
    },
    cardAnchors: {
      media: rootEl.querySelector('.glass-card-anchor[data-card="media"]'),
      blueprint2d: rootEl.querySelector('.glass-card-anchor[data-card="blueprint2d"]'),
      ideas: rootEl.querySelector('.glass-card-anchor[data-card="ideas"]'),
      model3d: rootEl.querySelector('.glass-card-anchor[data-card="model3d"]'),
    },
    cardPopovers: {
      media: rootEl.querySelector('[data-popover="media"]'),
      blueprint2d: rootEl.querySelector('[data-popover="blueprint2d"]'),
      ideas: rootEl.querySelector('[data-popover="ideas"]'),
      model3d: rootEl.querySelector('[data-popover="model3d"]'),
    },
    chatZone: rootEl.querySelector('#chat-zone'),
    chatCapsule: rootEl.querySelector('#chat-capsule'),
    chatContextBar: rootEl.querySelector('#chat-context-bar'),
    chatTextarea: rootEl.querySelector('#chat-textarea'),
    chatNotice: rootEl.querySelector('#chat-notice'),
    chatCreditBadge: rootEl.querySelector('#chat-credit-badge'),
    chatCreditBadgeText: rootEl.querySelector('#chat-credit-badge-text'),
    inputUploadImage: rootEl.querySelector('#input-upload-image'),
    inputUploadVideo: rootEl.querySelector('#input-upload-video'),
    inputUploadMaterial: rootEl.querySelector('#input-upload-material'),
    inputUploadDoc: rootEl.querySelector('#input-upload-doc'),
    inputUpload2DDrawing: rootEl.querySelector('#input-upload-2d-drawing'),
    btnUploadImage: rootEl.querySelector('#btn-upload-image'),
    btnUploadVideo: rootEl.querySelector('#btn-upload-video'),
    btnUploadMaterial: rootEl.querySelector('#btn-upload-material'),
    btnUploadDoc: rootEl.querySelector('#btn-upload-doc'),
    btnVoiceInput: rootEl.querySelector('#btn-voice-input'),
    btnSendPrompt: rootEl.querySelector('#btn-send-prompt'),
    suggestionsZone: rootEl.querySelector('#suggestions-zone'),
    btnAuth: rootEl.querySelector('#btn-auth'),
    btnMenu: rootEl.querySelector('#btn-menu'),
    panelAuth: rootEl.querySelector('#panel-auth'),
    panelMenu: rootEl.querySelector('#panel-menu'),
    authForm: rootEl.querySelector('#auth-form'),
    authEmail: rootEl.querySelector('#auth-email'),
    authStatus: rootEl.querySelector('#auth-status'),
    draftToast: rootEl.querySelector('#draft-toast'),
  };
}
