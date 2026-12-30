import { apiGet, apiPatch, apiPost } from '@/api/request';
import {
  MONITOR_ALERT_PAGE_SIZE,
  type MonitorAlert,
  type MonitorAlertAction,
  type MonitorAlertAssignee,
  type MonitorAlertEvent,
  type MonitorAlertListQuery,
  type MonitorAlertNoticeChannel,
  type MonitorAlertPolicy,
  type MonitorAlertSnapshotSeries,
  type PageResult,
  extractMonitorAlertSnapshotSeries,
} from './alert-model';

function record(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? value as Record<string, unknown> : {};
}
function text(value: unknown) { return value === null || value === undefined ? '' : String(value); }
function number(value: unknown) { const parsed = Number(value); return Number.isFinite(parsed) ? parsed : 0; }
function texts(value: unknown) { return Array.isArray(value) ? value.map(text).filter(Boolean) : []; }
function numbers(value: unknown) {
  return Array.isArray(value)
    ? value.map((item) => Number(item)).filter((item) => Number.isFinite(item))
    : [];
}
function unwrap<T>(value: unknown): T {
  const data = record(value);
  if (typeof data.result !== 'boolean') return value as T;
  if (!data.result) throw new Error(text(data.message) || 'Server returned an error');
  return data.data as T;
}

function mapPolicy(value: unknown): MonitorAlertPolicy | null {
  if (!value || typeof value !== 'object') return null;
  const item = record(value);
  const id = number(item.id);
  if (!id) return null;
  return {
    id,
    name: text(item.name),
    monitorObject: number(item.monitor_object),
    notice: Boolean(item.notice),
    threshold: Array.isArray(item.threshold)
      ? item.threshold.map((entry) => {
        const row = record(entry);
        return {
          method: text(row.method),
          value: Number.isFinite(Number(row.value)) ? Number(row.value) : null,
          level: text(row.level),
        };
      })
      : [],
  };
}

function mapNoticeChannels(value: unknown): MonitorAlertNoticeChannel[] {
  if (!Array.isArray(value)) return [];
  return value.map((entry) => {
    const item = record(entry);
    return {
      channelId: text(item.channel_id),
      name: text(item.name),
      status: text(item.status),
      nextStep: text(item.next_step),
      message: text(item.message),
    };
  });
}

function mapDimensions(value: unknown): Record<string, string> {
  const item = record(value);
  return Object.fromEntries(
    Object.entries(item).map(([key, entry]) => [key, text(entry)]),
  );
}

export function mapMonitorAlert(value: unknown): MonitorAlert {
  const item = record(value);
  const notice = record(item.notice_result);
  return {
    id: number(item.id),
    content: text(item.content),
    level: text(item.level),
    status: text(item.status),
    startEventTime: text(item.start_event_time),
    endEventTime: text(item.end_event_time),
    createdAt: text(item.created_at),
    monitorInstanceId: text(item.monitor_instance_id),
    monitorInstanceName: text(item.monitor_instance_name),
    handlers: texts(item.handlers),
    handlersDisplay: texts(item.handlers_display),
    organizations: numbers(item.organizations),
    dimensions: mapDimensions(item.dimensions),
    policyId: number(item.policy_id),
    policy: mapPolicy(item.policy),
    policyPermission: texts(item.policy_permission),
    instanceIdValues: texts(item.instance_id_values),
    noticeResult: item.notice_result
      ? {
        state: text(notice.state),
        channels: mapNoticeChannels(notice.channels),
      }
      : null,
  };
}

export async function listMonitorAlerts(
  query: MonitorAlertListQuery,
  signal?: AbortSignal,
): Promise<PageResult<MonitorAlert>> {
  const raw = record(unwrap<unknown>(await apiGet('/monitor/api/monitor_alert/', query, { signal })));
  const results = Array.isArray(raw.results) ? raw.results : [];
  return {
    count: number(raw.count),
    items: results.map(mapMonitorAlert).filter((item) => item.id),
  };
}

export async function getMonitorAlert(id: number, signal?: AbortSignal): Promise<MonitorAlert> {
  return mapMonitorAlert(unwrap<unknown>(await apiGet(`/monitor/api/monitor_alert/${id}/`, undefined, { signal })));
}

export async function listMonitorAlertEvents(
  alertId: number,
  signal?: AbortSignal,
): Promise<PageResult<MonitorAlertEvent>> {
  const raw = record(unwrap<unknown>(await apiGet(
    `/monitor/api/monitor_event/query/${alertId}/`,
    { page_size: -1 },
    { signal },
  )));
  const results = Array.isArray(raw.results) ? raw.results : [];
  return {
    count: number(raw.count),
    items: results.map((value) => {
      const item = record(value);
      return {
        id: text(item.id),
        level: text(item.level),
        action: text(item.action),
        value: text(item.value),
        content: text(item.content),
        eventTime: text(item.event_time),
        createdAt: text(item.created_at),
      };
    }).filter((item) => item.id),
  };
}

export async function getMonitorAlertSnapshots(
  alertId: number,
  signal?: AbortSignal,
): Promise<{ chartUnit: string; series: MonitorAlertSnapshotSeries[] }> {
  const raw = record(unwrap<unknown>(await apiGet(
    `/monitor/api/monitor_alert/snapshots/${alertId}/`,
    undefined,
    { signal },
  )));
  return {
    chartUnit: text(raw.chart_unit),
    series: extractMonitorAlertSnapshotSeries(raw.snapshots),
  };
}

export async function listMonitorAlertAssignees(
  organizationIds: readonly number[],
  signal?: AbortSignal,
): Promise<MonitorAlertAssignee[]> {
  if (!organizationIds.length) return [];
  const raw = unwrap<unknown>(await apiGet('/monitor/api/system_mgmt/user_all/', {
    organization_ids: organizationIds.join(','),
  }, { signal }));
  const users = Array.isArray(raw) ? raw : [];
  return users.map((value) => {
    const item = record(value);
    return {
      id: text(item.id || item.username),
      username: text(item.username),
      displayName: text(item.display_name || item.username),
    };
  }).filter((item) => item.id || item.username);
}

export async function performMonitorAlertAction(
  action: MonitorAlertAction,
  alertId: number,
  handlers: string[] = [],
): Promise<MonitorAlert> {
  if (action === 'claim') {
    return mapMonitorAlert(unwrap<unknown>(await apiPost(`/monitor/api/monitor_alert/${alertId}/claim/`)));
  }
  if (action === 'assign') {
    return mapMonitorAlert(unwrap<unknown>(await apiPost(`/monitor/api/monitor_alert/${alertId}/assign/`, { handlers })));
  }
  if (action === 'reassign') {
    return mapMonitorAlert(unwrap<unknown>(await apiPost(`/monitor/api/monitor_alert/${alertId}/reassign/`, { handlers })));
  }
  return mapMonitorAlert(unwrap<unknown>(await apiPatch(`/monitor/api/monitor_alert/${alertId}/`, { status: 'closed' })));
}

export { MONITOR_ALERT_PAGE_SIZE };
