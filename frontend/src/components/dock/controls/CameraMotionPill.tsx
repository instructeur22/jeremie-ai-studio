import React, { useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Video, Check } from 'lucide-react';

export interface CameraMotionOption {
  id: string;
  label: string;
  promptHint: string;
}

const CAMERA_MOTION_OPTIONS: CameraMotionOption[] = [
  { id: 'static', label: 'Fixe', promptHint: '' },
  { id: 'dolly-in', label: 'Travelling avant', promptHint: 'smooth dolly-in camera movement' },
  { id: 'dolly-out', label: 'Travelling arrière', promptHint: 'smooth dolly-out camera pull-back' },
  { id: 'pan-left', label: 'Pan gauche', promptHint: 'cinematic pan left camera movement' },
  { id: 'pan-right', label: 'Pan droite', promptHint: 'cinematic pan right camera movement' },
  { id: 'tilt-up', label: 'Tilt haut', promptHint: 'vertical tilt up camera movement' },
  { id: 'orbit', label: 'Orbite 360°', promptHint: 'orbital tracking shot around subject' },
  { id: 'handheld', label: 'Épaule cinéma', promptHint: 'subtle organic handheld 35mm camera motion' },
];

export interface CameraMotionPillProps {
  value?: string;
  onChange: (motionId: string) => void;
}

export const CameraMotionPill: React.FC<CameraMotionPillProps> = ({
  value = 'static',
  onChange,
}) => {
  const [open, setOpen] = useState(false);
  const current =
    CAMERA_MOTION_OPTIONS.find((opt) => opt.id === value) || CAMERA_MOTION_OPTIONS[0];

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          data-testid="camera-motion-pill"
          aria-label={`Mouvement caméra : ${current.label}`}
          className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
        >
          <Video className="w-3.5 h-3.5" />
          <span>{current.label}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="center"
          sideOffset={8}
          className="z-50 min-w-[170px] p-1.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-0.5 focus:outline-none"
        >
          <div className="px-3 py-1.5 text-[11px] font-medium text-content-muted">
            Mouvement de caméra
          </div>
          {CAMERA_MOTION_OPTIONS.map((opt) => {
            const isSelected = opt.id === current.id;
            return (
              <button
                key={opt.id}
                type="button"
                aria-pressed={isSelected}
                data-testid={`camera-motion-opt-${opt.id}`}
                onClick={() => {
                  onChange(opt.id);
                  setOpen(false);
                }}
                className={`px-3 py-2 rounded-xl text-left text-xs font-medium transition-colors flex items-center justify-between gap-3 ${
                  isSelected
                    ? 'bg-surface-selected text-content-primary'
                    : 'text-content-primary hover:bg-surface-hover'
                }`}
              >
                <span>{opt.label}</span>
                {isSelected && <Check className="w-3.5 h-3.5" />}
              </button>
            );
          })}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
