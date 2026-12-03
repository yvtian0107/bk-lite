import React, { useEffect, useState } from 'react';
import { DownOutlined, UpOutlined } from '@ant-design/icons';
import { Button, Form, InputNumber, Select, Switch } from 'antd';
import type { DatasourceItem } from '@/app/ops-analysis/types/dataSource';
import { ValueFormatConfigSection } from '@/app/ops-analysis/components/ops-analysis-config-sections';
import { CHART_DISPLAY_I18N } from '@/app/ops-analysis/utils/chartDisplay';
import {
  normalizeLineBarFieldList,
  trimLineBarField,
} from '@/app/ops-analysis/utils/lineBarFieldMapping';
import { ConfigSectionTitle } from '../configTitles';
import { ChartRoleLabel } from './chartRoleLabel';

export const numericSettingsLabelKey = (
  chartType: string | undefined,
  rightAxis: boolean,
) => (
  (chartType === 'line' || chartType === 'bar') && rightAxis
    ? 'dashboard.leftAxisNumericSettings'
    : 'dashboard.numericSettings'
);

const overlayValueNames = {
  conversionFactor: 'overlayConversionFactor',
  decimalPlaces: 'overlayDecimalPlaces',
  unitId: 'overlayUnitId',
  unit: 'overlayUnit',
} as const;

interface LineBarOverlayFieldsProps {
  t: (key: string) => string;
  chartType: 'line' | 'bar';
  selectedDataSource?: DatasourceItem;
  options: Array<{ label: React.ReactNode; value: string }>;
  loadingFields?: boolean;
}

const clearOverlaySettings = {
  overlayFields: [] as string[],
  overlayRightAxis: false,
  overlayUnit: undefined,
  overlayUnitId: undefined,
  overlayConversionFactor: undefined,
  overlayDecimalPlaces: undefined,
};

