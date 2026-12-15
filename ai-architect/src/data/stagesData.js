/**
 * Complete data architecture for the 10-Stage AI Architect Workflow.
 * Pure Vanilla JS module — zero framework dependencies.
 */

export const BUILD_SEQUENCE_STEPS = [
  'Đọc thông số công trình từ giai đoạn 01',
  'Khởi tạo hệ lưới tọa độ khu đất',
  'Vẽ nét sáng chân công trình & ranh giới',
  'Định vị nút tọa độ & kích thước trục',
  'Kết nối khung dây không gian 3D',
  'Bút AI vẽ dọc cạnh hình khối kiến trúc',
  'Đẩy khối công trình từng tầng từ dưới lên',
  'Quét ánh sáng champagne lên toàn bộ mô hình',
  'Chuyển khung dây sang mô hình đất sét trắng xám',
  'Áp vật liệu, màu sắc, cửa kính, ánh sáng & sân vườn',
];

export const HOLOGRAPHIC_MODELS = [
  {
    id: 'holo-townhouse-3f',
    label: 'Nhà phố 3 tầng',
    categoryId: 'nha-pho',
    src: '/assets/aistudio/Modern_Translucent_Townhouse_with_Balconies-2_47f3532b.png',
    floors: 3,
    defaultSize: '5 × 20m',
  },
  {
    id: 'holo-shophouse',
    label: 'Nhà phố Shophouse',
    categoryId: 'nha-pho',
    src: '/assets/aistudio/Holographic_Modern_Shophouse_Facade-6_2f6b2107.png',
    floors: 4,
    defaultSize: '5 × 20m',
  },
  {
    id: 'holo-villa-pool',
    label: 'Villa có hồ bơi',
    categoryId: 'villa',
    src: '/assets/aistudio/Translucent_Modern_Villa_with_Pool_c9953097.png',
    floors: 2,
    defaultSize: '10 × 20m',
  },
  {
    id: 'holo-villa-jp',
    label: 'Biệt thự mái Nhật',
    categoryId: 'biet-thu',
    src: '/assets/aistudio/Glowing_Modern_Villa_Architectural_Model-3_a372f95f.png',
    floors: 2,
    defaultSize: '8 × 15m',
  },
  {
    id: 'holo-bungalow-mod',
    label: 'Nhà cấp 4 hiện đại',
    categoryId: 'nha-cap-4',
    src: '/assets/aistudio/Holographic_Modular_House_Render_c85fa31f.png',
    floors: 1,
    defaultSize: '8 × 15m',
  },
  {
    id: 'holo-gable',
    label: 'Nhà mái chữ A',
    categoryId: 'nha-cap-4',
    src: '/assets/aistudio/Holographic_Modern_Gable_House-1_f844ec12.png',
    floors: 1,
    defaultSize: '6 × 18m',
  },
  {
    id: 'holo-garden',
    label: 'Nhà vườn thoáng mát',
    categoryId: 'nha-vuon',
    src: '/assets/aistudio/Translucent_Wireframe_Garden_House-4_4b6041ce.png',
    floors: 1,
    defaultSize: '10 × 20m',
  },
  {
    id: 'holo-row',
    label: 'Nhà phố liên kế',
    categoryId: 'nha-pho',
    src: '/assets/aistudio/Holographic_Modern_Townhouse_Row-5_4d2d2cb6.png',
    floors: 3,
    defaultSize: '5 × 20m',
  },
  {
    id: 'holo-apartment',
    label: 'Căn hộ mini',
    categoryId: 'nha-pho',
    src: '/assets/aistudio/Glowing_Translucent_Modern_Apartment_Building-2_71a791f2.png',
    floors: 5,
    defaultSize: '8 × 15m',
  },
  {
    id: 'holo-boarding',
    label: 'Nhà trọ 2 tầng',
    categoryId: 'nha-cap-4',
    src: '/assets/aistudio/Translucent_Two-Story_Boarding_House_Model-1_ab24dfce.png',
    floors: 2,
    defaultSize: '6 × 18m',
  },
];

export const INTERIOR_ROOM_RENDERS = {
  living: '/src/assets/images/interior_living_room_1796961979866.jpg',
  kitchen: '/src/assets/images/interior_kitchen_dining_1796961980950.jpg',
  master: '/src/assets/images/interior_master_bedroom_1796961982891.jpg',
  bedroom2: '/src/assets/images/interior_master_bedroom_1796961982891.jpg',
  bathroom: '/src/assets/images/interior_living_room_1796961979866.jpg',
};

