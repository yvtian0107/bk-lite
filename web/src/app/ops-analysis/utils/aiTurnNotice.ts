/**
 * 本轮 AI 配置结果：页面和对话读同一份结构。
 * 页面用它把写入、跳过、待确认和原因一起显示，不必只靠日志。
 */

export type CanvasTurnSurface = 'dashboard' | 'screen';
export type CanvasTurnStatus = 'applied' | 'rejected';
export type CanvasTurnAction = 'ask_user' | 'retry' | 'skip' | 'stop';

export interface CanvasTurnRow {
  i?: string | null;
  name?: string | null;
  reason: string;
  action: CanvasTurnAction;
  detail?: string;
}

export interface CanvasTurnResult {
  schemaVersion: '1.0';
  surface: CanvasTurnSurface;
  status: CanvasTurnStatus;
  written: { i?: string | null; name?: string | null }[];
  skipped: CanvasTurnRow[];
  pending: CanvasTurnRow[];
  advisories?: CanvasTurnRow[];
  coverage: 'checked' | 'unchecked' | 'not_run';
  sampling?: { temperature?: number | null; applied?: boolean };
}

export interface CanvasTurnNoticeRow {
  kind: 'skipped' | 'pending' | 'blocked' | 'coverage' | 'advisory';
  reason: string;
  action: CanvasTurnAction;
  i: string;
  name: string;
  detail: string;
}

export type CanvasReadOnlySurface = 'share' | 'playback' | 'homepage';

export interface CanvasTurnPlan {
  /** 这一页能不能把方案写回画布。 */
  write: boolean;
  /** 页面要显示的提示行。只读页即使后端返回已写入，也在这里给出没有写入的原因。 */
  rows: CanvasTurnNoticeRow[];
}

const ACTIONS: readonly CanvasTurnAction[] = ['ask_user', 'retry', 'skip', 'stop'];
const SURFACES: readonly CanvasTurnSurface[] = ['dashboard', 'screen'];
const STATUSES: readonly CanvasTurnStatus[] = ['applied', 'rejected'];

const isRecord = (value: unknown): value is Record<string, unknown> => (
  value !== null && typeof value === 'object' && !Array.isArray(value)
);

const readRows = (value: unknown): CanvasTurnRow[] => {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!isRecord(item) || typeof item.reason !== 'string' || !item.reason) return [];
    const action = typeof item.action === 'string' && (ACTIONS as readonly string[]).includes(item.action)
      ? (item.action as CanvasTurnAction)
      : 'stop';
    return [{
      i: typeof item.i === 'string' ? item.i : null,
      name: typeof item.name === 'string' ? item.name : null,
      reason: item.reason,
      action,
      ...(typeof item.detail === 'string' ? { detail: item.detail } : {}),
    }];
  });
};

const readWritten = (value: unknown): CanvasTurnResult['written'] => {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => (isRecord(item)
    ? [{
      i: typeof item.i === 'string' ? item.i : null,
      name: typeof item.name === 'string' ? item.name : null,
    }]
    : []));
};

/** 从工具结果里读本轮结果结构。别的载荷和别的版本都忽略。 */
export const readCanvasTurnResult = (content: string): CanvasTurnResult | null => {
  let parsed: unknown;
  try {
    parsed = JSON.parse(content);
  } catch {
    return null;
  }
  if (!isRecord(parsed)) return null;
  const payload = isRecord(parsed.data) ? parsed.data : parsed;
  const raw = payload.turn;
  if (!isRecord(raw) || raw.schemaVersion !== '1.0') return null;
  const surface = raw.surface as CanvasTurnSurface;
  const status = raw.status as CanvasTurnStatus;
  if (!SURFACES.includes(surface) || !STATUSES.includes(status)) return null;
  const coverage = raw.coverage === 'checked' || raw.coverage === 'unchecked' ? raw.coverage : 'not_run';
  const sampling = isRecord(raw.sampling)
    ? {
      temperature: typeof raw.sampling.temperature === 'number' ? raw.sampling.temperature : null,
      applied: raw.sampling.applied === true,
    }
    : undefined;
  return {
    schemaVersion: '1.0',
    surface,
    status,
    written: readWritten(raw.written),
    skipped: readRows(raw.skipped),
    pending: readRows(raw.pending),
    ...(Array.isArray(raw.advisories) ? { advisories: readRows(raw.advisories) } : {}),
    coverage,
    ...(sampling ? { sampling } : {}),
  };
};

