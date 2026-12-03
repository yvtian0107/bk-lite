import type {
  ChartFieldMapping,
  LineBarChartData,
  SeriesDataItem,
} from '@/app/ops-analysis/utils/chartDataTransform';
import {
  presentBar,
  readChartDisplay,
  type ChartDisplaySource,
} from '@/app/ops-analysis/utils/chartDisplay';
import type { ChartValueFormatConfig } from '@/app/ops-analysis/utils/chartValueFormat';

export const LINE_BAR_OVERLAY_KEYS = [
  'overlayFields',
  'overlayRightAxis',
  'overlayUnit',
  'overlayUnitId',
  'overlayConversionFactor',
  'overlayDecimalPlaces',
] as const;

const DUAL_AXIS_THRESHOLD = 20;

export interface LineBarAxisSeries {
  overlay?: boolean;
  data?: Array<number | null>;
}

export interface LineBarAxisPlan {
  mode: 'single' | 'auto' | 'overlay';
  /** 与数据系列对齐。0 是左轴。 */
  yAxisIndex: number[];
}

/**
 * 没选叠加时，折线沿用 20 倍自动分轴，柱状不分。
 * 选了叠加且右轴关闭时不分轴。右轴打开时，叠加系列在右，主系列在左。
 */
export const planLineBarYAxis = (input: {
  chartType: 'line' | 'bar';
  series: readonly LineBarAxisSeries[];
  rightAxis: boolean;
}): LineBarAxisPlan => {
  const overlay = input.series.some((item) => item.overlay);
  if (!overlay) {
    if (input.chartType !== 'line') {
      return { mode: 'single', yAxisIndex: input.series.map(() => 0) };
    }
    const right = autoDualAxisRightIndexes(input.series);
    if (right.length === 0) {
      return { mode: 'single', yAxisIndex: input.series.map(() => 0) };
    }
    const rightSet = new Set(right);
    return {
      mode: 'auto',
      yAxisIndex: input.series.map((_, index) => (rightSet.has(index) ? 1 : 0)),
    };
  }
  if (!input.rightAxis) {
    return { mode: 'single', yAxisIndex: input.series.map(() => 0) };
  }
  return {
    mode: 'overlay',
    yAxisIndex: input.series.map((item) => (item.overlay ? 1 : 0)),
  };
};

const autoDualAxisRightIndexes = (series: readonly LineBarAxisSeries[]): number[] => {
  if (series.length < 2) return [];
  const seriesMaxValues = series.map((item) => {
    const nums = (item.data || []).filter((value): value is number => (
      typeof value === 'number' && value > 0
    ));
    return nums.length > 0 ? Math.max(...nums) : 0;
  });
  const maxVal = Math.max(...seriesMaxValues);
  const positive = seriesMaxValues.filter((value) => value > 0);
  const minVal = positive.length > 0 ? Math.min(...positive) : 0;
  if (!(minVal > 0 && maxVal / minVal >= DUAL_AXIS_THRESHOLD)) return [];
  const threshold = maxVal / DUAL_AXIS_THRESHOLD;
  const large = new Set(
    seriesMaxValues.flatMap((value, index) => (value >= threshold ? [index] : [])),
  );
  return series.map((_, index) => index).filter((index) => !large.has(index));
};

export const overlayValueFormat = (config?: {
  overlayUnit?: string;
  overlayUnitId?: string;
  overlayConversionFactor?: number;
  overlayDecimalPlaces?: number;
}): ChartValueFormatConfig => ({
  unit: config?.overlayUnit,
  unitId: config?.overlayUnitId,
  conversionFactor: config?.overlayConversionFactor,
  decimalPlaces: config?.overlayDecimalPlaces,
});

export const lineBarPointFormat = (
  config: ChartValueFormatConfig & {
    overlayRightAxis?: boolean;
    overlayUnit?: string;
    overlayUnitId?: string;
    overlayConversionFactor?: number;
    overlayDecimalPlaces?: number;
  } | undefined,
  series: { overlay?: true } | undefined,
): ChartValueFormatConfig | undefined => {
  if (series?.overlay && config?.overlayRightAxis === true) {
    return overlayValueFormat(config);
  }
  return config;
};

/** 柱是方块，线是圆点。纯折线或纯柱与原来的标记一致。 */
export const lineBarTooltipMarkerRadius = (
  seriesType: string | undefined,
  scaledSquare: number,
): string => (seriesType === 'bar' ? `${scaledSquare}px` : '50%');

export const overlaySeriesStack = (
  series: readonly { type?: string }[],
  stackBars: boolean,
): Array<string | undefined> => series.map((item) => (
  stackBars && item.type === 'bar' ? 'total' : undefined
));

export const hasOverlaySeries = (
  chart: { series?: readonly { overlay?: true }[] },
): boolean => chart.series?.some((series) => series.overlay === true) ?? false;

/**
 * 柱状图始终走 presentBar。折线只在叠了柱时才按柱侧重排。
 * 没叠时原样返回，空叠加的折线不经过条数和排序。
 */
export const presentConfiguredLineBar = (
  chart: LineBarChartData,
  config: ChartDisplaySource | undefined,
  input: {
    rawData: unknown;
    mapping: ChartFieldMapping | undefined;
    otherName: string;
    chartType: 'line' | 'bar';
  },
): LineBarChartData => {
  const overlay = hasOverlaySeries(chart);
  if (input.chartType !== 'bar' && !overlay) return chart;
  const source = { ...config, chartType: input.chartType };
  return presentBar(chart, readChartDisplay(source), {
    rawData: input.rawData,
    mapping: input.mapping,
    otherName: input.otherName,
    ...(overlay
      ? {
        barSeries: (series: SeriesDataItem) => (
          input.chartType === 'line' ? series.overlay === true : series.overlay !== true
        ),
      }
      : {}),
  });
};
