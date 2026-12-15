/**
 * Complete 10-Stage AI Architect Workflow Definitions,
 * Domain Options, and Live Cost / Quantity Takeoff Engine.
 */

export const WORKFLOW_STAGES = [
  {
    id: 1,
    code: '01',
    shortName: 'Yêu cầu',
    title: 'Phân tích yêu cầu',
    output: 'Thông số công trình',
    toolRef: 'AI Agent',
    aiCostTokens: 0,
    aiActionLabel: 'AI đang phân tích yêu cầu và trích xuất thông số công trình...',
    aiSteps: [
      'Đọc mô tả ngôn ngữ tự nhiên & tệp tham khảo',
      'Xác định quy mô khu đất, số tầng & mật độ xây dựng',
      'Thiết lập danh mục phòng công năng & ràng buộc ngân sách',
      'Khởi tạo hình khối kiến trúc sơ bộ',
    ],
    nextCta: 'Tiếp tục thiết kế ngoại thất',
  },
  {
    id: 2,
    code: '02',
    shortName: 'Ngoại thất',
    title: 'Thiết kế ngoại thất',
    output: 'Hình ảnh, mô hình 3D ngoại thất sơ bộ',
    toolRef: 'Blender · SketchUp',
    aiCostTokens: 15,
    aiActionLabel: 'AI đang dựng hình khối và vật liệu mặt tiền 3D...',
    aiSteps: [
      'Dựng khung khối công trình trong không gian Blender',
      'Áp vật liệu sơn, đá, gỗ & hệ cửa nhôm kính',
      'Cân chỉnh ánh sáng tự nhiên & bóng đổ cảnh quan',
      'Xuất phối cảnh đa góc nhìn để chỉnh sửa trực tiếp',
    ],
    nextCta: 'Sang ước tính ngân sách',
  },
  {
    id: 3,
    code: '03',
    shortName: 'Ngân sách',
    title: 'Ước tính ngân sách sơ bộ',
    output: 'Khoảng chi phí từng hạng mục',
    toolRef: 'AI · Cost Engine',
    aiCostTokens: 5,
    aiActionLabel: 'Cost Engine đang phân tích suất đầu tư theo m² sàn...',
    aiSteps: [
      'Tổng hợp tổng diện tích sàn xây dựng & hệ số mái/móng',
      'Áp đơn giá vật liệu mặt tiền và gói hoàn thiện',
      'Phân bổ 6 hạng mục ngân sách & dự phòng rủi ro',
      'Đối chiếu với ngân sách mục tiêu của chủ đầu tư',
    ],
    nextCta: 'Sang thiết kế mặt bằng 2D',
  },
  {
    id: 4,
    code: '04',
    shortName: 'Mặt bằng 2D',
    title: 'Mặt bằng 2D',
    output: 'Bản vẽ công năng từng tầng',
    toolRef: 'AutoCAD · LibreCAD',
    aiCostTokens: 20,
    aiActionLabel: 'AI đang triển khai bản vẽ mặt bằng CAD 2D từng tầng...',
    aiSteps: [
      'Vẽ lưới trục định vị & kích thước phủ bì công trình',
      'Bố trí phân khu chức năng, cầu thang & lõi WC',
      'Kiểm tra lối đi, thông gió chéo & chiếu sáng tự nhiên',
      'Xuất lớp bản vẽ kỹ thuật sẵn sàng định dạng DXF/DWG',
    ],
    nextCta: 'Dựng mô hình 3D/BIM',
  },
  {
    id: 5,
    code: '05',
    shortName: '3D & BIM',
    title: 'Mô hình 3D & BIM',
    output: 'Mô hình kiến trúc chi tiết',
    toolRef: 'Revit · FreeCAD · Bonsai',
    aiCostTokens: 30,
    aiActionLabel: 'AI đang dựng mô hình kiến trúc BIM chi tiết...',
    aiSteps: [
      'Đồng bộ mặt bằng 2D lên cao độ từng tầng & trần',
      'Tạo cấu kiện thông minh: tường, cửa đi, cửa sổ, cầu thang',
      'Dựng mặt cắt kiến trúc, giếng trời & mái dốc',
      'Kiểm tra xung đột hình học và xuất dữ liệu IFC/GLB',
    ],
    nextCta: 'Thiết kế phối cảnh & nội thất',
  },
  {
    id: 6,
    code: '06',
    shortName: 'Nội thất',
    title: 'Phối cảnh & nội thất',
    output: 'Thiết kế nội thất từng phòng',
    toolRef: 'Blender · 3ds Max',
    aiCostTokens: 25,
    aiActionLabel: 'AI đang bố trí nội thất & ánh sáng từng không gian...',
    aiSteps: [
      'Thiết lập bảng tone màu và vật liệu gỗ, đá, vải',
      'Bố trí đồ nội thất chủ đạo theo nhân trắc học',
      'Tính toán ánh sáng tự nhiên & đèn chiếu điểm',
      'Cập nhật dự toán nội thất theo cấu hình đã chọn',
    ],
    nextCta: 'Sang thiết kế kết cấu',
  },
  {
    id: 7,
    code: '07',
    shortName: 'Kết cấu',
    title: 'Kết cấu',
    output: 'Móng, cột, dầm, sàn, mái',
    toolRef: 'ETABS · SAFE · Tekla',
    aiCostTokens: 35,
    aiActionLabel: 'AI đang mô phỏng khung kết cấu chịu lực từ móng đến mái...',
    aiSteps: [
      'Truyền tải trọng sàn, tường, mái xuống hệ cột và móng',
      'Phân tích nội lực khung bê tông cốt thép trên ETABS',
      'Bố trí tiết diện cột, dầm chính, sàn & lồng thép gia cường',
      'Kiểm tra độ võng, ổn định và điều kiện an toàn chịu lực',
    ],
    nextCta: 'Sang thiết kế điện nước MEP',
  },
  {
    id: 8,
    code: '08',
    shortName: 'MEP',
    title: 'Hệ thống MEP',
    output: 'Điện, nước, hệ thống kỹ thuật',
    toolRef: 'Revit MEP',
    aiCostTokens: 25,
    aiActionLabel: 'AI đang đi tuyến điện, chiếu sáng, cấp thoát nước & điều hòa...',
    aiSteps: [
      'Bố trí tủ điện tổng, ổ cắm, công tắc & tuyến chiếu sáng',
      'Thiết kế trục hộp kỹ thuật cấp nước PPR & thoát nước uPVC',
      'Định vị dàn lạnh điều hòa, tuyến ống đồng & mạng LAN',
      'Chạy Clash Detection kiểm tra xung đột với dầm, cột kết cấu',
    ],
    nextCta: 'Bóc tách & lập dự toán',
  },
  {
    id: 9,
    code: '09',
    shortName: 'Dự toán & BOQ',
    title: 'Dự toán & BOQ',
    output: 'Khối lượng, vật tư, nhân công',
    toolRef: 'BIM Quantity Takeoff',
    aiCostTokens: 15,
    aiActionLabel: 'BIM Quantity Takeoff đang bóc tách khối lượng vật tư & nhân công...',
    aiSteps: [
      'Đọc khối lượng bê tông, cốt thép, gạch, sơn từ mô hình BIM',
      'Tổng hợp thiết bị MEP và danh mục nội thất từng phòng',
      'Áp đơn giá vật tư, đơn giá nhân công & tính thành tiền',
      'Lập biểu đồ cơ cấu chi phí và so sánh ngân sách mục tiêu',
    ],
    nextCta: 'Xuất bộ hồ sơ thi công',
  },
  {
    id: 10,
    code: '10',
    shortName: 'Hồ sơ & Bàn giao',
    title: 'Hồ sơ & Bàn giao',
    output: 'Bộ hồ sơ thiết kế hoàn chỉnh',
    toolRef: 'CAD/BIM · PDF',
    aiCostTokens: 20,
    aiActionLabel: 'AI đang đóng gói đồng bộ bản vẽ CAD/BIM, bảng dự toán & PDF...',
    aiSteps: [
      'Kiểm tra đồng bộ giữa kiến trúc, kết cấu, MEP & nội thất',
      'Xuất bản vẽ kỹ thuật DWG, DXF, mô hình IFC, GLB',
      'Tổng hợp bảng bóc tách khối lượng XLSX & dự toán PDF',
      'Chuẩn bị quy trình kiểm tra chuyên môn trước thi công',
    ],
    nextCta: 'Hoàn tất & tải bộ hồ sơ',
  },
];

