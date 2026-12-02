import React, { useEffect, useMemo, useState } from 'react';
import ReactEcharts from 'echarts-for-react';
import { Spin } from 'antd';
import { useChartTooltipWheelScrollRef } from '@/components/echarts-tooltip-card';
import ChartLegend from '@/app/ops-analysis/components/chartLegend';
import WidgetState from '@/app/ops-analysis/components/widget-state';
import type { ScreenRenderContext, ValueConfig } from '@/app/ops-analysis/types/dashBoard';
import { useTranslation } from '@/utils/i18n';
import {
  getOpsChartColorsByMode,
  getOpsChartThemeByMode,
  isScreenChartThemeMode,
  resolveOpsChartThemeName,
} from '@/app/ops-analysis/utils/chartTheme';
import { randomColorForLegend } from '@/app/ops-analysis/utils/randomColorForChart';
import {
  composeLineBarOption,
  isComposedLineBarRuntimeData,
} from '@/app/ops-analysis/composedLineBar/option';
import { parseComposedLineBarConfig } from '@/app/ops-analysis/composedLineBar/config';
import {
  getScreenWidgetScale,
  scaleScreenMetric,
  scaleScreenMetricFloat,
} from './shared/screenMetrics';

// 全部显示时 selected 是 {}。不整段替换 legend，合并会留下之前的 false。
const COMPOSED_LINE_BAR_REPLACE_MERGE = ['series', 'xAxis', 'yAxis', 'legend'];

interface ComposedLineBarProps {
  rawData?: unknown;
  loading?: boolean;
  config?: ValueConfig;
  screenRenderContext?: ScreenRenderContext;
  onReady?: (ready?: boolean) => void;
}

const ComposedLineBar: React.FC<ComposedLineBarProps> = ({
  rawData,
  loading = false,
  config,
  screenRenderContext,
  onReady,
}) => {
  const { t } = useTranslation();
  const chartPaneRef = useChartTooltipWheelScrollRef();
  const [legendSelected, setLegendSelected] = useState<Record<string, boolean>>({});
  const themeName = resolveOpsChartThemeName();
  const usesScreenChartTheme = isScreenChartThemeMode(config?.chartThemeMode);
  const chartTheme = useMemo(
    () => getOpsChartThemeByMode(config?.chartThemeMode),
    [config?.chartThemeMode, themeName],
  );
  const palette = useMemo(
    () => (
      usesScreenChartTheme
        ? getOpsChartColorsByMode(config?.chartThemeMode, themeName)
        : randomColorForLegend(themeName)
    ),
    [config?.chartThemeMode, themeName, usesScreenChartTheme],
  );
  const widgetScale = getScreenWidgetScale(screenRenderContext);
  const parsed = useMemo(() => parseComposedLineBarConfig(config), [config]);
  const runtime = isComposedLineBarRuntimeData(rawData) ? rawData : undefined;
  const draw = useMemo(() => {
    if (!parsed || !runtime) return null;
    return composeLineBarOption({
      config: parsed,
      payloads: runtime.payloads,
      palette,
      singleSeriesName: t('topology.treeValueTitle'),
      otherName: t('dashboard.chartOther'),
      legendSelected,
      style: {
        scale: (px) => scaleScreenMetric(px, screenRenderContext),
        scaleFloat: (px) => scaleScreenMetricFloat(px, screenRenderContext),
        usesScreenChartTheme,
        lineWidth: chartTheme.lineWidth,
        lineOpacity: chartTheme.lineOpacity,
        lineShadowBlur: chartTheme.lineShadowBlur,
        lineShadowColor: chartTheme.lineShadowColor,
        panelBg: chartTheme.panelBg,
        barShadowBlur: chartTheme.barShadowBlur,
        barShadowColor: chartTheme.barShadowColor,
      },
      chrome: {
        scale: (px) => scaleScreenMetric(px, screenRenderContext),
        scaleFloat: (px) => scaleScreenMetricFloat(px, screenRenderContext),
        theme: chartTheme,
      },
    });
  }, [
    chartTheme,
    legendSelected,
    palette,
    parsed,
    runtime,
    screenRenderContext,
    t,
    usesScreenChartTheme,
  ]);

  useEffect(() => {
    if (loading) return;
    onReady?.(draw?.kind === 'chart');
  }, [draw?.kind, loading, onReady]);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <Spin size="small" />
      </div>
    );
  }

  if (!draw || draw.kind !== 'chart' || !draw.option) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        {draw?.sourceErrors.map((error) => (
          <div key={error.slot} className="px-2 pt-1 text-xs text-[var(--color-text-3)]">
            {t('dashboard.composedSourceFailed', undefined, { name: error.name })}
          </div>
        ))}
        <div className="min-h-0 flex-1">
          <WidgetState />
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col pt-2">
      {draw.sourceErrors.map((error) => (
        <div key={error.slot} className="px-2 pb-1 text-xs text-[var(--color-text-3)]">
          {t('dashboard.composedSourceFailed', undefined, { name: error.name })}
        </div>
      ))}
      <div className="flex min-h-0 flex-1 flex-row">
        <div ref={chartPaneRef} className="min-h-0 min-w-0 flex-1">
          <ReactEcharts
            option={draw.option}
            notMerge={false}
            replaceMerge={COMPOSED_LINE_BAR_REPLACE_MERGE}
            style={{ height: '100%', width: '100%' }}
          />
        </div>
        {draw.legend.length > 0 && (
          <ChartLegend
            data={draw.legend}
            colors={draw.colors}
            layout="vertical"
            textColor={chartTheme.axisLabelColor}
            scale={widgetScale}
            onSelectionChange={setLegendSelected}
          />
        )}
      </div>
    </div>
  );
};

export default ComposedLineBar;
