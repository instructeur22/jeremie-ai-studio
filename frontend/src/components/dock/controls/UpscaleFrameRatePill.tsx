import React, { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Check, Film } from 'lucide-react';

interface UpscaleFrameRatePillProps {
  frameRate: string;
  options?: string[];
  onChange: (fps: string) => void;
}

const DEFAULT_FPS_OPTIONS = ['Same as source', '24fps', '30fps', '60fps'];

export const UpscaleFrameRatePill: React.FC<UpscaleFrameRatePillProps> = ({
  frameRate,
  options,
  onChange,
}) => {
  const [open, setOpen] = useState(false);
  const availableOptions = options && options.length > 0 ? options : DEFAULT_FPS_OPTIONS;

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={`Cadence d'images ${frameRate}`}
          className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
        >
          <Film className="w-3.5 h-3.5 text-content-muted" />
          <span>{frameRate || 'Same as source'}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="center"
          sideOffset={8}
          className="z-50 min-w-[140px] p-1.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-1 focus:outline-none"
        >
          <div className="px-2 py-1 text-[10px] font-semibold text-content-muted uppercase tracking-wider">
            Cadence
          </div>
          {availableOptions.map((opt) => (
            <button
              key={opt}
              type="button"
              aria-pressed={frameRate === opt}
              onClick={() => {
                onChange(opt);
                setOpen(false);
              }}
              className={`px-2.5 py-1.5 rounded-lg text-left text-xs font-medium transition-colors flex items-center justify-between ${
                frameRate === opt
                  ? 'bg-accent text-content-on-accent'
                  : 'text-content-secondary hover:bg-surface-hover hover:text-content-primary'
              }`}
            >
              <span>{opt}</span>
              {frameRate === opt && <Check className="w-3.5 h-3.5" />}
            </button>
          ))}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