export const STAGE_01_OPTIONS = {
  landSizes: [
    { id: '5x16', label: '5 × 16m (80 m²)', width: 5, depth: 16, footprint: 65 },
    { id: '5x20', label: '5 × 20m (100 m²)', width: 5, depth: 20, footprint: 80 },
    { id: '8x18', label: '8 × 18m (144 m²)', width: 8, depth: 18, footprint: 105 },
    { id: '12x20', label: '12 × 20m (240 m²)', width: 12, depth: 20, footprint: 150 },
  ],
  floors: [1, 2, 3],
  bedrooms: [2, 3, 4],
  styles: ['Hiện đại', 'Tối giản', 'Mái Nhật', 'Nghỉ dưỡng'],
  purposes: ['Ở gia đình', 'Nghỉ dưỡng cuối tuần', 'Kết hợp làm việc'],
  budgets: [
    { value: 1200, label: '1,20 tỷ' },
    { value: 1800, label: '1,80 tỷ' },
    { value: 2800, label: '2,80 tỷ' },
    { value: 4500, label: '4,50 tỷ' },
  ],
};

export const EXTERIOR_OPTIONS = {
  paints: [
    { id: 'pearl', label: 'Trắng ngọc', hex: '#F7F5F0', filter: 'brightness(1.03) saturate(0.98)', costDeltaM: 0 },
    { id: 'cream', label: 'Kem ấm', hex: '#EDE0CE', filter: 'sepia(0.10) brightness(1.02)', costDeltaM: 8 },
    { id: 'beige', label: 'Be cát', hex: '#D4C2AD', filter: 'sepia(0.18) contrast(1.02)', costDeltaM: 12 },
    { id: 'titanium', label: 'Xám titan', hex: '#848D96', filter: 'saturate(0.84) contrast(1.05)', costDeltaM: 15 },
    { id: 'slate', label: 'Ghi trầm', hex: '#59636D', filter: 'brightness(0.92) contrast(1.08) saturate(0.82)', costDeltaM: 18 },
  ],
  facadeMaterials: [
    { id: 'Sơn', label: 'Sơn', costDeltaM: 0 },
    { id: 'Đá', label: 'Đá', costDeltaM: 65 },
    { id: 'Gỗ', label: 'Gỗ', costDeltaM: 48 },
    { id: 'Gạch', label: 'Gạch', costDeltaM: 28 },
  ],
  doorMaterials: [
    { id: 'Nhôm kính', label: 'Nhôm kính', costDeltaM: 0 },
    { id: 'Gỗ', label: 'Gỗ', costDeltaM: 42 },
    { id: 'Thép', label: 'Thép', costDeltaM: 18 },
  ],
  roofs: ['Mái phẳng hiện đại', 'Mái Nhật ngói ghi', 'Mái dốc gỗ tự nhiên'],
  railings: ['Kính cường lực', 'Lam gỗ kết hợp thép', 'Sắt tối giản'],
  gardens: ['Sân vườn cơ bản', 'Tiểu cảnh cây xanh & đá', 'Hồ phản chiếu cảnh quan'],
  views: [
    { id: 'front', label: 'Mặt tiền chính', transform: 'scale(1) rotateY(0deg)' },
    { id: 'left', label: 'Góc 3/4 trái', transform: 'scale(1.04) rotateY(9deg)' },
    { id: 'right', label: 'Góc 3/4 phải', transform: 'scale(1.04) rotateY(-9deg)' },
    { id: 'garden', label: 'Toàn cảnh sân vườn', transform: 'scale(0.95) rotateX(4deg)' },
  ],
};

