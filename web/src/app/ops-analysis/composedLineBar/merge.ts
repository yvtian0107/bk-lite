import type {
  DashboardLayoutItem,
  DashboardWidgetLayoutItem,
  ValueConfig,
  WidgetInteractionLink,
} from '@/app/ops-analysis/types/dashBoard';
import { ChartDataTransformer } from '@/app/ops-analysis/utils/chartDataTransform';
import { applyChartDisplay } from '@/app/ops-analysis/utils/chartDisplay';
import { DASHBOARD_GRID_COLS } from '@/app/ops-analysis/utils/dashboardGridColumns';
import {
  isDashboardGroupItem,
  isDashboardWidgetItem,
} from '@/app/ops-analysis/utils/dashboardGroups';
import {
  planLineBarMapping,
  toLineBarFieldMapping,
} from '@/app/ops-analysis/utils/lineBarFieldMapping';
import { canPlaceDashboardWidgetAt } from '@/app/ops-analysis/utils/widgetCopy';

import { alignComposedCategories } from './alignment';
import {
  COMPOSED_LINE_BAR_CHART_TYPE,
  parseComposedLineBarConfig,
  toComposedValueConfig,
  type ComposedLineBarConfig,
  type ComposedLineBarSource,
} from './config';

export interface MergeQueryPayload {
  failed?: boolean;
  rows?: unknown;
}

export interface CommittedMerge {
  initiatorId: string;
  partnerId: string;
  x: number;
  y: number;
  w: number;
  h: number;
  groupId: string | null;
  valueConfig: ComposedLineBarConfig;
}

export type MergeRefuseReason =
  | 'missing'
  | 'not-configured'
  | 'already-composed'
  | 'query-failed'
  | 'no-overlap';

export type MergeConfirmReason = 'partial-overlap' | 'different-units';

export type MergeAssessment =
  | { kind: 'refuse'; reason: MergeRefuseReason }
  | { kind: 'confirm'; reasons: MergeConfirmReason[]; committed: CommittedMerge }
  | { kind: 'ready'; committed: CommittedMerge };

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);

export const isMergeableLineBarConfig = (valueConfig: unknown): boolean => {
  if (!isRecord(valueConfig)) return false;
  if (valueConfig.chartType !== 'line' && valueConfig.chartType !== 'bar') return false;
  const plan = planLineBarMapping(valueConfig);
  return plan.kind !== 'incomplete' && plan.kind !== 'conflict';
};

const unitsDiffer = (
  left: { unit?: string; unitId?: string },
  right: { unit?: string; unitId?: string },
): boolean => {
  const leftId = left.unitId?.trim() || '';
  const rightId = right.unitId?.trim() || '';
  if (leftId && rightId) return leftId !== rightId;
  if (leftId || rightId) return true;
  return (left.unit?.trim() || '') !== (right.unit?.trim() || '');
};

const overlaps = (
  left: { x: number; y: number; w: number; h: number },
  right: { x: number; y: number; w: number; h: number },
) => !(
  left.x + left.w <= right.x
  || right.x + right.w <= left.x
  || left.y + left.h <= right.y
  || right.y + right.h <= left.y
);

const sameGroup = (
  item: DashboardLayoutItem,
  groupId: string | null,
): item is DashboardWidgetLayoutItem => (
  isDashboardWidgetItem(item) && (item.groupId ?? null) === groupId
);

const groupColumns = (layout: readonly DashboardLayoutItem[], groupId: string | null) => {
  if (!groupId) return DASHBOARD_GRID_COLS;
  const group = layout.find((item) => item.i === groupId && isDashboardGroupItem(item));
  return group ? group.w : DASHBOARD_GRID_COLS;
};

const sourceDraft = (widget: DashboardWidgetLayoutItem) => {
  const config = widget.valueConfig ?? {};
  return {
    chartType: config.chartType,
    dataSource: config.dataSource,
    dataSourceParams: config.dataSourceParams,
    filterBindings: config.filterBindings,
    dimensionField: config.dimensionField,
    valueField: config.valueField,
    valueFields: config.valueFields,
    seriesField: config.seriesField,
    unit: config.unit,
    unitId: config.unitId,
    conversionFactor: config.conversionFactor,
    decimalPlaces: config.decimalPlaces,
    displayLimit: config.displayLimit,
    sortByValue: config.sortByValue,
    stackBars: config.stackBars,
    referenceLines: config.referenceLines,
    thresholdColors: config.thresholdColors,
    mergeTitle: widget.name,
    mergeDescription: widget.description,
    interaction: config.interaction,
    x: widget.x,
    y: widget.y,
    w: widget.w,
    h: widget.h,
    groupId: widget.groupId ?? null,
  };
};

const categoriesOf = (widget: DashboardWidgetLayoutItem, rows: unknown) => (
  ChartDataTransformer.transformToLineBarData(rows, toLineBarFieldMapping(widget.valueConfig))
);

