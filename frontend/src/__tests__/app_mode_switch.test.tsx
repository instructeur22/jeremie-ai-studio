import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { AppModeSwitch } from '../components/header/AppModeSwitch';
import { TopNavBar } from '../components/header/TopNavBar';
import { apiClient } from '../services/apiClient';
import type { Generation, HealthResponse, StudioConfig } from '../types/studio';

vi.mock('../services/apiClient', () => ({
  apiClient: {
    getConfig: vi.fn(),
    getHealth: vi.fn(),
    listProjects: vi.fn(),
    listGenerations: vi.fn(),
    listCharacters: vi.fn(),
    toggleFavorite: vi.fn(),
    cancelTask: vi.fn(),
    subscribeTaskStatus: vi.fn(),
    listModels: vi.fn(),
    listBrandKits: vi.fn(),
    submitGeneration: vi.fn(),
  },
  getMediaFileUrl: (g: { filePath?: string | null }) => g.filePath || '',
  getMediaThumbnailUrl: (g: { thumbnailPath?: string | null; filePath?: string | null }) =>
    g.thumbnailPath || g.filePath || '',
}));

describe('AppModeSwitch Component', () => {
  it('renders Studio and Agents buttons with correct accessible roles', () => {
    const handleChange = vi.fn();
    render(<AppModeSwitch mode="Studio" onChange={handleChange} />);

    const switchContainer = screen.getByTestId('app-mode-switch');
    expect(switchContainer).toBeInTheDocument();
    expect(switchContainer).toHaveAttribute('role', 'tablist');

    const studioTab = screen.getByTestId('app-mode-studio');
    const agentsTab = screen.getByTestId('app-mode-agents');

    expect(studioTab).toHaveAttribute('aria-selected', 'true');
    expect(agentsTab).toHaveAttribute('aria-selected', 'false');
  });

  it('triggers onChange when clicking on a different mode', () => {
    const handleChange = vi.fn();
    render(<AppModeSwitch mode="Studio" onChange={handleChange} />);

    const agentsTab = screen.getByTestId('app-mode-agents');
    fireEvent.click(agentsTab);

    expect(handleChange).toHaveBeenCalledWith('Agents');
  });

  it('does not trigger onChange when clicking the currently active mode', () => {
    const handleChange = vi.fn();
    render(<AppModeSwitch mode="Studio" onChange={handleChange} />);

    const studioTab = screen.getByTestId('app-mode-studio');
    fireEvent.click(studioTab);

    expect(handleChange).not.toHaveBeenCalled();
  });

  it('calls window.electron.switchMode if available in the Electron environment', () => {
    const mockSwitchMode = vi.fn().mockResolvedValue(undefined);
    window.electron = {
      switchMode: mockSwitchMode,
      getAppMode: vi.fn().mockResolvedValue('Studio'),
      onModeChanged: vi.fn().mockReturnValue(() => {}),
      getSystemStatus: vi.fn().mockResolvedValue({ fastapi: true, port: 8000 }),
      platform: 'linux',
    };

    try {
      const handleChange = vi.fn();
      render(<AppModeSwitch mode="Studio" onChange={handleChange} />);

      const agentsTab = screen.getByTestId('app-mode-agents');
      fireEvent.click(agentsTab);

      expect(handleChange).toHaveBeenCalledWith('Agents');
      expect(mockSwitchMode).toHaveBeenCalledWith('Agents');
    } finally {
      delete window.electron;
    }
  });
});

afterEach(() => {
  delete window.electron;
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
  vi.clearAllMocks();
});

describe('TopNavBar unified Studio header (no Agents tab)', () => {
  it('does not render app-mode-switch in TopNavBar', async () => {
    render(
      <TopNavBar
        favoritesOnly={false}
        onToggleFavorites={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.queryByTestId('app-mode-switch')).not.toBeInTheDocument();
    });
  });
});

describe('App unified Studio view', () => {
  const mockGen: Generation = {
    id: 'gen_mode_1',
    status: 'completed',
    mediaType: 'image',
    prompt: 'Concept art of an autonomous agent swarm',
    filePath: '/outputs/agent_swarm.png',
    thumbnailPath: '/outputs/agent_swarm_thumb.png',
    modelId: 'flux-dev',
    modelName: 'FLUX.1 Dev',
    isFavorite: false,
    parameters: { seed: 42, aspectRatio: '16:9', resolution: '720p', duration: '5s' },
    references: {},
    createdAt: '2026-10-28T12:00:00Z',
  };

  beforeEach(() => {
    vi.clearAllMocks();
    delete window.electron;

    vi.mocked(apiClient.getConfig).mockResolvedValue({
      executionMode: 'colab',
      defaultStoragePath: '/workspace/storage',
      colab: {
        tunnelUrl: 'https://colab-proxy-abc.ngrok.app',
        gpuName: 'NVIDIA A100-SXM4-40GB',
        vramTotalMb: 40960,
        vramUsedMb: 8200,
      },
    } as unknown as StudioConfig);

    vi.mocked(apiClient.getHealth).mockResolvedValue({
      status: 'ok',
      executionMode: 'colab',
      storage: { path: '/workspace/storage', reachable: true, availableBytes: 1000000 },
      worker: {
        reachable: true,
        executionMode: 'colab',
        gpuName: 'NVIDIA A100-SXM4-40GB',
        vramTotalMb: 40960,
        vramUsedMb: 8200,
        latencyMs: 42,
      },
    } as unknown as HealthResponse);

    vi.mocked(apiClient.listProjects).mockResolvedValue([]);
    vi.mocked(apiClient.listModels).mockResolvedValue([]);
    vi.mocked(apiClient.listBrandKits).mockResolvedValue([]);
    vi.mocked(apiClient.listCharacters).mockResolvedValue([]);
    vi.mocked(apiClient.listGenerations).mockResolvedValue([mockGen]);
  });

  it('renders ProjectsHome then opens project Studio view and CharactersModal from Ingrédients -> Gérer', async () => {
    render(<App />);

    const uncategorizedCard = await screen.findByTestId('project-card-proj_uncategorized');
    expect(screen.queryByTestId('floating-prompt-dock')).not.toBeInTheDocument();
    fireEvent.click(uncategorizedCard);

    await waitFor(() => {
      expect(screen.getByText('Concept art of an autonomous agent swarm')).toBeInTheDocument();
    });

    expect(screen.queryByTestId('agents-workspace-view')).not.toBeInTheDocument();
    expect(screen.queryByTestId('app-mode-switch')).not.toBeInTheDocument();
    expect(screen.getByRole('switch', { name: /Basculer Agent/i })).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-ingredients-panel-btn'));
    const manageBtn = await screen.findByTestId('manage-characters-btn');
    fireEvent.click(manageBtn);

    await waitFor(() => {
      expect(screen.getByText(/Nouveau personnage/i)).toBeInTheDocument();
    });
  });
});
