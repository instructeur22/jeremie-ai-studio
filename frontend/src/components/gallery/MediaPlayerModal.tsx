import React, { useState, useEffect, useRef } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { Camera, Check, Copy, Download, Folder, Layers, Mic, Sparkles, Star, Trash2, Volume2, X, Zap } from 'lucide-react';
import { apiClient, getMediaFileUrl } from '../../services/apiClient';
import { isVideoGeneration } from '../../services/mediaUtils';
import type { CharacterAnchorData, Generation } from '../../types/studio';

export interface MediaPlayerModalProps {
  generation: Generation | null;
  isOpen: boolean;
  onClose: () => void;
  onRemix: (generation: Generation) => void;
  onUpscale?: (generation: Generation) => void;
  onLipSync?: (generation: Generation) => void;
  onFavoriteToggled?: (generation: Generation) => void;
  onDelete?: (generation: Generation) => void;
  onAddToScene?: (generation: Generation) => void;
  onInjectToCanvas?: (generation: Generation) => void;
}

export const MediaPlayerModal: React.FC<MediaPlayerModalProps> = ({
  generation, isOpen, onClose, onRemix, onUpscale, onLipSync, onFavoriteToggled, onDelete, onAddToScene, onInjectToCanvas,
}) => {
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);
  const [isUpdatingFavorite, setIsUpdatingFavorite] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [rating, setRating] = useState(generation?.rating || 0);
  const [angleFeedback, setAngleFeedback] = useState<string | null>(null);
  const timersRef = useRef<number[]>([]);

  useEffect(() => {
    return () => {
      timersRef.current.forEach((id) => window.clearTimeout(id));
      timersRef.current = [];
    };
  }, []);

  useEffect(() => {
    if (generation) {
      setRating(generation.rating || 0);
    }
  }, [generation]);

  if (!generation) return null;

  const scheduleTimer = (fn: () => void, ms: number) => {
    const id = window.setTimeout(() => {
      timersRef.current = timersRef.current.filter((t) => t !== id);
      fn();
    }, ms);
    timersRef.current.push(id);
  };

  const handleSetRating = async (star: number) => {
    const nextRating = rating === star ? 0 : star;
    setRating(nextRating);
    try {
      await apiClient.updateGenerationMetadata(generation.id, { rating: nextRating });
    } catch (err) {
      console.error('Failed to update rating:', err);
    }
  };

  const handleGenerateAngleMatrix = async () => {
    if (!generation) return;
    setAngleFeedback('Génération des 4 angles...');
    try {
      await apiClient.generateAngleMatrix({
        sourceImage: generation.filePath || generation.id,
        aspectRatio: generation.parameters?.aspectRatio || '16:9',
        projectId: generation.projectId,
      });
      setAngleFeedback('4 angles lancés !');
      scheduleTimer(() => setAngleFeedback(null), 3000);
    } catch (err) {
      console.error('Angle matrix failed:', err);
      setAngleFeedback('Erreur');
      scheduleTimer(() => setAngleFeedback(null), 3000);
    }
  };

  const copyText = async (text: string, setCopied: (v: boolean) => void) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      scheduleTimer(() => setCopied(false), 2000);
    } catch (err) { console.error('Failed to copy:', err); }
  };

  const handleToggleFavorite = async () => {
    if (isUpdatingFavorite) return;
    setIsUpdatingFavorite(true);
    try {
      const res = await apiClient.toggleFavorite(generation.id);
      onFavoriteToggled?.({ ...generation, isFavorite: res.isFavorite });
    } catch (err) { console.error('Failed to toggle favorite:', err); }
    finally { setIsUpdatingFavorite(false); }
  };

  const handleDelete = async () => {
    if (isDeleting || !generation) return;
    setIsDeleting(true);
    try {
      await apiClient.deleteGeneration(generation.id);
      onDelete?.(generation);
      onClose();
    } catch (err) {
      console.error('Failed to delete generation:', err);
    } finally {
      setIsDeleting(false);
      setConfirmDelete(false);
    }
  };

  return (
    <Dialog.Root open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 animate-fade-in" />
        <Dialog.Content className="fixed inset-3 sm:inset-8 z-50 bg-surface-raised text-content-primary rounded-dock shadow-2xl flex flex-col md:flex-row overflow-hidden border border-border-strong outline-none">
          <Dialog.Title className="sr-only">Inspection du média : {generation.prompt}</Dialog.Title>
          <Dialog.Description className="sr-only">Fiche technique et lecture du média</Dialog.Description>
          {/* Lecteur grand format */}
          <div className="flex-1 bg-black flex items-center justify-center relative overflow-hidden min-h-[300px]">
            {isVideoGeneration(generation) ? (
              <video src={getMediaFileUrl(generation)} controls autoPlay playsInline className="max-h-full max-w-full object-contain" />
            ) : generation.mediaType === 'audio' ? (
              <div className="flex flex-col items-center justify-center p-8 gap-4">
                <div className="w-20 h-20 rounded-full bg-indigo-900/60 flex items-center justify-center border border-indigo-500/30">
                  <Volume2 className="w-10 h-10 text-indigo-400 animate-pulse" />
                </div>
                <audio src={getMediaFileUrl(generation)} controls className="mt-4" />
              </div>
            ) : (
              <img src={getMediaFileUrl(generation)} alt={generation.prompt} className="max-h-full max-w-full object-contain" />
            )}
          </div>

          {/* Volet latéral de métadonnées */}
          <div className="w-full md:w-96 flex flex-col h-full border-t md:border-t-0 md:border-l border-border-subtle bg-surface-raised overflow-hidden">
            <div className="p-4 border-b border-border-subtle flex items-center justify-between bg-surface-raised z-10 flex-shrink-0">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-semibold px-2.5 py-1 rounded bg-accent-focus/15 text-accent-focus border border-accent-focus/30">
                  {generation.modelName}
                </span>
                <span className="text-[11px] text-content-muted uppercase tracking-wider font-semibold">{generation.mediaType}</span>
              </div>
              <Dialog.Close asChild>
                <button type="button" aria-label="Fermer" onClick={onClose} className="w-8 h-8 rounded-full flex items-center justify-center text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors">
                  <X className="w-4 h-4" />
                </button>
              </Dialog.Close>
            </div>

            <div className="p-4 space-y-4 flex-1 text-xs overflow-y-auto min-h-0">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="font-semibold text-content-secondary uppercase text-[10px] tracking-wider">Prompt original</span>
                  <button type="button" onClick={() => copyText(generation.prompt, setCopiedPrompt)} aria-label="Copier le prompt" className="text-content-secondary hover:text-accent-focus flex items-center gap-1 transition-colors">
                    {copiedPrompt ? <Check className="w-3.5 h-3.5 text-status-ok" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedPrompt ? 'Copié !' : 'Copier'}</span>
                  </button>
                </div>
                <div className="bg-surface-sunken p-3 rounded-dock border border-border-subtle text-content-primary leading-relaxed max-h-36 overflow-y-auto select-text">
                  {generation.prompt}
                </div>
              </div>

              {generation.compiledPrompt && (
                <div>
                  <span className="font-semibold text-content-secondary uppercase text-[10px] tracking-wider block mb-1.5 flex items-center gap-1">
                    <Sparkles className="w-3 h-3 text-accent-focus" /> Prompt compilé (BrandKit)
                  </span>
                  <div className="bg-accent-focus/10 p-3 rounded-dock border border-accent-focus/25 text-content-primary leading-relaxed max-h-36 overflow-y-auto select-text">
                    {generation.compiledPrompt}
                  </div>
                </div>
              )}

              {generation.brandKitSnapshot && (
                <div>
                  <span className="font-semibold text-content-secondary uppercase text-[10px] tracking-wider block mb-1.5 flex items-center gap-1">
                    <Layers className="w-3 h-3 text-purple-400" /> Snapshot BrandKit
                  </span>
                  <div className="bg-purple-500/10 p-2.5 rounded-dock border border-purple-500/25 space-y-1">
                    <div className="font-medium text-content-primary">{generation.brandKitSnapshot.name}</div>
                    {generation.brandKitSnapshot.overview && (
                      <div className="text-[11px] text-content-secondary">{generation.brandKitSnapshot.overview}</div>
                    )}
                  </div>
                </div>
              )}

              <div>
                <span className="font-semibold text-content-secondary uppercase text-[10px] tracking-wider block mb-2">Paramètres de génération</span>
                <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                  {[
                    { label: 'Seed', val: generation.parameters?.seed ?? 'Aléatoire' },
                    { label: 'Ratio', val: generation.parameters?.aspectRatio || '16:9' },
                    { label: 'Résolution', val: generation.parameters?.resolution || 'HD' },
                    { label: 'Durée', val: generation.parameters?.duration || '5s' },
                  ].map((p) => (
                    <div key={p.label} className="bg-surface-sunken p-2 rounded border border-border-subtle">
                      <span className="text-content-muted block text-[10px]">{p.label}</span>
                      <span className="font-semibold text-content-primary">{p.val}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Module B: Ancres d'identité des personnages extraites */}
              {generation.parameters?.characterAnchors && Object.keys(generation.parameters.characterAnchors).length > 0 && (
                <div className="bg-accent-focus/10 p-2.5 rounded-dock border border-accent-focus/25">
                  <span className="font-semibold text-content-primary uppercase text-[10px] tracking-wider block mb-1.5 flex items-center gap-1.5">
                    <Sparkles className="w-3.5 h-3.5 text-accent-focus" />
                    Ancres de personnages verrouillées
                  </span>
                  <div className="space-y-1.5">
                    {Object.entries(generation.parameters.characterAnchors).map(([key, anchor]: [string, CharacterAnchorData]) => (
                      <div key={key} className="flex items-center gap-2 p-1.5 bg-surface-card rounded border border-border-subtle text-[11px]">
                        {anchor.url && (
                          <img
                            src={anchor.url}
                            alt={anchor.label}
                            className="w-8 h-8 rounded object-cover flex-shrink-0 border border-border-subtle"
                          />
                        )}
                        <div className="flex-1 min-w-0">
                          <div className="font-semibold text-content-primary truncate">
                            {anchor.label} <span className="text-[10px] font-normal text-accent-focus font-mono">(Plan {anchor.sourceShotIndex})</span>
                          </div>
                          <div className="text-[10px] text-content-secondary truncate" title={anchor.description}>
                            {anchor.description}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Module F: Notation par étoiles 1-5 */}
              <div className="bg-surface-sunken p-2.5 rounded-dock border border-border-subtle">
                <span className="font-semibold text-content-secondary uppercase text-[10px] tracking-wider block mb-1.5">
                  Appréciation & Note
                </span>
                <div className="flex items-center gap-1.5">
                  {[1, 2, 3, 4, 5].map((star) => (
                    <button
                      key={star}
                      type="button"
                      aria-label={`Attribuer ${star} étoile(s)`}
                      onClick={() => handleSetRating(star)}
                      className="p-1 hover:scale-110 transition-transform"
                    >
                      <Star
                        className={`w-4 h-4 ${
                          star <= rating
                            ? 'fill-amber-400 text-amber-400'
                            : 'text-content-muted hover:text-amber-300'
                        }`}
                      />
                    </button>
                  ))}
                  <span className="text-[11px] font-mono text-content-secondary ml-1.5">
                    {rating > 0 ? `${rating}/5 étoiles` : 'Non noté'}
                  </span>
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="font-semibold text-content-secondary uppercase text-[10px] tracking-wider flex items-center gap-1">
                    <Folder className="w-3 h-3 text-content-muted" /> Chemin de sortie
                  </span>
                  <button type="button" onClick={() => copyText(generation.filePath || '', setCopiedPath)} aria-label="Copier le chemin" className="text-content-secondary hover:text-accent-focus flex items-center gap-1 transition-colors">
                    {copiedPath ? <Check className="w-3.5 h-3.5 text-status-ok" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedPath ? 'Copié !' : 'Copier'}</span>
                  </button>
                </div>
                <div className="bg-surface-sunken p-2 rounded border border-border-subtle text-content-secondary font-mono text-[11px] truncate select-all">
                  {generation.filePath}
                </div>
              </div>
            </div>

            <div className="p-4 border-t border-border-subtle bg-surface-sunken space-y-2 flex-shrink-0">
              <div className="flex items-center gap-2">
                <button type="button" onClick={handleToggleFavorite} disabled={isUpdatingFavorite} aria-pressed={Boolean(generation.isFavorite)} aria-label={generation.isFavorite ? 'Retirer des favoris' : 'Favori'} className={`flex-1 h-9 rounded-full border text-xs font-medium flex items-center justify-center gap-1.5 transition-colors ${generation.isFavorite ? 'bg-amber-500/15 border-amber-500/30 text-amber-400 hover:bg-amber-500/25' : 'bg-surface-card border-border-subtle text-content-secondary hover:bg-surface-hover hover:text-content-primary'}`}>
                  <Star className={`w-3.5 h-3.5 ${generation.isFavorite ? 'fill-amber-400 text-amber-400' : 'text-content-muted'}`} />
                  <span>Favori</span>
                </button>
                <a href={getMediaFileUrl(generation)} download className="flex-1 h-9 rounded-full border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary text-xs font-medium flex items-center justify-center gap-1.5 transition-colors">
                  <Download className="w-3.5 h-3.5 text-content-muted" />
                  <span>Télécharger</span>
                </a>
              </div>
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => onRemix(generation)} aria-label="Remix" className="flex-1 h-10 rounded-full bg-accent hover:opacity-90 text-content-on-accent text-xs font-semibold flex items-center justify-center gap-2 transition-opacity shadow-sm">
                  <Sparkles className="w-4 h-4 text-accent-focus" />
                  <span>Remix</span>
                </button>
                {onLipSync && (
                  <button type="button" onClick={() => onLipSync(generation)} aria-label="Lip Sync" className="flex-1 h-10 rounded-full bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors shadow-sm">
                    <Mic className="w-4 h-4 text-purple-200" />
                    <span>Lip Sync</span>
                  </button>
                )}
                {onUpscale && (
                  <button type="button" onClick={() => onUpscale(generation)} aria-label="Upscale 4K" className="flex-1 h-10 rounded-full bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold flex items-center justify-center gap-2 transition-colors shadow-sm">
                    <Zap className="w-4 h-4 text-amber-300 fill-amber-300" />
                    <span>Upscale 4K</span>
                  </button>
                )}
              </div>

              {/* Module A: Bouton Matrice 4 Angles */}
              <button
                type="button"
                onClick={handleGenerateAngleMatrix}
                className="w-full h-9 rounded-full border border-accent-focus/30 bg-accent-focus/10 hover:bg-accent-focus/20 text-accent-focus text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
              >
                <Camera className="w-3.5 h-3.5" />
                <span>{angleFeedback || 'Générer Matrice 4 Angles Caméra'}</span>
              </button>

              {/* Action Scenebuilder : + Scène */}
              {onAddToScene && isVideoGeneration(generation) ? (
                <button
                  type="button"
                  onClick={() => {
                    onAddToScene(generation);
                    onClose();
                  }}
                  aria-label="Ajouter à la scène (Scenebuilder)"
                  className="w-full h-9 rounded-full border border-accent-focus/30 bg-accent-focus/10 hover:bg-accent-focus/20 text-accent-focus text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Layers className="w-3.5 h-3.5" />
                  <span>+ Scène (Scenebuilder)</span>
                </button>
              ) : onInjectToCanvas && (
                <button
                  type="button"
                  onClick={() => {
                    onInjectToCanvas(generation);
                    onClose();
                  }}
                  aria-label="Injecter dans le canevas"
                  className="w-full h-9 rounded-full border border-accent-focus/30 bg-accent-focus/10 hover:bg-accent-focus/20 text-accent-focus text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Layers className="w-3.5 h-3.5" />
                  <span>Injecter dans le Canevas Agents</span>
                </button>
              )}

              {!confirmDelete ? (
                <button
                  type="button"
                  onClick={() => setConfirmDelete(true)}
                  aria-label="Supprimer la génération"
                  className="w-full h-8 rounded-full border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/20 text-status-error text-xs font-medium flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Supprimer la création</span>
                </button>
              ) : (
                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={handleDelete}
                    disabled={isDeleting}
                    aria-label="Confirmer la suppression"
                    className="flex-1 h-8 rounded-full bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors shadow-sm disabled:opacity-50"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>{isDeleting ? 'Suppression...' : 'Confirmer'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmDelete(false)}
                    disabled={isDeleting}
                    aria-label="Annuler la suppression"
                    className="h-8 px-3 rounded-full border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary text-xs font-medium"
                  >
                    Annuler
                  </button>
                </div>
              )}
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
};
