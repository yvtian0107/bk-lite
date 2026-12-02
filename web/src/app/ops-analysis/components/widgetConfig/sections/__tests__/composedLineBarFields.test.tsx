import { cleanup, render, screen } from '@testing-library/react';
import { Form } from 'antd';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import React from 'react';
import { IntlProvider } from 'react-intl';
import type { DatasourceItem } from '@/app/ops-analysis/types/dataSource';
import { ComposedLineBarFields } from '../composedLineBarFields';

beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }),
  });
});

afterEach(cleanup);

const dataSource = {
  id: 11,
  name: '工单',
  field_schema: [
    { key: 'day', title: '日期', type: 'string' },
    { key: 'cpu', title: 'CPU', type: 'number' },
  ],
  params: [{ name: 'org', alias_name: '组织', type: 'string', filterType: 'params', value: '' }],
} as DatasourceItem;

const sources = [
  {
    chartType: 'bar',
    dataSource: 11,
    dimensionField: 'day',
    valueFields: ['cpu'],
    stackBars: true,
    params: { org: 'a' },
  },
  {
    chartType: 'line',
    dataSource: 11,
    dimensionField: 'day',
    valueFields: ['cpu'],
    params: { org: 'b' },
  },
];

const Harness = () => (
  <IntlProvider locale="zh" messages={{}}>
    <Form initialValues={{ sources }}>
        <ComposedLineBarFields
          t={(key) => key}
          dataSources={[dataSource]}
          filterDefinitions={[]}
          ensureDataSource={vi.fn(async () => dataSource)}
          onPickDataSource={() => undefined}
        />
      </Form>
    </IntlProvider>
);

describe('ComposedLineBarFields', () => {
  it('shows both original charts, their data sources, and the bar stack control', async () => {
    render(<Harness />);
    expect(await screen.findByText('dashboard.originalChart')).toBeTruthy();
    expect(screen.getByText('dashboard.mergedInChart')).toBeTruthy();
    expect(screen.getAllByText('dashboard.dataSource')).toHaveLength(2);
    expect(screen.getAllByDisplayValue('工单').length).toBe(2);
    expect(await screen.findByText('dashboard.stackBars')).toBeTruthy();
    expect(screen.getAllByText('cpu').length).toBeGreaterThan(0);
  });

  it('lists long-table series from preview rows', async () => {
    render(
      <IntlProvider locale="zh" messages={{}}>
        <Form initialValues={{
          sources: [
            {
              chartType: 'line',
              dataSource: 11,
              dimensionField: 'day',
              valueFields: ['n'],
              seriesField: 'kind',
            },
            sources[1],
          ],
        }}
        >
          <ComposedLineBarFields
            t={(key) => key}
            dataSources={[dataSource]}
            filterDefinitions={[]}
            previewData={{
              payloads: [
                { rows: [{ day: 'd1', n: 1, kind: '甲' }, { day: 'd2', n: 2, kind: '乙' }] },
                { rows: [] },
              ],
            }}
            ensureDataSource={vi.fn(async () => dataSource)}
            onPickDataSource={() => undefined}
          />
        </Form>
      </IntlProvider>,
    );
    expect(await screen.findByText('甲')).toBeTruthy();
    expect(screen.getByText('乙')).toBeTruthy();
  });
});