export const INITIAL_FLOOR_ROOMS = {
  1: [
    { id: 'yard', name: 'Sân trước', area: 16, x: 4, y: 6, w: 92, h: 16, zone: 'outdoor', minArea: 10 },
    { id: 'living', name: 'Phòng khách', area: 28, x: 4, y: 24, w: 56, h: 36, zone: 'living', minArea: 18 },
    { id: 'stair', name: 'Cầu thang & Sảnh', area: 12, x: 62, y: 24, w: 34, h: 24, zone: 'circulation', minArea: 8 },
    { id: 'wc1', name: 'WC Tầng 1', area: 5, x: 62, y: 50, w: 34, h: 16, zone: 'wet', minArea: 4 },
    { id: 'kitchen', name: 'Bếp & Phòng ăn', area: 24, x: 4, y: 62, w: 56, h: 32, zone: 'living', minArea: 14 },
    { id: 'bed1', name: 'Phòng ngủ 1', area: 15, x: 62, y: 68, w: 34, h: 26, zone: 'sleep', minArea: 11 },
  ],
  2: [
    { id: 'balcony2', name: 'Ban công xanh', area: 10, x: 4, y: 6, w: 92, h: 14, zone: 'outdoor', minArea: 6 },
    { id: 'master', name: 'Phòng ngủ Master', area: 26, x: 4, y: 22, w: 56, h: 38, zone: 'sleep', minArea: 18 },
    { id: 'stair2', name: 'Cầu thang & Hành lang', area: 14, x: 62, y: 22, w: 34, h: 30, zone: 'circulation', minArea: 9 },
    { id: 'wc2', name: 'WC Master', area: 7, x: 62, y: 54, w: 34, h: 16, zone: 'wet', minArea: 4 },
    { id: 'bed2', name: 'Phòng ngủ 2', area: 18, x: 4, y: 62, w: 56, h: 32, zone: 'sleep', minArea: 12 },
    { id: 'study', name: 'Phòng làm việc', area: 12, x: 62, y: 72, w: 34, h: 22, zone: 'living', minArea: 8 },
  ],
  3: [
    { id: 'terrace', name: 'Sân thượng cảnh quan', area: 28, x: 4, y: 6, w: 92, h: 30, zone: 'outdoor', minArea: 14 },
    { id: 'worship', name: 'Phòng sinh hoạt / Thờ', area: 18, x: 4, y: 38, w: 54, h: 32, zone: 'living', minArea: 12 },
    { id: 'stair3', name: 'Giếng trời & Cầu thang', area: 12, x: 60, y: 38, w: 36, h: 32, zone: 'circulation', minArea: 8 },
    { id: 'laundry', name: 'Phòng giặt phơi', area: 14, x: 4, y: 72, w: 92, h: 22, zone: 'wet', minArea: 8 },
  ],
};

