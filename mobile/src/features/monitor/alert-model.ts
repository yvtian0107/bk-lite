export const MONITOR_ALERT_PAGE_SIZE = 20;
export const MONITOR_ALERT_HISTORY_WINDOW_MS = 7 * 24 * 60 * 60 * 1000;
export const MONITOR_ALERT_LIST_CACHE_VIEW = 'monitor-alerts-panel';

export type MonitorAlertStatus = 'new' | 'recovered' | 'closed' | string;
export type MonitorAlertListTab = 'active' | 'history';
export type MonitorAlertAction = 'claim' | 'assign' | 'reassign' | 'close';

export interface MonitorAlertPolicy {
  id: number;
  name: string;
  monitorObject: number;
  notice: boolean;
  threshold: Array<{ method?: string; value?: number | null; level?: string }>;
}

export interface MonitorAlertNoticeChannel {
  channelId: string;
  name: string;
  status: string;
  nextStep: string;
  message: string;
}

export interface MonitorAlertNoticeResult {
  state: string;
  channels: MonitorAlertNoticeChannel[];
}

export interface MonitorAlert {
  id: number;
  content: string;
  level: string;
  status: MonitorAlertStatus;
  startEventTime: string;
  endEventTime: string;
  createdAt: string;
  monitorInstanceId: string;
  monitorInstanceName: string;
  handlers: string[];
  handlersDisplay: string[];
  organizations: number[];
  dimensions: Record<string, string>;
  policyId: number;
  policy: MonitorAlertPolicy | null;
  policyPermission: string[];
  instanceIdValues: string[];
  noticeResult: MonitorAlertNoticeResult | null;
}

export interface MonitorAlertEvent {
  id: string;
  level: string;
  action: string;
  value: string;
  content: string;
  eventTime: string;
  createdAt: string;
}

export interface MonitorAlertAssignee {
  id: string;
  username: string;
  displayName: string;
}

export interface MonitorAlertSnapshotPoint {
  time: number;
  value: number | null;
}

export interface MonitorAlertSnapshotSeries {
  ref: string;
  points: MonitorAlertSnapshotPoint[];
}

export interface MonitorAlertListQuery {
  page: number;
  page_size: number;
  status_in: string;
  my_alert?: 1;
  created_at_after?: string;
  created_at_before?: string;
}

export interface PageResult<T> {
  count: number;
  items: T[];
}

export function displayOrDash(value: unknown): string {
  if (value === null || value === undefined) return '--';
  const text = String(value).trim();
  return text ? text : '--';
}

export function monitorAlertStatusKey(status: string): 'new' | 'recovered' | 'closed' | '' {
  if (status === 'new' || status === 'recovered' || status === 'closed') return status;
  return '';
}

export function formatMonitorAlertHandlers(
  handlers: readonly unknown[] | null | undefined,
  handlersDisplay: readonly unknown[] | null | undefined,
): string {
  if (Array.isArray(handlersDisplay) && handlersDisplay.length) {
    return handlersDisplay.map((item) => String(item || '').trim()).filter(Boolean).join(', ') || '--';
  }
  if (Array.isArray(handlers) && handlers.length) {
    return handlers.map((item) => String(item || '').trim()).filter(Boolean).join(', ') || '--';
  }
  return '--';
}

export function isCurrentMonitorAlertHandler(
  handlers: readonly unknown[] | null | undefined,
  actor: { id?: unknown; username?: unknown },
): boolean {
  if (!Array.isArray(handlers) || !handlers.length) return false;
  const candidates = new Set(
    [actor.id, actor.username]
      .filter((item) => item !== null && item !== undefined && item !== '')
      .map((item) => String(item)),
  );
  return handlers.some((item) => candidates.has(String(item)));
}

export function availableMonitorAlertActions(
  alert: Pick<MonitorAlert, 'status' | 'handlers' | 'policyPermission'>,
  actor: { id?: unknown; username?: unknown },
  canOperateMenu: boolean,
): MonitorAlertAction[] {
  if (!canOperateMenu) return [];
  if (!alert.policyPermission.includes('Operate')) return [];
  if (alert.status !== 'new') return [];
  if (!alert.handlers.length) return ['claim', 'assign', 'close'];
  if (isCurrentMonitorAlertHandler(alert.handlers, actor)) return ['reassign', 'close'];
  return [];
}

export function canSubmitMonitorAlertHandlers(handlers: readonly string[]): boolean {
  return handlers.map((item) => item.trim()).filter(Boolean).length > 0;
}

export function buildMonitorAlertListQuery(
  tab: MonitorAlertListTab,
  page: number,
  mine: boolean,
  now = Date.now(),
): MonitorAlertListQuery {
  const query: MonitorAlertListQuery = {
    page,
    page_size: MONITOR_ALERT_PAGE_SIZE,
    status_in: tab === 'active' ? 'new' : 'recovered,closed',
  };
  if (mine) query.my_alert = 1;
  if (tab === 'history') {
    query.created_at_after = new Date(now - MONITOR_ALERT_HISTORY_WINDOW_MS).toISOString();
    query.created_at_before = new Date(now).toISOString();
  }
  return query;
}

