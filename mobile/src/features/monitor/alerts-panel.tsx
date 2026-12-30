'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { InfiniteScroll } from 'antd-mobile';
import { useRouter } from 'next/navigation';
import MobilePullToRefresh from '@/components/mobile-pull-to-refresh';
import MobileSegmentTabs from '@/components/mobile-segment-tabs';
import { MobileResult, MobileSkeleton } from '@/components/mobile-feedback';
import { useAuth } from '@/context/auth';
import { listMonitorAlerts } from '@/features/monitor/alert-adapter';
import {
  MONITOR_ALERT_LIST_CACHE_VIEW,
  MONITOR_ALERT_PAGE_SIZE,
  buildMonitorAlertListQuery,
  displayOrDash,
  formatMonitorAlertHandlers,
  mergePage,
  monitorAlertStatusKey,
  type MonitorAlert,
  type MonitorAlertListTab,
} from '@/features/monitor/alert-model';
import { formatAccountDateTime } from '@/platform/preferences/dateTime';
import {
  clearMobileViewStale,
  isMobileViewStale,
  readMobileViewSnapshot,
  restoreMobileViewScroll,
  writeMobileViewSnapshot,
} from '@/navigation/mobile-view-cache';
import { shouldShowListPagination } from '@/utils/listPagination';
import { createLatestRequest } from '@/utils/latestRequest';
import { useTranslation } from '@/utils/i18n';
import styles from '@/features/monitor/monitor.module.css';

interface MonitorAlertsViewState {
  listTab: MonitorAlertListTab;
  mine: boolean;
  items: MonitorAlert[];
  count: number;
  page: number;
}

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

