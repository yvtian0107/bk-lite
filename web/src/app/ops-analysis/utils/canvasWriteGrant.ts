/**
 * 页面只核对授权快照，不重新理解用户原话。
 * 合并和筛选同步之后，未授权且非派生的字段恢复为修改前的值。
 */

import type { CanvasFieldDiff } from './canvasWriteDiff';

export interface CanvasWriteGrant {
  grants: Array<{ target: string; fields: string[]; create?: boolean; delete?: boolean }>;
  exclude: string[];
  keep?: string[];
  values: Record<string, Record<string, unknown>>;
  requirements?: Array<{ id: string; text: string }>;
}

const DERIVED_FIELDS = new Set(['filters', 'filterValues']);

const isRecord = (value: unknown): value is Record<string, unknown> => (
  Boolean(value) && typeof value === 'object' && !Array.isArray(value)
);

const ident = (item: Record<string, unknown>) => {
  const value = item.i ?? item.id;
  return typeof value === 'string' && value ? value : '';
};

export const readCanvasWriteGrant = (value: unknown): CanvasWriteGrant | null => {
  if (!isRecord(value) || !Array.isArray(value.grants)) return null;
  const grants = value.grants.flatMap((item) => {
    if (!isRecord(item) || typeof item.target !== 'string' || !item.target) return [];
    const fields = Array.isArray(item.fields) ? item.fields.filter((field): field is string => typeof field === 'string') : [];
    return [{
      target: item.target,
      fields,
      create: item.create === true,
      delete: item.delete === true || fields.includes('removed') || fields.includes('delete'),
    }];
  });
  const exclude = Array.isArray(value.exclude)
    ? value.exclude.filter((item): item is string => typeof item === 'string' && item.length > 0)
    : [];
  const keep = Array.isArray(value.keep)
    ? value.keep.filter((item): item is string => typeof item === 'string' && item.length > 0)
    : [];
  const values = normalizeGrantValues(value.values);
  return { grants, exclude, keep, values };
};

const VALUE_FIELD_HINTS = new Set(['h', 'w', 'x', 'y', 'name', 'title', 'limit', 'model', 'color']);

const normalizeGrantValues = (raw: unknown): CanvasWriteGrant['values'] => {
  if (!isRecord(raw)) return {};
  const entries = Object.entries(raw);
  if (!entries.length) return {};
  const nested = entries.every(([, item]) => isRecord(item));
  const flat = entries.some(([key, item]) => VALUE_FIELD_HINTS.has(key) || !isRecord(item));
  if (nested && !flat) return raw as CanvasWriteGrant['values'];
  if (flat && !('*' in raw)) return { '*': raw };
  return raw as CanvasWriteGrant['values'];
};

const namesOf = (item: Record<string, unknown> | undefined) => {
  if (!item) return [];
  return [item.name, item.title].filter((value): value is string => typeof value === 'string' && value.length > 0);
};

const listedId = (tokens: string[], id: string, node?: Record<string, unknown>) => (
  tokens.includes(id) || namesOf(node).some((name) => tokens.includes(name))
);

const excludedId = (grant: CanvasWriteGrant, id: string, node?: Record<string, unknown>) => (
  listedId(grant.exclude, id, node)
);

const keptId = (grant: CanvasWriteGrant, id: string, node?: Record<string, unknown>) => (
  listedId(grant.keep || [], id, node)
);

const CANVAS_TOP_FIELDS = new Set(['otherConfig', 'refreshInterval', 'viewport', 'decorations', 'name', 'description']);

export const grantAllowsCanvasField = (grant: CanvasWriteGrant, field: string) => (
  grant.grants.some((item) => (
    (item.target === '*' || item.target === field)
    && (item.fields.includes('*') || item.fields.includes(field))
  ))
);

