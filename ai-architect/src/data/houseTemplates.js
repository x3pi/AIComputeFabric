/**
 * Homepage architectural showcase assets & house categories.
 * Uses all 11 user-provided transparent PNG house renders directly without modification.
 *
 * - DEFAULT_HOME_HERO ("Trang chính") is the mandatory default homepage hero visual
 *   and is NOT a selectable house category item.
 * - HOUSE_TEMPLATES contains the 10 selectable house types shown in the showcase cycle
 *   after "Trang chính", as well as in category menus and collections.
 */

export const DEFAULT_HOME_HERO = {
  id: 'trang-chinh',
  name: 'Trang chính',
  isDefaultHero: true,
  categoryId: null,
  categories: [],
  style: 'AI Architect',
  image: '/assets/houses/trang_chinh.png',
  imageWebp: '/assets/houses/trang_chinh.png',
  imageWebpSmall: '/assets/houses/thumbs/trang_chinh.webp',
  imageFallback: '/assets/houses/trang_chinh.png',
  shortPrompt: '',
  suggestedPrompt: 'Thiết kế ngôi nhà hiện đại thoáng sáng, kết hợp gỗ ấm và kính lớn, sân vườn xanh mát',
  ambientGlow: 'rgba(244, 217, 174, 0.30)',
  ringColor: '#F4D9AE',
  layoutPresetIndex: 0,
  quickSuggestions: [
    { label: 'Nhà phố', prompt: 'nhà phố hiện đại 3 tầng', categoryId: 'nha-pho', icon: 'home' },
    { label: 'Nhà cấp 4', prompt: 'nhà cấp 4 mái ngói thoáng mát', categoryId: 'nha-cap-4', icon: 'roof' },
    { label: 'Nhà vườn', prompt: 'nhà vườn thoáng mát nhiều cây xanh', categoryId: 'nha-vuon', icon: 'leaf' },
    { label: 'Biệt thự', prompt: 'biệt thự hiện đại có hồ bơi', categoryId: 'biet-thu', icon: 'sun' },
  ],
};

export const HOUSE_CATEGORIES = [
  { id: 'nha-pho', label: 'Nhà phố', shortPrompt: 'nhà phố hiện đại thoáng sáng' },
  { id: 'nha-container', label: 'Nhà container', shortPrompt: 'nhà container hiện đại có hiên gỗ' },
  { id: 'nha-cap-4', label: 'Nhà cấp 4', shortPrompt: 'nhà cấp 4 mái ngói ấm cúng' },
  { id: 'nha-tien-che', label: 'Nhà tiền chế', shortPrompt: 'nhà tiền chế khung thép hiện đại' },
  { id: 'nha-tro', label: 'Nhà trọ', shortPrompt: 'dãy nhà trọ hiện đại tiện nghi' },
  { id: 'nha-vuon', label: 'Nhà vườn', shortPrompt: 'nhà vườn thoáng mát nhiều cây xanh' },
  { id: 'shophouse', label: 'Shophouse', shortPrompt: 'shophouse thương mại mặt tiền hiện đại' },
  { id: 'nha-pho-lien-ke', label: 'Nhà phố liền kề', shortPrompt: 'nhà phố liền kề đồng bộ hiện đại' },
  { id: 'biet-thu', label: 'Biệt thự', shortPrompt: 'biệt thự hiện đại sang trọng có hồ bơi' },
  { id: 'can-ho-dich-vu', label: 'Căn hộ dịch vụ', shortPrompt: 'căn hộ dịch vụ nhiều ban công xanh' },
];

