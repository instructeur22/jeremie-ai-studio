import React from 'react';
import {
  Film,
  Play,
  Sparkles,
  Zap,
  CheckCircle2,
  AlertTriangle,
  Clock,
  Camera,
  ArrowRight,
  User,
  Layers,
  Loader2,
} from 'lucide-react';
import type { StorySegmentResponse } from '../../types/studio';

export type StoryboardAspectRatio = '9:16' | '16:9' | '1:1';

export interface StoryboardTimelineProps {
  segments: StorySegmentResponse[];
  totalDurationSec: number;
  sceneOverview?: string;
  activeSegmentIndex?: number | null;
  aspectRatio?: StoryboardAspectRatio;
  onAspectRatioChange?: (ratio: StoryboardAspectRatio) => void;
  onGeneratePlan?: (segment: StorySegmentResponse) => void;
  onGenerateAllPlans?: () => void;
  isGeneratingAll?: boolean;
  onConcatSequence?: () => void;
  isConcatenating?: boolean;
  onSelectSegment?: (segment: StorySegmentResponse) => void;
}

const STORYBOARD_RATIOS: StoryboardAspectRatio[] = ['9:16', '16:9', '1:1'];

export const StoryboardTimeline: React.FC<StoryboardTimelineProps> = ({
  segments,
  totalDurationSec,
  sceneOverview,
  activeSegmentIndex,
  aspectRatio = '9:16',
  onAspectRatioChange,
  onGeneratePlan,
  onGenerateAllPlans,
  isGeneratingAll = false,
  onConcatSequence,
  isConcatenating = false,
  onSelectSegment,
}) => {
  if (!segments || segments.length === 0) {
    return null;
  }

  const readyPlansCount = segments.filter(
    (s) => s.status === 'completed' && Boolean(s.taskId)
  ).length;

  return (
    <div
      data-testid="storyboard-timeline-bar"
      className="w-full bg-surface-card border-t border-border-strong p-3 shadow-raised flex flex-col space-y-3 z-20"
    >
      {/* En-tête de la Timeline */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center space-x-2.5">
          <div className="w-7 h-7 rounded-lg bg-accent-focus/15 flex items-center justify-center text-accent-focus border border-accent-focus/30">
            <Film className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center space-x-2">
              <span className="text-xs font-bold text-content-primary">
                Storyboard & Chaînage Visuel
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-accent-focus/15 text-accent-focus font-semibold">
                {segments.length} {segments.length > 1 ? 'plans' : 'plan'}
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-surface-sunken text-content-secondary border border-border-subtle">
                <Clock className="w-2.5 h-2.5 inline mr-1" />
                {totalDurationSec}s total
              </span>
            </div>
            {sceneOverview && (
              <p className="text-[11px] text-content-secondary line-clamp-1 max-w-xl mt-0.5" title={sceneOverview}>
                {sceneOverview}
              </p>
            )}
          </div>
        </div>

        {/* Actions globales : Format, Montage final & Séquence complète */}
        <div className="flex items-center space-x-2">
          {onAspectRatioChange && (
            <div
              role="group"
              aria-label="Format d'image de la séquence"
              className="flex items-center rounded-lg border border-border-subtle bg-surface-sunken p-0.5"
            >
              {STORYBOARD_RATIOS.map((ratioOpt) => (
                <button
                  key={ratioOpt}
                  type="button"
                  aria-pressed={aspectRatio === ratioOpt}
                  data-testid={`storyboard-ratio-${ratioOpt}`}
                  onClick={() => onAspectRatioChange(ratioOpt)}
                  className={`px-2 py-1 rounded-md text-[10px] font-mono font-semibold transition-colors ${
                    aspectRatio === ratioOpt
                      ? 'bg-accent text-content-on-accent'
                      : 'text-content-secondary hover:bg-surface-hover hover:text-content-primary'
                  }`}
                >
                  {ratioOpt}
                </button>
              ))}
            </div>
          )}

          {onConcatSequence && readyPlansCount >= 2 && (
            <button
              type="button"
              data-testid="concat-sequence-btn"
              aria-busy={isConcatenating}
              onClick={onConcatSequence}
              disabled={isConcatenating || isGeneratingAll}
              className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-status-ok hover:opacity-90 text-white text-xs font-semibold shadow-sm disabled:opacity-50 transition-opacity"
            >
              {isConcatenating ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Assemblage MP4...</span>
                </>
              ) : (
                <>
                  <Layers className="w-3.5 h-3.5" />
                  <span>Assembler l&apos;épisode ({readyPlansCount})</span>
                </>
              )}
            </button>
          )}

          <button
            type="button"
            data-testid="generate-all-sequence-btn"
            aria-busy={isGeneratingAll}
            onClick={onGenerateAllPlans}
            disabled={isGeneratingAll || isConcatenating}
            className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-accent hover:opacity-90 text-content-on-accent text-xs font-semibold shadow-sm disabled:opacity-50 transition-opacity"
          >
            {isGeneratingAll ? (
              <>
                <Zap className="w-3.5 h-3.5 animate-pulse text-status-busy" />
                <span>Rendu Séquence en cours...</span>
              </>
            ) : (
              <>
                <Play className="w-3.5 h-3.5 fill-current" />
                <span>Lancer la séquence complète</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Bande de défilement des plans reliés */}
      <div className="flex items-stretch space-x-3 overflow-x-auto pb-1 pt-0.5 scrollbar-none">
        {segments.map((segment, idx) => {
          const isActive = activeSegmentIndex === segment.index;
          const status = segment.status || 'pending';
          const isSelectable = Boolean(onSelectSegment);

          return (
            <React.Fragment key={`plan-${segment.index}`}>
              {/* Carte de plan */}
              <div
                data-testid={`storyboard-plan-card-${segment.index}`}
                role={isSelectable ? 'button' : undefined}
                tabIndex={isSelectable ? 0 : undefined}
                aria-label={isSelectable ? `Sélectionner Plan ${segment.index}` : undefined}
                onClick={() => onSelectSegment?.(segment)}
                onKeyDown={(e) => {
                  if (!isSelectable || e.target !== e.currentTarget) return;
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelectSegment?.(segment);
                  }
                }}
                className={`w-72 flex-shrink-0 bg-surface-sunken rounded-xl p-3 border transition-all flex flex-col justify-between space-y-2.5 ${
                  isSelectable ? 'cursor-pointer focus:outline-none focus:ring-2 focus:ring-accent-focus' : ''
                } ${
                  isActive
                    ? 'border-accent-focus ring-2 ring-accent-focus/20 shadow-md bg-surface-selected'
                    : 'border-border-subtle hover:border-border-strong'
                }`}
              >
                {/* En-tête de carte */}
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-1.5">
                    <span className="font-mono text-xs font-bold text-content-primary">
                      Plan {segment.index}
                    </span>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-surface-slot text-content-secondary">
                      {segment.durationSec}s
                    </span>
                  </div>

                  {/* Badge statut */}
                  <div className="flex items-center space-x-1 text-[10px] font-medium">
                    {status === 'completed' && (
                      <span className="text-status-ok flex items-center space-x-1">
                        <CheckCircle2 className="w-3 h-3" />
                        <span>Prêt</span>
                      </span>
                    )}
                    {status === 'running' && (
                      <span className="text-status-busy flex items-center space-x-1 animate-pulse">
                        <Zap className="w-3 h-3" />
                        <span>GPU...</span>
                      </span>
                    )}
                    {status === 'failed' && (
                      <span className="text-status-error flex items-center space-x-1">
                        <AlertTriangle className="w-3 h-3" />
                        <span>Échec</span>
                      </span>
                    )}
                    {status === 'pending' && (
                      <span className="text-content-secondary">En attente</span>
                    )}
                  </div>
                </div>

                {/* Type de plan caméra */}
                <div className="flex items-center space-x-1 text-[10px] text-content-secondary font-mono">
                  <Camera className="w-3 h-3 text-accent-focus" />
                  <span>{segment.shotType}</span>
                </div>

                {/* Prompt de l'action */}
                <p className="text-xs text-content-primary line-clamp-2 leading-relaxed">
                  {segment.actionPrompt}
                </p>

                {/* Ancres de Personnages détectées */}
                {segment.characterAnchors && segment.characterAnchors.length > 0 && (
                  <div className="space-y-1.5 pt-1 border-t border-border-subtle">
                    {segment.characterAnchors.map((char) => (
                      <div key={char.id || char.name} className="flex flex-wrap items-center gap-1">
                        <span className="inline-flex items-center space-x-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-accent-focus/15 text-accent-focus border border-accent-focus/30">
                          <User className="w-2.5 h-2.5" />
                          <span>{char.name || char.label}</span>
                        </span>
                        {char.visualAnchors &&
                          Array.isArray(char.visualAnchors) &&
                          char.visualAnchors.map((anchor: string, aIdx: number) => (
                            <span
                              key={`${char.id || char.name || 'char'}-${anchor}-${aIdx}`}
                              className="px-1.5 py-0.5 rounded text-[9px] bg-surface-card text-content-secondary border border-border-subtle"
                            >
                              {anchor}
                            </span>
                          ))}
                      </div>
                    ))}
                  </div>
                )}

                {/* Bouton de génération individuel */}
                <div className="pt-1 flex items-center justify-between">
                  <button
                    type="button"
                    data-testid={`generate-plan-${segment.index}-btn`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onGeneratePlan?.(segment);
                    }}
                    disabled={status === 'running' || isGeneratingAll || isConcatenating}
                    className="w-full flex items-center justify-center space-x-1.5 py-1 px-2.5 rounded-lg bg-surface-slot hover:bg-surface-hover text-content-primary text-xs font-medium border border-border-subtle transition-colors disabled:opacity-50"
                  >
                    <Sparkles className="w-3 h-3 text-accent-focus" />
                    <span>Générer ce plan</span>
                  </button>
                </div>
              </div>

              {/* Connecteur temporel visuel entre plans */}
              {idx < segments.length - 1 && (
                <div className="flex items-center justify-center flex-shrink-0 text-content-muted">
                  <ArrowRight className="w-4 h-4" />
                </div>
              )}
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
};
