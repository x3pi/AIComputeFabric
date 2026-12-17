/**
 * Dedicated Stage 01 Architectural Design Template Library
 *
 * Completely independent from the Homepage showcase assets (`/src/data/houseTemplates.js`).
 * - Stores pre-analyzed metadata & 11-group structured architectural decomposition for every built-in
 *   template (0 AI calls when viewing, scrolling, filtering, or selecting!).
 * - Preserves original transparent PNG assets without AI regeneration or aspect distortion.
 * - Extensible schema ready for adding Biệt thự, Nhà cấp 4, Nhà vườn, Shophouse, etc. without UI changes.
 * - Includes offscreen canvas thumbnail resizer, metadata matcher/ranker, client-side custom image analyzer,
 *   and targeted Vietnamese chat edit parser.
 */

export const DESIGN_HOUSE_TYPES = [
  { id: 'all', label: 'Tất cả' },
  { id: 'nha-pho', label: 'Nhà phố' },
  { id: 'biet-thu', label: 'Biệt thự' },
  { id: 'nha-cap-4', label: 'Nhà cấp 4' },
  { id: 'nha-vuon', label: 'Nhà vườn' },
  { id: 'shophouse', label: 'Shophouse' },
  { id: 'nha-pho-lien-ke', label: 'Nhà phố liền kề' },
  { id: 'nha-tien-che', label: 'Nhà tiền chế' },
  { id: 'nha-container', label: 'Nhà container' },
  { id: 'nha-tro', label: 'Nhà trọ' },
  { id: 'can-ho-dich-vu', label: 'Căn hộ dịch vụ' },
];

export const DESIGN_FILTER_CHIPS = [
  { id: 'all', label: 'Tất cả', kind: 'all' },
  { id: '3-floors', label: '3 tầng', kind: 'floors', value: 3 },
  { id: '4-floors', label: '4 tầng', kind: 'floors', value: 4 },
  { id: 'louvers', label: 'Lam gỗ', kind: 'feature', value: 'woodLouvers' },
  { id: 'garden', label: 'Sân vườn / Cây xanh', kind: 'feature', value: 'lushGreen' },
  { id: 'pergola', label: 'Sân thượng Pergola', kind: 'feature', value: 'pergola' },
  { id: 'business', label: 'Kết hợp kinh doanh', kind: 'feature', value: 'business' },
];

export const ARCHITECTURAL_GROUP_LABELS = [
  { code: '01', key: 'massing', label: 'Hình khối tổng thể' },
  { code: '02', key: 'floorsAndFacade', label: 'Số tầng & bố cục mặt tiền' },
  { code: '03', key: 'wallsAndPaint', label: 'Tường & màu sơn' },
  { code: '04', key: 'stoneAndBrick', label: 'Gạch, đá ốp ngoại thất' },
  { code: '05', key: 'woodLouvers', label: 'Lam gỗ & lam trang trí' },
  { code: '06', key: 'doorsAndWindows', label: 'Cửa đi, cửa sổ & hệ kính' },
  { code: '07', key: 'balconyAndRailing', label: 'Ban công & lan can' },
  { code: '08', key: 'roofAndTerrace', label: 'Mái & sân thượng' },
  { code: '09', key: 'gateAndFence', label: 'Cổng & hàng rào' },
  { code: '10', key: 'exteriorLighting', label: 'Hệ thống chiếu sáng ngoại thất' },
  { code: '11', key: 'greeneryLandscape', label: 'Cây xanh & cảnh quan' },
];

export const CUSTOMIZER_PARTS = [
  { id: 'wallColor', label: 'Màu tường', groupKey: 'wallsAndPaint' },
  { id: 'brickTile', label: 'Gạch ốp', groupKey: 'stoneAndBrick' },
  { id: 'stoneCladding', label: 'Đá ốp', groupKey: 'stoneAndBrick' },
  { id: 'woodLouvers', label: 'Lam gỗ', groupKey: 'woodLouvers' },
  { id: 'glassDoors', label: 'Cửa kính', groupKey: 'doorsAndWindows' },
  { id: 'railing', label: 'Lan can', groupKey: 'balconyAndRailing' },
  { id: 'roof', label: 'Mái', groupKey: 'roofAndTerrace' },
  { id: 'gate', label: 'Cổng', groupKey: 'gateAndFence' },
  { id: 'greenery', label: 'Cây xanh', groupKey: 'greeneryLandscape' },
  { id: 'lighting', label: 'Ánh sáng', groupKey: 'exteriorLighting' },
];

export const WALL_COLOR_SWATCHES = [
  { id: 'pearl', label: 'Trắng sứ', hex: '#F3F1EC', materialId: 'paint-pearl' },
  { id: 'cream', label: 'Kem ấm', hex: '#E9DFCE', materialId: 'paint-beige' },
  { id: 'sand', label: 'Beige cát', hex: '#D8C7B2', materialId: 'paint-beige' },
  { id: 'champagne', label: 'Champagne', hex: '#E8D3B2', materialId: 'paint-beige' },
  { id: 'titanium', label: 'Xám Titanium', hex: '#949CA4', materialId: 'paint-titanium' },
  { id: 'slate', label: 'Ghi đá', hex: '#687078', materialId: 'paint-titanium' },
];

export const GLASS_DOOR_SWATCHES = [
  { id: 'xingfa-black', label: 'Nhôm đen kính trong', frameHex: '#2C3137', glassHex: '#B6CAD6' },
  { id: 'xingfa-bronze', label: 'Nhôm đồng kính trà', frameHex: '#56473B', glassHex: '#C5B39C' },
  { id: 'titanium-silver', label: 'Nhôm xám kính Low-E', frameHex: '#6E7780', glassHex: '#A7C3D4' },
  { id: 'wood-glass', label: 'Khung gỗ kính lớn', frameHex: '#7A563A', glassHex: '#C9D6DE' },
];

export const RAILING_OPTIONS = [
  { id: 'glass', label: 'Kính cường lực' },
  { id: 'curved-glass', label: 'Kính bo cong' },
  { id: 'iron-bars', label: 'Sắt nan dọc' },
  { id: 'minimal-wall', label: 'Tường lửng hiện đại' },
];

export const ROOF_EDIT_OPTIONS = [
  { id: 'flat', label: 'Mái bằng hiện đại', roofTypeLabel: 'Mái bằng hiện đại' },
  { id: 'pergola', label: 'Pergola lam gỗ', roofTypeLabel: 'Mái bằng hiện đại' },
  { id: 'polycarbonate', label: 'Mái khung lấy sáng', roofTypeLabel: 'Mái bằng hiện đại' },
  { id: 'japanese', label: 'Mái Nhật dốc nhẹ', roofTypeLabel: 'Mái Nhật dốc nhẹ' },
  { id: 'thai', label: 'Mái Thái', roofTypeLabel: 'Mái Thái' },
];

export const GATE_EDIT_OPTIONS = [
  { id: 'none', label: 'Mặt tiền mở (không cổng)' },
  { id: 'slatted-iron', label: 'Cổng sắt nan dọc' },
  { id: 'modern-wood-iron', label: 'Cổng khung thép ốp gỗ' },
];

export const GREENERY_EDIT_OPTIONS = [
  { id: 'minimal', label: 'Tối giản gọn gàng' },
  { id: 'moderate', label: 'Bồn cây ban công' },
  { id: 'lush', label: 'Xanh rậm & dây rủ' },
];

export const LIGHTING_EDIT_OPTIONS = [
  { id: 'daylight', label: 'Ánh sáng ban ngày' },
  { id: 'sunset', label: 'Hoàng hôn vàng ấm' },
  { id: 'night', label: 'Đèn ngoại thất đêm' },
];

function makeHouseTypeTemplate({
  id,
  name,
  shortName,
  houseType,
  houseTypeLabel,
  image,
  observedFloors = 2,
  style = 'Hiện đại',
  styleSub = 'Chuẩn kiến trúc',
  facadeType = 'Mặt tiền kính rộng kết hợp vật liệu ấm',
  roofType = 'Mái bằng hiện đại',
  roofKind = 'flat',
  roofTypeLabel = roofType,
  roofColorHex = '#56606A',
  wallHex = '#F3EFE8',
  wallLabel = 'Sơn trắng kem ngoại thất',
  wallMatId = 'paint-pearl',
  stoneHex = '#8C8984',
  stoneLabel = 'Đá tự nhiên tầng trệt',
  hasGroundStone = false,
  woodEnabled = true,
  woodHex = '#B28352',
  woodLabel = 'Lam gỗ trang trí ấm',
  frameHex = '#2C3137',
  railingType = 'glass',
  gateStyle = 'slatted-iron',
  greeneryDensity = 'moderate',
  suitablePurposes = ['Nhà ở gia đình'],
  featureTags = ['lushGreen'],
  estimatedWidthRangeM = '5–8m',
  estimatedMaterials = ['Sơn ngoại thất chống thấm', 'Cửa nhôm kính cường lực', 'Lam gỗ trang trí'],
  greeneryLandscape = 'Cây xanh sân trước và tiểu cảnh ban công',
}) {
  const balconyFloors =
    observedFloors >= 3 ? [2, 3] : observedFloors === 2 ? [2] : [];
  return {
    id,
    name,
    shortName,
    houseType,
    houseTypeLabel,
    image,
    source: 'library',
    observedFloors,
    style,
    styleSub,
    facadeType,
    roofType,
    balconyTerrace: balconyFloors.length ? 'Ban công thoáng mở đón sáng tự nhiên' : 'Hiên sảnh trệt mở rộng ra sân vườn',
    dominantColors: [
      { label: wallLabel, hex: wallHex },
      { label: woodLabel, hex: woodHex },
      { label: 'Khung kính', hex: frameHex },
    ],
    estimatedMaterials,
    greeneryLandscape,
    suitablePurposes,
    featureTags,
    architecture: {
      massing: {
        summary: `Hình khối ${houseTypeLabel.toLowerCase()} ${observedFloors} tầng đặc trưng, cân đối công năng & tỷ lệ mặt tiền`,
        curvedCorners: false,
        steppedMass: observedFloors >= 3,
        hasSideGarage: houseType === 'biet-thu' || houseType === 'nha-vuon',
        estimatedWidthRangeM,
        estimated: true,
      },
      floorsAndFacade: {
        summary: `${observedFloors} tầng · ${facadeType}`,
        observedFloors,
        layoutPattern: houseType,
        hasSymmetry: true,
        estimatedFloorHeightMm: houseType === 'nha-container' ? 3100 : 3500,
        estimated: true,
      },
      wallsAndPaint: {
        summary: `${wallLabel} chống bám bụi ngoài trời`,
        colorHex: wallHex,
        materialId: wallMatId,
        label: wallLabel,
        estimated: true,
      },
      stoneAndBrick: {
        summary: hasGroundStone ? `Ốp ${stoneLabel.toLowerCase()} tạo điểm nhấn tầng 1` : 'Tường phẳng tối giản kết hợp chân đế chống ẩm',
        hasGroundStone,
        materialId: 'stone-travertine',
        colorHex: stoneHex,
        label: stoneLabel,
        estimated: true,
      },
      woodLouvers: {
        summary: woodEnabled ? `Hệ ${woodLabel.toLowerCase()} tăng chiều sâu thẩm mỹ` : 'Bố cục mặt tiền tối giản không dùng lam gỗ',
        enabled: woodEnabled,
        position: woodEnabled ? 'facade-accent' : 'none',
        materialId: 'wood-oak',
        colorHex: woodHex,
        label: woodLabel,
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Hệ cửa nhôm kính cường lực tối ưu ánh sáng tự nhiên & thông gió',
        doorStyle: 'glass-4-panel',
        frameColorHex: frameHex,
        glassTintHex: '#B6CAD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Nhôm kính hiện đại',
        estimated: true,
      },
      balconyAndRailing: {
        summary: balconyFloors.length ? 'Ban công kính/kim loại thoáng sáng' : 'Sảnh hiên tầng trệt liền sân',
        railingType,
        balconyFloors,
        hasWoodCeiling: woodEnabled,
        label: railingType === 'iron-bars' ? 'Lan can sắt nan dọc' : 'Lan can kính cường lực',
        estimated: true,
      },
      roofAndTerrace: {
        summary: roofTypeLabel,
        roofKind,
        roofTypeLabel,
        colorHex: roofColorHex,
        hasRooftopGarden: roofKind === 'pergola' || roofKind === 'flat',
        label: roofTypeLabel,
        estimated: true,
      },
      gateAndFence: {
        summary: gateStyle === 'none' ? 'Mặt tiền mở thuận tiện tiếp cận' : 'Cổng hàng rào đồng bộ phong cách kiến trúc',
        hasGate: gateStyle !== 'none',
        hasSideWall: gateStyle !== 'none',
        style: gateStyle,
        colorHex: frameHex,
        label: gateStyle === 'none' ? 'Mặt tiền mở' : 'Cổng khung thép hiện đại',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Hệ đèn LED ngoại thất chiếu sáng hiên & mảng nhấn mặt tiền',
        preset: 'daylight',
        hasCoveLed: true,
        hasStepLed: true,
        label: 'Đèn ngoại thất ấm & chiếu hiên',
        estimated: true,
      },
      greeneryLandscape: {
        summary: greeneryLandscape,
        density: greeneryDensity,
        hasHangingVines: greeneryDensity === 'lush',
        hasStreetTrees: true,
        hasRooftopTree: observedFloors >= 3 && greeneryDensity !== 'minimal',
        label: greeneryLandscape,
        estimated: true,
      },
    },
  };
}

