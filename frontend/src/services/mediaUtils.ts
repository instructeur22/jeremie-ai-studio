import type { Generation } from '../types/studio';

export const VIDEO_EXT_RE = /\.(?:mp4|mov|webm|mkv|avi)(?:$|[?#])/i;

export function isVideoFilePath(path?: string | null): boolean {
  return Boolean(path && VIDEO_EXT_RE.test(path.trim()));
}

export function isLipSyncMediaType(mediaType?: string | null): boolean {
  return mediaType === 'lip_sync' || mediaType === 'lipsync';
}

export function isVideoGeneration(
  generation: Pick<Generation, 'mediaType' | 'filePath' | 'references'>,
): boolean {
  const mType = generation.mediaType;
  if (mType === 'video' || isLipSyncMediaType(mType)) {
    return true;
  }
  if (mType === 'upscale') {
    return (
      generation.references?.upscaleSourceType === 'video' ||
      isVideoFilePath(generation.filePath)
    );
  }
  return false;
}
