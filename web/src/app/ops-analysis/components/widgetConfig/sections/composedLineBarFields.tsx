import React from 'react';
import { Checkbox, Form } from 'antd';
import type { NamePath } from 'antd/es/form/interface';
import { ChartRoleLabel } from './chartRoleLabel';
import { ChartDisplayFields } from './chartDisplayFields';
import {
  ChartRoleFieldsSection,
  buildChartRoleFields,
} from './chartRoleFieldsSection';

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
}> = ({ t }) => {
  const form = Form.useFormInstance();
  const sources = Form.useWatch('sources', form) as Array<{
    chartType?: string;
    valueFields?: string[];
    valueField?: string;
    seriesField?: string;
  }> | undefined;
  const hidden = (Form.useWatch(['seriesVisibility', 'hidden'], form) || []) as Array<{
    slot: 0 | 1;
    seriesKey: string;
  }>;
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
        const chartType = sources?.[slot]?.chartType === 'bar' ? 'bar' : 'line';
        const prefix: NamePath = ['sources', slot];
        return (
          <section key={slot} className="space-y-4">
            <h3 className="text-sm font-medium text-(--color-text-2)">
              {t(slot === 0 ? 'dashboard.originalChart' : 'dashboard.mergedInChart')}
            </h3>
            <ChartRoleFieldsSection
              t={t}
              options={[]}
              roles={buildChartRoleFields(chartType, t, false)}
              namePrefix={prefix}
            />
            <ChartDisplayFields t={t} chartType={chartType} namePrefix={prefix} />
          </section>
        );
      })}
    </div>
  );
};
