import React from 'react';
import { Camera, Film, Search, X } from 'lucide-react';

interface SearchAndFilterBarProps {
  searchValue: string; onSearchChange: (value: string) => void;
  activePills: string[]; onTogglePill: (pill: string) => void;
}

const PILLS: Array<{ id: string; label: string; icon?: React.ElementType }> = [
  { id: 'image', label: '+ Image' },
  { id: 'video', label: '+ Video' },
  { id: 'lip_sync', label: '+ Lip sync' },
  { id: 'upscale', label: '+ Upscale' },
  { id: 'chained-series', label: 'Séries Chaînées', icon: Film },
  { id: 'angle-matrix', label: '4 Angles', icon: Camera },
];

export const SearchAndFilterBar: React.FC<SearchAndFilterBarProps> = ({ searchValue, onSearchChange, activePills, onTogglePill }) => {
  return (
    <div className="w-full flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
      <div className="relative flex-1 min-w-[200px]">
        <Search className="w-4 h-4 text-content-muted absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          type="text"
          value={searchValue}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search images, videos, and lip syncs"
          className="w-full h-10 pl-10 pr-9 bg-surface-card border border-border-subtle rounded-full text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:border-accent-focus transition-colors"
        />
        {searchValue && (
          <button
            type="button"
            aria-label="Effacer la recherche"
            onClick={() => onSearchChange('')}
            className="absolute right-3 top-1/2 -translate-y-1/2 text-content-muted hover:text-content-primary p-0.5 rounded-full"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
      <div className="flex items-center gap-2 overflow-x-auto pb-1 sm:pb-0">
        {PILLS.map((pill) => {
          const isActive = activePills.includes(pill.id);
          const Icon = pill.icon;
          return (
            <button
              key={pill.id}
              type="button"
              aria-pressed={isActive}
              onClick={() => onTogglePill(pill.id)}
              className={`h-9 px-3.5 rounded-full text-xs font-medium whitespace-nowrap border transition-all flex items-center gap-1.5 ${
                isActive
                  ? 'bg-content-primary text-surface-base border-content-primary shadow-sm'
                  : 'bg-surface-card text-content-secondary border-border-subtle hover:bg-surface-hover hover:text-content-primary'
              }`}
            >
              {Icon && <Icon className="w-3.5 h-3.5 shrink-0" />}
              <span>{pill.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
