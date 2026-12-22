import assert from 'node:assert/strict';
import test from 'node:test';

import {
  bumpAnalysisTurn,
  createCanvasIdentity,
  currentAnalysisTurn,
  resetAnalysisTurnForTests,
} from '../analysisWriteIdentity';

const identity = {
  taskSeq: 1,
  proposalId: 'proposal-1',
  baseRevision: 0,
  sessionEpoch: '',
};

test('missing identity fields refuse the write', () => {
  resetAnalysisTurnForTests();
  const canvas = createCanvasIdentity();
  canvas.armRevision();
  assert.equal(canvas.accept({ proposalId: 'proposal-1' }, currentAnalysisTurn()), false);
});

test('a matching identity writes once even if the tool call id changes', () => {
  resetAnalysisTurnForTests();
  const canvas = createCanvasIdentity();
  canvas.armRevision();
  const current = { ...identity, sessionEpoch: canvas.snapshot().sessionEpoch };
  const turn = currentAnalysisTurn();
  assert.equal(canvas.accept(current, turn), true);
  canvas.markApplied(current);
  assert.equal(canvas.accept(current, turn), false);
});

test('a later user edit refuses the old base revision', () => {
  resetAnalysisTurnForTests();
  const canvas = createCanvasIdentity();
  canvas.armRevision();
  const current = { ...identity, sessionEpoch: canvas.snapshot().sessionEpoch };
  canvas.bumpRevision();
  assert.equal(canvas.accept(current, currentAnalysisTurn()), false);
});

test('stopping generation after the result entered validation refuses the late write', () => {
  resetAnalysisTurnForTests();
  const canvas = createCanvasIdentity();
  canvas.armRevision();
  const started = bumpAnalysisTurn();
  const current = { ...identity, sessionEpoch: canvas.snapshot().sessionEpoch };
  assert.equal(canvas.accept(current, started), true);
  bumpAnalysisTurn();
  assert.equal(canvas.accept(current, started), false);
});

test('a remounted editor refuses the previous session epoch', () => {
  resetAnalysisTurnForTests();
  const canvas = createCanvasIdentity();
  canvas.armRevision();
  const current = { ...identity, sessionEpoch: canvas.snapshot().sessionEpoch };
  canvas.remount();
  canvas.armRevision();
  assert.equal(canvas.accept(current, currentAnalysisTurn()), false);
});

test('the next request on the same task can apply a new proposal', () => {
  resetAnalysisTurnForTests();
  const canvas = createCanvasIdentity();
  canvas.armRevision();
  const first = { ...identity, sessionEpoch: canvas.snapshot().sessionEpoch };
  canvas.markApplied(first);
  canvas.bumpRevision();
  const nextTurn = bumpAnalysisTurn();
  const second = {
    taskSeq: 1,
    proposalId: 'proposal-2',
    baseRevision: canvas.snapshot().canvasRevision,
    sessionEpoch: canvas.snapshot().sessionEpoch,
  };
  assert.equal(canvas.accept(second, nextTurn), true);
});
