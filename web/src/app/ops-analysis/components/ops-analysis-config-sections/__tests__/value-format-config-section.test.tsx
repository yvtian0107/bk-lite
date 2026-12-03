import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { Form } from 'antd';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import React, { useEffect } from 'react';
import { ValueFormatConfigSection } from '../value-format-config-section';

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

const Harness = ({
  initialValues,
  onReady,
}: {
  initialValues?: Record<string, unknown>;
  onReady?: (form: ReturnType<typeof Form.useForm>[0]) => void;
}) => {
  const [form] = Form.useForm();
  useEffect(() => {
    onReady?.(form);
  }, [form, onReady]);
  return (
    <Form form={form} layout="vertical" initialValues={initialValues}>
      <ValueFormatConfigSection t={(key) => key} />
    </Form>
  );
};

describe('ValueFormatConfigSection', () => {
  it('hides the custom suffix until the unit is set to custom', async () => {
    let formApi: ReturnType<typeof Form.useForm>[0] | undefined;
    render(<Harness onReady={(form) => { formApi = form; }} />);
    expect(screen.getByText('topology.nodeConfig.conversionFactor')).toBeTruthy();
    expect(screen.getByText('topology.nodeConfig.decimalPlaces')).toBeTruthy();
    expect(screen.getByText('topology.nodeConfig.unit')).toBeTruthy();
    expect(screen.queryByText('topology.nodeConfig.customSuffix')).toBeNull();

    await act(async () => {
      formApi?.setFieldValue('unitId', '');
    });
    await waitFor(() => {
      expect(screen.getAllByText('topology.nodeConfig.customSuffix').length).toBeGreaterThan(0);
    });

    await act(async () => {
      formApi?.setFieldValue('unitId', 'ms');
    });
    await waitFor(() => {
      expect(screen.queryByText('topology.nodeConfig.customSuffix')).toBeNull();
    });
  });

  it('keeps a saved custom suffix visible when no unit id is chosen', () => {
    render(<Harness initialValues={{ unit: '次' }} />);
    expect(screen.getByText('topology.nodeConfig.customSuffix')).toBeTruthy();
  });
});
