import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';

import { presentAnalysisTurn } from '../analysisTurnNotice';

const zh = JSON.parse(readFileSync(new URL('../../locales/zh.json', import.meta.url), 'utf8'));
const en = JSON.parse(readFileSync(new URL('../../locales/en.json', import.meta.url), 'utf8'));

const payload = (turn: Record<string, unknown>, extra: Record<string, unknown> = {}) => JSON.stringify({
  success: extra.ok === false ? false : true,
  data: { ...extra, turn },
});

test('locked dashboard and screen pages refuse the write and use a readable reason', () => {
  const dashboard = presentAnalysisTurn(payload({ outcome: 'applied', review: 'checked', entries: [] }), {
    locked: true,
    surface: 'dashboard',
  });
  const screen = presentAnalysisTurn('not-json', { locked: true, surface: 'screen' });
  assert.equal(dashboard.write, false);
  assert.equal(screen.write, false);
  assert.deepEqual(dashboard.messages.map((item) => item.key), ['dashboard.aiWriteLocked']);
  assert.deepEqual(screen.messages.map((item) => item.key), ['opsAnalysis.screen.aiApplyLocked']);
  assert.equal(zh.dashboard.aiWriteLocked.includes('dashboard_locked'), false);
  assert.equal(en.dashboard.aiWriteLocked.includes('dashboard_locked'), false);
});

test('unchecked and unchanged temperature stay visible without blocking a legal write', () => {
  const shown = presentAnalysisTurn(payload({
    outcome: 'applied',
    review: 'unchecked',
    temperature: 'unchanged',
    entries: [],
  }, { ok: true }), { locked: false, surface: 'dashboard' });
  assert.equal(shown.write, true);
  assert.deepEqual(shown.messages.map((item) => item.key), [
    'dashboard.aiTurnUnchecked',
    'dashboard.aiTurnTemperature',
  ]);
  assert.equal(zh.dashboard.aiTurnUnchecked.includes('unchecked'), false);
  assert.equal(en.dashboard.aiTurnTemperature.includes('unchanged'), false);
});

test('an unknown reason code is not copied into the user message', () => {
  const shown = presentAnalysisTurn(payload({
    outcome: 'refused',
    review: 'checked',
    entries: [{ reason: 'made_up_code', action: 'retry' }],
  }, { ok: false, reason: 'made_up_code' }), { locked: false, surface: 'screen' });
  assert.equal(shown.write, false);
  assert.deepEqual(shown.messages, [{ key: 'dashboard.aiTurnGeneric' }]);
  assert.equal(shown.messages.some((item) => item.key.includes('made_up_code')), false);
  assert.equal(zh.dashboard.aiTurnGeneric.includes('made_up_code'), false);
});

test('a refused schema names the retry sentence and an advisory write still proceeds', () => {
  const refused = presentAnalysisTurn(payload({
    outcome: 'refused',
    review: 'checked',
    entries: [{ reason: 'schema', action: 'retry' }],
  }, { ok: false, reason: 'schema' }), { locked: false, surface: 'dashboard' });
  const advisory = presentAnalysisTurn(payload({
    outcome: 'applied',
    review: 'advisory',
    entries: [],
  }, { ok: true }), { locked: false, surface: 'screen' });
  assert.equal(refused.write, false);
  assert.deepEqual(refused.messages, [{ key: 'dashboard.aiTurnSchema' }]);
  assert.equal(advisory.write, true);
  assert.deepEqual(advisory.messages, [{ key: 'dashboard.aiTurnAdvisory' }]);
});