export const HOUSE_TEMPLATES = [
  {
    id: 'nha-pho',
    name: 'Nhà phố',
    categoryId: 'nha-pho',
    categories: ['nha-pho'],
    style: 'Modern Townhouse',
    image: '/assets/houses/nha_pho.png',
    imageWebp: '/assets/houses/nha_pho.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_pho.webp',
    imageFallback: '/assets/houses/nha_pho.png',
    shortPrompt: 'nhà phố 3 tầng hiện đại, ban công kính xanh và trần gỗ ấm',
    suggestedPrompt:
      'Nhà phố 3 tầng hiện đại, mặt tiền kính lớn, ban công trồng cây xanh và trần ốp gỗ ấm áp',
    ambientGlow: 'rgba(240, 214, 170, 0.30)',
    ringColor: '#F2D6A8',
    layoutPresetIndex: 1,
    quickSuggestions: [
      { label: 'Nhà phố', prompt: 'nhà phố 3 tầng mặt tiền hiện đại', categoryId: 'nha-pho', icon: 'home' },
      { label: 'Nhà phố liền kề', prompt: 'nhà phố liền kề hiện đại', categoryId: 'nha-pho-lien-ke', icon: 'roof' },
      { label: 'Shophouse', prompt: 'shophouse kết hợp kinh doanh', categoryId: 'shophouse', icon: 'sun' },
      { label: '3 phòng ngủ', prompt: '3 phòng ngủ và ban công xanh', icon: 'bed' },
    ],
  },
  {
    id: 'nha-container',
    name: 'Nhà container',
    categoryId: 'nha-container',
    categories: ['nha-container'],
    style: 'Modern Container Home',
    image: '/assets/houses/nha_container.png',
    imageWebp: '/assets/houses/nha_container.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_container.webp',
    imageFallback: '/assets/houses/nha_container.png',
    shortPrompt: 'nhà container hiện đại màu ghi than, hiên trần gỗ và cửa kính mở rộng',
    suggestedPrompt:
      'Nhà container hiện đại màu ghi than kết hợp hiên trần gỗ ấm, cửa kính lớn mở ra sân vườn xanh',
    ambientGlow: 'rgba(236, 212, 174, 0.28)',
    ringColor: '#EED3A8',
    layoutPresetIndex: 2,
    quickSuggestions: [
      { label: 'Nhà container', prompt: 'nhà container hiện đại tiết kiệm chi phí', categoryId: 'nha-container', icon: 'home' },
      { label: 'Nhà tiền chế', prompt: 'nhà tiền chế lắp ghép nhanh', categoryId: 'nha-tien-che', icon: 'roof' },
      { label: 'Nhà vườn', prompt: 'sân vườn thoáng mát nhiều cây xanh', categoryId: 'nha-vuon', icon: 'leaf' },
      { label: 'Tông ấm hiện đại', prompt: 'trần gỗ ấm và đèn hắt ngoại thất', icon: 'palette' },
    ],
  },
  {
    id: 'nha-cap-4',
    name: 'Nhà cấp 4',
    categoryId: 'nha-cap-4',
    categories: ['nha-cap-4'],
    style: 'Single-Story Tiled House',
    image: '/assets/houses/nha_cap_4.png',
    imageWebp: '/assets/houses/nha_cap_4.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_cap_4.webp',
    imageFallback: '/assets/houses/nha_cap_4.png',
    shortPrompt: 'nhà cấp 4 mái ngói truyền thống kết hợp sân vườn rộng thoáng',
    suggestedPrompt:
      'Nhà cấp 4 mái ngói thanh lịch, hiên nhà rộng rãi, 2 phòng ngủ thoáng mát và sân vườn cây xanh',
    ambientGlow: 'rgba(244, 217, 174, 0.30)',
    ringColor: '#F4D9AE',
    layoutPresetIndex: 3,
    quickSuggestions: [
      { label: 'Nhà cấp 4', prompt: 'nhà cấp 4 mái ngói hiện đại', categoryId: 'nha-cap-4', icon: 'home' },
      { label: 'Nhà vườn', prompt: 'nhà vườn thoáng mát 1 tầng', categoryId: 'nha-vuon', icon: 'leaf' },
      { label: 'Biệt thự', prompt: 'biệt thự hiện đại sang trọng', categoryId: 'biet-thu', icon: 'sun' },
      { label: '2 phòng ngủ', prompt: '2 phòng ngủ tiện nghi', icon: 'bed' },
    ],
  },
  {
    id: 'nha-tien-che',
    name: 'Nhà tiền chế',
    categoryId: 'nha-tien-che',
    categories: ['nha-tien-che'],
    style: 'Prefabricated Steel House',
    image: '/assets/houses/nha_tien_che.png',
    imageWebp: '/assets/houses/nha_tien_che.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_tien_che.webp',
    imageFallback: '/assets/houses/nha_tien_che.png',
    shortPrompt: 'nhà tiền chế mái dốc tối giản, tường sáng và cửa kính toàn cảnh',
    suggestedPrompt:
      'Nhà tiền chế khung thép mái dốc tối giản, mặt tiền trắng sáng, cửa kính lớn và sân cỏ xanh mát',
    ambientGlow: 'rgba(242, 222, 190, 0.28)',
    ringColor: '#F1DAB6',
    layoutPresetIndex: 0,
    quickSuggestions: [
      { label: 'Nhà tiền chế', prompt: 'nhà tiền chế hiện đại thi công nhanh', categoryId: 'nha-tien-che', icon: 'roof' },
      { label: 'Nhà container', prompt: 'nhà container nghỉ dưỡng', categoryId: 'nha-container', icon: 'home' },
      { label: 'Nhà cấp 4', prompt: 'nhà cấp 4 tối giản', categoryId: 'nha-cap-4', icon: 'leaf' },
      { label: 'Tông trắng sáng', prompt: 'tông trắng sáng tối giản tinh gọn', icon: 'palette' },
    ],
  },
  {
    id: 'nha-tro',
    name: 'Nhà trọ',
    categoryId: 'nha-tro',
    categories: ['nha-tro'],
    style: 'Boarding Room Complex',
    image: '/assets/houses/nha_tro.png',
    imageWebp: '/assets/houses/nha_tro.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_tro.webp',
    imageFallback: '/assets/houses/nha_tro.png',
    shortPrompt: 'dãy nhà trọ hiện đại sạch đẹp, bố trí khoa học và lối đi thông thoáng',
    suggestedPrompt:
      'Dãy nhà trọ 1 tầng hiện đại thiết kế sạch sẽ, hành lang rộng, tối ưu diện tích và thông thoáng tự nhiên',
    ambientGlow: 'rgba(238, 214, 176, 0.28)',
    ringColor: '#EED4AA',
    layoutPresetIndex: 1,
    quickSuggestions: [
      { label: 'Nhà trọ', prompt: 'dãy nhà trọ tối ưu công năng cho thuê', categoryId: 'nha-tro', icon: 'home' },
      { label: 'Căn hộ dịch vụ', prompt: 'căn hộ dịch vụ cho thuê cao cấp', categoryId: 'can-ho-dich-vu', icon: 'roof' },
      { label: 'Nhà tiền chế', prompt: 'nhà tiền chế tiết kiệm chi phí', categoryId: 'nha-tien-che', icon: 'sun' },
      { label: 'Tối ưu chi phí', prompt: 'vật liệu bền đẹp, tối ưu chi phí đầu tư', icon: 'palette' },
    ],
  },
  {
    id: 'nha-vuon',
    name: 'Nhà vườn',
    categoryId: 'nha-vuon',
    categories: ['nha-vuon'],
    style: 'Modern Garden Residence',
    image: '/assets/houses/nha_vuon.png',
    imageWebp: '/assets/houses/nha_vuon.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_vuon.webp',
    imageFallback: '/assets/houses/nha_vuon.png',
    shortPrompt: 'nhà vườn 1 tầng trải rộng, tiểu cảnh hồ cá và giàn cây xanh mát',
    suggestedPrompt:
      'Nhà vườn hiện đại hòa mình vào thiên nhiên, giàn cây xanh, hồ tiểu cảnh trước hiên và cửa kính mở thoáng',
    ambientGlow: 'rgba(234, 210, 172, 0.30)',
    ringColor: '#F1D6AA',
    layoutPresetIndex: 2,
    quickSuggestions: [
      { label: 'Nhà vườn', prompt: 'nhà vườn thoáng mát có tiểu cảnh nước', categoryId: 'nha-vuon', icon: 'leaf' },
      { label: 'Nhà cấp 4', prompt: 'nhà cấp 4 sân vườn rộng', categoryId: 'nha-cap-4', icon: 'home' },
      { label: 'Biệt thự', prompt: 'biệt thự sân vườn sang trọng', categoryId: 'biet-thu', icon: 'sun' },
      { label: 'Không gian mở', prompt: 'hiên rộng và cửa kính nhìn ra vườn', icon: 'palette' },
    ],
  },
  {
    id: 'shophouse',
    name: 'Shophouse',
    categoryId: 'shophouse',
    categories: ['shophouse'],
    style: 'Commercial Shophouse',
    image: '/assets/houses/shophouse.png',
    imageWebp: '/assets/houses/shophouse.png',
    imageWebpSmall: '/assets/houses/thumbs/shophouse.webp',
    imageFallback: '/assets/houses/shophouse.png',
    shortPrompt: 'shophouse thương mại hiện đại, tầng trệt kính rộng tối ưu kinh doanh',
    suggestedPrompt:
      'Shophouse hiện đại kết hợp kinh doanh tầng trệt và không gian ở phía trên, mặt tiền kính nổi bật',
    ambientGlow: 'rgba(244, 217, 174, 0.31)',
    ringColor: '#F4D9AE',
    layoutPresetIndex: 3,
    quickSuggestions: [
      { label: 'Shophouse', prompt: 'shophouse kinh doanh mặt tiền kính lớn', categoryId: 'shophouse', icon: 'home' },
      { label: 'Nhà phố liền kề', prompt: 'nhà phố liền kề đồng bộ', categoryId: 'nha-pho-lien-ke', icon: 'roof' },
      { label: 'Nhà phố', prompt: 'nhà phố hiện đại', categoryId: 'nha-pho', icon: 'sun' },
      { label: 'Mặt tiền thương mại', prompt: 'biển hiệu tinh tế và mái hiên hiện đại', icon: 'palette' },
    ],
  },
  {
    id: 'nha-pho-lien-ke',
    name: 'Nhà phố liền kề',
    categoryId: 'nha-pho-lien-ke',
    categories: ['nha-pho-lien-ke'],
    style: 'Terraced Rowhouses',
    image: '/assets/houses/nha_pho_lien_ke.png',
    imageWebp: '/assets/houses/nha_pho_lien_ke.png',
    imageWebpSmall: '/assets/houses/thumbs/nha_pho_lien_ke.webp',
    imageFallback: '/assets/houses/nha_pho_lien_ke.png',
    shortPrompt: 'nhà phố liền kề thiết kế đồng bộ, kiến trúc hiện đại thanh lịch',
    suggestedPrompt:
      'Dãy nhà phố liền kề kiến trúc đồng bộ hiện đại, ban công rộng, cảnh quan xanh và ánh sáng hài hòa',
    ambientGlow: 'rgba(240, 216, 178, 0.30)',
    ringColor: '#F2D8AE',
    layoutPresetIndex: 0,
    quickSuggestions: [
      { label: 'Nhà phố liền kề', prompt: 'nhà phố liền kề hiện đại đồng bộ', categoryId: 'nha-pho-lien-ke', icon: 'home' },
      { label: 'Nhà phố', prompt: 'nhà phố 3 tầng hiện đại', categoryId: 'nha-pho', icon: 'roof' },
      { label: 'Shophouse', prompt: 'shophouse thương mại', categoryId: 'shophouse', icon: 'sun' },
      { label: '3 phòng ngủ', prompt: '3 phòng ngủ và sân trước tiện nghi', icon: 'bed' },
    ],
  },
  {
    id: 'biet-thu',
    name: 'Biệt thự',
    categoryId: 'biet-thu',
    categories: ['biet-thu'],
    style: 'Luxury Modern Villa',
    image: '/assets/houses/biet_thu.png',
    imageWebp: '/assets/houses/biet_thu.png',
    imageWebpSmall: '/assets/houses/thumbs/biet_thu.webp',
    imageFallback: '/assets/houses/biet_thu.png',
    shortPrompt: 'biệt thự hiện đại 2 tầng, hồ bơi riêng, đá ốp sang trọng và kính toàn cảnh',
    suggestedPrompt:
      'Biệt thự hiện đại 2 tầng sang trọng với hồ bơi riêng, sảnh kính thông tầng, đá tự nhiên và sân vườn cảnh quan',
    ambientGlow: 'rgba(244, 219, 178, 0.34)',
    ringColor: '#F5DDB4',
    layoutPresetIndex: 1,
    quickSuggestions: [
      { label: 'Biệt thự', prompt: 'biệt thự hiện đại 2 tầng có hồ bơi', categoryId: 'biet-thu', icon: 'sun' },
      { label: 'Nhà vườn', prompt: 'nhà vườn thoáng mát', categoryId: 'nha-vuon', icon: 'leaf' },
      { label: 'Nhà phố', prompt: 'nhà phố hiện đại', categoryId: 'nha-pho', icon: 'home' },
      { label: '4 phòng ngủ', prompt: '4 phòng ngủ và phòng khách thông tầng', icon: 'bed' },
    ],
  },
  {
    id: 'can-ho-dich-vu',
    name: 'Căn hộ dịch vụ',
    categoryId: 'can-ho-dich-vu',
    categories: ['can-ho-dich-vu'],
    style: 'Serviced Apartment Building',
    image: '/assets/houses/can_ho_dich_vu.png',
    imageWebp: '/assets/houses/can_ho_dich_vu.png',
    imageWebpSmall: '/assets/houses/thumbs/can_ho_dich_vu.webp',
    imageFallback: '/assets/houses/can_ho_dich_vu.png',
    shortPrompt: 'căn hộ dịch vụ 3 tầng hiện đại, nhiều ban công kính và sảnh đón sang trọng',
    suggestedPrompt:
      'Tòa căn hộ dịch vụ 3 tầng hiện đại, sảnh lễ tân kính lớn, ban công trồng cây xanh và lam gỗ mặt tiền',
    ambientGlow: 'rgba(242, 218, 180, 0.31)',
    ringColor: '#F3D9B0',
    layoutPresetIndex: 2,
    quickSuggestions: [
      { label: 'Căn hộ dịch vụ', prompt: 'căn hộ dịch vụ 3 tầng hiện đại cho thuê', categoryId: 'can-ho-dich-vu', icon: 'home' },
      { label: 'Nhà trọ', prompt: 'dãy nhà trọ hiện đại', categoryId: 'nha-tro', icon: 'roof' },
      { label: 'Shophouse', prompt: 'shophouse kết hợp cho thuê', categoryId: 'shophouse', icon: 'sun' },
      { label: 'Ban công xanh', prompt: 'mỗi căn có ban công kính và ánh sáng tự nhiên', icon: 'leaf' },
    ],
  },
];

