import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { Form, Input } from 'antd';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import React, { useEffect } from 'react';
import type { DatasourceItem } from '@/app/ops-analysis/types/dataSource';
import { buildChartRoleFields } from '../chartRoleFieldsSection';
import { LineBarOverlayFields } from '../lineBarOverlayFields';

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

const options = [
  { label: 'created', value: 'created' },
  { label: 'desk', value: 'desk' },
  { label: 'defect', value: 'defect' },
];

describe('LineBarOverlayFields', () => {
  it('keeps overlay out of the shared role builder and shows the bar title on a line', () => {
    expect(buildChartRoleFields('line', (key) => key, false).map((role) => role.name)).toEqual([
      'dimensionField',
      'valueFields',
      'seriesField',
    ]);
    render(
      <Form>
        <LineBarOverlayFields
          t={(key) => key}
          chartType="line"
          selectedDataSource={{ id: 1 } as DatasourceItem}
          options={options}
        />
      </Form>,
    );
    expect(screen.getByText('dashboard.overlayBarTitle')).toBeTruthy();
    expect(screen.queryByText('dashboard.overlayRightAxis')).toBeNull();
    expect(screen.queryByText('dashboard.stackBars')).toBeNull();
  });

  it('shows the line title on a bar and reveals the right axis only after a field is chosen', async () => {
    let formApi: ReturnType<typeof Form.useForm>[0] | undefined;
    const Ready = () => {
      const [form] = Form.useForm();
      useEffect(() => {
        formApi = form;
      }, [form]);
      return (
        <Form form={form} initialValues={{ valueFields: ['created'] }}>
          <LineBarOverlayFields
            t={(key) => key}
            chartType="bar"
            selectedDataSource={{ id: 1 } as DatasourceItem}
            options={options}
          />
        </Form>
      );
    };
    render(<Ready />);
    expect(screen.getByText('dashboard.overlayLineTitle')).toBeTruthy();
    expect(screen.queryByText('dashboard.overlayRightAxis')).toBeNull();
    expect(screen.queryByText('dashboard.stackBars')).toBeNull();

    await act(async () => {
      formApi?.setFieldValue('overlayFields', ['desk']);
    });
    await waitFor(() => {
      expect(screen.getByText('dashboard.overlayRightAxis')).toBeTruthy();
    });
    expect(screen.queryByText('dashboard.stackBars')).toBeNull();
    expect(screen.queryByText('topology.nodeConfig.unit')).toBeNull();

    await act(async () => {
      formApi?.setFieldValue('overlayRightAxis', true);
    });
    await waitFor(() => {
      expect(screen.getByText('topology.nodeConfig.unit')).toBeTruthy();
    });
  });

  it('clears and disables the overlay when a series field is selected', async () => {
    let formApi: ReturnType<typeof Form.useForm>[0] | undefined;
    const Ready = () => {
      const [form] = Form.useForm();
      useEffect(() => {
        formApi = form;
      }, [form]);
      return (
        <Form
          form={form}
          initialValues={{
            overlayFields: ['desk'],
            overlayRightAxis: true,
            overlayUnit: '次',
          }}
        >
          <Form.Item name="seriesField" hidden>
            <Input />
          </Form.Item>
          <LineBarOverlayFields
            t={(key) => key}
            chartType="line"
            selectedDataSource={{ id: 1 } as DatasourceItem}
            options={options}
          />
        </Form>
      );
    };
    render(<Ready />);
    await act(async () => {
      formApi?.setFieldValue('seriesField', 'stage');
    });
    await waitFor(() => {
      expect(formApi?.getFieldValue('overlayFields')).toEqual([]);
    });
    expect(formApi?.getFieldValue('overlayRightAxis')).toBe(false);
    expect(formApi?.getFieldValue('overlayUnit')).toBeUndefined();
    expect(document.querySelector('.ant-select-disabled')).toBeTruthy();
  });
});
