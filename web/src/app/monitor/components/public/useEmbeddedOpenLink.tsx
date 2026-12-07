'use client';

import React, { useEffect } from 'react';
import { Button } from 'antd';

export function EmbeddedOpenLink({
  href,
  label,
}: {
  href: string;
  label: string;
}) {
  if (!href) return null;
  return (
    <Button type="link" href={href} target="_blank" rel="noopener noreferrer">
      {label}
    </Button>
  );
}

/** Puts the new-tab link on the host toolbar when a callback is provided. */
export function useEmbeddedOpenAction({
  href,
  label,
  hide,
  onHeaderAction,
}: {
  href: string;
  label: string;
  hide?: boolean;
  onHeaderAction?: (action: React.ReactNode) => void;
}): React.ReactNode {
  useEffect(() => {
    if (!onHeaderAction) return undefined;
    if (hide || !href) {
      onHeaderAction(null);
      return undefined;
    }
    onHeaderAction(<EmbeddedOpenLink href={href} label={label} />);
    return () => {
      onHeaderAction(null);
    };
  }, [hide, href, label, onHeaderAction]);

  if (hide || onHeaderAction || !href) return null;
  return (
    <div className="flex shrink-0 justify-end">
      <EmbeddedOpenLink href={href} label={label} />
    </div>
  );
}