/**
 * Full homepage showcase sequence when no category filter is active:
 * ALWAYS starts with DEFAULT_HOME_HERO ("Trang chính"), then cycles through
 * all 10 house types, and loops seamlessly back to "Trang chính".
 */
export const HOMEPAGE_SHOWCASE_SEQUENCE = [DEFAULT_HOME_HERO, ...HOUSE_TEMPLATES];

/**
 * Original full-bleed exterior renders preserved for internal Stage 02 workspace views
 * so internal project screens remain untouched.
 */
export const STAGE02_EXTERIOR_RENDERS = [
  {
    id: 'modern-bungalow',
    name: 'Nhà cấp 4 hiện đại',
    imageWebp: '/src/assets/images/arch_modern_bungalow_1796782575034.webp',
    imageWebpSmall: '/src/assets/images/arch_modern_bungalow_1796782575034_sm.webp',
  },
  {
    id: 'townhouse',
    name: 'Nhà phố 2 tầng',
    imageWebp: '/src/assets/images/arch_townhouse_two_story_1796782575645.webp',
    imageWebpSmall: '/src/assets/images/arch_townhouse_two_story_1796782575645_sm.webp',
  },
  {
    id: 'japanese-roof',
    name: 'Nhà mái Nhật',
    imageWebp: '/src/assets/images/arch_japanese_roof_1796782578123.webp',
    imageWebpSmall: '/src/assets/images/arch_japanese_roof_1796782578123_sm.webp',
  },
  {
    id: 'garden-house',
    name: 'Nhà vườn 1 tầng',
    imageWebp: '/src/assets/images/arch_garden_house_1796782576858.webp',
    imageWebpSmall: '/src/assets/images/arch_garden_house_1796782576858_sm.webp',
  },
  {
    id: 'modern-villa',
    name: 'Biệt thự hiện đại',
    imageWebp: '/src/assets/images/arch_modern_villa_1796782576898.webp',
    imageWebpSmall: '/src/assets/images/arch_modern_villa_1796782576898_sm.webp',
  },
  {
    id: 'resort-villa',
    name: 'Villa nghỉ dưỡng',
    imageWebp: '/src/assets/images/arch_resort_villa_1796782579983.webp',
    imageWebpSmall: '/src/assets/images/arch_resort_villa_1796782579983_sm.webp',
  },
];

