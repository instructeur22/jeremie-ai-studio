import React, { useRef, useEffect } from 'react';
import { AlertCircle } from 'lucide-react';
import type { GenerationReferences, ModelDefinition } from '../../../types/studio';
import { apiClient } from '../../../services/apiClient';
import { ReferenceSlot } from './ReferenceSlot';

/**
 * Plateau de conditionnement multimédia (dock).
 * Contrat de propriété mémoire : ConditioningTray ne révoque que les Object URLs
 * qu'il crée localement lors de l'upload utilisateur. Les URLs fournies par le parent
 * restent sous la responsabilité exclusive du parent.
 */
export interface ConditioningTrayProps {
  mode: string;
  model?: ModelDefinition | null;
  references: GenerationReferences;
  onReferencesChange: (refs: GenerationReferences) => void;
}

export const ConditioningTray: React.FC<ConditioningTrayProps> = ({
  mode, model, references, onReferencesChange,
}) => {
  const caps = model?.capabilities;
  const supportsFirstFrame = mode === 'video' ? (caps?.supportsFirstFrame ?? true) : false;
  const supportsLastFrame = mode === 'video' ? (caps?.supportsLastFrame ?? true) : false;
  const supportsVideoRef = caps?.supportsVideoRef ?? true;
  const maxImageRefs = mode === 'lip_sync' ? Math.max(1, caps?.maxImageRefs ?? 1) : (caps?.maxImageRefs ?? 9);
  const maxVideoRefs = mode === 'lip_sync' ? (caps?.maxVideoRefs ?? 1) : (caps?.maxVideoRefs ?? 1);
  const maxAudioRefs = mode === 'lip_sync' ? Math.max(1, caps?.maxAudioRefs ?? 1) : 0;
  const isMultiAudioLipSync = mode === 'lip_sync' && maxAudioRefs >= 2;

  const imageRefs = references.imageRefs ?? [];
  const videoRefs = references.videoRefs ?? [];
  const isImageOverLimit = mode !== 'upscale' && imageRefs.length > maxImageRefs;
  const isVideoOverLimit = mode !== 'upscale' && videoRefs.length > maxVideoRefs;
  const isOverLimit = isImageOverLimit || isVideoOverLimit;

  const canAddImage = imageRefs.length < maxImageRefs;
  const canAddVideo = supportsVideoRef && videoRefs.length < maxVideoRefs;
  const canAddIngredient = !isOverLimit && (canAddImage || canAddVideo);
  const ingredientAccept = canAddVideo ? (canAddImage ? 'image/*,video/*' : 'video/*') : 'image/*';

  const createdUrlsRef = useRef<Set<string>>(new Set());
  const cancelledBlobUrlsRef = useRef<Set<string>>(new Set());
  const isMountedRef = useRef(true);
  const slotSeqRef = useRef<Record<string, number>>({});
  const latestRefsRef = useRef(references);
  latestRefsRef.current = references;
  const [slotWarning, setSlotWarning] = React.useState<string | null>(null);

  const bumpSlotSeq = (slotKey: string): number => {
    const next = (slotSeqRef.current[slotKey] || 0) + 1;
    slotSeqRef.current[slotKey] = next;
    return next;
  };

  const revokeBlobUrl = (url: string) => {
    if (createdUrlsRef.current.has(url)) {
      try { URL.revokeObjectURL(url); } catch { /* ignore */ }
      createdUrlsRef.current.delete(url);
    }
  };

  useEffect(() => {
    isMountedRef.current = true;
    const urls = createdUrlsRef.current;
    return () => {
      isMountedRef.current = false;
      urls.forEach((url) => {
        try { URL.revokeObjectURL(url); } catch { /* ignore */ }
      });
      urls.clear();
    };
  }, []);

  const isUrlReferenced = (url: string, refs: GenerationReferences) => {
    if (refs.startFrame === url || refs.endFrame === url || refs.upscaleSource === url) return true;
    if (refs.imageRefs?.some((u) => u === url)) return true;
    if (refs.videoRefs?.some((u) => u === url)) return true;
    if (refs.audioRefs?.some((u) => u === url)) return true;
    return false;
  };

  const safeRevokeIfNotReferenced = (url: string | null | undefined, nextRefs: GenerationReferences) => {
    if (url && typeof url === 'string' && url.startsWith('blob:') && createdUrlsRef.current.has(url)) {
      if (!isUrlReferenced(url, nextRefs)) {
        try { URL.revokeObjectURL(url); } catch { /* ignore */ }
        createdUrlsRef.current.delete(url);
      }
    }
  };

  const updateReferences = (nextRefs: GenerationReferences) => {
    latestRefsRef.current = nextRefs;
    const oldUrls = [
      references.startFrame, references.endFrame, references.upscaleSource,
      ...(references.imageRefs || []), ...(references.videoRefs || []), ...(references.audioRefs || []),
    ].filter((u): u is string => Boolean(u));

    oldUrls.forEach((u) => safeRevokeIfNotReferenced(u, nextRefs));
    onReferencesChange(nextRefs);
  };

  const prevRefsRef = useRef(references);
  useEffect(() => {
    const prev = prevRefsRef.current;
    if (prev !== references) {
      const prevUrls = [
        prev.startFrame, prev.endFrame, prev.upscaleSource,
        ...(prev.imageRefs || []), ...(prev.videoRefs || []), ...(prev.audioRefs || []),
      ].filter((u): u is string => Boolean(u));

      prevUrls.forEach((u) => safeRevokeIfNotReferenced(u, references));
      prevRefsRef.current = references;
    }
  });

  const setAudioRefAt = (list: string[] | undefined, idx: number, value: string | null): string[] => {
    const next = [...(list || [])];
    if (value === null) {
      if (idx === 0 && next.length > 1) {
        next[0] = '';
      } else {
        next.splice(idx, 1);
      }
      return next.every((v) => !v) ? [] : next;
    }
    while (next.length <= idx) next.push('');
    next[idx] = value;
    return next;
  };

  const handleFileSelect = (
    slotType: 'startFrame' | 'endFrame' | 'upscaleSource' | 'lipSyncImage' | 'lipSyncAudio' | 'ingredient',
    file: File,
    audioIdx = 0
  ) => {
    const blobUrl = URL.createObjectURL(file);
    createdUrlsRef.current.add(blobUrl);

    if (slotType === 'startFrame') {
      const seq = bumpSlotSeq('startFrame');
      updateReferences({ ...latestRefsRef.current, startFrame: blobUrl });
      apiClient.uploadFile(file).then((res) => {
        if (!isMountedRef.current || slotSeqRef.current.startFrame !== seq) {
          revokeBlobUrl(blobUrl);
          return;
        }
        updateReferences({ ...latestRefsRef.current, startFrame: res.filePath });
      }).catch((e) => console.warn('Erreur téléversement startFrame:', e));
    } else if (slotType === 'endFrame') {
      const seq = bumpSlotSeq('endFrame');
      updateReferences({ ...latestRefsRef.current, endFrame: blobUrl });
      apiClient.uploadFile(file).then((res) => {
        if (!isMountedRef.current || slotSeqRef.current.endFrame !== seq) {
          revokeBlobUrl(blobUrl);
          return;
        }
        updateReferences({ ...latestRefsRef.current, endFrame: res.filePath });
      }).catch((e) => console.warn('Erreur téléversement endFrame:', e));
    } else if (slotType === 'upscaleSource') {
      const seq = bumpSlotSeq('upscaleSource');
      const isVideo = file.type.startsWith('video/') || /\.(mp4|webm|mov|mkv)$/i.test(file.name);
      updateReferences({
        ...latestRefsRef.current,
        upscaleSource: blobUrl,
        upscaleSourceType: isVideo ? 'video' : 'image',
        upscaleSourceFilename: file.name,
      });
      apiClient.uploadFile(file).then((res) => {
        if (!isMountedRef.current || slotSeqRef.current.upscaleSource !== seq) {
          revokeBlobUrl(blobUrl);
          return;
        }
        updateReferences({
          ...latestRefsRef.current,
          upscaleSource: res.filePath,
          upscaleSourceType: isVideo ? 'video' : 'image',
          upscaleSourceFilename: file.name,
        });
      }).catch((e) => {
        console.warn('Erreur téléversement média source:', e);
      });
    } else if (slotType === 'lipSyncImage') {
      const isVideo = file.type.startsWith('video/') || /\.(mp4|webm|mov|mkv|avi)$/i.test(file.name);
      if (isVideo && !supportsVideoRef) {
        revokeBlobUrl(blobUrl);
        setSlotWarning('Ce modèle requiert une image fixe (2 personnages ou portrait), pas une vidéo.');
        return;
      }
      setSlotWarning(null);
      const seq = bumpSlotSeq('lipSyncImage');
      if (isVideo) {
        updateReferences({ ...latestRefsRef.current, videoRefs: [blobUrl], imageRefs: [] });
        apiClient.uploadFile(file).then((res) => {
          if (!isMountedRef.current || slotSeqRef.current.lipSyncImage !== seq) {
            revokeBlobUrl(blobUrl);
            return;
          }
          updateReferences({ ...latestRefsRef.current, videoRefs: [res.filePath], imageRefs: [] });
        }).catch((e) => console.warn('Erreur téléversement lipSyncVideo:', e));
      } else {
        updateReferences({ ...latestRefsRef.current, imageRefs: [blobUrl], videoRefs: [] });
        apiClient.uploadFile(file).then((res) => {
          if (!isMountedRef.current || slotSeqRef.current.lipSyncImage !== seq) {
            revokeBlobUrl(blobUrl);
            return;
          }
          updateReferences({ ...latestRefsRef.current, imageRefs: [res.filePath], videoRefs: [] });
        }).catch((e) => console.warn('Erreur téléversement lipSyncImage:', e));
      }
    } else if (slotType === 'lipSyncAudio') {
      const slotKey = `lipSyncAudio_${audioIdx}`;
      const seq = bumpSlotSeq(slotKey);
      updateReferences({
        ...latestRefsRef.current,
        audioRefs: setAudioRefAt(latestRefsRef.current.audioRefs, audioIdx, blobUrl),
      });
      apiClient.uploadFile(file).then((res) => {
        if (!isMountedRef.current || slotSeqRef.current[slotKey] !== seq) {
          revokeBlobUrl(blobUrl);
          return;
        }
        updateReferences({
          ...latestRefsRef.current,
          audioRefs: setAudioRefAt(latestRefsRef.current.audioRefs, audioIdx, res.filePath),
        });
      }).catch((e) => console.warn('Erreur téléversement lipSyncAudio:', e));
    } else if (slotType === 'ingredient') {
      const isVideo = file.type.startsWith('video/') || /\.(mp4|webm|mov|mkv)$/i.test(file.name);
      if (isVideo) {
        if (!supportsVideoRef || (latestRefsRef.current.videoRefs || []).length >= maxVideoRefs) {
          revokeBlobUrl(blobUrl);
          return;
        }
        updateReferences({
          ...latestRefsRef.current,
          videoRefs: [...(latestRefsRef.current.videoRefs || []), blobUrl],
        });
        apiClient.uploadFile(file).then((res) => {
          if (!isMountedRef.current || cancelledBlobUrlsRef.current.has(blobUrl)) {
            cancelledBlobUrlsRef.current.delete(blobUrl);
            revokeBlobUrl(blobUrl);
            return;
          }
          const cur = latestRefsRef.current;
          const currentVideoRefs = cur.videoRefs || [];
          if (!currentVideoRefs.includes(blobUrl)) {
            revokeBlobUrl(blobUrl);
            return;
          }
          updateReferences({
            ...cur,
            videoRefs: currentVideoRefs.map((u) => (u === blobUrl ? res.filePath : u)),
          });
        }).catch((e) => console.warn('Erreur téléversement ingrédient vidéo:', e));
      } else {
        if ((latestRefsRef.current.imageRefs || []).length >= maxImageRefs) {
          revokeBlobUrl(blobUrl);
          return;
        }
        updateReferences({
          ...latestRefsRef.current,
          imageRefs: [...(latestRefsRef.current.imageRefs || []), blobUrl],
        });
        apiClient.uploadFile(file).then((res) => {
          if (!isMountedRef.current || cancelledBlobUrlsRef.current.has(blobUrl)) {
            cancelledBlobUrlsRef.current.delete(blobUrl);
            revokeBlobUrl(blobUrl);
            return;
          }
          const cur = latestRefsRef.current;
          const currentImageRefs = cur.imageRefs || [];
          if (!currentImageRefs.includes(blobUrl)) {
            revokeBlobUrl(blobUrl);
            return;
          }
          updateReferences({
            ...cur,
            imageRefs: currentImageRefs.map((u) => (u === blobUrl ? res.filePath : u)),
          });
        }).catch((e) => console.warn('Erreur téléversement ingrédient image:', e));
      }
    }
  };

  const removeIngredient = (idx: number, isVideo: boolean) => {
    const cur = latestRefsRef.current;
    const removedUrl = isVideo ? cur.videoRefs?.[idx] : cur.imageRefs?.[idx];
    if (removedUrl && removedUrl.startsWith('blob:')) {
      cancelledBlobUrlsRef.current.add(removedUrl);
    }
    if (isVideo) {
      updateReferences({ ...cur, videoRefs: (cur.videoRefs || []).filter((_, i) => i !== idx) });
    } else {
      updateReferences({ ...cur, imageRefs: (cur.imageRefs || []).filter((_, i) => i !== idx) });
    }
  };

  if (mode === 'llm' || mode === 'text') return null;

  return (
    <div className="w-full flex flex-col gap-2 pt-1 pb-2">
      {slotWarning && (
        <div role="alert" className="flex items-center gap-1.5 text-xs text-status-error bg-status-error/10 px-3 py-1 rounded-lg border border-status-error/30">
          <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
          <span>{slotWarning}</span>
        </div>
      )}
      {isOverLimit && (
        <div className="flex items-center gap-1.5 text-xs text-status-error bg-status-error/10 px-3 py-1 rounded-lg border border-status-error/30">
          <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
          <span>
            {isVideoOverLimit && isImageOverLimit
              ? `Limite de références (images et vidéos) dépassée. Retirez des ingrédients.`
              : isVideoOverLimit
              ? `Limite de références (vidéos) dépassée (${videoRefs.length}/${maxVideoRefs} max). Retirez des vidéos.`
              : `Limite de références (images) dépassée (${imageRefs.length}/${maxImageRefs} max). Retirez des images.`}
          </span>
        </div>
      )}

      <div className="flex items-center gap-2 overflow-x-auto scrollbar-none py-1">
        {mode === 'video' && (
          <>
            {supportsFirstFrame && (
              <ReferenceSlot
                label="Start frame" fileUrl={references.startFrame} accept="image/*"
                onFileSelected={(f: File) => handleFileSelect('startFrame', f)}
                onClear={() => {
                  bumpSlotSeq('startFrame');
                  updateReferences({ ...latestRefsRef.current, startFrame: null });
                }}
              />
            )}
            {supportsLastFrame && (
              <ReferenceSlot
                label="End frame" fileUrl={references.endFrame} accept="image/*"
                onFileSelected={(f: File) => handleFileSelect('endFrame', f)}
                onClear={() => {
                  bumpSlotSeq('endFrame');
                  updateReferences({ ...latestRefsRef.current, endFrame: null });
                }}
              />
            )}
            {imageRefs.map((url, idx) => (
              <ReferenceSlot
                key={`img-ref-${url}-${idx}`} label={`Réf ${idx + 1}`} badge={`Réf ${idx + 1}`}
                fileUrl={url} isWarning={isOverLimit} onClear={() => removeIngredient(idx, false)}
              />
            ))}
            {videoRefs.map((url, idx) => (
              <ReferenceSlot
                key={`vid-ref-${url}-${idx}`} label={`Vidéo ${idx + 1}`} badge="N-1"
                mediaType="video" fileUrl={url} isWarning={isOverLimit} onClear={() => removeIngredient(idx, true)}
              />
            ))}
            {canAddIngredient && (
              <ReferenceSlot
                label="+ Ingrédient" accept={ingredientAccept}
                onFileSelected={(f: File) => handleFileSelect('ingredient', f)}
              />
            )}
          </>
        )}

        {mode === 'image' && (
          <>
            {imageRefs.map((url, idx) => (
              <ReferenceSlot
                key={`img-ref-${url}-${idx}`} label={`Réf ${idx + 1}`} badge={`Réf ${idx + 1}`}
                fileUrl={url} onClear={() => removeIngredient(idx, false)}
              />
            ))}
            {imageRefs.length < (caps?.maxImageRefs ?? 4) && (
              <ReferenceSlot
                label="+ Réf Image" accept="image/*"
                onFileSelected={(f: File) => handleFileSelect('ingredient', f)}
              />
            )}
          </>
        )}

        {mode === 'lip_sync' && (
          <>
            <ReferenceSlot
              label={isMultiAudioLipSync ? 'Image 2 personnages' : 'Vidéo / Portrait source'}
              fileUrl={videoRefs[0] || imageRefs[0] || null}
              mediaType={videoRefs[0] ? 'video' : 'image'}
              accept={isMultiAudioLipSync && !supportsVideoRef ? 'image/*' : 'video/*,image/*'}
              badge={videoRefs[0] ? 'Vidéo' : undefined}
              onFileSelected={(f: File) => handleFileSelect('lipSyncImage', f)}
              onClear={() => {
                bumpSlotSeq('lipSyncImage');
                updateReferences({ ...latestRefsRef.current, videoRefs: [], imageRefs: [] });
              }}
            />
            {isMultiAudioLipSync ? (
              <>
                <ReferenceSlot
                  label="Voix 1 (Gauche)"
                  mediaType="audio"
                  fileUrl={references.audioRefs?.[0] || null}
                  accept="audio/*"
                  onFileSelected={(f: File) => handleFileSelect('lipSyncAudio', f, 0)}
                  onClear={() => {
                    bumpSlotSeq('lipSyncAudio_0');
                    updateReferences({
                      ...latestRefsRef.current,
                      audioRefs: setAudioRefAt(latestRefsRef.current.audioRefs, 0, null),
                    });
                  }}
                />
                <ReferenceSlot
                  label="Voix 2 (Droite)"
                  mediaType="audio"
                  fileUrl={references.audioRefs?.[1] || null}
                  accept="audio/*"
                  onFileSelected={(f: File) => handleFileSelect('lipSyncAudio', f, 1)}
                  onClear={() => {
                    bumpSlotSeq('lipSyncAudio_1');
                    updateReferences({
                      ...latestRefsRef.current,
                      audioRefs: setAudioRefAt(latestRefsRef.current.audioRefs, 1, null),
                    });
                  }}
                />
              </>
            ) : (
              <ReferenceSlot
                label="Voix / Audio vocal" mediaType="audio" fileUrl={references.audioRefs?.[0] || null} accept="audio/*"
                onFileSelected={(f: File) => handleFileSelect('lipSyncAudio', f, 0)}
                onClear={() => {
                  bumpSlotSeq('lipSyncAudio_0');
                  updateReferences({ ...latestRefsRef.current, audioRefs: [] });
                }}
              />
            )}
          </>
        )}

        {mode === 'upscale' && (
          <ReferenceSlot
            label="Média source" fileUrl={references.upscaleSource}
            mediaType={references.upscaleSourceType || 'image'} accept="image/*,video/*"
            onFileSelected={(f: File) => handleFileSelect('upscaleSource', f)}
            onClear={() => {
              bumpSlotSeq('upscaleSource');
              updateReferences({ ...latestRefsRef.current, upscaleSource: null, upscaleSourceType: null, upscaleSourceFilename: null });
            }}
          />
        )}
      </div>
    </div>
  );
};
