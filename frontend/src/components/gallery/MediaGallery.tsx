import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, Layers, RefreshCw } from 'lucide-react';
import { apiClient } from '../../services/apiClient';
import { isVideoGeneration } from '../../services/mediaUtils';
import type { Generation, TaskStatusEvent } from '../../types/studio';
import { MediaCard } from './MediaCard';
import { SearchAndFilterBar } from './SearchAndFilterBar';
import { TaskProgressCard } from './TaskProgressCard';

export interface ActiveTaskState {
  event: TaskStatusEvent; prompt: string; modelName: string;
}

export interface MediaGalleryProps {
  favoritesOnly: boolean; activeProjectId: string | null;
  railMediaFilter?: 'all' | 'image' | 'video';
  onSelectGeneration: (generation: Generation) => void;
  activeTask?: ActiveTaskState | null; onTaskCancelled?: (taskId: string) => void;
  generations?: Generation[];
  onGenerationsChange?: (updater: (prev: Generation[]) => Generation[]) => void;
  onFavoriteToggled?: (updated: Generation) => void;
  onDeleteGeneration?: (generation: Generation) => void;
  onInjectToCanvas?: (generation: Generation) => void;
  onExtendClip?: (generation: Generation) => void;
  onJumpToClip?: (generation: Generation) => void;
  onUpscaleMedia?: (generation: Generation) => void;
  onLipSyncMedia?: (generation: Generation) => void;
  onRemixMedia?: (generation: Generation) => void;
  onAddToScene?: (generation: Generation) => void;
}

