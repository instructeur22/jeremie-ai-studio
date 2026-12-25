import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  ArrowUp, Image, Video, Mic, Maximize2, AlertCircle,
  Sparkles, ChevronDown, Sliders, SlidersHorizontal, Plus,
  X, Film, Cpu, HardDrive, User,
} from 'lucide-react';
import type {
  ModelDefinition, BrandKit, Character, Generation,
  GenerationSubmitRequest, WorkloadEstimate,
  EnginePreference, AgentInstruction,
} from '../../types/studio';
import { ConditioningTray } from './conditioning/ConditioningTray';
import { DockSettingsPopover } from './DockSettingsPopover';
import { MinimizedDockBar } from './MinimizedDockBar';
import { FlowAddMenu } from './FlowAddMenu';
import { PromptEditorWithChip } from '../brand-kit/PromptEditorWithChip';
import { BrandKitSelectorPopover } from '../brand-kit/BrandKitSelectorPopover';
import { BrandKitCreateModal } from '../brand-kit/BrandKitCreateModal';
import { BrandKitInspectorModal } from '../brand-kit/BrandKitInspectorModal';
import { IngredientsPopover } from './IngredientsPopover';
import { AgentInstructionsDrawer } from './AgentInstructionsDrawer';
import { apiClient } from '../../services/apiClient';
import {
  appendPromptToken,
  applyIngredientMetadataToRefs,
  applyMediaReferenceForMode,
  createInitialModeState,
  mergeRemixParameters,
  resolveStepsOnModelChange,
  resolveAllBlobReferences,
  type DockMode,
  type ModeState,
} from './dockMediaHelpers';

export type { DockMode };

export interface FloatingPromptDockProps {
  models: ModelDefinition[];
  brandKits: BrandKit[];
  generations?: Generation[];
  activeProjectId?: string | null;
  activeProjectName?: string | null;
  remixContext?: Generation | null;
  onClearRemix?: () => void;
  onCreateBrandKit?: (data: {
    source: 'blank' | 'website' | 'files'; name: string; overview?: string; url?: string; files?: File[];
  }) => Promise<BrandKit>;
  onSubmitGeneration?: (req: GenerationSubmitRequest) => Promise<unknown>;
  onBrandKitCreated?: (kit: BrandKit) => void;
  onOpenCharactersView?: () => void;
  className?: string;
}

