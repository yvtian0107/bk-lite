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

describe('composed series stay addressable by source', () => {
  it('keeps a single-value series under its field name and source slot', () => {
    const saved = toComposedValueConfig({
      sources: [
        {
          ...cell,
          chartType: 'bar',
          dimensionField: 'day',
          valueFields: ['cpu'],
          mergeTitle: '柱',
          interaction: { kind: 'data', name: '柱链接', url: 'https://example.com/bar', openMode: 'sameTab' },
        },
        { ...cell, chartType: 'line', dimensionField: 'day', valueFields: ['n', 'm'], mergeTitle: '线', x: 8 },
      ],
    });
    expect(saved.ok).toBe(true);
    if (!saved.ok) return;
    expect(saved.valueConfig).not.toHaveProperty('interaction');
    expect(saved.valueConfig.sources[0].interaction?.url).toBe('https://example.com/bar');
    const draw = composeLineBarOption({
      config: saved.valueConfig,
      palette: ['#111111', '#222222', '#333333'],
      singleSeriesName: '值',
      payloads: [
        { rows: [{ day: 'd1', cpu: 1 }, { day: 'd2', cpu: 2 }] },
        { rows: [{ day: 'd1', n: 3, m: 4 }, { day: 'd2', n: 5, m: 6 }] },
      ],
    });
    const drawn = draw.option?.series.filter((series) => !isReferenceGuideSeriesId(series.id)) ?? [];
    expect(drawn.map((series) => series.name)).toEqual(['值', 'n', 'm']);
    expect((drawn[0] as { sourceSlot?: number }).sourceSlot).toBe(0);
    expect((drawn[1] as { sourceSlot?: number }).sourceSlot).toBe(1);
  });
});