export const BIM_COMPONENTS = [
  {
    id: 'floor',
    group: 'Tầng',
    label: 'Chiều cao tầng & trần',
    paramLabel: 'Chiều cao tầng',
    unit: 'm',
    options: ['3.3', '3.6', '3.9'],
    defaultVal: '3.6',
    aiTip: 'Chiều cao tầng 3,6m giúp không gian thoáng, đủ cao độ lắp trần thạch cao và ống gió điều hòa âm trần.',
  },
  {
    id: 'door',
    group: 'Cửa đi',
    label: 'Chiều rộng, cao & kiểu mở',
    paramLabel: 'Quy cách cửa chính',
    unit: '',
    options: ['2.4 × 2.6m (Mở quay)', '3.2 × 2.8m (Lùa kính)', '2.8 × 2.6m (4 cánh)'],
    defaultVal: '3.2 × 2.8m (Lùa kính)',
    aiTip: 'Cửa lùa kính khổ lớn 3,2 × 2,8m tối ưu ánh sáng tự nhiên và kết nối mượt mà với sân vườn.',
  },
  {
    id: 'window',
    group: 'Cửa sổ',
    label: 'Kích thước, vị trí, cao độ',
    paramLabel: 'Bệ cửa sổ & kích thước',
    unit: '',
    options: ['1.6 × 1.8m (Bệ 0.9m)', '2.2 × 2.0m (Bệ 0.6m)', '1.2 × 1.6m (Bệ 0.9m)'],
    defaultVal: '2.2 × 2.0m (Bệ 0.6m)',
    aiTip: 'Bệ cửa 0,6m kết hợp kính hộp Low-E giúp tăng tầm nhìn cảnh quan mà vẫn giảm bức xạ nhiệt.',
  },
  {
    id: 'wall',
    group: 'Tường',
    label: 'Độ dày, vị trí, loại tường',
    paramLabel: 'Loại tường bao',
    unit: '',
    options: ['Tường gạch 220mm', 'Tường gạch 110mm', 'Tường bê tông nhẹ AAC 200mm'],
    defaultVal: 'Tường gạch 220mm',
    aiTip: 'Tường bao 220mm cách âm, cách nhiệt tốt hơn tường 110mm khoảng 35% và bảo vệ chống thấm lâu dài.',
  },
  {
    id: 'stair',
    group: 'Cầu thang',
    label: 'Kiểu dáng, rộng vế, số bậc',
    paramLabel: 'Cấu hình cầu thang',
    unit: '',
    options: ['Chữ L · 21 bậc · Rộng 1.05m', 'Chữ U · 25 bậc · Rộng 1.1m', 'Thang thẳng · 21 bậc · Rộng 1.0m'],
    defaultVal: 'Chữ L · 21 bậc · Rộng 1.05m',
    aiTip: 'Cầu thang 21 bậc theo chuẩn chiều cao cổ bậc ~171mm đảm bảo bước đi êm ái và an toàn.',
  },
  {
    id: 'balcony',
    group: 'Ban công',
    label: 'Kích thước & lan can',
    paramLabel: 'Độ vươn ban công',
    unit: '',
    options: ['Vươn 1.2m · Lan can kính', 'Vươn 1.5m · Lan can kính', 'Vươn 1.0m · Lan can sắt'],
    defaultVal: 'Vươn 1.5m · Lan can kính',
    aiTip: 'Ban công vươn 1,5m đủ bố trí bồn cây xanh và 2 ghế thư giãn ngoài trời.',
  },
  {
    id: 'roof',
    group: 'Mái',
    label: 'Kiểu mái, độ dốc, chiều cao',
    paramLabel: 'Hệ mái',
    unit: '',
    options: ['Mái phẳng BTCT chống nóng', 'Mái Nhật dốc 28°', 'Mái dốc gỗ 32°'],
    defaultVal: 'Mái phẳng BTCT chống nóng',
    aiTip: 'Mái phẳng bê tông cốt thép có lớp gạch chống nóng giúp dễ lắp pin mặt trời và bồn nước kỹ thuật.',
  },
  {
    id: 'atrium',
    group: 'Không gian',
    label: 'Giếng trời & thông tầng',
    paramLabel: 'Thông tầng / Giếng trời',
    unit: '',
    options: ['Giếng trời giữa nhà 6 m²', 'Thông tầng phòng khách 14 m²', 'Không thông tầng'],
    defaultVal: 'Giếng trời giữa nhà 6 m²',
    aiTip: 'Giếng trời 6 m² tạo đối lưu không khí tự nhiên cho toàn bộ các tầng và giảm tiêu thụ điện chiếu sáng ban ngày.',
  },
];

