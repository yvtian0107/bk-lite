import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import React from 'react';
import { IntlProvider } from 'react-intl';
import rootZh from '@/locales/zh.json';
import appZh from '@/app/ops-analysis/locales/zh.json';
import type { CommittedMerge } from '@/app/ops-analysis/composedLineBar/merge';
import {
  MERGE_PICKER_SEARCH_AFTER,
  MergeChartPicker,
  scrollDashboardWidgetIntoView,
  type MergePickerAssessment,
  type MergePickerCandidate,
} from '../mergeChartPicker';

beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }),
  });
});

afterEach(cleanup);

const flattenMessages = (value: unknown, prefix = ''): Record<string, string> => {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return Object.entries(value as Record<string, unknown>).reduce<Record<string, string>>((acc, [key, child]) => {
    const id = prefix ? `${prefix}.${key}` : key;
    if (child && typeof child === 'object') Object.assign(acc, flattenMessages(child, id));
    else if (typeof child === 'string') acc[id] = child;
    return acc;
  }, {});
};

const messages = { ...flattenMessages(rootZh), ...flattenMessages(appZh) };

const committed = { initiatorId: 'a' } as CommittedMerge;

const candidate = (
  id: string,
  title: string,
  chartType: 'line' | 'bar' = 'line',
): MergePickerCandidate => ({ id, title, chartType });

const renderPicker = ({
  candidates = [candidate('b', '闭环', 'bar')],
  onAssess = vi.fn(async (): Promise<MergePickerAssessment> => ({ kind: 'ready', committed })),
  onCommit = vi.fn(),
  onLocate = vi.fn(),
  onClose = vi.fn(),
}: {
  candidates?: MergePickerCandidate[];
  onAssess?: (id: string) => Promise<MergePickerAssessment>;
  onCommit?: (committed: CommittedMerge) => void;
  onLocate?: (id: string) => void;
  onClose?: () => void;
} = {}) => {
  render(
    <IntlProvider locale="zh" messages={messages}>
      <MergeChartPicker
        open
        initiatorTitle="新建"
        candidates={candidates}
        onAssess={onAssess}
        onCommit={onCommit}
        onLocate={onLocate}
        onClose={onClose}
      />
    </IntlProvider>,
  );
  return { onAssess, onCommit, onLocate, onClose };
};

const mergeButton = () => screen.getByRole('button', { name: /合\s*并/ });

