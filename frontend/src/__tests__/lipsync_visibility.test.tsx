import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { FlowAddMenu } from '../components/dock/FlowAddMenu';
import { IngredientsPopover } from '../components/dock/IngredientsPopover';
import { MediaGallery } from '../components/gallery/MediaGallery';
import { MediaCard } from '../components/gallery/MediaCard';
import { apiClient, getMediaThumbnailUrl } from '../services/apiClient';
import { isLipSyncMediaType, isVideoGeneration } from '../services/mediaUtils';
import type { Generation } from '../types/studio';

const LIPSYNC_GEN: Generation = {
  id: 'gen_ls_backend',
  projectId: 'proj_ep01',
  mediaType: 'lipsync',
  modelId: 'latentsync',
  modelName: 'LatentSync 1.6',
  prompt: 'Rodrigo dialogue backend',
  parameters: { seed: 4121, aspectRatio: '9:16', resolution: '720p', duration: '5s' },
  references: {},
  isFavorite: false,
  status: 'completed',
  filePath: '/outputs/projects/proj_ep01/gen_ls_backend.mp4',
  createdAt: '2026-12-20T01:00:00Z',
};

const LIP_SYNC_UI_GEN: Generation = {
  id: 'gen_ls_underscore',
  projectId: 'proj_ep01',
  mediaType: 'lip_sync',
  modelId: 'wan2.2-s2v',
  modelName: 'Wan 2.2 S2V',
  prompt: 'DrBroccoli dialogue ui',
  parameters: { seed: 4171, aspectRatio: '9:16', resolution: '720p', duration: '5s' },
  references: {},
  isFavorite: false,
  status: 'completed',
  filePath: '/outputs/projects/proj_ep01/gen_ls_underscore.mp4',
  createdAt: '2026-12-20T00:59:00Z',
};

const VIDEO_GEN: Generation = {
  id: 'gen_vid_ep01',
  projectId: 'proj_ep01',
  mediaType: 'video',
  modelId: 'minimax-h3',
  modelName: 'MiniMax H3 Video',
  prompt: 'Silent mansion clip',
  parameters: { seed: 3081, aspectRatio: '9:16', resolution: '720p', duration: '5s' },
  references: {},
  isFavorite: false,
  status: 'completed',
  filePath: '/outputs/projects/proj_ep01/gen_vid_ep01.mp4',
  createdAt: '2026-12-20T00:58:00Z',
};

const UPSCALE_VIDEO_GEN: Generation = {
  id: 'gen_up_vid',
  projectId: 'proj_ep01',
  mediaType: 'upscale',
  modelId: 'flashvsr-upscale',
  modelName: 'FlashVSR 1.1',
  prompt: 'Upscaled mansion video',
  parameters: { seed: 5001, aspectRatio: '9:16', resolution: '1080p', duration: '5s' },
  references: { upscaleSourceType: 'video' },
  isFavorite: false,
  status: 'completed',
  filePath: '/outputs/projects/proj_ep01/gen_up_vid.mp4',
  createdAt: '2026-12-20T00:57:00Z',
};

const IMAGE_GEN: Generation = {
  id: 'gen_img_ep01',
  projectId: 'proj_ep01',
  mediaType: 'image',
  modelId: 'qwen-image-2.1-heretic',
  modelName: 'Qwen-Image 2.1 Heretic',
  prompt: 'Keyframe portrait',
  parameters: { seed: 2001, aspectRatio: '9:16', resolution: '1024x1536', duration: '1s' },
  references: {},
  isFavorite: false,
  status: 'completed',
  filePath: '/outputs/projects/proj_ep01/gen_img_ep01.png',
  createdAt: '2026-12-20T00:55:00Z',
};

const AUDIO_GEN: Generation = {
  id: 'gen_aud_ep01',
  projectId: 'proj_ep01',
  mediaType: 'audio',
  modelId: 'acestep-1.5',
  modelName: 'ACE-Step 1.5',
  prompt: 'Dramatic soap theme',
  parameters: { seed: 6001, aspectRatio: '16:9', resolution: 'audio', duration: '10s' },
  references: {},
  isFavorite: false,
  status: 'completed',
  filePath: '/outputs/projects/proj_ep01/gen_aud_ep01.wav',
  createdAt: '2026-12-20T00:50:00Z',
};

