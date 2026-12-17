/**
 * 对话回执和页面共用的本轮结果。文案只走固定词条，不把内部 reason 拼进句子。
 */

export type AnalysisSurface = 'dashboard' | 'screen';

export interface AnalysisTurnMessage {
  key: string;
}

export interface AnalysisTurnPresentation {
  write: boolean;
  messages: AnalysisTurnMessage[];
}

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
  'canvas_target',
  'instruction_gap',
]);

const isRecord = (value: unknown): value is Record<string, unknown> => (
  Boolean(value) && typeof value === 'object' && !Array.isArray(value)
);

const messageKey = (reason: string, surface: AnalysisSurface): string => {
  if (reason === 'dashboard_locked') return 'dashboard.aiWriteLocked';
  if (reason === 'screen_locked') return 'opsAnalysis.screen.aiApplyLocked';
  if (reason === 'screen_target') return 'opsAnalysis.screen.aiApplyTarget';
  if (reason === 'screen_missing') return 'opsAnalysis.screen.aiApplyRejected';
  if (ASK.has(reason)) return 'dashboard.aiTurnAskUser';
  if (reason === 'instruction_gap') return 'dashboard.aiTurnGap';
  if (SCHEMA.has(reason)) return surface === 'screen' ? 'dashboard.aiTurnSchema' : 'dashboard.aiTurnSchema';
  return 'dashboard.aiTurnGeneric';
};

const readPayload = (content: string): Record<string, unknown> | null => {
  try {
    const parsed = JSON.parse(content);
    if (!isRecord(parsed)) return null;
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
    temperature: typeof turn.temperature === 'string' ? turn.temperature : '',
    entries,
  };
};

const pushUnique = (messages: AnalysisTurnMessage[], key: string) => {
  if (!messages.some((item) => item.key === key)) messages.push({ key });
};

/**
 * 只读页不写画布，并给出可读原因。对照未跑成、未改温度也单独提示。
 * 已通过确定性校验的方案仍可写入，对照只是提示。
 */
export const presentAnalysisTurn = (
  content: string,
  options: { locked: boolean; surface: AnalysisSurface },
): AnalysisTurnPresentation => {
  const payload = readPayload(content);
  const turn = readTurn(payload);
  const messages: AnalysisTurnMessage[] = [];
  if (turn?.review === 'unchecked') pushUnique(messages, 'dashboard.aiTurnUnchecked');
  if (turn?.review === 'advisory') pushUnique(messages, 'dashboard.aiTurnAdvisory');
  if (turn?.temperature === 'unchanged') pushUnique(messages, 'dashboard.aiTurnTemperature');
  if (options.locked) {
    pushUnique(
      messages,
      options.surface === 'screen' ? 'opsAnalysis.screen.aiApplyLocked' : 'dashboard.aiWriteLocked',
    );
    return { write: false, messages };
  }
  const refused = turn?.outcome === 'refused' || turn?.outcome === 'noted' || payload?.ok === false;
  if (refused) {
    const reasons = turn?.entries.length
      ? turn.entries.map((item) => String(item.reason))
      : (typeof payload?.reason === 'string' ? [payload.reason] : []);
    reasons.forEach((reason) => pushUnique(messages, messageKey(reason, options.surface)));
    if (!reasons.length) pushUnique(messages, 'dashboard.aiTurnRefused');
    return { write: false, messages };
  }
  turn?.entries
    .filter((item) => item.action !== 'skip')
    .forEach((item) => pushUnique(messages, messageKey(String(item.reason), options.surface)));
  return { write: true, messages };
};
