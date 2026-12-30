'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import type { EChartsType } from 'echarts/core';
import type { EChartsOption } from 'echarts';
import type { DateTimePreferences } from '@/platform/preferences/dateTime';
import { formatAccountDateTime } from '@/platform/preferences/dateTime';
import type { MonitorAlertSnapshotSeries } from './alert-model';
import styles from './monitor.module.css';

type EchartsCore = typeof import('./echarts-setup').default;

interface Props {
  series: MonitorAlertSnapshotSeries[];
  thresholds: number[];
  unit: string;
  preferences: DateTimePreferences;
}

function cssVar(name: string, fallback: string) {
  if (typeof window === 'undefined') return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

export default function AlertSnapshotChart({ series, thresholds, unit, preferences }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<EChartsType | null>(null);
  const [echartsMod, setEchartsMod] = useState<EchartsCore | null>(null);

  useEffect(() => {
    let cancelled = false;
    void import('./echarts-setup').then((mod) => {
      if (!cancelled) setEchartsMod(mod.default);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const option = useMemo((): EChartsOption | null => {
    if (!series.length) return null;
    const primary = cssVar('--color-primary', '#3b6cff');
    const warning = cssVar('--color-warning', '#f5a524');
    const text = cssVar('--color-text-3', '#8b93a7');
    const split = cssVar('--color-border-1', '#eceff5');
    return {
      animation: false,
      grid: { left: 36, right: 12, top: 16, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        formatter: (params: unknown) => {
          const rows = (Array.isArray(params) ? params : [params]) as Array<{
            axisValue?: number | string;
            seriesName?: string;
            value?: number | string | (number | string)[];
          }>;
          const first = rows[0];
          if (!first) return '';
          const time = formatAccountDateTime(Number(first.axisValue), preferences);
          const lines = rows.flatMap((row) => {
            const raw = Array.isArray(row.value) ? row.value[1] : row.value;
            if (raw == null || raw === '') return [];
            return [`${row.seriesName || ''}: ${raw}${unit ? ` ${unit}` : ''}`];
          });
          return `${time}<br/>${lines.join('<br/>')}`;
        },
      },
      xAxis: {
        type: 'time',
        axisLabel: { color: text, fontSize: 10 },
        axisLine: { lineStyle: { color: split } },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: text, fontSize: 10 },
        splitLine: { lineStyle: { color: split } },
      },
      series: series.map((item, index) => ({
        type: 'line' as const,
        name: item.ref,
        showSymbol: false,
        data: item.points.map((point) => [point.time, point.value]),
        lineStyle: { width: 2, color: index === 0 ? primary : warning },
        markLine: index === 0 && thresholds.length
          ? {
            silent: true,
            symbol: 'none',
            lineStyle: { type: 'dashed' as const, color: warning },
            data: thresholds.map((value) => ({ yAxis: value })),
          }
          : undefined,
      })),
    };
  }, [preferences, series, thresholds, unit]);

  useEffect(() => {
    const container = containerRef.current;
    if (!echartsMod || !container || !option) return;
    const instance = instanceRef.current || echartsMod.init(container);
    instanceRef.current = instance;
    instance.setOption(option, { notMerge: true });
    const resize = () => instance.resize();
    window.addEventListener('resize', resize);
    return () => {
      window.removeEventListener('resize', resize);
    };
  }, [echartsMod, option]);

  useEffect(() => () => {
    instanceRef.current?.dispose();
    instanceRef.current = null;
  }, []);

  if (!series.length) return null;
  return <div className={styles.alertSnapshotChart} ref={containerRef} />;
}