export const WORKFLOW_STAGES = [
  {
    id: 1,
    code: '01',
    title: 'Phân tích yêu cầu',
    shortTitle: 'Yêu cầu',
    output: 'Thông số công trình',
    refTools: 'AI Agent',
    defaultTab: '3d',
    aiCostVnd: 0,
    aiEnvLabel: 'AI Architect Requirement Agent',
    aiStatusTitle: 'AI đang phân tích yêu cầu và dựng hình khối sơ bộ...',
    aiSteps: [
      'Đọc diện tích đất, số tầng và nhu cầu công năng',
      'Kiểm tra mật độ xây dựng & hệ số sử dụng đất',
      'Dựng hình khối kiến trúc sơ bộ và thông số công trình',
    ],
    outputFormats: ['JSON', 'PDF'],
  },
  {
    id: 2,
    code: '02',
    title: 'Thiết kế ngoại thất',
    shortTitle: 'Ngoại thất',
    output: 'Hình ảnh, mô hình 3D ngoại thất sơ bộ',
    refTools: 'Blender, SketchUp',
    defaultTab: 'image',
    aiCostVnd: 0,
    aiEnvLabel: 'Blender / SketchUp Viewport Simulation',
    aiStatusTitle: 'AI đang dựng mặt tiền, ánh sáng và vật liệu ngoại thất...',
    aiSteps: [
      'Tạo hình khối mặt tiền, ban công và hệ mái',
      'Áp vật liệu sơn, đá, gỗ, cửa nhôm kính theo phong cách',
      'Kết xuất phối cảnh ánh sáng tự nhiên đa góc nhìn',
    ],
    outputFormats: ['PNG', 'JPG', 'GLB'],
  },
  {
    id: 3,
    code: '03',
    title: 'Ước tính ngân sách sơ bộ',
    shortTitle: 'Ngân sách',
    output: 'Khoảng chi phí từng hạng mục',
    refTools: 'AI, Cost Engine',
    defaultTab: 'docs',
    aiCostVnd: 0,
    aiEnvLabel: 'AI Construction Cost Engine v2.4',
    aiStatusTitle: 'AI đang phân tích suất đầu tư & khoảng chi phí sơ bộ...',
    aiSteps: [
      'Tổng hợp diện tích sàn xây dựng theo số tầng và mái',
      'Đối chiếu đơn giá thị trường cho móng, hoàn thiện, MEP, nội thất',
      'Cân đối hạng mục dự phòng và cảnh báo vượt ngân sách',
    ],
    outputFormats: ['PDF', 'XLSX'],
  },
  {
    id: 4,
    code: '04',
    title: 'Mặt bằng 2D',
    shortTitle: 'Mặt bằng 2D',
    output: 'Bản vẽ công năng từng tầng',
    refTools: 'AutoCAD, LibreCAD',
    defaultTab: '2d',
    aiCostVnd: 50000,
    aiEnvLabel: 'AutoCAD / LibreCAD 2D Drafting Engine',
    aiStatusTitle: 'AI đang bố trí công năng và vẽ bản vẽ mặt bằng 2D...',
    aiSteps: [
      'Chia lưới trục kết cấu và phân khu giao thông đứng',
      'Bố trí phòng khách, bếp, phòng ngủ, WC & giếng trời',
      'Ghi kích thước chi tiết và kiểm tra thông gió tự nhiên',
    ],
    outputFormats: ['DXF', 'DWG', 'PDF'],
  },
  {
    id: 5,
    code: '05',
    title: 'Mô hình 3D & BIM',
    shortTitle: '3D & BIM',
    output: 'Mô hình kiến trúc chi tiết',
    refTools: 'Revit, FreeCAD, Bonsai',
    defaultTab: '3d',
    aiCostVnd: 80000,
    aiEnvLabel: 'Revit / FreeCAD / Bonsai OpenBIM',
    aiStatusTitle: 'AI đang dựng mô hình kiến trúc 3D/BIM chi tiết...',
    aiSteps: [
      'Chuyển hóa mặt bằng 2D thành tường, sàn, cửa IFC có tham số',
      'Cấu hình chiều cao tầng, cao độ trần, cầu thang & thông tầng',
      'Tối ưu liên kết không gian và xuất cấu trúc BIM',
    ],
    outputFormats: ['IFC', 'GLB', 'DWG'],
  },
  {
    id: 6,
    code: '06',
    title: 'Phối cảnh & nội thất',
    shortTitle: 'Nội thất',
    output: 'Thiết kế nội thất từng phòng',
    refTools: 'Blender, 3ds Max',
    defaultTab: 'image',
    aiCostVnd: 70000,
    aiEnvLabel: 'Blender Cycles / 3ds Max Interior Studio',
    aiStatusTitle: 'AI đang thiết kế nội thất và chiếu sáng từng phòng...',
    aiSteps: [
      'Bố trí đồ nội thất chuẩn nhân trắc học theo từng không gian',
      'Phối vật liệu gỗ sồi, đá travertine, vải bố và ánh sáng ấm',
      'Đồng bộ danh mục vật dụng vào ước tính chi phí nội thất',
    ],
    outputFormats: ['PNG', 'PDF', 'DWG'],
  },
  {
    id: 7,
    code: '07',
    title: 'Kết cấu',
    shortTitle: 'Kết cấu',
    output: 'Móng, cột, dầm, sàn, mái',
    refTools: 'ETABS, SAFE, Tekla',
    defaultTab: '3d',
    aiCostVnd: 80000,
    aiEnvLabel: 'ETABS / SAFE / Tekla Structural Solver',
    aiStatusTitle: 'AI đang tính toán tải trọng và dựng khung kết cấu...',
    aiSteps: [
      'Lập sơ đồ tính khung bê tông cốt thép theo số tầng',
      'Chọn phương án móng, tiết diện cột, dầm, sàn và thép chủ',
      'Kiểm tra độ võng, khả năng chịu lực và điều kiện an toàn',
    ],
    outputFormats: ['DWG', 'IFC', 'PDF'],
  },
  {
    id: 8,
    code: '08',
    title: 'Hệ thống MEP',
    shortTitle: 'MEP',
    output: 'Điện, nước, hệ thống kỹ thuật',
    refTools: 'Revit MEP',
    defaultTab: '3d',
    aiCostVnd: 60000,
    aiEnvLabel: 'Revit MEP Routing & Clash Analyzer',
    aiStatusTitle: 'AI đang đi tuyến điện, cấp thoát nước & điều hòa MEP...',
    aiSteps: [
      'Bố trí tủ điện, lộ chiếu sáng, ổ cắm và hệ thống điều hòa',
      'Thiết kế trục cấp nước sạch, thoát nước thải và nước mưa',
      'Chạy kiểm tra xung đột (Clash Detection) với dầm & cột kết cấu',
    ],
    outputFormats: ['DWG', 'IFC', 'PDF'],
  },
  {
    id: 9,
    code: '09',
    title: 'Dự toán & BOQ',
    shortTitle: 'Dự toán & BOQ',
    output: 'Khối lượng, vật tư, nhân công',
    refTools: 'BIM Quantity Takeoff',
    defaultTab: 'docs',
    aiCostVnd: 50000,
    aiEnvLabel: 'BIM Quantity Takeoff & BOQ Engine',
    aiStatusTitle: 'AI đang bóc tách khối lượng BIM và lập bảng dự toán...',
    aiSteps: [
      'Trích xuất khối lượng bê tông, cốt thép, tường gạch, sơn từ BIM',
      'Tổng hợp vật tư MEP, thiết bị hoàn thiện và đồ nội thất',
      'Tách đơn giá vật tư, nhân công và đối chiếu ngân sách mục tiêu',
    ],
    outputFormats: ['XLSX', 'PDF'],
  },
  {
    id: 10,
    code: '10',
    title: 'Hồ sơ & Bàn giao',
    shortTitle: 'Hồ sơ & Bàn giao',
    output: 'Bộ hồ sơ thiết kế hoàn chỉnh',
    refTools: 'CAD/BIM, PDF',
    defaultTab: 'docs',
    aiCostVnd: 60000,
    aiEnvLabel: 'CAD / BIM Documentation Packager',
    aiStatusTitle: 'AI đang đóng gói bộ hồ sơ thi công hoàn chỉnh...',
    aiSteps: [
      'Xuất đồng bộ bản vẽ kiến trúc, kết cấu, MEP và nội thất',
      'Gắn khung tên, ký hiệu kỹ thuật và bảng bóc tách dự toán',
      'Kiểm tra tính nhất quán bộ hồ sơ trước bàn giao kỹ sư rà soát',
    ],
    outputFormats: ['DWG', 'IFC', 'XLSX', 'PDF', 'ZIP'],
  },
];