export const LineBarOverlayFields: React.FC<LineBarOverlayFieldsProps> = ({
  t,
  chartType,
  selectedDataSource,
  options,
  loadingFields = false,
}) => {
  const form = Form.useFormInstance();
  const [settingsOpen, setSettingsOpen] = useState(true);
  const dimensionValue = Form.useWatch('dimensionField', form);
  const watchedValues = Form.useWatch('valueFields', form);
  const watchedSingle = Form.useWatch('valueField', form);
  const watchedSeries = Form.useWatch('seriesField', form);
  const watchedOverlay = Form.useWatch('overlayFields', form);
  const rightAxis = Form.useWatch('overlayRightAxis', form) === true;
  const dimension = trimLineBarField(
    typeof dimensionValue === 'string' ? dimensionValue : undefined,
  );
  const listedValues = normalizeLineBarFieldList(
    Array.isArray(watchedValues) ? watchedValues : [],
  );
  const singleValue = trimLineBarField(
    typeof watchedSingle === 'string' ? watchedSingle : undefined,
  );
  const selectedValues = listedValues.length > 0
    ? listedValues
    : (!Array.isArray(watchedValues) && singleValue ? [singleValue] : []);
  const seriesField = trimLineBarField(
    typeof watchedSeries === 'string' ? watchedSeries : undefined,
  );
  const overlayFields = normalizeLineBarFieldList(
    Array.isArray(watchedOverlay) ? watchedOverlay : [],
  );
  const selectedKey = overlayFields.join('\0');
  const occupiedKey = `${dimension}\0${selectedValues.join('\0')}`;
  const seriesLocked = Boolean(seriesField);
  const disabled = !selectedDataSource || loadingFields || seriesLocked;
  const placeholder = options.length === 0
    ? t('topology.nodeConfig.clickRefreshToGetFields')
    : t('common.select');
  const available = options.filter((option) => (
    option.value !== dimension && !selectedValues.includes(String(option.value))
  ));
  const title = chartType === 'line'
    ? t('dashboard.overlayBarTitle')
    : t('dashboard.overlayLineTitle');
  const showBarSide = chartType === 'line' && overlayFields.length > 0 && !seriesLocked;

  useEffect(() => {
    if (!seriesLocked) return;
    const current = normalizeLineBarFieldList(
      Array.isArray(form.getFieldValue('overlayFields'))
        ? form.getFieldValue('overlayFields')
        : [],
    );
    const settings = form.getFieldValue('overlayRightAxis') === true
      || Boolean(trimLineBarField(form.getFieldValue('overlayUnit')))
      || Boolean(trimLineBarField(form.getFieldValue('overlayUnitId')))
      || form.getFieldValue('overlayConversionFactor') != null
      || form.getFieldValue('overlayDecimalPlaces') != null;
    if (current.length === 0 && !settings) return;
    form.setFieldsValue(clearOverlaySettings);
  }, [form, seriesLocked]);

  useEffect(() => {
    if (seriesLocked) return;
    const current = normalizeLineBarFieldList(
      Array.isArray(form.getFieldValue('overlayFields'))
        ? form.getFieldValue('overlayFields')
        : [],
    );
    const allowed = new Set(options.map((option) => String(option.value)));
    const occupied = new Set([dimension, ...selectedValues].filter(Boolean));
    const next = current.filter((field) => (
      !occupied.has(field) && (options.length === 0 || allowed.has(field))
    ));
    if (next.length !== current.length) {
      form.setFieldValue('overlayFields', next);
    }
  }, [dimension, form, occupiedKey, options, selectedKey, seriesLocked]);

  const showSettings = overlayFields.length > 0 && !seriesLocked;

  return (
    <section className="mb-6 mt-4 rounded-xl border border-(--color-border-1) p-3">
      <div className="mb-3 text-sm font-medium text-(--color-text-1)">{title}</div>
      <Form.Item
        label={(
          <ChartRoleLabel
            text={t('dashboard.overlayFields')}
            tip={seriesLocked
              ? t('dashboard.overlaySeriesLockedTip')
              : t('dashboard.overlayFieldsTip')}
          />
        )}
        name="overlayFields"
      >
        <Select
          mode="multiple"
          allowClear
          disabled={disabled}
          optionFilterProp="value"
          options={available}
          placeholder={placeholder}
          showSearch
        />
      </Form.Item>
      {showSettings ? (
        <div className="mb-2 flex justify-end">
          <Button
            type="text"
            icon={settingsOpen ? <UpOutlined /> : <DownOutlined />}
            onClick={() => setSettingsOpen((open) => !open)}
          >
            {settingsOpen
              ? t('dashboard.overlaySettingsCollapse')
              : t('dashboard.overlaySettingsExpand')}
          </Button>
        </div>
      ) : null}
      {showSettings && settingsOpen ? (
        <>
          <Form.Item
            label={(
              <ChartRoleLabel
                text={t('dashboard.overlayRightAxis')}
                tip={t('dashboard.overlayRightAxisTip')}
              />
            )}
            name="overlayRightAxis"
            valuePropName="checked"
          >
            <Switch />
          </Form.Item>
          {rightAxis ? (
            <div className="mb-4">
              <ConfigSectionTitle>
                {t('dashboard.rightAxisNumericSettings')}
              </ConfigSectionTitle>
              <ValueFormatConfigSection t={t} names={overlayValueNames} />
            </div>
          ) : null}
          {showBarSide ? (
            <div className="mt-4 border-t border-(--color-border-1) pt-4">
              <Form.Item
                label={(
                  <ChartRoleLabel
                    text={t(CHART_DISPLAY_I18N.count)}
                    tip={t(CHART_DISPLAY_I18N.timeIgnored)}
                  />
                )}
                name="displayLimit"
              >
                <InputNumber
                  min={1}
                  precision={0}
                  className="w-full"
                  placeholder={t(CHART_DISPLAY_I18N.countPlaceholder)}
                />
              </Form.Item>
              <Form.Item
                label={t(CHART_DISPLAY_I18N.sort)}
                name="sortByValue"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Form.Item
                label={t(CHART_DISPLAY_I18N.stackBars)}
                name="stackBars"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
};