const mergedGeometry = (
  initiator: DashboardWidgetLayoutItem,
  partner: DashboardWidgetLayoutItem,
) => {
  const w = Math.min(DASHBOARD_GRID_COLS, Math.max(initiator.w, partner.w));
  const x = initiator.x + w > DASHBOARD_GRID_COLS
    ? Math.max(0, DASHBOARD_GRID_COLS - w)
    : initiator.x;
  return {
    x,
    y: initiator.y,
    w,
    h: initiator.h + partner.h,
    groupId: initiator.groupId ?? null,
  };
};

const pushSameGroupSiblings = (
  layout: DashboardLayoutItem[],
  placedId: string,
  groupId: string | null,
): DashboardLayoutItem[] => {
  const next = layout.map((item) => ({ ...item }));
  let guard = 0;
  let moved = true;
  while (moved && guard < 64) {
    moved = false;
    guard += 1;
    const widgets = next.filter((item) => sameGroup(item, groupId));
    widgets.forEach((item) => {
      if (item.i === placedId) return;
      widgets.forEach((other) => {
        if (other.i === item.i || !overlaps(item, other)) return;
        const blocker = other.i === placedId || other.y + other.h <= item.y ? other : item;
        const movable = blocker === item ? other : item;
        if (movable.i === placedId) return;
        const nextY = blocker.y + blocker.h;
        if (movable.y < nextY) {
          movable.y = nextY;
          moved = true;
        }
      });
    });
  }
  return next;
};

export const assessMerge = ({
  layout,
  initiatorId,
  partnerId,
  payloads,
}: {
  layout: readonly DashboardLayoutItem[];
  initiatorId: string;
  partnerId: string;
  payloads: { initiator?: MergeQueryPayload; partner?: MergeQueryPayload };
}): MergeAssessment => {
  if (initiatorId === partnerId) return { kind: 'refuse', reason: 'missing' };
  const initiator = layout.find((item) => item.i === initiatorId);
  const partner = layout.find((item) => item.i === partnerId);
  if (!initiator || !partner || !isDashboardWidgetItem(initiator) || !isDashboardWidgetItem(partner)) {
    return { kind: 'refuse', reason: 'missing' };
  }
  const initiatorType = initiator.valueConfig?.chartType;
  const partnerType = partner.valueConfig?.chartType;
  if (initiatorType === COMPOSED_LINE_BAR_CHART_TYPE || partnerType === COMPOSED_LINE_BAR_CHART_TYPE) {
    return { kind: 'refuse', reason: 'already-composed' };
  }
  if (!isMergeableLineBarConfig(initiator.valueConfig) || !isMergeableLineBarConfig(partner.valueConfig)) {
    return { kind: 'refuse', reason: 'not-configured' };
  }
  if (payloads.initiator?.failed || payloads.partner?.failed || payloads.initiator?.rows == null || payloads.partner?.rows == null) {
    return { kind: 'refuse', reason: 'query-failed' };
  }
  const initiatorData = categoriesOf(initiator, payloads.initiator.rows);
  const partnerData = categoriesOf(partner, payloads.partner.rows);
  const aligned = alignComposedCategories({
    initiator: { role: initiatorType === 'bar' ? 'bar' : 'line', data: initiatorData },
    partner: { role: partnerType === 'bar' ? 'bar' : 'line', data: partnerData },
  });
  if (aligned.kind === 'no-overlap') return { kind: 'refuse', reason: 'no-overlap' };

  const saved = toComposedValueConfig({
    interaction: initiator.valueConfig?.interaction,
    sources: [
      { ...sourceDraft(initiator), interaction: undefined },
      sourceDraft(partner),
    ],
  });
  if (!saved.ok) return { kind: 'refuse', reason: 'not-configured' };
  const committed: CommittedMerge = {
    initiatorId,
    partnerId,
    ...mergedGeometry(initiator, partner),
    valueConfig: saved.valueConfig,
  };
  const reasons: MergeConfirmReason[] = [];
  const initiatorLabels = new Set(initiatorData.categories);
  const partnerLabels = new Set(partnerData.categories);
  const partial = initiatorData.categories.some((label) => !partnerLabels.has(label))
    || partnerData.categories.some((label) => !initiatorLabels.has(label));
  if (partial) reasons.push('partial-overlap');
  if (unitsDiffer(initiator.valueConfig ?? {}, partner.valueConfig ?? {})) {
    reasons.push('different-units');
  }
  if (reasons.length > 0) return { kind: 'confirm', reasons, committed };
  return { kind: 'ready', committed };
};

