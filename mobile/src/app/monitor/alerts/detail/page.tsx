'use client';

import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Dialog, Popup, Tabs, Toast } from 'antd-mobile';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import MobilePageHeader from '@/components/mobile-page-header';
import MobileSearchBar from '@/components/mobile-search-bar';
import { MobileResult, MobileSkeleton } from '@/components/mobile-feedback';
import { useAuth } from '@/context/auth';
import {
  getMonitorAlert,
  getMonitorAlertSnapshots,
  listMonitorAlertAssignees,
  listMonitorAlertEvents,
  performMonitorAlertAction,
} from '@/features/monitor/alert-adapter';
import {
  MONITOR_ALERT_LIST_CACHE_VIEW,
  availableMonitorAlertActions,
  buildMonitorInstanceDetailHref,
  canSubmitMonitorAlertHandlers,
  displayOrDash,
  formatMonitorAlertDuration,
  formatMonitorAlertHandlers,
  monitorAlertDimensionItems,
  monitorAlertRequestErrorKind,
  monitorAlertRootHref,
  monitorAlertStatusKey,
  monitorAlertThresholdLines,
  type MonitorAlert,
  type MonitorAlertAction,
  type MonitorAlertAssignee,
  type MonitorAlertEvent,
  type MonitorAlertSnapshotSeries,
} from '@/features/monitor/alert-model';
import AlertSnapshotChart from '@/features/monitor/alert-snapshot-chart';
import { getMonitorInstance, listMonitorObjects } from '@/features/monitor/adapter';
import { invalidateMobileViewSnapshots } from '@/navigation/mobile-view-cache';
import { useMobileAvailability } from '@/platform/availability/context';
import { formatAccountDateTime } from '@/platform/preferences/dateTime';
import { useTranslation } from '@/utils/i18n';
import styles from '@/features/monitor/monitor.module.css';

type DetailStatus = 'loading' | 'ready' | 'error' | 'forbidden' | 'missing';

function statusLabel(status: string, t: (key: string, fallback?: string) => string) {
  const key = monitorAlertStatusKey(status);
  if (key === 'new') return t('monitor.alerts.status.new');
  if (key === 'recovered') return t('monitor.alerts.status.recovered');
  if (key === 'closed') return t('monitor.alerts.status.closed');
  return displayOrDash(status);
}

function levelLabel(level: string, t: (key: string, fallback?: string) => string) {
  if (level === 'critical') return t('monitor.alerts.level.critical');
  if (level === 'error') return t('monitor.alerts.level.error');
  if (level === 'warning') return t('monitor.alerts.level.warning');
  if (level === 'info') return t('monitor.alerts.level.info');
  if (level === 'no_data' || level === 'nodata') return t('monitor.alerts.level.noData');
  return displayOrDash(level);
}

function noticeStateLabel(state: string, t: (key: string, fallback?: string) => string) {
  if (state === 'success') return t('monitor.alerts.noticeState.success');
  if (state === 'failed' || state === 'all_failed') return t('monitor.alerts.noticeState.failed');
  if (state === 'partial_failed' || state === 'partial_success') return t('monitor.alerts.noticeState.partial');
  if (state === 'disabled' || state === 'not_notified' || !state) return t('monitor.alerts.noticeState.none');
  return state;
}

