import assert from 'node:assert/strict';
import test from 'node:test';

import { PAGE_CONTEXT_TEXT_BUDGET } from '@/components/ai-page-context/types';
import type { DashboardLayoutItem } from '@/app/ops-analysis/types/dashBoard';
import {
  buildDashboardCanvasTargetsSection,
  buildDashboardEditStateSection,
} from '../dashboardEditContext';

const layout: DashboardLayoutItem[] = [{ i: 'card-1', x: 0, y: 0, w: 4, h: 3, name: '告警数', valueConfig: { chartType: 'single', dataSource: 23 } }];

test('a writable snapshot does not claim to be locked', () => {
  const section = buildDashboardEditStateSection({ dashboardId: 7, layout, filters: [] });
  assert.equal(JSON.parse(section.content).locked, undefined);
  assert.equal(JSON.parse(buildDashboardCanvasTargetsSection(layout).content).locked, undefined);
});

test('share, homepage and carousel playback mark the snapshot and the short list as locked', () => {
  for (const flags of [
    { shareMode: true },
    { homepageMode: true },
    { playbackMode: true },
    { renderMode: true },
  ]) {
    const snapshot = buildDashboardEditStateSection({ dashboardId: 7, layout, filters: [], ...flags });
    assert.equal(JSON.parse(snapshot.content).locked, true);
    const targets = buildDashboardCanvasTargetsSection(layout, flags);
    assert.equal(JSON.parse(targets.content).locked, true);
  }
});

test('the short list keeps the lock even when the full snapshot is replaced', () => {
  const huge: DashboardLayoutItem[] = [{
    i: 'big',
    x: 0,
    y: 0,
    w: 4,
    h: 3,
    name: 'x'.repeat(PAGE_CONTEXT_TEXT_BUDGET),
    valueConfig: { chartType: 'pie', dataSource: 1 },
  }];
  const snapshot = buildDashboardEditStateSection({ dashboardId: 7, layout: huge, filters: [], playbackMode: true });
  assert.equal(snapshot.content.includes('无法安全搭盘'), true);
  const targets = buildDashboardCanvasTargetsSection(layout, { playbackMode: true });
  assert.equal(JSON.parse(targets.content).locked, true);
  assert.deepEqual(targets.content.includes('selectedFields'), false);
});
