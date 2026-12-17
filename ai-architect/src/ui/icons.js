/**
 * Crisp inline SVG icons matching the AI Architect reference visual system.
 */
export const ICONS = {
  brandLogo: `
    <svg viewBox="0 0 88 76" fill="none" aria-hidden="true" class="brand-svg">
      <defs>
        <linearGradient id="aiHouseStroke" x1="12" y1="8" x2="72" y2="66" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#F7F5F0" />
          <stop offset="56%" stop-color="#F4D9AE" />
          <stop offset="100%" stop-color="#D4C2AD" />
        </linearGradient>
        <linearGradient id="aiOrbitStroke" x1="8" y1="56" x2="80" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#F4D9AE" stop-opacity="0.96" />
          <stop offset="55%" stop-color="#F7F5F0" stop-opacity="0.82" />
          <stop offset="100%" stop-color="#B9D7EA" stop-opacity="0.72" />
        </linearGradient>
      </defs>
      <path d="M12 52.5C17 61 36 63.5 55.5 57.5C72.5 52.2 81.8 41.5 77.6 34C75.2 29.8 69.5 28.4 62.2 28.8" stroke="url(#aiOrbitStroke)" stroke-width="2.4" stroke-linecap="round" />
      <path d="M24 33.5L44 15L64 33.5V56C64 58.6 62 60.5 59.5 60.5H28.5C26 60.5 24 58.6 24 56V33.5Z" stroke="url(#aiHouseStroke)" stroke-width="3.6" stroke-linejoin="round" />
      <path d="M44 31L46.7 39.3L55 42L46.7 44.7L44 53L41.3 44.7L33 42L41.3 39.3L44 31Z" fill="#F7F5F0" />
    </svg>
  `,

  mediaGallery: `
    <svg viewBox="0 0 44 38" fill="none" aria-hidden="true" class="card-icon-svg">
      <rect x="2" y="2" width="40" height="34" rx="7" fill="#F7F5F0" fill-opacity="0.95" />
      <circle cx="13.5" cy="12.5" r="3" fill="#636D77" />
      <path d="M6 30L15.5 19.5L22.5 26.5L29 19L38 30H6Z" fill="#636D77" />
    </svg>
  `,

  floorplan2D: `
    <svg viewBox="0 0 74 74" fill="none" aria-hidden="true" class="card-icon-large">
      <rect x="9" y="9" width="56" height="56" rx="1.5" stroke="#F7F5F0" stroke-width="2.4" />
      <path d="M9 39H34M34 9V30M34 39V65M34 28H53M53 9V48M43 48H65" stroke="#F7F5F0" stroke-width="2.2" />
      <path d="M23 39V49M44 65V57M9 22H18" stroke="#F4D9AE" stroke-width="2" stroke-linecap="round" />
    </svg>
  `,

  designIdeas: `
    <svg viewBox="0 0 48 40" fill="none" aria-hidden="true" class="card-icon-svg">
      <rect x="2" y="2" width="44" height="36" rx="9" fill="#F7F5F0" fill-opacity="0.24" stroke="#F7F5F0" stroke-opacity="0.48" stroke-width="1.5" />
      <path d="M19 12.5L32.5 20L19 27.5V12.5Z" fill="#F7F5F0" />
    </svg>
  `,

  model3DCube: `
    <svg viewBox="0 0 76 74" fill="none" aria-hidden="true" class="card-icon-large">
      <polygon points="38,8 65,21 65,53 38,66 11,53 11,21" stroke="#F7F5F0" stroke-width="2.3" stroke-linejoin="round" />
      <path d="M11 21L38 34L65 21M38 34V66" stroke="#F7F5F0" stroke-width="2.1" stroke-linejoin="round" />
      <path d="M38 8V34M11 53L38 40L65 53" stroke="#F4D9AE" stroke-opacity="0.72" stroke-width="1.5" stroke-dasharray="3.5 3.5" />
    </svg>
  `,

  sparkles: `
    <svg viewBox="0 0 28 28" fill="none" aria-hidden="true" class="chat-sparkle-svg">
      <path d="M12.5 3L14.5 9.8L21.3 11.8L14.5 13.8L12.5 20.6L10.5 13.8L3.7 11.8L10.5 9.8L12.5 3Z" fill="#F7F5F0" />
      <path d="M21.5 16L22.5 19.2L25.7 20.2L22.5 21.2L21.5 24.4L20.5 21.2L17.3 20.2L20.5 19.2L21.5 16Z" fill="#F4D9AE" />
    </svg>
  `,

  uploadImage: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="18" height="16" rx="3" />
      <circle cx="8.5" cy="9.5" r="1.5" fill="currentColor" stroke="none" />
      <path d="M21 15.5L16 10.5L6.5 20" />
    </svg>
  `,

  uploadVideo: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <rect x="3" y="5" width="18" height="14" rx="3" />
      <polygon points="10,9.2 15.5,12 10,14.8" fill="currentColor" stroke="none" />
    </svg>
  `,

  mic: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3M8.5 21h7" />
    </svg>
  `,

  sendArrow: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  `,

  user: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <circle cx="12" cy="8" r="4" />
      <path d="M5 20c0-3.5 3.1-6 7-6s7 2.5 7 6" />
    </svg>
  `,

  menu: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" aria-hidden="true">
      <path d="M4 7h16M4 12h16M4 17h16" />
    </svg>
  `,

  close: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  `,

  chevronLeft: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M15 18l-6-6 6-6" />
    </svg>
  `,

  chevronRight: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M9 18l6-6-6-6" />
    </svg>
  `,

  futuristicNext: `
    <svg viewBox="0 0 36 36" fill="none" aria-hidden="true" class="orb-next-svg">
      <defs>
        <linearGradient id="orbChevGrad1" x1="6" y1="8" x2="18" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#FFFFFF" />
          <stop offset="48%" stop-color="#FCE8C3" />
          <stop offset="100%" stop-color="#D7B27A" />
        </linearGradient>
        <linearGradient id="orbChevGrad2" x1="16" y1="8" x2="30" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#FFFFFF" />
          <stop offset="42%" stop-color="#FFF0CE" />
          <stop offset="100%" stop-color="#E5BE82" />
        </linearGradient>
        <linearGradient id="orbChevDepth" x1="8" y1="10" x2="28" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#2A323B" stop-opacity="0.52" />
          <stop offset="100%" stop-color="#1E242B" stop-opacity="0.18" />
        </linearGradient>
      </defs>
      <!-- First 3D glowing chevron > -->
      <g class="orb-chev orb-chev-1">
        <path d="M9.6 10.8L17.4 18.8L9.6 26.8" stroke="url(#orbChevDepth)" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round" />
        <path d="M9 9.6L16.8 18L9 26.4" stroke="url(#orbChevGrad1)" stroke-width="3.1" stroke-linecap="round" stroke-linejoin="round" />
        <path d="M9.2 9.6L16.5 17.5" stroke="#FFFFFF" stroke-opacity="0.85" stroke-width="1.05" stroke-linecap="round" />
      </g>
      <!-- Second 3D glowing chevron > -->
      <g class="orb-chev orb-chev-2">
        <path d="M19.2 10.8L27 18.8L19.2 26.8" stroke="url(#orbChevDepth)" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round" />
        <path d="M18.6 9.6L26.4 18L18.6 26.4" stroke="url(#orbChevGrad2)" stroke-width="3.1" stroke-linecap="round" stroke-linejoin="round" />
        <path d="M18.8 9.6L26.1 17.5" stroke="#FFFFFF" stroke-opacity="0.95" stroke-width="1.1" stroke-linecap="round" />
      </g>
    </svg>
  `,

  suggestion(kind) {
    switch (kind) {
      case 'leaf':
        return `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 4C10 4 5 8 4 16c8-1 12-6 12-12Z"/><path d="M4 16l6-6"/></svg>`;
      case 'bed':
        return `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 15V7M17 15v-4a2 2 0 0 0-2-2H7v6M3 12h14"/><circle cx="5.5" cy="9.5" r="1.2"/></svg>`;
      case 'palette':
        return `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3a7 7 0 1 0 0 14h1.3a1.7 1.7 0 0 0 1.2-2.9 1.6 1.6 0 0 1 1.1-2.7H15a2 2 0 0 0 2-2A6.5 6.5 0 0 0 10 3Z"/><circle cx="7" cy="9.5" r="0.8" fill="currentColor"/><circle cx="10" cy="7" r="0.8" fill="currentColor"/><circle cx="13" cy="8.5" r="0.8" fill="currentColor"/></svg>`;
      case 'sun':
        return `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="10" cy="10" r="3.5"/><path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"/></svg>`;
      case 'roof':
        return `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 10.5L10 4l7.5 6.5M5 9.5V16h10V9.5"/></svg>`;
      default:
        return `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 9.5L10 4l6.5 5.5V16a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1V9.5Z"/><path d="M8 17v-4h4v4"/></svg>`;
    }
  },

  undo: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14L4 9l5-5"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/></svg>`,
  save: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2Z"/><path d="M17 21v-8H7v8M7 3v5h8"/></svg>`,
  download: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5M12 15V3"/></svg>`,
  layers: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 2 7 12 12 22 7 12 2"/><path d="M2 17l10 5 10-5M2 12l10 5 10-5"/></svg>`,
  check: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6L9 17l-5-5"/></svg>`,
  alert: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/></svg>`,
  coins: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="10" cy="7" rx="6" ry="3"/><path d="M4 7v6c0 1.66 2.69 3 6 3s6-1.34 6-3V7"/><path d="M16 11.2c2.3.5 4 1.5 4 2.8v4c0 1.66-2.69 3-6 3-2.4 0-4.4-.7-5.3-1.7"/></svg>`,
  fastForward: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 19 22 12 13 5 13 19"/><polygon points="2 19 11 12 2 5 2 19"/></svg>`,
  skip: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="5 4 15 12 5 20 5 4"/><line x1="19" y1="5" x2="19" y2="19"/></svg>`,
  play: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>`,
  rotate: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>`,
  ruler: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21.3 8.7L8.7 21.3a1 1 0 0 1-1.4 0l-4.6-4.6a1 1 0 0 1 0-1.4L15.3 2.7a1 1 0 0 1 1.4 0l4.6 4.6a1 1 0 0 1 0 1.4Z"/><path d="M7.5 10.5l2 2M10.5 7.5l2 2M13.5 4.5l2 2"/></svg>`,
  eye: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>`,
  shield: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="M9 12l2 2 4-4"/></svg>`,
  sync: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/></svg>`,
  doc: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/></svg>`,
  chatBubble: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
  grid: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/></svg>`,
  history: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>`,
  redo: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 14l5-5-5-5"/><path d="M4 20v-7a4 4 0 0 1 4-4h12"/></svg>`,
  walk: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="13" cy="4" r="2"/><path d="M9.5 21l2.2-6.2 2.8 2.7V21"/><path d="M8 11.5l2.6-3.4 3.4.6 2.2 3.3 2.3.5"/><path d="M11.7 14.8l-1.1-6.7"/><path d="M8 11.5L6.5 15"/></svg>`,
  orbit: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><ellipse cx="12" cy="12" rx="9" ry="4" transform="rotate(-24 12 12)"/><path d="M18 8l2.5 1-1 2.5"/></svg>`,
  zoomIn: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35M11 8v6M8 11h6"/></svg>`,
  zoomOut: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35M8 11h6"/></svg>`,
  hand: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 11V6a2 2 0 0 0-4 0v4M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8"/><path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15"/></svg>`,
  cursor: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3l14 7.5-6.2 1.8L11 19 5 3Z"/></svg>`,
  pen: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
  texture: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 12h18M12 3v18M3 7.5h9M12 16.5h9"/></svg>`,
  palette: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a9 9 0 1 0 0 18h1.5a2.2 2.2 0 0 0 1.6-3.7 2 2 0 0 1 1.4-3.4H18a3 3 0 0 0 3-3A8 8 0 0 0 12 3Z"/><circle cx="7.5" cy="11.5" r="1" fill="currentColor"/><circle cx="11.5" cy="8" r="1" fill="currentColor"/><circle cx="15.5" cy="9.5" r="1" fill="currentColor"/></svg>`,
  sun: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>`,
  scan: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><line x1="4" y1="12" x2="20" y2="12"/></svg>`,
  compare: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><line x1="12" y1="2" x2="12" y2="22"/><path d="M8 12l-2-2m2 2l-2 2M16 12l2-2m-2 2l2 2"/></svg>`,
  cube2d3d: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 21 7 21 17 12 22 3 17 3 7 12 2"/><path d="M3 7l9 5 9-5M12 12v10"/></svg>`,
  expand: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>`,
  compress: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 14h6v6M20 10h-6V4M14 10l7-7M10 14l-7 7"/></svg>`,
  fileDoc: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>`,
  paperclip: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21.44 11.05l-8.49 8.49a5.5 5.5 0 0 1-7.78-7.78l8.49-8.49a3.5 3.5 0 0 1 4.95 4.95l-8.49 8.49a1.5 1.5 0 0 1-2.12-2.12l7.78-7.78"/></svg>`,
  swatch: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="18" rx="2"/><path d="M10 7l6-3 5 11-6 3"/><path d="M13 15l7 1-2 5-8-1"/></svg>`,
  lock: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2.2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`,
};