export function getTemplatesByCategory(categoryId) {
  if (!categoryId) return HOMEPAGE_SHOWCASE_SEQUENCE;
  const filtered = HOUSE_TEMPLATES.filter((t) => t.categories?.includes(categoryId));
  return filtered.length > 0 ? filtered : HOMEPAGE_SHOWCASE_SEQUENCE;
}

export function getCategoryById(categoryId) {
  return HOUSE_CATEGORIES.find((c) => c.id === categoryId) || null;
}

/**
 * 4 distinct spatial resting configurations for the 4 floating glass cards.
 */
export const GLASS_CARD_LAYOUT_PRESETS = [
  {
    media:       { x: 0,   y: 0,   z: 20,  rx: 5,  ry: 16,  rz: -1.2, scale: 1.0,  opacity: 0.98 },
    blueprint2d: { x: 0,   y: 0,   z: 34,  rx: -4, ry: 14,  rz: 0.8,  scale: 1.02, opacity: 1.0  },
    ideas:       { x: 0,   y: 0,   z: 22,  rx: 5,  ry: -16, rz: 1.2,  scale: 1.0,  opacity: 0.98 },
    model3d:     { x: 0,   y: 0,   z: 34,  rx: -4, ry: -14, rz: -0.8, scale: 1.02, opacity: 1.0  },
  },
  {
    media:       { x: -12, y: -8,  z: 36,  rx: 4,  ry: 13,  rz: -1.6, scale: 1.03, opacity: 1.0  },
    blueprint2d: { x: 8,   y: 8,   z: 14,  rx: -5, ry: 17,  rz: 1.2,  scale: 0.97, opacity: 0.94 },
    ideas:       { x: 10,  y: 8,   z: 14,  rx: 6,  ry: -17, rz: 1.4,  scale: 0.97, opacity: 0.94 },
    model3d:     { x: -8,  y: -8,  z: 36,  rx: -3, ry: -13, rz: -1.2, scale: 1.03, opacity: 1.0  },
  },
  {
    media:       { x: 8,   y: 6,   z: 16,  rx: 6,  ry: 17,  rz: -0.8, scale: 0.97, opacity: 0.94 },
    blueprint2d: { x: -12, y: -6,  z: 38,  rx: -3, ry: 13,  rz: 1.4,  scale: 1.03, opacity: 1.0  },
    ideas:       { x: -10, y: -8,  z: 36,  rx: 4,  ry: -13, rz: 0.8,  scale: 1.03, opacity: 1.0  },
    model3d:     { x: 10,  y: 8,   z: 16,  rx: -5, ry: -17, rz: -1.4, scale: 0.97, opacity: 0.94 },
  },
  {
    media:       { x: -14, y: -4,  z: 26,  rx: 4,  ry: 15,  rz: -1.4, scale: 1.01, opacity: 0.98 },
    blueprint2d: { x: -10, y: 8,   z: 22,  rx: -5, ry: 16,  rz: 1.0,  scale: 0.99, opacity: 0.96 },
    ideas:       { x: 14,  y: -6,  z: 26,  rx: 4,  ry: -15, rz: 1.4,  scale: 1.01, opacity: 0.98 },
    model3d:     { x: 10,  y: 6,   z: 22,  rx: -5, ry: -16, rz: -1.0, scale: 0.99, opacity: 0.96 },
  },
];

