'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Button, Input, Modal } from 'antd';
import { useTranslation } from '@/utils/i18n';
import type { CommittedMerge } from '@/app/ops-analysis/composedLineBar/merge';

export const MERGE_PICKER_SEARCH_AFTER = 5;

export interface MergePickerCandidate {
  id: string;
  title: string;
  chartType: 'line' | 'bar';
  unit?: string;
}

export type MergePickerAssessment =
  | { kind: 'ready'; committed: CommittedMerge }
  | { kind: 'confirm'; messages: string[]; committed: CommittedMerge }
  | { kind: 'refuse'; message: string };

/** 滚动到画布上的卡片外壳，不改变选中，也不合并。 */
export const scrollDashboardWidgetIntoView = (node: HTMLElement | null) => {
  if (!node) return;
  const shell = node.closest<HTMLElement>('[data-node-kind="widget"]') ?? node;
  shell.scrollIntoView({ block: 'center', inline: 'nearest' });
};

const chartTypeLabel = (
  chartType: MergePickerCandidate['chartType'],
  t: (id: string) => string,
) => t(chartType === 'bar' ? 'dashboard.mergeChartBar' : 'dashboard.mergeChartLine');

export const MergeChartPicker: React.FC<{
  open: boolean;
  initiatorTitle: string;
  candidates: MergePickerCandidate[];
  onAssess: (partnerId: string) => Promise<MergePickerAssessment>;
  onCommit: (committed: CommittedMerge) => void;
  onLocate: (partnerId: string) => void;
  onClose: () => void;
}> = ({
  open,
  initiatorTitle,
  candidates,
  onAssess,
  onCommit,
  onLocate,
  onClose,
}) => {
  const { t } = useTranslation();
  const [query, setQuery] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [assessment, setAssessment] = useState<MergePickerAssessment | null>(null);
  const requestRef = useRef(0);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  useEffect(() => {
    if (open) return;
    requestRef.current += 1;
    setQuery('');
    setSelectedId(null);
    setChecking(false);
    setAssessment(null);
  }, [open]);
  const showSearch = candidates.length > MERGE_PICKER_SEARCH_AFTER;
  const needle = query.trim().toLowerCase();
  const visible = showSearch && needle
    ? candidates.filter((item) => item.title.toLowerCase().includes(needle))
    : candidates;
  const canMerge = !checking && (assessment?.kind === 'ready' || assessment?.kind === 'confirm');

  const selectCandidate = (id: string) => {
    const request = requestRef.current + 1;
    requestRef.current = request;
    setSelectedId(id);
    setAssessment(null);
    setChecking(true);
    void onAssess(id).then((result) => {
      if (!mountedRef.current || requestRef.current !== request) return;
      setAssessment(result);
      setChecking(false);
    }).catch(() => {
      if (!mountedRef.current || requestRef.current !== request) return;
      setAssessment({ kind: 'refuse', message: t('dashboard.mergeQueryFailed') });
      setChecking(false);
    });
  };

  const commit = () => {
    if (checking || !assessment || assessment.kind === 'refuse') return;
    onCommit(assessment.committed);
  };

  return (
    <Modal
      open={open}
      centered
      width={520}
      destroyOnHidden
      title={t('dashboard.mergeSelectTitle', undefined, { name: initiatorTitle })}
      okText={t('dashboard.mergeConfirm')}
      cancelText={t('common.cancel')}
      okButtonProps={{ disabled: !canMerge }}
      onOk={commit}
      onCancel={onClose}
    >
      {candidates.length === 0 ? (
        <p className="m-0 text-(--color-text-1)">{t('dashboard.mergeNoEligible')}</p>
      ) : (
        <div>
          {showSearch && (
            <div className="mb-3">
              <label
                htmlFor="merge-chart-search"
                className="mb-1 block text-(--color-text-1)"
              >
                {t('dashboard.mergeSearch')}
              </label>
              <Input
                id="merge-chart-search"
                value={query}
                allowClear
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
          )}
          {visible.length === 0 ? (
            <p className="m-0 text-(--color-text-1)">{t('dashboard.mergeSearchEmpty')}</p>
          ) : (
            <div className="flex max-h-80 flex-col gap-2 overflow-y-auto" role="radiogroup">
              {visible.map((candidate) => {
                const selected = selectedId === candidate.id;
                return (
                  <div
                    key={candidate.id}
                    role="radio"
                    aria-checked={selected}
                    tabIndex={0}
                    onClick={() => selectCandidate(candidate.id)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        selectCandidate(candidate.id);
                      }
                    }}
                    className={
                      selected
                        ? 'flex items-center gap-3 rounded-md border-2 border-(--color-primary) px-3 py-2'
                        : 'flex items-center gap-3 rounded-md border border-(--color-border) px-3 py-2'
                    }
                  >
                    <span className="min-w-0 flex-1 truncate text-(--color-text-1)">
                      {candidate.title}
                    </span>
                    <span className="shrink-0 text-(--color-text-2)">
                      {chartTypeLabel(candidate.chartType, t)}
                    </span>
                    {candidate.unit ? (
                      <span className="shrink-0 text-(--color-text-2)">
                        {t('dashboard.mergeCandidateUnit', undefined, { unit: candidate.unit })}
                      </span>
                    ) : null}
                    <Button
                      onClick={(event) => {
                        event.stopPropagation();
                        onLocate(candidate.id);
                      }}
                    >
                      {t('dashboard.mergeLocate')}
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
          {checking && (
            <p className="mb-0 mt-3 text-(--color-text-1)" role="status">
              {t('dashboard.mergeChecking')}
            </p>
          )}
          {assessment?.kind === 'refuse' && (
            <p className="mb-0 mt-3 text-(--color-error)" role="alert">
              {assessment.message}
            </p>
          )}
          {assessment?.kind === 'confirm' && (
            <div className="mt-3 flex flex-col gap-2" role="status">
              {assessment.messages.map((message) => (
                <p key={message} className="m-0 text-(--color-text-1)">{message}</p>
              ))}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
};

export default MergeChartPicker;