export const STAGE01_OPTIONS = {
  landSizes: [
    { label: '5 × 20m', width: 5, length: 20 },
    { label: '6 × 18m', width: 6, length: 18 },
    { label: '8 × 15m', width: 8, length: 15 },
    { label: '10 × 20m', width: 10, length: 20 },
  ],
  floors: [1, 2, 3, 4],
  bedrooms: [2, 3, 4, 5],
  styles: ['Hiện đại', 'Tối giản', 'Mái Nhật', 'Nhiệt đới', 'Tân cổ điển'],
  budgets: [
    { label: '1,2 tỷ', value: 1200 },
    { label: '1,6 tỷ', value: 1600 },
    { label: '1,8 tỷ', value: 1800 },
    { label: '2,5 tỷ', value: 2500 },
    { label: '3,5 tỷ+', value: 3500 },
  ],
  purposes: ['Nhà ở gia đình', 'Ở kết hợp kinh doanh', 'Nghỉ dưỡng', 'Cho thuê'],
};

export const EXTERIOR_OPTIONS = {
  angles: [
    { id: 'front', label: 'Mặt tiền', tiltY: 0, tiltX: 0, scale: 1.0 },
    { id: 'angle', label: 'Góc nghiêng 3/4', tiltY: -12, tiltX: 2, scale: 1.03 },
    { id: 'rear', label: 'Mặt sau & sân vườn', tiltY: 12, tiltX: 1, scale: 1.02 },
    { id: 'overview', label: 'Tổng thể 360°', tiltY: -6, tiltX: 7, scale: 0.96 },
  ],
  paintColors: [
    { id: 'pearl', label: 'Trắng sứ ngọc', hex: '#F3EFE8', filter: 'none' },
    { id: 'warm-beige', label: 'Kem ấm Beige', hex: '#DCCAB4', filter: 'sepia(0.14) saturate(1.06)' },
    { id: 'titanium', label: 'Xám Titanium', hex: '#8A939C', filter: 'saturate(0.84) contrast(1.04)' },
    { id: 'sandstone', label: 'Cát sa thạch', hex: '#C7B299', filter: 'sepia(0.22) brightness(0.98)' },
    { id: 'slate-warm', label: 'Ghi đá hiện đại', hex: '#636D77', filter: 'brightness(0.92) contrast(1.08)' },
  ],
  facadeMaterials: [
    { id: 'Sơn', label: 'Sơn ngoại thất', costDelta: 0 },
    { id: 'Đá', label: 'Đá Travertine', costDelta: 55 },
    { id: 'Gỗ', label: 'Gỗ nhựa / Lam gỗ', costDelta: 40 },
    { id: 'Gạch', label: 'Gạch thẻ kiến trúc', costDelta: 28 },
  ],
  doorMaterials: [
    { id: 'Nhôm kính', label: 'Nhôm kính Xingfa', costDelta: 0 },
    { id: 'Gỗ', label: 'Gỗ tự nhiên Lim/Sồi', costDelta: 65 },
    { id: 'Thép', label: 'Thép vân gỗ chống cháy', costDelta: 22 },
  ],
  roofTypes: ['Mái bằng hiện đại', 'Mái Nhật dốc nhẹ', 'Mái Thái'],
  extras: [
    { id: 'balconyGreen', label: 'Ban công cây xanh', costDelta: 18 },
    { id: 'glassRailing', label: 'Lan can kính cường lực', costDelta: 24 },
    { id: 'smartGate', label: 'Cổng & hàng rào hiện đại', costDelta: 35 },
    { id: 'gardenLight', label: 'Chiếu sáng sân vườn', costDelta: 15 },
  ],
};

