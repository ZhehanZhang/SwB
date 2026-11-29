'use client';

import { PopoverContent, PopoverTrigger } from 'fumadocs-ui/components/ui/popover';
import { ChevronDown } from 'lucide-react';
import type { ComponentProps, CSSProperties } from 'react';

export const headerIconButton = 'grid size-9 shrink-0 place-items-center rounded-md p-1.5 text-fd-muted-foreground transition-colors duration-100 hover:bg-fd-muted hover:text-fd-foreground data-[state=open]:bg-fd-accent max-sm:size-10 max-sm:p-2.5 max-sm:[&>svg]:size-5!';
export const headerDesktopControlPadding = 'lg:ps-1.75 lg:pe-1.25';
export const headerVersionButton = `col-start-2 row-start-1 text-sm font-medium tabular-nums max-sm:w-[3.625rem] max-sm:justify-items-stretch sm:w-auto ${headerDesktopControlPadding}`;

export function HeaderVersionLabel({ version }: { version: string }) {
  const width = 43 + Math.max(0, version.length - 3) * 9;
  return (
    <span className="flex items-center gap-1 max-sm:min-w-0 max-sm:justify-between max-sm:gap-0.5 sm:w-(--swb-version-label-width) sm:justify-center lg:w-[calc(var(--swb-version-label-width)+7px)] lg:justify-end"
      style={{ '--swb-version-label-width': `${width}px` } as CSSProperties}>
      <span className="max-sm:truncate">{version}</span>
      <ChevronDown className="size-3.5 shrink-0 max-sm:[&>path]:origin-center max-sm:[&>path]:scale-110" aria-hidden="true" />
    </span>
  );
}

export function HeaderControl({ className = '', ...props }: ComponentProps<typeof PopoverTrigger>) {
  return <PopoverTrigger type="button" className={`${headerIconButton} ${className}`} {...props} />;
}

export function HeaderPopover({ className = '', ...props }: ComponentProps<typeof PopoverContent>) {
  return (
    <PopoverContent align="end" collisionPadding={20}
      className={`max-w-[calc(100vw-2.5rem)] bg-fd-popover motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none ${className}`} {...props} />
  );
}