export const INTERIOR_ROOMS = [
  {
    id: 'living',
    name: 'Phòng khách',
    image: '/src/assets/images/interior_living_room_1796961566731.webp',
    fallback: '/src/assets/images/interior_living_room_1796961566731.jpg',
    items: [
      { id: 'sofa', name: 'Sofa chữ L Linen', x: 24, y: 69, rotation: 0, material: 'Vải linen be', costM: 38, styleIdx: 0, styles: ['Sofa chữ L Linen', 'Sofa da bò Ý', 'Sofa Modular tối giản'] },
      { id: 'table', name: 'Bàn trà đá Travertine', x: 52, y: 78, rotation: 0, material: 'Đá Travertine', costM: 18, styleIdx: 0, styles: ['Bàn trà đá Travertine', 'Bàn trà gỗ sồi tròn', 'Bàn trà kính khói'] },
      { id: 'armchair', name: 'Ghế thư giãn gỗ sồi', x: 85, y: 76, rotation: 0, material: 'Gỗ sồi tự nhiên', costM: 14, styleIdx: 0, styles: ['Ghế thư giãn gỗ sồi', 'Ghế Lounge bọc nỉ', 'Ghế đan mây hiện đại'] },
      { id: 'wall-slat', name: 'Hệ lam gỗ & Đèn hắt', x: 22, y: 34, rotation: 0, material: 'Gỗ tần bì', costM: 28, styleIdx: 0, styles: ['Hệ lam gỗ & Đèn hắt', 'Ốp đá mờ Titanium', 'Sơn hiệu ứng vôi ấm'] },
    ],
  },
  {
    id: 'kitchen',
    name: 'Bếp & Phòng ăn',
    image: '/src/assets/images/interior_kitchen_dining_1796961567253.webp',
    fallback: '/src/assets/images/interior_kitchen_dining_1796961567253.jpg',
    items: [
      { id: 'island', name: 'Đảo bếp đá nguyên khối', x: 68, y: 66, rotation: 0, material: 'Đá Travertine', costM: 56, styleIdx: 0, styles: ['Đảo bếp đá nguyên khối', 'Đảo bếp Quartz trắng', 'Đảo bếp gỗ sồi & thép'] },
      { id: 'dining', name: 'Bộ bàn ăn 6 ghế gỗ sồi', x: 25, y: 72, rotation: 0, material: 'Gỗ sồi tự nhiên', costM: 34, styleIdx: 0, styles: ['Bộ bàn ăn 6 ghế gỗ sồi', 'Bàn ăn đá ceramic 8 ghế', 'Bàn ăn tròn tối giản'] },
      { id: 'pendant', name: 'Đèn thả Champagne', x: 31, y: 26, rotation: 0, material: 'Đồng xước & kính', costM: 12, styleIdx: 0, styles: ['Đèn thả Champagne', 'Đèn thanh LED mảnh', 'Đèn chùm thủy tinh mờ'] },
      { id: 'cabinet', name: 'Hệ tủ bếp kịch trần', x: 90, y: 46, rotation: 0, material: 'Acrylic mờ Titan', costM: 64, styleIdx: 0, styles: ['Hệ tủ bếp kịch trần', 'Tủ gỗ óc chó ấm', 'Tủ sơn mờ trắng ngọc'] },
    ],
  },
  {
    id: 'bedroom',
    name: 'Phòng ngủ Master',
    image: '/src/assets/images/interior_master_bedroom_1796961566594.webp',
    fallback: '/src/assets/images/interior_master_bedroom_1796961566594.jpg',
    items: [
      { id: 'bed', name: 'Giường bọc nỉ ấm 1m8', x: 56, y: 70, rotation: 0, material: 'Nỉ cao cấp màu be', costM: 32, styleIdx: 0, styles: ['Giường bọc nỉ ấm 1m8', 'Giường gỗ sồi thấp kiểu Nhật', 'Giường bọc da kem'] },
      { id: 'headboard', name: 'Vách đầu giường lam gỗ', x: 80, y: 34, rotation: 0, material: 'Gỗ sồi & LED 3000K', costM: 22, styleIdx: 0, styles: ['Vách đầu giường lam gỗ', 'Vách nỉ tiêu âm', 'Vách sơn hiệu ứng cát'] },
      { id: 'lamp', name: 'Đèn ngủ gốm thủ công', x: 87, y: 65, rotation: 0, material: 'Gốm mộc & vải lanh', costM: 6, styleIdx: 0, styles: ['Đèn ngủ gốm thủ công', 'Đèn thả đầu giường', 'Đèn tường đồng mờ'] },
      { id: 'rug', name: 'Thảm len xám titanium', x: 32, y: 84, rotation: 0, material: 'Len dệt thủ công', costM: 11, styleIdx: 0, styles: ['Thảm len xám titanium', 'Thảm đay tự nhiên', 'Thảm dệt màu kem sáng'] },
    ],
  },
];

