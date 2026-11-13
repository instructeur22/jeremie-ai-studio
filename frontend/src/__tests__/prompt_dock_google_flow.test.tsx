import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { FloatingPromptDock } from '../components/dock/FloatingPromptDock';
import { apiClient } from '../services/apiClient';
import type { ModelDefinition, BrandKit } from '../types/studio';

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

    // Menu should appear with Cloud API and Hybride
    const cloudOption = await screen.findByRole('button', { name: /Option Cloud API/i });
    fireEvent.click(cloudOption);

    expect(screen.getByRole('button', { name: /Moteur: Cloud API/i })).toBeInTheDocument();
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
});
