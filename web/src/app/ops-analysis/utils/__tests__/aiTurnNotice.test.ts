import assert from 'node:assert/strict';
import test from 'node:test';

import {
  planCanvasTurn,
  readCanvasTurnResult,
  turnActionLabelKey,
  turnNoticeRows,
  turnNoticeTextKey,
  turnNoticeValues,
  turnPageRows,
  type CanvasTurnResult,
} from '../aiTurnNotice';

const turn: CanvasTurnResult = {
  schemaVersion: '1.0',
  surface: 'dashboard',
  status: 'rejected',
  written: [],
  skipped: [],
  pending: [{ i: null, name: null, reason: 'unknown_field', action: 'retry' }],
  coverage: 'unchecked',
};

test('a failed turn is read from the tool result so the page can show why', () => {
  const parsed = readCanvasTurnResult(JSON.stringify({ success: false, data: { turn } }));
  assert.deepEqual(parsed, turn);
});

test('an applied turn is read too, so written and skipped stay visible', () => {
  const applied = {
    ...turn,
    status: 'applied',
    written: [{ i: 'w1', name: '告警趋势' }],
    pending: [],
    skipped: [{ i: 'w2', name: '资产', reason: 'group-unmatched', action: 'skip' }],
  };
  assert.deepEqual(readCanvasTurnResult(JSON.stringify({ success: true, data: { turn: applied } })), applied);
});

test('unrelated payloads and other schemas are ignored', () => {
  assert.equal(readCanvasTurnResult('not-json'), null);
  assert.equal(readCanvasTurnResult(JSON.stringify({ data: { ok: true } })), null);
  assert.equal(readCanvasTurnResult(JSON.stringify({ data: { turn: { schemaVersion: '0.9' } } })), null);
  assert.equal(readCanvasTurnResult(JSON.stringify({ data: { turn: { ...turn, status: 'weird' } } })), null);
});

test('rows carry the reason and the fixed next action for every entry', () => {
  const rows = turnNoticeRows(turn);
  assert.deepEqual(rows, [
    { kind: 'pending', reason: 'unknown_field', action: 'retry', i: '', name: '', detail: '' },
    { kind: 'coverage', reason: 'unchecked', action: 'retry', i: '', name: '', detail: '' },
  ]);
});

test('unchecked coverage becomes its own notice row', () => {
  const rows = turnNoticeRows({ ...turn, pending: [], coverage: 'unchecked' });
  assert.deepEqual(rows, [{ kind: 'coverage', reason: 'unchecked', action: 'retry', i: '', name: '', detail: '' }]);
});

test('a refused write is shown with its reason and action', () => {
  const rows = turnNoticeRows({
    ...turn,
    coverage: 'checked',
    pending: [{ i: null, name: null, reason: 'screen_locked', action: 'stop' }],
  });
  assert.deepEqual(rows, [{ kind: 'pending', reason: 'screen_locked', action: 'stop', i: '', name: '', detail: '' }]);
});

test('skip rows are shown on the page even when nothing was written', () => {
  const skipped = {
    ...turn,
    status: 'rejected' as const,
    coverage: 'checked' as const,
    pending: [],
    skipped: [{ i: 'w2', name: '资产', reason: 'group-unmatched', action: 'skip' as const }],
  };
  assert.deepEqual(
    turnPageRows(skipped, { applied: false }).map((row) => row.reason),
    ['group-unmatched'],
  );
  // 真的写入时，跳过项由页面自己的 aiSkip* 提示，不再重复弹一次。
  assert.deepEqual(turnPageRows(skipped, { applied: true }), []);
});

test('the action label resolves through one key per action', () => {
  assert.equal(turnActionLabelKey('ask_user'), 'dashboard.aiTurnActionAskUser');
  assert.equal(turnActionLabelKey('stop'), 'dashboard.aiTurnActionStop');
  assert.equal(turnNoticeTextKey({ kind: 'coverage', reason: 'unchecked', action: 'retry', i: '', name: '', detail: '' }), 'dashboard.aiTurnCoverageUnchecked');
  assert.deepEqual(
    turnNoticeValues({ kind: 'pending', reason: 'required_param', action: 'ask_user', i: 'w1', name: '告警', detail: '' }, '询问用户'),
    { label: '告警', reason: 'required_param', action: '询问用户' },
  );
});