export const INTERIOR_TONES = [
  { id: 'warm-beige', label: 'Be ấm & gỗ tự nhiên', filter: 'none' },
  { id: 'pearl-minimal', label: 'Trắng ngọc tinh giản', filter: 'brightness(1.06) saturate(0.86)' },
  { id: 'warm-titanium', label: 'Xám titan trầm ấm', filter: 'contrast(1.06) saturate(0.84) brightness(0.95)' },
  { id: 'champagne-evening', label: 'Ánh đèn Champagne tối', filter: 'sepia(0.16) brightness(0.92) contrast(1.05)' },
];

export const FOUNDATION_OPTIONS = [
  {
    id: 'mong-don',
    name: 'Móng đơn',
    pros: 'Chi phí thấp, thi công nhanh gọn',
    cons: 'Yêu cầu nền đất tốt, phù hợp nhà tải trọng vừa',
    costDeltaM: -45,
  },
  {
    id: 'mong-bang',
    name: 'Móng băng',
    pros: 'Phân bố tải trọng đều, hạn chế lún lệch tốt',
    cons: 'Tốn thêm vật liệu bê tông và cốt thép',
    costDeltaM: 0,
  },
  {
    id: 'mong-coc',
    name: 'Móng cọc',
    pros: 'Phù hợp nhiều trường hợp đất yếu, tải trọng lớn',
    cons: 'Chi phí cao hơn và cần máy ép cọc chuyên dụng',
    costDeltaM: 95,
  },
];

export const STRUCTURAL_LAYERS = [
  { id: 'foundation', label: 'Móng', detail: 'Truyền tải trọng toàn công trình xuống nền đất tự nhiên.' },
  { id: 'columns', label: 'Cột BTCT', detail: 'Hệ cột 220×220mm đến 250×250mm chịu nén chính theo lưới trục.' },
  { id: 'beams', label: 'Dầm khung', detail: 'Hệ dầm chính 220×400mm liên kết khung không gian chống võng.' },
  { id: 'slabs', label: 'Sàn BTCT', detail: 'Sàn bê tông cốt thép dày 120mm hai lớp thép chịu uốn.' },
  { id: 'rebar', label: 'Cốt thép', detail: 'Thép chủ CB400-V và thép đai gia cường vùng gối, nhịp.' },
  { id: 'roof-frame', label: 'Kết cấu mái', detail: 'Sàn mái chống nóng kết hợp dầm viền định hình kiến trúc.' },
];

export const MEP_SYSTEMS = [
  {
    id: 'electrical',
    label: 'Điện động lực',
    color: '#F4D9AE',
    items: 'Ổ cắm, công tắc, dây Cadivi, tủ điện tổng APTOMAT chống giật',
    costM: 42,
    advice: 'Chia nhánh riêng cho bếp từ, điều hòa và bình nóng lạnh kèm RCBO chống rò điện 30mA.',
  },
  {
    id: 'lighting',
    label: 'Chiếu sáng',
    color: '#FFF2CC',
    items: 'Đèn downlight CRI>90, đèn hắt trần LED 3000K, đèn sân vườn',
    costM: 24,
    advice: 'Kết hợp ánh sáng nền 3000K và đèn rọi điểm giúp tôn vật liệu gỗ và đá travertine.',
  },
  {
    id: 'water-supply',
    label: 'Cấp nước',
    color: '#93C5DF',
    items: 'Đường ống nhiệt PPR Bình Minh, bồn nước inox, bơm tăng áp biến tần',
    costM: 22,
    advice: 'Ống hàn nhiệt PPR chịu áp lực và nước nóng năng lượng mặt trời bền trên 30 năm.',
  },
  {
    id: 'drainage',
    label: 'Thoát nước',
    color: '#A7B6C2',
    items: 'Trục thoát uPVC riêng nước mưa & nước thải, bẫy mùi, bể tự hoại',
    costM: 20,
    advice: 'Tách riêng ống thoát mưa và thoát sàn giúp tránh trào ngược khi mưa lớn.',
  },
  {
    id: 'hvac',
    label: 'Điều hòa',
    color: '#C7D6C8',
    items: 'Điều hòa Inverter / Multi âm trần, ống đồng bảo ôn & thoát ngưng',
    costM: 38,
    advice: 'Bố trí dàn nóng ở logia kỹ thuật giấu lam gỗ, không ảnh hưởng thẩm mỹ mặt tiền.',
  },
  {
    id: 'smart',
    label: 'Internet & Smart',
    color: '#DFC5B0',
    items: 'Mạng LAN Cat6 từng tầng, Wi-Fi Mesh, Camera an ninh, chuông hình',
    costM: 18,
    advice: 'Đi sẵn dây trung tính tại các đế công tắc để dễ nâng cấp nhà thông minh mà không đục tường.',
  },
];