export const BUDGET_TIERS = [
  { id: 'saving', label: 'Tiết kiệm', multiplier: 0.85, desc: 'Vật tư tiêu chuẩn tốt, tối ưu chi phí hoàn thiện' },
  { id: 'standard', label: 'Tiêu chuẩn', multiplier: 1.0, desc: 'Cân bằng thẩm mỹ, độ bền và chi phí đầu tư' },
  { id: 'premium', label: 'Cao cấp', multiplier: 1.26, desc: 'Vật liệu nhập khẩu, nội thất thiết kế riêng' },
];

export const INITIAL_FLOORPLANS = {
  1: [
    { id: 'f1-frontyard', name: 'Sân trước & Gara', x: 10, y: 12, w: 120, h: 176, color: 'rgba(180,214,174,0.22)', kind: 'outdoor' },
    { id: 'f1-living', name: 'Phòng khách', x: 132, y: 12, w: 176, h: 112, color: 'rgba(244,217,174,0.20)', kind: 'living' },
    { id: 'f1-stair', name: 'Cầu thang + Giếng trời', x: 310, y: 12, w: 72, h: 94, color: 'rgba(212,194,173,0.32)', kind: 'stair' },
    { id: 'f1-kitchen', name: 'Bếp + Ăn', x: 132, y: 126, w: 250, h: 62, color: 'rgba(232,206,166,0.22)', kind: 'kitchen' },
    { id: 'f1-bed1', name: 'Phòng ngủ 1', x: 384, y: 12, w: 132, h: 112, color: 'rgba(195,212,226,0.22)', kind: 'bedroom' },
    { id: 'f1-wc1', name: 'WC 1', x: 384, y: 126, w: 66, h: 62, color: 'rgba(166,204,224,0.24)', kind: 'wc' },
    { id: 'f1-backyard', name: 'Sân sau', x: 518, y: 12, w: 72, h: 176, color: 'rgba(180,214,174,0.22)', kind: 'outdoor' },
  ],
  2: [
    { id: 'f2-balcony', name: 'Ban công', x: 10, y: 12, w: 66, h: 176, color: 'rgba(180,214,174,0.22)', kind: 'outdoor' },
    { id: 'f2-master', name: 'Phòng ngủ Master', x: 78, y: 12, w: 214, h: 126, color: 'rgba(244,217,174,0.24)', kind: 'bedroom' },
    { id: 'f2-wc-m', name: 'WC Master', x: 78, y: 140, w: 112, h: 48, color: 'rgba(166,204,224,0.24)', kind: 'wc' },
    { id: 'f2-stair', name: 'Cầu thang', x: 294, y: 12, w: 78, h: 96, color: 'rgba(212,194,173,0.32)', kind: 'stair' },
    { id: 'f2-corridor', name: 'Hành lang chung', x: 192, y: 110, w: 180, h: 78, color: 'rgba(247,245,240,0.12)', kind: 'corridor' },
    { id: 'f2-bed2', name: 'Phòng ngủ 2', x: 374, y: 12, w: 148, h: 120, color: 'rgba(195,212,226,0.22)', kind: 'bedroom' },
    { id: 'f2-wc2', name: 'WC 2', x: 374, y: 134, w: 86, h: 54, color: 'rgba(166,204,224,0.24)', kind: 'wc' },
    { id: 'f2-void', name: 'Thông tầng sau', x: 524, y: 12, w: 66, h: 176, color: 'rgba(244,217,174,0.12)', kind: 'outdoor' },
  ],
  3: [
    { id: 'f3-terrace', name: 'Sân thượng trước', x: 10, y: 12, w: 148, h: 176, color: 'rgba(180,214,174,0.24)', kind: 'outdoor' },
    { id: 'f3-worship', name: 'Phòng thờ', x: 160, y: 12, w: 134, h: 112, color: 'rgba(244,217,174,0.24)', kind: 'living' },
    { id: 'f3-stair', name: 'Cầu thang & Giếng trời', x: 296, y: 12, w: 76, h: 98, color: 'rgba(212,194,173,0.32)', kind: 'stair' },
    { id: 'f3-bed3', name: 'Phòng ngủ 3 / Làm việc', x: 374, y: 12, w: 142, h: 116, color: 'rgba(195,212,226,0.22)', kind: 'bedroom' },
    { id: 'f3-laundry', name: 'Giặt phơi & Kho', x: 374, y: 130, w: 142, h: 58, color: 'rgba(166,204,224,0.22)', kind: 'wc' },
    { id: 'f3-garden', name: 'Sân phơi sau', x: 518, y: 12, w: 72, h: 176, color: 'rgba(180,214,174,0.20)', kind: 'outdoor' },
  ],
};

