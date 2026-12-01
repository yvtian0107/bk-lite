import React, { useEffect, useState } from 'react';
import { Checkbox, Form, Input } from 'antd';
import { SwapOutlined } from '@ant-design/icons';
import type { NamePath } from 'antd/es/form/interface';
import DataSourceParamsConfig from '@/app/ops-analysis/components/paramsConfig';
import { ValueFormatConfigSection } from '@/app/ops-analysis/components/ops-analysis-config-sections';
import { FilterBindingPanel } from '@/app/ops-analysis/components/unifiedFilter';
import type {
  FilterBindings,
  FilterValue,
  UnifiedFilterDefinition,
} from '@/app/ops-analysis/types/dashBoard';
import type { DatasourceItem, ResponseFieldDefinition } from '@/app/ops-analysis/types/dataSource';
import { buildRoleFieldOptions } from '@/app/ops-analysis/components/widgetConfig/utils/chartFieldOptions';
import { buildLineBarValueFieldOptions } from '@/app/ops-analysis/utils/lineBarFieldMapping';
import { computePreviewDefinitions } from '@/app/ops-analysis/components/widgetConfig/utils/widgetConfigFormState';
import { ChartRoleLabel } from './chartRoleLabel';
import { ChartDisplayFields } from './chartDisplayFields';
import {
  ChartRoleFieldsSection,
  buildChartRoleFields,
} from './chartRoleFieldsSection';

const sourceId = (value: unknown): number | undefined => {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : undefined;
  }
  return undefined;
};

const sourceKeys = (source: {
  valueFields?: string[];
  valueField?: string;
  seriesField?: string;
} | undefined): string[] => {
  const listed = (source?.valueFields || []).map((field) => field.trim()).filter(Boolean);
  if (listed.length >= 2) return listed;
  if (source?.seriesField?.trim()) return [];
  return ['value'];
};

