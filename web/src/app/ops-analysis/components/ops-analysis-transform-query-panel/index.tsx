"use client";

import React from "react";
import { Form, Switch, Tooltip } from "antd";
import { QuestionCircleOutlined } from "@ant-design/icons";
import CodeEditor from "@/components/code-editor";
import { useTranslation } from "@/utils/i18n";
import ConfigBlock from "@/app/ops-analysis/components/ops-analysis-config-block";
import { transformQueryValidationMessageKey } from "@/app/ops-analysis/(pages)/settings/dataSource/operateModalUtils";

interface TransformQueryPanelProps {
  enabled: boolean;
  readOnly?: boolean;
  onEnabledChange?: (enabled: boolean) => void;
  onQueryChange?: () => void;
}

function QueryHelp({ label }: { label: string }) {
  const { t } = useTranslation();
  return (
    <Tooltip
      placement="top"
      overlayStyle={{ maxWidth: 420 }}
      overlayInnerStyle={{ maxWidth: 420 }}
      title={
        <div>
          <div className="mb-1 font-medium">{t("dataSource.transform.helpTitle")}</div>
          <ul className="mb-0 list-disc pl-4 text-[12px] leading-5">
            <li>{t("dataSource.transform.helpOneQuery")}</li>
            <li>{t("dataSource.transform.helpTable")}</li>
            <li>{t("dataSource.transform.helpCapabilities")}</li>
            <li>{t("dataSource.transform.helpWont")}</li>
            <li>{t("dataSource.transform.helpLimits")}</li>
            <li>{t("dataSource.transform.helpParams")}</li>
          </ul>
        </div>
      }
    >
      <QuestionCircleOutlined
        aria-label={label}
        className="cursor-help text-[14px] text-[var(--color-text-3)]"
      />
    </Tooltip>
  );
}

const TransformQueryPanel: React.FC<TransformQueryPanelProps> = ({
  enabled,
  readOnly = false,
  onEnabledChange,
  onQueryChange,
}) => {
  const { t } = useTranslation();
  const form = Form.useFormInstance();

  return (
    <ConfigBlock
      className="mb-3"
      title={
        <>
          <span>{t("dataSource.transform.title")}</span>
          <QueryHelp label={t("dataSource.transform.helpTitle")} />
          <Form.Item
            name={["transform_config", "enabled"]}
            valuePropName="checked"
            getValueFromEvent={(checked: boolean) => {
              onEnabledChange?.(checked);
              return checked;
            }}
            style={{ marginBottom: 0, marginLeft: 6 }}
          >
            <Switch
              disabled={readOnly}
              checkedChildren={t("dataSource.transform.enabled")}
              unCheckedChildren={t("dataSource.transform.disabled")}
            />
          </Form.Item>
        </>
      }
    >
      {enabled ? (
        <Form.Item
          name={["transform_config", "query"]}
          preserve
          label={
            <span className="inline-flex items-center gap-1">
              <span>{t("dataSource.transform.queryLabel")}</span>
              <QueryHelp label={t("dataSource.transform.queryLabel")} />
            </span>
          }
          getValueFromEvent={(value: string) => {
            onQueryChange?.();
            return value;
          }}
          rules={[
            {
              validator: async (_, value) => {
                const messageKey = transformQueryValidationMessageKey({
                  enabled,
                  query: value,
                  script: form.getFieldValue(["transform_config", "script"]),
                });
                if (!messageKey) return;
                throw new Error(t(messageKey));
              },
            },
          ]}
          style={{ marginBottom: 0 }}
        >
          <CodeEditor
            mode="sql"
            theme="monokai"
            width="100%"
            height="220px"
            readOnly={readOnly}
            headerOptions={{ copy: true, fullscreen: true }}
            setOptions={{ showPrintMargin: false, useWorker: false }}
          />
        </Form.Item>
      ) : null}
    </ConfigBlock>
  );
};

export default TransformQueryPanel;
