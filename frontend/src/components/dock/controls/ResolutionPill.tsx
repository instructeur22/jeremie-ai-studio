import React, { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Check, Scaling } from 'lucide-react';

interface ResolutionPillProps {
  value: string;
  options?: string[];
  onChange: (resolution: string) => void;
}

const DEFAULT_RESOLUTIONS = ['720p', '1080p', '4K'];

export const ResolutionPill: React.FC<ResolutionPillProps> = ({
  value,
  options = DEFAULT_RESOLUTIONS,
  onChange,
}) => {
  const [open, setOpen] = useState(false);
  const items = options.length > 0 ? options : DEFAULT_RESOLUTIONS;

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={`Résolution ${value}`}
          className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
        >
          <Scaling className="w-3.5 h-3.5 text-content-muted" />
          <span>{value || '720p'}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="center"
          sideOffset={8}
          className="z-50 min-w-[120px] p-1.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-1 focus:outline-none"
        >
          <div className="px-2 py-1 text-[10px] font-semibold text-content-muted uppercase tracking-wider">
            Définition
          </div>
          {items.map((res) => (
            <button
              key={res}
              type="button"
              aria-pressed={value === res}
              onClick={() => {
                onChange(res);
                setOpen(false);
              }}
              className={`px-2.5 py-1.5 rounded-lg text-left text-xs font-medium transition-colors flex items-center justify-between ${
                value === res
                  ? 'bg-accent text-content-on-accent'
                  : 'text-content-secondary hover:bg-surface-hover hover:text-content-primary'
              }`}
            >
              <span>{res}</span>
              {value === res && <Check className="w-3.5 h-3.5" />}
            </button>
          ))}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
