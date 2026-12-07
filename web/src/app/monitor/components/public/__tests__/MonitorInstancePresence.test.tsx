import React from 'react';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const apis = vi.hoisted(() => ({
  lookupInstance: vi.fn(async () => ({
    monitor_object: { id: 11 },
    instance: { instance_id: 'mon-1' },
  })),
}));

const translate = vi.hoisted(() => (key: string) => key);

vi.mock('@/utils/i18n', () => ({
  useTranslation: () => ({ t: translate }),
}));

vi.mock('@/app/monitor/api', () => ({
  default: () => ({
    lookupInstance: (...args: unknown[]) => apis.lookupInstance(...args),
  }),
}));

vi.mock('@/utils/request', () => ({
  HandledRequestError: class HandledRequestError extends Error {
    status?: number;

    constructor(message: string, context: { status?: number } = {}) {
      super(message);
      this.name = 'HandledRequestError';
      this.status = context.status;
    }
  },
}));

import { HandledRequestError } from '@/utils/request';
import MonitorInstancePresence from '../MonitorInstancePresence';

afterEach(() => {
  cleanup();
  apis.lookupInstance.mockReset();
  apis.lookupInstance.mockResolvedValue({
    monitor_object: { id: 11 },
    instance: { instance_id: 'mon-1' },
  });
});

describe('MonitorInstancePresence', () => {
  it('renders children when the instance exists', async () => {
    render(
      <MonitorInstancePresence instanceId="mon-1">
        <div>alert-table</div>
      </MonitorInstancePresence>,
    );
    expect(await screen.findByText('alert-table')).toBeTruthy();
  });

  it('renders children immediately when no instance id is present', () => {
    render(
      <MonitorInstancePresence instanceId="">
        <div>directory</div>
      </MonitorInstancePresence>,
    );
    expect(screen.getByText('directory')).toBeTruthy();
    expect(apis.lookupInstance).not.toHaveBeenCalled();
  });

  it('shows the not-found copy when lookup returns no instance', async () => {
    apis.lookupInstance.mockResolvedValueOnce(null);
    render(
      <MonitorInstancePresence instanceId="gone">
        <div>alert-table</div>
      </MonitorInstancePresence>,
    );
    expect(await screen.findByText('monitor.views.publicWidgetNotFound')).toBeTruthy();
    expect(screen.queryByText('alert-table')).toBeNull();
  });

  it('shows no permission on 403 and not-found on other failures', async () => {
    apis.lookupInstance.mockRejectedValueOnce(new HandledRequestError('denied', { status: 403 }));
    const { unmount } = render(
      <MonitorInstancePresence instanceId="secret">
        <div>alert-table</div>
      </MonitorInstancePresence>,
    );
    expect(await screen.findByText('common.noAuth')).toBeTruthy();
    unmount();

    apis.lookupInstance.mockRejectedValueOnce(new HandledRequestError('missing', { status: 404 }));
    render(
      <MonitorInstancePresence instanceId="missing">
        <div>alert-table</div>
      </MonitorInstancePresence>,
    );
    await waitFor(() => {
      expect(screen.getByText('monitor.views.publicWidgetNotFound')).toBeTruthy();
    });
  });
});