const grantFor = (grant: CanvasWriteGrant, id: string, node?: Record<string, unknown>, existing = Boolean(node)) => {
  const names = namesOf(node);
  const matched = grant.grants.filter((item) => {
    if (item.target === id || names.includes(item.target)) return true;
    if (item.target !== '*') return false;
    if (existing && item.create) return item.fields.some((field) => field !== '*');
    return true;
  });
  const fieldsFrom = (item: CanvasWriteGrant['grants'][number]) => (
    existing && item.create && item.target === '*'
      ? item.fields.filter((field) => field !== '*')
      : item.fields
  );
  if (!matched.length) return null;
  return {
    fields: [...new Set(matched.flatMap((item) => fieldsFrom(item)))],
    create: matched.some((item) => item.create),
    delete: matched.some((item) => item.delete),
  };
};

const allows = (entry: { fields: string[] } | null, field: string) => {
  if (!entry) return false;
  const short = field.startsWith('valueConfig.') ? field.slice('valueConfig.'.length) : field;
  if (entry.fields.includes('*') || entry.fields.includes(field) || entry.fields.includes(short)) return true;
  if (short.startsWith('dataSourceParams.')) {
    const name = short.slice('dataSourceParams.'.length);
    return entry.fields.includes('dataSourceParams') || entry.fields.includes(`dataSourceParams.${name}`);
  }
  return false;
};

const paramChangeAllowed = (grant: CanvasWriteGrant, id: string, field: string, entry: { fields: string[] } | null) => {
  if (!field.startsWith('valueConfig.dataSourceParams.')) return true;
  if (entry?.fields.includes('*')) return true;
  const name = field.slice('valueConfig.dataSourceParams.'.length);
  const values = isRecord(grant.values[id]) ? grant.values[id] : isRecord(grant.values['*']) ? grant.values['*'] : undefined;
  const named = values
    ? Object.keys(values).filter((key) => (
      key.startsWith('dataSourceParams.') || !['h', 'w', 'x', 'y', 'name', 'title', 'color', 'chartType', 'dataSource'].includes(key)
    ))
    : [];
  if (named.length) return named.includes(name) || named.includes(`dataSourceParams.${name}`);
  if (entry?.fields.includes('dataSourceParams')) return true;
  return allows(entry, field);
};

const expectedValue = (grant: CanvasWriteGrant, id: string, field: string) => {
  const item = isRecord(grant.values[id]) ? grant.values[id] : isRecord(grant.values['*']) ? grant.values['*'] : undefined;
  if (!item) return undefined;
  const short = field.startsWith('valueConfig.') ? field.slice('valueConfig.'.length) : field;
  if (short.startsWith('dataSourceParams.')) {
    const name = short.slice('dataSourceParams.'.length);
    return item[name] ?? item[short] ?? item[field];
  }
  return item[field] ?? item[short];
};

const asNumber = (value: unknown) => {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
};

const valueOk = (expected: unknown, before: unknown, after: unknown) => {
  if (isRecord(expected) && (expected.compare === 'gt' || expected.compare === 'lt')) {
    const left = asNumber(before);
    const right = asNumber(after);
    if (left == null || right == null) return false;
    return expected.compare === 'gt' ? right > left : right < left;
  }
  return after === expected;
};

const cloneNode = (item: object) => JSON.parse(JSON.stringify(item)) as Record<string, unknown>;