describe('MergeChartPicker', () => {
  it('does not preselect, and merges only after the row is chosen and confirmed', async () => {
    const user = userEvent.setup();
    const { onAssess, onCommit } = renderPicker();
    expect(screen.getByText('选择要与「新建」合并的图表')).toBeTruthy();
    expect(screen.getByRole('radio', { name: /闭环/ }).getAttribute('aria-checked')).toBe('false');
    expect(mergeButton()).toHaveProperty('disabled', true);
    expect(onAssess).not.toHaveBeenCalled();

    await user.click(screen.getByRole('radio', { name: /闭环/ }));
    expect(screen.getByRole('radio', { name: /闭环/ }).getAttribute('aria-checked')).toBe('true');
    expect(onAssess).toHaveBeenCalledTimes(1);
    expect(onAssess).toHaveBeenCalledWith('b');
    expect(screen.queryByRole('alert')).toBeNull();
    expect(mergeButton()).toHaveProperty('disabled', false);

    expect(onCommit).not.toHaveBeenCalled();
    await user.click(mergeButton());
    expect(onCommit).toHaveBeenCalledTimes(1);
    expect(onCommit).toHaveBeenCalledWith(committed);
  });

  it('explains an empty list and keeps merge disabled', () => {
    const { onCommit } = renderPicker({ candidates: [] });
    expect(screen.getByText('当前没有可以合并的折线图或柱状图')).toBeTruthy();
    expect(mergeButton()).toHaveProperty('disabled', true);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('shows search only when there are more than five charts and filters by title', async () => {
    const user = userEvent.setup();
    const few = Array.from({ length: MERGE_PICKER_SEARCH_AFTER }, (_, index) => (
      candidate(`id-${index}`, `图${index}`)
    ));
    const { rerender } = render(
      <IntlProvider locale="zh" messages={messages}>
        <MergeChartPicker
          open
          initiatorTitle="新建"
          candidates={few}
          onAssess={vi.fn(async () => ({ kind: 'ready', committed }))}
          onCommit={vi.fn()}
          onLocate={vi.fn()}
          onClose={vi.fn()}
        />
      </IntlProvider>,
    );
    expect(screen.queryByLabelText('搜索图表')).toBeNull();

    const many = [...few, candidate('extra', '工单闭环')];
    rerender(
      <IntlProvider locale="zh" messages={messages}>
        <MergeChartPicker
          open
          initiatorTitle="新建"
          candidates={many}
          onAssess={vi.fn(async () => ({ kind: 'ready', committed }))}
          onCommit={vi.fn()}
          onLocate={vi.fn()}
          onClose={vi.fn()}
        />
      </IntlProvider>,
    );
    expect(screen.getByLabelText('搜索图表')).toBeTruthy();
    await user.type(screen.getByLabelText('搜索图表'), '闭环');
    expect(screen.getByRole('radio', { name: /工单闭环/ })).toBeTruthy();
    expect(screen.queryByRole('radio', { name: /图0/ })).toBeNull();
  });

  it('shows a unit warning in the same dialog and still allows merge', async () => {
    const user = userEvent.setup();
    const warning = '两个图表的单位不同，数值会分到左右两个轴。';
    const { onCommit } = renderPicker({
      onAssess: vi.fn(async () => ({
        kind: 'confirm',
        messages: [warning],
        committed,
      })),
    });
    await user.click(screen.getByRole('radio', { name: /闭环/ }));
    expect(await screen.findByText(warning)).toBeTruthy();
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(mergeButton()).toHaveProperty('disabled', false);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('shows a refusal in the same dialog and does not merge', async () => {
    const user = userEvent.setup();
    const refusal = '分类轴没有能对齐的刻度，没有合并，原来的两张图保持不动。';
    const { onCommit } = renderPicker({
      onAssess: vi.fn(async () => ({ kind: 'refuse', message: refusal })),
    });
    await user.click(screen.getByRole('radio', { name: /闭环/ }));
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', refusal);
    expect(mergeButton()).toHaveProperty('disabled', true);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('cancel closes without merging', async () => {
    const user = userEvent.setup();
    const { onClose, onCommit } = renderPicker();
    await user.click(screen.getByRole('button', { name: /取\s*消/ }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('locate asks the canvas to scroll and highlight without merging or assessing', async () => {
    const user = userEvent.setup();
    const { onLocate, onCommit, onAssess } = renderPicker();
    await user.click(screen.getByRole('button', { name: /定\s*位/ }));
    expect(onLocate).toHaveBeenCalledTimes(1);
    expect(onLocate).toHaveBeenCalledWith('b');
    expect(onCommit).not.toHaveBeenCalled();
    expect(onAssess).not.toHaveBeenCalled();
    expect(screen.getByRole('radio', { name: /闭环/ }).getAttribute('aria-checked')).toBe('false');
  });

  it('waits for the alignment check and explains a failed query', async () => {
    const user = userEvent.setup();
    let resolveAssess: (value: MergePickerAssessment) => void = () => undefined;
    const onAssess = vi.fn(() => new Promise<MergePickerAssessment>((resolve) => {
      resolveAssess = resolve;
    }));
    const { onCommit } = renderPicker({ onAssess });
    await user.click(screen.getByRole('radio', { name: /闭环/ }));
    expect(await screen.findByRole('status')).toHaveProperty('textContent', '正在核对分类轴和单位');
    expect(mergeButton()).toHaveProperty('disabled', true);
    resolveAssess({ kind: 'refuse', message: '有一侧没有查到数据，没有合并，原来的两张图保持不动。' });
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(onCommit).not.toHaveBeenCalled();
  });
});

describe('scrollDashboardWidgetIntoView', () => {
  it('scrolls the widget shell into view', () => {
    const shell = document.createElement('div');
    shell.dataset.nodeKind = 'widget';
    const card = document.createElement('div');
    shell.appendChild(card);
    document.body.appendChild(shell);
    const seen: ScrollIntoViewOptions[] = [];
    shell.scrollIntoView = (options) => {
      seen.push(options as ScrollIntoViewOptions);
    };
    scrollDashboardWidgetIntoView(card);
    expect(seen).toEqual([{ block: 'center', inline: 'nearest' }]);
    shell.remove();
  });
});
