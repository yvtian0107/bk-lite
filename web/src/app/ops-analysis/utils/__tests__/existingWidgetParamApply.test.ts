import assert from 'node:assert/strict';
import test from 'node:test';

import type { DashboardLayoutItem } from '@/app/ops-analysis/types/dashBoard';
import type { ScreenViewSets, ScreenWidgetItem } from '@/app/ops-analysis/types/screen';
import { buildDefaultScreenViewSets } from '@/app/ops-analysis/(pages)/view/screen/utils/viewport';
import { applyDashboardProposal } from '../applyDashboardProposal';
import { applyScreenProposal } from '../applyScreenProposal';

const allocateId = (preferred: string | undefined, used: Set<string>) => (
  preferred && !used.has(preferred) ? preferred : 'allocated-1'
);

const limitInput = { control: 'input' as const };
const modelInput = {
  control: 'select' as const,
  optionsSource: {
    type: 'static' as const,
    staticItems: [{ label: '模型', value: 'model' }],
  },
};
const storedParams = [
  {
    name: 'limit',
    alias_name: '返回条数',
    type: 'number',
    required: true,
    value: 10,
    inputConfig: limitInput,
  },
  {
    name: 'model',
    alias_name: '排行维度',
    type: 'string',
    required: true,
    value: 'model',
    inputConfig: modelInput,
  },
];

const screenWidget = (): ScreenWidgetItem => ({
  id: 'rank-1',
  kind: 'widget',
  type: 'widget',
  chartType: 'topN',
  title: 'CMDB 实例排行（按模型分类）',
  x: 40,
  y: 80,
  w: 640,
  h: 420,
  zIndex: 1,
  valueConfig: {
    chartType: 'topN',
    dataSource: 9,
    dataSourceParams: storedParams.map((param) => ({ ...param, inputConfig: { ...param.inputConfig } })),
    topNLabelField: 'model',
    topNValueField: 'count',
    decimalPlaces: 2,
    appearance: { frame: 'panel' },
    autoScroll: true,
    scrollSeconds: 5,
  },
});

const screenCanvas = (): ScreenViewSets => {
  const viewSets = buildDefaultScreenViewSets();
  viewSets.items = [screenWidget()];
  return viewSets;
};

const dashboardWidget = (): DashboardLayoutItem => ({
  i: 'rank-1',
  x: 0,
  y: 0,
  w: 8,
  h: 10,
  name: 'CMDB 实例排行（按模型分类）',
  description: '按模型看实例数量',
  valueConfig: {
    chartType: 'topN',
    dataSource: 9,
    dataSourceParams: storedParams.map((param) => ({ ...param, inputConfig: { ...param.inputConfig } })),
    topNLabelField: 'model',
    topNValueField: 'count',
    decimalPlaces: 2,
  },
});

test('screen limit delta keeps every unrequested binding, style and interaction', () => {
  const before = screenWidget();
  const result = applyScreenProposal({
    viewSets: screenCanvas(),
    proposal: {
      schemaVersion: '1.0',
      items: [{
        id: 'rank-1',
        kind: 'widget',
        chartType: 'topN',
        valueConfig: {
          chartType: 'topN',
          dataSourceParams: [{ name: 'limit', value: 20 }],
        },
      }],
    },
    allocateId,
  });
  assert.equal(result.ok, true);
  if (!result.ok) return;
  const after = result.viewSets.items.find((item) => item.id === 'rank-1');
  assert.ok(after && after.kind === 'widget');
  if (!after || after.kind !== 'widget') return;
  assert.equal(after.title, before.title);
  assert.equal(after.h, 420);
  assert.equal(after.x, before.x);
  assert.equal(after.w, before.w);
  assert.equal(after.valueConfig.autoScroll, true);
  assert.equal(after.valueConfig.scrollSeconds, 5);
  assert.deepEqual(after.valueConfig.appearance, { frame: 'panel' });
  assert.equal(after.valueConfig.dataSource, 9);
  assert.equal(after.valueConfig.topNLabelField, 'model');
  assert.equal(after.valueConfig.topNValueField, 'count');
  assert.equal(after.valueConfig.decimalPlaces, 2);
  assert.equal(after.valueConfig.dataSourceParams?.[0]?.value, 20);
  assert.equal(after.valueConfig.dataSourceParams?.[1]?.value, 'model');
  assert.deepEqual(after.valueConfig.dataSourceParams?.[0]?.inputConfig, limitInput);
  assert.deepEqual(after.valueConfig.dataSourceParams?.[1]?.inputConfig, modelInput);
  assert.equal(after.valueConfig.dataSourceParams?.[1]?.alias_name, '排行维度');
});