function MonitorAlertDetailContent() {
  const { t } = useTranslation();
  const { userInfo, organizationScope } = useAuth();
  const { monitorAccess } = useMobileAvailability();
  const params = useSearchParams();
  const id = Number(params.get('id'));
  const cacheScope = organizationScope;
  const [alert, setAlert] = useState<MonitorAlert | null>(null);
  const [status, setStatus] = useState<DetailStatus>('loading');
  const [activeTab, setActiveTab] = useState('detail');
  const [events, setEvents] = useState<MonitorAlertEvent[]>([]);
  const [eventStatus, setEventStatus] = useState<'idle' | 'loading' | 'ready' | 'error'>('idle');
  const [series, setSeries] = useState<MonitorAlertSnapshotSeries[]>([]);
  const [chartUnit, setChartUnit] = useState('');
  const [assetType, setAssetType] = useState('--');
  const [instanceHref, setInstanceHref] = useState('');
  const [pickerAction, setPickerAction] = useState<'assign' | 'reassign' | null>(null);
  const [assignees, setAssignees] = useState<MonitorAlertAssignee[]>([]);
  const [assigneeKeyword, setAssigneeKeyword] = useState('');
  const [selectedAssignees, setSelectedAssignees] = useState<string[]>([]);
  const [assigneeLoading, setAssigneeLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const preferences = { locale: userInfo?.locale || 'en', timezone: userInfo?.timezone || 'Asia/Shanghai' };
  const backHref = monitorAlertRootHref('alerts');

  const loadDetail = useCallback(async (quiet = false) => {
    if (!Number.isInteger(id) || id <= 0) {
      setAlert(null);
      setStatus('missing');
      return null;
    }
    if (!quiet) setStatus('loading');
    try {
      const detail = await getMonitorAlert(id);
      setAlert(detail);
      setStatus('ready');
      return detail;
    } catch (error) {
      setAlert(null);
      setStatus(monitorAlertRequestErrorKind(error));
      return null;
    }
  }, [id]);

  const loadEvents = useCallback(async (alertId: number) => {
    setEventStatus('loading');
    try {
      const result = await listMonitorAlertEvents(alertId);
      setEvents(result.items);
      setEventStatus('ready');
    } catch {
      setEvents([]);
      setEventStatus('error');
    }
  }, []);

  const loadSnapshots = useCallback(async (alertId: number) => {
    try {
      const result = await getMonitorAlertSnapshots(alertId);
      setSeries(result.series);
      setChartUnit(result.chartUnit);
    } catch {
      setSeries([]);
      setChartUnit('');
    }
  }, []);

  const resolveInstanceLink = useCallback(async (detail: MonitorAlert) => {
    setInstanceHref('');
    const objectId = detail.policy?.monitorObject || 0;
    if (!objectId) {
      setAssetType('--');
      return;
    }
    try {
      const objects = await listMonitorObjects();
      const object = objects.find((item) => item.id === objectId);
      setAssetType(object?.displayName || '--');
      if (!monitorAccess.instanceView || !detail.monitorInstanceId) return;
      const instance = await getMonitorInstance(objectId, detail.monitorInstanceId);
      if (!instance) return;
      setInstanceHref(buildMonitorInstanceDetailHref({
        objectId,
        objectName: object?.displayName || object?.name || '',
        instanceId: instance.id,
        instanceName: instance.name || detail.monitorInstanceName,
        idValues: instance.idValues.length ? instance.idValues : detail.instanceIdValues,
      }));
    } catch {
      setAssetType('--');
    }
  }, [monitorAccess.instanceView]);

  useEffect(() => {
    void loadDetail().then((detail) => {
      if (!detail) return;
      void loadSnapshots(detail.id);
      void resolveInstanceLink(detail);
    });
  }, [loadDetail, loadSnapshots, resolveInstanceLink]);

  useEffect(() => {
    if (activeTab === 'events' && alert && eventStatus === 'idle') {
      void loadEvents(alert.id);
    }
  }, [activeTab, alert, eventStatus, loadEvents]);

  const closePicker = () => {
    setPickerAction(null);
    setSelectedAssignees([]);
    setAssigneeKeyword('');
    setAssignees([]);
  };

  const openPicker = async (action: 'assign' | 'reassign') => {
    if (!alert) return;
    setPickerAction(action);
    setSelectedAssignees([]);
    setAssigneeKeyword('');
    setAssigneeLoading(true);
    try {
      setAssignees(await listMonitorAlertAssignees(alert.organizations));
    } catch {
      setAssignees([]);
      Toast.show({ icon: 'fail', content: t('monitor.alerts.assigneeLoadFailed') });
    } finally {
      setAssigneeLoading(false);
    }
  };

  const refreshAfterAction = async () => {
    invalidateMobileViewSnapshots(cacheScope, [MONITOR_ALERT_LIST_CACHE_VIEW, 'monitor-root']);
    const detail = await loadDetail(true);
    if (!detail) return;
    setEventStatus('idle');
    await Promise.all([
      loadEvents(detail.id),
      loadSnapshots(detail.id),
      resolveInstanceLink(detail),
    ]);
  };

  const runAction = async (action: MonitorAlertAction, handlers: string[] = []) => {
    if (!alert || submitting) return;
    if ((action === 'assign' || action === 'reassign') && !canSubmitMonitorAlertHandlers(handlers)) return;
    setSubmitting(true);
    try {
      await performMonitorAlertAction(action, alert.id, handlers);
      const successKey = action === 'claim'
        ? 'monitor.alerts.claimSuccess'
        : action === 'assign'
          ? 'monitor.alerts.assignSuccess'
          : action === 'reassign'
            ? 'monitor.alerts.reassignSuccess'
            : 'monitor.alerts.closeSuccess';
      Toast.show({ icon: 'success', content: t(successKey) });
      closePicker();
      await refreshAfterAction();
    } catch (error) {
      Toast.show({
        icon: 'fail',
        content: error instanceof Error ? error.message : t('monitor.alerts.actionFailed'),
      });
      await loadDetail(true);
    } finally {
      setSubmitting(false);
    }
  };

  const handleAction = async (action: MonitorAlertAction) => {
    if (action === 'assign' || action === 'reassign') {
      await openPicker(action);
      return;
    }
    if (action === 'claim') {
      const confirmed = await Dialog.confirm({
        content: t('monitor.alerts.claimConfirm'),
        confirmText: t('monitor.alerts.actions.claim'),
        cancelText: t('common.cancel'),
      });
      if (!confirmed) return;
    }
    if (action === 'close') {
      const confirmed = await Dialog.confirm({
        content: t('monitor.alerts.closeConfirm'),
        confirmText: t('monitor.alerts.actions.close'),
        cancelText: t('common.cancel'),
      });
      if (!confirmed) return;
    }
    await runAction(action);
  };

  const filteredAssignees = useMemo(() => {
    const keyword = assigneeKeyword.trim().toLowerCase();
    if (!keyword) return assignees;
    return assignees.filter((item) => (
      item.displayName.toLowerCase().includes(keyword)
      || item.username.toLowerCase().includes(keyword)
    ));
  }, [assigneeKeyword, assignees]);

  const header = (
    <MobilePageHeader
      title={t('monitor.alerts.detailTitle')}
      backHref={backHref}
    />
  );

  if (status === 'loading') {
    return (
      <main className={styles.page}>
        {header}
        <MobileSkeleton label={t('common.loading')} variant="detail" rows={4} />
      </main>
    );
  }

  if (status !== 'ready' || !alert) {
    const recoverable = status === 'error';
    return (
      <main className={styles.page}>
        {header}
        <MobileResult
          kind={recoverable ? 'error' : 'permission'}
          title={
            status === 'forbidden'
              ? t('monitor.alerts.detailForbidden')
              : status === 'missing'
                ? t('monitor.alerts.detailMissing')
                : t('monitor.alerts.detailLoadFailed')
          }
          description={recoverable ? t('monitor.retryHint') : ''}
          actionLabel={recoverable ? t('common.retry') : undefined}
          onAction={recoverable ? () => void loadDetail() : undefined}
          action={!recoverable ? <Link className={styles.retry} href={backHref}>{t('monitor.backToMonitor')}</Link> : undefined}
        />
      </main>
    );
  }

  const actions = availableMonitorAlertActions(
    alert,
    { id: userInfo?.id, username: userInfo?.username },
    monitorAccess.alertOperate,
  );
  const formatTime = (value: string) => value ? formatAccountDateTime(value, preferences) : '--';
  const dimensions = monitorAlertDimensionItems(alert.dimensions);
  const noticeChannels = alert.noticeResult?.channels || [];
  const detailFields: Array<[string, string]> = [
    [t('monitor.alerts.fields.name'), displayOrDash(alert.content)],
    [t('monitor.alerts.fields.level'), levelLabel(alert.level, t)],
    [t('monitor.alerts.fields.status'), statusLabel(alert.status, t)],
    [t('monitor.alerts.fields.firstAlertTime'), formatTime(alert.startEventTime)],
    [t('monitor.alerts.fields.duration'), formatMonitorAlertDuration(alert.startEventTime, alert.endEventTime)],
    [t('monitor.alerts.fields.assetType'), displayOrDash(assetType === '--' ? '' : assetType)],
    [t('monitor.alerts.fields.asset'), displayOrDash(alert.monitorInstanceName)],
    [t('monitor.alerts.fields.handler'), formatMonitorAlertHandlers(alert.handlers, alert.handlersDisplay)],
    [t('monitor.alerts.fields.policyName'), displayOrDash(alert.policy?.name)],
    [t('monitor.alerts.fields.noticeSetting'), alert.policy?.notice ? t('monitor.alerts.notified') : t('monitor.alerts.unnotified')],
  ];

  return (
    <main className={styles.page}>
      {header}
      <div className={styles.alertDetailScroll}>
        <Tabs className={styles.alertDetailTabs} activeKey={activeTab} onChange={setActiveTab}>
          <Tabs.Tab key="detail" title={t('monitor.alerts.detailTabs.detail')} />
          <Tabs.Tab key="events" title={t('monitor.alerts.detailTabs.events')} />
        </Tabs>
        {activeTab === 'detail' ? (
          <section className={styles.alertDetailCard}>
            <div className={styles.alertDetailGrid}>
              {detailFields.map(([label, value]) => (
                <div className={styles.alertDetailRow} key={label}>
                  <span className={styles.alertDetailLabel}>{label}</span>
                  <span className={styles.alertDetailValue}>{value}</span>
                </div>
              ))}
              <div className={styles.alertDetailRow}>
                <span className={styles.alertDetailLabel}>{t('monitor.alerts.fields.dimensions')}</span>
                <span className={styles.alertDetailValue}>
                  {dimensions.length
                    ? dimensions.map((item) => `${item.key}: ${item.value}`).join('；')
                    : '--'}
                </span>
              </div>
              <div className={styles.alertDetailRow}>
                <span className={styles.alertDetailLabel}>{t('monitor.alerts.fields.noticeResult')}</span>
                <span className={styles.alertDetailValue}>
                  {alert.noticeResult
                    ? [
                      noticeStateLabel(alert.noticeResult.state, t),
                      ...noticeChannels.map((channel) => (
                        [channel.name || '--', channel.status, channel.nextStep, channel.message]
                          .filter(Boolean)
                          .join(' · ')
                      )),
                    ].join('；')
                    : '--'}
                </span>
              </div>
            </div>
            {instanceHref ? (
              <Link className={styles.alertInstanceLink} href={instanceHref}>
                {t('monitor.alerts.openInstance')}
              </Link>
            ) : null}
            {series.length ? (
              <div className={styles.alertSnapshotBlock}>
                <h2 className={styles.alertSnapshotTitle}>{t('monitor.alerts.snapshot')}</h2>
                <AlertSnapshotChart
                  series={series}
                  thresholds={monitorAlertThresholdLines(alert.policy?.threshold)}
                  unit={chartUnit}
                  preferences={preferences}
                />
              </div>
            ) : null}
          </section>
        ) : eventStatus === 'loading' ? (
          <MobileSkeleton label={t('common.loading')} variant="list" rows={3} compact />
        ) : eventStatus === 'error' ? (
          <MobileResult
            kind="error"
            title={t('monitor.alerts.eventLoadFailed')}
            description={t('monitor.retryHint')}
            actionLabel={t('common.retry')}
            onAction={() => void loadEvents(alert.id)}
            compact
          />
        ) : events.length === 0 ? (
          <MobileResult kind="empty" title={t('monitor.alerts.noEvents')} compact />
        ) : (
          <section className={styles.alertDetailCard}>
            {events.map((event) => (
              <article className={styles.alertEventItem} key={event.id}>
                <strong>{levelLabel(event.level, t)} · {displayOrDash(event.action)}</strong>
                <span>{t('monitor.alerts.fields.value')} {displayOrDash(event.value)}</span>
                <span>{formatTime(event.eventTime || event.createdAt)}</span>
                <span>{displayOrDash(event.content)}</span>
              </article>
            ))}
          </section>
        )}
      </div>
      {actions.length > 0 ? (
        <div className={styles.alertActionBar}>
          {actions.map((action, index) => (
            <button
              type="button"
              key={action}
              disabled={submitting}
              className={index === 0 ? styles.alertActionButton : `${styles.alertActionButton} ${styles.alertActionButtonSecondary}`}
              onClick={() => void handleAction(action)}
            >
              {action === 'claim'
                ? t('monitor.alerts.actions.claim')
                : action === 'assign'
                  ? t('monitor.alerts.actions.assign')
                  : action === 'reassign'
                    ? t('monitor.alerts.actions.reassign')
                    : t('monitor.alerts.actions.close')}
            </button>
          ))}
        </div>
      ) : null}
      <Popup visible={Boolean(pickerAction)} onMaskClick={() => !submitting && closePicker()} bodyStyle={{ background: 'transparent' }}>
        <div className={styles.alertPicker}>
          <div className={styles.alertPickerHeader}>
            <strong>
              {pickerAction === 'reassign'
                ? t('monitor.alerts.reassignTitle')
                : t('monitor.alerts.assignTitle')}
            </strong>
            <button type="button" className={styles.alertPickerClose} onClick={closePicker}>{t('common.cancel')}</button>
          </div>
          <p className={styles.alertPickerHint}>
            {pickerAction === 'reassign'
              ? t('monitor.alerts.reassignHint')
              : t('monitor.alerts.assignHint')}
          </p>
          <MobileSearchBar
            size="page"
            value={assigneeKeyword}
            onChange={setAssigneeKeyword}
            placeholder={t('monitor.alerts.searchAssignee')}
          />
          <div className={styles.alertPickerList}>
            {assigneeLoading ? (
              <MobileSkeleton label={t('common.loading')} variant="list" rows={3} compact />
            ) : filteredAssignees.length === 0 ? (
              <MobileResult kind="empty" title={t('common.noData')} compact />
            ) : filteredAssignees.map((person) => (
              <label className={styles.alertPickerRow} key={person.id || person.username}>
                <input
                  type="checkbox"
                  checked={selectedAssignees.includes(person.id || person.username)}
                  onChange={(event) => {
                    const value = person.id || person.username;
                    setSelectedAssignees((current) => event.target.checked
                      ? [...current, value]
                      : current.filter((item) => item !== value));
                  }}
                />
                <span>{person.displayName} ({person.username})</span>
              </label>
            ))}
          </div>
          <button
            type="button"
            className={styles.alertActionButton}
            disabled={!canSubmitMonitorAlertHandlers(selectedAssignees) || submitting}
            onClick={() => pickerAction && void runAction(pickerAction, selectedAssignees)}
          >
            {submitting ? t('monitor.alerts.submitting') : t('common.confirm')}
          </button>
        </div>
      </Popup>
    </main>
  );
}

export default function MonitorAlertDetailPage() {
  const { t } = useTranslation();
  return (
    <Suspense fallback={<MobileSkeleton label={t('common.loading')} variant="detail" rows={4} />}>
      <MonitorAlertDetailContent />
    </Suspense>
  );
}