export const BIM_PARAM_GROUPS = [
  {
    id: 'floors',
    label: 'Tầng',
    params: [
      { key: 'floorHeight', label: 'Chiều cao tầng 1', unit: 'm', min: 3.0, max: 4.5, step: 0.1 },
      { key: 'ceilingHeight', label: 'Chiều cao trần thạch cao', unit: 'm', min: 2.7, max: 3.9, step: 0.1 },
    ],
    aiNote: 'Tầng 1 nên cao 3,6m – 3,9m (trần hoàn thiện 3,1m – 3,3m) để không gian phòng khách thoáng và dễ bố trí ống điều hòa âm trần.',
  },
  {
    id: 'doors',
    label: 'Cửa đi',
    params: [
      { key: 'mainDoorWidth', label: 'Rộng cửa chính', unit: 'm', min: 1.8, max: 3.6, step: 0.1 },
      { key: 'mainDoorHeight', label: 'Cao cửa chính', unit: 'm', min: 2.2, max: 3.0, step: 0.1 },
    ],
    aiNote: 'Cửa chính rộng 2,6m × cao 2,6m giúp lấy sáng sâu vào phòng khách nhà phố mặt tiền 5m.',
  },
  {
    id: 'windows',
    label: 'Cửa sổ',
    params: [
      { key: 'windowRatio', label: 'Tỷ lệ mở kính mặt tiền', unit: '%', min: 25, max: 75, step: 5 },
    ],
    aiNote: 'Tỷ lệ kính 45–55% kết hợp kính hộp Low-E cân bằng ánh sáng tự nhiên và giảm tải nhiệt điều hòa.',
  },
  {
    id: 'walls',
    label: 'Tường',
    params: [
      { key: 'extWallThickness', label: 'Bề dày tường bao', unit: 'mm', min: 150, max: 250, step: 50 },
    ],
    aiNote: 'Tường bao dày 200mm tăng khả năng cách nhiệt hướng Tây và chống thấm vượt trội so với tường 100mm.',
  },
  {
    id: 'stairs',
    label: 'Cầu thang',
    params: [
      { key: 'stairWidth', label: 'Bề rộng vế thang', unit: 'm', min: 0.9, max: 1.3, step: 0.05 },
    ],
    aiNote: 'Vế thang 1,05m – 1,10m với 21 bậc đạt bước đi êm, an toàn cho gia đình có trẻ nhỏ và người lớn tuổi.',
  },
  {
    id: 'balcony',
    label: 'Ban công',
    params: [
      { key: 'balconyDepth', label: 'Độ vươn ban công', unit: 'm', min: 0.9, max: 1.6, step: 0.1 },
    ],
    aiNote: 'Độ vươn 1,2m tuân thủ chỉ giới xây dựng phổ biến, đủ trồng bồn cây và chắn nắng xiên.',
  },
  {
    id: 'roof',
    label: 'Mái',
    params: [
      { key: 'roofSlope', label: 'Độ dốc thoát nước mái', unit: '%', min: 2, max: 30, step: 2 },
    ],
    aiNote: 'Mái bằng có lớp chống nóng + độ dốc 2–4% thuận tiện đặt bồn nước năng lượng mặt trời và dàn nóng điều hòa.',
  },
  {
    id: 'spaces',
    label: 'Không gian',
    params: [
      { key: 'skylightArea', label: 'Diện tích giếng trời', unit: 'm²', min: 2.0, max: 8.0, step: 0.5 },
    ],
    aiNote: 'Giếng trời 4,0 m² đặt giữa nhà tạo đối lưu không khí liên tục từ tầng trệt lên mái.',
  },
];

export const INTERIOR_ROOMS = [
  {
    id: 'living',
    label: 'Phòng khách',
    area: '22 m²',
    image: INTERIOR_ROOM_RENDERS.living,
    defaultItems: [
      { id: 'it-sofa', name: 'Sofa chữ L vải Bouclé', x: 34, y: 68, rot: 0, material: 'Vải kem cao cấp', price: 32 },
      { id: 'it-table', name: 'Bàn trà gỗ Óc chó', x: 52, y: 74, rot: 0, material: 'Gỗ tự nhiên', price: 12 },
      { id: 'it-lamp', name: 'Đèn đứng tối giản', x: 14, y: 62, rot: 0, material: 'Kim loại đen mờ', price: 6.5 },
      { id: 'it-wall', name: 'Vách ốp Travertine + Lam gỗ', x: 38, y: 36, rot: 0, material: 'Đá Travertine & Sồi', price: 48 },
    ],
  },
  {
    id: 'kitchen',
    label: 'Bếp + Ăn',
    area: '18 m²',
    image: INTERIOR_ROOM_RENDERS.kitchen,
    defaultItems: [
      { id: 'it-island', name: 'Đảo bếp đá Travertine', x: 36, y: 66, rot: 0, material: 'Đá nguyên khối', price: 38 },
      { id: 'it-dining', name: 'Bàn ăn 6 ghế gỗ Sồi', x: 74, y: 72, rot: 0, material: 'Gỗ Sồi + Nỉ ấm', price: 28 },
      { id: 'it-cabinet', name: 'Hệ tủ bếp chữ I kịch trần', x: 42, y: 42, rot: 0, material: 'Veneer Óc chó', price: 64 },
      { id: 'it-pendant', name: 'Đèn thả Champagne nghệ thuật', x: 74, y: 28, rot: 0, material: 'Hợp kim mạ mờ', price: 11 },
    ],
  },
  {
    id: 'master',
    label: 'Phòng ngủ Master',
    area: '24 m²',
    image: INTERIOR_ROOM_RENDERS.master,
    defaultItems: [
      { id: 'it-bed', name: 'Giường bọc nỉ Linen 1m8', x: 48, y: 70, rot: 0, material: 'Vải Linen beige', price: 26 },
      { id: 'it-headboard', name: 'Vách đầu giường lam gỗ LED', x: 54, y: 38, rot: 0, material: 'Gỗ Sồi + LED ấm', price: 29 },
      { id: 'it-wardrobe', name: 'Tủ áo cánh kính trà', x: 86, y: 52, rot: 0, material: 'Nhôm đen & Kính cường lực', price: 42 },
      { id: 'it-chair', name: 'Ghế đọc sách góc cửa sổ', x: 31, y: 64, rot: 12, material: 'Gỗ sồi + Da lộn', price: 8.5 },
    ],
  },
  {
    id: 'bedroom2',
    label: 'Phòng ngủ 2',
    area: '14 m²',
    image: INTERIOR_ROOM_RENDERS.bedroom2,
    defaultItems: [
      { id: 'it-bed2', name: 'Giường gỗ tối giản 1m6', x: 48, y: 68, rot: 0, material: 'Gỗ Sồi tự nhiên', price: 18 },
      { id: 'it-desk2', name: 'Bàn học & làm việc', x: 28, y: 62, rot: 0, material: 'MDF lõi xanh phủ Melamine', price: 9 },
      { id: 'it-ward2', name: 'Tủ áo âm tường', x: 84, y: 50, rot: 0, material: 'Gỗ công nghiệp An Cường', price: 24 },
    ],
  },
  {
    id: 'bathroom',
    label: 'Phòng tắm',
    area: '5 m²',
    image: INTERIOR_ROOM_RENDERS.living,
    defaultItems: [
      { id: 'it-lavabo', name: 'Tủ Lavabo đá chống ẩm', x: 34, y: 62, rot: 0, material: 'Đá nhân tạo Quartz', price: 14 },
      { id: 'it-shower', name: 'Vách kính tắm đứng', x: 68, y: 52, rot: 0, material: 'Kính cường lực 10mm', price: 12 },
      { id: 'it-sanitary', name: 'Thiết bị vệ sinh thông minh', x: 52, y: 74, rot: 0, material: 'Sứ kháng khuẩn', price: 19 },
    ],
  },
];

