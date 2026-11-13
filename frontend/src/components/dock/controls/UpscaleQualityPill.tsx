import React from 'react';
import { Sparkles } from 'lucide-react';

interface UpscaleQualityPillProps {
  quality: string;
  onChange: (quality: string) => void;
}

export const UpscaleQualityPill: React.FC<UpscaleQualityPillProps> = ({ quality, onChange }) => {
  const handleClick = () => {
    onChange(quality === 'Fast' ? 'Precise' : 'Fast');
  };

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={`Upscale quality: ${quality || 'Fast'}`}
      className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
    >
      <Sparkles className="w-3.5 h-3.5 text-content-muted" />
      <span>{quality || 'Fast'}</span>
    </button>
  );
};