export const GLASS_CARD_DISPERSAL = {
  media:       { x: -122, y: -44, z: -40, rx: 11,  ry: 29,  rz: -5.5, scale: 0.90, opacity: 0.78 },
  blueprint2d: { x: -136, y: 38,  z: -26, rx: -10, ry: 27,  rz: 4.8,  scale: 0.91, opacity: 0.80 },
  ideas:       { x: 122,  y: -44, z: -40, rx: 11,  ry: -29, rz: 5.5,  scale: 0.90, opacity: 0.78 },
  model3d:     { x: 136,  y: 38,  z: -26, rx: -10, ry: -27, rz: -4.8, scale: 0.91, opacity: 0.80 },
};

export const GLASS_CARD_MID_DRIFT = {
  media:       { x: -96,  y: -26, z: -18, rx: 8,  ry: 24,  rz: -3.5, scale: 0.94, opacity: 0.88 },
  blueprint2d: { x: -108, y: 24,  z: -10, rx: -8, ry: 22,  rz: 3.0,  scale: 0.95, opacity: 0.89 },
  ideas:       { x: 96,   y: -26, z: -18, rx: 8,  ry: -24, rz: 3.5,  scale: 0.94, opacity: 0.88 },
  model3d:     { x: 108,  y: 24,  z: -10, rx: -8, ry: -22, rz: -3.0, scale: 0.95, opacity: 0.89 },
};

export const SHOWCASE_INTERVAL_MS = 5000;
