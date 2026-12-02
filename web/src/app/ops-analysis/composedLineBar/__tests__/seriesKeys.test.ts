import { describe, expect, it } from 'vitest';

import {
  composeLineBarOption,
} from '@/app/ops-analysis/composedLineBar/option';
import { toComposedValueConfig } from '@/app/ops-analysis/composedLineBar/config';
import { isReferenceGuideSeriesId } from '@/app/ops-analysis/utils/barLineGuides';
import { listComposedSeriesKeys } from '@/app/ops-analysis/composedLineBar/seriesKeys';

const cell = { x: 0, y: 0, w: 8, h: 4, groupId: null, mergeTitle: '图' };

describe('listComposedSeriesKeys', () => {
  it('uses the value field name for a single-value table', () => {
    expect(listComposedSeriesKeys({
      dimensionField: 'day',
      valueFields: ['cpu'],
    })).toEqual(['cpu']);
  });

  it('lists long-table series from rows and stays empty without them', () => {
    const source = { dimensionField: 'day', valueFields: ['n'], seriesField: 'kind' };
    expect(listComposedSeriesKeys(source)).toEqual([]);
    expect(listComposedSeriesKeys(source, [
      { day: 'd1', n: 1, kind: '甲' },
      { day: 'd2', n: 2, kind: '乙' },
      { day: 'd3', n: 3, kind: '甲' },
    ])).toEqual(['甲', '乙']);
  });
});

describe('composed series keys hide the drawn series', () => {
  it('hides a single-value series by its field name', () => {
    const saved = toComposedValueConfig({
      seriesVisibility: { hidden: [{ slot: 0, seriesKey: 'cpu' }] },
      sources: [
        { ...cell, chartType: 'bar', dimensionField: 'day', valueFields: ['cpu'], mergeTitle: '柱' },
        { ...cell, chartType: 'line', dimensionField: 'day', valueFields: ['n', 'm'], mergeTitle: '线', x: 8 },
      ],
    });
    expect(saved.ok).toBe(true);
    if (!saved.ok) return;
    const draw = composeLineBarOption({
      config: saved.valueConfig,
      palette: ['#111111', '#222222', '#333333'],
      singleSeriesName: '值',
      payloads: [
        { rows: [{ day: 'd1', cpu: 1 }, { day: 'd2', cpu: 2 }] },
        { rows: [{ day: 'd1', n: 3, m: 4 }, { day: 'd2', n: 5, m: 6 }] },
      ],
    });
    const names = draw.option?.series
      .filter((series) => !isReferenceGuideSeriesId(series.id))
      .map((series) => series.name);
    expect(names).toEqual(['n', 'm']);
  });

  it('hides a long-table series by the name taken from the rows', () => {
    const saved = toComposedValueConfig({
      seriesVisibility: { hidden: [{ slot: 1, seriesKey: '乙' }] },
      sources: [
        { ...cell, chartType: 'line', dimensionField: 'day', valueFields: ['cpu'], mergeTitle: '线' },
        {
          ...cell,
          chartType: 'bar',
          dimensionField: 'day',
          valueFields: ['n'],
          seriesField: 'kind',
          mergeTitle: '柱',
          x: 8,
        },
      ],
    });
    expect(saved.ok).toBe(true);
    if (!saved.ok) return;
    const draw = composeLineBarOption({
      config: saved.valueConfig,
      palette: ['#111111', '#222222', '#333333'],
      singleSeriesName: '值',
      payloads: [
        { rows: [{ day: 'd1', cpu: 1 }] },
        {
          rows: [
            { day: 'd1', n: 1, kind: '甲' },
            { day: 'd1', n: 2, kind: '乙' },
          ],
        },
      ],
    });
    const names = draw.option?.series
      .filter((series) => !isReferenceGuideSeriesId(series.id))
      .map((series) => series.name);
    expect(names).toEqual(['值', '甲']);
  });
});
