import React from 'react';
import { Star } from 'lucide-react';

interface FavoriteFilterToggleProps {
  active: boolean;
  onToggle: () => void;
}

export const FavoriteFilterToggle: React.FC<FavoriteFilterToggleProps> = ({ active, onToggle }) => {
  return (
    <div className="flex items-center gap-2 sm:gap-3 shrink-0 whitespace-nowrap">
      <button
        type="button"
        aria-label="Filtrer par favoris"
        aria-pressed={active}
        onClick={onToggle}
        className={`w-9 h-9 rounded-full border transition-colors flex items-center justify-center shrink-0 ${
          active
            ? 'bg-amber-500/15 border-amber-400/50 text-amber-500 shadow-sm'
            : 'bg-surface-card border-border-subtle text-content-secondary hover:text-content-primary hover:bg-surface-hover'
        }`}
      >
        <Star className={`w-4 h-4 ${active ? 'fill-amber-500 text-amber-500' : ''}`} />
      </button>
      <h1 className="text-base sm:text-xl font-semibold text-content-primary tracking-tight whitespace-nowrap">
        Image & Video
      </h1>
    </div>
  );
};