export const ComposedLineBarFields: React.FC<{
  t: (key: string) => string;
  dataSources: DatasourceItem[];
  filterDefinitions: UnifiedFilterDefinition[];
  globalFilterValues?: Record<string, FilterValue>;
  ensureDataSource: (id: number) => Promise<DatasourceItem | undefined>;
  onPickDataSource: (slot: 0 | 1) => void;
}> = ({
  t,
  dataSources,
  filterDefinitions,
  globalFilterValues,
  ensureDataSource,
  onPickDataSource,
}) => {
  const form = Form.useFormInstance();
  const sources = Form.useWatch('sources', form) as Array<{
    chartType?: string;
    dataSource?: string | number;
    valueFields?: string[];
    valueField?: string;
    seriesField?: string;
    filterBindings?: FilterBindings;
    params?: Record<string, unknown>;
  }> | undefined;
  const hidden = (Form.useWatch(['seriesVisibility', 'hidden'], form) || []) as Array<{
    slot: 0 | 1;
    seriesKey: string;
  }>;
  const [schemas, setSchemas] = useState<Record<number, ResponseFieldDefinition[]>>({});

  const sourceKey = (sources || [])
    .map((source) => sourceId(source?.dataSource) ?? '')
    .join(',');
  const dataSourcesRef = React.useRef(dataSources);
  const ensureRef = React.useRef(ensureDataSource);
  dataSourcesRef.current = dataSources;
  ensureRef.current = ensureDataSource;

  useEffect(() => {
    let cancelled = false;
    sourceKey.split(',').forEach((raw) => {
      if (!raw) return;
      const id = Number(raw);
      const known = dataSourcesRef.current.find((item) => item.id === id);
      if (known?.field_schema?.length) {
        setSchemas((current) => (
          current[id] === known.field_schema ? current : { ...current, [id]: known.field_schema }
        ));
        return;
      }
      void ensureRef.current(id).then((loaded) => {
        if (cancelled || !loaded?.field_schema) return;
        setSchemas((current) => ({ ...current, [id]: loaded.field_schema }));
      });
    });
    return () => {
      cancelled = true;
    };
  }, [sourceKey]);

  const options = ([0, 1] as const).flatMap((slot) => (
    sourceKeys(sources?.[slot]).map((seriesKey) => ({
      slot,
      seriesKey,
      label: seriesKey === 'value' ? t('topology.treeValueTitle') : seriesKey,
    }))
  ));
  const checked = options
    .filter((option) => !hidden.some((item) => item.slot === option.slot && item.seriesKey === option.seriesKey))
    .map((option) => `${option.slot}:${option.seriesKey}`);

  return (
    <div className="space-y-6">
      <Form.Item
        label={(
          <ChartRoleLabel
            text={t('dashboard.seriesToShow')}
            tip={t('dashboard.seriesToShowTip')}
          />
        )}
      >
        <Checkbox.Group
          className="flex flex-col gap-2"
          value={checked}
          options={options.map((option) => ({
            label: option.label,
            value: `${option.slot}:${option.seriesKey}`,
          }))}
          onChange={(value) => {
            const selected = new Set(value.map(String));
            form.setFieldValue(
              ['seriesVisibility', 'hidden'],
              options
                .filter((option) => !selected.has(`${option.slot}:${option.seriesKey}`))
                .map((option) => ({ slot: option.slot, seriesKey: option.seriesKey })),
            );
          }}
        />
      </Form.Item>
      {([0, 1] as const).map((slot) => {
        const source = sources?.[slot];
        const chartType = source?.chartType === 'bar' ? 'bar' : 'line';
        const prefix: NamePath = ['sources', slot];
        const id = sourceId(source?.dataSource);
        const dataSource = id == null
          ? undefined
          : dataSources.find((item) => item.id === id);
        const schema = id == null ? [] : (schemas[id] || dataSource?.field_schema || []);
        const fieldOptions = buildRoleFieldOptions(schema);
        const valueOptions = buildLineBarValueFieldOptions(schema, fieldOptions);
        const definitions = computePreviewDefinitions(filterDefinitions, dataSource);
        const bindings = source?.filterBindings || {};
        const sourceLabel = dataSource
          ? `${dataSource.name}${dataSource.rest_api ? `（${dataSource.rest_api}）` : ''}`
          : '';
        return (
          <section key={slot} className="space-y-4">
            <h3 className="text-sm font-medium text-(--color-text-2)">
              {t(slot === 0 ? 'dashboard.originalChart' : 'dashboard.mergedInChart')}
            </h3>
            <Form.Item name={[...prefix, 'chartType']} hidden>
              <Input />
            </Form.Item>
            <Form.Item
              label={t('dashboard.dataSource')}
              name={[...prefix, 'dataSource']}
              rules={[{ required: true, message: t('common.selectTip') }]}
              getValueProps={() => ({ value: sourceLabel })}
            >
              <Input
                readOnly
                placeholder={t('common.selectTip')}
                suffix={(
                  <SwapOutlined
                    className="cursor-pointer text-(--color-primary)"
                    onClick={(event) => {
                      event.preventDefault();
                      event.stopPropagation();
                      onPickDataSource(slot);
                    }}
                  />
                )}
                onClick={() => onPickDataSource(slot)}
                className="cursor-pointer"
              />
            </Form.Item>
            {dataSource?.params?.length ? (
              <DataSourceParamsConfig
                selectedDataSource={dataSource}
                includeFilterTypes={['params', 'fixed']}
                fieldPrefix={[...prefix, 'params']}
                globalFilters={filterDefinitions}
                filterBindings={bindings}
                globalFilterValues={globalFilterValues}
              />
            ) : null}
            {definitions.length > 0 && dataSource?.params ? (
              <FilterBindingPanel
                definitions={definitions}
                dataSourceParams={dataSource.params}
                filterBindings={bindings}
                onChange={(next) => form.setFieldValue([...prefix, 'filterBindings'], next)}
              />
            ) : null}
            <ChartRoleFieldsSection
              t={t}
              selectedDataSource={dataSource}
              options={fieldOptions}
              valueOptions={valueOptions}
              roles={buildChartRoleFields(chartType, t, false)}
              namePrefix={prefix}
              onRefreshFields={() => {
                if (id == null) return;
                void ensureDataSource(id).then((loaded) => {
                  if (!loaded?.field_schema) return;
                  setSchemas((current) => ({ ...current, [id]: loaded.field_schema }));
                });
              }}
            />
            <ValueFormatConfigSection t={t} namePrefix={prefix} />
            <ChartDisplayFields t={t} chartType={chartType} namePrefix={prefix} />
          </section>
        );
      })}
    </div>
  );
};