export default function MonitorAlertsPanel() {
  const { t } = useTranslation();
  const { userInfo, organizationScope } = useAuth();
  const router = useRouter();
  const cacheScope = organizationScope;
  const initialSnapshot = useRef(readMobileViewSnapshot<MonitorAlertsViewState>(cacheScope, MONITOR_ALERT_LIST_CACHE_VIEW));
  const shouldRevalidate = useRef(
    Boolean(initialSnapshot.current) && isMobileViewStale(cacheScope, MONITOR_ALERT_LIST_CACHE_VIEW),
  );
  const [listTab, setListTab] = useState<MonitorAlertListTab>(initialSnapshot.current?.data.listTab || 'active');
  const [mine, setMine] = useState(Boolean(initialSnapshot.current?.data.mine));
  const [items, setItems] = useState<MonitorAlert[]>(initialSnapshot.current?.data.items || []);
  const [count, setCount] = useState(initialSnapshot.current?.data.count || 0);
  const [page, setPage] = useState(initialSnapshot.current?.data.page || 0);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>(initialSnapshot.current ? 'ready' : 'loading');
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const skipNextFilterLoad = useRef(Boolean(initialSnapshot.current) && !shouldRevalidate.current);
  const loadPageRef = useRef<(targetPage: number, append: boolean, quiet?: boolean) => Promise<void>>(async () => undefined);
  const [listRequest] = useState(createLatestRequest);
  const preferences = { locale: userInfo?.locale || 'en', timezone: userInfo?.timezone || 'Asia/Shanghai' };

  const saveSnapshot = useCallback((scrollTop = scrollRef.current?.scrollTop || 0) => {
    if (status !== 'ready') return;
    writeMobileViewSnapshot<MonitorAlertsViewState>(cacheScope, MONITOR_ALERT_LIST_CACHE_VIEW, {
      listTab,
      mine,
      items,
      count,
      page,
    }, scrollTop);
  }, [cacheScope, count, items, listTab, mine, page, status]);

  const loadPage = useCallback(async (targetPage: number, append: boolean, quiet = false) => {
    const signal = listRequest.start();
    if (!append && !quiet) setStatus('loading');
    try {
      const result = await listMonitorAlerts(buildMonitorAlertListQuery(listTab, targetPage, mine), signal);
      if (signal.aborted) return;
      setItems((current) => append ? mergePage(current, result.items, (item) => item.id) : result.items);
      setCount(result.count);
      setPage(targetPage);
      setStatus('ready');
    } catch {
      if (signal.aborted) return;
      if (!append) {
        setItems([]);
        setCount(0);
        setStatus('error');
      }
    }
  }, [listRequest, listTab, mine]);
  loadPageRef.current = loadPage;

  useEffect(() => {
    if (shouldRevalidate.current) {
      shouldRevalidate.current = false;
      void loadPageRef.current(1, false, true).then(() => clearMobileViewStale(cacheScope, MONITOR_ALERT_LIST_CACHE_VIEW));
      return;
    }
    if (initialSnapshot.current) {
      restoreMobileViewScroll(scrollRef.current, initialSnapshot.current.scrollTop);
      return;
    }
    void loadPageRef.current(1, false);
  }, [cacheScope]);

  useEffect(() => {
    saveSnapshot();
  }, [saveSnapshot]);

  const refresh = async () => {
    await loadPage(1, false, true);
  };

  const switchTab = (next: string) => {
    const tab = next === 'history' ? 'history' : 'active';
    setListTab(tab);
    setItems([]);
    setCount(0);
    setPage(0);
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  };

  useEffect(() => {
    if (skipNextFilterLoad.current) {
      skipNextFilterLoad.current = false;
      return;
    }
    void loadPageRef.current(1, false);
  }, [listTab, mine]);

  return (
    <div className={styles.instancesPanel}>
      <div className={styles.alertFilterBar}>
        <MobileSegmentTabs activeKey={listTab} onChange={switchTab}>
          <MobileSegmentTabs.Tab key="active" title={t('monitor.alerts.tabs.active')} />
          <MobileSegmentTabs.Tab key="history" title={t('monitor.alerts.tabs.history')} />
        </MobileSegmentTabs>
        <button
          type="button"
          className={styles.alertMineToggle}
          data-active={mine ? 'true' : 'false'}
          onClick={() => {
            setMine((current) => !current);
            setItems([]);
            setCount(0);
            setPage(0);
          }}
        >
          {t('monitor.alerts.mine')}
        </button>
      </div>
      <div
        className={styles.scroll}
        ref={scrollRef}
        onScroll={(event) => saveSnapshot(event.currentTarget.scrollTop)}
      >
        <MobilePullToRefresh disabled={status === 'loading'} onRefresh={refresh}>
          <div className={styles.refreshContent}>
            {status === 'loading' && items.length === 0 ? (
              <MobileSkeleton label={t('common.loading')} variant="list" rows={5} />
            ) : status === 'error' ? (
              <MobileResult
                kind="error"
                title={t('monitor.alerts.loadFailed')}
                description={t('monitor.retryHint')}
                actionLabel={t('common.retry')}
                onAction={() => void loadPage(1, false)}
              />
            ) : items.length === 0 ? (
              <MobileResult kind="empty" title={t('monitor.alerts.empty')} />
            ) : (
              <div className={styles.alertList}>
                {items.map((alert) => (
                  <button
                    type="button"
                    key={alert.id}
                    className={styles.alertCard}
                    onClick={() => {
                      saveSnapshot();
                      router.push(`/monitor/alerts/detail?id=${alert.id}`);
                    }}
                  >
                    <span className={styles.alertCardTopline}>
                      <span className={styles.alertLevel} data-level={alert.level}>{levelLabel(alert.level, t)}</span>
                      <span className={styles.alertStatus}>{statusLabel(alert.status, t)}</span>
                    </span>
                    <strong className={styles.alertTitle}>{displayOrDash(alert.content)}</strong>
                    <span className={styles.alertMeta}>
                      {t('monitor.alerts.fields.asset')} {displayOrDash(alert.monitorInstanceName)}
                    </span>
                    <span className={styles.alertMeta}>
                      {t('monitor.alerts.fields.handler')} {formatMonitorAlertHandlers(alert.handlers, alert.handlersDisplay)}
                    </span>
                    <span className={styles.alertMeta}>
                      {formatAccountDateTime(alert.startEventTime || alert.createdAt, preferences) || '--'}
                    </span>
                  </button>
                ))}
                {shouldShowListPagination(count, items.length, MONITOR_ALERT_PAGE_SIZE) && (
                  <InfiniteScroll
                    hasMore={items.length < count}
                    loadMore={() => loadPage(page + 1, true)}
                  />
                )}
              </div>
            )}
          </div>
        </MobilePullToRefresh>
      </div>
    </div>
  );
}