test('screen source change replaces params instead of keeping the old ones', () => {
  const result = applyScreenProposal({
    viewSets: screenCanvas(),
    proposal: {
      schemaVersion: '1.0',
      items: [{
        id: 'rank-1',
        chartType: 'topN',
        valueConfig: {
          dataSource: 8,
          dataSourceParams: [{ name: 'region', alias_name: '区域', value: 'east' }],
        },
      }],
    },
    allocateId,
  });
  assert.equal(result.ok, true);
  if (!result.ok) return;
  const after = result.viewSets.items.find((item) => item.id === 'rank-1');
  assert.ok(after && after.kind === 'widget');
  if (!after || after.kind !== 'widget') return;
  assert.equal(after.h, 420);
  assert.equal(after.title, 'CMDB 实例排行（按模型分类）');
  assert.equal(after.valueConfig.dataSource, 8);
  assert.deepEqual(
    after.valueConfig.dataSourceParams?.map((param) => param.name),
    ['region'],
  );
  assert.equal(after.valueConfig.autoScroll, true);
});

test('screen height, frame and scroll edits still apply on their own', () => {
  const result = applyScreenProposal({
    viewSets: screenCanvas(),
    proposal: {
      schemaVersion: '1.0',
      items: [{
        id: 'rank-1',
        h: 500,
        valueConfig: { appearance: { frame: 'bare' }, autoScroll: true, scrollSeconds: 8 },
      }],
    },
    allocateId,
  });
  assert.equal(result.ok, true);
  if (!result.ok) return;
  const after = result.viewSets.items.find((item) => item.id === 'rank-1');
  assert.ok(after && after.kind === 'widget');
  if (!after || after.kind !== 'widget') return;
  assert.equal(after.h, 500);
  assert.equal(after.valueConfig.dataSource, 9);
  assert.equal(after.valueConfig.dataSourceParams?.[0]?.value, 10);
  assert.equal(after.valueConfig.dataSourceParams?.[1]?.value, 'model');
  assert.deepEqual(after.valueConfig.appearance, { frame: 'bare' });
  assert.equal(after.valueConfig.autoScroll, true);
  assert.equal(after.valueConfig.scrollSeconds, 8);
});

test('dashboard limit delta keeps the rest of the widget', () => {
  const before = dashboardWidget();
  const result = applyDashboardProposal({
    layout: [before],
    filters: [],
    filterValues: {},
    proposal: {
      schemaVersion: '1.0',
      layout: [{
        i: 'rank-1',
        valueConfig: {
          chartType: 'topN',
          dataSourceParams: [{ name: 'limit', alias_name: '返回条数', value: 20 }],
        },
      }],
    },
    allocateId,
  });
  assert.equal(result.ok, true);
  if (!result.ok) return;
  const after = result.layout.find((item) => item.i === 'rank-1');
  assert.ok(after && !('itemType' in after && after.itemType === 'group'));
  if (!after || ('itemType' in after && after.itemType === 'group')) return;
  assert.equal(after.name, 'CMDB 实例排行（按模型分类）');
  assert.equal(after.description, '按模型看实例数量');
  assert.equal(after.h, 10);
  assert.equal(after.w, 8);
  assert.equal(after.valueConfig?.dataSource, 9);
  assert.equal(after.valueConfig?.topNLabelField, 'model');
  assert.equal(after.valueConfig?.topNValueField, 'count');
  assert.equal(after.valueConfig?.decimalPlaces, 2);
  assert.equal(after.valueConfig?.dataSourceParams?.[0]?.value, 20);
  assert.equal(after.valueConfig?.dataSourceParams?.[1]?.value, 'model');
  assert.deepEqual(after.valueConfig?.dataSourceParams?.[0]?.inputConfig, limitInput);
  assert.deepEqual(after.valueConfig?.dataSourceParams?.[1]?.inputConfig, modelInput);
});

test('dashboard source change does not keep the previous source params', () => {
  const result = applyDashboardProposal({
    layout: [dashboardWidget()],
    filters: [],
    filterValues: {},
    proposal: {
      schemaVersion: '1.0',
      layout: [{
        i: 'rank-1',
        valueConfig: {
          chartType: 'topN',
          dataSource: 8,
          dataSourceParams: [{ name: 'region', alias_name: '区域', value: 'east' }],
          topNLabelField: 'region',
          topNValueField: 'count',
        },
      }],
    },
    allocateId,
  });
  assert.equal(result.ok, true);
  if (!result.ok) return;
  const after = result.layout.find((item) => item.i === 'rank-1');
  assert.ok(after && !('itemType' in after && after.itemType === 'group'));
  if (!after || ('itemType' in after && after.itemType === 'group')) return;
  assert.equal(after.h, 10);
  assert.equal(after.name, 'CMDB 实例排行（按模型分类）');
  assert.equal(after.valueConfig?.dataSource, 8);
  assert.deepEqual(after.valueConfig?.dataSourceParams?.map((param) => param.name), ['region']);
  assert.equal(after.valueConfig?.topNLabelField, 'region');
});

