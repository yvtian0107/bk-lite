'use client';

import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import MobilePageHeader from '@/components/mobile-page-header';
import MobileSegmentTabs from '@/components/mobile-segment-tabs';
import MobileTabShell from '@/components/mobile-tab-shell';
import { MobileSkeleton } from '@/components/mobile-feedback';
import { useAuth } from '@/context/auth';
import MonitorAlertsPanel from '@/features/monitor/alerts-panel';
import MonitorInstancesPanel from '@/features/monitor/instances-panel';
import MonitorRecentViewsPanel from '@/features/monitor/recent-views-panel';
import { useMobileAvailability } from '@/platform/availability/context';
import { monitorRootTabs } from '@/platform/availability/model';
import {
  readMobileViewSnapshot,
  writeMobileViewSnapshot,
} from '@/navigation/mobile-view-cache';
import { useTranslation } from '@/utils/i18n';
import styles from '@/features/monitor/monitor.module.css';

interface MonitorRootViewState {
  activeTab: string;
}

function MonitorPageContent() {
  const { t } = useTranslation();
  const { organizationScope } = useAuth();
  const { monitorAccess } = useMobileAvailability();
  const router = useRouter();
  const params = useSearchParams();
  const objectId = Number(params.get('objectId')) || 0;
  const objectName = params.get('objectName') || '';
  const tabParam = params.get('tab') || '';
  const cacheScope = organizationScope;
  const tabs = useMemo(() => monitorRootTabs(monitorAccess), [monitorAccess]);
  const initialSnapshot = useRef(readMobileViewSnapshot<MonitorRootViewState>(cacheScope, 'monitor-root'));
  const defaultTab = tabs.includes('alerts') && !tabs.includes('recent')
    ? 'alerts'
    : (tabParam === 'alerts' && tabs.includes('alerts')
      ? 'alerts'
      : (initialSnapshot.current?.data.activeTab && tabs.includes(initialSnapshot.current.data.activeTab as 'recent' | 'all' | 'alerts')
        ? initialSnapshot.current.data.activeTab
        : (tabs[0] || 'recent')));
  const [activeTab, setActiveTab] = useState(defaultTab);

  useEffect(() => {
    if (!tabs.includes(activeTab as 'recent' | 'all' | 'alerts')) {
      setActiveTab(tabs[0] || 'recent');
    }
  }, [activeTab, tabs]);

  useEffect(() => {
    writeMobileViewSnapshot<MonitorRootViewState>(cacheScope, 'monitor-root', { activeTab }, 0);
  }, [activeTab, cacheScope]);

  const changeTab = (next: string) => {
    setActiveTab(next);
    const nextParams = new URLSearchParams(params.toString());
    if (next === 'alerts') nextParams.set('tab', 'alerts');
    else nextParams.delete('tab');
    const query = nextParams.toString();
    router.replace(query ? `/monitor?${query}` : '/monitor');
  };

  return (
    <MobileTabShell activeTab="monitor">
      <main className={styles.page}>
        <MobilePageHeader title={t('navigation.monitor')} showOrganization />
        {tabs.length > 1 ? (
          <MobileSegmentTabs activeKey={activeTab} onChange={changeTab}>
            {tabs.includes('recent') ? <MobileSegmentTabs.Tab key="recent" title={t('monitor.tabs.recent')} /> : null}
            {tabs.includes('all') ? <MobileSegmentTabs.Tab key="all" title={t('monitor.tabs.all')} /> : null}
            {tabs.includes('alerts') ? <MobileSegmentTabs.Tab key="alerts" title={t('monitor.tabs.alerts')} /> : null}
          </MobileSegmentTabs>
        ) : null}
        {activeTab === 'alerts' && monitorAccess.alertView ? (
          <MonitorAlertsPanel />
        ) : activeTab === 'recent' && monitorAccess.instanceView ? (
          <MonitorRecentViewsPanel />
        ) : monitorAccess.instanceView ? (
          <MonitorInstancesPanel objectId={objectId} objectName={objectName} />
        ) : monitorAccess.alertView ? (
          <MonitorAlertsPanel />
        ) : null}
      </main>
    </MobileTabShell>
  );
}

export default function MonitorPage() {
  const { t } = useTranslation();
  return (
    <Suspense fallback={<MobileSkeleton label={t('common.loading')} variant="list" rows={5} />}>
      <MonitorPageContent />
    </Suspense>
  );
}