export const CONSTRUCTION_DOCUMENTS = [
  { id: 'arch', title: 'Hồ sơ kiến trúc', formats: ['DWG', 'DXF', 'PDF'], pages: '24 bản vẽ', group: 'Kiến trúc' },
  { id: 'bim', title: 'Mô hình kiến trúc BIM', formats: ['IFC', 'GLB'], pages: 'LOD 350', group: 'BIM' },
  { id: 'interior', title: 'Hồ sơ nội thất', formats: ['PDF', 'DWG', 'PNG'], pages: '18 bản vẽ', group: 'Nội thất' },
  { id: 'structure', title: 'Hồ sơ kết cấu', formats: ['DWG', 'IFC', 'PDF'], pages: '20 bản vẽ', group: 'Kết cấu' },
  { id: 'mep', title: 'Hồ sơ điện nước MEP', formats: ['DWG', 'IFC', 'PDF'], pages: '16 bản vẽ', group: 'MEP' },
  { id: 'boq', title: 'Bảng bóc tách khối lượng', formats: ['XLSX'], pages: '6 bảng tính', group: 'Dự toán' },
  { id: 'estimate', title: 'Bảng dự toán thi công', formats: ['XLSX', 'PDF'], pages: 'Chi tiết 100%', group: 'Dự toán' },
  { id: 'bundle', title: 'Toàn bộ hồ sơ công trình', formats: ['ZIP'], pages: 'Đầy đủ 7 bộ', group: 'Trọn gói' },
];

/**
 * Live Cost & Quantity Takeoff Calculator synchronized across Stages 01 -> 10.
 * All returned monetary values are in triệu đồng (million VND).
 */
