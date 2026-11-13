import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Loader2, XCircle } from 'lucide-react';
import { MediaGallery, type ActiveTaskState } from './components/gallery/MediaGallery';
import { MediaPlayerModal } from './components/gallery/MediaPlayerModal';
import { TopNavBar } from './components/header/TopNavBar';
import { FloatingPromptDock } from './components/dock/FloatingPromptDock';
import { ProjectsHome } from './components/projects/ProjectsHome';
import { StudioSidePanel } from './components/studio/StudioSidePanel';
import { FlowNavRail, type FlowNavItem } from './components/studio/FlowNavRail';
import { StoryboardTimeline } from './components/canvas/StoryboardTimeline';
import { CharactersModal } from './components/characters/CharactersModal';
import { FlowCharactersView } from './components/characters/FlowCharactersView';
import { BrandKitCreateModal } from './components/brand-kit/BrandKitCreateModal';
import { BrandKitInspectorModal } from './components/brand-kit/BrandKitInspectorModal';
import { useTheme } from './hooks/useTheme';
import { apiClient, getMediaFileUrl, getMediaThumbnailUrl } from './services/apiClient';
import type {
  Generation,
  ModelDefinition,
  BrandKit,
  Project,
  GenerationSubmitRequest,
  GenerationSubmitResponse,
  TaskStatusEvent,
  CanvasAssetLayer,
  StorySegmentResponse,
} from './types/studio';