export const FloatingPromptDock: React.FC<FloatingPromptDockProps> = ({
  models, brandKits, generations = [], activeProjectId, activeProjectName, remixContext, onClearRemix,
  onCreateBrandKit, onSubmitGeneration, onBrandKitCreated, onOpenCharactersView, className = '',
}) => {
  const [activeMode, setActiveMode] = useState<DockMode>('video');
  const [modeStates, setModeStates] = useState<Record<DockMode, ModeState>>({
    image: createInitialModeState(),
    video: createInitialModeState(),
    lip_sync: createInitialModeState(),
    upscale: createInitialModeState(),
  });

  // Google Flow Pro States
  const [agentEnabled, setAgentEnabled] = useState(true);
  const [enginePreference, setEnginePreference] = useState<EnginePreference>('local');
  const [isAgentDrawerOpen, setIsAgentDrawerOpen] = useState(false);
  const [isIngredientsPopoverOpen, setIsIngredientsPopoverOpen] = useState(false);
  const [agentInstructions, setAgentInstructions] = useState<AgentInstruction[]>([]);

  const [isBrandKitPopoverOpen, setIsBrandKitPopoverOpen] = useState(false);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [inspectingKit, setInspectingKit] = useState<BrandKit | null>(null);
  const [estimate, setEstimate] = useState<WorkloadEstimate | null>(null);
  const [isMinimized, setIsMinimized] = useState(false);
  const [showRefsStrip, setShowRefsStrip] = useState(false);
  const [showSettingsPopover, setShowSettingsPopover] = useState(false);
  const [showAddMenu, setShowAddMenu] = useState(false);
  const dockContainerRef = useRef<HTMLDivElement>(null);
  const addBtnRef = useRef<HTMLButtonElement>(null);
  const summaryPillRef = useRef<HTMLButtonElement>(null);
  const activeModeRef = useRef<DockMode>(activeMode);
  const isMountedRef = useRef(true);
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);
  useEffect(() => {
    activeModeRef.current = activeMode;
  }, [activeMode]);

  useEffect(() => {
    if (isMinimized || (!showSettingsPopover && !showAddMenu)) return;
    const handlePointerDown = (evt: MouseEvent) => {
      const targetEl = evt.target as Element | null;
      if (targetEl?.closest?.('[data-radix-popper-content-wrapper]')) {
        return;
      }
      if (dockContainerRef.current && !dockContainerRef.current.contains(evt.target as Node)) {
        setShowSettingsPopover(false);
        setShowAddMenu(false);
      }
    };
    const handleKeyDown = (evt: KeyboardEvent) => {
      if (evt.key === 'Escape') {
        if (
          document.querySelector('[data-radix-popper-content-wrapper]') ||
          document.querySelector('[data-testid="engine-selector-menu"]')
        ) {
          return;
        }
        const wasAdd = showAddMenu;
        const wasSettings = showSettingsPopover;
        setShowSettingsPopover(false);
        setShowAddMenu(false);
        if (wasAdd) addBtnRef.current?.focus();
        else if (wasSettings) summaryPillRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isMinimized, showSettingsPopover, showAddMenu]);

  useEffect(() => {
    let active = true;
    if (apiClient.listAgentInstructions) {
      apiClient
        .listAgentInstructions()
        .then((items) => {
          if (active) setAgentInstructions(items);
        })
        .catch((err) => {
          console.warn('Impossible de charger les instructions agent:', err);
        });
    }
    return () => {
      active = false;
    };
  }, []);

  const [characters, setCharacters] = useState<Character[]>([]);
  useEffect(() => {
    if (!showAddMenu || !apiClient.listCharacters) return;
    let active = true;
    apiClient
      .listCharacters()
      .then((chars) => {
        if (active) setCharacters(chars);
      })
      .catch((err) => {
        console.warn('Impossible de charger les personnages:', err);
      });
    return () => {
      active = false;
    };
  }, [showAddMenu]);

  const current = modeStates[activeMode];

  const updateCurrent = useCallback((patch: Partial<ModeState>) => {
    setModeStates((prev) => ({
      ...prev, [activeMode]: { ...prev[activeMode], ...patch },
    }));
  }, [activeMode]);

  useEffect(() => {
    const onInsertToken = (evt: Event) => {
      const custom = evt as CustomEvent<{ token?: string }>;
      const token = custom.detail?.token;
      if (!token) return;
      const mode = activeModeRef.current;
      setModeStates((prev) => {
        const cur = prev[mode];
        return {
          ...prev,
          [mode]: { ...cur, prompt: appendPromptToken(cur.prompt, token) },
        };
      });
    };
    const onSelectKit = (evt: Event) => {
      const custom = evt as CustomEvent<{ kit?: BrandKit }>;
      const kit = custom.detail?.kit;
      if (!kit) return;
      const mode = activeModeRef.current;
      setModeStates((prev) => ({
        ...prev,
        [mode]: { ...prev[mode], selectedBrandKit: kit },
      }));
    };
    window.addEventListener('jeremie-ai-studio:insert-prompt-token', onInsertToken);
    window.addEventListener('jeremie-ai-studio:select-brand-kit', onSelectKit);
    return () => {
      window.removeEventListener('jeremie-ai-studio:insert-prompt-token', onInsertToken);
      window.removeEventListener('jeremie-ai-studio:select-brand-kit', onSelectKit);
    };
  }, []);

  useEffect(() => {
    if (!current.prompt.trim() || activeMode === 'upscale' || !apiClient.estimateWorkload) {
      setEstimate(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      apiClient.estimateWorkload({
        prompt: current.prompt,
        modelId: current.model?.id || (activeMode === 'image' ? 'qwen-image-2.1-heretic' : 'minimax-h3'),
        type: current.model?.type === 'audio' ? 'audio' : activeMode,
        duration: current.parameters.duration || '5s',
        resolution: current.parameters.resolution,
        batchCount: current.batchCount,
      }).then((res) => {
        if (!cancelled) setEstimate(res);
      }).catch(() => {
        if (!cancelled) setEstimate(null);
      });
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [current.prompt, activeMode, current.model, current.parameters.duration, current.parameters.resolution, current.batchCount]);

  const [mediaError, setMediaError] = useState<string | null>(null);
  const [isSubmittingMedia, setIsSubmittingMedia] = useState(false);

  useEffect(() => {
    setModeStates((prev) => {
      let changed = false;
      const next = { ...prev };
      const modes: DockMode[] = ['image', 'video', 'lip_sync', 'upscale'];
      const matchType = (t: string, target: string) => {
        if (target === 'lipsync') return t === 'lipsync' || t === 'lip_sync';
        return t === target;
      };
      modes.forEach((m) => {
        const typeMatch = m === 'lip_sync' ? 'lipsync' : m;
        const currentModel = next[m].model;
        const isCurrentValid =
          currentModel &&
          (matchType(currentModel.type, typeMatch) || currentModel.type === 'audio');
        if (!isCurrentValid) {
          const localFound = models.find((mod) => matchType(mod.type, typeMatch) && mod.badge === 'Local');
          const found = localFound || models.find((mod) => matchType(mod.type, typeMatch));
          if (found && found.id !== currentModel?.id) {
            next[m] = { ...next[m], model: found };
            changed = true;
          }
        }
      });
      return changed ? next : prev;
    });
  }, [models]);

  useEffect(() => {
    if (!remixContext) return;

    const mediaType = remixContext.mediaType.toLowerCase();
    const isAudioRemix = mediaType.includes('audio');
    let targetMode: DockMode = 'image';
    if (isAudioRemix) targetMode = 'video';
    else if (mediaType.includes('video')) targetMode = 'video';
    else if (mediaType.includes('lip')) targetMode = 'lip_sync';
    else if (mediaType.includes('up')) targetMode = 'upscale';

    const matchesTargetType = (m: ModelDefinition): boolean => {
      if (isAudioRemix) return m.type === 'audio';
      if (targetMode === 'upscale') return m.type === 'upscale';
      if (targetMode === 'lip_sync') return m.type === 'lipsync' || m.type === 'lip_sync';
      return m.type === targetMode;
    };

    const findFallbackModel = (fallback: ModelDefinition | null): ModelDefinition | null => {
      if (models.length === 0) return fallback;
      const byBadge = models.find((m) => matchesTargetType(m) && m.badge === 'Local');
      return byBadge || models.find(matchesTargetType) || fallback;
    };

    setActiveMode(targetMode);
    setModeStates((prev) => {
      const cur = prev[targetMode];
      let matchingModel: ModelDefinition | null =
        models.find((m) => m.id === remixContext.modelId) || null;
      if (!matchingModel || !matchesTargetType(matchingModel)) {
        const validCur = cur.model && matchesTargetType(cur.model) ? cur.model : null;
        matchingModel = findFallbackModel(validCur);
      }
      const matchingKit = remixContext.brandKitSnapshot
        ? brandKits.find((k) => k.id === remixContext.brandKitSnapshot?.id) || null
        : null;
      const rp = remixContext.parameters;
      return {
        ...prev,
        [targetMode]: {
          ...cur,
          prompt: remixContext.prompt,
          model: matchingModel,
          parameters: mergeRemixParameters(cur.parameters, remixContext.parameters),
          talkingStyle: rp?.talkingStyle ?? cur.talkingStyle,
          upscaleScale: rp?.upscaleScale ?? cur.upscaleScale,
          upscaleQuality: rp?.upscaleQuality ?? cur.upscaleQuality,
          upscaleFrameRate: rp?.upscaleFrameRate ?? cur.upscaleFrameRate,
          references: {
            imageRefs: [],
            videoRefs: [],
            audioRefs: [],
            ...(remixContext.references ?? {}),
          },
          selectedBrandKit: matchingKit,
          negativePrompt: remixContext.negativePrompt || '',
        },
      };
    });
    onClearRemix?.();
  }, [remixContext, models, brandKits, onClearRemix]);

  const handleSubmit = async () => {
    const hasLipSyncMediaOnly =
      activeMode === 'lip_sync' &&
      Boolean(
        (current.references.videoRefs?.length || current.references.imageRefs?.length) &&
          current.references.audioRefs?.some(Boolean)
      );
    if (activeMode !== 'upscale' && !hasLipSyncMediaOnly && !current.prompt.trim()) return;
    if (isSubmittingMedia) return;

    if (onSubmitGeneration && current.model) {
      setMediaError(null);
      setIsSubmittingMedia(true);
      try {
        const count = Math.max(1, current.batchCount || 1);
        const modelType = current.model.type?.toLowerCase();
        const mediaType =
          modelType === 'audio'
            ? 'audio'
            : modelType === 'video'
              ? 'video'
              : modelType === 'image'
                ? 'image'
                : activeMode === 'upscale'
                  ? 'upscale'
                  : activeMode === 'lip_sync'
                    ? 'lip_sync'
                    : activeMode;
        const resolvedReferences = await resolveAllBlobReferences(current.references);
        const effectivePrompt =
          current.prompt.trim() ||
          (activeMode === 'lip_sync' ? 'Synchronisation labiale haute fidélité' : current.prompt);
        for (let i = 0; i < count; i++) {
          await onSubmitGeneration({
            modelId: current.model.id,
            prompt: effectivePrompt,
            type: mediaType,
            negativePrompt: current.negativePrompt || undefined,
            parameters: {
              ...current.parameters,
              talkingStyle: current.talkingStyle,
              upscaleScale: current.upscaleScale,
              upscaleQuality: current.upscaleQuality,
              upscaleFrameRate: current.upscaleFrameRate,
              agentEnabled,
              enginePreference,
              activeInstructionIds: agentInstructions.filter((i) => i.isActive).map((i) => i.id),
            },
            references: resolvedReferences,
            projectId: activeProjectId,
            brandKitId: current.selectedBrandKit?.id,
          });
        }
      } catch (err: unknown) {
        if (isMountedRef.current) {
          setMediaError(err instanceof Error ? err.message : 'Échec de soumission de la génération.');
        }
      } finally {
        if (isMountedRef.current) {
          setIsSubmittingMedia(false);
        }
      }
    }
  };

  const handleCreateBrandKitInternal = async (data: {
    source: 'blank' | 'website' | 'files'; name: string; overview?: string; url?: string; files?: File[];
  }): Promise<BrandKit> => {
    if (onCreateBrandKit) return await onCreateBrandKit(data);
    return await apiClient.createBrandKit(data);
  };

  const modeTabs: { id: DockMode; label: string; icon: React.ElementType }[] = [
    { id: 'image', label: 'Image', icon: Image },
    { id: 'video', label: 'Video', icon: Video },
    { id: 'lip_sync', label: 'Lip sync', icon: Mic },
    { id: 'upscale', label: 'Upscaling', icon: Maximize2 },
  ];

  const activeTabMeta = modeTabs.find((t) => t.id === activeMode) || modeTabs[0];
  const ActiveModeIcon = activeTabMeta.icon;
  const activeInstructionsCount = agentInstructions.filter((i) => i.isActive).length;

  const hasAttachedReferences = Boolean(
    current.references.startFrame ||
      current.references.endFrame ||
      current.references.upscaleSource ||
      current.references.imageRefs?.length ||
      current.references.videoRefs?.length ||
      current.references.audioRefs?.some(Boolean)
  );

  if (isMinimized) {
    return (
      <MinimizedDockBar
        activeLabel={activeTabMeta.label}
        ActiveModeIcon={ActiveModeIcon}
        modelName={current.model?.name}
        prompt={current.prompt}
        estimate={estimate}
        onRestore={() => setIsMinimized(false)}
        className={className}
      />
    );
  }

  return (
    <div
      ref={dockContainerRef}
      className={`sticky bottom-4 w-full max-w-3xl mx-auto z-30 px-2 sm:px-4 mt-6 transition-all duration-150 ease-out ${className}`}
    >
      <div className="relative bg-surface-raised/95 backdrop-blur-xl rounded-3xl shadow-raised border border-border-strong p-3 sm:p-3.5 flex flex-col gap-2">
        {/* Niveau 3 (divulgation progressive) : Fentes de référence à la demande */}
        {(showRefsStrip ||
          activeMode === 'lip_sync' ||
          activeMode === 'upscale' ||
          hasAttachedReferences) && (
          <div className="pb-1 border-b border-border-subtle">
            <ConditioningTray
              mode={activeMode}
              model={current.model}
              references={current.references}
              onReferencesChange={(refs) => updateCurrent({ references: refs })}
            />
          </div>
        )}

        {mediaError && (
          <div role="alert" className="flex items-center justify-between px-3.5 py-2 text-xs bg-status-error/10 text-status-error rounded-xl border border-status-error/30 animate-in fade-in duration-100">
            <div className="flex items-center space-x-1.5">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{mediaError}</span>
            </div>
            <button
              type="button"
              aria-label="Dismiss error"
              onClick={() => setMediaError(null)}
              className="ml-2 font-bold text-content-muted hover:text-status-error"
            >
              &times;
            </button>
          </div>
        )}

        {estimate && (
          <div className="flex items-center flex-wrap gap-2 px-2.5 py-1.5 bg-surface-sunken border border-border-subtle rounded-xl text-[11px] text-content-secondary animate-in fade-in duration-100">
            <span className="font-semibold text-content-primary inline-flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-status-ok animate-pulse" />
              <Film className="w-3 h-3 text-accent-focus" />
              <span>{estimate.numSegments > 1 ? `${estimate.numSegments} plans (${estimate.totalDurationSec}s)` : `1 plan (${estimate.totalDurationSec}s)`}</span>
            </span>
            <span className="text-border-strong">•</span>
            <span className="font-mono inline-flex items-center gap-1">
              <Cpu className="w-3 h-3 text-content-muted" />
              <span>
                {(() => {
                  const sec = Math.max(1, Math.round(estimate.estimatedSecondsGpu));
                  if (sec < 60) return `~${sec}s (RTX 5000 Ada)`;
                  const mins = Math.floor(sec / 60);
                  const rem = Math.round((sec % 60) / 15) * 15;
                  if (rem >= 60) return `~${mins + 1} min (RTX 5000 Ada)`;
                  if (rem === 0) return `~${mins} min (RTX 5000 Ada)`;
                  return `~${mins} min ${rem}s (RTX 5000 Ada)`;
                })()}
              </span>
            </span>
            <span className="text-border-strong">•</span>
            <span className="inline-flex items-center gap-1">
              <HardDrive className="w-3 h-3 text-content-muted" />
              <span>{estimate.estimatedVramGb} Go VRAM</span>
            </span>
            {estimate.detectedDialoguesCount > 0 && (
              <>
                <span className="text-border-strong">•</span>
                <span className="text-accent-focus font-medium inline-flex items-center gap-1">
                  <Mic className="w-3 h-3" />
                  <span>{estimate.detectedDialoguesCount} dialogue(s)</span>
                </span>
              </>
            )}
            {estimate.detectedCharacters.length > 0 && (
              <>
                <span className="text-border-strong">•</span>
                <span className="text-status-ok font-semibold font-mono inline-flex items-center gap-1">
                  <User className="w-3 h-3" />
                  <span>{estimate.detectedCharacters.join(' ')}</span>
                </span>
              </>
            )}
          </div>
        )}

        {/* Zone de prompt unifiée style Google Flow */}
        <PromptEditorWithChip
          prompt={current.prompt}
          onPromptChange={(prompt) => {
            updateCurrent({ prompt });
            if (mediaError) setMediaError(null);
          }}
          selectedBrandKit={current.selectedBrandKit}
          onRemoveBrandKit={() => updateCurrent({ selectedBrandKit: null })}
          onOpenBrandKitSelector={() => {
            setShowAddMenu(false);
            setShowSettingsPopover(false);
            setIsBrandKitPopoverOpen(true);
          }}
          onOpenIngredientsPopover={() => {
            setShowAddMenu(false);
            setShowSettingsPopover(false);
            setIsIngredientsPopoverOpen(true);
          }}
          onSubmit={handleSubmit}
          placeholder="Que voulez-vous créer ? (tapez @ pour mentionner un personnage ou un brand kit)"
          extraHeaderActions={
            <button
              type="button"
              aria-label="Réduire la fenêtre de saisie"
              onClick={() => {
                setShowAddMenu(false);
                setShowSettingsPopover(false);
                setIsMinimized(true);
              }}
              title="Réduire la barre de création"
              className="inline-flex items-center justify-center w-6 h-6 rounded-lg text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors"
            >
              <ChevronDown className="w-3.5 h-3.5" />
            </button>
          }
        />

        <BrandKitSelectorPopover
          isOpen={isBrandKitPopoverOpen}
          onOpenChange={setIsBrandKitPopoverOpen}
          brandKits={brandKits}
          selectedBrandKitId={current.selectedBrandKit?.id}
          onSelectBrandKit={(kit) => updateCurrent({ selectedBrandKit: kit })}
          onInspectBrandKit={(kit) => setInspectingKit(kit)}
          onCreateBrandKitClick={() => setIsCreateModalOpen(true)}
        />

        {/* Ligne d'action basse Google Flow : [+] [Agent] à gauche | [Instructions] [Pilule résumé] [↑] à droite */}
        <div className="flex items-center justify-between gap-2 pt-1 min-w-0">
          <div className="relative flex items-center gap-2 shrink-0">
            {/* Bouton [+] d'ajout progressif */}
            <button
              ref={addBtnRef}
              type="button"
              data-testid="dock-add-btn"
              aria-label="Ajouter des ingrédients ou cadres"
              aria-haspopup="dialog"
              aria-expanded={showAddMenu}
              onClick={() => {
                setShowAddMenu((v) => !v);
                setShowSettingsPopover(false);
              }}
              className={`w-9 h-9 rounded-full flex items-center justify-center transition-colors border ${
                showAddMenu
                  ? 'bg-accent text-content-on-accent border-accent'
                  : 'bg-surface-slot hover:bg-surface-hover text-content-primary border-border-subtle'
              }`}
              title="Ajouter des cadres, ingrédients ou brand kit"
            >
              {showAddMenu ? <X className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
            </button>

            {showAddMenu && (
              <div className="absolute bottom-full left-0 mb-2 z-50 animate-in fade-in duration-100">
                <FlowAddMenu
                  activeMode={activeMode}
                  activeProjectName={activeProjectName}
                  characters={characters}
                  brandKits={brandKits}
                  generations={generations}
                  showRefsTray={showRefsStrip}
                  onToggleRefsTray={() => setShowRefsStrip((v) => !v)}
                  onInsertCharacterToken={(token) => {
                    const targetMode = activeModeRef.current;
                    setModeStates((prev) => ({
                      ...prev,
                      [targetMode]: {
                        ...prev[targetMode],
                        prompt: appendPromptToken(prev[targetMode].prompt, token),
                      },
                    }));
                  }}
                  onSelectBrandKit={(kit) => updateCurrent({ selectedBrandKit: kit })}
                  onAttachMediaAsFrame={(mediaUrl, target, mediaKind = 'image') => {
                    const targetMode = activeModeRef.current;
                    if (targetMode === 'image' && mediaKind === 'video') {
                      setMediaError('Impossible d’attacher une vidéo en référence d’image.');
                      return;
                    }
                    setModeStates((prev) => ({
                      ...prev,
                      [targetMode]: {
                        ...prev[targetMode],
                        references: applyMediaReferenceForMode(
                          targetMode,
                          prev[targetMode].references,
                          mediaUrl,
                          target,
                          mediaKind
                        ),
                      },
                    }));
                    setShowRefsStrip(true);
                  }}
                  onUploadLocalFile={
                    apiClient.uploadFile
                      ? (file) => {
                          const targetMode = activeModeRef.current;
                          const mediaKind: 'image' | 'video' =
                            file.type.startsWith('video/') ||
                            /\.(mp4|webm|mov|mkv|avi)$/i.test(file.name)
                              ? 'video'
                              : 'image';
                          if (targetMode === 'image' && mediaKind === 'video') {
                            setMediaError('Sélectionnez une image pour le mode Image.');
                            return;
                          }
                          apiClient
                            .uploadFile(file)
                            .then((res) => {
                              if (!isMountedRef.current) return;
                              const resolvedPath = res?.filePath || res?.url;
                              if (!resolvedPath) {
                                setMediaError('Réponse de téléversement invalide.');
                                return;
                              }
                              setModeStates((prev) => ({
                                ...prev,
                                [targetMode]: {
                                  ...prev[targetMode],
                                  references: applyMediaReferenceForMode(
                                    targetMode,
                                    prev[targetMode].references,
                                    resolvedPath,
                                    'start',
                                    mediaKind
                                  ),
                                },
                              }));
                              setShowRefsStrip(true);
                            })
                            .catch((err) => {
                              if (!isMountedRef.current) return;
                              setMediaError(
                                err instanceof Error
                                  ? err.message
                                  : 'Échec du téléversement du fichier.'
                              );
                            });
                        }
                      : undefined
                  }
                  onOpenCharactersView={onOpenCharactersView}
                  onClose={() => {
                    setShowAddMenu(false);
                    addBtnRef.current?.focus();
                  }}
                />
              </div>
            )}

            {/* Pilule Agent style Google Flow */}
            <button
              type="button"
              role="switch"
              aria-checked={agentEnabled}
              aria-label="Basculer Agent"
              onClick={() => setAgentEnabled(!agentEnabled)}
              className={`h-9 px-3.5 rounded-full text-xs font-semibold flex items-center gap-1.5 border transition-colors ${
                agentEnabled
                  ? 'bg-accent text-content-on-accent border-accent shadow-sm'
                  : 'bg-surface-slot text-content-secondary border-border-subtle hover:text-content-primary hover:bg-surface-hover'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Agent</span>
            </button>
          </div>

          <div className="relative flex items-center justify-end gap-2 min-w-0 flex-1">
            {/* Bouton Instructions pour l'agent */}
            <button
              type="button"
              aria-label="Agent Instructions"
              onClick={() => {
                setShowAddMenu(false);
                setShowSettingsPopover(false);
                setIsAgentDrawerOpen(true);
              }}
              title="Instructions pour l'agent"
              className="h-9 px-2.5 rounded-full bg-surface-slot hover:bg-surface-hover text-content-secondary hover:text-content-primary border border-border-subtle text-xs font-medium flex items-center gap-1.5 transition-colors shrink-0"
            >
              <Sliders className="w-3.5 h-3.5 text-accent-focus" />
              <span className="hidden md:inline">Instructions</span>
              {activeInstructionsCount > 0 && (
                <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-accent-focus/20 text-accent-focus font-mono">
                  {activeInstructionsCount}
                </span>
              )}
            </button>

            {/* Pilule Résumé Cliquable -> ouvre le Popover Unifié flow-prompt-box-settings */}
            <button
              ref={summaryPillRef}
              type="button"
              data-testid="dock-summary-pill"
              aria-haspopup="dialog"
              aria-label={`Réglages : ${activeTabMeta.label}, ${current.model?.name || 'Auto'}`}
              aria-expanded={showSettingsPopover}
              onClick={() => {
                setShowSettingsPopover((v) => !v);
                setShowAddMenu(false);
              }}
              className={`h-9 px-3 rounded-full text-xs font-medium flex items-center gap-1.5 border transition-colors min-w-0 max-w-[210px] sm:max-w-[270px] lg:max-w-[340px] shrink ${
                showSettingsPopover
                  ? 'bg-surface-selected text-content-primary border-border-strong'
                  : 'bg-surface-slot hover:bg-surface-hover text-content-primary border-border-subtle'
              }`}
              title="Réglages de génération (Mode, Modèle, Format, Durée)"
            >
              <ActiveModeIcon className="w-3.5 h-3.5 shrink-0 text-content-secondary" />
              <span className="truncate">
                {[
                  activeTabMeta.label,
                  current.model?.name || 'Auto',
                  activeMode !== 'upscale' && current.model?.type !== 'audio'
                    ? current.parameters.aspectRatio || '16:9'
                    : null,
                  activeMode === 'video' || current.model?.type === 'audio'
                    ? current.parameters.duration || '5s'
                    : null,
                  current.model?.type !== 'audio' ? current.parameters.resolution || null : null,
                  current.batchCount > 1 ? `×${current.batchCount}` : null,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
              <SlidersHorizontal className="w-3.5 h-3.5 shrink-0 text-content-secondary" />
            </button>

            {/* Popover Réglages Unifié ancré au-dessus de la barre (modèle flow-prompt-box-settings) */}
            {showSettingsPopover && (
              <DockSettingsPopover
                modeTabs={modeTabs}
                activeMode={activeMode}
                onSelectMode={(mode) => {
                  setActiveMode(mode);
                  setMediaError(null);
                  if (mode === 'lip_sync' || mode === 'upscale') setShowRefsStrip(true);
                }}
                enginePreference={enginePreference}
                onEngineChange={setEnginePreference}
                model={current.model}
                models={models}
                onModelChange={(model) => {
                  const nextRefs =
                    model.capabilities?.supportsVideoRef === false &&
                    (current.references.videoRefs?.length ?? 0) > 0
                      ? { ...current.references, videoRefs: [] }
                      : current.references;
                  if (model.type === 'audio' && Array.isArray(model.capabilities?.durations) && model.capabilities.durations.length > 0) {
                    const currentDur = current.parameters.duration;
                    const validDur = model.capabilities.durations.includes(currentDur || '')
                      ? currentDur
                      : model.capabilities.durations[0];
                    updateCurrent({
                      model,
                      references: nextRefs,
                      parameters: { ...current.parameters, duration: validDur },
                    });
                    return;
                  }
                  const nextSteps = resolveStepsOnModelChange(
                    current.model?.id,
                    model.id,
                    current.parameters.steps,
                  );
                  updateCurrent({
                    model,
                    references: nextRefs,
                    parameters: { ...current.parameters, steps: nextSteps },
                  });
                }}
                parameters={current.parameters}
                onParametersChange={(params) =>
                  updateCurrent({ parameters: { ...current.parameters, ...params } })
                }
                batchCount={current.batchCount}
                onBatchCountChange={(count) => updateCurrent({ batchCount: count })}
                talkingStyle={current.talkingStyle}
                onTalkingStyleChange={(style) => updateCurrent({ talkingStyle: style })}
                upscaleScale={current.upscaleScale}
                onUpscaleScaleChange={(scale) => updateCurrent({ upscaleScale: scale })}
                upscaleQuality={current.upscaleQuality}
                onUpscaleQualityChange={(quality) => updateCurrent({ upscaleQuality: quality })}
                upscaleFrameRate={current.upscaleFrameRate}
                onUpscaleFrameRateChange={(fps) => updateCurrent({ upscaleFrameRate: fps })}
                negativePrompt={current.negativePrompt}
                onNegativePromptChange={(val) => updateCurrent({ negativePrompt: val })}
                steps={current.parameters.steps ?? 25}
                onStepsChange={(steps) => updateCurrent({ parameters: { ...current.parameters, steps } })}
                showRefsStrip={showRefsStrip}
                onToggleRefsStrip={() => {
                  setShowRefsStrip((v) => !v);
                  setShowSettingsPopover(false);
                }}
                onClose={() => setShowSettingsPopover(false)}
              />
            )}

            {/* Bouton d'envoi rond Google Flow */}
            <button
              type="button"
              aria-label="Submit"
              onClick={handleSubmit}
              disabled={
                !current.model ||
                (!current.prompt.trim() &&
                  activeMode !== 'upscale' &&
                  !(
                    activeMode === 'lip_sync' &&
                    (current.references.videoRefs?.length || current.references.imageRefs?.length) &&
                    current.references.audioRefs?.some(Boolean)
                  )) ||
                isSubmittingMedia
              }
              className="w-9 h-9 flex items-center justify-center rounded-full bg-accent hover:opacity-90 active:scale-95 text-content-on-accent shadow-md transition-all disabled:opacity-40 disabled:cursor-not-allowed flex-shrink-0"
            >
              {isSubmittingMedia ? (
                <span className="w-3.5 h-3.5 border-2 border-content-on-accent/40 border-t-content-on-accent rounded-full animate-spin" />
              ) : (
                <ArrowUp className="w-4 h-4 stroke-[2.5]" />
              )}
            </button>
          </div>
        </div>
      </div>

      <BrandKitCreateModal
        isOpen={isCreateModalOpen} onClose={() => setIsCreateModalOpen(false)}
        onCreateBrandKit={handleCreateBrandKitInternal}
        onSuccess={(createdKit) => {
          setIsCreateModalOpen(false); setInspectingKit(createdKit); updateCurrent({ selectedBrandKit: createdKit });
          onBrandKitCreated?.(createdKit);
        }}
      />
      <BrandKitInspectorModal
        brandKit={inspectingKit} isOpen={Boolean(inspectingKit)} onClose={() => setInspectingKit(null)}
        onSelectBrandKit={(kit) => { updateCurrent({ selectedBrandKit: kit }); setInspectingKit(null); }}
      />
      <AgentInstructionsDrawer
        isOpen={isAgentDrawerOpen}
        onClose={() => setIsAgentDrawerOpen(false)}
        onInstructionsChange={setAgentInstructions}
      />
      <IngredientsPopover
        isOpen={isIngredientsPopoverOpen}
        onClose={() => setIsIngredientsPopoverOpen(false)}
        brandKits={brandKits}
        generations={generations}
        onSelectIngredient={(token, metadata) => {
          const targetMode = activeModeRef.current;
          setModeStates((prev) => {
            const cur = prev[targetMode];
            const nextPrompt = appendPromptToken(cur.prompt, token);
            const nextRefs = applyIngredientMetadataToRefs(
              targetMode,
              cur.references,
              metadata as Record<string, unknown> | undefined
            );
            return {
              ...prev,
              [targetMode]: {
                ...cur,
                prompt: nextPrompt,
                ...(nextRefs ? { references: nextRefs } : {}),
              },
            };
          });
        }}
      />
    </div>
  );
};
