import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ConditioningTray } from '../components/dock/conditioning/ConditioningTray';
import { resolveAllBlobReferences } from '../components/dock/dockMediaHelpers';
import type { ModelDefinition } from '../types/studio';

const longcatModel: ModelDefinition = {
  id: 'longcat-avatar-1.5',
  name: 'LongCat-Avatar 1.5 (2 Orateurs)',
  type: 'lipsync',
  capabilities: {
    supportsImageRef: true,
    maxImageRefs: 1,
    supportsVideoRef: false,
    maxVideoRefs: 0,
    supportsAudio: true,
    maxAudioRefs: 2,
  },
};

const latentSyncModel: ModelDefinition = {
  id: 'latentsync',
  name: 'ByteDance LatentSync v1.6',
  type: 'lipsync',
  capabilities: {
    supportsImageRef: true,
    maxImageRefs: 1,
    supportsVideoRef: true,
    maxVideoRefs: 1,
    supportsAudio: true,
    maxAudioRefs: 1,
  },
};

describe('ConditioningTray multi-audio LongCat-Avatar-1.5', () => {
  it('renders 2 independent speaker voice slots when maxAudioRefs >= 2', () => {
    const onChange = vi.fn();
    render(
      <ConditioningTray
        mode="lip_sync"
        model={longcatModel}
        references={{ imageRefs: ['/api/uploads/two.png'], audioRefs: ['/api/uploads/left.wav', '/api/uploads/right.wav'] }}
        onReferencesChange={onChange}
      />
    );
    expect(screen.getByRole('button', { name: 'Image 2 personnages' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Voix 1 (Gauche)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Voix 2 (Droite)' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Supprimer la référence Voix 2 (Droite)' }));
    expect(onChange).toHaveBeenCalledWith({
      imageRefs: ['/api/uploads/two.png'],
      audioRefs: ['/api/uploads/left.wav'],
    });
  });

  it('preserves right voice slot position when clearing Voix 1 and resolving refs', async () => {
    const onChange = vi.fn();
    render(
      <ConditioningTray
        mode="lip_sync"
        model={longcatModel}
        references={{ imageRefs: ['/api/uploads/two.png'], audioRefs: ['/api/uploads/left.wav', '/api/uploads/right.wav'] }}
        onReferencesChange={onChange}
      />
    );
    fireEvent.click(screen.getByRole('button', { name: 'Supprimer la référence Voix 1 (Gauche)' }));
    expect(onChange).toHaveBeenCalledWith({
      imageRefs: ['/api/uploads/two.png'],
      audioRefs: ['', '/api/uploads/right.wav'],
    });

    const resolved = await resolveAllBlobReferences({
      audioRefs: ['', '/api/uploads/right.wav'],
    });
    expect(resolved.audioRefs).toEqual(['', '/api/uploads/right.wav']);

    const trimmed = await resolveAllBlobReferences({
      audioRefs: ['/api/uploads/left.wav', ''],
    });
    expect(trimmed.audioRefs).toEqual(['/api/uploads/left.wav']);
  });

  it('rejects video files dropped onto image-only LongCat slot', () => {
    const onChange = vi.fn();
    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => 'blob:mock-video');
    URL.revokeObjectURL = vi.fn();
    try {
      const { container } = render(
        <ConditioningTray
          mode="lip_sync"
          model={longcatModel}
          references={{ imageRefs: [], videoRefs: [], audioRefs: [] }}
          onReferencesChange={onChange}
        />
      );
      const inputs = container.querySelectorAll('input[data-testid="reference-slot-input"]');
      expect(inputs[0]).toHaveAttribute('accept', 'image/*');
      const videoFile = new File(['vid'], 'clip.mp4', { type: 'video/mp4' });
      fireEvent.change(inputs[0], { target: { files: [videoFile] } });
      expect(onChange).not.toHaveBeenCalled();
      expect(screen.getByRole('alert')).toHaveTextContent(/image fixe/i);
    } finally {
      URL.createObjectURL = origCreate;
      URL.revokeObjectURL = origRevoke;
    }
  });

  it('keeps single voice slot for standard 1-speaker lip_sync models', () => {
    render(
      <ConditioningTray
        mode="lip_sync"
        model={latentSyncModel}
        references={{ imageRefs: [], videoRefs: [], audioRefs: [] }}
        onReferencesChange={vi.fn()}
      />
    );
    expect(screen.getByText('Vidéo / Portrait source')).toBeInTheDocument();
    expect(screen.getByText('Voix / Audio vocal')).toBeInTheDocument();
    expect(screen.queryByText('Voix 2 (Droite)')).not.toBeInTheDocument();
  });
});
