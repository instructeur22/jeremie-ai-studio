import React from 'react';
import { Plus } from 'lucide-react';
import type {
  ModelDefinition,
  GenerationParameters,
  EnginePreference,
} from '../../types/studio';
import { ParameterRegistry } from './ParameterRegistry';
import { EngineSelectorPill } from './EngineSelectorPill';
import type { DockMode } from './dockMediaHelpers';

export interface DockModeTabMeta {
  id: DockMode;
  label: string;
  icon: React.ElementType;
}

export interface DockSettingsPopoverProps {
  modeTabs: DockModeTabMeta[];
  activeMode: DockMode;
  onSelectMode: (mode: DockMode) => void;
  enginePreference: EnginePreference;
  onEngineChange: (engine: EnginePreference) => void;
  model: ModelDefinition | null;
  models: ModelDefinition[];
  onModelChange: (model: ModelDefinition) => void;
  parameters: GenerationParameters;
  onParametersChange: (params: Partial<GenerationParameters>) => void;
  batchCount: number;
  onBatchCountChange: (count: number) => void;
  talkingStyle: string;
  onTalkingStyleChange: (style: string) => void;
  upscaleScale: string;
  onUpscaleScaleChange: (scale: string) => void;
  upscaleQuality: string;
  onUpscaleQualityChange: (quality: string) => void;
  upscaleFrameRate: string;
  onUpscaleFrameRateChange: (fps: string) => void;
  negativePrompt: string;
  onNegativePromptChange: (val: string) => void;
  steps: number;
  onStepsChange: (steps: number) => void;
  showRefsStrip: boolean;
  onToggleRefsStrip: () => void;
  onClose: () => void;
}

export const DockSettingsPopover: React.FC<DockSettingsPopoverProps> = ({
  modeTabs,
  activeMode,
  onSelectMode,
  enginePreference,
  onEngineChange,
  model,
  models,
  onModelChange,
  parameters,
  onParametersChange,
  batchCount,
  onBatchCountChange,
  talkingStyle,
  onTalkingStyleChange,
  upscaleScale,
  onUpscaleScaleChange,
  upscaleQuality,
  onUpscaleQualityChange,
  upscaleFrameRate,
  onUpscaleFrameRateChange,
  negativePrompt,
  onNegativePromptChange,
  steps,
  onStepsChange,
  showRefsStrip,
  onToggleRefsStrip,
  onClose,
}) => (
  <div
    data-testid="dock-settings-popover"
    className="absolute bottom-full right-0 mb-2.5 w-[380px] sm:w-[440px] max-w-[calc(100vw-2rem)] rounded-2xl bg-surface-raised border border-border-strong shadow-raised p-3.5 z-50 space-y-3 animate-in fade-in duration-100"
  >
    <div
      className="grid grid-cols-4 gap-1 p-1 rounded-xl bg-surface-sunken border border-border-subtle"
      role="tablist"
      aria-label="Mode de création"
    >
      {modeTabs.map((tab) => {
        const Icon = tab.icon;
        const isActive = activeMode === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={isActive}
            aria-label={tab.label}
            onClick={() => onSelectMode(tab.id)}
            className={`flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg text-xs font-medium transition-colors whitespace-nowrap ${
              isActive
                ? 'bg-accent text-content-on-accent font-semibold shadow-xs'
                : 'text-content-secondary hover:text-content-primary hover:bg-surface-hover'
            }`}
          >
            <Icon className="w-3.5 h-3.5 shrink-0" />
            <span>{tab.label}</span>
          </button>
        );
      })}
    </div>

    <div className="bg-surface-sunken/80 rounded-xl p-2.5 border border-border-subtle space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-medium text-content-muted">Moteur &amp; Modèle</span>
        <EngineSelectorPill value={enginePreference} onChange={onEngineChange} />
      </div>
      <ParameterRegistry
        mode={activeMode}
        model={model}
        models={models}
        onModelChange={onModelChange}
        parameters={parameters}
        onParametersChange={onParametersChange}
        batchCount={batchCount}
        onBatchCountChange={onBatchCountChange}
        talkingStyle={talkingStyle}
        onTalkingStyleChange={onTalkingStyleChange}
        upscaleScale={upscaleScale}
        onUpscaleScaleChange={onUpscaleScaleChange}
        upscaleQuality={upscaleQuality}
        onUpscaleQualityChange={onUpscaleQualityChange}
        upscaleFrameRate={upscaleFrameRate}
        onUpscaleFrameRateChange={onUpscaleFrameRateChange}
        negativePrompt={negativePrompt}
        onNegativePromptChange={onNegativePromptChange}
        steps={steps}
        onStepsChange={onStepsChange}
      />
    </div>

    <div className="flex items-center justify-between pt-0.5 text-[11px] text-content-muted">
      <button
        type="button"
        onClick={onToggleRefsStrip}
        className="inline-flex items-center gap-1 text-content-secondary hover:text-content-primary transition-colors"
      >
        <Plus className="w-3 h-3" />
        <span>{showRefsStrip ? 'Masquer les cadres' : 'Afficher cadres & références'}</span>
      </button>
      <button
        type="button"
        onClick={onClose}
        className="px-2.5 py-1 rounded-lg bg-surface-slot hover:bg-surface-hover text-content-primary font-medium transition-colors"
      >
        Fermer
      </button>
    </div>
  </div>
);
