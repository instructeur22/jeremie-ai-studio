import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { apiClient } from '../services/apiClient';
import type { Generation, HealthResponse, StudioConfig } from '../types/studio';

vi.mock('../services/apiClient', () => ({
  apiClient: {
    getConfig: vi.fn(), getHealth: vi.fn(), listProjects: vi.fn(),
    listGenerations: vi.fn(), toggleFavorite: vi.fn(), cancelTask: vi.fn(), subscribeTaskStatus: vi.fn(),
    listModels: vi.fn(), listBrandKits: vi.fn(), submitGeneration: vi.fn(),
    storyBreakdown: vi.fn(), concatGenerations: vi.fn(),
  },
  getMediaFileUrl: (g: { filePath?: string | null }) => g.filePath || '',
  getMediaThumbnailUrl: (g: { thumbnailPath?: string | null; filePath?: string | null }) => g.thumbnailPath || g.filePath || '',
}));

describe('App Integration', () => {
  const mockGen: Generation = {
    id: 'gen_app_1', status: 'completed', mediaType: 'image', prompt: 'Majestic mountain landscape at sunrise',
    filePath: '/outputs/mountain.png', thumbnailPath: '/outputs/mountain_thumb.png',
    modelId: 'flux-dev', modelName: 'FLUX.1 Dev', isFavorite: false,
    parameters: { seed: 1234, aspectRatio: '16:9', resolution: '720p', duration: '5s' },
    references: {}, createdAt: '2026-10-24T12:00:00Z',
  };

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.getConfig).mockResolvedValue({
      executionMode: 'colab', defaultStoragePath: '/workspace/storage',
      colab: { tunnelUrl: 'https://colab-proxy-abc.ngrok.app', gpuName: 'NVIDIA A100-SXM4-40GB', vramTotalMb: 40960, vramUsedMb: 8200 },
    } as unknown as StudioConfig);
    vi.mocked(apiClient.getHealth).mockResolvedValue({
      status: 'ok', executionMode: 'colab', storage: { path: '/workspace/storage', reachable: true, availableBytes: 1000000 },
      worker: { reachable: true, executionMode: 'colab', gpuName: 'NVIDIA A100-SXM4-40GB', vramTotalMb: 40960, vramUsedMb: 8200, latencyMs: 42 },
    } as unknown as HealthResponse);
    vi.mocked(apiClient.listProjects).mockResolvedValue([]);
    vi.mocked(apiClient.listModels).mockResolvedValue([]);
    vi.mocked(apiClient.listBrandKits).mockResolvedValue([]);
    vi.mocked(apiClient.listGenerations).mockResolvedValue([mockGen]);
  });

  it('renders ProjectsHome strictly alone, enters project to show MediaGallery, and opens MediaPlayerModal on card click', async () => {
    render(<App />);
    expect(screen.getByRole('heading', { name: /Jeremie AI Studio/i })).toBeInTheDocument();

    const uncategorizedCard = await screen.findByTestId('project-card-proj_uncategorized');
    expect(screen.queryByTestId('media-card-gen_app_1')).not.toBeInTheDocument();
    expect(screen.queryByTestId('floating-prompt-dock')).not.toBeInTheDocument();

    fireEvent.click(uncategorizedCard);

    await waitFor(() => {
      expect(screen.getByText('Non classé')).toBeInTheDocument();
      expect(screen.getByText('Majestic mountain landscape at sunrise')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('media-card-gen_app_1'));
    await waitFor(() => { expect(screen.getByRole('button', { name: /remix/i })).toBeInTheDocument(); });

    fireEvent.click(screen.getByRole('button', { name: /remix/i }));
    await waitFor(() => { expect(screen.queryByRole('button', { name: /remix/i })).not.toBeInTheDocument(); });
  });

  it('adds video generation to Scenebuilder, concatenates episode, and surfaces error alerts on concat failure', async () => {
    const videoGen1: Generation = {
      id: 'gen_vid_1', status: 'completed', mediaType: 'video', prompt: 'Plan 1 ouverture',
      filePath: '/outputs/v1.mp4', modelId: 'ltx-2.5', modelName: 'LTX-2.5 22B', isFavorite: false,
      parameters: { seed: 1, aspectRatio: '9:16', resolution: '1080p', duration: '5s' },
      references: {}, createdAt: '2026-12-18T08:00:00Z',
    };
    const videoGen2: Generation = {
      ...videoGen1,
      id: 'gen_vid_2', prompt: 'Plan 2 final', filePath: '/outputs/v2.mp4',
    };
    vi.mocked(apiClient.listGenerations).mockResolvedValue([videoGen1, videoGen2]);
    vi.mocked(apiClient.concatGenerations).mockRejectedValueOnce(new Error('FFmpeg concat indisponible'));

    render(<App />);
    fireEvent.click(await screen.findByTestId('project-card-proj_uncategorized'));
    await waitFor(() => { expect(screen.getByText('Plan 1 ouverture')).toBeInTheDocument(); });

    const addButtons = screen.getAllByRole('button', { name: /Ajouter à la scène/i });
    fireEvent.click(addButtons[0]);
    fireEvent.click(addButtons[1]);

    const concatBtn = await screen.findByTestId('concat-sequence-btn');
    fireEvent.click(concatBtn);

    const errBanner = await screen.findByTestId('storyboard-concat-error');
    expect(errBanner).toHaveTextContent('FFmpeg concat indisponible');
  });

  afterEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
    vi.clearAllMocks();
  });
});
