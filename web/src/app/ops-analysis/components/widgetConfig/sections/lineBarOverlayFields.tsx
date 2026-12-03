import React, { useEffect } from 'react';
import { Form, Input, InputNumber, Select, Switch } from 'antd';
import type { DatasourceItem } from '@/app/ops-analysis/types/dataSource';
import { getUnitCategories } from '@/app/ops-analysis/components/ops-analysis-config-sections/runtime';
import { CHART_DISPLAY_I18N } from '@/app/ops-analysis/utils/chartDisplay';
import {
  normalizeLineBarFieldList,
  trimLineBarField,
} from '@/app/ops-analysis/utils/lineBarFieldMapping';
import { ChartRoleLabel } from './chartRoleLabel';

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
  const dimensionValue = Form.useWatch('dimensionField', form);
  const watchedValues = Form.useWatch('valueFields', form);
  const watchedSingle = Form.useWatch('valueField', form);
  const watchedSeries = Form.useWatch('seriesField', form);
  const watchedOverlay = Form.useWatch('overlayFields', form);
  const rightAxis = Form.useWatch('overlayRightAxis', form) === true;
  const overlayUnitId = Form.useWatch('overlayUnitId', form);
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

  return (
    <section className="mb-6 rounded-xl border border-(--color-border-1) p-3">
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
      {overlayFields.length > 0 && !seriesLocked ? (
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
            <>
              <Form.Item
                label={t('topology.nodeConfig.conversionFactor')}
                name="overlayConversionFactor"
              >
                <InputNumber
                  min={0}
                  max={100000}
                  step={0.01}
                  placeholder={t('common.inputMsg')}
                  className="w-full"
                />
              </Form.Item>
              <Form.Item
                label={t('topology.nodeConfig.decimalPlaces')}
                name="overlayDecimalPlaces"
              >
                <InputNumber
                  min={0}
                  max={10}
                  step={1}
                  placeholder={t('common.inputMsg')}
                  className="w-full"
                />
              </Form.Item>
              <Form.Item
                label={t('topology.nodeConfig.unit')}
                name="overlayUnitId"
              >
                <Select
                  allowClear
                  placeholder={t('common.selectMsg')}
                  className="w-full"
                  options={[
                    { value: '', label: t('topology.nodeConfig.customSuffix') },
                    ...getUnitCategories(t).map((category) => ({
                      label: category.label,
                      options: category.units.map((unit) => ({
                        value: unit.id,
                        label: unit.label,
                      })),
                    })),
                  ]}
                />
              </Form.Item>
              {!overlayUnitId ? (
                <Form.Item
                  label={t('topology.nodeConfig.customSuffix')}
                  name="overlayUnit"
                >
                  <Input placeholder={t('common.inputMsg')} className="w-full" />
                </Form.Item>
              ) : null}
            </>
          ) : null}
          {showBarSide ? (
            <>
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
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
};
