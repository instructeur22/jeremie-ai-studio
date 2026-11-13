import React, { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Clock, Sparkles } from 'lucide-react';

export type DurationConfig =
  | string[]
  | { min: number; max: number; type: 'range' | 'discrete'; options?: string[] };

interface DurationControlPillProps {
  value: string;
  config?: DurationConfig;
  onChange: (duration: string) => void;
}

export const DurationControlPill: React.FC<DurationControlPillProps> = ({
  value,
  config = ['5s', '10s'],
  onChange,
}) => {
  const [open, setOpen] = useState(false);

  const isRange =
    typeof config === 'object' && !Array.isArray(config) && config.type === 'range';

  const rangeMin = isRange ? config.min : 4;
  const rangeMax = isRange ? config.max : 30;

  let discreteOptions: string[];
  if (Array.isArray(config)) {
    discreteOptions = [...config];
  } else if (config.options && config.options.length > 0) {
    discreteOptions = [...config.options];
  } else if (config.min !== undefined && config.max !== undefined) {
    const step = config.max - config.min >= 10 ? 5 : 1;
    const opts: string[] = [];
    for (let s = config.min; s <= config.max; s += step) {
      opts.push(`${s}s`);
    }
    if (!opts.includes(`${config.max}s`)) {
      opts.push(`${config.max}s`);
    }
    discreteOptions = opts;
  } else {
    discreteOptions = ['5s', '10s', '15s'];
  }

  if (!discreteOptions.some((o) => o.toLowerCase() === 'auto')) {
    discreteOptions.push('Auto');
  }

  const isAuto = value?.toLowerCase() === 'auto';
  const displayLabel = isAuto ? 'Auto (Scénarisé)' : (value || '5s');
  const numericValue = parseInt(value, 10) || rangeMin;

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={`Durée ${displayLabel}`}
          className={`h-8 px-2.5 rounded-pill text-xs font-medium border flex items-center gap-1.5 transition-colors select-none ${
            isAuto
              ? 'bg-accent-focus/15 border-accent-focus/40 text-accent-focus font-semibold'
              : 'border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary'
          }`}
        >
          <Clock className={`w-3.5 h-3.5 ${isAuto ? 'text-accent-focus' : 'text-content-muted'}`} />
          <span>{displayLabel}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="center"
          sideOffset={8}
          className="z-50 min-w-[160px] p-2.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-2 focus:outline-none"
        >
          <div className="flex items-center justify-between text-[10px] font-semibold text-content-muted uppercase tracking-wider">
            <span>Durée</span>
            <span className="text-content-primary">{displayLabel}</span>
          </div>

          {isRange ? (
            <div className="flex flex-col gap-1.5 pt-1">
              <input
                type="range"
                role="slider"
                aria-label="Durée en secondes"
                min={rangeMin}
                max={rangeMax}
                value={numericValue}
                onChange={(e) => onChange(`${e.target.value}s`)}
                className="w-full accent-accent-focus cursor-pointer"
              />
              <div className="flex justify-between text-[10px] text-content-muted">
                <span>{rangeMin}s</span>
                <span>{rangeMax}s</span>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {discreteOptions.map((opt) => {
                const isSelected = value?.toLowerCase() === opt.toLowerCase();
                const isOptionAuto = opt.toLowerCase() === 'auto';
                return (
                  <button
                    key={opt}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => {
                      onChange(isOptionAuto ? 'auto' : opt);
                      setOpen(false);
                    }}
                    className={`px-2 py-1 rounded-md text-xs font-medium transition-colors inline-flex items-center gap-1 ${
                      isSelected
                        ? 'bg-accent text-content-on-accent font-bold'
                        : isOptionAuto
                        ? 'bg-accent-focus/15 text-accent-focus hover:bg-accent-focus/25 font-semibold border border-accent-focus/30'
                        : 'bg-surface-sunken text-content-secondary hover:bg-surface-hover hover:text-content-primary'
                    }`}
                  >
                    {isOptionAuto ? (
                      <>
                        <Sparkles className="w-3 h-3" />
                        <span>Auto (Scénarisé)</span>
                      </>
                    ) : opt}
                  </button>
                );
              })}
            </div>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