export const INTERIOR_TONES = [
  { id: 'warm-champagne', label: 'Beige & Champagne', filter: 'none' },
  { id: 'bright-minimal', label: 'Trắng sáng tối giản', filter: 'brightness(1.06) saturate(0.86)' },
  { id: 'warm-oak', label: 'Gỗ sồi ấm áp', filter: 'sepia(0.14) saturate(1.12)' },
  { id: 'titanium-zen', label: 'Titanium hiện đại', filter: 'saturate(0.75) contrast(1.06)' },
];

export const INTERIOR_LIGHTING = [
  { id: 'daylight', label: 'Ánh sáng ban ngày', filter: 'brightness(1.02)' },
  { id: 'golden', label: 'Hoàng hôn ấm 3000K', filter: 'sepia(0.16) brightness(0.97)' },
  { id: 'evening', label: 'Đèn đêm hắt trần', filter: 'brightness(0.86) contrast(1.12)' },
];

export const FOUNDATION_COMPARISON = [
  {
    id: 'don',
    name: 'Móng đơn',
    pros: 'Chi phí thấp, thi công nhanh',
    cons: 'Chỉ phù hợp đất tốt, tải trọng nhỏ (1–2 tầng)',
    costFactor: 0.78,
    minSafeFloors: 1,
    maxSafeFloors: 2,
  },
  {
    id: 'bang',
    name: 'Móng băng',
    pros: 'Chịu lực đồng đều, phù hợp nhà phố 2–3 tầng đất trung bình',
    cons: 'Chi phí trung bình cao hơn móng đơn',
    costFactor: 1.0,
    minSafeFloors: 1,
    maxSafeFloors: 4,
  },
  {
    id: 'coc',
    name: 'Móng cọc',
    pros: 'Chịu tải rất cao, an toàn tuyệt đối cho đất yếu hoặc nhà ≥ 3 tầng',
    cons: 'Chi phí cao nhất, cần thiết bị ép/khoan cọc chuyên dụng',
    costFactor: 1.32,
    minSafeFloors: 1,
    maxSafeFloors: 6,
  },
];

export const STRUCTURAL_LAYERS = [
  {
    id: 'mong',
    label: 'Móng',
    spec: 'Móng băng bê tông cốt thép 2 phương',
    detail: 'Chiều sâu chôn móng -1,6m, đài dầm móng 350×700mm truyền tải xuống nền đất ổn định.',
  },
  {
    id: 'cot',
    label: 'Cột',
    spec: 'Cột BTCT tiết diện 220×300mm · 6Ø18',
    detail: 'Hệ 8 cột trục biên bố trí gọn trong tường 200mm, không lộ góc cạnh trong phòng.',
  },
  {
    id: 'dam',
    label: 'Dầm',
    spec: 'Dầm chính 220×400mm · Dầm phụ 200×300mm',
    detail: 'Vượt nhịp 5,0m không cần cột giữa nhà, đảm bảo không gian thông thoáng.',
  },
  {
    id: 'san',
    label: 'Sàn',
    spec: 'Sàn BTCT dày 120mm · 2 lớp thép Ø10 a150',
    detail: 'Sàn âm khu vực WC sâu 50mm dễ đi ống thoát nước và chống thấm.',
  },
  {
    id: 'mai',
    label: 'Mái',
    spec: 'Sàn mái BTCT chống thấm + lớp chống nóng',
    detail: 'Tích hợp hệ dầm biên đỡ mái che giếng trời và bồn nước kỹ thuật.',
  },
];