export default function App(): React.ReactElement {
  const { theme, toggleTheme } = useTheme();
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [activeProjectName, setActiveProjectName] = useState<string | null>(null);
  const [showProjectsOverview, setShowProjectsOverview] = useState<boolean>(false);
  const [sidePanelTab, setSidePanelTab] = useState<'ingredients' | 'assistant' | null>(null);
  const [railNav, setRailNav] = useState<FlowNavItem>('all');
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [pendingPromptToken, setPendingPromptToken] = useState<string | null>(null);
  const [isCharactersModalOpen, setIsCharactersModalOpen] = useState(false);
  const [charactersRefreshKey, setCharactersRefreshKey] = useState(0);
  const [isBrandKitCreateOpen, setIsBrandKitCreateOpen] = useState(false);
  const [inspectingBrandKit, setInspectingBrandKit] = useState<BrandKit | null>(null);
  const [scenebuilderOpen, setScenebuilderOpen] = useState<boolean>(false);
  const [sceneSegments, setSceneSegments] = useState<StorySegmentResponse[]>([]);
  const [sceneOverview, setSceneOverview] = useState<string>('');
  const [selectedGeneration, setSelectedGeneration] = useState<Generation | null>(null);
  const [remixContext, setRemixContext] = useState<Generation | null>(null);
  const [generations, setGenerations] = useState<Generation[]>([]);
  const [models, setModels] = useState<ModelDefinition[]>([]);
  const [brandKits, setBrandKits] = useState<BrandKit[]>([]);
  const [activeTask, setActiveTask] = useState<ActiveTaskState | null>(null);
  const taskUnsubRef = useRef<(() => void) | null>(null);
  const bannerTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const settledTaskIdsRef = useRef<Set<string>>(new Set());
  const isMountedRef = useRef(true);

  const clearBannerTimer = useCallback(() => {
    if (bannerTimerRef.current) {
      clearTimeout(bannerTimerRef.current);
      bannerTimerRef.current = null;
    }
  }, []);

  const clearTaskSubscription = useCallback(() => {
    if (taskUnsubRef.current) {
      taskUnsubRef.current();
      taskUnsubRef.current = null;
    }
  }, []);

  const subscribeToTask = useCallback(
    (taskId: string, prompt: string, modelName: string, initialProgress = 5) => {
      clearTaskSubscription();
      clearBannerTimer();

      const initialTask: ActiveTaskState = {
        event: {
          taskId,
          status: 'running',
          progress: initialProgress,
          step: 'Traitement en cours sur le GPU...',
        },
        prompt,
        modelName,
      };
      setActiveTask(initialTask);

      if (apiClient.subscribeTaskStatus) {
        const unsub = apiClient.subscribeTaskStatus(
          taskId,
          (evt: TaskStatusEvent) => {
            if (!isMountedRef.current) return;
            setActiveTask((prev) => {
              if (!prev || prev.event.taskId !== taskId) return prev;
              return { ...prev, event: evt };
            });

            if (evt.type === 'segment_completed') {
              if (apiClient.listGenerations) {
                const targetId = activeProjectIdRef.current;
                apiClient.listGenerations(targetId ? { projectId: targetId } : undefined)
                  .then((updated) => {
                    if (isMountedRef.current && activeProjectIdRef.current === targetId) {
                      setGenerations(updated);
                    }
                  })
                  .catch(() => {});
              }
            }

            if (evt.status === 'completed' && evt.type !== 'segment_completed') {
              settledTaskIdsRef.current.add(taskId);
              if (evt.taskId) settledTaskIdsRef.current.add(evt.taskId);
              if (taskUnsubRef.current === unsub) {
                taskUnsubRef.current();
                taskUnsubRef.current = null;
              }
              clearBannerTimer();
              bannerTimerRef.current = setTimeout(() => {
                bannerTimerRef.current = null;
                if (!isMountedRef.current) return;
                setActiveTask(null);
                if (apiClient.listGenerations) {
                  const targetId = activeProjectIdRef.current;
                  apiClient.listGenerations(targetId ? { projectId: targetId } : undefined)
                    .then((updated) => {
                      if (isMountedRef.current && activeProjectIdRef.current === targetId) {
                        setGenerations(updated);
                      }
                    })
                    .catch(() => {});
                }
              }, 1200);
            } else if (evt.status === 'failed' || evt.status === 'cancelled') {
              settledTaskIdsRef.current.add(taskId);
              if (evt.taskId) settledTaskIdsRef.current.add(evt.taskId);
              if (taskUnsubRef.current === unsub) {
                taskUnsubRef.current();
                taskUnsubRef.current = null;
              }
              clearBannerTimer();
              bannerTimerRef.current = setTimeout(() => {
                bannerTimerRef.current = null;
                if (!isMountedRef.current) return;
                setActiveTask(null);
                if (apiClient.listGenerations) {
                  const targetId = activeProjectIdRef.current;
                  apiClient.listGenerations(targetId ? { projectId: targetId } : undefined)
                    .then((updated) => {
                      if (isMountedRef.current && activeProjectIdRef.current === targetId) {
                        setGenerations(updated);
                      }
                    })
                    .catch(() => {});
                }
              }, 2500);
            }
          },
          (err) => {
            console.warn('Erreur SSE statut tâche:', err);
          }
        );
        taskUnsubRef.current = unsub;
      }
    },
    [clearBannerTimer, clearTaskSubscription]
  );

  useEffect(() => {
    if (activeTask || taskUnsubRef.current) return;
    const isRunningPending = (g: Generation) =>
      (g.status === 'running' || g.status === 'pending') &&
      !settledTaskIdsRef.current.has(g.id) &&
      (!g.sequenceId || !settledTaskIdsRef.current.has(g.sequenceId));
    const running =
      generations.find((g) => isRunningPending(g) && (!g.sequenceIndex || g.sequenceIndex === 1)) ||
      generations.find(isRunningPending);

    if (running) {
      subscribeToTask(
        running.sequenceId || running.id,
        running.prompt,
        running.modelName || running.modelId,
        running.progress || 10
      );
    }
  }, [generations, activeTask, subscribeToTask]);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      clearTaskSubscription();
      clearBannerTimer();
    };
  }, [clearTaskSubscription, clearBannerTimer]);

  useEffect(() => {
    let cancelled = false;
    if (apiClient.listModels) {
      apiClient
        .listModels()
        .then((res) => {
          if (!cancelled && isMountedRef.current) setModels(res);
        })
        .catch((err) => {
          console.warn('Chargement des modèles impossible:', err);
        });
    }
    if (apiClient.listBrandKits) {
      apiClient
        .listBrandKits()
        .then((res) => {
          if (!cancelled && isMountedRef.current) setBrandKits(res);
        })
        .catch((err) => {
          console.warn('Chargement des Brand Kits impossible:', err);
        });
    }
    return () => {
      cancelled = true;
    };
  }, []);

  const handleRemix = (gen: Generation) => {
    setRemixContext(gen);
    setSelectedGeneration(null);
  };

  const handleExtendClip = (gen: Generation) => {
    setSelectedGeneration(null);
    const sourceUrl = getMediaFileUrl(gen);
    setRemixContext({
      ...gen,
      mediaType: 'video',
      prompt: `${gen.prompt} — continuation fluide de la scène`,
      references: {
        ...gen.references,
        videoRefs: [sourceUrl],
      },
    });
  };

  const handleJumpToClip = (gen: Generation) => {
    setSelectedGeneration(null);
    const sourceUrl = getMediaFileUrl(gen);
    const anchorFrame = getMediaThumbnailUrl(gen);
    setRemixContext({
      ...gen,
      mediaType: 'video',
      prompt: `${gen.prompt} — plan suivant`,
      references: {
        ...gen.references,
        startFrame: anchorFrame,
        videoRefs: [sourceUrl],
      },
    });
  };

  const handleAddToScene = (gen: Generation) => {
    const durationNum = parseFloat(String(gen.parameters?.duration || '5').replace('s', '')) || 5.0;
    const mappedStatus: 'pending' | 'running' | 'completed' | 'failed' =
      gen.status === 'cancelled' ? 'failed' : gen.status || 'completed';
    setSceneSegments((prev) => [
      ...prev,
      {
        index: prev.length + 1,
        durationSec: durationNum,
        actionPrompt: gen.prompt,
        shotType: gen.parameters?.cameraMotion || 'Plan cinéma',
        compiledPrompt: gen.compiledPrompt || gen.prompt,
        characterIds: [],
        characterAnchors: [],
        status: mappedStatus,
      },
    ]);
    setScenebuilderOpen(true);
  };

  const handleApplyStoryboardSegments = (
    segments: StorySegmentResponse[],
    overview: string,
    _totalDurationSec?: number
  ) => {
    setSceneSegments(segments);
    setSceneOverview(overview);
    setScenebuilderOpen(true);
  };

  const handleInsertPromptToken = (token: string) => {
    if (railNav === 'characters') {
      setPendingPromptToken(token);
      setRailNav('all');
      return;
    }
    window.dispatchEvent(
      new CustomEvent('jeremie-ai-studio:insert-prompt-token', { detail: { token } })
    );
  };

  useEffect(() => {
    if (railNav !== 'characters' && pendingPromptToken) {
      window.dispatchEvent(
        new CustomEvent('jeremie-ai-studio:insert-prompt-token', {
          detail: { token: pendingPromptToken },
        })
      );
      setPendingPromptToken(null);
    }
  }, [railNav, pendingPromptToken]);

  const handleSelectRailNav = (nav: FlowNavItem) => {
    if (nav === 'scenes') {
      setScenebuilderOpen((prev) => !prev);
      if (railNav === 'characters') {
        setRailNav('all');
      }
      return;
    }
    setRailNav(nav);
  };

  const resetProjectTransientState = useCallback(() => {
    clearTaskSubscription();
    clearBannerTimer();
    settledTaskIdsRef.current.clear();
    setActiveTask(null);
    setSidePanelTab(null);
    setGenerations([]);
    setSceneSegments([]);
    setSceneOverview('');
    setScenebuilderOpen(false);
    setSelectedGeneration(null);
    setRemixContext(null);
    setPendingPromptToken(null);
  }, [clearBannerTimer, clearTaskSubscription]);

  const handleOpenProjectFromHome = (project: Project) => {
    resetProjectTransientState();
    setActiveProjectId(project.id);
    setActiveProjectName(project.name);
    setRailNav('all');
    setShowProjectsOverview(false);
  };

  const handleBackToProjectsHome = () => {
    resetProjectTransientState();
    setActiveProjectId(null);
    setActiveProjectName(null);
    setShowProjectsOverview(true);
  };

  const handleGenerateStoryboardPlan = async (
    segment: StorySegmentResponse
  ): Promise<GenerationSubmitResponse | void> => {
    const defaultVideoModel = models.find((m) => m.type === 'video');
    if (!defaultVideoModel) return;
    return await handleSubmitGeneration({
      modelId: defaultVideoModel.id,
      prompt: segment.compiledPrompt || segment.actionPrompt,
      type: 'video',
      parameters: {
        aspectRatio: '16:9',
        resolution: '1080p',
        duration: `${Math.round(segment.durationSec || 5)}s`,
        seed: -1,
        enhance: true,
      },
      references: { imageRefs: [], videoRefs: [], audioRefs: [] },
      projectId: activeProjectId,
    });
  };

  const handleGenerateAllStoryboardPlans = async () => {
    const targetProjectId = activeProjectIdRef.current;
    for (const seg of sceneSegments) {
      if (activeProjectIdRef.current !== targetProjectId || !isMountedRef.current) break;
      try {
        await handleGenerateStoryboardPlan(seg);
      } catch (err) {
        console.error('Échec génération plan Scenebuilder:', err);
        break;
      }
    }
  };

  const handleUpscale = (gen: Generation) => {
    setSelectedGeneration(null);
    setRemixContext({
      ...gen,
      mediaType: 'upscale',
      references: {
        ...gen.references,
        upscaleSource: getMediaFileUrl(gen),
        upscaleSourceType: gen.mediaType === 'video' ? 'video' : 'image',
        upscaleSourceFilename: gen.filePath ? gen.filePath.split('/').pop() : `${gen.id}.mp4`,
      },
      parameters: {
        ...gen.parameters,
        resolution: '4K',
        upscaleScale: '2x',
      },
    });
  };

  const handleLipSync = (gen: Generation) => {
    setSelectedGeneration(null);
    const sourceUrl = getMediaFileUrl(gen);
    const isVideoGen =
      gen.mediaType === 'video' ||
      gen.mediaType === 'lip_sync' ||
      Boolean(gen.filePath?.toLowerCase().endsWith('.mp4'));
    setRemixContext({
      ...gen,
      mediaType: 'lip_sync',
      references: {
        ...gen.references,
        videoRefs: isVideoGen ? [sourceUrl] : [],
        imageRefs: isVideoGen ? [] : [sourceUrl],
      },
    });
  };

  const handleFavoriteToggled = (updated: Generation) => {
    setGenerations((prev) => prev.map((g) => (g.id === updated.id ? updated : g)));
    setSelectedGeneration((prev) => (prev && prev.id === updated.id ? updated : prev));
  };

  const activeProjectIdRef = useRef(activeProjectId);
  useEffect(() => { activeProjectIdRef.current = activeProjectId; }, [activeProjectId]);

  const handleCancelActiveTask = async (taskId: string) => {
    try {
      if (apiClient.cancelTask) {
        await apiClient.cancelTask(taskId);
      }
    } catch (err) {
      console.error('Erreur annulation tâche:', err);
    } finally {
      clearTaskSubscription();
      clearBannerTimer();
      setActiveTask(null);
    }
  };

  const handleSubmitGeneration = async (
    req: GenerationSubmitRequest
  ): Promise<GenerationSubmitResponse | void> => {
    if (!apiClient.submitGeneration) return;
    try {
      const res = await apiClient.submitGeneration(req);
      const taskId = res.taskId || res.generationId || '';
      const modelDef = models.find((m) => m.id === req.modelId);
      const modelName = modelDef?.name || req.modelId;

      if (taskId) {
        subscribeToTask(taskId, req.prompt, modelName, 5);
      }
      return res;
    } catch (err) {
      console.error('Erreur soumission génération:', err);
      throw err;
    }
  };

  const handleCreateBrandKit = async (data: {
    source: 'blank' | 'website' | 'files'; name: string; overview?: string; url?: string; files?: File[];
  }): Promise<BrandKit> => {
    const created = await apiClient.createBrandKit(data);
    setBrandKits((prev) => [created, ...prev.filter((k) => k.id !== created.id)]);
    return created;
  };

  const handleClearRemix = useCallback(() => setRemixContext(null), []);

  const handleDeleteGeneration = (deleted: Generation) => {
    setGenerations((prev) => prev.filter((g) => g.id !== deleted.id));
    setSelectedGeneration((prev) => (prev?.id === deleted.id ? null : prev));
  };

  const handleInjectToCanvas = useCallback((generation: Generation) => {
    const is3D =
      generation.mediaType === '3d' ||
      generation.mediaType === 'mesh_3d' ||
      Boolean(
        generation.parameters?.characterAnchors &&
          Object.keys(generation.parameters.characterAnchors).length > 0
      );
    const isVideo = generation.mediaType === 'video' || generation.mediaType === 'lip_sync';
    const isAudio = generation.mediaType === 'audio';
    const layerType: 'mesh_3d' | 'video' | 'image' | 'audio' = is3D
      ? 'mesh_3d'
      : isVideo
      ? 'video'
      : isAudio
      ? 'audio'
      : 'image';

    const newLayer: CanvasAssetLayer = {
      id: `layer-${generation.id}`,
      name: generation.prompt ? generation.prompt.slice(0, 32) : `Média ${generation.mediaType}`,
      type: layerType,
      taskId: generation.id,
      fileUrl: getMediaFileUrl(generation),
      status: 'ready',
    };

    window.dispatchEvent(
      new CustomEvent('jeremie-ai-studio:inject-canvas-asset', { detail: newLayer })
    );
    setSidePanelTab('ingredients');
  }, []);

  const isProjectView = Boolean(activeProjectId) && !showProjectsOverview;

  return (
    <div
      className="min-h-screen bg-surface-base text-content-primary flex flex-col font-sans selection:bg-accent-focus selection:text-content-on-accent"
      data-remix-active={Boolean(remixContext)}
      data-theme={theme}
    >
      {/* Barre supérieure unifiée (style Google Flow) */}
      <TopNavBar
        favoritesOnly={favoritesOnly}
        onToggleFavorites={() => setFavoritesOnly((prev) => !prev)}
        isProjectView={isProjectView}
        activeProjectName={activeProjectName}
        onBackToProjectsHome={handleBackToProjectsHome}
        theme={theme}
        onToggleTheme={toggleTheme}
        scenebuilderOpen={scenebuilderOpen}
        onToggleScenebuilder={() => setScenebuilderOpen((prev) => !prev)}
        scenebuilderCount={sceneSegments.length}
        sidePanelTab={sidePanelTab}
        onToggleSidePanel={(tab) => setSidePanelTab((prev) => (prev === tab ? null : tab))}
      />

      <>
          {/* Bannière de progression globale temps réel pour tout traitement */}
          {activeTask && (
            <aside
              aria-label="Traitement en cours"
              data-testid="global-progress-banner"
              className="sticky top-3 z-40 max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 mb-2 animate-in fade-in slide-in-from-top-2 duration-200"
            >
              <div className="bg-surface-card/95 backdrop-blur-md rounded-2xl border border-border-strong shadow-xl p-4 flex flex-col space-y-2.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    <div className="w-8 h-8 rounded-full bg-surface-selected flex items-center justify-center flex-shrink-0">
                      <Loader2 className="w-4 h-4 text-accent-focus animate-spin" />
                    </div>
                    <div>
                      <div className="flex items-center space-x-2">
                        <span className="text-xs font-bold text-content-primary uppercase tracking-wider">
                          Traitement en cours
                        </span>
                        <span className="text-[11px] font-mono font-semibold px-2 py-0.5 rounded-full bg-surface-selected text-accent-focus">
                          {activeTask.modelName}
                        </span>
                      </div>
                      <p className="text-xs text-content-secondary truncate max-w-xl" title={activeTask.prompt}>
                        {activeTask.prompt}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center space-x-3.5">
                    <span className="text-base font-mono font-extrabold text-accent-focus">
                      {Math.min(100, Math.max(0, activeTask.event.progress || 0))}%
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCancelActiveTask(activeTask.event.taskId)}
                      aria-label="Annuler le traitement en cours"
                      className="px-3 py-1.5 text-xs font-semibold text-status-error hover:opacity-90 bg-status-error/10 rounded-lg border border-status-error/30 transition-colors flex items-center space-x-1 shadow-sm"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      <span>Annuler</span>
                    </button>
                  </div>
                </div>

                {/* Barre de progression avec tokens sémantiques */}
                <div className="w-full bg-surface-sunken rounded-full h-2.5 overflow-hidden relative">
                  <div
                    className="bg-accent-focus h-2.5 rounded-full transition-all duration-300 relative overflow-hidden"
                    style={{ width: `${Math.min(100, Math.max(0, activeTask.event.progress || 0))}%` }}
                  />
                </div>

                <div className="flex items-center justify-between text-[11px] text-content-muted font-mono">
                  <span className="truncate max-w-md">{activeTask.event.step || 'Calcul en cours sur GPU...'}</span>
                  <span>Tâche : {activeTask.event.taskId}</span>
                </div>
              </div>
            </aside>
          )}

          {/* Zone centrale : Accueil Projets OU Espace Projet (Rail gauche Flow + Contenu + Dock + Panneau latéral) */}
          <div className={`flex-1 flex w-full mx-auto ${isProjectView ? '' : 'max-w-7xl'}`}>
            {isProjectView && (
              <FlowNavRail
                activeNav={railNav}
                collapsed={railCollapsed}
                onToggleCollapse={() => setRailCollapsed((prev) => !prev)}
                onSelectNav={handleSelectRailNav}
                scenebuilderOpen={scenebuilderOpen}
                sceneCount={sceneSegments.length}
                sidePanelTab={sidePanelTab}
                onOpenIngredients={() =>
                  setSidePanelTab((prev) => (prev === 'ingredients' ? null : 'ingredients'))
                }
                onOpenAssistant={() =>
                  setSidePanelTab((prev) => (prev === 'assistant' ? null : 'assistant'))
                }
                onOpenBrandKitCreate={() => setIsBrandKitCreateOpen(true)}
                onOpenNewCharacter={() => setRailNav('characters')}
              />
            )}

            <main className="flex-1 min-w-0 px-4 sm:px-6 lg:px-8 py-6 space-y-6">
              {!isProjectView && <h1 className="sr-only">Jeremie AI Studio</h1>}

              {!isProjectView ? (
                <ProjectsHome
                  onOpenProject={handleOpenProjectFromHome}
                  onRemixExample={(prompt, mode) => {
                    resetProjectTransientState();
                    setActiveProjectId('proj_uncategorized');
                    setActiveProjectName('Non classé');
                    setRailNav('all');
                    setShowProjectsOverview(false);
                    setRemixContext({
                      id: `ex_${Date.now()}`,
                      status: 'completed',
                      mediaType: mode,
                      prompt,
                      modelId: mode === 'video' ? 'wan-2.2-i2v-14b-lightx2v' : 'flux-1-kontext-dev',
                      modelName: mode === 'video' ? 'Wan 2.2 I2V 14B' : 'FLUX.1 Kontext',
                      isFavorite: false,
                      parameters: { seed: -1, aspectRatio: '16:9', resolution: '1080p', duration: '5s' },
                      references: {},
                      createdAt: new Date().toISOString(),
                    });
                  }}
                />
              ) : railNav === 'characters' ? (
                <FlowCharactersView
                  onBackToProject={() => setRailNav('all')}
                  onInsertCharacterToken={(token) => {
                    handleInsertPromptToken(token);
                  }}
                  onCharactersChanged={() => setCharactersRefreshKey((k) => k + 1)}
                />
              ) : (
                <>
                  {/* Scenebuilder / Timeline repliable directement dans le Studio */}
                  {scenebuilderOpen && (
                    sceneSegments.length > 0 ? (
                      <StoryboardTimeline
                        segments={sceneSegments}
                        totalDurationSec={sceneSegments.reduce((acc, s) => acc + (s.durationSec || 5), 0)}
                        sceneOverview={sceneOverview || 'Séquence assemblée dans le Scenebuilder'}
                        onGeneratePlan={handleGenerateStoryboardPlan}
                        onGenerateAllPlans={handleGenerateAllStoryboardPlans}
                      />
                    ) : (
                      <div
                        data-testid="scenebuilder-empty-state"
                        className="p-4 rounded-2xl bg-surface-card border border-border-subtle flex items-center justify-between gap-3 text-xs text-content-secondary"
                      >
                        <span>
                          Scenebuilder vide — utilisez l’onglet <strong>Assistant</strong> pour découper une idée en plans enchaînés.
                        </span>
                        <button
                          type="button"
                          onClick={() => setSidePanelTab('assistant')}
                          className="h-8 px-3 rounded-xl bg-surface-slot hover:bg-surface-hover text-content-primary font-medium border border-border-subtle shrink-0"
                        >
                          Ouvrir Assistant
                        </button>
                      </div>
                    )
                  )}

                  <MediaGallery
                    favoritesOnly={favoritesOnly}
                    activeProjectId={activeProjectId}
                    railMediaFilter={
                      railNav === 'image' || railNav === 'video' ? railNav : 'all'
                    }
                    onSelectGeneration={setSelectedGeneration}
                    generations={generations}
                    onGenerationsChange={setGenerations}
                    onFavoriteToggled={handleFavoriteToggled}
                    onDeleteGeneration={handleDeleteGeneration}
                    onInjectToCanvas={handleInjectToCanvas}
                    onExtendClip={handleExtendClip}
                    onJumpToClip={handleJumpToClip}
                    onAddToScene={handleAddToScene}
                    onUpscaleMedia={handleUpscale}
                    onLipSyncMedia={handleLipSync}
                    onRemixMedia={handleRemix}
                    activeTask={activeTask}
                    onTaskCancelled={handleCancelActiveTask}
                  />

                  {/* Floating Prompt Dock modulaire adaptatif (centré dans l'espace projet, zéro chevauchement accueil) */}
                  <FloatingPromptDock
                    models={models}
                    brandKits={brandKits}
                    generations={generations}
                    activeProjectId={activeProjectId}
                    activeProjectName={activeProjectName}
                    remixContext={remixContext}
                    onClearRemix={handleClearRemix}
                    onSubmitGeneration={handleSubmitGeneration}
                    onCreateBrandKit={handleCreateBrandKit}
                    onOpenCharactersView={() => setRailNav('characters')}
                  />
                </>
              )}
            </main>

            {isProjectView && (
              <StudioSidePanel
                activeTab={sidePanelTab}
                onTabChange={setSidePanelTab}
                brandKits={brandKits}
                generations={generations}
                onInsertToken={handleInsertPromptToken}
                onOpenCharactersModal={() => setIsCharactersModalOpen(true)}
                onOpenCreateBrandKit={() => setIsBrandKitCreateOpen(true)}
                charactersRefreshKey={charactersRefreshKey}
                onApplyStoryboardSegments={handleApplyStoryboardSegments}
              />
            )}
          </div>
        </>

      {/* Modale d'inspection grand format */}
      <MediaPlayerModal
        generation={selectedGeneration}
        isOpen={Boolean(selectedGeneration)}
        onClose={() => setSelectedGeneration(null)}
        onRemix={handleRemix}
        onUpscale={handleUpscale}
        onLipSync={handleLipSync}
        onFavoriteToggled={handleFavoriteToggled}
        onDelete={handleDeleteGeneration}
        onInjectToCanvas={handleInjectToCanvas}
      />

      {/* Modale de gestion des Personnages (@) */}
      <CharactersModal
        isOpen={isCharactersModalOpen}
        onClose={() => {
          setIsCharactersModalOpen(false);
          setCharactersRefreshKey((k) => k + 1);
        }}
        onSelectCharacterToken={handleInsertPromptToken}
      />

      {/* Modales Brand Kit (création et inspection depuis le panneau Ingrédients) */}
      <BrandKitCreateModal
        isOpen={isBrandKitCreateOpen}
        onClose={() => setIsBrandKitCreateOpen(false)}
        onCreateBrandKit={handleCreateBrandKit}
        onSuccess={(createdKit) => {
          setIsBrandKitCreateOpen(false);
          setInspectingBrandKit(createdKit);
        }}
      />
      <BrandKitInspectorModal
        brandKit={inspectingBrandKit}
        isOpen={Boolean(inspectingBrandKit)}
        onClose={() => setInspectingBrandKit(null)}
        onSelectBrandKit={(kit) => {
          window.dispatchEvent(
            new CustomEvent('jeremie-ai-studio:select-brand-kit', { detail: { kit } })
          );
          setInspectingBrandKit(null);
        }}
      />
    </div>
  );
}
