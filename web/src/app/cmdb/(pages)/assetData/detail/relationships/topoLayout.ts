export const TOPO_HORIZONTAL_GAP = 400;

export function resolveTopoLevelX(
  isSrc: boolean,
  level: number,
  gap: number = TOPO_HORIZONTAL_GAP,
): number {
  if (level <= 1) {
    return 0;
  }
  const sign = isSrc ? 1 : -1;
  return sign * gap * (level - 1);
}

export function resolveTopoChildPosition(
  isSrc: boolean,
  parentX: number,
  y: number,
  gap: number = TOPO_HORIZONTAL_GAP,
): { x: number; y: number } {
  return {
    x: parentX + (isSrc ? gap : -gap),
    y,
  };
}

export function resolveTopoExpandButtons(input: {
  currentLevel: number;
  isSrc: boolean;
  hasSrc: boolean;
  hasDst: boolean;
  hasChildren: boolean;
  hasMore: boolean;
}): { hasLeftBtn: boolean; hasRightBtn: boolean } {
  const { currentLevel, isSrc, hasSrc, hasDst, hasChildren, hasMore } = input;
  if (currentLevel === 1) {
    return {
      hasLeftBtn: hasDst || hasMore,
      hasRightBtn: hasSrc,
    };
  }
  if (isSrc) {
    return {
      hasLeftBtn: false,
      hasRightBtn: hasChildren || hasMore,
    };
  }
  return {
    hasLeftBtn: hasChildren || hasMore,
    hasRightBtn: false,
  };
}

export function topoExpandButtonMatchesSide(
  buttonName: string | null,
  isSrc: boolean,
): boolean {
  if (buttonName === 'expandBtnL') {
    return !isSrc;
  }
  if (buttonName === 'expandBtnR') {
    return isSrc;
  }
  return false;
}

export function resolveTopoExpandAnchors(isSrc: boolean): {
  sourceAnchor: { name: 'left' | 'right'; args: { dx?: number; dy?: number } };
  targetAnchor: { name: 'left' | 'right'; args: { dx?: number; dy?: number } };
} {
  if (isSrc) {
    return {
      sourceAnchor: { name: 'right', args: { dx: 7 } },
      targetAnchor: { name: 'right', args: { dx: 7, dy: -10 } },
    };
  }
  return {
    sourceAnchor: { name: 'left', args: { dy: 7 } },
    targetAnchor: { name: 'left', args: { dy: -10 } },
  };
}
