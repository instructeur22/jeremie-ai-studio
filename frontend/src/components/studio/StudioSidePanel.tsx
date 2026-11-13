import React, { useEffect, useRef, useState } from 'react';
import {
  Shapes,
  Sparkles,
  X,
  User,
  Palette,
  Film,
  Send,
  WandSparkles,
  CheckCircle2,
  Plus,
} from 'lucide-react';
import { apiClient } from '../../services/apiClient';
import type {
  BrandKit,
  Character,
  Generation,
  StorySegmentResponse,
} from '../../types/studio';

export interface StudioSidePanelProps {
  activeTab: 'ingredients' | 'assistant' | null;
  onTabChange: (tab: 'ingredients' | 'assistant' | null) => void;
  brandKits: BrandKit[];
  generations: Generation[];
  onInsertToken: (token: string) => void;
  onOpenCharactersModal: () => void;
  onOpenCreateBrandKit: () => void;
  charactersRefreshKey?: number;
  onApplyStoryboardSegments: (
    segments: StorySegmentResponse[],
    sceneOverview: string,
    totalDurationSec: number
  ) => void;
}

export const StudioSidePanel: React.FC<StudioSidePanelProps> = ({
  activeTab,
  onTabChange,
  brandKits,
  generations,
  onInsertToken,
  onOpenCharactersModal,
  onOpenCreateBrandKit,
  charactersRefreshKey = 0,
  onApplyStoryboardSegments,
}) => {
  const [characters, setCharacters] = useState<Character[]>([]);
  const [storyIdea, setStoryIdea] = useState('');
  const [targetDurationSec, setTargetDurationSec] = useState(15);
  const [isPlanning, setIsPlanning] = useState(false);
  const [plannedOverview, setPlannedOverview] = useState<string | null>(null);
  const [plannedSegments, setPlannedSegments] = useState<StorySegmentResponse[]>([]);
  const [planError, setPlanError] = useState<string | null>(null);
  const isMountedRef = useRef(true);
  const ingredientsTabRef = useRef<HTMLButtonElement>(null);
  const assistantTabRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!activeTab) return;
    const handleKeyDown = (evt: KeyboardEvent) => {
      if (evt.key === 'Escape') {
        onTabChange(null);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [activeTab, onTabChange]);

  useEffect(() => {
    if (activeTab !== 'ingredients' || !apiClient.listCharacters) return;
    let cancelled = false;
    apiClient
      .listCharacters()
      .then((list) => {
        if (!cancelled) setCharacters(list);
      })
      .catch((err) => {
        if (!cancelled) {
          console.error('Erreur chargement personnages panneau latéral:', err);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, charactersRefreshKey]);

  if (!activeTab) return null;

  const handlePlanStory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!storyIdea.trim() || !apiClient.breakdownStory) return;
    setIsPlanning(true);
    setPlanError(null);
    try {
      const res = await apiClient.breakdownStory({
        prompt: storyIdea.trim(),
        totalDurationSec: targetDurationSec,
        maxSegmentSec: 5,
      });
      if (!isMountedRef.current) return;
      setPlannedOverview(res.sceneOverview);
      setPlannedSegments(res.segments);
    } catch (err) {
      if (!isMountedRef.current) return;
      setPlanError(
        err instanceof Error ? err.message : 'Erreur lors du découpage scénaristique.'
      );
    } finally {
      if (isMountedRef.current) {
        setIsPlanning(false);
      }
    }
  };

  const completedGenerations = generations.filter((g) => g.status === 'completed').slice(0, 4);
  const HEX_COLOR_PATTERN = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;

  const handleTabListKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const next = activeTab === 'ingredients' ? 'assistant' : 'ingredients';
      onTabChange(next);
      if (next === 'ingredients') ingredientsTabRef.current?.focus();
      else assistantTabRef.current?.focus();
    }
  };

  return (
    <aside
      data-testid="studio-side-panel"
      aria-label={activeTab === 'ingredients' ? 'Panneau Ingrédients' : 'Panneau Assistant'}
      className="w-80 flex-shrink-0 bg-surface-card border-l border-border-subtle flex flex-col h-[calc(100vh-3.5rem)] sticky top-14 z-20 overflow-hidden"
    >
      {/* En-tête à onglets segmentés */}
      <div className="p-3 border-b border-border-subtle flex items-center justify-between gap-2">
        <div
          role="tablist"
          aria-label="Panneau latéral"
          onKeyDown={handleTabListKeyDown}
          className="flex-1 grid grid-cols-2 gap-1 p-1 rounded-xl bg-surface-sunken"
        >
          <button
            ref={ingredientsTabRef}
            id="sidepanel-tab-ingredients"
            type="button"
            role="tab"
            tabIndex={activeTab === 'ingredients' ? 0 : -1}
            aria-selected={activeTab === 'ingredients'}
            aria-controls="sidepanel-panel-ingredients"
            onClick={() => onTabChange('ingredients')}
            className={`h-7 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus ${
              activeTab === 'ingredients'
                ? 'bg-surface-selected text-content-primary font-semibold'
                : 'text-content-secondary hover:text-content-primary'
            }`}
          >
            <Shapes className="w-3.5 h-3.5" />
            <span>Ingrédients</span>
          </button>
          <button
            ref={assistantTabRef}
            id="sidepanel-tab-assistant"
            type="button"
            role="tab"
            tabIndex={activeTab === 'assistant' ? 0 : -1}
            aria-selected={activeTab === 'assistant'}
            aria-controls="sidepanel-panel-assistant"
            onClick={() => onTabChange('assistant')}
            className={`h-7 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus ${
              activeTab === 'assistant'
                ? 'bg-surface-selected text-content-primary font-semibold'
                : 'text-content-secondary hover:text-content-primary'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Assistant</span>
          </button>
        </div>
        <button
          type="button"
          aria-label="Fermer le panneau latéral"
          onClick={() => onTabChange(null)}
          className="w-7 h-7 rounded-lg text-content-muted hover:text-content-primary hover:bg-surface-hover flex items-center justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Contenu de l'onglet Ingrédients */}
      {activeTab === 'ingredients' && (
        <div
          id="sidepanel-panel-ingredients"
          role="tabpanel"
          aria-labelledby="sidepanel-tab-ingredients"
          className="flex-1 overflow-y-auto p-3.5 space-y-5"
        >
          {/* Section Personnages (@Nom) */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-content-primary flex items-center gap-1.5">
                <User className="w-3.5 h-3.5 text-accent-focus" />
                <span>Personnages (@)</span>
              </span>
              <button
                type="button"
                data-testid="manage-characters-btn"
                onClick={onOpenCharactersModal}
                className="text-[11px] font-medium text-accent-focus hover:underline flex items-center gap-0.5"
              >
                <Plus className="w-3 h-3" />
                <span>Gérer</span>
              </button>
            </div>
            {characters.length === 0 ? (
              <p className="text-[11px] text-content-muted bg-surface-sunken p-2.5 rounded-xl">
                Aucun personnage enregistré. Créez un personnage pour conserver son identité d’un plan à l’autre.
              </p>
            ) : (
              <div className="space-y-1.5">
                {characters.map((ch) => (
                  <button
                    key={ch.id}
                    type="button"
                    data-testid={`side-ingredient-char-${ch.id}`}
                    onClick={() => onInsertToken(ch.triggerToken || `@${ch.name}`)}
                    className="w-full p-2 rounded-xl bg-surface-sunken hover:bg-surface-hover border border-border-subtle flex items-center justify-between text-left transition-colors"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-content-primary truncate">
                        {ch.name}
                      </div>
                      <div className="text-[10px] font-mono text-accent-focus truncate">
                        {ch.triggerToken || `@${ch.name}`}
                      </div>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 rounded-md bg-surface-selected text-content-secondary">
                      Insérer
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Section Brand Kits */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-content-primary flex items-center gap-1.5">
                <Palette className="w-3.5 h-3.5 text-accent-focus" />
                <span>Brand Kits</span>
              </span>
              <button
                type="button"
                data-testid="new-brand-kit-btn"
                onClick={onOpenCreateBrandKit}
                className="text-[11px] font-medium text-accent-focus hover:underline flex items-center gap-0.5"
              >
                <Plus className="w-3 h-3" />
                <span>Nouveau</span>
              </button>
            </div>
            {brandKits.length === 0 ? (
              <p className="text-[11px] text-content-muted bg-surface-sunken p-2.5 rounded-xl">
                Aucun Brand Kit. Ajoutez vos couleurs, logos et typographies.
              </p>
            ) : (
              <div className="space-y-1.5">
                {brandKits.map((kit) => (
                  <button
                    key={kit.id}
                    type="button"
                    onClick={() => onInsertToken(`@${kit.name.replace(/\s+/g, '')}`)}
                    className="w-full p-2 rounded-xl bg-surface-sunken hover:bg-surface-hover border border-border-subtle flex items-center justify-between text-left transition-colors"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-content-primary truncate">
                        {kit.name}
                      </div>
                      <div className="flex items-center gap-1 mt-1">
                        {kit.colors?.slice(0, 4).map((c, idx) => (
                          <span
                            key={`${kit.id}-c-${idx}`}
                            className="w-3 h-3 rounded-full border border-border-strong"
                            style={{ backgroundColor: HEX_COLOR_PATTERN.test(c.hex) ? c.hex : 'transparent' }}
                          />
                        ))}
                      </div>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 rounded-md bg-surface-selected text-content-secondary">
                      Citer @
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Section Plans récents réutilisables */}
          <div className="space-y-2">
            <span className="text-xs font-semibold text-content-primary flex items-center gap-1.5">
              <Film className="w-3.5 h-3.5 text-accent-focus" />
              <span>Plans récents du projet</span>
            </span>
            {completedGenerations.length === 0 ? (
              <p className="text-[11px] text-content-muted">
                Aucun plan terminé pour le moment dans ce projet.
              </p>
            ) : (
              completedGenerations.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  onClick={() => onInsertToken(`@Media_${g.id.slice(-4)}`)}
                  className="w-full p-2 rounded-xl bg-surface-sunken hover:bg-surface-hover border border-border-subtle flex items-center justify-between text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus"
                >
                  <span className="text-xs text-content-secondary truncate max-w-[180px]">
                    {g.prompt}
                  </span>
                  <span className="text-[10px] font-mono text-content-muted">
                    {g.mediaType}
                  </span>
                </button>
              ))
            )}
          </div>
        </div>
      )}

      {/* Contenu de l'onglet Assistant (Story Director intégré au Studio) */}
      {activeTab === 'assistant' && (
        <div
          id="sidepanel-panel-assistant"
          role="tabpanel"
          aria-labelledby="sidepanel-tab-assistant"
          className="flex-1 overflow-y-auto p-3.5 flex flex-col justify-between space-y-4"
        >
          <div className="space-y-4">
            <div className="p-3 rounded-2xl bg-surface-sunken border border-border-subtle space-y-1">
              <div className="text-xs font-semibold text-content-primary flex items-center gap-1.5">
                <WandSparkles className="w-3.5 h-3.5 text-accent-focus" />
                <span>Réalisateur Scenebuilder (Qwen3 30B-A3B)</span>
              </div>
              <p className="text-[11px] text-content-secondary leading-relaxed">
                Décrivez votre idée de séquence. L’assistant la découpe en plans enchaînés avec mouvements de caméra et prépare le Scenebuilder.
              </p>
            </div>

            <form onSubmit={handlePlanStory} className="space-y-2.5">
              <textarea
                rows={4}
                value={storyIdea}
                onChange={(e) => setStoryIdea(e.target.value)}
                aria-label="Idée d'histoire ou scénario"
                placeholder="Ex: Une publicité de 15s pour un parfum nocturne dans Tokyo sous la pluie avec @Mia..."
                className="w-full p-2.5 rounded-xl bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-accent-focus resize-none"
              />
              <div className="flex items-center justify-between gap-2">
                <label className="text-[11px] text-content-secondary flex items-center gap-1.5">
                  <span>Durée cible :</span>
                  <select
                    value={targetDurationSec}
                    onChange={(e) => setTargetDurationSec(Number(e.target.value))}
                    className="h-7 px-2 rounded-lg bg-surface-sunken border border-border-subtle text-xs text-content-primary"
                  >
                    <option value={10}>10s (2 plans)</option>
                    <option value={15}>15s (3 plans)</option>
                    <option value={20}>20s (4 plans)</option>
                    <option value={30}>30s (6 plans)</option>
                  </select>
                </label>

                <button
                  type="submit"
                  disabled={isPlanning || !storyIdea.trim()}
                  data-testid="assistant-plan-story-btn"
                  className="h-8 px-3 rounded-xl bg-accent text-content-on-accent text-xs font-semibold flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Send className="w-3 h-3" />
                  <span>{isPlanning ? 'Découpage...' : 'Découper en plans'}</span>
                </button>
              </div>
            </form>

            {planError && (
              <div role="alert" className="p-2.5 rounded-xl bg-status-error/10 border border-status-error/30 text-xs text-status-error">
                {planError}
              </div>
            )}

            {plannedSegments.length > 0 && (
              <div className="space-y-2.5 pt-2 border-t border-border-subtle">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-content-primary">
                    Proposition ({plannedSegments.length} plans)
                  </span>
                  <button
                    type="button"
                    data-testid="apply-to-scenebuilder-btn"
                    onClick={() =>
                      onApplyStoryboardSegments(
                        plannedSegments,
                        plannedOverview || storyIdea,
                        targetDurationSec
                      )
                    }
                    className="h-7 px-2.5 rounded-lg bg-accent-focus text-content-on-accent text-[11px] font-semibold flex items-center gap-1"
                  >
                    <CheckCircle2 className="w-3 h-3" />
                    <span>Envoyer au Scenebuilder</span>
                  </button>
                </div>
                {plannedSegments.map((seg) => (
                  <div
                    key={seg.index}
                    className="p-2.5 rounded-xl bg-surface-sunken border border-border-subtle space-y-1"
                  >
                    <div className="flex items-center justify-between text-[10px] font-mono text-content-muted">
                      <span>Plan {seg.index} · {seg.shotType}</span>
                      <span>{seg.durationSec}s</span>
                    </div>
                    <p className="text-xs text-content-primary line-clamp-2">
                      {seg.actionPrompt}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </aside>
  );
};