export const MEP_SYSTEMS = [
  {
    id: 'electric',
    label: 'Điện',
    color: '#F4D9AE',
    summary: 'Tủ điện tổng 3 pha / 1 pha, dây Cadivi chống cháy, Aptomat chống giật RCBO từng tầng.',
    devices: [
      { id: 'mep-e1', name: 'Tủ điện tổng Tầng 1', x: 24, y: 58, info: 'Tủ âm tường Schneider 24 module, tích hợp chống sét lan truyền SPD và RCBO 30mA.', altPrice: 'Tiêu chuẩn: 6,5 triệu · Cao cấp: 11 triệu' },
      { id: 'mep-e2', name: 'Cụm ổ cắm & công tắc', x: 52, y: 42, info: 'Ổ cắm 3 chấu tiếp địa cao độ +0,4m, công tắc cao độ +1,25m an toàn cho trẻ em.', altPrice: 'Panasonic: 18 triệu · Legrand: 31 triệu' },
    ],
  },
  {
    id: 'lighting',
    label: 'Chiếu sáng',
    color: '#FFF1C8',
    summary: 'Đèn Downlight CRI>90 3000K/4000K kết hợp LED dây hắt trần tạo chiều sâu kiến trúc.',
    devices: [
      { id: 'mep-l1', name: 'Lộ LED hắt trần phòng khách', x: 38, y: 26, info: 'LED dây 12W/m ánh sáng 3000K ấm, nguồn Meanwell bền bỉ.', altPrice: 'Rạng Đông: 14 triệu · Philips: 24 triệu' },
    ],
  },
  {
    id: 'waterSupply',
    label: 'Cấp nước',
    color: '#9BD2F2',
    summary: 'Ống PPR chịu nhiệt Bình Minh/Tiền Phong, bơm tăng áp biến tần và thái dương năng trên mái.',
    devices: [
      { id: 'mep-ws1', name: 'Trục cấp nước nóng lạnh PPR', x: 70, y: 34, info: 'Ống PPR D25–D32 hàn nhiệt, chịu áp suất 20 bar, giữ nhiệt tốt cho hệ năng lượng mặt trời.', altPrice: 'Tiền Phong: 22 triệu · Vesbo Đức: 36 triệu' },
    ],
  },
  {
    id: 'waterDrain',
    label: 'Thoát nước',
    color: '#7FB7BE',
    summary: 'Tách riêng tuyến thoát nước mưa, thoát phân (bể phốt 3 ngăn) và thoát xám có bẫy mỡ bếp.',
    devices: [
      { id: 'mep-wd1', name: 'Hộp kỹ thuật thoát nước D110', x: 76, y: 66, info: 'Ống uPVC Class 2 bọc cách âm giảm ồn xả nước giữa các tầng.', altPrice: 'Bình Minh uPVC: 19 triệu · Ống giảm âm: 29 triệu' },
    ],
  },
  {
    id: 'hvac',
    label: 'Điều hòa',
    color: '#D5E5EE',
    summary: 'Hệ điều hòa Multi Inverter / âm trần nối ống gió phòng khách + cục bộ phòng ngủ.',
    devices: [
      { id: 'mep-ac1', name: 'Dàn lạnh âm trần & ống đồng', x: 48, y: 68, info: 'Ống đồng dày 0.71mm bọc bảo ôn Superlon, ống thoát nước ngưng đi độ dốc 1,5%.', altPrice: 'Daikin Inverter: 68 triệu · Mitsubishi Heavy: 76 triệu' },
    ],
  },
  {
    id: 'other',
    label: 'Hệ thống khác',
    color: '#E5C69B',
    summary: 'Mạng LAN Cat6 từng tầng, Wifi Mesh, Camera an ninh cổng & sân sau, báo khói PCCC gia đình.',
    devices: [
      { id: 'mep-o1', name: 'Tủ mạng & Camera AI an ninh', x: 18, y: 28, info: 'Cáp mạng âm tường Cat6 đi ống luồn riêng tránh nhiễu điện, kèm đầu báo khói quang học.', altPrice: 'Gói tiêu chuẩn: 16 triệu · Smart Home đầy đủ: 45 triệu' },
    ],
  },
];

export const MEP_CLASHES = [
  {
    id: 'clash-1',
    severity: 'warning',
    title: 'Ống thoát nước WC Tầng 2 giao cắt dầm phụ D2-3',
    location: 'Trục B-2 · Cao độ +3,45m',
    fix: 'Dịch hộp kỹ thuật sang phải 120mm và đặt ống chờ xuyên dầm có gia cường thép đai.',
  },
  {
    id: 'clash-2',
    severity: 'info',
    title: 'Ống đồng điều hòa gần sát máng dây điện chính',
    location: 'Hành lang Tầng 2 · Cao độ +6,70m',
    fix: 'Tách khoảng cách tối thiểu 150mm và hạ cao độ ống thoát ngưng thêm 40mm.',
  },
];

export const STAGE10_CATEGORIES = [
  { id: 'all', label: 'Tất cả hồ sơ' },
  { id: 'arch', label: 'Kiến trúc' },
  { id: 'structure', label: 'Kết cấu' },
  { id: 'mep', label: 'MEP' },
  { id: 'render', label: 'Phối cảnh' },
  { id: 'boq', label: 'Bóc tách & Dự toán' },
];

export const STAGE10_DELIVERABLES = [
  {
    id: 'doc-arch',
    docCategory: 'arch',
    title: 'Hồ sơ kiến trúc',
    formats: ['PDF', 'TXT'],
    pages: '28 bản vẽ',
    size: '14,2 MB',
    summary: 'Mặt bằng định vị, mặt bằng công năng Tầng 1–3, mặt đứng, mặt cắt A-A/B-B, chi tiết cầu thang & vệ sinh.',
  },
  {
    id: 'doc-bim',
    docCategory: 'arch',
    title: 'Mô hình kiến trúc BIM',
    formats: ['JSON', 'TXT'],
    pages: 'LOD 350',
    size: '26,8 MB',
    summary: 'Mô hình tham số cấu kiện tường, cửa, sàn, mái đồng bộ từ Giai đoạn 05 (xuất dữ liệu tham số chuẩn hóa).',
  },
  {
    id: 'doc-interior',
    docCategory: 'render',
    title: 'Phối cảnh & Hồ sơ nội thất',
    formats: ['PDF', 'PNG'],
    pages: '18 bản vẽ + 12 ảnh',
    size: '42,5 MB',
    summary: 'Phối cảnh 3D từng phòng, bảng mã vật liệu gỗ/đá/vải, danh mục đồ nội thất và kịch bản chiếu sáng.',
  },
  {
    id: 'doc-structure',
    docCategory: 'structure',
    title: 'Hồ sơ kết cấu',
    formats: ['PDF', 'TXT'],
    pages: '22 bản vẽ',
    size: '11,6 MB',
    summary: 'Mặt bằng móng, định vị cột, kết cấu dầm sàn từng tầng, chi tiết cốt thép cầu thang & bảng thống kê thép.',
  },
  {
    id: 'doc-mep',
    docCategory: 'mep',
    title: 'Hồ sơ điện nước (MEP)',
    formats: ['PDF', 'TXT'],
    pages: '19 bản vẽ',
    size: '9,8 MB',
    summary: 'Sơ đồ nguyên lý cấp điện, chiếu sáng, cấp thoát nước, điều hòa thông gió và báo cáo kiểm tra xung đột.',
  },
  {
    id: 'doc-boq',
    docCategory: 'boq',
    title: 'Bảng bóc tách vật tư',
    formats: ['CSV'],
    pages: '124 hạng mục',
    size: '1,4 MB',
    summary: 'Bóc tách khối lượng trực tiếp từ mô hình BIM: bê tông, cốt thép, xây trát, gạch ốp lát, sơn và vật tư MEP.',
  },
  {
    id: 'doc-estimate',
    docCategory: 'boq',
    title: 'Bảng dự toán thi công',
    formats: ['CSV', 'PDF'],
    pages: '14 trang',
    size: '2,1 MB',
    summary: 'Tổng hợp đơn giá vật tư, nhân công, chi phí dự phòng và biểu đồ phân bổ ngân sách theo giai đoạn thi công.',
  },
  {
    id: 'doc-zip',
    docCategory: 'all',
    title: 'Toàn bộ hồ sơ công trình',
    formats: ['TXT', 'CSV'],
    pages: 'Trọn bộ 7 gói hồ sơ',
    size: '108,4 MB',
    summary: 'Gói tổng hợp hồ sơ dự án để gửi kỹ sư có chứng chỉ hành nghề rà soát và thẩm định trước khi thi công.',
  },
];

