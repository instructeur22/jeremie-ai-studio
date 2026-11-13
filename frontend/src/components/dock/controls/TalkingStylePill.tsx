import React from 'react';
import { MessageSquareText } from 'lucide-react';

interface TalkingStylePillProps {
  style: string;
  onChange: (style: string) => void;
}

export const TalkingStylePill: React.FC<TalkingStylePillProps> = ({ style, onChange }) => {
  const handleClick = () => {
    onChange(style === 'Stable' ? 'Expressive' : 'Stable');
  };

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={`Talking style: ${style || 'Stable'}`}
      className="h-8 px-2.5 rounded-pill text-xs font-medium border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center gap-1.5 transition-colors select-none"
    >
      <MessageSquareText className="w-3.5 h-3.5 text-content-muted" />
      <span>{style || 'Stable'}</span>
    </button>
  );
};
