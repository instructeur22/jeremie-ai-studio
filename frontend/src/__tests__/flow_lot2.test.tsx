import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { FlowNavRail } from '../components/studio/FlowNavRail';
import { FloatingPromptDock } from '../components/dock/FloatingPromptDock';
import { FlowCharactersView } from '../components/characters/FlowCharactersView';
import { MediaCard } from '../components/gallery/MediaCard';
import { isSafeMediaUrl, resolveCharacterSheetSrc } from '../components/characters/characterArchetypes';
import { apiClient } from '../services/apiClient';
import type {
  BrandKit,
  Character,
  Generation,
  HealthResponse,
  ModelDefinition,
  StudioConfig,
} from '../types/studio';

vi.mock('../services/apiClient', () => ({
  apiClient: {
    getConfig: vi.fn(),
    getHealth: vi.fn(),
    listProjects: vi.fn(),
    listGenerations: vi.fn(),
    listModels: vi.fn(),
    listBrandKits: vi.fn(),
    listCharacters: vi.fn(),
    createCharacter: vi.fn(),
    deleteCharacter: vi.fn(),
    generateCharacterSheet: vi.fn(),
    listAgentInstructions: vi.fn(),
    submitGeneration: vi.fn(),
    toggleFavorite: vi.fn(),
    cancelTask: vi.fn(),
    subscribeTaskStatus: vi.fn(() => () => {}),
    uploadFile: vi.fn(),
  },
  getMediaFileUrl: (g: { filePath?: string | null }) => g.filePath || '',
  getMediaThumbnailUrl: (g: { thumbnailPath?: string | null; filePath?: string | null }) =>
    g.thumbnailPath || g.filePath || '',
}));

const mockModels: ModelDefinition[] = [
  {
    id: 'minimax-h3-video',
    name: 'MiniMax H3 Video',
    type: 'video',
    capabilities: {
      aspectRatios: ['16:9', '9:16'],
      durations: ['5s', '10s'],
      resolutions: ['720p', '1080p'],
      supportsFirstFrame: true,
      supportsLastFrame: true,
      supportsEnhance: true,
    },
  },
];

const mockCharacters: Character[] = [
  {
    id: 'char_elena',
    name: 'Elena',
    triggerToken: '@Elena',
    physicalPrompt: 'Cyberpunk netrunner with silver hair',
    archetype: 'The Wildcard',
    visualAnchors: ['silver hair'],
    enginePreference: 'local',
    referenceImagePath: '/missing/elena.png',
    createdAt: '2026-11-12T10:00:00Z',
  },
];

const mockBrandKits: BrandKit[] = [
  {
    id: 'bk_studio',
    name: 'Studio Noir',
    overview: 'Minimal high contrast editorial identity',
    colors: [{ hex: '#111111', label: 'Ink', isDominant: true }],
    fonts: [{ family: 'Google Sans Text', weight: '500' }],
    logos: [],
    referenceImages: [],
    voices: [],
    captions: [],
    guidelines: [],
    createdAt: '2026-11-10T10:00:00Z',
    updatedAt: '2026-11-10T10:00:00Z',
  },
];

const mockGenerations: Generation[] = [
  {
    id: 'gen_lot2_1',
    status: 'completed',
    mediaType: 'image',
    prompt: 'Neon rainy alley portrait',
    filePath: '/outputs/alley.png',
    thumbnailPath: '/outputs/alley_thumb.png',
    modelId: 'flux-dev',
    modelName: 'FLUX.1 Dev',
    isFavorite: false,
    parameters: { seed: 7, aspectRatio: '16:9', resolution: '1080p', duration: '5s' },
    references: {},
    createdAt: '2026-11-12T12:00:00Z',
  },
];