test('a skipped row is described as skipped, never as waiting for the user', () => {
  const skipped = { kind: 'skipped' as const, reason: 'group-unmatched', action: 'skip' as const, i: 'w2', name: '资产', detail: '' };
  const pending = { kind: 'pending' as const, reason: 'required_param', action: 'ask_user' as const, i: 'w3', name: '告警', detail: '' };
  const advisory = { kind: 'advisory' as const, reason: 'coverage_unchecked', action: 'retry' as const, i: '', name: '', detail: '这次的语义对照没有跑成' };
  const coverage = { kind: 'coverage' as const, reason: 'unchecked', action: 'retry' as const, i: '', name: '', detail: '' };

  assert.equal(turnNoticeTextKey(skipped), 'dashboard.aiTurnSkippedRow');
  assert.equal(turnNoticeTextKey(pending), 'dashboard.aiTurnPendingRow');
  assert.equal(turnNoticeTextKey(advisory), 'dashboard.aiTurnAdvisoryRow');
  assert.equal(turnNoticeTextKey(coverage), 'dashboard.aiTurnCoverageUnchecked');
  assert.notEqual(turnNoticeTextKey(skipped), turnNoticeTextKey(pending));
  // 跳过行必须带上原因，否则「为什么没写上」看不出来。
  assert.deepEqual(
    turnNoticeValues(skipped, '只跳过这一项'),
    { label: '资产', reason: 'group-unmatched', action: '只跳过这一项' },
  );
});

test('a read-only refusal shows its reason and next action on the page', () => {
  // 分享页和轮播播放：后端整份拒绝，页面也必须显示同一份结果里的原因。
  for (const reason of ['screen_locked', 'dashboard_locked']) {
    const turn: CanvasTurnResult = {
      schemaVersion: '1.0',
      surface: 'dashboard',
      status: 'rejected',
      written: [],
      skipped: [],
      pending: [{ i: null, name: null, reason, action: 'stop' }],
      coverage: 'not_run',
    };
    const rows = turnPageRows(turn, { applied: false });
    assert.deepEqual(rows.map((row) => [row.kind, row.reason, row.action]), [['pending', reason, 'stop']]);
  }
});

test('a share or playback page never writes but still shows why', () => {
  const applied: CanvasTurnResult = {
    ...turn,
    status: 'applied',
    written: [{ i: 'w1', name: '告警趋势' }],
    pending: [],
    coverage: 'checked',
  };
  for (const readOnly of ['share', 'playback', 'homepage'] as const) {
    const plan = planCanvasTurn({ turn: applied, applied: true, readOnly });
    assert.equal(plan.write, false, `${readOnly} must not write`);
    // 后端不知道这是只读页时会返回已写入；页面仍要说清为什么没写。
    assert.equal(plan.rows[0].reason, `${readOnly}_locked`);
    assert.equal(plan.rows[0].action, 'stop');
  }
});

test('a read-only page does not repeat the lock when the result already says it', () => {
  const locked: CanvasTurnResult = {
    ...turn,
    status: 'rejected',
    pending: [{ i: null, name: null, reason: 'dashboard_locked', action: 'stop' }],
    coverage: 'not_run',
  };
  const plan = planCanvasTurn({ turn: locked, applied: false, readOnly: 'share' });
  assert.equal(plan.write, false);
  assert.deepEqual(plan.rows.map((row) => row.reason), ['dashboard_locked']);
});

test('a writable page writes and keeps skip rows in the page notices', () => {
  const skipped: CanvasTurnResult = {
    ...turn,
    status: 'rejected',
    coverage: 'checked',
    pending: [],
    skipped: [{ i: 'w2', name: '资产', reason: 'group-unmatched', action: 'skip' }],
  };
  const plan = planCanvasTurn({ turn: skipped, applied: false });
  assert.equal(plan.write, true);
  assert.deepEqual(plan.rows.map((row) => row.reason), ['group-unmatched']);
});
