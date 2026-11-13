import React from 'react';
import { Volume2 } from 'lucide-react';

interface NativeAudioPillProps {
  enabled: boolean;
  onChange: (enabled: boolean) => void;
}

export const NativeAudioPill: React.FC<NativeAudioPillProps> = ({ enabled, onChange }) => {
  return (
    <button
      type="button"
      onClick={() => onChange(!enabled)}
      aria-label="Native audio"
      aria-pressed={enabled}
      className={`h-8 px-2.5 rounded-pill text-xs font-medium border transition-colors flex items-center gap-1.5 select-none ${
        enabled
          ? 'border-accent-focus/40 bg-accent-focus/15 text-accent-focus'
          : 'border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary'
      }`}
    >
      <Volume2 className="w-3.5 h-3.5" />
      <span>{enabled ? 'On' : 'Off'}</span>
    </button>
  );
};