export const commitMerge = (
  layout: readonly DashboardLayoutItem[],
  committed: CommittedMerge,
): DashboardLayoutItem[] => {
  const initiator = layout.find((item) => item.i === committed.initiatorId);
  if (!initiator || !isDashboardWidgetItem(initiator)) return [...layout];
  const next = layout
    .filter((item) => item.i !== committed.partnerId)
    .map((item) => (
      item.i === committed.initiatorId
        ? {
          ...initiator,
          x: committed.x,
          y: committed.y,
          w: committed.w,
          h: committed.h,
          groupId: committed.groupId,
          valueConfig: committed.valueConfig,
        }
        : item
    ));
  return pushSameGroupSiblings(next, committed.initiatorId, committed.groupId);
};

/** Records undo and then places the card. Callers pass recordUndoRef.current. */
export const commitRecordedMerge = (
  layout: readonly DashboardLayoutItem[],
  committed: CommittedMerge,
  recordUndo: () => void,
): DashboardLayoutItem[] => {
  recordUndo();
  return commitMerge(layout, committed);
};

const restoredConfig = (
  source: ComposedLineBarSource,
  interaction: WidgetInteractionLink | undefined,
): ValueConfig => {
  const next: ValueConfig & Record<string, unknown> = {
    chartType: source.chartType,
    dataSource: source.dataSource,
    dataSourceParams: source.dataSourceParams,
    filterBindings: source.filterBindings,
    dimensionField: source.dimensionField,
    valueField: source.valueField,
    valueFields: source.valueFields,
    seriesField: source.seriesField,
    unit: source.unit,
    unitId: source.unitId,
    conversionFactor: source.conversionFactor,
    decimalPlaces: source.decimalPlaces,
    thresholdColors: source.thresholdColors,
    interaction,
  };
  applyChartDisplay(next, source);
  delete next.sources;
  delete next.seriesVisibility;
  return next;
};

const placeSplitWidget = (
  layout: DashboardLayoutItem[],
  source: ComposedLineBarSource,
  id: string,
): { x: number; y: number; groupId: string | null } => {
  const groupExists = source.groupId == null
    || layout.some((item) => item.i === source.groupId && isDashboardGroupItem(item));
  const groupId = groupExists ? (source.groupId ?? null) : null;
  const cols = groupColumns(layout, groupId);
  const blockers = layout.filter((item) => sameGroup(item, groupId) && item.i !== id);
  const size = { w: source.w, h: source.h };
  if (canPlaceDashboardWidgetAt(source.x, source.y, size, blockers, cols)) {
    return { x: source.x, y: source.y, groupId };
  }
  const maxY = Math.max(0, ...blockers.map((item) => item.y + item.h), 0);
  for (let y = 0; y <= maxY + size.h; y += 1) {
    for (let x = 0; x <= cols - size.w; x += 1) {
      if (canPlaceDashboardWidgetAt(x, y, size, blockers, cols)) {
        return { x, y, groupId };
      }
    }
  }
  return { x: 0, y: maxY, groupId };
};

export const splitComposedChart = (
  layout: readonly DashboardLayoutItem[],
  widgetId: string,
  createId: () => string = () => `${widgetId}-partner`,
): DashboardLayoutItem[] => {
  const card = layout.find((item) => item.i === widgetId);
  if (!card || !isDashboardWidgetItem(card)) return [...layout];
  const parsed = parseComposedLineBarConfig(card.valueConfig);
  if (!parsed) return [...layout];
  const [initiatorSource, partnerSource] = parsed.sources;
  const without = layout.filter((item) => item.i !== widgetId);
  const initiatorPlace = placeSplitWidget(without, initiatorSource, widgetId);
  const initiator: DashboardWidgetLayoutItem = {
    ...card,
    i: widgetId,
    name: card.name,
    description: card.description,
    x: initiatorPlace.x,
    y: initiatorPlace.y,
    w: initiatorSource.w,
    h: initiatorSource.h,
    groupId: initiatorPlace.groupId,
    valueConfig: restoredConfig(initiatorSource, parsed.interaction),
  };
  const withInitiator = [...without, initiator];
  const partnerId = createId();
  const partnerPlace = placeSplitWidget(withInitiator, partnerSource, partnerId);
  const partner: DashboardWidgetLayoutItem = {
    i: partnerId,
    name: partnerSource.mergeTitle,
    description: partnerSource.mergeDescription,
    x: partnerPlace.x,
    y: partnerPlace.y,
    w: partnerSource.w,
    h: partnerSource.h,
    groupId: partnerPlace.groupId,
    valueConfig: restoredConfig(partnerSource, partnerSource.interaction),
  };
  return [...withInitiator, partner];
};

export const splitRecordedChart = (
  layout: readonly DashboardLayoutItem[],
  widgetId: string,
  recordUndo: () => void,
  createId?: () => string,
): DashboardLayoutItem[] => {
  const card = layout.find((item) => item.i === widgetId);
  if (!card || !isDashboardWidgetItem(card) || !parseComposedLineBarConfig(card.valueConfig)) {
    return [...layout];
  }
  recordUndo();
  return splitComposedChart(layout, widgetId, createId);
};
