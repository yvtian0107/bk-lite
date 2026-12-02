import { ChartDataTransformer } from '@/app/ops-analysis/utils/chartDataTransform';
import {
  planLineBarMapping,
  toLineBarFieldMapping,
  type LineBarFieldMappingInput,
  type LineBarMappingPlan,
} from '@/app/ops-analysis/utils/lineBarFieldMapping';

/** 和 seriesFromTransform 使用同一套系列键。单值用字段名，不用裸的 value。 */
export const composedDrawSeriesKey = (
  plan: LineBarMappingPlan,
  index: number,
  itemName: string,
): string => {
  if (plan.kind === 'wide') return plan.valueFields[index] || itemName;
  if (plan.kind === 'single' || plan.kind === 'legacy') return plan.valueField || itemName;
  return itemName;
};

export const composedSlotRows = (raw: unknown, slot: 0 | 1): unknown => {
  if (!raw || typeof raw !== 'object' || !('payloads' in raw)) return undefined;
  const payloads = (raw as { payloads?: unknown }).payloads;
  if (!Array.isArray(payloads)) return undefined;
  const payload = payloads[slot];
  if (!payload || typeof payload !== 'object') return undefined;
  if ('failed' in payload && (payload as { failed?: boolean }).failed) return undefined;
  return 'rows' in payload ? (payload as { rows?: unknown }).rows : undefined;
};

/** 宽表和单值直接用字段名。长表在有查询或预览数据时列出真实系列名。 */
export const listComposedSeriesKeys = (
  source: LineBarFieldMappingInput | undefined,
  rows?: unknown,
): string[] => {
  const plan = planLineBarMapping(source);
  if (plan.kind === 'wide') return [...plan.valueFields];
  if (plan.kind === 'single' || plan.kind === 'legacy') {
    return plan.valueField ? [plan.valueField] : [];
  }
  if (plan.kind !== 'long' || rows == null) return [];
  const data = ChartDataTransformer.transformToLineBarData(rows, toLineBarFieldMapping(source));
  const names = (data.series ?? [])
    .map((item) => item.name.trim())
    .filter(Boolean);
  return [...new Set(names)];
};
