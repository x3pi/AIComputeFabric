import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

import {
  getTrackContextHeader,
  MODULE3_SUBTABS,
  renderFlowTrackBar,
  renderModule3SubTabBar,
  resolveActiveWorkflowTrack,
  shouldShowDetailedStageBar,
  shouldShowTopViewTabs,
} from '../src/ui/workflowTrackBar.js';
import { uploadService } from '../src/services/platformServices.js';

test('workflowTrackBar renders 3 independent tracks and live LLM concept material board', () => {
  const conceptState = {
    projectCode: 'ARC-123456',
    currentStage: 1,
    completedStages: [],
    exterior: { phase: '2d' },
    workflowTrack: {
      entryTrack: 'concept',
      activeTrack: 'concept',
      conceptPhase: 'exterior',
      exteriorReady: true,
      interiorReady: false,
      materialBoard: {
        exterior: [
          { part: 'Mặt tiền', material: 'Đá Travertine tự nhiên', hex: '#D8CAB6' },
          { part: 'Hệ mái', material: 'Mái Nhật ngói xanh than', hex: '#1E3A5F' },
        ],
        interior: [
          { part: 'Phong cách nội thất', material: 'Gỗ sồi sáng · Japandi', hex: '#D8C0A2' },
        ],
      },
    },
  };

  assert.equal(resolveActiveWorkflowTrack(conceptState), 'concept');
  assert.equal(shouldShowDetailedStageBar(conceptState), false);
  assert.equal(shouldShowTopViewTabs(conceptState), false);
  assert.equal(getTrackContextHeader(conceptState).badgeNum, 'Chặng 01');

  const html = renderFlowTrackBar(conceptState);
  assert.ok(html.includes('Ý tưởng · Ngoại thất &amp; Nội thất'));
  assert.ok(html.includes('Bản vẽ 2D &amp; Mặt cắt kỹ thuật'));
  assert.ok(html.includes('Xuất 3D &amp; Hồ sơ thiết kế'));
  assert.ok(html.includes('Đá Travertine tự nhiên'));
  assert.ok(html.includes('data-chat-action="track-switch-interior"'));
  assert.ok(html.includes('data-chat-action="track-upload-ref-image"'));
  assert.ok(html.includes('data-chat-action="track-build-3d-direct"'));
});

test('workflowTrackBar renders independent Track 2 (2D Drawing & Section A-A) controls and hides competing stepper before 3D', () => {
  const track2State = {
    projectCode: 'ARC-222222',
    currentStage: 4,
    completedStages: [4],
    exterior: { phase: '2d' },
    workflowTrack: {
      entryTrack: 'drawing_2d',
      activeTrack: 'drawing_2d',
      drawing2DSource: {
        fileName: 'mat_bang_t1.dxf',
        sourceKind: 'cad_dxf',
        summary: { roomCount: 5 },
      },
      section2dDataUrl: 'data:image/png;base64,AAAA',
    },
  };

  assert.equal(resolveActiveWorkflowTrack(track2State), 'drawing_2d');
  assert.equal(shouldShowDetailedStageBar(track2State), false);
  assert.equal(shouldShowTopViewTabs(track2State), true);
  assert.equal(getTrackContextHeader(track2State).badgeNum, 'Chặng 02');

  const html = renderFlowTrackBar(track2State);
  assert.ok(html.includes('Độc lập · Không cần ảnh ý tưởng'));
  assert.ok(html.includes('mat_bang_t1.dxf'));
  assert.ok(html.includes('data-chat-action="track-upload-2d"'));
  assert.ok(html.includes('data-chat-action="track-consult-2d-section"'));
  assert.ok(html.includes('data-chat-action="track-toggle-section-preview"'));
  assert.ok(html.includes('data-chat-action="track-export-full-docs"'));

  // Once 3D/OpenBIM exists, detailed 10-stage engineering bar becomes visible
  const track3State = { ...track2State, currentStage: 2, exterior: { phase: '3d' }, cadfabric: { active: true } };
  assert.equal(resolveActiveWorkflowTrack(track3State), 'build_3d_docs');
  assert.equal(shouldShowDetailedStageBar(track3State), true);
  assert.equal(shouldShowTopViewTabs(track3State), true);
});

test('uploadService accepts DXF/DWG files even with empty browser MIME type', () => {
  const fakeFiles = [
    { name: 'floorplan_f1.dxf', type: '', size: 4096 },
    { name: 'plan_arch.dwg', type: 'application/octet-stream', size: 12000 },
    { name: 'facade_ref.jpg', type: 'image/jpeg', size: 50000 },
    { name: 'malware.exe', type: 'application/x-msdownload', size: 1024 },
  ];
  const { validFiles, rejectedNames } = uploadService.validateFiles(fakeFiles);
  assert.equal(validFiles.length, 3);
  assert.deepEqual(rejectedNames, ['malware.exe']);
});

test('renderModule3SubTabBar exposes Module 3 engineering sub-tabs without duplicating Concept or 2D stages', () => {
  assert.equal(MODULE3_SUBTABS.some((t) => t.stageId === 1 || t.stageId === 4), false);
  const html = renderModule3SubTabBar(
    { currentStage: 7, completedStages: [2, 5], staleStages: [8], workflowTrack: { entryTrack: 'drawing_2d' }, cadfabric: { active: true } },
    { isAuthed: true }
  );
  assert.ok(html.includes('3D &amp; BIM'));
  assert.ok(html.includes('Kết cấu'));
  assert.ok(html.includes('MEP'));
  assert.ok(html.includes('Dự toán BOQ'));
  assert.ok(html.includes('Hồ sơ A3 &amp; ZIP'));
  assert.ok(html.includes('data-go-stage="7"'));
});

test('workflowTrackBar renders interior room switcher in Track 1 interior phase and inline 2D/Section subtabs in Track 2', () => {
  const intHtml = renderFlowTrackBar({
    currentStage: 1,
    exterior: { phase: '2d' },
    workflowTrack: { activeTrack: 'concept', conceptPhase: 'interior', conceptRoomId: 'kitchen' },
  });
  assert.ok(intHtml.includes('data-chat-action="track-select-room"'));
  assert.ok(intHtml.includes('Bếp &amp; Ăn'));

  const d2Html = renderFlowTrackBar({
    currentStage: 4,
    exterior: { phase: '2d' },
    workflowTrack: { activeTrack: 'drawing_2d', drawing2DViewTab: 'section' },
  });
  assert.ok(d2Html.includes('data-chat-action="track-2d-subtab"'));
  assert.ok(d2Html.includes('Mặt cắt A-A'));
});

test('Express BFF registers LLM concept consultation and independent 2D drawing import routes', () => {
  const routesSrc = fs.readFileSync(path.resolve('server/routes/cadfabricV2Routes.ts'), 'utf8');
  assert.match(routesSrc, /\/api\/cadfabric\/v2\/concept\/consult/);
  assert.match(routesSrc, /\/api\/cadfabric\/v2\/import\/2d-drawing/);
  assert.match(routesSrc, /section2dAssetUrl/);
});
