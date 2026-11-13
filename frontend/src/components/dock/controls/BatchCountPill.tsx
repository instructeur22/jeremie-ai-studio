import React from 'react';
import { Layers } from 'lucide-react';

interface BatchCountPillProps {
  count: number;
  onChange: (count: number) => void;
}

export const BatchCountPill: React.FC<BatchCountPillProps> = ({ count, onChange }) => {
  const handleClick = () => {
    const next = count >= 4 ? 1 : count + 1;
    onChange(next);
  };

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={`Batch count: ${count}`}
      className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
    >
      <Layers className="w-3.5 h-3.5 text-content-muted" />
      <span>{count}</span>
    </button>
  );
};
