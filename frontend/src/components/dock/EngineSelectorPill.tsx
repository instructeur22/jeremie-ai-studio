import React, { useState, useRef, useEffect } from 'react';
import { Cpu, Check } from 'lucide-react';
import type { EnginePreference } from '../../types/studio';

export interface EngineSelectorPillProps {
  value: EnginePreference;
  onChange: (value: EnginePreference) => void;
  className?: string;
}

const LOCAL_ENGINE = {
  id: 'local' as EnginePreference,
  label: 'Local RTX 5000 Ada',
  badge: '16GB VRAM • 100% Local',
  description: 'Inférence locale directe sur ComfyUI GPU',
  colorClasses: 'text-status-ok border-engine-local/30 bg-engine-local/10 hover:bg-engine-local/20',
  activeColorClasses: 'bg-engine-local/15 text-content-primary border-engine-local/40',
};

export const EngineSelectorPill: React.FC<EngineSelectorPillProps> = ({
  value,
  onChange,
  className = '',
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsOpen(false);
      }
    };
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
      document.addEventListener('keydown', handleKeyDown);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen]);

  return (
    <div ref={containerRef} className={`relative inline-block ${className}`}>
      <button
        type="button"
        aria-expanded={isOpen}
        aria-label={`Moteur: ${LOCAL_ENGINE.label}`}
        onClick={() => {
          if (value !== 'local') onChange('local');
          setIsOpen((prev) => !prev);
        }}
        className={`px-2.5 py-1 rounded-full text-[11px] font-medium border flex items-center space-x-1.5 transition-all shadow-xs ${LOCAL_ENGINE.colorClasses}`}
      >
        <Cpu className="w-3.5 h-3.5 flex-shrink-0" />
        <span className="font-semibold tracking-tight">{LOCAL_ENGINE.label}</span>
      </button>

      {isOpen && (
        <div
          role="region"
          aria-label="Moteur d'exécution local"
          data-testid="engine-selector-menu"
          className="absolute bottom-full left-0 mb-2 w-64 bg-surface-raised text-content-primary border border-border-strong rounded-2xl shadow-raised p-1.5 z-50 flex flex-col gap-1 backdrop-blur-md animate-fade-in"
        >
          <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-content-muted border-b border-border-subtle">
            Moteur Local RTX
          </div>
          <div className={`w-full text-left p-2 rounded-xl border text-xs flex items-start gap-2.5 ${LOCAL_ENGINE.activeColorClasses}`}>
            <div className="mt-0.5 p-1 rounded-lg bg-surface-sunken border border-border-subtle">
              <Cpu className="w-3.5 h-3.5 text-content-primary" />
            </div>
            <div className="flex-1">
              <div className="font-bold flex items-center justify-between text-content-primary">
                <span>{LOCAL_ENGINE.label}</span>
                <span className="inline-flex items-center gap-0.5 text-[10px] font-mono text-status-ok">
                  <Check className="w-3 h-3" />
                  <span>Actif</span>
                </span>
              </div>
              <div className="text-[10px] text-content-secondary">{LOCAL_ENGINE.description}</div>
              <div className="text-[9px] font-mono text-content-muted mt-0.5">{LOCAL_ENGINE.badge}</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