export const restoreCanvasByGrant = (input: {
  beforeNodes: readonly object[];
  afterNodes: readonly object[];
  diffs: CanvasFieldDiff[];
  grant: CanvasWriteGrant;
}): { ok: true; nodes: object[]; restored: CanvasFieldDiff[]; top: Record<string, unknown> } | { ok: false } => {
  const beforeById = new Map(input.beforeNodes.flatMap((item) => {
    const node = item as Record<string, unknown>;
    const id = ident(node);
    return id ? [[id, node] as const] : [];
  }));
  const next = input.afterNodes.map((item) => cloneNode(item));
  const nextById = new Map(next.flatMap((item) => {
    const id = ident(item);
    return id ? [[id, item] as const] : [];
  }));
  const restored: CanvasFieldDiff[] = [];
  const top: Record<string, unknown> = {};

  for (const diff of input.diffs) {
    if (!diff.i) {
      if (diff.kind === 'derived' || DERIVED_FIELDS.has(diff.field) || !CANVAS_TOP_FIELDS.has(diff.field)) continue;
      if (grantAllowsCanvasField(input.grant, diff.field)) {
        top[diff.field] = diff.after;
        continue;
      }
      top[diff.field] = diff.before;
      restored.push(diff);
      continue;
    }
    if (diff.kind === 'derived' || DERIVED_FIELDS.has(diff.field)) continue;
    const before = beforeById.get(diff.i);
    const excluded = excludedId(input.grant, diff.i, before);
    const kept = keptId(input.grant, diff.i, before);
    const entry = grantFor(input.grant, diff.i, before || (diff.after as Record<string, unknown> | undefined), Boolean(before));
    if (diff.field === 'created') {
      if (!excluded && entry && (entry.create || entry.fields.includes('*'))) continue;
      const index = next.findIndex((item) => ident(item) === diff.i);
      if (index >= 0) next.splice(index, 1);
      restored.push(diff);
      continue;
    }
    if (diff.field === 'removed') {
      if (!excluded && !kept && entry?.delete && before) continue;
      if (before && !nextById.has(diff.i)) {
        next.push(cloneNode(before));
        nextById.set(diff.i, next[next.length - 1]);
      }
      restored.push(diff);
      continue;
    }
    const sourceChanged = input.diffs.some((item) => (
      item.i === diff.i && (item.field === 'valueConfig.dataSource' || item.field === 'dataSource')
    ));
    const sourceAllowed = allows(entry, 'dataSource') || allows(entry, 'valueConfig.dataSource');
    if (sourceChanged && sourceAllowed && diff.field.startsWith('valueConfig.dataSourceParams.')) continue;
    const allowed = !excluded && allows(entry, diff.field) && paramChangeAllowed(input.grant, diff.i, diff.field, entry);
    const expected = expectedValue(input.grant, diff.i, diff.field);
    const valueAllowed = expected === undefined || valueOk(expected, diff.before, diff.after);
    if (allowed && valueAllowed) continue;
    const current = nextById.get(diff.i);
    if (!current || !before) return { ok: false };
    if (diff.field.startsWith('valueConfig.dataSourceParams.')) {
      const name = diff.field.slice('valueConfig.dataSourceParams.'.length);
      const config = isRecord(current.valueConfig) ? { ...current.valueConfig } : {};
      const baseline = isRecord(before.valueConfig) && Array.isArray(before.valueConfig.dataSourceParams)
        ? before.valueConfig.dataSourceParams as Array<Record<string, unknown>>
        : [];
      const currentParams = Array.isArray(config.dataSourceParams) ? [...config.dataSourceParams as Array<Record<string, unknown>>] : [];
      const baselineParam = baseline.find((item) => item?.name === name);
      const index = currentParams.findIndex((item) => item?.name === name);
      if (baselineParam) {
        if (index >= 0) currentParams[index] = { ...currentParams[index], ...baselineParam };
        else currentParams.push({ ...baselineParam });
      } else if (index >= 0) {
        currentParams.splice(index, 1);
      }
      config.dataSourceParams = currentParams;
      current.valueConfig = config;
    } else if (diff.field.startsWith('valueConfig.')) {
      const key = diff.field.slice('valueConfig.'.length);
      const config = isRecord(current.valueConfig) ? { ...current.valueConfig } : {};
      const baseline = isRecord(before.valueConfig) ? before.valueConfig : {};
      if (key in baseline) config[key] = baseline[key];
      else delete config[key];
      current.valueConfig = config;
    } else if (diff.field in before) {
      current[diff.field] = before[diff.field];
    } else {
      delete current[diff.field];
    }
    restored.push(diff);
  }

  return { ok: true, nodes: next, restored, top };
};
