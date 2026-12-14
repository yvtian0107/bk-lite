import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ParamItem } from '@/app/ops-analysis/types/dataSource';
import ParamTable from '../paramTable';

const { getSourceDataByApiId } = vi.hoisted(() => ({
  getSourceDataByApiId: vi.fn(),
}));

const translate = (key: string) => ({
  'dataSource.name': '名称',
  'dataSource.aliasName': '别名',
  'dataSource.paramType': '参数类型',
  'dataSource.filterType': '筛选类型',
  'dataSource.defaultValue': '默认值',
  'dataSource.required': '必填',
  'dataSource.paramConfig': '参数配置',
  'dataSource.paramConfigAction': '配置',
  'dataSource.paramConfigTip': '配置这个参数的输入方式',
  'dataSource.paramConfigEmpty': '—',
  'dataSource.filterTypes.filter': '筛选',
  'dataSource.filterTypes.fixed': '固定',
  'dataSource.filterTypes.params': '参数',
  'dataSource.paramTypes.string': '字符串',
  'dataSource.paramTypes.number': '数字',
  'dataSource.paramTypes.boolean': '布尔',
  'dataSource.paramTypes.date': '日期',
  'dataSource.paramTypes.timeRange': '时间范围',
  'dataSource.paramTypes.dateRange': '日期范围',
  'dataSource.paramTypes.conditionFilter': '条件筛选',
  'dataSource.addParam': '添加参数',
  'dataSource.operation': '操作',
  'common.selectTip': '请选择',
  'paramInput.dynamic.upstreamRequired': '先填写上游参数',
}[key] || key);

vi.mock('@/utils/i18n', () => ({
  useTranslation: () => ({ t: translate }),
}));

vi.mock('@/app/ops-analysis/api/dataSource', () => ({
  useDataSourceApi: () => ({
    getDataSourceList: vi.fn(),
    getSourceDataByApiId,
  }),
}));

beforeEach(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation(() => ({
      matches: false,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  getSourceDataByApiId.mockReset();
  getSourceDataByApiId.mockResolvedValue({ data: { items: [] } });
});

const baseParam = (patch: Partial<ParamItem>): ParamItem => ({
  id: 'param-1',
  name: 'room',
  alias_name: '机房',
  type: 'string',
  filterType: 'filter',
  value: '',
  required: false,
  ...patch,
});

describe('ParamTable default value', () => {
  it('puts required and parameter setup before the default value', () => {
    render(
      <ParamTable
        params={[baseParam({})]}
        sourceType="rest_api"
        onChange={vi.fn()}
      />,
    );

    const titles = screen.getAllByRole('columnheader').map((cell) => cell.textContent);
    expect(titles).toEqual([
      '名称',
      '别名',
      '参数类型',
      '筛选类型',
      '必填',
      '参数配置',
      '默认值',
      '操作',
    ]);
  });

  it('keeps a text box when the parameter has no input setup', () => {
    render(
      <ParamTable
        params={[baseParam({})]}
        sourceType="rest_api"
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByPlaceholderText('默认值')).toBeTruthy();
    expect(screen.queryByText('机房', { selector: '.ant-select-selection-placeholder' })).toBeNull();
  });

  it('picks a configured select default from its options', async () => {
    const onParamsChange = vi.fn();
    render(
      <ParamTable
        params={[baseParam({
          inputConfig: {
            control: 'select',
            optionsSource: {
              type: 'static',
              staticItems: [
                { label: '一号机房', value: 'room-1' },
                { label: '二号机房', value: 'room-2' },
              ],
            },
          },
        })]}
        sourceType="rest_api"
        onChange={onParamsChange}
      />,
    );

    const placeholder = await screen.findByText('机房', {
      selector: '.ant-select-selection-placeholder',
    });
    const selector = placeholder.closest('.ant-select-selector');
    if (!selector) throw new Error('default select missing');
    fireEvent.mouseDown(selector);
    fireEvent.click(await screen.findByText('二号机房'));

    await waitFor(() => {
      expect(onParamsChange).toHaveBeenCalled();
    });
    const next = onParamsChange.mock.calls.at(-1)?.[0] as ParamItem[];
    expect(next[0]?.value).toBe('room-2');
  });

  it('keeps a text box when the parameter setup is a text input', () => {
    render(
      <ParamTable
        params={[baseParam({ inputConfig: { control: 'input' } })]}
        sourceType="rest_api"
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByPlaceholderText('默认值')).toBeTruthy();
    expect(screen.queryByText('机房', { selector: '.ant-select-selection-placeholder' })).toBeNull();
  });

  it('stores several defaults when the select allows multiple', async () => {
    const onChange = vi.fn();
    render(
      <ParamTable
        params={[baseParam({
          inputConfig: {
            control: 'select',
            multiple: true,
            optionsSource: {
              type: 'static',
              staticItems: [
                { label: '一号机房', value: 'room-1' },
                { label: '二号机房', value: 'room-2' },
              ],
            },
          },
        })]}
        sourceType="rest_api"
        onChange={onChange}
      />,
    );

    const placeholder = await screen.findByText('机房', {
      selector: '.ant-select-selection-placeholder',
    });
    const selector = placeholder.closest('.ant-select-selector');
    if (!selector) throw new Error('default select missing');
    fireEvent.mouseDown(selector);
    fireEvent.click(await screen.findByText('一号机房'));

    await waitFor(() => {
      expect(onChange).toHaveBeenCalled();
    });
    const next = onChange.mock.calls.at(-1)?.[0] as ParamItem[];
    expect(next[0]?.value).toEqual(['room-1']);
  });

  it('blocks a dynamic default until the referenced parameter has a default', () => {
    render(
      <ParamTable
        params={[
          baseParam({
            id: 'site',
            name: 'site_id',
            alias_name: '站点',
            value: '',
          }),
          baseParam({
            id: 'room',
            name: 'room_id',
            alias_name: '机房',
            inputConfig: {
              control: 'select',
              optionsSource: {
                type: 'dynamic',
                sourceId: 7,
                valueField: 'id',
                labelField: 'name',
                queryParams: { site_id: { ref: 'site_id' } },
              },
            },
          }),
        ]}
        sourceType="rest_api"
        onChange={vi.fn()}
      />,
    );

    const blocked = screen.getAllByRole('combobox').find((node) => (
      node.getAttribute('aria-disabled') === 'true' || node.closest('.ant-select-disabled')
    ));
    expect(blocked).toBeTruthy();
    expect(screen.getByText('先填写上游参数')).toBeTruthy();
    expect(getSourceDataByApiId).not.toHaveBeenCalled();
  });

  it('queries a dynamic default with the upstream parameter default', async () => {
    render(
      <ParamTable
        params={[
          baseParam({
            id: 'site',
            name: 'site_id',
            alias_name: '站点',
            value: 'east',
          }),
          baseParam({
            id: 'room',
            name: 'room_id',
            alias_name: '机房',
            inputConfig: {
              control: 'select',
              optionsSource: {
                type: 'dynamic',
                sourceId: 7,
                valueField: 'id',
                labelField: 'name',
                queryParams: { site_id: { ref: 'site_id' } },
              },
            },
          }),
        ]}
        sourceType="rest_api"
        onChange={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(getSourceDataByApiId).toHaveBeenCalledWith(
        7,
        expect.objectContaining({ site_id: 'east' }),
        expect.anything(),
      );
    });
  });
});