describe('Google Flow Lot 2 — Nav Rail, 3-Col Add Menu & Flow Characters View', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.getConfig).mockResolvedValue({ executionMode: 'local' } as StudioConfig);
    vi.mocked(apiClient.getHealth).mockResolvedValue({
      status: 'healthy',
      executionMode: 'local',
      worker: { reachable: true },
    } as HealthResponse);
    vi.mocked(apiClient.listProjects).mockResolvedValue([]);
    vi.mocked(apiClient.listModels).mockResolvedValue(mockModels);
    vi.mocked(apiClient.listBrandKits).mockResolvedValue(mockBrandKits);
    vi.mocked(apiClient.listCharacters).mockResolvedValue(mockCharacters);
    vi.mocked(apiClient.listAgentInstructions).mockResolvedValue([]);
    vi.mocked(apiClient.listGenerations).mockResolvedValue(mockGenerations);
  });

  it('FlowNavRail switches sections and collapses/expands cleanly', () => {
    const onToggleCollapse = vi.fn();
    const onSelectNav = vi.fn();

    const { rerender } = render(
      <FlowNavRail
        activeNav="all"
        collapsed={false}
        onToggleCollapse={onToggleCollapse}
        onSelectNav={onSelectNav}
        sceneCount={2}
      />,
    );

    expect(screen.getByText('Tous les éléments')).toBeInTheDocument();
    expect(screen.getByText('Personnages')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('flow-rail-characters'));
    expect(onSelectNav).toHaveBeenCalledWith('characters');

    fireEvent.click(screen.getByTestId('flow-rail-toggle'));
    expect(onToggleCollapse).toHaveBeenCalledTimes(1);

    rerender(
      <FlowNavRail
        activeNav="characters"
        collapsed={true}
        onToggleCollapse={onToggleCollapse}
        onSelectNav={onSelectNav}
      />,
    );
    expect(screen.queryByText('Tous les éléments')).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Déplier le menu latéral/i)).toBeInTheDocument();
  });

  it('FloatingPromptDock + opens 3-column FlowAddMenu and injects selected character token into prompt', async () => {
    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        generations={mockGenerations}
        activeProjectName="Campagne Flow"
        onSubmitGeneration={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId('dock-add-btn'));
    expect(screen.getByTestId('dock-add-popover')).toBeInTheDocument();
    expect(screen.getByText('Campagne Flow')).toBeInTheDocument();

    // Wait for characters list inside 3-column menu
    const charItem = await screen.findByTestId('add-menu-item-char-char_elena');
    fireEvent.click(charItem);

    const primaryCta = screen.getByTestId('add-menu-primary-cta');
    expect(primaryCta).toHaveTextContent(/Ajouter @Elena au prompt/i);
    fireEvent.click(primaryCta);

    await waitFor(() => {
      expect(screen.queryByTestId('dock-add-popover')).not.toBeInTheDocument();
    });
    const textarea = screen.getByPlaceholderText(/Que voulez-vous créer/i) as HTMLTextAreaElement;
    expect(textarea.value).toContain('@Elena');
  });

  it('FlowCharactersView renders 6 Flow archetypes, creates a character and falls back cleanly on broken sheet', async () => {
    vi.mocked(apiClient.createCharacter).mockResolvedValue(mockCharacters[0]);
    const onBack = vi.fn();
    const onInsert = vi.fn();

    render(
      <FlowCharactersView
        onBackToProject={onBack}
        onInsertCharacterToken={onInsert}
      />,
    );

    expect(screen.getByTestId('flow-archetype-card-The Eccentric')).toBeInTheDocument();
    expect(screen.getByTestId('flow-archetype-card-The Fantastical')).toBeInTheDocument();

    // Image fallback on error
    const img = await screen.findByAltText('Elena');
    fireEvent.error(img);
    expect(screen.getByTestId('character-sheet-fallback-char_elena')).toBeInTheDocument();

    // Pre-fill by clicking an archetype card and submit
    fireEvent.click(screen.getByTestId('flow-archetype-card-The Eccentric'));
    fireEvent.click(screen.getByRole('button', { name: /Créer la fiche personnage/i }));

    await waitFor(() => {
      expect(apiClient.createCharacter).toHaveBeenCalledWith(
        expect.objectContaining({
          archetype: 'The Eccentric',
        }),
      );
    });
  });

  it('App hides FlowNavRail on ProjectsHome and toggles FlowCharactersView inside a project', async () => {
    render(<App />);

    const projectCard = await screen.findByTestId('project-card-proj_uncategorized');
    expect(screen.queryByTestId('flow-nav-rail')).not.toBeInTheDocument();

    fireEvent.click(projectCard);

    await waitFor(() => {
      expect(screen.getByTestId('flow-nav-rail')).toBeInTheDocument();
      expect(screen.getByTestId('dock-add-btn')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('flow-rail-characters'));
    await waitFor(() => {
      expect(screen.getByTestId('flow-characters-view')).toBeInTheDocument();
      expect(screen.queryByTestId('dock-add-btn')).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('characters-view-back-btn'));
    await waitFor(() => {
      expect(screen.queryByTestId('flow-characters-view')).not.toBeInTheDocument();
      expect(screen.getByTestId('dock-add-btn')).toBeInTheDocument();
    });
  });

  it('resolveCharacterSheetSrc sanitizes unsafe schemes, Windows backslashes, and trailing slashes', () => {
    expect(isSafeMediaUrl('javascript:alert(1)')).toBe(false);
    expect(isSafeMediaUrl('data:text/html,<script>1</script>')).toBe(false);
    expect(resolveCharacterSheetSrc('javascript:alert(1)')).toBeNull();
    expect(resolveCharacterSheetSrc('C:\\assets\\sheet final.png')).toBe('/api/uploads/sheet%20final.png');
    expect(resolveCharacterSheetSrc('folder/')).toBeNull();
    expect(resolveCharacterSheetSrc('/api/uploads/sheet.png')).toBe('/api/uploads/sheet.png');
    expect(resolveCharacterSheetSrc('blob:http://localhost/abc-123')).toBe('blob:http://localhost/abc-123');
    expect(resolveCharacterSheetSrc('/api/../etc/passwd')).toBeNull();
  });

  it('MediaCard renders semantic article + button without nested buttons or emojis', () => {
    const onSelect = vi.fn();
    render(<MediaCard generation={mockGenerations[0]} onSelect={onSelect} />);

    const card = screen.getByTestId('media-card-gen_lot2_1');
    expect(card.tagName).toBe('ARTICLE');
    const selectBtn = screen.getByRole('button', { name: /Inspecter Neon rainy alley portrait/i });
    fireEvent.click(selectBtn);
    expect(onSelect).toHaveBeenCalledWith(mockGenerations[0]);
    expect(card.textContent).not.toMatch(/🎥|🎨|⚏|🪄/);
  });
});

afterEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
});