describe('Lip Sync backend mediaType ("lipsync") visibility', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, 'listGenerations').mockResolvedValue([
      LIPSYNC_GEN,
      LIP_SYNC_UI_GEN,
      VIDEO_GEN,
      UPSCALE_VIDEO_GEN,
      IMAGE_GEN,
    ]);
    vi.spyOn(apiClient, 'listCharacters').mockResolvedValue([]);
  });

  it('recognizes both "lipsync" and "lip_sync" in mediaUtils and thumbnail helpers', () => {
    expect(isLipSyncMediaType('lipsync')).toBe(true);
    expect(isLipSyncMediaType('lip_sync')).toBe(true);
    expect(isLipSyncMediaType('video')).toBe(false);
    expect(isLipSyncMediaType(null)).toBe(false);
    expect(isLipSyncMediaType(undefined)).toBe(false);

    expect(isVideoGeneration(LIPSYNC_GEN)).toBe(true);
    expect(isVideoGeneration(LIP_SYNC_UI_GEN)).toBe(true);
    expect(isVideoGeneration(UPSCALE_VIDEO_GEN)).toBe(true);
    expect(isVideoGeneration(IMAGE_GEN)).toBe(false);
    expect(isVideoGeneration(AUDIO_GEN)).toBe(false);

    expect(getMediaThumbnailUrl(LIPSYNC_GEN)).toBe('/api/generations/gen_ls_backend/thumbnail');
  });

  it('filters "lipsync" properly across Videos rail, Images rail, and + Lip sync pill', async () => {
    const { rerender } = render(
      <MediaGallery
        favoritesOnly={false}
        activeProjectId="proj_ep01"
        railMediaFilter="video"
        onSelectGeneration={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('media-card-gen_ls_backend')).toBeInTheDocument();
      expect(screen.getByTestId('media-card-gen_vid_ep01')).toBeInTheDocument();
    });
    expect(screen.getByTestId('media-card-gen_up_vid')).toBeInTheDocument();
    expect(screen.queryByTestId('media-card-gen_img_ep01')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '+ Lip sync' }));
    expect(screen.getByTestId('media-card-gen_ls_backend')).toBeInTheDocument();
    expect(screen.getByTestId('media-card-gen_ls_underscore')).toBeInTheDocument();
    expect(screen.queryByTestId('media-card-gen_vid_ep01')).not.toBeInTheDocument();
    expect(screen.queryByTestId('media-card-gen_up_vid')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '+ Lip sync' }));
    rerender(
      <MediaGallery
        favoritesOnly={false}
        activeProjectId="proj_ep01"
        railMediaFilter="image"
        onSelectGeneration={vi.fn()}
      />,
    );
    await waitFor(() => {
      expect(screen.getByTestId('media-card-gen_img_ep01')).toBeInTheDocument();
    });
    expect(screen.queryByTestId('media-card-gen_ls_backend')).not.toBeInTheDocument();
  });

  it.each([
    ['lipsync', LIPSYNC_GEN],
    ['lip_sync', LIP_SYNC_UI_GEN],
  ])('renders a video element and Lip Sync badge in MediaCard for %s', (_label, gen) => {
    const { container } = render(<MediaCard generation={gen} onSelect={vi.fn()} />);
    expect(container.querySelector('video')).not.toBeNull();
    expect(screen.getByText('Lip Sync')).toBeInTheDocument();
  });

  it('classifies lipsync, lip_sync, and upscaled video under Videos in FlowAddMenu', () => {
    render(
      <FlowAddMenu
        characters={[]}
        brandKits={[]}
        generations={[LIPSYNC_GEN, LIP_SYNC_UI_GEN, UPSCALE_VIDEO_GEN, IMAGE_GEN]}
        showRefsTray={false}
        onToggleRefsTray={vi.fn()}
        onInsertCharacterToken={vi.fn()}
        onSelectBrandKit={vi.fn()}
        onAttachMediaAsFrame={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId('add-menu-cat-videos'));
    expect(screen.getByTestId('add-menu-item-gen-gen_ls_backend')).toHaveTextContent(/Vidéo ·/);
    expect(screen.getByTestId('add-menu-item-gen-gen_ls_underscore')).toHaveTextContent(/Vidéo ·/);
    expect(screen.getByTestId('add-menu-item-gen-gen_up_vid')).toHaveTextContent(/Vidéo ·/);
    expect(screen.queryByTestId('add-menu-item-gen-gen_img_ep01')).not.toBeInTheDocument();
  });

  it('lists lipsync, lip_sync, and upscaled video under Videos tab in IngredientsPopover', async () => {
    render(
      <IngredientsPopover
        isOpen={true}
        onClose={vi.fn()}
        onSelectIngredient={vi.fn()}
        generations={[LIPSYNC_GEN, LIP_SYNC_UI_GEN, UPSCALE_VIDEO_GEN, IMAGE_GEN]}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /Vidéos/i }));
    await waitFor(() => {
      expect(screen.getByText(/Rodrigo dialogue backend/)).toBeInTheDocument();
      expect(screen.getByText(/DrBroccoli dialogue ui/)).toBeInTheDocument();
      expect(screen.getByText(/Upscaled mansion video/)).toBeInTheDocument();
    });
    expect(screen.queryByText(/Keyframe portrait/)).not.toBeInTheDocument();
  });
});