export const INTERIOR_FURNITURE_CATEGORIES = [
  {
    id: 'sofa',
    label: 'Sofa',
    items: [
      { name: 'Sofa Bouclé chữ L', material: 'Vải kem Bouclé', price: 32, swatch: '#EDE6DB' },
      { name: 'Sofa da Cognac ấm', material: 'Da bò Ý màu bò', price: 46, swatch: '#A67249' },
      { name: 'Sofa góc tối giản', material: 'Nỉ xám Titanium', price: 27, swatch: '#848C94' },
    ],
  },
  {
    id: 'table',
    label: 'Bàn ghế',
    items: [
      { name: 'Bàn trà Travertine', material: 'Đá Travertine nguyên khối', price: 15, swatch: '#D8CAB6' },
      { name: 'Bàn ăn 6 ghế gỗ Sồi', material: 'Gỗ Sồi tự nhiên', price: 28, swatch: '#C29768' },
      { name: 'Ghế thư giãn Lounge', material: 'Gỗ Óc chó + Da', price: 14, swatch: '#7A583E' },
    ],
  },
  {
    id: 'bed',
    label: 'Giường',
    items: [
      { name: 'Giường bọc Linen 1m8', material: 'Vải Linen beige', price: 26, swatch: '#DDD2C2' },
      { name: 'Giường gỗ Sồi Nhật', material: 'Gỗ Sồi tự nhiên', price: 22, swatch: '#C4996B' },
    ],
  },
  {
    id: 'cabinet',
    label: 'Tủ',
    items: [
      { name: 'Tủ áo cánh kính trà', material: 'Nhôm đen & Kính trà', price: 42, swatch: '#596169' },
      { name: 'Tủ bếp chữ I kịch trần', material: 'Veneer Óc chó', price: 64, swatch: '#6F5039' },
    ],
  },
  {
    id: 'curtain',
    label: 'Rèm cửa',
    items: [
      { name: 'Rèm 2 lớp voan kem', material: 'Vải Linen cản sáng 90%', price: 11, swatch: '#EAE3D8' },
      { name: 'Rèm cầu vồng tự động', material: 'Vải dệt Hàn Quốc', price: 14, swatch: '#C6BEB4' },
    ],
  },
  {
    id: 'lamp',
    label: 'Đèn',
    items: [
      { name: 'Đèn thả Champagne', material: 'Hợp kim mạ vàng mờ', price: 11, swatch: '#E8CDA4' },
      { name: 'Đèn đứng tối giản', material: 'Kim loại đen mờ', price: 6.5, swatch: '#3C4249' },
    ],
  },
  {
    id: 'floor',
    label: 'Sàn',
    items: [
      { name: 'Sàn gỗ xương cá', material: 'Gỗ Sồi kỹ thuật 15mm', price: 36, swatch: '#BA8F63' },
      { name: 'Gạch Travertine 80×80', material: 'Granite vân đá mờ', price: 24, swatch: '#D6C8B6' },
    ],
  },
  {
    id: 'wall',
    label: 'Tường',
    items: [
      { name: 'Vách lam gỗ + đá', material: 'Gỗ Sồi + Travertine', price: 44, swatch: '#C7A074' },
      { name: 'Sơn hiệu ứng bê tông', material: 'Sơn hiệu ứng Stucco', price: 16, swatch: '#9A9EA3' },
    ],
  },
  {
    id: 'ceiling',
    label: 'Trần',
    items: [
      { name: 'Trần giật cấp LED hắt', material: 'Thạch cao + LED 3000K', price: 19, swatch: '#F4EDE0' },
      { name: 'Trần ốp gỗ ấm phòng khách', material: 'Gỗ Sồi tự nhiên', price: 28, swatch: '#BA8E62' },
    ],
  },
  {
    id: 'decor',
    label: 'Đồ trang trí',
    items: [
      { name: 'Thảm dệt thủ công', material: 'Len tự nhiên beige', price: 8.5, swatch: '#DFD5C7' },
      { name: 'Cây xanh nội thất & chậu đá', material: 'Bàng Singapore + Chậu gốm', price: 4.5, swatch: '#6B8864' },
    ],
  },
];
