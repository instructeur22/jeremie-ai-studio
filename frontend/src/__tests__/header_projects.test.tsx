import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AskHelpDrawer } from '../components/header/AskHelpDrawer';
import { FavoriteFilterToggle } from '../components/header/FavoriteFilterToggle';
import { NotificationsPopover } from '../components/header/NotificationsPopover';
import { ProjectsDrawer } from '../components/header/ProjectsDrawer';
import { TopNavBar } from '../components/header/TopNavBar';
import { WorkerStatusAvatar } from '../components/header/WorkerStatusAvatar';
import { apiClient } from '../services/apiClient';
import type { HealthResponse, Project, StudioConfig } from '../types/studio';

vi.mock('../services/apiClient', () => ({
  apiClient: {
    getConfig: vi.fn(), switchExecutionMode: vi.fn(), updateColabUrl: vi.fn(),
    getHealth: vi.fn(), listProjects: vi.fn(), createProject: vi.fn(), deleteProject: vi.fn(),
  },
}));

describe('TopNavBar and Header Components', () => {
  beforeEach(() => { vi.clearAllMocks(); });
  afterEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
    vi.clearAllMocks();
  });

  describe('FavoriteFilterToggle', () => {
    it('renders favorite toggle button and title', () => {
      const onToggle = vi.fn();
      render(<FavoriteFilterToggle active={false} onToggle={onToggle} />);
      expect(screen.getByText('Image & Video')).toBeInTheDocument();
      const btn = screen.getByRole('button', { name: /favoris/i });
      fireEvent.click(btn);
      expect(onToggle).toHaveBeenCalledTimes(1);
    });

    it('displays active state with filled star styling', () => {
      render(<FavoriteFilterToggle active={true} onToggle={() => {}} />);
      expect(screen.getByRole('button', { name: /favoris/i })).toHaveClass('text-amber-500');
    });
  });

  describe('AskHelpDrawer', () => {
    it('opens help modal when clicked', async () => {
      render(<AskHelpDrawer />);
      fireEvent.click(screen.getByRole('button', { name: /ask/i }));
      await waitFor(() => {
        expect(screen.getByText(/Centre d'aide & Documentation/i)).toBeInTheDocument();
      });
      expect(screen.getByText(/Foire Aux Questions/i)).toBeInTheDocument();
      expect(screen.getByText(/Gestion de la VRAM/i)).toBeInTheDocument();
    });
  });

  describe('ProjectsDrawer', () => {
    const mockProjects: Project[] = [{
      id: 'proj_1', name: 'Campagne Été', description: 'Vidéos de lancement',
      colorTag: '#3B82F6', storagePath: '/mnt/storage/ete', createdAt: '2026-10-24T12:00:00Z', updatedAt: '2026-10-24T12:00:00Z',
    }];

    it('renders project list and allows creating a new project with storagePath', async () => {
      vi.mocked(apiClient.listProjects).mockResolvedValue(mockProjects);
      vi.mocked(apiClient.createProject).mockResolvedValue({
        id: 'proj_2', name: 'Projet Automne', description: 'Teaser',
        colorTag: '', storagePath: '/mnt/storage/automne', createdAt: '2026-10-24T13:00:00Z', updatedAt: '2026-10-24T13:00:00Z',
      });

      render(<ProjectsDrawer activeProjectId={null} onSelectProject={vi.fn()} />);
      fireEvent.click(screen.getByRole('button', { name: /projets/i }));

      await waitFor(() => {
        expect(screen.getByText('Campagne Été')).toBeInTheDocument();
        expect(screen.getByText('/mnt/storage/ete')).toBeInTheDocument();
      });

      fireEvent.change(screen.getByPlaceholderText(/Nom du projet/i), { target: { value: 'Projet Automne' } });
      fireEvent.change(screen.getByPlaceholderText(/Chemin de stockage personnalisé/i), { target: { value: '/mnt/storage/automne' } });
      fireEvent.click(screen.getByRole('button', { name: /Créer le projet/i }));

      await waitFor(() => {
        expect(apiClient.createProject).toHaveBeenCalledWith({
          name: 'Projet Automne', description: undefined, colorTag: undefined, storagePath: '/mnt/storage/automne',
        });
      });
    });
  });

  describe('NotificationsPopover', () => {
    it('renders notifications popover with empty state or items', async () => {
      render(<NotificationsPopover notifications={[{ id: 'notif_1', title: 'Tâche terminée', message: 'Génération réussie', time: '12:45' }]} />);
      fireEvent.click(screen.getByRole('button', { name: /notifications/i }));
      await waitFor(() => {
        expect(screen.getByText('Tâche terminée')).toBeInTheDocument();
        expect(screen.getByText('Génération réussie')).toBeInTheDocument();
      });
    });
  });

  describe('WorkerStatusAvatar', () => {
    it('renders pure local GPU status indicator and displays telemetry popover without Colab switch', async () => {
      const localHealth: Partial<HealthResponse> = {
        executionMode: 'local',
        status: 'healthy',
        worker: { reachable: true, gpu: 'NVIDIA RTX 5000 Ada', vramFreeMb: 15352, latencyMs: 12 },
      };
      vi.mocked(apiClient.getHealth).mockResolvedValue(localHealth as HealthResponse);
      render(<WorkerStatusAvatar />);
      await waitFor(() => { expect(screen.getByRole('button', { name: /statut worker local/i })).toBeInTheDocument(); });
      fireEvent.click(screen.getByRole('button', { name: /statut worker local/i }));
      await waitFor(() => {
        expect(screen.getByText(/Mode Local/i)).toBeInTheDocument();
        expect(screen.getByText(/NVIDIA RTX 5000 Ada/i)).toBeInTheDocument();
        expect(screen.getByText(/15352 Mo libre/i)).toBeInTheDocument();
        expect(screen.getByText(/12 ms/i)).toBeInTheDocument();
        expect(screen.queryByText(/Google Colab/i)).not.toBeInTheDocument();
      });
    });

    it('renders unreachable indicator when local worker is offline', async () => {
      const offlineHealth: Partial<HealthResponse> = {
        executionMode: 'local',
        status: 'degraded',
        worker: { reachable: false, gpu: null, vramFreeMb: null, latencyMs: null },
      };
      vi.mocked(apiClient.getHealth).mockResolvedValue(offlineHealth as HealthResponse);
      render(<WorkerStatusAvatar />);
      await waitFor(() => { expect(screen.getByRole('button', { name: /statut worker local/i })).toBeInTheDocument(); });
      fireEvent.click(screen.getByRole('button', { name: /statut worker local/i }));
      await waitFor(() => { expect(screen.getByText(/Inaccessible/i)).toBeInTheDocument(); });
    });

    it('clears stale reachable status when a subsequent getHealth poll fails', async () => {
      const healthy: Partial<HealthResponse> = {
        executionMode: 'local',
        status: 'healthy',
        worker: { reachable: true, gpu: 'NVIDIA RTX 5000 Ada', vramFreeMb: 12000, latencyMs: 8 },
      };
      vi.mocked(apiClient.getHealth)
        .mockResolvedValueOnce(healthy as HealthResponse)
        .mockRejectedValueOnce(new Error('Worker timeout'));
      render(<WorkerStatusAvatar />);
      fireEvent.click(await screen.findByRole('button', { name: /statut worker local/i }));
      await waitFor(() => { expect(screen.getByText(/En ligne \(100 % Local\)/i)).toBeInTheDocument(); });

      fireEvent.click(screen.getByRole('button', { name: /Rafraîchir le statut du worker/i }));
      await waitFor(() => {
        expect(screen.getByText(/Inaccessible/i)).toBeInTheDocument();
        expect(screen.getByText(/Worker timeout/i)).toBeInTheDocument();
      });
    });
  });

  describe('TopNavBar', () => {
    it('renders all sections without duplicate Projets drawer button', async () => {
      vi.mocked(apiClient.getConfig).mockResolvedValue({ executionMode: 'colab' } as StudioConfig);
      vi.mocked(apiClient.getHealth).mockResolvedValue({ worker: { reachable: true } } as HealthResponse);
      render(
        <TopNavBar
          isProjectView={true}
          onBackToProjectsHome={vi.fn()}
          favoritesOnly={false}
          onToggleFavorites={vi.fn()}
        />
      );

      await waitFor(() => { expect(screen.getByText('Image & Video')).toBeInTheDocument(); });
      expect(screen.getByRole('button', { name: /ask/i })).toBeInTheDocument();
      expect(screen.getByTestId('back-to-projects-btn')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /^projets$/i })).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: /notifications/i })).toBeInTheDocument();
    });

    it('renders clean home header without project tools when isProjectView is false', async () => {
      vi.mocked(apiClient.getConfig).mockResolvedValue({ executionMode: 'colab' } as StudioConfig);
      vi.mocked(apiClient.getHealth).mockResolvedValue({ worker: { reachable: true } } as HealthResponse);
      render(
        <TopNavBar
          isProjectView={false}
          onBackToProjectsHome={vi.fn()}
          onToggleScenebuilder={vi.fn()}
          onToggleSidePanel={vi.fn()}
          favoritesOnly={false}
          onToggleFavorites={vi.fn()}
        />
      );

      await waitFor(() => { expect(screen.getByText('Jeremie AI Studio')).toBeInTheDocument(); });
      expect(screen.queryByTestId('back-to-projects-btn')).not.toBeInTheDocument();
      expect(screen.queryByTestId('toggle-scenebuilder-btn')).not.toBeInTheDocument();
      expect(screen.queryByTestId('toggle-ingredients-panel-btn')).not.toBeInTheDocument();
    });

    it('invokes theme, scenebuilder, and side panel toggles with aria-pressed states', async () => {
      vi.mocked(apiClient.getConfig).mockResolvedValue({ executionMode: 'colab' } as StudioConfig);
      vi.mocked(apiClient.getHealth).mockResolvedValue({ worker: { reachable: true } } as HealthResponse);
      const onToggleTheme = vi.fn();
      const onToggleScenebuilder = vi.fn();
      const onToggleSidePanel = vi.fn();

      render(
        <TopNavBar
          isProjectView={true}
          activeProjectName="Mon Projet"
          onBackToProjectsHome={vi.fn()}
          theme="dark"
          onToggleTheme={onToggleTheme}
          scenebuilderOpen={true}
          onToggleScenebuilder={onToggleScenebuilder}
          sidePanelTab="ingredients"
          onToggleSidePanel={onToggleSidePanel}
          favoritesOnly={false}
          onToggleFavorites={vi.fn()}
        />
      );

      await waitFor(() => {
        expect(screen.getByTestId('theme-toggle-btn')).toBeInTheDocument();
      });

      fireEvent.click(screen.getByTestId('theme-toggle-btn'));
      expect(onToggleTheme).toHaveBeenCalledTimes(1);

      const sbBtn = screen.getByTestId('toggle-scenebuilder-btn');
      expect(sbBtn).toHaveAttribute('aria-pressed', 'true');
      fireEvent.click(sbBtn);
      expect(onToggleScenebuilder).toHaveBeenCalledTimes(1);

      expect(screen.getByTestId('toggle-ingredients-panel-btn')).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByTestId('toggle-assistant-panel-btn')).toHaveAttribute('aria-pressed', 'false');
      fireEvent.click(screen.getByTestId('toggle-assistant-panel-btn'));
      expect(onToggleSidePanel).toHaveBeenCalledWith('assistant');
    });
  });
});