export function calculateProjectBudget(project) {
  const land =
    STAGE_01_OPTIONS.landSizes.find((l) => l.id === project.landSizeId) ||
    STAGE_01_OPTIONS.landSizes[1];
  const floors = project.floors || 2;
  const totalArea = Math.round(land.footprint * floors * 1.12); // includes stairs/roof coefficient

  const tierMultiplier =
    project.budgetTier === 'Tiết kiệm'
      ? 0.84
      : project.budgetTier === 'Cao cấp'
      ? 1.24
      : 1.0;

  const paintObj = EXTERIOR_OPTIONS.paints.find((p) => p.id === project.exterior.paintId);
  const facadeObj = EXTERIOR_OPTIONS.facadeMaterials.find((m) => m.id === project.exterior.facadeMaterial);
  const doorObj = EXTERIOR_OPTIONS.doorMaterials.find((d) => d.id === project.exterior.doorMaterial);
  const foundationObj =
    FOUNDATION_OPTIONS.find((f) => f.id === project.structure.foundationId) ||
    FOUNDATION_OPTIONS[1];
  const concreteDelta = project.structure.concreteGrade === 'M300' ? 28 : 0;

  const exteriorDelta =
    (paintObj?.costDeltaM || 0) + (facadeObj?.costDeltaM || 0) + (doorObj?.costDeltaM || 0);

  // Sum active interior items across all rooms
  const roomItemsCost = Object.values(project.interior.rooms || {}).reduce((sum, items) => {
    return sum + items.reduce((acc, item) => acc + (item.removed ? 0 : item.costM), 0);
  }, 0);

  const activeMepCost = MEP_SYSTEMS.reduce((sum, sys) => {
    return sum + (project.mep.enabledSystems[sys.id] ? sys.costM : 0);
  }, 0);

  // Base cost breakdown (million VND) scaled realistically to totalArea
  const structureCost = Math.max(
    180,
    Math.round(totalArea * 2.85 * tierMultiplier + foundationObj.costDeltaM + concreteDelta)
  );
  const finishingCost = Math.max(
    140,
    Math.round(totalArea * 2.15 * tierMultiplier + exteriorDelta)
  );
  const mepCost = Math.max(60, Math.round((activeMepCost * 0.72 + totalArea * 0.28) * tierMultiplier));
  const interiorCost = Math.max(
    90,
    Math.round((roomItemsCost * 0.82 + totalArea * 0.65) * tierMultiplier)
  );
  const landscapeCost = Math.round(
    (project.exterior.garden === 'Hồ phản chiếu cảnh quan'
      ? 145
      : project.exterior.garden === 'Tiểu cảnh cây xanh & đá'
      ? 95
      : 65) * tierMultiplier
  );
  const contingencyCost = Math.round((structureCost + finishingCost + mepCost) * 0.08);

  const totalExact =
    structureCost + finishingCost + mepCost + interiorCost + landscapeCost + contingencyCost;
  const totalMin = Math.round(totalExact * 0.9);
  const totalMax = Math.round(totalExact * 1.12);

  const materialCost = Math.round(totalExact * 0.72);
  const laborCost = totalExact - materialCost;

  // Quantity Takeoff rows for Stage 09
  const concreteVol = Math.round(totalArea * 0.36);
  const steelKg = Math.round(totalArea * 44);
  const tileArea = Math.round(totalArea * 1.02);
  const paintArea = Math.round(totalArea * 2.75);
  const brickCount = Math.round(totalArea * 135);

  const takeoffRows = [
    {
      name: `Bê tông thương phẩm ${project.structure.concreteGrade}`,
      spec: `${foundationObj.name}, cột, dầm, sàn`,
      unit: 'm³',
      qty: concreteVol,
      matPrice: project.structure.concreteGrade === 'M300' ? 1.42 : 1.3,
      laborPrice: 0.32,
    },
    {
      name: 'Thép xây dựng CB400-V',
      spec: 'Thép chủ Ø14–Ø20, đai Ø6–Ø8',
      unit: 'kg',
      qty: steelKg,
      matPrice: 0.015,
      laborPrice: 0.004,
    },
    {
      name: 'Gạch xây & tường bao',
      spec: project.bim.params.wall || 'Tường gạch 220mm',
      unit: 'viên',
      qty: brickCount,
      matPrice: 0.0018,
      laborPrice: 0.0011,
    },
    {
      name: `Hoàn thiện mặt tiền (${project.exterior.facadeMaterial})`,
      spec: `Cửa ${project.exterior.doorMaterial} · ${project.exterior.railing}`,
      unit: 'm²',
      qty: Math.round(totalArea * 0.55),
      matPrice: 1.45 * tierMultiplier,
      laborPrice: 0.45,
    },
    {
      name: 'Gạch lát nền Porcelain / Đá tự nhiên',
      spec: 'Khổ 600×1200mm chống trơn',
      unit: 'm²',
      qty: tileArea,
      matPrice: 0.28 * tierMultiplier,
      laborPrice: 0.14,
    },
    {
      name: 'Sơn bả nội ngoại thất cao cấp',
      spec: `Tông ${paintObj?.label || 'Trắng ngọc'}, 1 lót 2 phủ`,
      unit: 'm²',
      qty: paintArea,
      matPrice: 0.085 * tierMultiplier,
      laborPrice: 0.045,
    },
    {
      name: 'Hệ thống điện nước – MEP trọn gói',
      spec: `${Object.values(project.mep.enabledSystems).filter(Boolean).length}/6 hệ thống kỹ thuật`,
      unit: 'gói',
      qty: 1,
      matPrice: Math.round(mepCost * 0.68),
      laborPrice: Math.round(mepCost * 0.32),
    },
    {
      name: 'Thi công nội thất & đồ rời',
      spec: `3 không gian chính · gói ${project.budgetTier}`,
      unit: 'gói',
      qty: 1,
      matPrice: Math.round(interiorCost * 0.78),
      laborPrice: Math.round(interiorCost * 0.22),
    },
  ].map((row) => ({
    ...row,
    totalM: Math.round(row.qty * (row.matPrice + row.laborPrice) * 10) / 10,
  }));

  const categories = [
    { id: 'structure', label: 'Móng & kết cấu', value: structureCost, min: Math.round(structureCost * 0.9), max: Math.round(structureCost * 1.12), color: '#D4C2AD' },
    { id: 'finishing', label: 'Hoàn thiện kiến trúc', value: finishingCost, min: Math.round(finishingCost * 0.9), max: Math.round(finishingCost * 1.12), color: '#F4D9AE' },
    { id: 'interior', label: 'Nội thất', value: interiorCost, min: Math.round(interiorCost * 0.88), max: Math.round(interiorCost * 1.15), color: '#BFA992' },
    { id: 'mep', label: 'Điện nước (MEP)', value: mepCost, min: Math.round(mepCost * 0.9), max: Math.round(mepCost * 1.12), color: '#9BA8B4' },
    { id: 'landscape', label: 'Sân vườn & hạng mục khác', value: landscapeCost, min: Math.round(landscapeCost * 0.88), max: Math.round(landscapeCost * 1.15), color: '#8A968E' },
    { id: 'contingency', label: 'Dự phòng', value: contingencyCost, min: Math.round(contingencyCost * 0.9), max: Math.round(contingencyCost * 1.1), color: '#78818A' },
  ];

  return {
    totalArea,
    floors,
    landLabel: land.label,
    totalExact,
    totalMin,
    totalMax,
    materialCost,
    laborCost,
    targetBudgetM: project.targetBudgetM,
    overBudget: totalExact > project.targetBudgetM,
    categories,
    takeoffRows,
  };
}

export function formatVndBillion(millions) {
  if (millions >= 1000) {
    return `${(millions / 1000).toFixed(2).replace('.', ',')} tỷ`;
  }
  return `${Math.round(millions)} triệu`;
}
