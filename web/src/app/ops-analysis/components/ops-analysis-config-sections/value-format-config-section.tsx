import React from 'react';
import { Form, Input, InputNumber, Select } from 'antd';
import type { NamePath } from 'antd/es/form/interface';
import { getUnitCategories } from '@/app/ops-analysis/components/ops-analysis-config-sections/runtime';

interface ValueFormatNames {
  conversionFactor: NamePath;
  decimalPlaces: NamePath;
  unitId: NamePath;
  unit: NamePath;
}

interface ValueFormatConfigSectionProps {
  t: (key: string, defaultMessage?: string) => string;
  readonly?: boolean;
  width?: number;
  namePrefix?: NamePath;
  /** 扁平字段名。叠加右轴用 overlayUnit 这一组，不改成嵌套对象。 */
  names?: ValueFormatNames;
}

const prefixed = (namePrefix: NamePath | undefined, name: string): NamePath => (
  namePrefix == null
    ? name
    : [...(Array.isArray(namePrefix) ? namePrefix : [namePrefix]), name]
);

const hasSavedSuffix = (value: unknown) => (
  typeof value === 'string' && value.trim() !== ''
);

export const ValueFormatConfigSection: React.FC<
  ValueFormatConfigSectionProps
> = ({ t, readonly = false, namePrefix, names }) => {
  const form = Form.useFormInstance();
  const field = (key: keyof ValueFormatNames) => names?.[key] ?? prefixed(namePrefix, key);
  const unitIdName = field('unitId');
  const unitName = field('unit');
  const watchedUnitId = Form.useWatch(unitIdName, form);
  const watchedUnit = Form.useWatch(unitName, form);
  const unitId = watchedUnitId === undefined ? form.getFieldValue(unitIdName) : watchedUnitId;
  const unitText = watchedUnit === undefined ? form.getFieldValue(unitName) : watchedUnit;
  const showCustomSuffix = unitId === '' || ((unitId == null) && hasSavedSuffix(unitText));
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-4 [&_.ant-form-item]:!mb-0">
      <Form.Item
        label={t('topology.nodeConfig.conversionFactor')}
        name={field('conversionFactor')}
        className="min-w-0"
      >
        <InputNumber
          min={0}
          max={100000}
          step={0.01}
          placeholder={t('common.inputMsg')}
          disabled={readonly}
          className="w-full"
        />
      </Form.Item>

      <Form.Item
        label={t('topology.nodeConfig.decimalPlaces')}
        name={field('decimalPlaces')}
        className="min-w-0"
      >
        <InputNumber
          min={0}
          max={10}
          step={1}
          placeholder={t('common.inputMsg')}
          disabled={readonly}
          className="w-full"
        />
      </Form.Item>

      <Form.Item
        label={t('topology.nodeConfig.unit')}
        name={field('unitId')}
        className="min-w-0"
      >
        <Select
          allowClear
          placeholder={t('common.selectMsg')}
          disabled={readonly}
          className="w-full"
          options={[
            { value: '', label: t('topology.nodeConfig.customSuffix') },
            ...getUnitCategories(t).map((cat) => ({
              label: cat.label,
              options: cat.units.map((u) => ({ value: u.id, label: u.label })),
            })),
          ]}
        />
      </Form.Item>

      {showCustomSuffix ? (
        <Form.Item
          label={t('topology.nodeConfig.customSuffix')}
          name={field('unit')}
          className="min-w-0"
        >
          <Input
            placeholder={t('common.inputMsg')}
            disabled={readonly}
            className="w-full"
          />
        </Form.Item>
      ) : null}
    </div>
  );
};
