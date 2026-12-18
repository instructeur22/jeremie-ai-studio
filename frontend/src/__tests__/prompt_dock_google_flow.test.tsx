import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { FloatingPromptDock } from '../components/dock/FloatingPromptDock';
import { apiClient } from '../services/apiClient';
import type { ModelDefinition, BrandKit, Generation } from '../types/studio';

const mockModels: ModelDefinition[] = [
  {
    id: 'minimax-h3',
    name: 'MiniMax H3 Video',
    type: 'video',
    badge: 'Local',
    capabilities: {
      aspectRatios: ['16:9', '9:16'],
      resolutions: ['1080p'],
      durations: ['5s', '10s'],
    },
  },
];

const mockBrandKits: BrandKit[] = [
  {
    id: 'bk-1',
    name: 'CyberpunkStudios',
    overview: 'Cyberpunk visual identity and assets',
    colors: [],
    logos: [],
    fonts: [],
    referenceImages: [],
    voices: [],
    captions: [],
    guidelines: [],
    createdAt: '2026-10-29T10:00:00Z',
    updatedAt: '2026-10-29T10:00:00Z',
  },
];

const mockInstructions = [
  {
    id: 'inst-1',
    title: 'Volumetric Cinematic Lighting',
    description: 'Use 35mm lens with soft atmospheric mist',
    isActive: true,
    referenceAssetUrls: [],
    order: 0,
    createdAt: '2026-10-29T10:00:00Z',
    updatedAt: '2026-10-29T10:00:00Z',
  },
];

