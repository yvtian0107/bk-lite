/**
 * 画布写入身份。任务序号、提案编号、修订号和会话代次分开核对。
 * 本地回合代号在用户发出新请求或停止生成时加一，用来拒绝上一轮迟到结果。
 */

export interface AnalysisWriteIdentity {
  taskSeq?: number;
  proposalId?: string;
  baseRevision?: number;
  sessionEpoch?: string;
}

export interface CanvasIdentitySnapshot {
  canvasRevision: number;
  sessionEpoch: string;
  localTurn: number;
  acceptedTaskSeq: number;
}

let localTurn = 0;

export const bumpAnalysisTurn = () => {
  localTurn += 1;
  return localTurn;
};

export const currentAnalysisTurn = () => localTurn;

export const resetAnalysisTurnForTests = () => {
  localTurn = 0;
};

const newEpoch = () => (
  typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `epoch-${Date.now()}-${Math.random().toString(16).slice(2)}`
);

export const createCanvasIdentity = () => {
  let sessionEpoch = newEpoch();
  let canvasRevision = 0;
  let acceptedTaskSeq = 0;
  const appliedProposalIds = new Set<string>();
  let revisionArmed = false;

  return {
    snapshot(): CanvasIdentitySnapshot {
      return {
        canvasRevision,
        sessionEpoch,
        localTurn,
        acceptedTaskSeq,
      };
    },
    armRevision() {
      revisionArmed = true;
    },
    bumpRevision() {
      if (!revisionArmed) {
        revisionArmed = true;
        return;
      }
      canvasRevision += 1;
    },
    remount() {
      sessionEpoch = newEpoch();
      canvasRevision = 0;
      acceptedTaskSeq = 0;
      appliedProposalIds.clear();
      revisionArmed = false;
      bumpAnalysisTurn();
    },
    readIdentity(value: Record<string, unknown> | null | undefined): AnalysisWriteIdentity {
      if (!value) return {};
      return {
        taskSeq: typeof value.taskSeq === 'number' && Number.isFinite(value.taskSeq) ? value.taskSeq : undefined,
        proposalId: typeof value.proposalId === 'string' && value.proposalId ? value.proposalId : undefined,
        baseRevision: typeof value.baseRevision === 'number' && Number.isFinite(value.baseRevision)
          ? value.baseRevision
          : undefined,
        sessionEpoch: typeof value.sessionEpoch === 'string' && value.sessionEpoch ? value.sessionEpoch : undefined,
      };
    },
    accept(identity: AnalysisWriteIdentity, startedTurn: number) {
      if (
        identity.taskSeq == null
        || !identity.proposalId
        || identity.baseRevision == null
        || !identity.sessionEpoch
      ) {
        return false;
      }
      if (startedTurn !== localTurn) return false;
      if (identity.sessionEpoch !== sessionEpoch) return false;
      if (identity.baseRevision !== canvasRevision) return false;
      if (identity.taskSeq < acceptedTaskSeq) return false;
      if (appliedProposalIds.has(identity.proposalId)) return false;
      return true;
    },
    markApplied(identity: AnalysisWriteIdentity) {
      if (identity.proposalId) appliedProposalIds.add(identity.proposalId);
      if (identity.taskSeq != null && identity.taskSeq > acceptedTaskSeq) {
        acceptedTaskSeq = identity.taskSeq;
      }
    },
  };
};

export type CanvasIdentity = ReturnType<typeof createCanvasIdentity>;
