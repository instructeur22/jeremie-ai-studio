import React from 'react';
import { ChevronUp, Film } from 'lucide-react';
import type { WorkloadEstimate } from '../../types/studio';

export interface MinimizedDockBarProps {
  activeLabel: string;
  ActiveModeIcon: React.ElementType;
  modelName?: string;
  prompt: string;
  estimate: WorkloadEstimate | null;
  onRestore: () => void;
  className?: string;
}

export const MinimizedDockBar: React.FC<MinimizedDockBarProps> = ({
  activeLabel,
  ActiveModeIcon,
  modelName,
  prompt,
  estimate,
  onRestore,
  className = '',
}) => (
  <div
    className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-40 px-4 transition-all duration-200 ease-out animate-in fade-in slide-in-from-bottom-2 ${className}`}
  >
    <div className="bg-surface-raised/95 backdrop-blur-xl rounded-full shadow-raised border border-border-strong px-4 py-2 flex items-center space-x-3 max-w-xl sm:max-w-2xl">
      <div className="flex items-center space-x-1.5 flex-shrink-0">
        <span className="p-1.5 rounded-full bg-accent text-content-on-accent">
          <ActiveModeIcon className="w-3.5 h-3.5" />
        </span>
        <span className="text-xs font-semibold text-content-primary">{activeLabel}</span>
        {modelName && (
          <span className="text-[11px] text-content-secondary hidden sm:inline">• {modelName}</span>
        )}
      </div>

      <div className="h-4 w-px bg-border-subtle flex-shrink-0" />

      <button
        type="button"
        className="flex-1 min-w-0 text-left cursor-pointer"
        onClick={onRestore}
        title="Cliquer pour restaurer la fenêtre de saisie"
      >
        {prompt.trim() ? (
          <p className="text-xs text-content-primary truncate font-mono">{prompt}</p>
        ) : (
          <p className="text-xs text-content-muted italic">
            Fenêtre de saisie réduite (cliquer pour restaurer)
          </p>
        )}
      </button>

      {estimate && (
        <span className="hidden md:inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-accent-focus/15 text-[10px] font-medium text-accent-focus border border-accent-focus/30 flex-shrink-0">
          <Film className="w-3 h-3" />
          <span>{estimate.numSegments > 1 ? `${estimate.numSegments} plans` : '1 plan'}</span>
        </span>
      )}

      <button
        type="button"
        aria-label="Restaurer la fenêtre de saisie"
        onClick={onRestore}
        title="Restaurer la fenêtre de saisie à sa place"
        className="flex items-center space-x-1.5 py-1.5 px-3.5 rounded-full text-xs font-semibold bg-accent text-content-on-accent hover:opacity-90 shadow-sm transition-all active:scale-95 flex-shrink-0"
      >
        <ChevronUp className="w-3.5 h-3.5" />
        <span>Restaurer</span>
      </button>
    </div>
  </div>
);
