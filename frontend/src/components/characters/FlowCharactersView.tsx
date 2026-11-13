import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowUp,
  Check,
  ImageOff,
  Loader2,
  Mic,
  Plus,
  RefreshCw,
  Trash2,
  Upload,
  User,
  Wand2,
} from 'lucide-react';
import { apiClient } from '../../services/apiClient';
import type { Character, CharacterArchetype, EnginePreference } from '../../types/studio';
import {
  CHARACTER_ARCHETYPES,
  VOICE_STYLE_OPTIONS,
  resolveCharacterSheetSrc,
} from './characterArchetypes';

export interface FlowCharactersViewProps {
  onBackToProject: () => void;
  onInsertCharacterToken: (token: string) => void;
  onCharactersChanged?: () => void;
}

export const FlowCharactersView: React.FC<FlowCharactersViewProps> = ({
  onBackToProject,
  onInsertCharacterToken,
  onCharactersChanged,
}) => {
  const [characters, setCharacters] = useState<Character[]>([]);
  const [loading, setLoading] = useState(true);
  const [archetypeFilter, setArchetypeFilter] = useState<string | null>(null);
  const [brokenSheetIds, setBrokenSheetIds] = useState<Record<string, boolean>>({});
  const [generatingSheetIds, setGeneratingSheetIds] = useState<Record<string, boolean>>({});

  // Formulaire / barre de création inspirée de flow_personnages.png
  const [selectedArchetype, setSelectedArchetype] = useState<CharacterArchetype>('The Familiar');
  const [nameInput, setNameInput] = useState('');
  const [promptInput, setPromptInput] = useState('');
  const [anchorText, setAnchorText] = useState('');
  const [visualAnchors, setVisualAnchors] = useState<string[]>([]);
  const [voiceStyle, setVoiceStyle] = useState('feminine_soft');
  const [enginePreference, setEnginePreference] = useState<EnginePreference>('local');
  const [uploadedImage, setUploadedImage] = useState<{ path: string; url: string } | null>(null);
  const [showAdvancedFields, setShowAdvancedFields] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const sseUnsubsRef = useRef<Map<string, () => void>>(new Map());
  const archetypeFilterRef = useRef<string | null>(archetypeFilter);
  const loadSeqRef = useRef(0);
  const isMountedRef = useRef(true);

  useEffect(() => {
    archetypeFilterRef.current = archetypeFilter;
  }, [archetypeFilter]);

  useEffect(() => {
    isMountedRef.current = true;
    const subs = sseUnsubsRef.current;
    return () => {
      isMountedRef.current = false;
      subs.forEach((unsub) => unsub());
      subs.clear();
    };
  }, []);

  const loadCharacters = useCallback(async (filter: string | null) => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    try {
      const list = await apiClient.listCharacters(filter || undefined);
      if (isMountedRef.current && seq === loadSeqRef.current) {
        setCharacters(list);
      }
    } catch (err) {
      console.error('Failed to load characters:', err);
      if (isMountedRef.current && seq === loadSeqRef.current) {
        setErrorMessage('Impossible de charger la liste des personnages.');
      }
    } finally {
      if (isMountedRef.current && seq === loadSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    loadCharacters(archetypeFilter);
  }, [archetypeFilter, loadCharacters]);

  const handleSelectArchetypeCard = (archetypeId: CharacterArchetype) => {
    const desc = CHARACTER_ARCHETYPES.find((item) => item.id === archetypeId);
    setSelectedArchetype(archetypeId);
    if (desc) {
      if (!nameInput.trim()) setNameInput(desc.sampleName);
      if (!promptInput.trim()) setPromptInput(desc.samplePrompt);
    }
  };

  const handleUploadImage = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await apiClient.uploadFile(file);
      setUploadedImage({ path: res.filePath, url: res.url });
    } catch (err) {
      console.error('Character image upload failed:', err);
      setErrorMessage("Impossible d'importer l'image de référence.");
    }
    e.target.value = '';
  };

  const handleAddAnchor = () => {
    const cleaned = anchorText.trim();
    if (!cleaned || visualAnchors.includes(cleaned)) return;
    setVisualAnchors((prev) => [...prev, cleaned]);
    setAnchorText('');
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanedPrompt = promptInput.trim();
    if (!cleanedPrompt) return;

    const derivedName =
      nameInput.trim() ||
      cleanedPrompt
        .split(/\s+/)
        .slice(0, 2)
        .join(' ')
        .replace(/[^a-zA-Z0-9À-ÿ ]/g, '') ||
      'Personnage';

    setSubmitting(true);
    setErrorMessage(null);
    try {
      await apiClient.createCharacter({
        name: derivedName,
        physicalPrompt: cleanedPrompt,
        archetype: selectedArchetype,
        visualAnchors,
        enginePreference,
        referenceImagePath: uploadedImage?.path || null,
        voiceStyle,
      });
      setNameInput('');
      setPromptInput('');
      setVisualAnchors([]);
      setAnchorText('');
      setUploadedImage(null);
      await loadCharacters(archetypeFilter);
      onCharactersChanged?.();
    } catch (err) {
      console.error('Failed to create character:', err);
      setErrorMessage('Échec de création de la fiche personnage.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleGenerateSheet = async (characterId: string) => {
    setGeneratingSheetIds((prev) => ({ ...prev, [characterId]: true }));
    setErrorMessage(null);
    sseUnsubsRef.current.get(characterId)?.();
    sseUnsubsRef.current.delete(characterId);
    try {
      const res = await apiClient.generateCharacterSheet(characterId);
      if (!isMountedRef.current) return;
      if (!res?.taskId) {
        setGeneratingSheetIds((prev) => ({ ...prev, [characterId]: false }));
        setErrorMessage('Tâche de génération introuvable.');
        return;
      }
      const unsub = apiClient.subscribeTaskStatus(
        res.taskId,
        (ev) => {
          if (ev.status === 'completed' || ev.status === 'failed' || ev.status === 'cancelled') {
            sseUnsubsRef.current.get(characterId)?.();
            sseUnsubsRef.current.delete(characterId);
            if (!isMountedRef.current) return;
            setGeneratingSheetIds((prev) => ({ ...prev, [characterId]: false }));
            if (ev.status === 'completed') {
              setBrokenSheetIds((prev) => ({ ...prev, [characterId]: false }));
            } else if (ev.error) {
              setErrorMessage(ev.error);
            }
            loadCharacters(archetypeFilterRef.current);
            onCharactersChanged?.();
          }
        },
        () => {
          sseUnsubsRef.current.get(characterId)?.();
          sseUnsubsRef.current.delete(characterId);
          if (!isMountedRef.current) return;
          setGeneratingSheetIds((prev) => ({ ...prev, [characterId]: false }));
          setErrorMessage('Connexion temps réel interrompue pendant la génération de planche.');
        }
      );
      if (!isMountedRef.current) {
        unsub();
        return;
      }
      sseUnsubsRef.current.set(characterId, unsub);
    } catch (err) {
      console.error('Failed to generate character sheet:', err);
      if (isMountedRef.current) {
        setGeneratingSheetIds((prev) => ({ ...prev, [characterId]: false }));
        setErrorMessage('Échec du lancement de la génération de planche.');
      }
    }
  };

  const handleDelete = async (characterId: string) => {
    if (!window.confirm('Supprimer cette fiche personnage ?')) return;
    try {
      await apiClient.deleteCharacter(characterId);
      setCharacters((prev) => prev.filter((item) => item.id !== characterId));
      onCharactersChanged?.();
    } catch (err) {
      console.error('Failed to delete character:', err);
      setErrorMessage('Impossible de supprimer ce personnage.');
    }
  };

  const filteredTitle = useMemo(() => {
    if (!archetypeFilter) return `${characters.length} personnage(s)`;
    return `${characters.length} personnage(s) · ${archetypeFilter}`;
  }, [characters.length, archetypeFilter]);

  return (
    <section
      data-testid="flow-characters-view"
      className="w-full max-w-[1180px] mx-auto px-4 sm:px-8 py-6 pb-20 flex flex-col gap-8"
    >
      {/* En-tête Google Flow Personnages */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            data-testid="characters-view-back-btn"
            onClick={onBackToProject}
            className="h-9 px-3 rounded-full bg-surface-card hover:bg-surface-hover border border-border-subtle text-content-primary text-xs font-medium inline-flex items-center gap-2 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Nouveau personnage</span>
          </button>
          <span className="text-xs text-content-muted font-medium">{filteredTitle}</span>
        </div>

        <button
          type="button"
          data-testid="characters-view-ok-btn"
          onClick={onBackToProject}
          className="h-9 px-5 rounded-full bg-content-primary text-surface-base hover:opacity-90 text-xs font-semibold transition-opacity"
        >
          OK
        </button>
      </div>

      {/* Bloc Création guidée façon Google Flow */}
      <div className="flex flex-col items-center gap-6">
        <div className="text-center max-w-2xl space-y-2">
          <h2 className="text-2xl sm:text-[28px] leading-tight font-medium tracking-tight text-content-primary">
            Créez des personnages et utilisez-les dans différentes scènes
          </h2>
          <p className="text-sm text-content-secondary">
            Utilisez un archétype ci-dessous pour pré-remplir votre personnage ou décrivez-le
            directement.
          </p>
        </div>

        {/* Grille 3x2 des 6 archétypes Flow */}
        <div className="w-full max-w-4xl grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {CHARACTER_ARCHETYPES.map((arch) => {
            const Icon = arch.icon;
            const isSelected = selectedArchetype === arch.id;
            return (
              <button
                key={arch.id}
                type="button"
                aria-pressed={isSelected}
                data-testid={`flow-archetype-card-${arch.id}`}
                onClick={() => handleSelectArchetypeCard(arch.id)}
                className={`group p-3 rounded-2xl border text-left flex items-center gap-3.5 transition-all ${
                  isSelected
                    ? 'bg-surface-selected border-border-strong shadow-lg'
                    : 'bg-surface-card hover:bg-surface-raised border-border-subtle'
                }`}
              >
                <div
                  className={`w-16 h-16 rounded-xl bg-gradient-to-br ${arch.cardAccent} border border-border-default flex items-center justify-center shrink-0`}
                >
                  <Icon className="w-7 h-7 text-content-primary" />
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs font-semibold text-content-primary truncate">
                      {arch.flowTitle}
                    </span>
                    {isSelected && <Check className="w-3.5 h-3.5 text-accent-focus shrink-0" />}
                  </div>
                  <p className="text-[11px] leading-snug text-content-secondary line-clamp-3">
                    {arch.flowDescription}
                  </p>
                </div>
              </button>
            );
          })}
        </div>

        {/* Barre de création rapide du personnage façon Flow */}
        <form
          onSubmit={handleCreate}
          className="w-full max-w-2xl rounded-[24px] bg-surface-raised border border-border-default shadow-xl p-3.5 flex flex-col gap-2.5"
        >
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
              placeholder="Nom / @Trigger (ex: Astrid)"
              aria-label="Nom du personnage"
              className="w-48 h-8 px-3 rounded-full bg-surface-sunken border border-border-subtle focus:border-accent-focus text-xs text-content-primary placeholder:text-content-muted outline-none"
            />
            <span
              className={`px-2.5 py-1 rounded-full text-[11px] font-medium border ${
                CHARACTER_ARCHETYPES.find((a) => a.id === selectedArchetype)?.badgeColor ||
                'bg-surface-slot text-content-secondary border-border-subtle'
              }`}
            >
              {selectedArchetype}
            </span>
            {uploadedImage && (
              <span className="px-2.5 py-1 rounded-full text-[11px] bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                Image jointe
              </span>
            )}
          </div>

          <textarea
            rows={2}
            value={promptInput}
            onChange={(e) => setPromptInput(e.target.value)}
            placeholder="Décrivez votre personnage..."
            aria-label="Description physique du personnage"
            className="w-full bg-transparent text-sm text-content-primary placeholder:text-content-muted resize-none outline-none px-1"
            required
          />

          {showAdvancedFields && (
            <div className="pt-2 border-t border-border-subtle flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-1.5 flex-1 min-w-[180px]">
                  <input
                    type="text"
                    aria-label="Ancre visuelle"
                    value={anchorText}
                    onChange={(e) => setAnchorText(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleAddAnchor();
                      }
                    }}
                    placeholder="Ancre visuelle (ex: veste cuir rouge)..."
                    className="flex-1 h-8 px-3 rounded-full bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted outline-none"
                  />
                  <button
                    type="button"
                    onClick={handleAddAnchor}
                    className="h-8 px-3 rounded-full bg-surface-slot hover:bg-surface-hover text-xs font-medium text-content-primary border border-border-subtle"
                  >
                    + Ancre
                  </button>
                </div>

                <select
                  value={voiceStyle}
                  onChange={(e) => setVoiceStyle(e.target.value)}
                  aria-label="Style de voix du personnage"
                  className="h-8 px-3 rounded-full bg-surface-sunken border border-border-subtle text-xs text-content-primary outline-none"
                >
                  {VOICE_STYLE_OPTIONS.map((v) => (
                    <option key={v.value} value={v.value}>
                      {v.label}
                    </option>
                  ))}
                </select>

                <select
                  value={enginePreference}
                  onChange={(e) => setEnginePreference(e.target.value as EnginePreference)}
                  aria-label="Moteur préféré du personnage"
                  className="h-8 px-3 rounded-full bg-surface-sunken border border-border-subtle text-xs text-content-primary outline-none"
                >
                  <option value="local">Local GPU</option>
                  <option value="cloud">Colab Cloud</option>
                  <option value="hybrid">Hybride</option>
                </select>
              </div>

              {visualAnchors.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {visualAnchors.map((anc) => (
                    <button
                      key={anc}
                      type="button"
                      aria-label={`Retirer l'ancre ${anc}`}
                      onClick={() => setVisualAnchors((prev) => prev.filter((a) => a !== anc))}
                      className="px-2.5 py-0.5 rounded-full text-[11px] bg-accent-focus/15 text-accent-focus border border-accent-focus/30"
                      title="Cliquer pour retirer"
                    >
                      {anc} ×
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {errorMessage && (
            <p role="alert" className="text-xs text-status-error px-1">
              {errorMessage}
            </p>
          )}

          <div className="flex items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={handleUploadImage}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                aria-label="Importer une image de référence"
                title="Importer une image de référence"
                className="w-8 h-8 rounded-full bg-surface-slot hover:bg-surface-hover border border-border-subtle text-content-primary flex items-center justify-center transition-colors"
              >
                <Plus className="w-4 h-4" />
              </button>

              <button
                type="button"
                aria-expanded={showAdvancedFields}
                onClick={() => setShowAdvancedFields((prev) => !prev)}
                className="h-8 px-3 rounded-full bg-surface-slot hover:bg-surface-hover border border-border-subtle text-xs font-medium text-content-secondary hover:text-content-primary inline-flex items-center gap-1.5 transition-colors"
              >
                <Mic className="w-3.5 h-3.5" />
                <span>Ancres & Voix</span>
              </button>
            </div>

            <button
              type="submit"
              disabled={submitting || !promptInput.trim()}
              aria-label="Créer la fiche personnage"
              className="w-9 h-9 rounded-full bg-content-primary text-surface-base hover:opacity-90 disabled:opacity-40 flex items-center justify-center transition-opacity"
            >
              {submitting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <ArrowUp className="w-4 h-4" />
              )}
            </button>
          </div>
        </form>

        <div className="w-full max-w-2xl grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="h-10 px-4 rounded-xl bg-surface-card hover:bg-surface-hover border border-border-subtle text-xs font-medium text-content-primary inline-flex items-center justify-center gap-2 transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>Importer une image portrait</span>
          </button>
          <button
            type="button"
            onClick={() => {
              const desc = CHARACTER_ARCHETYPES.find((a) => a.id === selectedArchetype);
              if (desc) {
                setNameInput(desc.sampleName);
                setPromptInput(desc.samplePrompt);
              }
            }}
            className="h-10 px-4 rounded-xl bg-surface-card hover:bg-surface-hover border border-border-subtle text-xs font-medium text-content-primary inline-flex items-center justify-center gap-2 transition-colors"
          >
            <Wand2 className="w-3.5 h-3.5" />
            <span>Remplir avec un exemple</span>
          </button>
        </div>
      </div>

      {/* Liste des personnages enregistrés + Filtre par archétype */}
      <div className="pt-4 border-t border-border-subtle space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-content-primary flex items-center gap-2">
            <User className="w-4 h-4 text-accent-focus" />
            <span>Fiches enregistrées</span>
          </h3>
          <div className="flex items-center gap-1.5 overflow-x-auto">
            <button
              type="button"
              aria-pressed={archetypeFilter === null}
              onClick={() => setArchetypeFilter(null)}
              className={`px-3 py-1 rounded-full text-[11px] font-medium border transition-colors whitespace-nowrap ${
                archetypeFilter === null
                  ? 'bg-content-primary text-surface-base border-content-primary'
                  : 'bg-surface-card text-content-secondary border-border-subtle hover:text-content-primary'
              }`}
            >
              Tous
            </button>
            {CHARACTER_ARCHETYPES.map((arch) => (
              <button
                key={arch.id}
                type="button"
                aria-pressed={archetypeFilter === arch.id}
                onClick={() =>
                  setArchetypeFilter(archetypeFilter === arch.id ? null : arch.id)
                }
                className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors whitespace-nowrap ${
                  archetypeFilter === arch.id
                    ? 'bg-content-primary text-surface-base border-content-primary'
                    : 'bg-surface-card text-content-secondary border-border-subtle hover:text-content-primary'
                }`}
              >
                {arch.label}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-10 text-xs text-content-muted gap-2">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Chargement des personnages...</span>
          </div>
        ) : characters.length === 0 ? (
          <div className="p-8 rounded-2xl border border-dashed border-border-default bg-surface-card/40 text-center text-xs text-content-muted">
            Aucun personnage enregistré pour le moment. Choisissez un archétype ou décrivez-en un
            ci-dessus.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {characters.map((char) => {
              const sheetSrc = resolveCharacterSheetSrc(char.referenceImagePath);
              const isBroken = Boolean(brokenSheetIds[char.id]);
              return (
                <article
                  key={char.id}
                  data-testid={`flow-character-card-${char.id}`}
                  className="p-4 rounded-2xl bg-surface-card border border-border-subtle hover:border-border-default transition-all flex flex-col justify-between gap-3"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-sm font-semibold text-content-primary truncate">
                            {char.name}
                          </span>
                          <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-accent-focus/15 text-accent-focus">
                            {char.triggerToken}
                          </span>
                        </div>
                        {char.archetype && (
                          <span className="inline-block mt-1 text-[10px] text-content-muted">
                            {char.archetype}
                          </span>
                        )}
                      </div>

                      <button
                        type="button"
                        onClick={() => handleDelete(char.id)}
                        aria-label={`Supprimer ${char.name}`}
                        className="p-1.5 rounded-lg text-content-muted hover:text-status-error hover:bg-surface-hover transition-colors shrink-0"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    {sheetSrc && !isBroken ? (
                      <div className="relative aspect-video rounded-xl overflow-hidden bg-surface-sunken border border-border-subtle">
                        <img
                          src={sheetSrc}
                          alt={char.name}
                          className="w-full h-full object-cover"
                          onError={() =>
                            setBrokenSheetIds((prev) => ({ ...prev, [char.id]: true }))
                          }
                        />
                      </div>
                    ) : (
                      <div
                        data-testid={`character-sheet-fallback-${char.id}`}
                        className="aspect-video rounded-xl bg-surface-sunken border border-border-subtle flex flex-col items-center justify-center gap-1.5 text-content-muted"
                      >
                        <ImageOff className="w-4 h-4" />
                        <span className="text-[11px]">Aperçu planche indisponible</span>
                      </div>
                    )}

                    <p className="text-xs text-content-secondary line-clamp-2">
                      {char.physicalPrompt}
                    </p>
                  </div>

                  <div className="pt-2 border-t border-border-subtle flex items-center justify-between gap-2 flex-wrap">
                    <button
                      type="button"
                      disabled={Boolean(generatingSheetIds[char.id])}
                      onClick={() => handleGenerateSheet(char.id)}
                      className="h-7 px-3 rounded-full bg-surface-slot hover:bg-surface-hover border border-border-subtle text-[11px] font-medium text-content-primary inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 disabled:opacity-50"
                    >
                      {generatingSheetIds[char.id] ? (
                        <Loader2 className="w-3 h-3 animate-spin" />
                      ) : (
                        <RefreshCw className="w-3 h-3" />
                      )}
                      <span>{char.referenceImagePath ? 'Regénérer' : 'Planche Réf'}</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        onInsertCharacterToken(char.triggerToken);
                        onBackToProject();
                      }}
                      className="h-7 px-3.5 rounded-full bg-content-primary text-surface-base hover:opacity-90 text-[11px] font-semibold inline-flex items-center gap-1 whitespace-nowrap shrink-0"
                    >
                      <span>Insérer {char.triggerToken}</span>
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
};