const toNotice = (kind: CanvasTurnNoticeRow['kind'], row: CanvasTurnRow): CanvasTurnNoticeRow => ({
  kind,
  reason: row.reason,
  action: row.action,
  i: row.i || '',
  name: row.name || '',
  detail: row.detail || '',
});

/** 跳过、待确认、对照提示各自一行；没有跑成的语义对照也算一行。 */
export const turnNoticeRows = (turn: CanvasTurnResult | null): CanvasTurnNoticeRow[] => {
  if (!turn) return [];
  const rows: CanvasTurnNoticeRow[] = [
    ...turn.skipped.map((row) => toNotice('skipped', row)),
    ...turn.pending.map((row) => toNotice('pending', row)),
    ...(turn.advisories || []).map((row) => toNotice('advisory', row)),
  ];
  if (turn.coverage === 'unchecked') {
    rows.push({
      kind: 'coverage',
      reason: 'unchecked',
      action: 'retry',
      i: '',
      name: '',
      detail: '',
    });
  }
  return rows;
};

const ACTION_KEYS: Record<CanvasTurnAction, string> = {
  ask_user: 'dashboard.aiTurnActionAskUser',
  retry: 'dashboard.aiTurnActionRetry',
  skip: 'dashboard.aiTurnActionSkip',
  stop: 'dashboard.aiTurnActionStop',
};

export const turnActionLabelKey = (action: CanvasTurnAction): string => ACTION_KEYS[action];

const NOTICE_TEXT_KEYS: Record<CanvasTurnNoticeRow['kind'], string> = {
  skipped: 'dashboard.aiTurnSkippedRow',
  pending: 'dashboard.aiTurnPendingRow',
  blocked: 'dashboard.aiTurnBlockedRow',
  advisory: 'dashboard.aiTurnAdvisoryRow',
  coverage: 'dashboard.aiTurnCoverageUnchecked',
};

/** 跳过、待确认、只读拒绝、对照提示和未核对各有自己的文案。跳过不能说成待确认。 */
export const turnNoticeTextKey = (row: CanvasTurnNoticeRow): string => (
  NOTICE_TEXT_KEYS[row.kind] || NOTICE_TEXT_KEYS.pending
);

/** 页面实际要弹出的全部行。 */
export const turnPageRows = (
  turn: CanvasTurnResult | null,
  options: { applied: boolean },
): CanvasTurnNoticeRow[] => (options.applied ? turnNoticeRows(turn).filter((row) => row.kind !== 'skipped') : turnNoticeRows(turn));

const LOCKED_REASON = {
  share: 'share_locked',
  playback: 'playback_locked',
  homepage: 'homepage_locked',
} as const;

const lockedRow = (surface: CanvasReadOnlySurface): CanvasTurnNoticeRow => ({
  kind: 'blocked',
  reason: LOCKED_REASON[surface],
  action: 'stop',
  i: '',
  name: '',
  detail: '',
});

/**
 * 一页要不要写回，以及要显示哪些行。
 *
 * 只读页（分享、轮播播放、首页）一律不写。后端也会拒绝，但如果这一页拿到的是
 * 「已写入」，页面自己补一行只读原因，不能静默什么都不显示。
 */
export const planCanvasTurn = (input: {
  turn: CanvasTurnResult | null;
  applied: boolean;
  readOnly?: CanvasReadOnlySurface | null;
}): CanvasTurnPlan => {
  if (input.readOnly) {
    const rows = turnNoticeRows(input.turn);
    const alreadySaysLocked = rows.some((row) => row.reason.endsWith('_locked'));
    return {
      write: false,
      rows: alreadySaysLocked ? rows : [lockedRow(input.readOnly), ...rows],
    };
  }
  return { write: true, rows: turnPageRows(input.turn, { applied: input.applied }) };
};

export const turnNoticeValues = (
  row: CanvasTurnNoticeRow,
  actionLabel: string,
): Record<string, string> => ({
  label: row.name || row.i || '',
  reason: row.reason,
  action: actionLabel,
});
