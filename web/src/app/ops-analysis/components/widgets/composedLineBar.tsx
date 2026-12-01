import React, { useEffect, useMemo, useState } from 'react';
import ReactEcharts from 'echarts-for-react';
import { Spin } from 'antd';
import { randomColorForLegend } from '@/app/ops-analysis/utils/randomColorForChart';
import { resolveOpsChartThemeName } from '@/app/ops-analysis/utils/chartTheme';
import ChartLegend from '@/app/ops-analysis/components/chartLegend';
import WidgetState from '@/app/ops-analysis/components/widget-state';
import type { ValueConfig } from '@/app/ops-analysis/types/dashBoard';
import { useTranslation } from '@/utils/i18n';
import {
  composeLineBarOption,
  isComposedLineBarRuntimeData,
} from '@/app/ops-analysis/composedLineBar/option';
import { parseComposedLineBarConfig } from '@/app/ops-analysis/composedLineBar/config';

interface ComposedLineBarProps {
  rawData?: unknown;
  loading?: boolean;
  config?: ValueConfig;
  onReady?: (ready?: boolean) => void;
}

const ComposedLineBar: React.FC<ComposedLineBarProps> = ({
  rawData,
  loading = false,
  config,
  onReady,
}) => {
  const { t } = useTranslation();
  const [legendSelected, setLegendSelected] = useState<Record<string, boolean>>({});
  const themeName = resolveOpsChartThemeName();
  const palette = useMemo(() => randomColorForLegend(themeName), [themeName]);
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
    });
  }, [legendSelected, palette, parsed, runtime, t]);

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
        <div className="min-w-0 flex-1">
          <ReactEcharts
            option={draw.option}
            notMerge={false}
            style={{ height: '100%', width: '100%' }}
          />
        </div>
        {draw.legend.length > 0 && (
          <ChartLegend
            data={draw.legend}
            colors={draw.colors}
            layout="vertical"
            onSelectionChange={setLegendSelected}
          />
        )}
      </div>
    </div>
  );
};

export default ComposedLineBar;
