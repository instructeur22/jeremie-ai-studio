import type {
  BrandKit,
  GenerationParameters,
  GenerationReferences,
  ModelDefinition,
} from '../../types/studio';
import { apiClient } from '../../services/apiClient';

export type DockMode = 'image' | 'video' | 'lip_sync' | 'upscale';

export interface ModeState {
  prompt: string;
  model: ModelDefinition | null;
  parameters: GenerationParameters;
  references: GenerationReferences;
  selectedBrandKit: BrandKit | null;
  batchCount: number;
  talkingStyle: string;
  upscaleScale: string;
  upscaleQuality: string;
  upscaleFrameRate: string;
  negativePrompt: string;
}

const DEFAULT_PARAMS: GenerationParameters = {
  aspectRatio: '16:9',
  resolution: '1080p',
  duration: '5s',
  seed: -1,
  enhance: false,
  steps: 25,
  frameRate: '48fps',
};

const DEFAULT_REFS: GenerationReferences = { imageRefs: [], videoRefs: [], audioRefs: [] };

export const createInitialModeState = (): ModeState => ({
  prompt: '',
  model: null,
  parameters: { ...DEFAULT_PARAMS },
  references: { ...DEFAULT_REFS },
  selectedBrandKit: null,
  batchCount: 1,
  talkingStyle: 'Stable',
  upscaleScale: '2x',
  upscaleQuality: 'Fast',
  upscaleFrameRate: 'Same as source',
  negativePrompt: '',
});

const TRANSIENT_REMIX_PARAM_KEYS = new Set<string>([
  'chaining',
  'scriptPlan',
  'characterAnchors',
]);

/** Fusionne des paramètres Remix sans écraser les défauts (ex. `steps: 25`, `frameRate: '48fps'`) par null. */
export function mergeRemixParameters(
  base: GenerationParameters,
  remix?: Partial<GenerationParameters> | null,
): GenerationParameters {
  const pickDefined = (obj?: Partial<GenerationParameters> | null) =>
    Object.fromEntries(
      Object.entries(obj ?? {}).filter(
        ([key, value]) =>
          !TRANSIENT_REMIX_PARAM_KEYS.has(key) && value !== null && value !== undefined,
      ),
    ) as Partial<GenerationParameters>;
  return {
    ...DEFAULT_PARAMS,
    ...pickDefined(base),
    ...pickDefined(remix),
  };
}

/**
 * Défaut de steps par modèle : MiniMax H3 démarre en LoRA turbo (8 steps) ;
 * en le quittant, un 8 hérité revient à 25. Les valeurs choisies par
 * l'utilisateur (ex. 20–25 en qualité max) sont toujours préservées.
 */
export function resolveStepsOnModelChange(
  prevModelId: string | undefined,
  nextModelId: string | undefined,
  steps: number | undefined | null,
): number | undefined {
  if (nextModelId === 'minimax-h3' && (steps === undefined || steps === null || steps === 25)) {
    return 8;
  }
  if (prevModelId === 'minimax-h3' && steps === 8) {
    return 25;
  }
  return steps ?? undefined;
}

export function appendPromptToken(prompt: string, token: string): string {
  return prompt.trim() ? `${prompt.trimEnd()} ${token} ` : `${token} `;
}

export function applyMediaReferenceForMode(
  mode: DockMode,
  refs: GenerationReferences,
  mediaUrl: string,
  target: 'start' | 'end',
  mediaKind: 'image' | 'video' = 'image'
): GenerationReferences {
  if (mode === 'image') {
    if (mediaKind === 'video') {
      return refs;
    }
    const existing = refs.imageRefs || [];
    return {
      ...refs,
      imageRefs: existing.includes(mediaUrl) ? existing : [...existing, mediaUrl],
    };
  }
  if (mode === 'upscale') {
    return {
      ...refs,
      upscaleSource: mediaUrl,
      upscaleSourceType: mediaKind,
    };
  }
  if (mode === 'lip_sync') {
    if (mediaKind === 'video') {
      return { ...refs, videoRefs: [mediaUrl], imageRefs: [] };
    }
    return { ...refs, imageRefs: [mediaUrl], videoRefs: [] };
  }
  return target === 'start'
    ? { ...refs, startFrame: mediaUrl }
    : { ...refs, endFrame: mediaUrl };
}