/**
 * Built-in pre-analyzed Design Template Library covering ALL 10 canonical house-type images
 * from `/public/assets/houses/*.png` plus specialized `/public/assets/aistudio/*.png` variants.
 */
export const BUILTIN_DESIGN_TEMPLATES = [
  makeHouseTypeTemplate({
    id: 'tp-nha-pho-phan-loai',
    name: 'Nhà phố 3 tầng Hiện đại Ban công Xanh',
    shortName: 'Nhà phố Ban công Xanh',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/houses/nha_pho.png',
    observedFloors: 3,
    style: 'Hiện đại',
    facadeType: 'Mặt tiền kính lớn kết hợp trần gỗ ban công xanh',
    woodEnabled: true,
    hasGroundStone: true,
    estimatedWidthRangeM: '4.5–6m',
    featureTags: ['woodLouvers', 'lushGreen'],
  }),
  makeHouseTypeTemplate({
    id: 'tp-biet-thu-ho-boi',
    name: 'Biệt thự Hiện đại 2 tầng Hồ bơi & Sân vườn',
    shortName: 'Biệt thự Hồ bơi',
    houseType: 'biet-thu',
    houseTypeLabel: 'Biệt thự',
    image: '/assets/houses/biet_thu.png',
    observedFloors: 2,
    style: 'Hiện đại',
    styleSub: 'Villa nghỉ dưỡng',
    facadeType: 'Khối biệt thự trải rộng thông tầng, kính toàn cảnh & hồ bơi trước hiên',
    roofType: 'Mái bằng hiện đại',
    roofKind: 'flat',
    roofTypeLabel: 'Mái bằng hiện đại',
    hasGroundStone: true,
    woodEnabled: true,
    greeneryDensity: 'lush',
    estimatedWidthRangeM: '10–15m',
    featureTags: ['lushGreen', 'woodLouvers'],
    greeneryLandscape: 'Hồ bơi sân vườn, thảm cỏ xanh & cây bóng mát quanh nhà',
  }),
  makeHouseTypeTemplate({
    id: 'tp-biet-thu-mai-nhat',
    name: 'Biệt thự 2 tầng Mái Nhật Thanh lịch',
    shortName: 'Biệt thự Mái Nhật',
    houseType: 'biet-thu',
    houseTypeLabel: 'Biệt thự',
    image: '/assets/aistudio/Glowing_Modern_Villa_Architectural_Model-3_a372f95f.png',
    observedFloors: 2,
    style: 'Mái Nhật',
    facadeType: 'Mái Nhật dốc nhẹ kết hợp sảnh hiên rộng & ốp gỗ ấm',
    roofType: 'Mái Nhật dốc nhẹ',
    roofKind: 'japanese',
    roofTypeLabel: 'Mái Nhật dốc nhẹ',
    roofColorHex: '#46515D',
    hasGroundStone: true,
    greeneryDensity: 'lush',
    estimatedWidthRangeM: '8–14m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-cap-4-mai-ngoi',
    name: 'Nhà cấp 4 Mái Ngói Sân vườn Thoáng mát',
    shortName: 'Nhà cấp 4 Mái Ngói',
    houseType: 'nha-cap-4',
    houseTypeLabel: 'Nhà cấp 4',
    image: '/assets/houses/nha_cap_4.png',
    observedFloors: 1,
    style: 'Mái Thái',
    styleSub: 'Ấm cúng truyền thống',
    facadeType: 'Nhà 1 tầng mái ngói hiên rộng, cửa gỗ kính thân thiện',
    roofType: 'Mái Thái',
    roofKind: 'thai',
    roofTypeLabel: 'Mái Thái',
    roofColorHex: '#7D4432',
    wallHex: '#F6F1E7',
    railingType: 'minimal-wall',
    gateStyle: 'modern-wood-iron',
    greeneryDensity: 'lush',
    estimatedWidthRangeM: '6–10m',
    featureTags: ['lushGreen'],
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-cap-4-hien-dai',
    name: 'Nhà cấp 4 Hiện đại Kiểu Modular',
    shortName: 'Nhà cấp 4 Hiện đại',
    houseType: 'nha-cap-4',
    houseTypeLabel: 'Nhà cấp 4',
    image: '/assets/aistudio/Holographic_Modular_House_Render_c85fa31f.png',
    observedFloors: 1,
    style: 'Tối giản',
    facadeType: 'Khối 1 tầng vuông vức kết hợp lam che nắng & sân cỏ',
    roofType: 'Mái bằng hiện đại',
    roofKind: 'flat',
    roofTypeLabel: 'Mái bằng hiện đại',
    estimatedWidthRangeM: '6–9m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-vuon-xanh-mat',
    name: 'Nhà vườn 1 tầng Tiểu cảnh Hồ cá & Cây xanh',
    shortName: 'Nhà vườn Xanh mát',
    houseType: 'nha-vuon',
    houseTypeLabel: 'Nhà vườn',
    image: '/assets/houses/nha_vuon.png',
    observedFloors: 1,
    style: 'Nhiệt đới',
    facadeType: 'Nhà vườn 1 tầng trải ngang mái bằng hiện đại, giàn cây xanh & hồ tiểu cảnh trước hiên',
    roofType: 'Mái bằng hiện đại',
    roofKind: 'flat',
    roofTypeLabel: 'Mái bằng hiện đại',
    wallHex: '#EFE8DA',
    hasGroundStone: true,
    greeneryDensity: 'lush',
    gateStyle: 'modern-wood-iron',
    estimatedWidthRangeM: '8–14m',
    featureTags: ['lushGreen', 'woodLouvers'],
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-vuon-mai-thoang',
    name: 'Nhà vườn Hiện đại Không gian Mở',
    shortName: 'Nhà vườn Mở thoáng',
    houseType: 'nha-vuon',
    houseTypeLabel: 'Nhà vườn',
    image: '/assets/aistudio/Translucent_Wireframe_Garden_House-4_4b6041ce.png',
    observedFloors: 1,
    style: 'Hiện đại',
    facadeType: 'Hiên kính dài mở trọn tầm nhìn ra thảm cỏ vườn',
    roofType: 'Mái Nhật dốc nhẹ',
    roofKind: 'japanese',
    roofTypeLabel: 'Mái Nhật dốc nhẹ',
    greeneryDensity: 'lush',
    estimatedWidthRangeM: '8–12m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-shophouse-thuong-mai',
    name: 'Shophouse Thương mại Mặt tiền Kính 4 tầng',
    shortName: 'Shophouse Mặt tiền Kính',
    houseType: 'shophouse',
    houseTypeLabel: 'Shophouse',
    image: '/assets/houses/shophouse.png',
    observedFloors: 4,
    style: 'Hiện đại',
    facadeType: 'Tầng trệt kinh doanh kính rộng tối đa, các tầng trên ban công thoáng',
    gateStyle: 'none',
    hasGroundStone: true,
    suitablePurposes: ['Kinh doanh + Ở', 'Nhà hàng / Cafe', 'Văn phòng'],
    featureTags: ['business', 'woodLouvers'],
    estimatedWidthRangeM: '5–7m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-pho-lien-ke-dong-bo',
    name: 'Nhà phố Liền kề 3 tầng Kiến trúc Đồng bộ',
    shortName: 'Nhà phố Liền kề',
    houseType: 'nha-pho-lien-ke',
    houseTypeLabel: 'Nhà phố liền kề',
    image: '/assets/houses/nha_pho_lien_ke.png',
    observedFloors: 3,
    style: 'Hiện đại',
    facadeType: 'Nhịp mặt tiền liền kề đồng bộ, ban công rộng & ánh sáng hài hòa',
    hasGroundStone: true,
    estimatedWidthRangeM: '4.5–5.5m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-pho-lien-ke-row',
    name: 'Nhà phố Liền kề Phối cảnh Chuỗi',
    shortName: 'Liền kề Ban công Kính',
    houseType: 'nha-pho-lien-ke',
    houseTypeLabel: 'Nhà phố liền kề',
    image: '/assets/aistudio/Holographic_Modern_Townhouse_Row-5_4d2d2cb6.png',
    observedFloors: 3,
    style: 'Tối giản',
    estimatedWidthRangeM: '5m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-tien-che-khung-thep',
    name: 'Nhà tiền chế Khung thép Mái dốc Tối giản',
    shortName: 'Nhà tiền chế Khung thép',
    houseType: 'nha-tien-che',
    houseTypeLabel: 'Nhà tiền chế',
    image: '/assets/houses/nha_tien_che.png',
    observedFloors: 1,
    style: 'Tối giản',
    facadeType: 'Khung thép tiền chế thanh mảnh, vách kính toàn cảnh & mái dốc',
    roofType: 'Mái Thái',
    roofKind: 'thai',
    roofTypeLabel: 'Mái Thái',
    roofColorHex: '#343C46',
    wallHex: '#E7EAEF',
    railingType: 'iron-bars',
    gateStyle: 'none',
    estimatedWidthRangeM: '5–8m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-tien-che-chu-a',
    name: 'Nhà tiền chế Mái chữ A 2 tầng Nghỉ dưỡng',
    shortName: 'Tiền chế Mái chữ A',
    houseType: 'nha-tien-che',
    houseTypeLabel: 'Nhà tiền chế',
    image: '/assets/aistudio/Holographic_Modern_Gable_House-1_f844ec12.png',
    observedFloors: 2,
    style: 'Hiện đại',
    roofType: 'Mái Thái',
    roofKind: 'thai',
    roofTypeLabel: 'Mái Thái',
    estimatedWidthRangeM: '6–8m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-container-modular',
    name: 'Nhà Container Hiện đại Hiên gỗ ấm',
    shortName: 'Nhà Container Hiên gỗ',
    houseType: 'nha-container',
    houseTypeLabel: 'Nhà container',
    image: '/assets/houses/nha_container.png',
    observedFloors: 1,
    style: 'Hiện đại',
    facadeType: 'Thân thép tôn sóng màu ghi than kết hợp trần hiên gỗ & cửa kính mở rộng',
    wallHex: '#404954',
    wallLabel: 'Thép sơn ghi than',
    roofColorHex: '#2E353E',
    railingType: 'iron-bars',
    gateStyle: 'none',
    estimatedWidthRangeM: '5–8m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-tro-cho-thue',
    name: 'Nhà trọ Hiện đại Tối ưu công năng Cho thuê',
    shortName: 'Nhà trọ Hiện đại',
    houseType: 'nha-tro',
    houseTypeLabel: 'Nhà trọ',
    image: '/assets/houses/nha_tro.png',
    observedFloors: 1,
    style: 'Hiện đại',
    facadeType: 'Dãy phòng trọ hành lang rộng, thông thoáng & dễ bảo trì',
    railingType: 'iron-bars',
    suitablePurposes: ['Cho thuê'],
    featureTags: ['business'],
    estimatedWidthRangeM: '5–8m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-nha-tro-2-tang',
    name: 'Nhà trọ 2 tầng Hành lang Thông thoáng',
    shortName: 'Nhà trọ 2 tầng',
    houseType: 'nha-tro',
    houseTypeLabel: 'Nhà trọ',
    image: '/assets/aistudio/Translucent_Two-Story_Boarding_House_Model-1_ab24dfce.png',
    observedFloors: 2,
    style: 'Hiện đại',
    railingType: 'iron-bars',
    suitablePurposes: ['Cho thuê'],
    featureTags: ['business'],
    estimatedWidthRangeM: '5–8m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-can-ho-dich-vu-ban-cong',
    name: 'Căn hộ Dịch vụ Nhiều ban công xanh Sảnh kính',
    shortName: 'Căn hộ Dịch vụ',
    houseType: 'can-ho-dich-vu',
    houseTypeLabel: 'Căn hộ dịch vụ',
    image: '/assets/houses/can_ho_dich_vu.png',
    observedFloors: 3,
    style: 'Hiện đại',
    facadeType: 'Sảnh đón kính rộng tầng trệt, các tầng trên ban công kính & lam gỗ',
    hasGroundStone: true,
    suitablePurposes: ['Cho thuê', 'Kinh doanh + Ở'],
    featureTags: ['business', 'lushGreen', 'woodLouvers'],
    estimatedWidthRangeM: '6–10m',
  }),
  makeHouseTypeTemplate({
    id: 'tp-can-ho-dich-vu-5-tang',
    name: 'Tòa Căn hộ Mini 5 tầng Cho thuê',
    shortName: 'CHDV 5 tầng',
    houseType: 'can-ho-dich-vu',
    houseTypeLabel: 'Căn hộ dịch vụ',
    image: '/assets/aistudio/Glowing_Translucent_Modern_Apartment_Building-2_71a791f2.png',
    observedFloors: 5,
    style: 'Hiện đại',
    suitablePurposes: ['Cho thuê'],
    featureTags: ['business'],
    estimatedWidthRangeM: '7–10m',
  }),
  {
    id: 'tp-bo-cong-lam-go',
    name: 'Nhà phố 4 tầng Bo Cong Lam Gỗ',
    shortName: '4 tầng Bo Cong Lam Gỗ',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Four-Story_Townhouse_Facade_041d6283.png',
    source: 'library',
    observedFloors: 4,
    style: 'Hiện đại',
    styleSub: 'Bo cong mềm mại',
    facadeType: 'Bất đối xứng bo góc cong, dải lam gỗ chạy suốt bên trái',
    roofType: 'Mái bằng + Pergola lam che nắng',
    balconyTerrace: 'Ban công kính bo cong tầng 2–3, sân thượng xanh tầng 4',
    dominantColors: [
      { label: 'Kem ngà', hex: '#EAE2D6' },
      { label: 'Gỗ sồi ấm', hex: '#B28352' },
      { label: 'Đá vân mây', hex: '#8C8984' },
    ],
    estimatedMaterials: ['Sơn hiệu ứng kem ngà', 'Đá marble vân mây tầng trệt', 'Lam gỗ nhựa ngoài trời', 'Kính cường lực bo cong'],
    greeneryLandscape: 'Chậu cây tầng trệt, bồn hoa thiên điểu & cây rủ ban công, cây chuối cảnh sân thượng',
    suitablePurposes: ['Nhà ở gia đình', 'Nhà ở + Văn phòng'],
    featureTags: ['woodLouvers', 'pergola', 'lushGreen'],
    architecture: {
      massing: {
        summary: 'Khối nhà ống 4 tầng bo cong mềm ở góc phải ban công và mái thượng (kích thước chi tiết là thông số dự kiến từ ảnh)',
        curvedCorners: true,
        steppedMass: false,
        hasSideGarage: false,
        estimatedWidthRangeM: '4.5–5.5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '4 tầng (3 tầng chính + tầng thượng pergola), mặt tiền bất đối xứng khung chữ C bo tròn',
        observedFloors: 4,
        layoutPattern: 'curved-c-frame',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Tường sơn tông kem ngà ấm (dự kiến sơn ngoại thất mịn hoặc hiệu ứng nhẹ)',
        colorHex: '#EAE2D6',
        materialId: 'paint-beige',
        label: 'Sơn kem ngà',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá marble vân mây xám nâu toàn bộ mặt tiền tầng 1 và mảng trụ tầng 2–3 (vật liệu dự kiến)',
        hasGroundStone: true,
        materialId: 'stone-travertine',
        colorHex: '#8C8984',
        label: 'Đá marble vân mây xám',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Hệ lam gỗ dọc chạy liên tục phía trái từ tầng 1 đến mái thượng, tạo nhịp đứng sang trọng',
        enabled: true,
        position: 'left-full',
        materialId: 'wood-oak',
        colorHex: '#B28352',
        label: 'Lam gỗ dọc chạy suốt bên trái',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa kính nhôm khung đen mảnh 4 cánh tầng trệt, cửa trượt kính rộng các tầng trên',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#2F343A',
        glassTintHex: '#B8CBD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Nhôm kính khung đen mảnh',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công kính cường lực bo cong tay vịn kim loại champagne, trần ban công ốp gỗ ấm',
        railingType: 'curved-glass',
        balconyFloors: [2, 3, 4],
        hasWoodCeiling: true,
        label: 'Ban công kính bo cong trần gỗ',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng viền bo cong hắt LED kết hợp giàn pergola lam che nắng sân thượng',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: true,
        label: 'Mái bằng bo cong + Pergola LED',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Mặt tiền mở trực tiếp bậc tam cấp, không bố trí cổng ngoài',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#3B424A',
        label: 'Không cổng · Bậc tam cấp LED',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn tường hai đầu ánh sáng vàng ấm, đèn downlight trần gỗ và dải LED bậc thềm & viền mái',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: true,
        label: 'Đèn hắt tường + LED viền mái ấm',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Chậu đá tầng trệt, bồn cây rủ và hoa nhiệt đới ban công tầng 2–3, cây lá lớn sân thượng',
        density: 'lush',
        hasHangingVines: true,
        hasStreetTrees: false,
        hasRooftopTree: true,
        label: 'Cây xanh rủ & tiểu cảnh sân thượng',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-cong-san-vuon',
    name: 'Nhà phố 3 tầng Cổng Sân Vườn',
    shortName: '3 tầng Cổng Sân Vườn',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_Fac_ade_with_Lush_Landscaping-1_d91c6b4d.png',
    source: 'library',
    observedFloors: 3,
    style: 'Tối giản',
    styleSub: 'Đối xứng thanh lịch',
    facadeType: 'Khối hộp trắng đối xứng sắc nét, cổng sắt nan dọc phía trước',
    roofType: 'Mái bằng hiện đại',
    balconyTerrace: 'Ban công phẳng kính khung đen tầng 2 & 3, trần ốp gỗ',
    dominantColors: [
      { label: 'Trắng sứ', hex: '#F4F2EE' },
      { label: 'Gỗ trần ấm', hex: '#B67B42' },
      { label: 'Ghi than', hex: '#363D44' },
    ],
    estimatedMaterials: ['Sơn trắng sứ ngoại thất', 'Cổng sắt hộp nan dọc sơn tĩnh điện', 'Nhôm kính khung đen', 'Trần gỗ ban công'],
    greeneryLandscape: 'Hai cây bóng mát đối xứng hai bên tường rào, bụi tiểu cảnh hắt đèn và dây leo rủ tầng 3',
    suitablePurposes: ['Nhà ở gia đình'],
    featureTags: ['lushGreen'],
    architecture: {
      massing: {
        summary: 'Khối hộp đứng 3 tầng cân đối với khoảng sân cổng trước riêng tư (thông số kích thước dự kiến từ ảnh)',
        curvedCorners: false,
        steppedMass: false,
        hasSideGarage: false,
        estimatedWidthRangeM: '5–6m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng bố cục đối xứng chính diện, khung viền trắng ôm trọn mảng kính và trần gỗ',
        observedFloors: 3,
        layoutPattern: 'symmetric-box',
        hasSymmetry: true,
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn trắng sứ sáng làm nền nổi bật ánh sáng nội thất và trần gỗ (vật liệu dự kiến)',
        colorHex: '#F4F2EE',
        materialId: 'paint-pearl',
        label: 'Sơn trắng sứ',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Tường rào hai bên hoàn thiện sơn giả đá/bê tông xám sáng, không ốp đá nặng trên thân nhà',
        hasGroundStone: false,
        materialId: 'concrete-raw',
        colorHex: '#C9C6C0',
        label: 'Tường rào bê tông sáng',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Không dùng lam gỗ mặt tiền; nhấn vật liệu gỗ tập trung ở trần ban công các tầng',
        enabled: false,
        position: 'ceiling-only',
        materialId: 'wood-oak',
        colorHex: '#B67B42',
        label: 'Không lam đứng · Nhấn trần gỗ',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Hệ vách kính chia ô lớn xuyên suốt tầng 1–3 giúp không gian đón sáng tự nhiên tối đa',
        doorStyle: 'full-grid-glass',
        frameColorHex: '#30363D',
        glassTintHex: '#B9CBD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Vách kính khung nhôm đen chia ô',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công thẳng tầng 2 và tầng 3, lan can kính trong tay vịn đen mảnh',
        railingType: 'glass',
        balconyFloors: [2, 3],
        hasWoodCeiling: true,
        label: 'Ban công phẳng lan can kính viền đen',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng tối giản có gờ chắn nước gọn gàng',
        roofKind: 'flat',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: false,
        label: 'Mái bằng hiện đại tối giản',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Cổng sắt nan dọc 4 cánh màu ghi đen kết hợp hai trụ cổng gắn đèn tường và tường rào hai bên',
        hasGate: true,
        hasSideWall: true,
        style: 'slatted-iron',
        colorHex: '#363D44',
        label: 'Cổng sắt nan dọc + Tường rào đối xứng',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn downlight trần gỗ ấm, đèn gắn trụ cổng và đèn chiếu rọi gốc cây hai bên',
        preset: 'sunset',
        hasCoveLed: false,
        hasStepLed: false,
        label: 'Đèn trụ cổng & hắt sáng gốc cây',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Hai cây bóng mát lớn đối xứng, bồn cây bụi chân tường rào và dây rủ ban công tầng 3',
        density: 'lush',
        hasHangingVines: true,
        hasStreetTrees: true,
        hasRooftopTree: false,
        label: 'Cảnh quan cổng vườn hai cây xanh lớn',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-san-rong-lam-go',
    name: 'Nhà phố 3 tầng Sân Rộng & Lam Gỗ',
    shortName: '3 tầng Sân Rộng Lam Gỗ',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_with_Lush_Landscaping-3_cb5ab55f.png',
    source: 'library',
    observedFloors: 3,
    style: 'Hiện đại',
    styleSub: 'Nhiệt đới thoáng sáng',
    facadeType: 'Giật cấp tầng thượng, mái sảnh tầng trệt và mảng lam gỗ tầng 2',
    roofType: 'Mái bằng + Pergola lam gỗ tầng 3',
    balconyTerrace: 'Ban công kính rộng tầng 2 và sân thượng xanh tầng 3',
    dominantColors: [
      { label: 'Trắng xám nhạt', hex: '#E4E6E8' },
      { label: 'Đá xám đậm', hex: '#5E646B' },
      { label: 'Gỗ teak ấm', hex: '#A87243' },
    ],
    estimatedMaterials: ['Sơn trắng xám', 'Đá marble xám đậm tầng trệt', 'Lam gỗ dọc ngoài trời', 'Kính cường lực lan can'],
    greeneryLandscape: 'Sân trước lát đá rộng đỗ xe, hai bồn tiểu cảnh cây xanh & hoa hồng, sân thượng nhiều cây',
    suitablePurposes: ['Nhà ở gia đình', 'Nghỉ dưỡng'],
    featureTags: ['woodLouvers', 'pergola', 'lushGreen'],
    architecture: {
      massing: {
        summary: 'Khối 3 tầng giật cấp nhẹ có khoảng sân trước rộng và tường rào cảnh quan hai bên (dự kiến từ ảnh)',
        curvedCorners: false,
        steppedMass: true,
        hasSideGarage: false,
        estimatedWidthRangeM: '5–6.5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng (2 tầng khối kín + tầng 3 lùi tạo sân thượng thoáng), mái đón vươn ngang tầng 1',
        observedFloors: 3,
        layoutPattern: 'stepped-canopy',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3500,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Tường sơn tông trắng xám trung tính tạo cảm giác mát mắt (thông số dự kiến)',
        colorHex: '#E4E6E8',
        materialId: 'paint-pearl',
        label: 'Sơn trắng xám nhẹ',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá tự nhiên vân mây xám đậm hai bên cột tầng 1 kết hợp sân lát gạch xám khổ lớn',
        hasGroundStone: true,
        materialId: 'stone-slate',
        colorHex: '#5E646B',
        label: 'Đá vân mây xám đậm',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Mảng lam gỗ dọc nhấn góc trái tầng 1 và hộp lam lớn bên trái tầng 2',
        enabled: true,
        position: 'left-accent',
        materialId: 'wood-walnut',
        colorHex: '#A87243',
        label: 'Lam gỗ dọc nhấn tầng 1 & 2',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa kính khung đen lớn 4 cánh tầng 1 và hệ kính mở rộng tầng 2 kết nối sân trước',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#2D3339',
        glassTintHex: '#B6C9D4',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Cửa kính nhôm đen khổ lớn',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công kính trong tay vịn inox mảnh ở tầng 2 và lan can kính sân thượng tầng 3',
        railingType: 'glass',
        balconyFloors: [2, 3],
        hasWoodCeiling: true,
        label: 'Lan can kính cường lực trong suốt',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng kết hợp giàn lam gỗ pergola trên sân thượng tầng 3',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: true,
        label: 'Mái bằng + Pergola sân thượng',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Sân trước mở thoáng kèm hai cánh tường rào cảnh quan gắn đèn tường hắt sáng',
        hasGate: false,
        hasSideWall: true,
        style: 'none',
        colorHex: '#949A9F',
        label: 'Sân trước mở + Tường rào cảnh quan',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn downlight dưới mái đón tầng 1, đèn tường rào và đèn hắt bụi cây tiểu cảnh',
        preset: 'daylight',
        hasCoveLed: false,
        hasStepLed: false,
        label: 'Đèn mái đón & đèn sân vườn ấm',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Bồn đá cảnh và cây bóng mát bên trái, cây hoa hồng lớn bên phải và cây sứ trên sân thượng',
        density: 'lush',
        hasHangingVines: true,
        hasStreetTrees: true,
        hasRooftopTree: true,
        label: 'Sân vườn trước rộng nhiều cây hoa',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-4tang-khoi-ziczac',
    name: 'Nhà phố 4 tầng Khối Zic-Zắc',
    shortName: '4 tầng Khối Zic-Zắc',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_with_Lush_Terraces-3_4acdce0e.png',
    source: 'library',
    observedFloors: 4,
    style: 'Hiện đại',
    styleSub: 'Hình khối kiến trúc',
    facadeType: 'Khung khối trắng chữ C đan xen tạo chiều sâu, lam gỗ dọc góc trái',
    roofType: 'Mái bằng + Pergola khung thép đen',
    balconyTerrace: 'Ban công kính tầng 2–3 hắt LED khe trần gỗ, sân thượng trồng cây tầng 4',
    dominantColors: [
      { label: 'Trắng tinh khiết', hex: '#F5F4F2' },
      { label: 'Gỗ óc chó', hex: '#8B5E3C' },
      { label: 'Đá xám vân nhẹ', hex: '#8E8F91' },
    ],
    estimatedMaterials: ['Sơn trắng ngoại thất', 'Đá ốp granite/marble xám tầng trệt', 'Lam gỗ nhựa dọc', 'Khung thép pergola đen'],
    greeneryLandscape: 'Chậu cây góc trệt, cây nhiệt đới & dây leo rủ ban công tầng 3, cây tán xanh tầng thượng',
    suitablePurposes: ['Nhà ở gia đình', 'Nhà ở + Văn phòng'],
    featureTags: ['woodLouvers', 'pergola'],
    architecture: {
      massing: {
        summary: 'Khối nhà phố 4 tầng tối ưu lô ống đô thị với khung khối trắng giật nhịp hiện đại (kích thước dự kiến)',
        curvedCorners: false,
        steppedMass: true,
        hasSideGarage: false,
        estimatedWidthRangeM: '4–5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '4 tầng (3 tầng chính + tầng thượng pergola), khung mặt tiền chữ C sole nổi bật',
        observedFloors: 4,
        layoutPattern: 'interlocking-c-frames',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Tường sơn trắng sáng sắc nét tôn đường nét hình khối kiến trúc (dự kiến)',
        colorHex: '#F5F4F2',
        materialId: 'paint-pearl',
        label: 'Sơn trắng tinh khiết',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá xám vân nhẹ xung quanh cửa chính tầng 1 tạo chân đế vững chắc',
        hasGroundStone: true,
        materialId: 'stone-travertine',
        colorHex: '#8E8F91',
        label: 'Đá vân xám tầng trệt',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Dải lam gỗ dọc bên trái tầng 1–2 và mảng lam gỗ nhấn góc tầng 3–4',
        enabled: true,
        position: 'left-staggered',
        materialId: 'wood-walnut',
        colorHex: '#8B5E3C',
        label: 'Lam gỗ óc chó đan nhịp các tầng',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa đi 4 cánh nhôm kính đen tầng trệt và hệ cửa trượt kính rộng các tầng trên',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#2B3036',
        glassTintHex: '#B6C8D4',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Cửa nhôm kính đen hiện đại',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công kính trong suốt tầng 2, 3 và sân thượng tầng 4; trần ban công ốp gỗ ấm hắt LED khe',
        railingType: 'glass',
        balconyFloors: [2, 3, 4],
        hasWoodCeiling: true,
        label: 'Ban công kính & trần gỗ hắt LED',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng khung thép đen kết hợp thanh lam che nắng sân thượng tầng 4',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: true,
        label: 'Pergola khung thép đen + lam che nắng',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Mặt tiền đô thị không cổng, bậc tam cấp hắt đèn LED dưới mũi bậc',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#3A4047',
        label: 'Không cổng · Bậc thềm hắt LED',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Dải LED khe khung chữ C, đèn downlight trần gỗ và đèn tường hai bên cửa trệt',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: true,
        label: 'LED khe khung mặt tiền & bậc thềm',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Chậu cây lối vào, cây xanh ban công các tầng kèm dây rủ tầng 3 và cây bóng mát sân thượng',
        density: 'moderate',
        hasHangingVines: true,
        hasStreetTrees: false,
        hasRooftopTree: true,
        label: 'Cây ban công & tiểu cảnh tầng thượng',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-vuon-thuong-xanh',
    name: 'Nhà phố 3 tầng Vườn Thượng Xanh',
    shortName: '3 tầng Vườn Thượng Xanh',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_with_Rooftop_Garden-1_bc88c109.png',
    source: 'library',
    observedFloors: 3,
    style: 'Hiện đại',
    styleSub: 'Kiến trúc xanh',
    facadeType: 'Khối hộp trắng gọn kết hợp bồn dây leo rủ lớn góc trái và mái pergola gỗ',
    roofType: 'Mái bằng khung thép đen + lam gỗ trần',
    balconyTerrace: 'Ban công bồn cây xây liền tầng 2 và sân thượng hoa sứ trắng tầng 3',
    dominantColors: [
      { label: 'Trắng sáng', hex: '#F2F2F0' },
      { label: 'Đá xám xi măng', hex: '#8C8984' },
      { label: 'Gỗ sồi ấm', hex: '#AF7B4B' },
    ],
    estimatedMaterials: ['Sơn trắng ngoại thất', 'Gạch/đá giả xi măng xám tầng 1', 'Lam gỗ nhựa nhấn góc', 'Lan can kính cường lực'],
    greeneryLandscape: 'Thảm dây rủ xanh nổi bật tầng 2–3, hai chậu cây đá cân đối tầng trệt, cây hoa trắng sân thượng',
    suitablePurposes: ['Nhà ở gia đình'],
    featureTags: ['woodLouvers', 'pergola', 'lushGreen'],
    architecture: {
      massing: {
        summary: 'Khối nhà ống 3 tầng tỉ lệ gọn gàng, tối ưu mảng xanh đứng trên mặt tiền (kích thước dự kiến)',
        curvedCorners: false,
        steppedMass: false,
        hasSideGarage: false,
        estimatedWidthRangeM: '4–5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng (2 tầng khối chính + tầng 3 sân thượng mái che), bồn cây xây đua góc trái nổi bật',
        observedFloors: 3,
        layoutPattern: 'green-planter-box',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn trắng sáng làm nền nổi bật mảng xanh dây leo và lam gỗ ấm (dự kiến)',
        colorHex: '#F2F2F0',
        materialId: 'paint-pearl',
        label: 'Sơn trắng sáng',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Gạch ốp khổ lớn tông xám xi măng tự nhiên tại mặt tiền tầng 1 (vật liệu dự kiến)',
        hasGroundStone: true,
        materialId: 'concrete-raw',
        colorHex: '#8C8984',
        label: 'Gạch đá xám xi măng tầng 1',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Lam gỗ dọc ốp hốc tường góc trái tầng 1 & 2 kết hợp trần lam gỗ mái thượng',
        enabled: true,
        position: 'left-niche',
        materialId: 'wood-oak',
        colorHex: '#AF7B4B',
        label: 'Lam gỗ nhấn hốc tường & trần mái',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa chính nhôm kính 4 cánh khung đen có ô lấy sáng trên, cửa trượt kính tầng 2',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#2E343B',
        glassTintHex: '#B9CBD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Nhôm kính đen 4 cánh có ô thoáng',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công tầng 2 kết hợp bồn hoa xây và lan can kính trong; sân thượng tầng 3 lan can kính thoáng',
        railingType: 'glass',
        balconyFloors: [2, 3],
        hasWoodCeiling: true,
        label: 'Ban công kính kết hợp bồn cây xây',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái khung thép đen vươn rộng, trần ốp lam gỗ có viền LED hắt sáng sân thượng',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: true,
        label: 'Mái khung thép lam gỗ hắt LED',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Không cổng ngoài; thềm 3 bậc đá xám có đèn hắt mũi bậc và hai chậu cây đối xứng',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#50565D',
        label: 'Không cổng · Bậc tam cấp LED',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn tường hai trụ tầng 1, downlight ban công và đèn LED chạy viền mái thượng',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: true,
        label: 'Đèn LED viền mái & hắt bậc thềm',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Thảm dây rủ xanh dày từ tầng 3 xuống tầng 2, cây hoa sứ trắng sân thượng và chậu đá lối vào',
        density: 'lush',
        hasHangingVines: true,
        hasStreetTrees: false,
        hasRooftopTree: true,
        label: 'Mảng xanh dây rủ & vườn sân thượng',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-4tang-pergola-go',
    name: 'Nhà phố 4 tầng Pergola Sân Thượng',
    shortName: '4 tầng Pergola Gỗ',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_with_Rooftop_Garden-5_495776c7.png',
    source: 'library',
    observedFloors: 4,
    style: 'Hiện đại',
    styleSub: 'Sang trọng đồng trục',
    facadeType: 'Khung đứng ôm trọn tầng 2–3, mảng lam gỗ dọc đồng trục bên trái và bồn cây xây ốp xám',
    roofType: 'Khung thép đen pergola kết hợp trần gỗ',
    balconyTerrace: 'Ban công kính rộng tầng 2–3, sân thượng vườn hoa tầng 4',
    dominantColors: [
      { label: 'Trắng xám sáng', hex: '#EFEFEF' },
      { label: 'Đá xám tự nhiên', hex: '#858380' },
      { label: 'Gỗ sồi đỏ ấm', hex: '#A86E3B' },
    ],
    estimatedMaterials: ['Sơn trắng xám sáng', 'Đá tự nhiên xám tầng trệt', 'Lam gỗ nhựa dọc', 'Trần gỗ ngoài trời & kính cường lực'],
    greeneryLandscape: 'Chậu cây đối xứng tầng 1, hoa giấy/hoa hồng ban công tầng 2–3 và vườn sân thượng tầng 4',
    suitablePurposes: ['Nhà ở gia đình', 'Nhà ở + Văn phòng'],
    featureTags: ['woodLouvers', 'pergola', 'lushGreen'],
    architecture: {
      massing: {
        summary: 'Khối nhà phố 4 tầng cân đối, khỏe khoắn với hệ khung viền đứng hai biên (kích thước dự kiến)',
        curvedCorners: false,
        steppedMass: false,
        hasSideGarage: false,
        estimatedWidthRangeM: '4.5–5.5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '4 tầng (3 tầng ở + sân thượng pergola mái gỗ), mảng lam gỗ thẳng trục bên trái tầng 2–3',
        observedFloors: 4,
        layoutPattern: 'framed-vertical-louvers',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn trắng xám sáng kết hợp chỉ rãnh ngang tinh tế trên tường bên (dự kiến)',
        colorHex: '#EFEFEF',
        materialId: 'paint-pearl',
        label: 'Sơn trắng xám sáng',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá xám vân tự nhiên mặt tiền tầng 1 và mảng bồn hoa xây bê tông/đá xám tầng 3',
        hasGroundStone: true,
        materialId: 'stone-slate',
        colorHex: '#858380',
        label: 'Đá xám tự nhiên tầng 1',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Mảng lam gỗ dọc đồng trục góc trái tầng 2 và tầng 3 tạo điểm nhấn ấm áp',
        enabled: true,
        position: 'left-upper',
        materialId: 'wood-oak',
        colorHex: '#A86E3B',
        label: 'Lam gỗ dọc đồng trục tầng 2–3',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa kính lớn khung nhôm đen tầng 1 và cửa trượt kính rộng 3 cánh tầng 2–3',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#2D3238',
        glassTintHex: '#B7CAD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Hệ cửa nhôm kính đen khổ lớn',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công kính cường lực trong suốt tay vịn mảnh ở tầng 2, 3 và sân thượng tầng 4',
        railingType: 'glass',
        balconyFloors: [2, 3, 4],
        hasWoodCeiling: true,
        label: 'Lan can kính cường lực & trần gỗ ấm',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Pergola khung thép đen chia đôi giữa lam che nắng và trần gỗ đèn LED thanh dài',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: true,
        label: 'Pergola thép đen nửa lam nửa trần gỗ',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Mặt tiền mở trực tiếp bậc thềm đá sáng hắt LED, không bố trí cổng ngoài',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#3B4148',
        label: 'Không cổng · Bậc thềm đá hắt LED',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn tường hai đầu trụ tầng 1–3, downlight trần gỗ và LED thanh trên trần sân thượng',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: true,
        label: 'Đèn tường dọc trục & LED trần sân thượng',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Chậu cây lối vào, bồn hoa ban công rực rỡ tầng 2–3 và vườn cây hoa sứ rợp bóng tầng 4',
        density: 'lush',
        hasHangingVines: true,
        hasStreetTrees: false,
        hasRooftopTree: true,
        label: 'Ban công hoa & vườn sân thượng rộng',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-gara-hong-san-vuon',
    name: 'Nhà phố 3 tầng Gara Hông & Sân Vườn',
    shortName: '3 tầng Có Gara Hông',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_with_Rooftop_Pergola-1_26f3361a.png',
    source: 'library',
    observedFloors: 3,
    style: 'Hiện đại',
    styleSub: 'Mặt tiền rộng có gara',
    facadeType: 'Mặt tiền rộng mở kèm mái che gara bên phải, viền LED chạy ngang dưới ban công',
    roofType: 'Mái bằng + Pergola trần gỗ tầng 3 & mái gara hông',
    balconyTerrace: 'Ban công kính bao góc rộng tầng 2 và sân thượng thoáng tầng 3',
    dominantColors: [
      { label: 'Trắng sữa', hex: '#F1F0EC' },
      { label: 'Đá marble xám', hex: '#7C7E80' },
      { label: 'Gỗ ấm', hex: '#9A6D47' },
    ],
    estimatedMaterials: ['Sơn trắng sữa', 'Đá marble xám tầng trệt', 'Mái sảnh gara khung thép', 'Nhôm kính khổ lớn'],
    greeneryLandscape: 'Thảm cỏ tiểu cảnh bên trái, hai cây bóng mát lớn, đèn trụ sân vườn và dây rủ ban công',
    suitablePurposes: ['Nhà ở gia đình', 'Nghỉ dưỡng'],
    featureTags: ['woodLouvers', 'pergola', 'lushGreen'],
    architecture: {
      massing: {
        summary: 'Khối nhà phố 3 tầng mặt tiền rộng kết hợp mái che gara bên hông phải và sân vườn mở (dự kiến)',
        curvedCorners: false,
        steppedMass: true,
        hasSideGarage: true,
        estimatedWidthRangeM: '6.5–8.5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng mặt tiền thoáng 2 chiều, khối tầng 2 vươn ngang kết hợp mái đón gara tầng trệt',
        observedFloors: 3,
        layoutPattern: 'wide-with-carport',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3500,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn ngoại thất trắng sữa sáng, bề mặt phẳng tối giản (thông số dự kiến)',
        colorHex: '#F1F0EC',
        materialId: 'paint-pearl',
        label: 'Sơn trắng sữa',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá marble xám vân tự nhiên hai mảng tường tầng trệt, sân lát gạch xám rộng đỗ xe',
        hasGroundStone: true,
        materialId: 'stone-slate',
        colorHex: '#7C7E80',
        label: 'Đá marble xám tầng 1',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Mảng lam gỗ nhấn giữa mặt tiền tầng 2 và trần lam gỗ mái thượng pergola',
        enabled: true,
        position: 'center-upper',
        materialId: 'wood-walnut',
        colorHex: '#9A6D47',
        label: 'Lam gỗ nhấn tầng 2 & trần pergola',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Hệ cửa kính cao sát trần ở cả 3 tầng, mở rộng tầm nhìn ra sân vườn trước nhà',
        doorStyle: 'full-height-glass',
        frameColorHex: '#333940',
        glassTintHex: '#B8CBD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Cửa kính khổ lớn sát trần',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công kính không trụ dọc tầng 2–3 tạo cảm giác liền mạch hiện đại',
        railingType: 'glass',
        balconyFloors: [2, 3],
        hasWoodCeiling: true,
        label: 'Ban công kính rộng không trụ',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng kết hợp pergola trần lam gỗ tầng 3 và mái che gara phẳng bên phải',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: true,
        label: 'Pergola tầng 3 + Mái gara bên hông',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Sân đỗ xe mở thoáng không cổng trước, tường rào thấp xám bao phía sau vườn',
        hasGate: false,
        hasSideWall: true,
        style: 'none',
        colorHex: '#7A8087',
        label: 'Sân gara mở + Tường rào cảnh quan',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Dải LED chạy ngang dưới ban công tầng 2 & 3, LED trần gara và hệ đèn trụ sân vườn',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: false,
        label: 'LED viền ban công ngang & đèn trụ vườn',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Vườn cỏ tiểu cảnh bên trái, hai cây xanh tán rộng hai bên và dây rủ ban công tầng 2',
        density: 'lush',
        hasHangingVines: true,
        hasStreetTrees: true,
        hasRooftopTree: false,
        label: 'Sân vườn cỏ xanh & hai cây bóng mát',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-3tang-tran-go-am',
    name: 'Nhà phố 3 tầng Tối Giản Trần Gỗ',
    shortName: '3 tầng Trần Gỗ Ấm',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Townhouse_with_Terraces-1_2fc51f9f.png',
    source: 'library',
    observedFloors: 3,
    style: 'Tối giản',
    styleSub: 'Tinh gọn ấm cúng',
    facadeType: 'Bố cục 3 tầng thẳng mạch, mỗi tầng nhấn trần gỗ ấm hắt LED và lam gỗ góc trái',
    roofType: 'Mái bằng phẳng hiện đại',
    balconyTerrace: 'Ban công kính trong suốt tầng 2 & 3, có bồn cây xây góc tầng 3',
    dominantColors: [
      { label: 'Trắng kem', hex: '#F1EEE9' },
      { label: 'Đá xám be', hex: '#A89F95' },
      { label: 'Gỗ sồi vàng', hex: '#B9834E' },
    ],
    estimatedMaterials: ['Sơn ngoại thất trắng kem', 'Gạch/đá xám be tầng 1', 'Trần giả gỗ ngoài trời', 'Lan can kính cường lực'],
    greeneryLandscape: 'Hai chậu cây cân đối trước cửa, cây cảnh tầng 2 và bồn cây rủ tầng 3',
    suitablePurposes: ['Nhà ở gia đình'],
    featureTags: ['woodLouvers'],
    architecture: {
      massing: {
        summary: 'Khối nhà phố 3 tầng hình hộp vuông vắn, tối ưu chi phí xây dựng cho lô ống tiêu chuẩn (dự kiến)',
        curvedCorners: false,
        steppedMass: false,
        hasSideGarage: false,
        estimatedWidthRangeM: '4–5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng bố cục thẳng hàng gọn gàng, tỷ lệ cửa kính và ban công hài hòa từng tầng',
        observedFloors: 3,
        layoutPattern: 'clean-stacked-box',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn trắng kem ấm dịu mắt, dễ bảo dưỡng ngoại thất (dự kiến)',
        colorHex: '#F1EEE9',
        materialId: 'paint-pearl',
        label: 'Sơn trắng kem',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá/gạch vân nhẹ tông xám be toàn bộ mặt tiền tầng 1 tạo sự sang trọng',
        hasGroundStone: true,
        materialId: 'stone-travertine',
        colorHex: '#A89F95',
        label: 'Đá xám be tầng trệt',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Mảng lam gỗ dọc gọn gàng góc trái tầng 2 và tầng 3 đồng bộ màu trần gỗ',
        enabled: true,
        position: 'left-upper',
        materialId: 'wood-oak',
        colorHex: '#B9834E',
        label: 'Lam gỗ sồi góc trái tầng 2–3',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa kính 4 cánh tầng 1 và cửa trượt kính lớn tầng 2–3 khung nhôm đen',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#2E3339',
        glassTintHex: '#BCCCD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Nhôm kính đen hiện đại',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công kính cường lực tay vịn inox sáng tầng 2 & 3, trần ốp gỗ hắt LED khe',
        railingType: 'glass',
        balconyFloors: [2, 3],
        hasWoodCeiling: true,
        label: 'Ban công kính & trần gỗ hắt LED',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng phẳng gọn gàng che trọn ban công tầng 3',
        roofKind: 'flat',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: false,
        label: 'Mái bằng hiện đại phẳng',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Mặt tiền không cổng, bậc tam cấp đá sáng tích hợp dải LED âm bậc',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#4A5159',
        label: 'Không cổng · Bậc tam cấp LED',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn LED khe trần gỗ các tầng, downlight ấm và đèn tường hai bên cửa trệt',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: true,
        label: 'LED khe trần gỗ & đèn tường ấm',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Hai chậu cây lối vào, cây hoa nhỏ tầng 2 và dây rủ góc ban công tầng 3',
        density: 'moderate',
        hasHangingVines: true,
        hasStreetTrees: false,
        hasRooftopTree: false,
        label: 'Cây chậu ban công vừa phải gọn gàng',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-shophouse-kinh-doanh',
    name: 'Nhà phố 3 tầng Kết Hợp Kinh Doanh',
    shortName: '3 tầng Kinh Doanh',
    houseType: 'shophouse',
    houseTypeLabel: 'Nhà phố · Kinh doanh',
    image: '/assets/aistudio/Modern_Urban_Shophouse_Facade-6_61ccd63e.png',
    source: 'library',
    observedFloors: 3,
    style: 'Hiện đại',
    styleSub: 'Thương mại đô thị',
    facadeType: 'Tầng trệt cửa hàng kính mở rộng + mái hiên bạt kem, tầng 2–3 ở riêng tư lan can sắt dọc',
    roofType: 'Mái bằng + Pergola khung thép tầng 3',
    balconyTerrace: 'Ban công lan can sắt sơn tĩnh điện tầng 2 & ban công giật cấp tầng 3',
    dominantColors: [
      { label: 'Xám kem sáng', hex: '#E6E4DF' },
      { label: 'Đá xi măng xám', hex: '#8F9193' },
      { label: 'Mái hiên be cát', hex: '#D5C7B6' },
    ],
    estimatedMaterials: ['Sơn xám kem', 'Đá giả bê tông xám tầng 1', 'Mái hiên bạt di động', 'Lan can sắt hộp sơn tĩnh điện'],
    greeneryLandscape: 'Vỉa hè lát gạch, hai cây bóng mát trước tường rào và bồn hoa rủ trên ban công tầng 2–3',
    suitablePurposes: ['Ở kết hợp kinh doanh', 'Cho thuê'],
    featureTags: ['business', 'pergola'],
    architecture: {
      massing: {
        summary: 'Khối nhà phố thương mại 3 tầng tách rõ tầng trệt kinh doanh và 2 tầng trên để ở (dự kiến)',
        curvedCorners: false,
        steppedMass: true,
        hasSideGarage: false,
        estimatedWidthRangeM: '4.5–5.5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng, mặt tiền tầng 1 mở rộng tối đa cho cửa hàng với mái hiên bạt cuốn tiện lợi',
        observedFloors: 3,
        layoutPattern: 'commercial-ground-awning',
        hasSymmetry: false,
        estimatedFloorHeightMm: 3600,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn ngoại thất tông xám kem sáng thanh lịch, ít bám bụi mặt đường (dự kiến)',
        colorHex: '#E6E4DF',
        materialId: 'paint-beige',
        label: 'Sơn xám kem sáng',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp gạch/đá tông xám xi măng tầng trệt và dải phân tầng giữa tầng 1–2',
        hasGroundStone: true,
        materialId: 'concrete-raw',
        colorHex: '#8F9193',
        label: 'Đá xám xi măng tầng trệt',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Không sử dụng lam gỗ mặt đứng để giữ mặt tiền thương mại thoáng, dễ gắn bảng hiệu',
        enabled: false,
        position: 'none',
        materialId: 'wood-oak',
        colorHex: '#A8794C',
        label: 'Không lam gỗ (ưu tiên mặt tiền thoáng)',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa kính trưng bày 4 cánh mở rộng toàn mặt tiền tầng trệt kèm mái hiên bạt màu kem cát',
        doorStyle: 'storefront-glass-awning',
        frameColorHex: '#333940',
        glassTintHex: '#C2D1DA',
        hasSecurityBars: false,
        hasAwning: true,
        label: 'Cửa kính thương mại + Mái hiên bạt',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công tầng 2 và tầng 3 dùng lan can sắt hộp nan dọc màu ghi đen bền chắc, thoáng gió',
        railingType: 'iron-bars',
        balconyFloors: [2, 3],
        hasWoodCeiling: false,
        label: 'Lan can sắt nan dọc sơn tĩnh điện',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng kết hợp giàn khung thép che nắng ban công tầng 3',
        roofKind: 'pergola',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: false,
        label: 'Mái bằng + Giàn lam khung thép tầng 3',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Mặt tiền cửa hàng mở trực tiếp ra vỉa hè, hai bên có tường rào thấp gắn đèn',
        hasGate: false,
        hasSideWall: true,
        style: 'none',
        colorHex: '#888C91',
        label: 'Mặt tiền mở ra vỉa hè kinh doanh',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn tường hai trụ tầng 1, đèn trần ban công và đèn trụ tường rào hai bên',
        preset: 'daylight',
        hasCoveLed: false,
        hasStepLed: false,
        label: 'Đèn mặt tiền cửa hàng & ban công',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Hai cây bóng mát vỉa hè, chậu cây lối vào cửa hàng và hoa hồng, dây rủ ban công tầng 2–3',
        density: 'moderate',
        hasHangingVines: true,
        hasStreetTrees: true,
        hasRooftopTree: false,
        label: 'Cây xanh vỉa hè & bồn hoa ban công',
        estimated: true,
      },
    },
  },

  {
    id: 'tp-mai-hien-lan-can-sat',
    name: 'Nhà phố 3 tầng Mái Hiên & Lan Can Sắt',
    shortName: '3 tầng Mái Hiên Thực Tế',
    houseType: 'nha-pho',
    houseTypeLabel: 'Nhà phố',
    image: '/assets/aistudio/Modern_Vietnamese_Townhouse_Facade-2_269e62ba.png',
    source: 'library',
    observedFloors: 3,
    style: 'Tối giản',
    styleSub: 'Thực tế tiết kiệm',
    facadeType: 'Nhà ống thực dụng, cửa sắt kính an ninh 4 cánh + mái hiên che mưa tầng 1',
    roofType: 'Mái bằng + Mái khung thép tấm lấy sáng tầng 3',
    balconyTerrace: 'Ban công thông thoáng tầng 2 và sân phơi/hoa giấy có mái che lấy sáng tầng 3',
    dominantColors: [
      { label: 'Trắng xám nhẹ', hex: '#ECEEEF' },
      { label: 'Đá xám tầng trệt', hex: '#85888B' },
      { label: 'Sắt ghi đen', hex: '#3E454D' },
    ],
    estimatedMaterials: ['Sơn ngoại thất trắng xám', 'Đá ốp tầng 1', 'Cửa sắt kính an ninh', 'Mái hiên tôn & tấm lấy sáng Polycarbonate'],
    greeneryLandscape: 'Cây xanh vỉa hè phía trước, chậu cây tầng trệt, hoa giấy hồng rực trên sân thượng tầng 3',
    suitablePurposes: ['Nhà ở gia đình', 'Cho thuê'],
    featureTags: ['business'],
    architecture: {
      massing: {
        summary: 'Khối nhà ống 3 tầng thực tế phổ biến tại Việt Nam, tối ưu ngân sách và độ bền sử dụng (dự kiến)',
        curvedCorners: false,
        steppedMass: false,
        hasSideGarage: false,
        estimatedWidthRangeM: '4–4.5m (dự kiến)',
        estimated: true,
      },
      floorsAndFacade: {
        summary: '3 tầng mặt tiền gọn chắc, có mái hiên tầng 1 che nắng mưa và sân thượng có mái lấy sáng',
        observedFloors: 3,
        layoutPattern: 'practical-vietnamese-tube',
        hasSymmetry: true,
        estimatedFloorHeightMm: 3300,
        estimated: true,
      },
      wallsAndPaint: {
        summary: 'Sơn trắng xám nhẹ sạch sẽ, phản xạ nhiệt tốt (thông số dự kiến)',
        colorHex: '#ECEEEF',
        materialId: 'paint-pearl',
        label: 'Sơn trắng xám nhẹ',
        estimated: true,
      },
      stoneAndBrick: {
        summary: 'Ốp đá xám bền màu hai mảng tường mặt tiền tầng trệt giúp chống bám bẩn',
        hasGroundStone: true,
        materialId: 'stone-slate',
        colorHex: '#85888B',
        label: 'Đá xám mặt tiền tầng 1',
        estimated: true,
      },
      woodLouvers: {
        summary: 'Không sử dụng lam gỗ để tối ưu chi phí đầu tư và hạn chế bảo trì ngoài trời',
        enabled: false,
        position: 'none',
        materialId: 'wood-oak',
        colorHex: '#A67A4D',
        label: 'Không lam gỗ (tối ưu chi phí)',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Cửa đi sắt hộp 4 cánh chia nan ngang bảo vệ kết hợp kính bên trong + mái hiên sắt tôn tầng 1',
        doorStyle: 'security-bar-iron-glass',
        frameColorHex: '#3E454D',
        glassTintHex: '#BDD0DC',
        hasSecurityBars: true,
        hasAwning: true,
        label: 'Cửa sắt nan ngang + Mái hiên tầng 1',
        estimated: true,
      },
      balconyAndRailing: {
        summary: 'Ban công tầng 2 và tầng 3 dùng lan can sắt nan dọc sơn ghi đen an toàn, chi phí hợp lý',
        railingType: 'iron-bars',
        balconyFloors: [2, 3],
        hasWoodCeiling: false,
        label: 'Lan can sắt nan dọc sơn tĩnh điện',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Mái bằng phía sau kết hợp khung thép tấm lấy sáng polycarbonate che ban công tầng 3',
        roofKind: 'polycarbonate',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: false,
        label: 'Mái bằng + Khung mái lấy sáng tầng 3',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Tích hợp cửa sắt an ninh trực tiếp mặt tiền tầng 1, mở ra vỉa hè gọn gàng',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#3E454D',
        label: 'Cửa sắt bảo vệ tích hợp mặt tiền',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Đèn tường hai bên cửa trệt và đèn ốp trần ban công tầng 1–2 đơn giản, tiết kiệm điện',
        preset: 'daylight',
        hasCoveLed: false,
        hasStepLed: false,
        label: 'Đèn tường & đèn trần ban công gọn gàng',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Cây xanh nhỏ phía trước vỉa hè, chậu cây tầng 1 và giàn hoa giấy hồng nổi bật trên tầng 3',
        density: 'moderate',
        hasHangingVines: true,
        hasStreetTrees: true,
        hasRooftopTree: false,
        label: 'Cây vỉa hè & hoa giấy sân thượng',
        estimated: true,
      },
    },
  },
];

// Session custom uploaded templates (separate from built-ins, never mutates built-in array)
const customSessionTemplates = [];
const resizedThumbCache = new Map();

export function getAllDesignTemplates() {
  return [...customSessionTemplates, ...BUILTIN_DESIGN_TEMPLATES];
}

export function findDesignTemplateById(templateId) {
  if (!templateId) return null;
  return getAllDesignTemplates().find((t) => t.id === templateId) || null;
}

/**
 * Generates and caches a resized PNG/WebP thumbnail on an offscreen canvas (preserves alpha!).
 * Avoids heavy full-resolution decoding inside horizontal scroll strips.
 */
export function getResizedTemplateThumbnail(imageUrl, maxWidth = 340) {
  if (!imageUrl || typeof document === 'undefined') return Promise.resolve(imageUrl);
  const key = `${imageUrl}::${maxWidth}`;
  if (resizedThumbCache.has(key)) {
    return Promise.resolve(resizedThumbCache.get(key));
  }
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      try {
        const w = img.naturalWidth || 1;
        const h = img.naturalHeight || 1;
        if (w <= maxWidth) {
          resizedThumbCache.set(key, imageUrl);
          resolve(imageUrl);
          return;
        }
        const scale = maxWidth / w;
        const tw = Math.max(1, Math.round(w * scale));
        const th = Math.max(1, Math.round(h * scale));
        const canvas = document.createElement('canvas');
        canvas.width = tw;
        canvas.height = th;
        const ctx = canvas.getContext('2d');
        if (ctx) {
          ctx.clearRect(0, 0, tw, th);
          ctx.drawImage(img, 0, 0, tw, th);
          const dataUrl = canvas.toDataURL('image/webp', 0.86);
          const finalUrl = dataUrl.startsWith('data:image/webp') ? dataUrl : canvas.toDataURL('image/png');
          resizedThumbCache.set(key, finalUrl);
          resolve(finalUrl);
          return;
        }
      } catch {
        // Fallback to original image URL safely
      }
      resolve(imageUrl);
    };
    img.onerror = () => resolve(imageUrl);
    img.src = imageUrl;
  });
}

/**
 * Pure metadata-based filtering & ranking against confirmed Stage 01 specs (0 AI calls!).
 * Never mutates user's confirmed requirements; tags closest fallbacks clearly if no exact match exists.
 */
export function filterAndRankDesignTemplates(requirements = {}, { houseType = 'all', chipId = 'all' } = {}) {
  const reqFloors = Number(requirements.floors) || 3;
  const reqStyleLower = String(requirements.style || '').toLowerCase();
  const reqPurposeLower = String(requirements.purpose || '').toLowerCase();
  const reqWidth = Number(requirements.landWidth) || 5;
  const preferredHouseType = requirements.houseTypeId || null;

  const all = getAllDesignTemplates();

  // Apply explicit UI filter chip / houseType
  let pool = all.filter((tpl) => {
    if (houseType && houseType !== 'all' && tpl.houseType !== houseType) {
      return false;
    }
    if (chipId === '3-floors' && tpl.observedFloors !== 3) return false;
    if (chipId === '4-floors' && tpl.observedFloors !== 4) return false;
    if (chipId === 'louvers' && !tpl.featureTags?.includes('woodLouvers')) return false;
    if (chipId === 'garden' && !tpl.featureTags?.includes('lushGreen')) return false;
    if (chipId === 'pergola' && !tpl.featureTags?.includes('pergola')) return false;
    if (chipId === 'business' && !tpl.featureTags?.includes('business')) return false;
    return true;
  });

  let isFallbackPool = false;
  if (pool.length === 0) {
    pool = all;
    isFallbackPool = true;
  }

  const scored = pool.map((tpl, idx) => {
    let score = 0;
    const matchReasons = [];

    if (tpl.source === 'custom-upload') {
      score += 1000;
      matchReasons.unshift('Ảnh mẫu bạn vừa tải lên');
    }

    if (preferredHouseType && tpl.houseType === preferredHouseType) {
      score += 250;
      matchReasons.unshift(`Đúng loại hình ${tpl.houseTypeLabel}`);
    }

    // Floor count match
    if (tpl.observedFloors === reqFloors) {
      score += 8;
      matchReasons.push(`Đúng ${reqFloors} tầng`);
    } else if (Math.abs(tpl.observedFloors - reqFloors) === 1) {
      score += 3;
    }

    // Style match
    const tplStyleLower = `${tpl.style || ''} ${tpl.styleSub || ''}`.toLowerCase();
    if (reqStyleLower && tplStyleLower.includes(reqStyleLower)) {
      score += 5;
      matchReasons.push(`Phong cách ${tpl.style}`);
    } else if (reqStyleLower.includes('hiện đại') && tpl.style === 'Hiện đại') {
      score += 4;
    }

    // Purpose match
    const purposes = (tpl.suitablePurposes || []).map((p) => p.toLowerCase());
    if (reqPurposeLower.includes('kinh doanh') && (tpl.featureTags?.includes('business') || purposes.some((p) => p.includes('kinh doanh')))) {
      score += 7;
      matchReasons.push('Phù hợp kinh doanh');
    } else if (reqPurposeLower.includes('cho thuê') && purposes.some((p) => p.includes('thuê') || p.includes('kinh doanh'))) {
      score += 5;
      matchReasons.push('Tối ưu cho thuê');
    } else if (reqPurposeLower.includes('gia đình') && purposes.some((p) => p.includes('gia đình'))) {
      score += 4;
    }

    // Width match
    if (reqWidth >= 6.5 && tpl.architecture?.massing?.hasSideGarage) {
      score += 5;
      matchReasons.push('Hợp mặt tiền rộng');
    } else if (reqWidth <= 5.5 && !tpl.architecture?.massing?.hasSideGarage) {
      score += 2;
    }

    const exactMatch = tpl.observedFloors === reqFloors || tpl.source === 'custom-upload';
    return {
      tpl,
      score,
      idx,
      exactMatch,
      matchNote: matchReasons[0] || (exactMatch ? 'Phù hợp thông số' : 'Mẫu gần nhất · AI sẽ điều chỉnh'),
    };
  });

  scored.sort((a, b) => b.score - a.score || a.idx - b.idx);

  return {
    items: scored.map((s) => ({
      ...s.tpl,
      matchScore: s.score,
      exactMatch: s.exactMatch,
      matchNote: s.matchNote,
    })),
    isFallbackPool,
    hasExactFloorMatch: scored.some((s) => s.tpl.observedFloors === reqFloors),
  };
}

async function runLocalFacadeAnalyzerWorker(bitmap, origW, origH, requirements) {
  if (typeof Worker === 'undefined' || !bitmap) return null;
  return new Promise((resolve) => {
    let settled = false;
    let worker = null;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      try {
        worker?.terminate();
      } catch {
        // Ignore
      }
      resolve(val);
    };
    const timer = window.setTimeout(() => finish(null), 4000);
    try {
      worker = new Worker(new URL('../workers/facadeAnalyzer.worker.js', import.meta.url), { type: 'module' });
      worker.onmessage = (ev) => {
        window.clearTimeout(timer);
        if (ev.data?.ok && ev.data.analysis) finish(ev.data.analysis);
        else finish(null);
      };
      worker.onerror = () => {
        window.clearTimeout(timer);
        finish(null);
      };
      const id = `cv_${Date.now()}`;
      if (typeof OffscreenCanvas !== 'undefined') {
        worker.postMessage(
          {
            id,
            bitmap,
            width: bitmap.width,
            height: bitmap.height,
            origWidth: origW,
            origHeight: origH,
            reqFloors: requirements.floors,
            reqWidth: requirements.landWidth,
          },
          [bitmap]
        );
      } else {
        const cv = document.createElement('canvas');
        cv.width = bitmap.width || 128;
        cv.height = bitmap.height || 128;
        const c = cv.getContext('2d');
        c?.drawImage(bitmap, 0, 0, cv.width, cv.height);
        const buf = c?.getImageData(0, 0, cv.width, cv.height)?.data?.buffer;
        if (typeof bitmap.close === 'function') bitmap.close();
        if (!buf) {
          finish(null);
          return;
        }
        worker.postMessage(
          {
            id,
            rgbaBuffer: buf,
            width: cv.width,
            height: cv.height,
            origWidth: origW,
            origHeight: origH,
            reqFloors: requirements.floors,
            reqWidth: requirements.landWidth,
          },
          [buf]
        );
      }
    } catch {
      window.clearTimeout(timer);
      finish(null);
    }
  });
}

function buildReadableUploadedTemplateName(fileName, requirements = {}, { styleLabelVi = 'Hiện đại', estFloors = 1 } = {}) {
  const base = String(fileName || '')
    .replace(/\.[^.]+$/, '')
    .replace(/[_-]+/g, ' ')
    .trim();
  const isOpaqueMachineName =
    !base ||
    /^(media|img|image|photo|pic|pxl|dsc|screenshot|screen|z\d+|fb|wa|whatsapp|unnamed|file|ref|download|untitled)\b/i.test(base) ||
    /\d{6,}/.test(base) ||
    /[0-9a-f]{7,}/i.test(base) ||
    !/[a-zA-ZÀ-ỹ]{2,}/.test(base);

  if (!isOpaqueMachineName) {
    return {
      name: `Mẫu tham khảo · ${base.slice(0, 36)}`,
      shortName: base.slice(0, 28),
    };
  }

  const widthM = Number(requirements.landWidth) || 0;
  const purposeLo = String(requirements.purpose || '').toLowerCase();
  const floorsNum = Math.max(1, Number(estFloors) || Number(requirements.floors) || 1);
  let kindLabel = 'Mẫu nhà';
  if (purposeLo.includes('biệt thự')) {
    kindLabel = 'Biệt thự';
  } else if (floorsNum === 1 && widthM >= 6.5) {
    kindLabel = 'Nhà vườn';
  } else if (floorsNum >= 2 && widthM > 0 && widthM <= 6.2) {
    kindLabel = 'Nhà phố';
  }
  const shortTitle = `${kindLabel} ${styleLabelVi} ${floorsNum} tầng`.replace(/\s+/g, ' ').trim();
  return {
    name: `${shortTitle} (Ảnh tham khảo)`,
    shortName: shortTitle,
  };
}

/**
 * Zero-upload local CV analyzer running inside a dedicated Web Worker:
 * extracts silhouette, roof kind, storey count, wood louvers, pool, greenery & color palette
 * strictly on-device without ever sending user images off-browser.
 */
export async function analyzeUploadedReferenceTemplate(file, requirements = {}) {
  const objectUrl = URL.createObjectURL(file);

  let dominantHex = '#EBE6DE';
  let accentHex = '#B8804C';
  let roofHex = '#343C46';
  let stoneHex = '#666D77';
  let aspectRatio = 0.72;
  let workerAnalysis = null;

  try {
    let origW = 400;
    let origH = 500;
    if (typeof createImageBitmap === 'function') {
      const fullBmp = await createImageBitmap(file);
      origW = fullBmp.width || 400;
      origH = fullBmp.height || 500;
      aspectRatio = origW / Math.max(1, origH);
      const scale = Math.min(1, 256 / Math.max(origW, origH, 1));
      const rw = Math.max(48, Math.round(origW * scale));
      const rh = Math.max(48, Math.round(origH * scale));
      const smallBmp = await createImageBitmap(fullBmp, { resizeWidth: rw, resizeHeight: rh });
      if (typeof fullBmp.close === 'function') fullBmp.close();
      workerAnalysis = await runLocalFacadeAnalyzerWorker(smallBmp, origW, origH, requirements);
    }

    if (workerAnalysis?.palette) {
      dominantHex = workerAnalysis.palette.wallHex || dominantHex;
      accentHex = workerAnalysis.palette.woodHex || accentHex;
      roofHex = workerAnalysis.palette.roofHex || roofHex;
      stoneHex = workerAnalysis.palette.stoneHex || stoneHex;
    }
  } catch {
    // Keep neutral architectural defaults if image pixel read fails
  }

  const cfSpec = workerAnalysis?.customFacadeSpec || {
    styleId: 'hien_dai',
    styleLabelVi: requirements.style || 'Hiện đại',
    observedFloors: aspectRatio < 0.7 ? 4 : aspectRatio > 1.35 ? 2 : Number(requirements.floors) || 3,
    roofKind: 'flat',
    roofSlopeDeg: 3,
    wingLayout: 'standard',
    bayCount: 1,
    hasSymmetry: false,
    porticoColumns: 'none',
    hasArches: false,
    hasCornices: false,
    hasPilasters: false,
    windowStyle: 'panoramic',
    frenchGrid: false,
    railingStyle: 'glass',
    hasWarmSoffit: true,
    hasGroundStone: true,
    hasPlanterBoxes: true,
    hasWoodLouvers: true,
    louverSide: 'left',
    hasLeftFin: false,
    curvedCorners: false,
    hasPool: false,
    hasPergola: false,
    hasHangingVines: false,
    greeneryDensity: 'moderate',
    detectedElementsVi: [],
    wallHex: dominantHex,
    roofHex,
    woodHex: accentHex,
    stoneHex,
  };
  const reqFloors = Math.max(1, Number(requirements.floors) || 1);
  const hasWideFront = aspectRatio > 1.15;
  const roofKind = workerAnalysis?.roofKind || cfSpec.roofKind || 'flat';
  const roofTypeLabel = workerAnalysis?.roofTypeLabel || 'Theo ảnh tham khảo người dùng';
  const styleLabelVi = workerAnalysis?.styleLabelVi || cfSpec.styleLabelVi || requirements.style || 'Hiện đại';

  // Never guess or force stock houseType/floors (e.g. "Nhà phố 5 tầng") from local pixel heuristics:
  // custom uploaded references ALWAYS stay neutral until user's prompt & VLM 2D Consultant lock exact specs.
  const customTpl = {
    id: `custom-tpl-${Date.now().toString(36)}`,
    name: 'Thiết kế tùy chỉnh theo ảnh tham khảo',
    shortName: 'Thiết kế tùy chỉnh theo ảnh',
    houseType: null,
    houseTypeLabel: 'Tùy chỉnh theo ảnh người dùng',
    image: objectUrl,
    source: 'custom-upload',
    isCustomUpload: true,
    observedFloors: null,
    style: styleLabelVi,
    styleSub: (cfSpec.detectedElementsVi || []).slice(0, 2).join(' · ') || 'Thiết kế tùy chỉnh theo ảnh tham khảo người dùng',
    facadeType: `Thiết kế tùy chỉnh theo ảnh tham khảo · ${styleLabelVi}`,
    roofKind,
    roofType: roofTypeLabel,
    balconyTerrace:
      cfSpec.railingStyle === 'balustrade'
        ? 'Ban công lan can con tiện cổ điển'
        : cfSpec.railingStyle === 'iron'
        ? 'Ban công lan can sắt nghệ thuật'
        : 'Ban công & cửa kính mặt tiền (trích xuất từ ảnh)',
    customFacadeSpec: cfSpec,
    dominantColors: [
      { label: 'Tông tường ảnh', hex: dominantHex },
      { label: 'Điểm nhấn gỗ/lam', hex: accentHex },
      { label: 'Tông mái ảnh', hex: roofHex },
    ],
    estimatedMaterials: [
      `Sơn tường ${dominantHex} (trích xuất cục bộ)`,
      `Mái ${roofTypeLabel} (${roofHex})`,
      cfSpec.hasWoodLouvers ? `Lam gỗ ${cfSpec.louverSide === 'right' ? 'bên phải' : 'mặt tiền'} (${accentHex})` : 'Ốp đá tầng trệt',
    ],
    greeneryLandscape: cfSpec.hasPool ? 'Bố trí hồ nước & cây xanh theo ảnh gốc' : 'Bố trí cây xanh ban công và lối vào theo tham chiếu',
    suitablePurposes: [requirements.purpose || 'Nhà ở gia đình'],
    featureTags: [
      ...(cfSpec.hasWoodLouvers ? ['woodLouvers'] : []),
      ...(cfSpec.hasPool ? ['pool'] : []),
      ...(cfSpec.curvedCorners ? ['curved'] : []),
    ],
    architecture: {
      massing: {
        summary: `Hình khối dự kiến theo tỷ lệ ảnh (${aspectRatio.toFixed(2)}:1, kiểu ${cfSpec.wingLayout})`,
        curvedCorners: Boolean(cfSpec.curvedCorners),
        steppedMass: cfSpec.wingLayout === 'zigzag',
        hasSideGarage: hasWideFront,
        estimatedWidthRangeM: `${requirements.landWidth || 5}m (theo thông số chốt)`,
        estimated: true,
      },
      floorsAndFacade: {
        summary: 'Đồng bộ số tầng & mặt bằng theo yêu cầu người dùng và Kiến trúc sư Tư vấn 2D',
        observedFloors: reqFloors,
        layoutPattern: cfSpec.wingLayout || 'custom-reference',
        hasSymmetry: Boolean(cfSpec.hasSymmetry),
        estimatedFloorHeightMm: 3400,
        estimated: true,
      },
      wallsAndPaint: {
        summary: `Tông màu tường lấy mẫu cục bộ từ ảnh tải lên (${dominantHex})`,
        colorHex: dominantHex,
        materialId: 'paint-pearl',
        label: 'Màu tường theo ảnh mẫu',
        estimated: true,
      },
      stoneAndBrick: {
        summary: `Vật liệu đá ốp tầng trệt (${stoneHex})`,
        hasGroundStone: true,
        materialId: 'stone-travertine',
        colorHex: stoneHex,
        label: 'Đá ốp tầng trệt (trích xuất ảnh)',
        estimated: true,
      },
      woodLouvers: {
        summary: cfSpec.hasWoodLouvers ? 'Phát hiện hệ lam gỗ mặt tiền từ ảnh tải lên' : 'Lam gỗ trang trí tùy chọn',
        enabled: Boolean(cfSpec.hasWoodLouvers),
        position: `${cfSpec.louverSide || 'left'}-accent`,
        materialId: 'wood-oak',
        colorHex: accentHex,
        label: 'Lam gỗ nhấn (theo ảnh)',
        estimated: true,
      },
      doorsAndWindows: {
        summary: 'Hệ cửa kính khung nhôm tối màu đục lỗ tường thật',
        doorStyle: 'glass-4-panel',
        frameColorHex: '#31373E',
        glassTintHex: '#B8CBD6',
        hasSecurityBars: false,
        hasAwning: false,
        label: 'Cửa nhôm kính (theo ảnh)',
        estimated: true,
      },
      balconyAndRailing: {
        summary:
          cfSpec.railingStyle === 'balustrade'
            ? 'Ban công con tiện cổ điển theo tầng'
            : cfSpec.railingStyle === 'iron'
            ? 'Ban công sắt nghệ thuật theo tầng'
            : 'Ban công lan can kính cường lực theo tầng',
        railingType: cfSpec.curvedCorners ? 'curved-glass' : cfSpec.railingStyle || 'glass',
        balconyFloors: Array.from({ length: Math.max(0, reqFloors - 1) }, (_, i) => i + 2),
        hasWoodCeiling: Boolean(cfSpec.hasWarmSoffit ?? true),
        label:
          cfSpec.railingStyle === 'balustrade'
            ? 'Lan can con tiện'
            : cfSpec.railingStyle === 'iron'
            ? 'Lan can sắt nghệ thuật'
            : 'Ban công lan can kính',
        estimated: true,
      },
      roofAndTerrace: {
        summary: 'Kiểu mái dự kiến dạng mái bằng hiện đại (có thể chọn lại trực quan)',
        roofKind: 'flat',
        roofTypeLabel: 'Mái bằng hiện đại',
        hasRooftopGarden: false,
        label: 'Mái bằng hiện đại (dự kiến)',
        estimated: true,
      },
      gateAndFence: {
        summary: 'Chưa xác định rõ hệ cổng ngoài từ ảnh — đánh dấu thông số dự kiến mặt tiền mở',
        hasGate: false,
        hasSideWall: false,
        style: 'none',
        colorHex: '#3B424A',
        label: 'Cổng / hàng rào (dự kiến)',
        estimated: true,
      },
      exteriorLighting: {
        summary: 'Hệ đèn hắt ngoại thất ánh sáng ấm (dự kiến)',
        preset: 'sunset',
        hasCoveLed: true,
        hasStepLed: false,
        label: 'Chiếu sáng ngoại thất ấm (dự kiến)',
        estimated: true,
      },
      greeneryLandscape: {
        summary: 'Cây xanh ban công & chậu lối vào (dự kiến)',
        density: 'moderate',
        hasHangingVines: false,
        hasStreetTrees: false,
        hasRooftopTree: false,
        label: 'Cây xanh cảnh quan (dự kiến)',
        estimated: true,
      },
    },
  };

  customSessionTemplates.unshift(customTpl);
  return customTpl;
}

/**
 * Parses targeted Vietnamese modification requests in chat for an active selected template.
 * ONLY returns patches for explicitly requested components — never replaces the whole architecture!
 * Example: "Giữ nguyên mẫu này nhưng đổi tường sang màu kem, bỏ lam gỗ và thêm ban công tầng 2."
 */
export function parseTemplateChatModifications(text = '') {
  const lower = String(text || '').toLowerCase().trim();
  if (!lower) return null;

  const edits = {};
  const appliedDescriptions = [];

  // 1. Wall color
  if (lower.includes('màu kem') || lower.includes('tường kem') || lower.includes('tường sang kem')) {
    edits.wallColor = { hex: '#E9DFCE', label: 'Kem ấm', materialId: 'paint-beige' };
    appliedDescriptions.push('đổi màu tường sang Kem ấm');
  } else if (lower.includes('trắng sứ') || lower.includes('tường trắng') || lower.includes('màu trắng')) {
    edits.wallColor = { hex: '#F3F1EC', label: 'Trắng sứ', materialId: 'paint-pearl' };
    appliedDescriptions.push('đổi màu tường sang Trắng sứ');
  } else if (lower.includes('beige') || lower.includes('màu be')) {
    edits.wallColor = { hex: '#D8C7B2', label: 'Beige cát', materialId: 'paint-beige' };
    appliedDescriptions.push('đổi màu tường sang Beige cát');
  } else if (lower.includes('xám') && (lower.includes('tường') || lower.includes('sơn'))) {
    edits.wallColor = { hex: '#949CA4', label: 'Xám Titanium', materialId: 'paint-titanium' };
    appliedDescriptions.push('đổi màu tường sang Xám Titanium');
  }

  // 2. Wood louvers (add / remove / change)
  if (/(bỏ|xóa|không dùng|tắt)\s+(hệ\s+)?lam gỗ/i.test(lower)) {
    edits.woodLouvers = { enabled: false, label: 'Đã bỏ lam gỗ' };
    appliedDescriptions.push('bỏ hệ lam gỗ mặt tiền');
  } else if (/(thêm|giữ|đổi|lắp|dùng)\s+(hệ\s+)?lam gỗ/i.test(lower)) {
    edits.woodLouvers = { enabled: true, materialId: 'wood-oak', colorHex: '#B28352', label: 'Lam gỗ sồi ấm' };
    appliedDescriptions.push('bổ sung lam gỗ trang trí');
  }

  // 3. Stone / Brick cladding
  if (lower.includes('gạch thẻ') || lower.includes('ốp gạch')) {
    edits.stoneAndBrick = { hasGroundStone: true, materialId: 'brick-arch', colorHex: '#B6785D', label: 'Gạch thẻ ngoại thất' };
    appliedDescriptions.push('đổi ốp mặt tiền sang gạch thẻ');
  } else if (lower.includes('đá marble') || lower.includes('đá trắng')) {
    edits.stoneAndBrick = { hasGroundStone: true, materialId: 'marble-calacatta', colorHex: '#EAE6DF', label: 'Đá Marble sáng' };
    appliedDescriptions.push('đổi đá ốp sang Marble sáng');
  } else if (lower.includes('ốp đá') || lower.includes('đá travertine') || lower.includes('đá tự nhiên')) {
    edits.stoneAndBrick = { hasGroundStone: true, materialId: 'stone-travertine', colorHex: '#C9B9A3', label: 'Đá tự nhiên Travertine' };
    appliedDescriptions.push('đổi đá ốp sang đá tự nhiên Travertine');
  }

  // 4. Balcony & Railing
  if (lower.includes('thêm ban công') || lower.includes('mở rộng ban công')) {
    const flMatch = lower.match(/ban công\s*tầng\s*(\d)/);
    const floorNum = flMatch ? Number(flMatch[1]) : 2;
    edits.balconyNote = `Thêm / mở rộng ban công tầng ${floorNum}`;
    edits.railing = { railingType: 'glass', addFloor: floorNum, label: `Ban công kính (mở rộng tầng ${floorNum})` };
    appliedDescriptions.push(`thêm ban công tầng ${floorNum}`);
  }
  if (lower.includes('lan can sắt')) {
    edits.railing = { ...(edits.railing || {}), railingType: 'iron-bars', label: 'Lan can sắt nan dọc' };
    appliedDescriptions.push('đổi lan can sang sắt nan dọc');
  } else if (lower.includes('lan can kính bo cong')) {
    edits.railing = { ...(edits.railing || {}), railingType: 'curved-glass', label: 'Lan can kính bo cong' };
    appliedDescriptions.push('đổi lan can sang kính bo cong');
  } else if (lower.includes('lan can kính')) {
    edits.railing = { ...(edits.railing || {}), railingType: 'glass', label: 'Lan can kính cường lực' };
    appliedDescriptions.push('đổi lan can sang kính cường lực');
  }

  // 5. Doors & Glass
  if (lower.includes('cửa kính') || lower.includes('kính trà') || lower.includes('nhôm đồng')) {
    const isBronze = lower.includes('trà') || lower.includes('đồng');
    edits.glassDoors = isBronze
      ? { frameColorHex: '#56473B', glassTintHex: '#C5B39C', label: 'Nhôm đồng kính trà' }
      : { frameColorHex: '#2C3137', glassTintHex: '#B6CAD6', label: 'Nhôm đen kính lớn' };
    appliedDescriptions.push(`cập nhật hệ cửa kính (${edits.glassDoors.label})`);
  }

  // 6. Roof
  if (lower.includes('mái nhật')) {
    edits.roof = { roofKind: 'japanese', roofTypeLabel: 'Mái Nhật dốc nhẹ', label: 'Mái Nhật dốc nhẹ' };
    appliedDescriptions.push('đổi mái sang Mái Nhật');
  } else if (lower.includes('mái thái')) {
    edits.roof = { roofKind: 'thai', roofTypeLabel: 'Mái Thái', label: 'Mái Thái' };
    appliedDescriptions.push('đổi mái sang Mái Thái');
  } else if (lower.includes('pergola') || lower.includes('giàn lam mái')) {
    edits.roof = { roofKind: 'pergola', roofTypeLabel: 'Mái bằng hiện đại', label: 'Mái bằng + Pergola lam gỗ' };
    appliedDescriptions.push('bổ sung giàn Pergola sân thượng');
  } else if (lower.includes('mái bằng')) {
    edits.roof = { roofKind: 'flat', roofTypeLabel: 'Mái bằng hiện đại', label: 'Mái bằng hiện đại' };
    appliedDescriptions.push('đổi sang Mái bằng hiện đại');
  }

  // 7. Gate
  if (/(bỏ|không làm|không có)\s+cổng/i.test(lower)) {
    edits.gate = { hasGate: false, style: 'none', label: 'Mặt tiền mở (không cổng)' };
    appliedDescriptions.push('bỏ cổng ngoài');
  } else if (/(thêm|làm|có)\s+cổng/i.test(lower)) {
    edits.gate = { hasGate: true, style: 'slatted-iron', label: 'Cổng sắt nan dọc' };
    appliedDescriptions.push('thêm cổng sắt nan dọc phía trước');
  }

  // 8. Greenery
  if (/(bỏ|ít|giảm)\s+cây/i.test(lower)) {
    edits.greenery = { density: 'minimal', hasHangingVines: false, label: 'Cây xanh tối giản' };
    appliedDescriptions.push('giảm mật độ cây xanh');
  } else if (/(thêm|nhiều)\s+cây/i.test(lower) || lower.includes('dây leo')) {
    edits.greenery = { density: 'lush', hasHangingVines: true, label: 'Cây xanh rậm & dây rủ' };
    appliedDescriptions.push('bổ sung cây xanh & dây rủ ban công');
  }

  // 9. Lighting
  if (lower.includes('đèn đêm') || lower.includes('ban đêm') || lower.includes('thêm đèn')) {
    edits.lighting = { preset: 'night', hasCoveLed: true, label: 'Đèn ngoại thất đêm nổi bật' };
    appliedDescriptions.push('tăng cường hệ đèn ngoại thất đêm');
  } else if (lower.includes('hoàng hôn') || lower.includes('ánh sáng ấm')) {
    edits.lighting = { preset: 'sunset', hasCoveLed: true, label: 'Ánh sáng hoàng hôn vàng ấm' };
    appliedDescriptions.push('chỉnh ánh sáng hoàng hôn ấm');
  } else if (lower.includes('ban ngày')) {
    edits.lighting = { preset: 'daylight', hasCoveLed: false, label: 'Ánh sáng ban ngày tự nhiên' };
    appliedDescriptions.push('chỉnh ánh sáng ban ngày');
  }

  if (appliedDescriptions.length === 0) return null;
  return { edits, appliedDescriptions };
}

/**
 * Merges a template's base 11-group architecture with any user visual/chat edits
 * to produce the canonical structured architectural spec used by Stage 02 2D, CAD Agent, and 3D Studio.
 */
export function resolveTemplateArchitecture(template, customEdits = {}) {
  if (!template || !template.architecture) return null;
  const base = JSON.parse(JSON.stringify(template.architecture));
  const e = customEdits || {};

  if (e.wallColor) {
    base.wallsAndPaint = {
      ...base.wallsAndPaint,
      colorHex: e.wallColor.hex || base.wallsAndPaint.colorHex,
      materialId: e.wallColor.materialId || base.wallsAndPaint.materialId,
      label: e.wallColor.label || base.wallsAndPaint.label,
      customImageUrl: e.wallColor.customImageUrl || null,
      userModified: true,
    };
  }
  if (e.stoneAndBrick) {
    base.stoneAndBrick = {
      ...base.stoneAndBrick,
      hasGroundStone: e.stoneAndBrick.hasGroundStone !== undefined ? e.stoneAndBrick.hasGroundStone : true,
      materialId: e.stoneAndBrick.materialId || base.stoneAndBrick.materialId,
      colorHex: e.stoneAndBrick.colorHex || base.stoneAndBrick.colorHex,
      label: e.stoneAndBrick.label || base.stoneAndBrick.label,
      customImageUrl: e.stoneAndBrick.customImageUrl || null,
      userModified: true,
    };
  }
  if (e.woodLouvers) {
    base.woodLouvers = {
      ...base.woodLouvers,
      enabled: Boolean(e.woodLouvers.enabled),
      materialId: e.woodLouvers.materialId || base.woodLouvers.materialId,
      colorHex: e.woodLouvers.colorHex || base.woodLouvers.colorHex,
      label: e.woodLouvers.label || (e.woodLouvers.enabled ? 'Lam gỗ trang trí' : 'Đã bỏ lam gỗ'),
      customImageUrl: e.woodLouvers.customImageUrl || null,
      userModified: true,
    };
  }
  if (e.glassDoors) {
    base.doorsAndWindows = {
      ...base.doorsAndWindows,
      frameColorHex: e.glassDoors.frameColorHex || base.doorsAndWindows.frameColorHex,
      glassTintHex: e.glassDoors.glassTintHex || base.doorsAndWindows.glassTintHex,
      label: e.glassDoors.label || base.doorsAndWindows.label,
      userModified: true,
    };
  }
  if (e.railing) {
    const nextFloors = Array.isArray(base.balconyAndRailing.balconyFloors)
      ? [...base.balconyAndRailing.balconyFloors]
      : [2, 3];
    if (e.railing.addFloor && !nextFloors.includes(e.railing.addFloor)) {
      nextFloors.push(e.railing.addFloor);
      nextFloors.sort((a, b) => a - b);
    }
    base.balconyAndRailing = {
      ...base.balconyAndRailing,
      railingType: e.railing.railingType || base.balconyAndRailing.railingType,
      balconyFloors: nextFloors,
      label: e.railing.label || base.balconyAndRailing.label,
      userModified: true,
    };
  }
  if (e.roof) {
    base.roofAndTerrace = {
      ...base.roofAndTerrace,
      roofKind: e.roof.roofKind || base.roofAndTerrace.roofKind,
      roofTypeLabel: e.roof.roofTypeLabel || base.roofAndTerrace.roofTypeLabel,
      label: e.roof.label || base.roofAndTerrace.label,
      userModified: true,
    };
  }
  if (e.gate) {
    base.gateAndFence = {
      ...base.gateAndFence,
      hasGate: Boolean(e.gate.hasGate),
      style: e.gate.style || (e.gate.hasGate ? 'slatted-iron' : 'none'),
      label: e.gate.label || base.gateAndFence.label,
      userModified: true,
    };
  }
  if (e.greenery) {
    base.greeneryLandscape = {
      ...base.greeneryLandscape,
      density: e.greenery.density || base.greeneryLandscape.density,
      hasHangingVines:
        e.greenery.hasHangingVines !== undefined
          ? e.greenery.hasHangingVines
          : e.greenery.density === 'lush',
      label: e.greenery.label || base.greeneryLandscape.label,
      userModified: true,
    };
  }
  if (e.lighting) {
    base.exteriorLighting = {
      ...base.exteriorLighting,
      preset: e.lighting.preset || base.exteriorLighting.preset,
      hasCoveLed:
        e.lighting.hasCoveLed !== undefined ? e.lighting.hasCoveLed : e.lighting.preset !== 'daylight',
      label: e.lighting.label || base.exteriorLighting.label,
      userModified: true,
    };
  }

  return base;
}
