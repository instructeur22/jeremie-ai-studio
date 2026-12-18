import React, { useEffect, useRef, useState } from 'react';
import {
  Camera,
  Film,
  Layers,
  Mic,
  Sparkles,
  Star,
  Trash2,
  Volume2,
  AlertTriangle,
  StepForward,
  SkipForward,
  Maximize2,
  Repeat2,
} from 'lucide-react';
import { apiClient, getMediaFileUrl, getMediaThumbnailUrl } from '../../services/apiClient';
import { isVideoGeneration } from '../../services/mediaUtils';
import type { Generation } from '../../types/studio';

export interface MediaCardProps {
  generation: Generation;
  onSelect: (generation: Generation) => void;
  onFavoriteToggled?: (generation: Generation) => void;
  onDelete?: (generation: Generation) => void;
  onInjectToCanvas?: (generation: Generation) => void;
  onExtendClip?: (generation: Generation) => void;
  onJumpToClip?: (generation: Generation) => void;
  onUpscaleMedia?: (generation: Generation) => void;
  onLipSyncMedia?: (generation: Generation) => void;
  onRemixMedia?: (generation: Generation) => void;
  onAddToScene?: (generation: Generation) => void;
}

export const MediaCard: React.FC<MediaCardProps> = ({
  generation,
  onSelect,
  onFavoriteToggled,
  onDelete,
  onInjectToCanvas,
  onExtendClip,
  onJumpToClip,
  onUpscaleMedia,
  onLipSyncMedia,
  onRemixMedia,
  onAddToScene,
}) => {
  const [imgFailed, setImgFailed] = useState(false);
  const [isFavorite, setIsFavorite] = useState(generation.isFavorite);
  const [isUpdatingFavorite, setIsUpdatingFavorite] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    setIsFavorite(generation.isFavorite);
  }, [generation.isFavorite]);

  const handleToggleFavorite = async (e: React.MouseEvent | React.KeyboardEvent) => {
    e.stopPropagation();
    if (isUpdatingFavorite) return;
    setIsUpdatingFavorite(true);
    try {
      const res = await apiClient.toggleFavorite(generation.id);
      setIsFavorite(res.isFavorite);
      onFavoriteToggled?.({ ...generation, isFavorite: res.isFavorite });
    } catch (err) { console.error('Failed to toggle favorite:', err); }
    finally { setIsUpdatingFavorite(false); }
  };

  const handleDelete = async (e: React.MouseEvent | React.KeyboardEvent) => {
    e.stopPropagation();
    if (!window.confirm('Supprimer définitivement cette création ?')) return;
    try {
      await apiClient.deleteGeneration(generation.id);
      onDelete?.(generation);
    } catch (err) { console.error('Failed to delete generation:', err); }
  };

  const _videoExtRe = /\.(?:mp4|mov|webm|mkv|avi)(?:$|[?#])/i;
  const isVideoMedia =
    generation.mediaType === 'video' ||
    generation.mediaType === 'lip_sync' ||
    (generation.mediaType === 'upscale' && (
      Boolean(generation.filePath && _videoExtRe.test(generation.filePath)) ||
      generation.references?.upscaleSourceType === 'video'
    ));

  const handleMouseEnter = () => { if (isVideoMedia && videoRef.current) videoRef.current.play().catch(() => {}); };
  const handleMouseLeave = () => { if (isVideoMedia && videoRef.current) { videoRef.current.pause(); videoRef.current.currentTime = 0; } };
  const is4K = generation.mediaType === 'upscale' || generation.parameters?.resolution?.toLowerCase().includes('4k');
  const fileUrl = getMediaFileUrl(generation);
  const thumbUrl = getMediaThumbnailUrl(generation);
  const hasImagePoster = Boolean(
    thumbUrl &&
      !_videoExtRe.test(thumbUrl) &&
      (Boolean(generation.thumbnailPath) || thumbUrl !== fileUrl),
  );

  return (
    <article
      data-testid={`media-card-${generation.id}`}
      onClick={() => onSelect(generation)}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      className="group relative bg-surface-card rounded-dock border border-border-subtle hover:border-border-strong shadow-sm transition-all cursor-pointer overflow-hidden flex flex-col"
    >
      <div className="relative aspect-video w-full bg-surface-sunken overflow-hidden flex items-center justify-center">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onSelect(generation);
          }}
          aria-label={`Inspecter ${generation.prompt}`}
          className="w-full h-full flex items-center justify-center focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-focus"
        >
        {generation.status === 'failed' ? (
          <div className="w-full h-full flex flex-col items-center justify-center bg-rose-950/30 p-4 text-center">
            <AlertTriangle className="w-7 h-7 text-status-error mb-1" />
            <span className="text-xs font-bold text-status-error">Échec du rendu</span>
            <span className="text-[10px] text-content-secondary line-clamp-2 mt-1" title={generation.errorMessage || 'Erreur GPU'}>
              {generation.errorMessage ? generation.errorMessage.slice(0, 90) : 'Paramètre non supporté'}
            </span>
          </div>
        ) : (
          <>
            {!isVideoMedia && generation.mediaType !== 'audio' && (
              imgFailed ? (
                <div className="w-full h-full flex flex-col items-center justify-center bg-surface-slot text-content-muted p-4 text-center">
                  <Film className="w-7 h-7 opacity-50 mb-1" />
                  <span className="text-[11px]">Aperçu indisponible</span>
                </div>
              ) : (
                <img
                  src={thumbUrl}
                  alt={generation.prompt}
                  loading="lazy"
                  onError={() => setImgFailed(true)}
                  className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                />
              )
            )}
            {isVideoMedia && (
              <div className="relative w-full h-full">
                <video
                  ref={videoRef}
                  src={fileUrl}
                  poster={hasImagePoster ? thumbUrl : undefined}
                  preload={hasImagePoster ? 'none' : 'metadata'}
                  muted
                  loop
                  playsInline
                  className="w-full h-full object-cover"
                />
                {generation.mediaType === 'lip_sync' && (
                  <div className="absolute top-2 left-2 bg-purple-600/90 text-white text-[10px] font-semibold px-2 py-0.5 rounded-full flex items-center gap-1 shadow-sm"><Mic className="w-3 h-3" /><span>Lip Sync</span></div>
                )}
              </div>
            )}
            {generation.mediaType === 'audio' && (
              <div className="w-full h-full flex flex-col items-center justify-center bg-surface-slot p-4">
                <Volume2 className="w-10 h-10 text-accent-focus animate-pulse" /><span className="text-xs text-content-secondary mt-2 font-mono">{generation.parameters?.duration || 'Audio'}</span>
              </div>
            )}
          </>
        )}
        </button>
        {generation.sequenceTotal && generation.sequenceTotal > 1 && (
          <div className="absolute bottom-2 left-2 bg-black/75 backdrop-blur-sm text-white text-[10px] font-mono font-medium px-2 py-0.5 rounded-md flex items-center gap-1 z-10 pointer-events-none">
            <span className="w-1.5 h-1.5 rounded-full bg-indigo-400" />
            <span>Plan {generation.sequenceIndex}/{generation.sequenceTotal}</span>
          </div>
        )}
        {generation.cameraAngleLabel && (
          <div className="absolute bottom-2 left-2 bg-indigo-900/80 backdrop-blur-sm text-white text-[10px] font-medium px-2 py-0.5 rounded-md flex items-center gap-1 z-10 pointer-events-none">
            <Camera className="w-3 h-3" />
            <span>{generation.cameraAngleLabel}</span>
          </div>
        )}
        <div className="absolute top-2 right-2 flex items-center gap-1.5 z-10">
          {generation.rating && generation.rating > 0 && (
            <span className="bg-black/60 backdrop-blur-sm text-amber-400 text-[10px] font-bold px-1.5 py-0.5 rounded flex items-center gap-0.5">
              <Star className="w-2.5 h-2.5 fill-amber-400 text-amber-400" />
              {generation.rating}
            </span>
          )}
          {is4K && <span className="bg-amber-500 text-white text-[10px] font-bold px-1.5 py-0.5 rounded shadow-sm flex items-center gap-0.5"><Sparkles className="w-2.5 h-2.5" />4K</span>}
          {generation.mediaType === 'video' && <span className="bg-black/60 backdrop-blur-sm text-white text-[10px] font-medium px-1.5 py-0.5 rounded flex items-center gap-1"><Film className="w-2.5 h-2.5" />{generation.parameters?.duration || 'Video'}</span>}
          <button
            type="button"
            onClick={handleToggleFavorite}
            aria-pressed={isFavorite}
            aria-label={isFavorite ? 'Retirer des favoris' : 'Ajouter aux favoris'}
            className="w-7 h-7 rounded-full bg-surface-raised/85 hover:bg-surface-raised border border-border-subtle backdrop-blur-sm flex items-center justify-center transition-colors shadow-sm"
          >
            <Star className={`w-3.5 h-3.5 ${isFavorite ? 'fill-amber-400 text-amber-400' : 'text-content-muted hover:text-amber-400'}`} />
          </button>
          {onInjectToCanvas && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onInjectToCanvas(generation);
              }}
              aria-label="Injecter dans le canevas"
              title="Injecter dans le canevas"
              className="w-7 h-7 rounded-full bg-surface-raised/85 hover:bg-surface-hover border border-border-subtle hover:text-accent-focus text-content-secondary backdrop-blur-sm flex items-center justify-center transition-colors shadow-sm opacity-0 group-hover:opacity-100 focus:opacity-100 focus-visible:opacity-100"
            >
              <Layers className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={handleDelete}
            aria-label="Supprimer la génération"
            className="w-7 h-7 rounded-full bg-surface-raised/85 hover:bg-rose-500/20 border border-border-subtle hover:text-status-error text-content-muted backdrop-blur-sm flex items-center justify-center transition-colors shadow-sm opacity-0 group-hover:opacity-100 focus:opacity-100 focus-visible:opacity-100"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
      <div className="p-3 flex-1 flex flex-col justify-between">
        <p className="text-xs text-content-primary font-medium line-clamp-2 leading-relaxed" title={generation.prompt}>{generation.prompt}</p>
        {(onExtendClip || onJumpToClip || onUpscaleMedia || onLipSyncMedia || onRemixMedia || onAddToScene) && (
          <div
            data-testid={`media-card-flow-actions-${generation.id}`}
            className="mt-2 flex items-center flex-wrap gap-1 opacity-90 group-hover:opacity-100 transition-opacity"
          >
            {isVideoMedia && onExtendClip && (
              <button
                type="button"
                aria-label="Extend clip"
                onClick={(e) => {
                  e.stopPropagation();
                  onExtendClip(generation);
                }}
                className="h-6 px-2 rounded-lg bg-surface-sunken hover:bg-surface-hover text-content-secondary hover:text-content-primary text-[10px] font-medium flex items-center gap-1 transition-colors"
              >
                <StepForward className="w-3 h-3" />
                <span>Extend</span>
              </button>
            )}
            {isVideoMedia && onJumpToClip && (
              <button
                type="button"
                aria-label="Jump to"
                onClick={(e) => {
                  e.stopPropagation();
                  onJumpToClip(generation);
                }}
                className="h-6 px-2 rounded-lg bg-surface-sunken hover:bg-surface-hover text-content-secondary hover:text-content-primary text-[10px] font-medium flex items-center gap-1 transition-colors"
              >
                <SkipForward className="w-3 h-3" />
                <span>Jump to</span>
              </button>
            )}
            {onAddToScene && isVideoGeneration(generation) && (
              <button
                type="button"
                aria-label="Ajouter à la scène"
                onClick={(e) => {
                  e.stopPropagation();
                  onAddToScene(generation);
                }}
                className="h-6 px-2 rounded-lg bg-surface-sunken hover:bg-surface-hover text-content-secondary hover:text-content-primary text-[10px] font-medium flex items-center gap-1 transition-colors"
              >
                <Layers className="w-3 h-3" />
                <span>+ Scène</span>
              </button>
            )}
            {onUpscaleMedia && (
              <button
                type="button"
                data-testid={`card-action-4k-${generation.id}`}
                aria-label="Affiner en 4K"
                onClick={(e) => {
                  e.stopPropagation();
                  onUpscaleMedia(generation);
                }}
                className="h-6 px-2 rounded-lg bg-surface-sunken hover:bg-surface-hover text-content-secondary hover:text-content-primary text-[10px] font-medium flex items-center gap-1 transition-colors"
              >
                <Maximize2 className="w-3 h-3" />
                <span>4K</span>
              </button>
            )}
            {onLipSyncMedia && (
              <button
                type="button"
                data-testid={`card-action-lipsync-${generation.id}`}
                aria-label="Doublage vocal"
                onClick={(e) => {
                  e.stopPropagation();
                  onLipSyncMedia(generation);
                }}
                className="h-6 px-2 rounded-lg bg-surface-sunken hover:bg-surface-hover text-content-secondary hover:text-content-primary text-[10px] font-medium flex items-center gap-1 transition-colors"
              >
                <Mic className="w-3 h-3" />
                <span>Voix</span>
              </button>
            )}
            {onRemixMedia && (
              <button
                type="button"
                data-testid={`card-action-reuse-${generation.id}`}
                aria-label="Réutiliser les paramètres"
                onClick={(e) => {
                  e.stopPropagation();
                  onRemixMedia(generation);
                }}
                className="h-6 px-2 rounded-lg bg-surface-sunken hover:bg-surface-hover text-content-secondary hover:text-content-primary text-[10px] font-medium flex items-center gap-1 transition-colors"
              >
                <Repeat2 className="w-3 h-3" />
                <span>Réutiliser</span>
              </button>
            )}
          </div>
        )}
        <div className="mt-2.5 pt-2 border-t border-border-subtle flex items-center justify-between text-[11px] text-content-secondary">
          <span className="font-medium text-content-primary truncate max-w-[130px]">{generation.modelName}</span>
          <span className="font-mono text-content-muted">{generation.parameters?.aspectRatio || '16:9'}</span>
        </div>
      </div>
    </article>
  );
};