export function applyIngredientMetadataToRefs(
  mode: DockMode,
  refs: GenerationReferences,
  metadata?: Record<string, unknown>
): GenerationReferences | null {
  if (!metadata) return null;
  const rawPath = typeof metadata.filePath === 'string' && metadata.filePath.trim() ? metadata.filePath : null;

  if (metadata.videoId) {
    const vidUrl = rawPath || `/api/generations/${String(metadata.videoId)}/file`;
    if (mode === 'lip_sync') {
      return { ...refs, videoRefs: [vidUrl], imageRefs: [] };
    }
    if (mode === 'video') {
      const prevVids = refs.videoRefs || [];
      return {
        ...refs,
        videoRefs: prevVids.includes(vidUrl) ? prevVids : [...prevVids, vidUrl],
      };
    }
    if (mode === 'upscale') {
      return { ...refs, upscaleSource: vidUrl, upscaleSourceType: 'video' };
    }
  }

  if (metadata.imageId) {
    const imgUrl = rawPath || `/api/generations/${String(metadata.imageId)}/file`;
    if (mode === 'lip_sync') {
      return { ...refs, imageRefs: [imgUrl], videoRefs: [] };
    }
    if (mode === 'image') {
      const prevImgs = refs.imageRefs || [];
      return {
        ...refs,
        imageRefs: prevImgs.includes(imgUrl) ? prevImgs : [...prevImgs, imgUrl],
      };
    }
  }

  return null;
}

async function resolveBlobToUploaded(url: string | null | undefined): Promise<string | null | undefined> {
  if (!url || typeof url !== 'string' || !url.startsWith('blob:')) return url;
  const resp = await fetch(url);
  if (!resp.ok) {
    throw new Error(`Impossible de lire le fichier local (${resp.status}).`);
  }
  const blob = await resp.blob();
  const ext = blob.type.includes('mp4')
    ? 'mp4'
    : blob.type.includes('webm')
    ? 'webm'
    : blob.type.includes('wav')
    ? 'wav'
    : blob.type.includes('mpeg') || blob.type.includes('mp3')
    ? 'mp3'
    : blob.type.includes('webp')
    ? 'webp'
    : 'png';
  const file = new File([blob], `ref_${Date.now()}.${ext}`, { type: blob.type || 'image/png' });
  const res = await apiClient.uploadFile(file);
  if (!res?.filePath) {
    throw new Error('Échec du téléversement du fichier de référence.');
  }
  return res.filePath;
}

export async function resolveAllBlobReferences(refs: GenerationReferences): Promise<GenerationReferences> {
  const next: GenerationReferences = { ...refs };
  if (next.startFrame?.startsWith('blob:')) next.startFrame = await resolveBlobToUploaded(next.startFrame);
  if (next.endFrame?.startsWith('blob:')) next.endFrame = await resolveBlobToUploaded(next.endFrame);
  if (next.upscaleSource?.startsWith('blob:')) next.upscaleSource = await resolveBlobToUploaded(next.upscaleSource);
  if (next.imageRefs?.length) {
    next.imageRefs = (await Promise.all(next.imageRefs.map(resolveBlobToUploaded))).filter(Boolean) as string[];
  }
  if (next.videoRefs?.length) {
    next.videoRefs = (await Promise.all(next.videoRefs.map(resolveBlobToUploaded))).filter(Boolean) as string[];
  }
  if (next.audioRefs?.length) {
    const resolvedAudio = await Promise.all(
      next.audioRefs.map((u) => (u ? resolveBlobToUploaded(u) : Promise.resolve('')))
    );
    const positional = resolvedAudio.map((u) => (typeof u === 'string' ? u : ''));
    while (positional.length > 0 && !positional[positional.length - 1]) {
      positional.pop();
    }
    next.audioRefs = positional;
  }
  return next;
}