export const MediaGallery: React.FC<MediaGalleryProps> = ({
  favoritesOnly, activeProjectId, railMediaFilter = 'all', onSelectGeneration, activeTask, onTaskCancelled,
  generations: propGenerations, onGenerationsChange, onFavoriteToggled, onDeleteGeneration,
  onInjectToCanvas, onExtendClip, onJumpToClip, onUpscaleMedia, onLipSyncMedia, onRemixMedia, onAddToScene,
}) => {
  const [localGenerations, setLocalGenerations] = useState<Generation[]>([]);
  const generations = propGenerations !== undefined ? propGenerations : localGenerations;
  const updateGenerations = useCallback((updater: (prev: Generation[]) => Generation[]) => {
    if (onGenerationsChange) onGenerationsChange(updater);
    else setLocalGenerations(updater);
  }, [onGenerationsChange]);

  const handleLocalDelete = (deleted: Generation) => {
    updateGenerations((prev) => prev.filter((g) => g.id !== deleted.id));
    onDeleteGeneration?.(deleted);
  };

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryTrigger, setRetryTrigger] = useState(0);
  const [searchValue, setSearchValue] = useState('');
  const [activePills, setActivePills] = useState<string[]>([]);

  useEffect(() => {
    let isMounted = true;
    setLoading(true);
    setError(null);
    apiClient.listGenerations(activeProjectId ? { projectId: activeProjectId } : undefined)
      .then((data) => {
        if (!isMounted) return;
        updateGenerations(() => data);
        setLoading(false);
      })
      .catch((err) => {
        if (!isMounted) return;
        console.error(err);
        updateGenerations(() => []);
        setError('Impossible de charger les créations.');
        setLoading(false);
      });
    return () => { isMounted = false; };
  }, [activeProjectId, updateGenerations, retryTrigger]);

  const activeTaskIds = useMemo(
    () => generations.filter((g) => g.status === 'pending' || g.status === 'running').map((g) => g.id).sort().join(','),
    [generations]
  );

  useEffect(() => {
    if (!activeTaskIds) return;
    const unsubscribers = activeTaskIds.split(',').map((id) =>
      apiClient.subscribeTaskStatus(id, (ev) => {
        updateGenerations((prev) => prev.map((g) => (g.id !== id ? g : {
          ...g,
          status: ev.status,
          progress: ev.progress ?? g.progress,
          filePath: ev.filePath || g.filePath,
        })));
      })
    );
    return () => { unsubscribers.forEach((unsub) => unsub()); };
  }, [activeTaskIds, updateGenerations]);

  const handleTogglePill = (pill: string) => {
    setActivePills((prev) => prev.includes(pill) ? prev.filter((p) => p !== pill) : [...prev, pill]);
  };

  const filteredGenerations = useMemo(() => {
    return generations.filter((gen) => {
      if (favoritesOnly && !gen.isFavorite) return false;
      const isUpscaledVideo =
        gen.mediaType === 'upscale' && isVideoGeneration(gen);
      if (railMediaFilter === 'image' && gen.mediaType !== 'image' && (gen.mediaType !== 'upscale' || isUpscaledVideo)) return false;
      if (railMediaFilter === 'video' && gen.mediaType !== 'video' && gen.mediaType !== 'lip_sync' && !isUpscaledVideo) return false;
      if (searchValue.trim()) {
        const query = searchValue.toLowerCase().trim();
        if (!gen.prompt?.toLowerCase().includes(query) && !gen.modelName?.toLowerCase().includes(query)) return false;
      }
      if (activePills.length > 0) {
        const match = activePills.some((p) => {
          if (p === 'image') return gen.mediaType === 'image';
          if (p === 'video') return gen.mediaType === 'video';
          if (p === 'lip_sync') return gen.mediaType === 'lip_sync';
          if (p === 'upscale') return gen.mediaType === 'upscale';
          if (p === 'chained-series') return Boolean((gen.sequenceTotal && gen.sequenceTotal > 1) || gen.tags?.includes('chained-series'));
          if (p === 'angle-matrix') return Boolean(gen.cameraAngleLabel || gen.tags?.includes('angle-matrix'));
          return gen.mediaType === p;
        });
        if (!match) return false;
      }
      return true;
    });
  }, [generations, favoritesOnly, railMediaFilter, searchValue, activePills]);

  const handleLocalFavorite = (updated: Generation) => {
    updateGenerations((prev) => prev.map((g) => (g.id === updated.id ? { ...g, isFavorite: updated.isFavorite } : g)));
    onFavoriteToggled?.(updated);
  };

  return (
    <div className="w-full flex flex-col gap-6">
      <SearchAndFilterBar searchValue={searchValue} onSearchChange={setSearchValue} activePills={activePills} onTogglePill={handleTogglePill} />
      <div className="w-full min-h-[300px]">
        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            {[1, 2, 3, 4].map((i) => <div key={i} className="aspect-video bg-surface-card rounded-dock animate-pulse border border-border-subtle" />)}
          </div>
        ) : error ? (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <AlertCircle className="w-10 h-10 text-status-error mb-3" />
            <h3 className="text-sm font-semibold text-content-primary">{error}</h3>
            <button type="button" onClick={() => setRetryTrigger((c) => c + 1)} className="mt-4 px-4 py-2 text-xs font-medium rounded-lg bg-accent text-content-on-accent hover:opacity-90 transition-opacity flex items-center gap-1.5 shadow-sm">
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Réessayer</span>
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            {activeTask && (
              <TaskProgressCard event={activeTask.event} prompt={activeTask.prompt} modelName={activeTask.modelName} onCancelled={(id) => onTaskCancelled?.(id)} />
            )}
            {filteredGenerations.map((gen) => (
              <MediaCard
                key={gen.id}
                generation={gen}
                onSelect={onSelectGeneration}
                onFavoriteToggled={handleLocalFavorite}
                onDelete={handleLocalDelete}
                onInjectToCanvas={onInjectToCanvas}
                onExtendClip={onExtendClip}
                onJumpToClip={onJumpToClip}
                onUpscaleMedia={onUpscaleMedia}
                onLipSyncMedia={onLipSyncMedia}
                onRemixMedia={onRemixMedia}
                onAddToScene={onAddToScene}
              />
            ))}
          </div>
        )}
        {!loading && !error && !activeTask && filteredGenerations.length === 0 && (
          <div className="flex flex-col items-center justify-center py-16 text-center text-content-muted">
            <Layers className="w-12 h-12 text-content-muted/50 mb-3 stroke-[1.5]" />
            <h3 className="text-sm font-semibold text-content-primary">Aucune création</h3>
            <p className="text-xs text-content-secondary mt-1 max-w-sm">Aucun média ne correspond à vos critères de recherche ou de filtre.</p>
          </div>
        )}
      </div>
    </div>
  );
};
