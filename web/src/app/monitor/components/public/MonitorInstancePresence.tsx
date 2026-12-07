'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Spin } from 'antd';
import CompactEmptyState from '@/components/compact-empty-state';
import useMonitorApi from '@/app/monitor/api';
import { HandledRequestError } from '@/utils/request';
import { useTranslation } from '@/utils/i18n';

type PresenceStatus = 'idle' | 'loading' | 'ok' | 'blocked';

function presenceMessage(
  error: unknown,
  t: (id: string) => string,
): string {
  if (error instanceof HandledRequestError && error.status === 403) {
    return t('common.noAuth');
  }
  return t('monitor.views.publicWidgetNotFound');
}

/**
 * Gates a monitor landing page on instance lookup.
 * An empty instance id renders children. A missing instance or a failed
 * lookup shows the not-found copy; 403 shows no permission.
 */
export function useMonitorInstancePresence(instanceId: string) {
  const { t } = useTranslation();
  const { lookupInstance } = useMonitorApi();
  const lookupRef = useRef(lookupInstance);
  lookupRef.current = lookupInstance;
  const id = instanceId.trim();
  const [status, setStatus] = useState<PresenceStatus>(id ? 'loading' : 'idle');
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (!id) {
      setStatus('idle');
      setMessage('');
      return undefined;
    }
    let cancelled = false;
    setStatus('loading');
    setMessage('');
    lookupRef.current({ instance_id: id })
      .then((lookup: {
        monitor_object?: { id?: unknown } | null;
        instance?: unknown;
      } | null | undefined) => {
        if (cancelled) return;
        const objectId = lookup?.monitor_object?.id;
        const instance = lookup?.instance;
        if (objectId == null || !instance) {
          setStatus('blocked');
          setMessage(t('monitor.views.publicWidgetNotFound'));
          return;
        }
        setStatus('ok');
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setStatus('blocked');
        setMessage(presenceMessage(error, t));
      });
    return () => {
      cancelled = true;
    };
  }, [id, t]);

  return { status, message };
}

export default function MonitorInstancePresence({
  instanceId,
  children,
}: {
  instanceId: string;
  children: React.ReactNode;
}) {
  const presence = useMonitorInstancePresence(instanceId);
  if (!instanceId.trim() || presence.status === 'idle' || presence.status === 'ok') {
    return <>{children}</>;
  }
  if (presence.status === 'loading') {
    return (
      <div className="flex min-h-[240px] flex-1 items-center justify-center">
        <Spin />
      </div>
    );
  }
  return (
    <div className="flex min-h-[240px] flex-1 items-center justify-center">
      <CompactEmptyState description={presence.message} />
    </div>
  );
}