test('omitted and explicit original sources change only limit on both surfaces', () => {
  const screenBefore = screenWidget();
  const dashboardBefore = dashboardWidget();
  const applyScreen = (dataSource?: number) => applyScreenProposal({
    viewSets: screenCanvas(),
    proposal: {
      schemaVersion: '1.0',
      items: [{
        id: 'rank-1',
        kind: 'widget',
        chartType: 'topN',
        valueConfig: {
          chartType: 'topN',
          ...(dataSource == null ? {} : { dataSource }),
          dataSourceParams: [{ name: 'limit', value: 20 }],
        },
      }],
    },
    allocateId,
  });
  const applyDashboard = (dataSource?: number) => applyDashboardProposal({
    layout: [dashboardWidget()],
    filters: [],
    filterValues: {},
    proposal: {
      schemaVersion: '1.0',
      layout: [{
        i: 'rank-1',
        valueConfig: {
          chartType: 'topN',
          ...(dataSource == null ? {} : { dataSource }),
          dataSourceParams: [{ name: 'limit', alias_name: '返回条数', value: 20 }],
        },
      }],
    },
    allocateId,
  });
  const screenOmitted = applyScreen();
  const screenExplicit = applyScreen(9);
  const dashboardOmitted = applyDashboard();
  const dashboardExplicit = applyDashboard(9);
  assert.equal(screenOmitted.ok && screenExplicit.ok && dashboardOmitted.ok && dashboardExplicit.ok, true);
  if (!screenOmitted.ok || !screenExplicit.ok || !dashboardOmitted.ok || !dashboardExplicit.ok) return;
  const screenA = screenOmitted.viewSets.items.find((item) => item.id === 'rank-1');
  const screenB = screenExplicit.viewSets.items.find((item) => item.id === 'rank-1');
  const dashboardA = dashboardOmitted.layout.find((item) => item.i === 'rank-1');
  const dashboardB = dashboardExplicit.layout.find((item) => item.i === 'rank-1');
  assert.deepEqual(screenA, screenB);
  assert.deepEqual(dashboardA, dashboardB);
  assert.ok(screenA && screenA.kind === 'widget');
  assert.ok(dashboardA && !('itemType' in dashboardA && dashboardA.itemType === 'group'));
  if (!screenA || screenA.kind !== 'widget' || !dashboardA || ('itemType' in dashboardA && dashboardA.itemType === 'group')) return;
  assert.equal(screenA.h, screenBefore.h);
  assert.equal(screenA.valueConfig.dataSource, 9);
  assert.equal(screenA.valueConfig.dataSourceParams?.[0]?.value, 20);
  assert.equal(screenA.valueConfig.dataSourceParams?.[1]?.value, 'model');
  assert.equal(screenA.valueConfig.decimalPlaces, 2);
  assert.equal(screenA.valueConfig.topNLabelField, 'model');
  assert.equal(screenA.valueConfig.autoScroll, true);
  assert.deepEqual(screenA.valueConfig.appearance, { frame: 'panel' });
  assert.equal(dashboardA.h, dashboardBefore.h);
  assert.equal(dashboardA.valueConfig?.dataSource, 9);
  assert.equal(dashboardA.valueConfig?.dataSourceParams?.[0]?.value, 20);
  assert.equal(dashboardA.valueConfig?.dataSourceParams?.[1]?.value, 'model');
  assert.equal(dashboardA.valueConfig?.decimalPlaces, 2);
  assert.equal(dashboardA.valueConfig?.topNLabelField, 'model');
});

test('dashboard height edit still changes only the height', () => {
  const result = applyDashboardProposal({
    layout: [dashboardWidget()],
    filters: [],
    filterValues: {},
    proposal: {
      schemaVersion: '1.0',
      layout: [{ i: 'rank-1', h: 12 }],
    },
    allocateId,
  });
  assert.equal(result.ok, true);
  if (!result.ok) return;
  const after = result.layout.find((item) => item.i === 'rank-1');
  assert.ok(after && !('itemType' in after && after.itemType === 'group'));
  if (!after || ('itemType' in after && after.itemType === 'group')) return;
  assert.equal(after.h, 12);
  assert.equal(after.valueConfig?.dataSource, 9);
  assert.equal(after.valueConfig?.dataSourceParams?.[0]?.value, 10);
  assert.equal(after.valueConfig?.decimalPlaces, 2);
});
