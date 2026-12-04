import assert from 'node:assert/strict';
import test from 'node:test';

import { composedSourcesHardRefuse } from '@/app/ops-analysis/composedLineBar/merge';

const source = (chartType: 'line' | 'bar') => ({
  chartType,
  dataSource: 1,
  dimensionField: 'day',
  valueField: 'n',
});

const rows = (days: string[]) => days.map((day, index) => ({ day, n: index }));

test('a composed proposal is refused when the categories do not overlap or a query fails', () => {
  assert.equal(
    composedSourcesHardRefuse([source('line'), source('bar')], {
      initiator: { rows: rows(['d1']) },
      partner: { rows: rows(['z9']) },
    }),
    'no-overlap',
  );
  assert.equal(
    composedSourcesHardRefuse([source('line'), source('bar')], {
      initiator: { failed: true },
      partner: { rows: rows(['d1']) },
    }),
    'query-failed',
  );
  assert.equal(
    composedSourcesHardRefuse([source('line'), source('bar')], {
      initiator: { rows: rows(['d1', 'd2']) },
      partner: { rows: rows(['d2', 'd3']) },
    }),
    null,
  );
});
