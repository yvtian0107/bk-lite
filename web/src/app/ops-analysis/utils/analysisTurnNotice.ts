/**
 * 对话回执和页面共用的本轮结果。文案只走固定词条，不把内部 reason 拼进句子。
 */

export type AnalysisSurface = 'dashboard' | 'screen';

export interface AnalysisTurnMessage {
  key: string;
}

export interface AnalysisTurnPresentation {
  write: boolean;
  proposalId?: string;
  messages: AnalysisTurnMessage[];
}

export interface CanvasWriteCorrection {
  field: string;
  values: string[];
  i?: string;
  name?: string;
}

export interface CanvasWriteReceipt {
  proposalId: string;
  outcome: 'applied' | 'partial' | 'noop' | 'refused';
  corrections?: CanvasWriteCorrection[];
}

type CanvasId = string | number | undefined;

// 仪表盘核对合成图会等待查询。迟到的查询不能覆盖下一轮或换页后的结果。
export const createCanvasWrites = () => {
  let generation = 0;
  let last: { id: CanvasId; receipt: CanvasWriteReceipt } | undefined;
  return {
    begin(id: CanvasId, proposalId?: string) {
      const ticket = ++generation;
      last = undefined;
      const isCurrent = () => ticket === generation;
      return {
        isCurrent,
        finish(outcome: CanvasWriteReceipt['outcome'], corrections?: CanvasWriteCorrection[]) {
          if (isCurrent() && proposalId && id != null) {
            last = {
              id,
              receipt: {
                proposalId,
                outcome,
                ...(corrections?.length ? { corrections } : {}),
              },
            };
          }
        },
      };
    },
    read(id: CanvasId) {
      return last && last.id === id ? last.receipt : undefined;
    },
    clear() {
      generation++;
      last = undefined;
    },
  };
};

const ASK = new Set(['pending', 'awaiting_choice', 'instruction_unclear', 'param_value_rejected']);
const SCHEMA = new Set([
  'schema',
  'layout',
  'items',
  'filter',
  'group',
  'chart_type',
  'chart_type_mismatch',
  'unknown_field',
  'incomplete_widget',
  'same_source_composed',
  'icon_key',
  'param_option',
  'data_variable',
]);

const isRecord = (value: unknown): value is Record<string, unknown> => (
  Boolean(value) && typeof value === 'object' && !Array.isArray(value)
);

const messageKey = (reason: string): string => {
  if (reason === 'dashboard_locked') return 'dashboard.aiWriteLocked';
  if (reason === 'screen_locked') return 'opsAnalysis.screen.aiApplyLocked';
  if (reason === 'screen_target') return 'opsAnalysis.screen.aiApplyTarget';
  if (reason === 'screen_missing') return 'opsAnalysis.screen.aiApplyRejected';
  if (ASK.has(reason)) return 'dashboard.aiTurnAskUser';
  if (reason === 'write_scope' || reason === 'instruction_gap') return 'dashboard.aiTurnGap';
  if (reason === 'intent_blocked') return 'dashboard.aiTurnRefused';
  if (reason === 'canvas_target') return 'dashboard.aiTurnTarget';
  if (SCHEMA.has(reason)) return 'dashboard.aiTurnSchema';
  return 'dashboard.aiTurnGeneric';
};

const readPayload = (content: string): Record<string, unknown> | null => {
  try {
    const parsed = JSON.parse(content);
    if (!isRecord(parsed)) return null;
    if (parsed.success === false) return { ...(isRecord(parsed.data) ? parsed.data : parsed), ok: false };
    return isRecord(parsed.data) ? parsed.data : parsed;
  } catch {
    return null;
  }
};

const readTurn = (payload: Record<string, unknown> | null) => {
  if (!payload || !isRecord(payload.turn)) return null;
  const turn = payload.turn;
  const entries = Array.isArray(turn.entries)
    ? turn.entries.filter((item): item is Record<string, unknown> => isRecord(item) && typeof item.reason === 'string')
    : [];
  return {
    outcome: typeof turn.outcome === 'string' ? turn.outcome : '',
    review: typeof turn.review === 'string' ? turn.review : '',
    proposalId: typeof turn.proposalId === 'string' ? turn.proposalId : undefined,
    surface: turn.surface,
    entries,
  };
};

const pushUnique = (messages: AnalysisTurnMessage[], key: string) => {
  if (!messages.some((item) => item.key === key)) messages.push({ key });
};

export const presentAnalysisTurn = (
  content: string,
  options: { locked: boolean; surface: AnalysisSurface },
): AnalysisTurnPresentation => {
  const payload = readPayload(content);
  const turn = readTurn(payload);
  const messages: AnalysisTurnMessage[] = [];
  const proposalId = turn?.proposalId;
  if (options.locked) {
    pushUnique(
      messages,
      options.surface === 'screen' ? 'opsAnalysis.screen.aiApplyLocked' : 'dashboard.aiWriteLocked',
    );
    return { write: false, messages, proposalId };
  }
  const refused = !payload || payload.ok === false || (turn && (
    (turn.surface != null && turn.surface !== options.surface)
    || !['prepared', 'applied', 'partial'].includes(turn.outcome)
    || (turn.outcome === 'prepared' && !proposalId)
  ));
  if (refused) {
    const reasons = turn?.entries.length
      ? turn.entries.map((item) => String(item.reason))
      : (typeof payload?.reason === 'string' ? [payload.reason] : []);
    reasons.forEach((reason) => pushUnique(messages, messageKey(reason)));
    if (!reasons.length) pushUnique(messages, 'dashboard.aiTurnRefused');
    return { write: false, messages, proposalId };
  }
  if (turn?.review === 'unchecked') pushUnique(messages, 'dashboard.aiTurnUnchecked');
  if (turn?.review === 'advisory') pushUnique(messages, 'dashboard.aiTurnAdvisory');
  turn?.entries
    .filter((item) => item.action !== 'skip')
    .forEach((item) => pushUnique(messages, messageKey(String(item.reason))));
  return { write: true, messages, proposalId };
};
