import React, { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Check, Maximize2 } from 'lucide-react';

interface UpscaleScalePillProps {
  scale: string;
  onChange: (scale: string) => void;
}

const SCALE_OPTIONS = ['1.25x', '2x', '4x'];

export const UpscaleScalePill: React.FC<UpscaleScalePillProps> = ({ scale, onChange }) => {
  const [open, setOpen] = useState(false);

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={`Échelle d'agrandissement ${scale}`}
          className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
        >
          <Maximize2 className="w-3.5 h-3.5 text-content-muted" />
          <span>{scale || '2x'}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="center"
          sideOffset={8}
          className="z-50 min-w-[110px] p-1.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-1 focus:outline-none"
        >
          <div className="px-2 py-1 text-[10px] font-semibold text-content-muted uppercase tracking-wider">
            Échelle
          </div>
          {SCALE_OPTIONS.map((opt) => (
            <button
              key={opt}
              type="button"
              aria-pressed={scale === opt}
              onClick={() => {
                onChange(opt);
                setOpen(false);
              }}
              className={`px-2.5 py-1.5 rounded-lg text-left text-xs font-medium transition-colors flex items-center justify-between ${
                scale === opt ? 'bg-accent text-content-on-accent' : 'text-content-secondary hover:bg-surface-hover hover:text-content-primary'
              }`}
            >
              <span>{opt}</span>
              {scale === opt && <Check className="w-3.5 h-3.5" />}
            </button>
          ))}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