describe('FloatingPromptDock - Google Flow Pro Alignment', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(apiClient, 'listAgentInstructions').mockResolvedValue(mockInstructions);
    vi.spyOn(apiClient, 'listCharacters').mockResolvedValue([]);
    vi.spyOn(apiClient, 'estimateWorkload').mockResolvedValue({
      mediaType: 'video',
      modelId: 'minimax-h3',
      numSegments: 1,
      totalDurationSec: 5,
      isChained: false,
      estimatedSecondsGpu: 60,
      estimatedVramGb: 12,
      vramTotalGb: 16,
      detectedCharacters: [],
      detectedDialoguesCount: 0,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders Agent switch and toggles state', async () => {
    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        onSubmitGeneration={vi.fn()}
      />,
    );

    const agentToggle = await screen.findByRole('switch', { name: /Basculer Agent/i });
    expect(agentToggle).toBeInTheDocument();
    expect(agentToggle).toHaveAttribute('aria-checked', 'true');

    fireEvent.click(agentToggle);
    expect(agentToggle).toHaveAttribute('aria-checked', 'false');
  });

  it('opens Flow add popover (+) and unified settings popover (summary pill)', async () => {
    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        onSubmitGeneration={vi.fn()}
      />,
    );

    const addBtn = await screen.findByTestId('dock-add-btn');
    fireEvent.click(addBtn);
    expect(screen.getByTestId('dock-add-popover')).toBeInTheDocument();
    expect(screen.getByTestId('toggle-refs-strip-btn')).toBeInTheDocument();

    const summaryPill = screen.getByTestId('dock-summary-pill');
    fireEvent.click(summaryPill);
    expect(screen.queryByTestId('dock-add-popover')).not.toBeInTheDocument();
    expect(screen.getByTestId('dock-settings-popover')).toBeInTheDocument();
    expect(screen.getByRole('tablist', { name: /Mode de création/i })).toBeInTheDocument();
  });

  it('renders EngineSelectorPill when summary pill is expanded and hides LLM tab', async () => {
    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        onSubmitGeneration={vi.fn()}
      />,
    );

    expect(screen.queryByRole('tab', { name: 'LLM' })).not.toBeInTheDocument();

    const summaryPill = await screen.findByTestId('dock-summary-pill');
    fireEvent.click(summaryPill);

    const pill = await screen.findByRole('button', { name: /Moteur: Local RTX 5000 Ada/i });
    expect(pill).toBeInTheDocument();

    fireEvent.click(pill);

    // Menu should expose pure local RTX engine without Cloud/Colab options
    expect(await screen.findByText(/100% Local/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Option Cloud API/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Option Hybride/i })).not.toBeInTheDocument();
  });

  it('opens Agent Instructions drawer and Ingredients popover', async () => {
    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        onSubmitGeneration={vi.fn()}
      />,
    );

    // Open Agent Instructions Drawer
    const instructionsBtn = await screen.findByRole('button', { name: /Agent Instructions/i });
    fireEvent.click(instructionsBtn);

    expect(await screen.findByTestId('agent-instructions-drawer')).toBeInTheDocument();

    // Close drawer
    fireEvent.click(screen.getByLabelText('Fermer'));

    // Open Ingredients Popover
    const ingredientsBtn = screen.getAllByRole('button', { name: /@ Ingrédients/i })[0];
    fireEvent.click(ingredientsBtn);

    expect(await screen.findByTestId('ingredients-popover')).toBeInTheDocument();
  });

  it('submits generation with agentEnabled, enginePreference, and activeInstructionIds', async () => {
    const mockSubmit = vi.fn().mockResolvedValue({});
    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        onSubmitGeneration={mockSubmit}
      />,
    );

    await screen.findByRole('switch', { name: /Basculer Agent/i });

    // Type prompt
    const textarea = screen.getByPlaceholderText(/Que voulez-vous créer/i);
    fireEvent.change(textarea, { target: { value: 'Epic drone shot of cyberpunk neon city' } });

    // Submit
    const submitBtn = screen.getByRole('button', { name: /Submit/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(mockSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          prompt: 'Epic drone shot of cyberpunk neon city',
          parameters: expect.objectContaining({
            steps: 25,
            agentEnabled: true,
            enginePreference: 'local',
            activeInstructionIds: ['inst-1'],
          }),
        }),
      );
    });
  });

  it('sanitizes unsafe brand kit logo URLs in FlowAddMenu and disables submit without model', async () => {
    const unsafeKit: BrandKit = {
      ...mockBrandKits[0],
      id: 'bk-unsafe',
      name: 'UnsafeKit',
      logos: [{ id: 'logo-1', filePath: 'javascript:alert(1)', label: 'Unsafe' }],
    };
    render(
      <FloatingPromptDock
        models={[]}
        brandKits={[unsafeKit]}
        onSubmitGeneration={vi.fn()}
      />,
    );
    const textarea = await screen.findByPlaceholderText(/Que voulez-vous créer/i);
    fireEvent.change(textarea, { target: { value: 'Prompt without model' } });
    expect(screen.getByRole('button', { name: /Submit/i })).toBeDisabled();

    fireEvent.click(screen.getByTestId('dock-add-btn'));
    const imgs = document.querySelectorAll('img[src^="javascript:"]');
    expect(imgs.length).toBe(0);
  });

  it('keeps steps=25 and frameRate=48fps when remixContext has legacy null parameters', async () => {
    const mockSubmit = vi.fn().mockResolvedValue({});
    const legacyRemix: Generation = {
      id: 'gen_legacy',
      status: 'completed',
      mediaType: 'video',
      prompt: 'Drone over icy fjord',
      modelId: 'minimax-h3',
      modelName: 'MiniMax H3 Video',
      parameters: {
        seed: 77,
        aspectRatio: '9:16',
        resolution: '1080p',
        duration: '10s',
        steps: null,
        frameRate: null,
      },
      references: {},
      isFavorite: false,
      createdAt: '2026-11-13T20:00:00Z',
    };

    render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        remixContext={legacyRemix}
        onClearRemix={vi.fn()}
        onSubmitGeneration={mockSubmit}
      />,
    );

    const textarea = await screen.findByPlaceholderText(/Que voulez-vous créer/i);
    await waitFor(() => expect(textarea).toHaveValue('Drone over icy fjord'));

    fireEvent.click(screen.getByRole('button', { name: /Submit/i }));
    await waitFor(() => {
      expect(mockSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          modelId: 'minimax-h3',
          parameters: expect.objectContaining({
            aspectRatio: '9:16',
            duration: '10s',
            steps: 25,
            frameRate: '48fps',
          }),
          references: expect.objectContaining({
            imageRefs: [],
            videoRefs: [],
            audioRefs: [],
          }),
        }),
      );
    });
  });

  it('clears stale startFrame when remixing a card with empty references', async () => {
    const mockSubmit = vi.fn().mockResolvedValue({});
    const initialWithRef: Generation = {
      id: 'gen_with_ref',
      status: 'completed',
      mediaType: 'video',
      prompt: 'First prompt',
      modelId: 'minimax-h3',
      modelName: 'MiniMax H3 Video',
      parameters: {
        seed: 1,
        aspectRatio: '16:9',
        resolution: '1080p',
        duration: '5s',
        steps: 25,
        frameRate: '48fps',
      },
      references: { startFrame: '/api/uploads/old_frame.png', imageRefs: ['/api/uploads/old.png'] },
      isFavorite: false,
      createdAt: '2026-11-13T19:00:00Z',
    };
    const t2vRemix: Generation = {
      ...initialWithRef,
      id: 'gen_t2v_clean',
      prompt: 'Clean T2V remix prompt',
      references: {},
    };

    const { rerender } = render(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        remixContext={initialWithRef}
        onClearRemix={vi.fn()}
        onSubmitGeneration={mockSubmit}
      />,
    );
    const textarea = await screen.findByPlaceholderText(/Que voulez-vous créer/i);
    await waitFor(() => expect(textarea).toHaveValue('First prompt'));

    rerender(
      <FloatingPromptDock
        models={mockModels}
        brandKits={mockBrandKits}
        remixContext={t2vRemix}
        onClearRemix={vi.fn()}
        onSubmitGeneration={mockSubmit}
      />,
    );
    await waitFor(() => expect(textarea).toHaveValue('Clean T2V remix prompt'));

    fireEvent.click(screen.getByRole('button', { name: /Submit/i }));
    await waitFor(() => {
      const payload = mockSubmit.mock.calls[0][0];
      expect(payload.references.startFrame).toBeUndefined();
      expect(payload.references.imageRefs).toEqual([]);
    });
  });

  it('retains audio model acestep-1.5 across models reload and remixes audio without video params', async () => {
    const mockSubmit = vi.fn().mockResolvedValue({});
    const audioModels: ModelDefinition[] = [
      {
        id: 'ltx-2.5',
        name: 'LTX-2.5 22B Distilled',
        type: 'video',
        badge: 'Local',
        capabilities: { aspectRatios: ['16:9', '9:16'], resolutions: ['1080p'], durations: ['5s', '10s'] },
      },
      {
        id: 'acestep-1.5',
        name: 'ACE-Step 1.5 Turbo Music',
        type: 'audio',
        badge: 'Local',
        capabilities: { aspectRatios: [], resolutions: [], durations: ['30s', '60s'] },
      },
    ];
    const audioRemix: Generation = {
      id: 'gen_audio_1',
      status: 'completed',
      mediaType: 'audio',
      prompt: 'Ambient cyber noir synth',
      modelId: 'acestep-1.5',
      modelName: 'ACE-Step 1.5 Turbo Music',
      parameters: { seed: 5, aspectRatio: '16:9', resolution: '1080p', duration: '30s' },
      references: {},
      isFavorite: false,
      createdAt: '2026-12-17T10:00:00Z',
    };

    const { rerender } = render(
      <FloatingPromptDock
        models={audioModels}
        brandKits={mockBrandKits}
        remixContext={audioRemix}
        onClearRemix={vi.fn()}
        onSubmitGeneration={mockSubmit}
      />,
    );

    const summaryPill = await screen.findByTestId('dock-summary-pill');
    await waitFor(() => {
      expect(summaryPill).toHaveTextContent('ACE-Step 1.5 Turbo Music');
      expect(summaryPill).not.toHaveTextContent('1080p');
    });

    // Updating models prop must NOT overwrite the selected audio model
    rerender(
      <FloatingPromptDock
        models={[...audioModels]}
        brandKits={mockBrandKits}
        onClearRemix={vi.fn()}
        onSubmitGeneration={mockSubmit}
      />,
    );
    expect(summaryPill).toHaveTextContent('ACE-Step 1.5 Turbo Music');

    fireEvent.click(screen.getByRole('button', { name: /Submit/i }));
    await waitFor(() => {
      expect(mockSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          modelId: 'acestep-1.5',
          type: 'audio',
        }),
      );
    });
  });
});