export function formatMonitorAlertDuration(
  startEventTime: string,
  endEventTime: string,
  now = Date.now(),
): string {
  const start = Date.parse(startEventTime);
  if (!Number.isFinite(start)) return '--';
  const end = endEventTime ? Date.parse(endEventTime) : now;
  if (!Number.isFinite(end) || end < start) return '--';
  const totalSeconds = Math.floor((end - start) / 1000);
  const days = Math.floor(totalSeconds / 86400);
  const hours = Math.floor((totalSeconds % 86400) / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${seconds}s`;
  return `${seconds}s`;
}

export function monitorAlertDimensionItems(
  dimensions: Record<string, unknown> | null | undefined,
): Array<{ key: string; value: string }> {
  if (!dimensions || typeof dimensions !== 'object') return [];
  return Object.keys(dimensions)
    .sort()
    .map((key) => ({ key, value: displayOrDash(dimensions[key]) }));
}

function toUnixMs(value: unknown): number | null {
  const numeric = Number(value);
  if (Number.isFinite(numeric)) return numeric > 1e12 ? numeric : numeric * 1000;
  if (typeof value !== 'string' || !value.trim()) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function readSnapshotPoints(values: unknown): MonitorAlertSnapshotPoint[] {
  if (!Array.isArray(values)) return [];
  return values.flatMap((point) => {
    if (!Array.isArray(point) || point.length < 2) return [];
    const time = toUnixMs(point[0]);
    if (time == null) return [];
    if (point[1] === null || point[1] === undefined || point[1] === '') {
      return [{ time, value: null }];
    }
    const numeric = Number(point[1]);
    return [{ time, value: Number.isFinite(numeric) ? numeric : null }];
  });
}

export function extractMonitorAlertSnapshotSeries(snapshots: unknown): MonitorAlertSnapshotSeries[] {
  if (!Array.isArray(snapshots)) return [];
  const seriesMap = new Map<string, Map<number, number | null>>();

  const pushPoints = (ref: string, points: MonitorAlertSnapshotPoint[]) => {
    if (!points.length) return;
    const bucket = seriesMap.get(ref) || new Map<number, number | null>();
    for (const point of points) bucket.set(point.time, point.value);
    seriesMap.set(ref, bucket);
  };

  for (const snapshot of snapshots) {
    if (!snapshot || typeof snapshot !== 'object') continue;
    const raw = (snapshot as { raw_data?: unknown }).raw_data;
    if (!raw || typeof raw !== 'object') continue;
    const record = raw as { values?: unknown; series?: unknown };
    if (Array.isArray(record.values) && record.values.length) {
      pushPoints('values', readSnapshotPoints(record.values));
    }
    if (record.series && typeof record.series === 'object' && !Array.isArray(record.series)) {
      for (const [ref, entry] of Object.entries(record.series as Record<string, { values?: unknown }>)) {
        pushPoints(ref, readSnapshotPoints(entry?.values));
      }
    }
  }

  return [...seriesMap.entries()].map(([ref, points]) => ({
    ref,
    points: [...points.entries()]
      .sort((left, right) => left[0] - right[0])
      .map(([time, value]) => ({ time, value })),
  })).filter((series) => series.points.some((point) => point.value !== null));
}

export function monitorAlertThresholdLines(
  threshold: MonitorAlertPolicy['threshold'] | null | undefined,
): number[] {
  if (!Array.isArray(threshold)) return [];
  return threshold
    .map((item) => Number(item?.value))
    .filter((value) => Number.isFinite(value));
}

export function mergePage<T>(current: readonly T[], next: readonly T[], keyOf: (item: T) => string | number) {
  const merged = new Map(current.map((item) => [keyOf(item), item]));
  for (const item of next) merged.set(keyOf(item), item);
  return Array.from(merged.values());
}

export function monitorAlertRequestErrorKind(error: unknown): 'forbidden' | 'missing' | 'error' {
  if (!(error instanceof Error)) return 'error';
  if (/API Error:\s*403\b/.test(error.message)) return 'forbidden';
  if (/API Error:\s*404\b/.test(error.message)) return 'missing';
  return 'error';
}

export function monitorAlertRootHref(tab: 'alerts' | 'recent' | 'all' = 'alerts') {
  return tab === 'alerts' ? '/monitor?tab=alerts' : '/monitor';
}

export function buildMonitorInstanceDetailHref(input: {
  objectId: number;
  objectName: string;
  instanceId: string;
  instanceName: string;
  idValues: readonly string[];
}): string {
  const params = new URLSearchParams({
    objectId: String(input.objectId),
    objectName: input.objectName,
    instanceId: input.instanceId,
    instanceName: input.instanceName,
    idValues: JSON.stringify(input.idValues),
    returnTab: 'alerts',
  });
  return `/monitor/detail?${params.toString()}`;
}
