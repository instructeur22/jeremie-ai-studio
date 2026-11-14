import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CameraMotionPill } from '../components/dock/controls/CameraMotionPill';
import { ProjectsHome } from '../components/projects/ProjectsHome';
import { StudioSidePanel } from '../components/studio/StudioSidePanel';
import { apiClient } from '../services/apiClient';

vi.mock('../services/apiClient', () => ({
  apiClient: {
    listProjects: vi.fn(),
    createProject: vi.fn(),
    listCharacters: vi.fn(),
    breakdownStory: vi.fn(),
  },
  getMediaThumbnailUrl: (g: { id: string; mediaType?: string; thumbnailPath?: string | null; filePath?: string | null }) =>
    g.thumbnailPath ? `/api/generations/${g.id}/thumbnail` : (g.mediaType === 'video' ? `/api/generations/${g.id}/thumbnail` : `/api/generations/${g.id}/file`),
}));

describe('Google Flow UI Refonte — Nouveaux Composants', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.listProjects).mockResolvedValue([
      {
        id: 'proj_uncategorized',
        name: 'Non classé',
        description: 'Générations créées sans projet explicite.',
        storagePath: null,
        createdAt: '2026-11-12T10:00:00Z',
        updatedAt: '2026-11-12T10:00:00Z',
      },
      {
        id: 'proj_cinema_1',
        name: 'Court-métrage Cyberpunk',
        description: 'Séquence néon sous la pluie',
        storagePath: null,
        createdAt: '2026-11-12T12:00:00Z',
        updatedAt: '2026-11-12T12:00:00Z',
      },
    ]);
    vi.mocked(apiClient.listCharacters).mockResolvedValue([
      {
        id: 'char_astrid',
        name: 'Astrid',
        triggerToken: '@Astrid',
        physicalPrompt: 'Nordic warrior with platinum braid and cyan glowing runes',
        archetype: 'The Fantastical',
        visualAnchors: ['platinum braid', 'cyan glowing runes'],
        referenceImagePath: null,
        createdAt: '2026-11-12T10:00:00Z',
      },
    ]);
  });

  it('ProjectsHome affiche la grille des projets, le projet système Non classé et les modèles d’inspiration', async () => {
    const onOpenProject = vi.fn();
    const onRemixExample = vi.fn();

    render(
      <ProjectsHome
        onOpenProject={onOpenProject}
        onRemixExample={onRemixExample}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('project-card-proj_uncategorized')).toBeInTheDocument();
      expect(screen.getByTestId('project-card-proj_cinema_1')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('project-card-proj_cinema_1'));
    expect(onOpenProject).toHaveBeenCalledWith(
      expect.objectContaining({ id: 'proj_cinema_1', name: 'Court-métrage Cyberpunk' })
    );

    fireEvent.click(screen.getByTestId('use-inspiration-ex-cyber-rain'));
    expect(onRemixExample).toHaveBeenCalledWith(
      expect.stringContaining('ruelle néon'),
      'video'
    );
  });

  it('CameraMotionPill permet de sélectionner un mouvement de caméra cinéma', () => {
    const onChange = vi.fn();
    render(<CameraMotionPill value="static" onChange={onChange} />);

    const trigger = screen.getByTestId('camera-motion-pill');
    expect(trigger).toHaveTextContent('Fixe');

    fireEvent.click(trigger);
    const staticOption = screen.getByTestId('camera-motion-opt-static');
    expect(staticOption).toHaveAttribute('aria-pressed', 'true');
    const orbitOption = screen.getByTestId('camera-motion-opt-orbit');
    expect(orbitOption).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(orbitOption);

    expect(onChange).toHaveBeenCalledWith('orbit');
  });

  it('StudioSidePanel affiche les onglets Ingrédients et Assistant et déclenche Gérer / Nouveau', async () => {
    const onInsertToken = vi.fn();
    const onTabChange = vi.fn();
    const onOpenCharactersModal = vi.fn();
    const onOpenCreateBrandKit = vi.fn();

    render(
      <StudioSidePanel
        activeTab="ingredients"
        onTabChange={onTabChange}
        brandKits={[]}
        generations={[]}
        onInsertToken={onInsertToken}
        onOpenCharactersModal={onOpenCharactersModal}
        onOpenCreateBrandKit={onOpenCreateBrandKit}
        onApplyStoryboardSegments={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('side-ingredient-char-char_astrid')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('side-ingredient-char-char_astrid'));
    expect(onInsertToken).toHaveBeenCalledWith('@Astrid');

    fireEvent.click(screen.getByTestId('manage-characters-btn'));
    expect(onOpenCharactersModal).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId('new-brand-kit-btn'));
    expect(onOpenCreateBrandKit).toHaveBeenCalledTimes(1);

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onTabChange).toHaveBeenCalledWith(null);
  });

  it('StudioSidePanel onglet Assistant découpe une idée via breakdownStory et envoie au Scenebuilder', async () => {
    const onApplyStoryboardSegments = vi.fn();
    vi.mocked(apiClient.breakdownStory).mockResolvedValue({
      numSegments: 1,
      totalDurationSec: 5,
      sceneOverview: 'Plan néon nocturne',
      characters: [],
      segments: [
        {
          index: 1,
          durationSec: 5,
          shotType: 'wide',
          actionPrompt: 'Hero enters alley',
          compiledPrompt: 'Hero enters alley',
          characterIds: [],
          characterAnchors: [],
        },
      ],
    });

    render(
      <StudioSidePanel
        activeTab="assistant"
        onTabChange={vi.fn()}
        brandKits={[]}
        generations={[]}
        onInsertToken={vi.fn()}
        onOpenCharactersModal={vi.fn()}
        onOpenCreateBrandKit={vi.fn()}
        onApplyStoryboardSegments={onApplyStoryboardSegments}
      />
    );

    const textarea = screen.getByLabelText(/Idée d'histoire/i);
    fireEvent.change(textarea, { target: { value: 'Néon cyberpunk sous la pluie' } });
    fireEvent.submit(textarea.closest('form')!);

    await waitFor(() => {
      expect(screen.getByTestId('apply-to-scenebuilder-btn')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId('apply-to-scenebuilder-btn'));
    expect(onApplyStoryboardSegments).toHaveBeenCalledTimes(1);
  });

  it('ProjectsHome choisit la miniature d’un média terminé plutôt qu’un rendu échoué sans fichier', async () => {
    const onOpenProject = vi.fn();
    render(
      <ProjectsHome
        onOpenProject={onOpenProject}
        onRemixExample={vi.fn()}
        generations={[
          {
            id: 'gen_fail',
            projectId: 'proj_cinema_1',
            status: 'failed',
            mediaType: 'video',
            prompt: 'Échec sans fichier',
            modelId: 'wan-2.2-i2v',
            modelName: 'Wan 2.2',
            isFavorite: false,
            parameters: { seed: 1, aspectRatio: '16:9', resolution: '1080p', duration: '5s' },
            references: {},
            createdAt: '2026-11-14T12:00:00Z',
          },
          {
            id: 'gen_ok',
            projectId: 'proj_cinema_1',
            status: 'completed',
            mediaType: 'video',
            prompt: 'Plan réussi',
            filePath: '/outputs/ok.mp4',
            modelId: 'wan-2.2-i2v',
            modelName: 'Wan 2.2',
            isFavorite: false,
            parameters: { seed: 2, aspectRatio: '16:9', resolution: '1080p', duration: '5s' },
            references: {},
            createdAt: '2026-11-14T11:00:00Z',
          },
        ]}
      />
    );

    const card = await screen.findByTestId('project-card-proj_cinema_1');
    const img = card.querySelector('img');
    expect(img).not.toBeNull();
    expect(img?.getAttribute('src')).toBe('/api/generations/gen_ok/thumbnail');
  });
});

afterEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
});
