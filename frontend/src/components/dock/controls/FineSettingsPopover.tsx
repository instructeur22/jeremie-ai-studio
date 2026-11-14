import React, { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { SlidersHorizontal } from 'lucide-react';

interface FineSettingsPopoverProps {
  negativePrompt?: string;
  onNegativePromptChange?: (val: string) => void;
  steps?: number;
  onStepsChange?: (val: number) => void;
  guidanceScale?: number;
  onGuidanceScaleChange?: (val: number) => void;
  frameRate?: string;
  frameRateOptions?: string[];
  onFrameRateChange?: (fps: string) => void;
}

const DEFAULT_VIDEO_FPS_OPTIONS = ['Same as source', '24fps', '48fps', '60fps'];

export const FineSettingsPopover: React.FC<FineSettingsPopoverProps> = ({
  negativePrompt = '',
  onNegativePromptChange,
  steps = 25,
  onStepsChange,
  guidanceScale = 7.5,
  onGuidanceScaleChange,
  frameRate = '48fps',
  frameRateOptions,
  onFrameRateChange,
}) => {
  const [open, setOpen] = useState(false);
  const clampedSteps = Math.max(8, Math.min(50, Number.isFinite(steps) ? Math.round(steps) : 25));

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label="Réglages fins"
          className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
        >
          <SlidersHorizontal className="w-3.5 h-3.5 text-content-muted" />
          <span className="hidden sm:inline">{onStepsChange ? `Experts · ${clampedSteps}` : 'Experts'}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="end"
          sideOffset={8}
          className="z-50 w-72 p-3.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-3 focus:outline-none"
        >
          <div className="flex items-center justify-between pb-1 border-b border-border-subtle">
            <span className="font-semibold text-content-primary">Paramètres experts</span>
            <span className="text-[10px] text-content-muted">Fine tuning</span>
          </div>

          {onNegativePromptChange && (
            <div className="flex flex-col gap-1">
              <label htmlFor="fine-settings-negative-prompt" className="text-[11px] font-medium text-content-secondary">
                Prompt négatif
              </label>
              <textarea
                id="fine-settings-negative-prompt"
                aria-label="Prompt négatif"
                rows={2}
                value={negativePrompt}
                onChange={(e) => onNegativePromptChange(e.target.value)}
                placeholder="Éléments indésirables (flou, déformation...)"
                className="w-full px-2 py-1.5 rounded-lg bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted resize-none focus:outline-none focus:ring-1 focus:ring-accent-focus"
              />
            </div>
          )}

          {onStepsChange && (
            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px] text-content-secondary">Étapes (Steps : {clampedSteps})</span>
              <input
                type="range"
                aria-label={`Étapes : ${clampedSteps}`}
                min={8}
                max={50}
                value={clampedSteps}
                onChange={(e) => onStepsChange(Number(e.target.value))}
                className="w-32 accent-accent-focus cursor-pointer"
              />
            </div>
          )}

          {onGuidanceScaleChange && (
            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px] text-content-secondary">CFG Scale ({guidanceScale})</span>
              <input
                type="range"
                aria-label={`CFG Scale : ${guidanceScale}`}
                min={1}
                max={20}
                step={0.5}
                value={guidanceScale}
                onChange={(e) => onGuidanceScaleChange(Number(e.target.value))}
                className="w-32 accent-accent-focus cursor-pointer"
              />
            </div>
          )}

          {onFrameRateChange && (
            <div className="flex flex-col gap-1.5">
              <span className="text-[11px] font-medium text-content-secondary">Fluidité vidéo (FPS)</span>
              <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Fluidité vidéo">
                {(frameRateOptions && frameRateOptions.length > 0
                  ? frameRateOptions
                  : DEFAULT_VIDEO_FPS_OPTIONS
                ).map((fps) => (
                  <button
                    key={fps}
                    type="button"
                    aria-label={fps}
                    aria-pressed={frameRate === fps}
                    title={fps === 'Same as source' ? 'Conserver la cadence native sans interpolation' : fps}
                    onClick={() => onFrameRateChange(fps)}
                    className={`px-2 py-1 rounded-lg text-[11px] font-medium border transition-colors ${
                      frameRate === fps
                        ? 'bg-accent text-content-on-accent border-accent'
                        : 'bg-surface-sunken text-content-secondary border-border-subtle hover:bg-surface-hover hover:text-content-primary'
                    }`}
                  >
                    {fps === 'Same as source' ? 'Natif' : fps}
                  </button>
                ))}
              </div>
            </div>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
