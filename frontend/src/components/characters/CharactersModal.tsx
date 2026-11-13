import React, { useState, useEffect, useRef, useCallback } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import {
  User, Plus, Trash2, X, Upload, Sparkles, Check, Mic, Cpu, Cloud, Shuffle, Tag, Loader2,
} from 'lucide-react';
import { apiClient } from '../../services/apiClient';
import type { Character, CharacterArchetype, EnginePreference } from '../../types/studio';
import {
  CHARACTER_ARCHETYPES,
  VOICE_STYLE_OPTIONS,
  isSafeMediaUrl,
  resolveCharacterSheetSrc,
} from './characterArchetypes';

export interface CharactersModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectCharacterToken?: (token: string) => void;
}

export const CharactersModal: React.FC<CharactersModalProps> = ({
  isOpen,
  onClose,
  onSelectCharacterToken,
}) => {
  const [characters, setCharacters] = useState<Character[]>([]);
  const [loading, setLoading] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [selectedArchetypeFilter, setSelectedArchetypeFilter] = useState<string | null>(null);

  // Form states
  const [newName, setNewName] = useState('');
  const [newPhysicalPrompt, setNewPhysicalPrompt] = useState('');
  const [selectedArchetype, setSelectedArchetype] = useState<CharacterArchetype>('The Familiar');
  const [visualAnchors, setVisualAnchors] = useState<string[]>([]);
  const [anchorInputText, setAnchorInputText] = useState('');
  const [enginePreference, setEnginePreference] = useState<EnginePreference>('local');
  const [newVoiceStyle, setNewVoiceStyle] = useState('feminine_soft');
  const [uploadedImage, setUploadedImage] = useState<{ path: string; url: string } | null>(null);
  const [copiedToken, setCopiedToken] = useState<string | null>(null);
  const [brokenSheetIds, setBrokenSheetIds] = useState<Record<string, boolean>>({});
  const unsubsRef = useRef<Set<() => void>>(new Set());
  const timersRef = useRef<Set<ReturnType<typeof setTimeout>>>(new Set());
  const loadSeqRef = useRef(0);
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    const unsubs = unsubsRef.current;
    const timers = timersRef.current;
    return () => {
      isMountedRef.current = false;
      unsubs.forEach((fn) => fn());
      unsubs.clear();
      timers.forEach((t) => clearTimeout(t));
      timers.clear();
    };
  }, []);

  const fetchCharacters = useCallback(async (archetypeFilter?: string | null) => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    try {
      const list = await apiClient.listCharacters(archetypeFilter || undefined);
      if (!isMountedRef.current || seq !== loadSeqRef.current) return;
      setCharacters(list);
      setBrokenSheetIds({});
    } catch (err) {
      if (isMountedRef.current && seq === loadSeqRef.current) {
        console.error('Failed to load characters:', err);
      }
    } finally {
      if (isMountedRef.current && seq === loadSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (isOpen) {
      void fetchCharacters(selectedArchetypeFilter);
      setIsCreating(false);
    }
  }, [isOpen, selectedArchetypeFilter, fetchCharacters]);

  const [generatingSheetId, setGeneratingSheetId] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const handleGenerateSheet = async (characterId: string) => {
    try {
      setGeneratingSheetId(characterId);
      setFormError(null);
      const res = await apiClient.generateCharacterSheet(characterId);
      if (!isMountedRef.current) return;
      if (res?.taskId) {
        let unsub: (() => void) | null = null;
        const cleanup = () => {
          if (unsub) {
            unsub();
            unsubsRef.current.delete(unsub);
            unsub = null;
          }
          if (isMountedRef.current) {
            setGeneratingSheetId((curr) => (curr === characterId ? null : curr));
          }
        };
        unsub = apiClient.subscribeTaskStatus(
          res.taskId,
          (evt) => {
            if (evt.status === 'completed' || evt.status === 'failed' || evt.status === 'cancelled') {
              cleanup();
              if (isMountedRef.current && evt.status === 'completed') {
                void fetchCharacters(selectedArchetypeFilter);
              }
            }
          },
          () => {
            cleanup();
          }
        );
        if (!isMountedRef.current) {
          cleanup();
          return;
        }
        unsubsRef.current.add(unsub);
      } else {
        setGeneratingSheetId(null);
      }
    } catch (err) {
      console.error('Erreur génération planche:', err);
      if (isMountedRef.current) {
        setGeneratingSheetId(null);
        setFormError('Échec du lancement de la génération de planche.');
      }
    }
  };

  const handleFilterClick = (archetypeId: string | null) => {
    setSelectedArchetypeFilter(archetypeId);
  };

  const handleAddAnchor = () => {
    const trimmed = anchorInputText.trim();
    if (trimmed && !visualAnchors.includes(trimmed)) {
      setVisualAnchors((prev) => [...prev, trimmed]);
      setAnchorInputText('');
    }
  };

  const handleRemoveAnchor = (tag: string) => {
    setVisualAnchors((prev) => prev.filter((a) => a !== tag));
  };

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFormError(null);
    try {
      const res = await apiClient.uploadFile(file);
      if (isMountedRef.current) {
        setUploadedImage({ path: res.filePath, url: res.url });
      }
    } catch (err) {
      console.error('Upload failed:', err);
      if (isMountedRef.current) {
        setFormError("Échec du téléversement de l'image de référence.");
      }
    } finally {
      e.target.value = '';
    }
  };

  const handleCreateCharacter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting || !newName.trim() || !newPhysicalPrompt.trim()) return;

    setIsSubmitting(true);
    setFormError(null);
    try {
      await apiClient.createCharacter({
        name: newName.trim(),
        physicalPrompt: newPhysicalPrompt.trim(),
        archetype: selectedArchetype,
        visualAnchors,
        enginePreference,
        referenceImagePath: uploadedImage?.path || null,
        voiceStyle: newVoiceStyle,
      });
      if (!isMountedRef.current) return;
      setNewName('');
      setNewPhysicalPrompt('');
      setVisualAnchors([]);
      setAnchorInputText('');
      setUploadedImage(null);
      setIsCreating(false);
      fetchCharacters(selectedArchetypeFilter);
    } catch (err) {
      console.error('Failed to create character:', err);
      if (isMountedRef.current) {
        setFormError('Échec de création de la fiche personnage.');
      }
    } finally {
      if (isMountedRef.current) {
        setIsSubmitting(false);
      }
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm('Supprimer cette fiche personnage ?')) return;
    try {
      await apiClient.deleteCharacter(id);
      setCharacters((prev) => prev.filter((c) => c.id !== id));
    } catch (err) {
      console.error('Failed to delete character:', err);
    }
  };

  const handleInsertToken = (token: string) => {
    onSelectCharacterToken?.(token);
    setCopiedToken(token);
    const timer = setTimeout(() => {
      timersRef.current.delete(timer);
      if (isMountedRef.current) {
        setCopiedToken(null);
        onClose();
      }
    }, 400);
    timersRef.current.add(timer);
  };

  return (
    <Dialog.Root open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 animate-fade-in" />
        <Dialog.Content className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-full max-w-2xl max-h-[90vh] z-50 bg-surface-raised text-content-primary rounded-3xl shadow-raised border border-border-strong p-6 flex flex-col overflow-hidden outline-none">
          {/* Header */}
          <div className="flex items-center justify-between pb-4 border-b border-border-subtle">
            <div className="flex items-center space-x-3">
              <div className="w-9 h-9 rounded-full bg-indigo-500/20 flex items-center justify-center text-indigo-400 border border-indigo-500/30">
                <User className="w-5 h-5" />
              </div>
              <div>
                <Dialog.Title className="text-sm font-bold text-content-primary flex items-center gap-2">
                  <span>Fiches Personnages Google Flow Pro</span>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/40">
                    6 Archétypes
                  </span>
                </Dialog.Title>
                <Dialog.Description className="text-xs text-content-secondary">
                  Archétypes dramatiques, ancres visuelles multi-angles et ancrage vocal persistant (@Nom)
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Fermer"
                className="w-8 h-8 rounded-full flex items-center justify-center text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </Dialog.Close>
          </div>
          {formError && (
            <div role="alert" className="mt-2 px-3 py-2 rounded-xl bg-rose-500/15 border border-rose-500/30 text-xs text-rose-400">
              {formError}
            </div>
          )}

          {/* Subheader & Archetype Filters */}
          {!isCreating && (
            <div className="py-3 border-b border-white/5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-neutral-300">
                  {characters.length} personnage(s) enregistré(s)
                </span>
                <button
                  type="button"
                  onClick={() => setIsCreating(true)}
                  className="px-3.5 py-1.5 rounded-full text-xs font-semibold bg-white text-black hover:bg-neutral-200 flex items-center space-x-1.5 transition-all shadow-sm"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Nouveau personnage</span>
                </button>
              </div>

              {/* Archetype Filter Pills */}
              <div className="flex items-center gap-1.5 overflow-x-auto pb-1 text-[11px] scrollbar-none">
                <button
                  type="button"
                  onClick={() => handleFilterClick(null)}
                  className={`px-2.5 py-1 rounded-full whitespace-nowrap transition-colors border ${
                    selectedArchetypeFilter === null
                      ? 'bg-white text-black border-white font-semibold'
                      : 'bg-white/5 text-neutral-400 border-white/10 hover:bg-white/10'
                  }`}
                >
                  Tous
                </button>
                {CHARACTER_ARCHETYPES.map((arch) => {
                  const ArchIcon = arch.icon;
                  return (
                    <button
                      key={arch.id}
                      type="button"
                      aria-label={`Filtre: ${arch.id}`}
                      onClick={() => handleFilterClick(arch.id)}
                      className={`px-2.5 py-1 rounded-full whitespace-nowrap transition-colors flex items-center gap-1 border ${
                        selectedArchetypeFilter === arch.id
                          ? 'bg-indigo-600 text-white border-indigo-400 font-semibold'
                          : 'bg-white/5 text-neutral-400 border-white/10 hover:bg-white/10'
                      }`}
                    >
                      <ArchIcon className="w-3 h-3" />
                      <span>{arch.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Main Body */}
          <div className="flex-1 overflow-y-auto py-4 space-y-4">
            {isCreating ? (
              <form onSubmit={handleCreateCharacter} className="bg-white/5 p-4 rounded-2xl border border-white/10 space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-white flex items-center gap-1.5">
                    <Sparkles className="w-4 h-4 text-indigo-400" />
                    Créer un personnage (Alignement Google Flow Pro)
                  </span>
                  <button
                    type="button"
                    onClick={() => setIsCreating(false)}
                    className="text-xs text-neutral-400 hover:text-white transition-colors"
                  >
                    Annuler
                  </button>
                </div>

                {/* 6 Archetype Selection Cards */}
                <div>
                  <label className="text-[11px] font-semibold text-neutral-300 block mb-2">
                    Sélectionner l'Archétype Dramatique (Google Flow Pro)
                  </label>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {CHARACTER_ARCHETYPES.map((arch) => {
                      const isSelected = selectedArchetype === arch.id;
                      const ArchIcon = arch.icon;
                      return (
                        <button
                          key={arch.id}
                          type="button"
                          onClick={() => setSelectedArchetype(arch.id)}
                          className={`p-2.5 rounded-xl border text-left transition-all ${
                            isSelected
                              ? 'border-indigo-400 bg-indigo-500/20 shadow-md ring-1 ring-indigo-400/50'
                              : 'border-white/10 bg-white/5 hover:bg-white/10 text-neutral-300'
                          }`}
                        >
                          <div className="flex items-center justify-between mb-1">
                            <ArchIcon className="w-4 h-4 text-indigo-300" />
                            {isSelected && <Check className="w-3.5 h-3.5 text-indigo-400" />}
                          </div>
                          <div className="text-xs font-bold text-white">{arch.label}</div>
                          <div className="text-[10px] text-neutral-400 leading-tight mt-0.5 line-clamp-1">
                            {arch.subtitle}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Character Name */}
                <div>
                  <label htmlFor="char-modal-name" className="text-[11px] font-semibold text-content-secondary block mb-1">
                    Nom du Personnage (ex: Tomate, Elena, Marcus)
                  </label>
                  <input
                    id="char-modal-name"
                    type="text"
                    required
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="Tomate"
                    className="w-full text-xs px-3 py-2 rounded-xl border border-border-subtle bg-surface-sunken text-content-primary placeholder:text-content-muted focus:outline-none focus:border-accent-focus"
                  />
                </div>

                {/* Physical Prompt */}
                <div>
                  <label htmlFor="char-modal-physical" className="text-[11px] font-semibold text-content-secondary block mb-1">
                    Description physique immuable (Injectée automatiquement dès que @Nom est écrit)
                  </label>
                  <textarea
                    id="char-modal-physical"
                    required
                    rows={3}
                    value={newPhysicalPrompt}
                    onChange={(e) => setNewPhysicalPrompt(e.target.value)}
                    placeholder="Anthropomorphic ripe red tomato character, glossy expressive eyes, fine organic skin pores..."
                    className="w-full text-xs px-3 py-2 rounded-xl border border-border-subtle bg-surface-sunken text-content-primary placeholder:text-content-muted focus:outline-none focus:border-accent-focus leading-relaxed"
                  />
                </div>

                {/* Visual Anchors Tag Manager */}
                <div>
                  <label htmlFor="char-modal-anchor" className="text-[11px] font-semibold text-content-secondary block mb-1 flex items-center gap-1.5">
                    <Tag className="w-3.5 h-3.5 text-indigo-400" />
                    <span>Ancres Visuelles Multi-Angles (Visual Anchors)</span>
                  </label>
                  <div className="flex gap-2 mb-2">
                    <input
                      id="char-modal-anchor"
                      type="text"
                      value={anchorInputText}
                      onChange={(e) => setAnchorInputText(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          handleAddAnchor();
                        }
                      }}
                      placeholder="Ajouter une ancre visuelle (ex: lunettes rondes, cicatrice front)..."
                      className="flex-1 text-xs px-3 py-2 rounded-xl border border-border-subtle bg-surface-sunken text-content-primary placeholder:text-content-muted focus:outline-none focus:border-accent-focus"
                    />
                    <button
                      type="button"
                      aria-label="Ajouter ancre"
                      onClick={handleAddAnchor}
                      className="px-3 py-2 rounded-xl bg-surface-slot hover:bg-surface-hover text-content-primary border border-border-subtle text-xs font-semibold transition-colors flex items-center gap-1"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Ajouter</span>
                    </button>
                  </div>

                  {visualAnchors.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {visualAnchors.map((tag) => (
                        <span
                          key={tag}
                          className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30"
                        >
                          <span>{tag}</span>
                          <button
                            type="button"
                            aria-label={`Retirer ${tag}`}
                            onClick={() => handleRemoveAnchor(tag)}
                            className="hover:text-content-primary transition-colors"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Engine Preference & Voice */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  {/* Engine Preference */}
                  <div>
                    <label className="text-[11px] font-semibold text-neutral-300 block mb-1">
                      Préférence Moteur d'Inférence
                    </label>
                    <div className="grid grid-cols-3 gap-1 p-1 bg-black/40 border border-white/10 rounded-xl text-[10px]">
                      <button
                        type="button"
                        onClick={() => setEnginePreference('local')}
                        className={`py-1.5 rounded-lg font-medium transition-all flex flex-col items-center gap-0.5 ${
                          enginePreference === 'local'
                            ? 'bg-emerald-600 text-white shadow-xs'
                            : 'text-neutral-400 hover:text-white'
                        }`}
                      >
                        <Cpu className="w-3.5 h-3.5" />
                        <span>Local RTX</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setEnginePreference('cloud')}
                        className={`py-1.5 rounded-lg font-medium transition-all flex flex-col items-center gap-0.5 ${
                          enginePreference === 'cloud'
                            ? 'bg-indigo-600 text-white shadow-xs'
                            : 'text-neutral-400 hover:text-white'
                        }`}
                      >
                        <Cloud className="w-3.5 h-3.5" />
                        <span>Cloud API</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setEnginePreference('hybrid')}
                        className={`py-1.5 rounded-lg font-medium transition-all flex flex-col items-center gap-0.5 ${
                          enginePreference === 'hybrid'
                            ? 'bg-purple-600 text-white shadow-xs'
                            : 'text-neutral-400 hover:text-white'
                        }`}
                      >
                        <Shuffle className="w-3.5 h-3.5" />
                        <span>Hybride</span>
                      </button>
                    </div>
                  </div>

                  {/* Voice Profile */}
                  <div>
                    <label className="text-[11px] font-semibold text-neutral-300 block mb-1 flex items-center gap-1">
                      <Mic className="w-3.5 h-3.5 text-indigo-400" />
                      Profil vocal (Audio Weaver)
                    </label>
                    <select
                      value={newVoiceStyle}
                      onChange={(e) => setNewVoiceStyle(e.target.value)}
                      aria-label="Profil vocal"
                      className="w-full text-xs px-3 py-2.5 rounded-xl border border-white/10 bg-black/40 text-white focus:outline-none focus:border-indigo-500"
                    >
                      {VOICE_STYLE_OPTIONS.map((v) => (
                        <option key={v.value} value={v.value}>
                          {v.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Reference Photo Upload */}
                <div>
                  <label className="text-[11px] font-semibold text-neutral-300 block mb-1 flex items-center gap-1">
                    <Upload className="w-3.5 h-3.5 text-indigo-400" />
                    Image de référence (visage/corps)
                  </label>
                  <label className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border border-dashed border-white/20 cursor-pointer hover:bg-white/5 text-xs text-neutral-300 transition-colors">
                    {uploadedImage ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-emerald-400" />
                        <span>Réf chargée</span>
                      </>
                    ) : (
                      <span>Choisir une photo...</span>
                    )}
                    <input type="file" accept="image/*" onChange={handleImageUpload} className="hidden" />
                  </label>
                </div>

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold shadow-md transition-colors mt-2"
                >
                  {isSubmitting ? 'Enregistrement...' : 'Enregistrer la fiche personnage'}
                </button>
              </form>
            ) : loading ? (
              <div className="py-8 text-center text-xs text-neutral-400">Chargement des personnages...</div>
            ) : characters.length === 0 ? (
              <div className="py-8 text-center space-y-2">
                <p className="text-xs text-neutral-400">
                  Aucun personnage enregistré pour ce filtre. Cliquez sur "Nouveau personnage" pour créer votre premier personnage persistant.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {characters.map((c) => {
                  const archetypeObj = CHARACTER_ARCHETYPES.find((a) => a.id === c.archetype);
                  return (
                    <div
                      key={c.id}
                      className="p-3.5 rounded-2xl border border-white/10 bg-white/5 flex flex-col justify-between hover:border-indigo-500/40 transition-colors shadow-xs"
                    >
                      <div>
                        {/* Card Header */}
                        <div className="flex items-center justify-between mb-1.5">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="font-mono font-bold text-xs text-indigo-400">{c.triggerToken}</span>
                            <span className="text-neutral-400 text-xs">({c.name})</span>
                            {c.archetype && (
                              <span
                                className={`text-[10px] px-2 py-0.5 rounded-full border flex items-center gap-1 ${
                                  archetypeObj?.badgeColor || 'bg-white/5 text-neutral-300 border-white/10'
                                }`}
                              >
                                {archetypeObj && <archetypeObj.icon className="w-3 h-3" />}
                                <span>{c.archetype}</span>
                              </span>
                            )}
                          </div>
                          <button
                            type="button"
                            aria-label={`Supprimer ${c.name}`}
                            onClick={() => handleDelete(c.id)}
                            className="text-neutral-400 hover:text-rose-400 p-1 rounded-full transition-colors"
                            title="Supprimer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        {/* Reference Image Preview */}
                        {c.referenceImagePath && (() => {
                          const sheetSrc = resolveCharacterSheetSrc(c.referenceImagePath);
                          const isSheetHidden = !sheetSrc || brokenSheetIds[c.id];
                          return (
                            <div className="relative mb-2.5 rounded-xl overflow-hidden border border-white/10 group bg-black/40">
                              {isSheetHidden ? (
                                <div
                                  data-testid={`character-sheet-fallback-${c.id}`}
                                  className="w-full h-28 flex flex-col items-center justify-center gap-1 bg-surface-sunken text-content-muted text-[11px]"
                                >
                                  <User className="w-5 h-5" />
                                  <span>Aperçu indisponible</span>
                                </div>
                              ) : (
                                <img
                                  src={sheetSrc}
                                  alt={c.name}
                                  className="w-full h-28 object-cover object-top transition-transform group-hover:scale-105"
                                  onError={(e) => {
                                    const target = e.currentTarget;
                                    const fname = c.referenceImagePath?.split(/[/\\]/).pop() || '';
                                    const fallbackSrc = fname ? `/api/uploads/${encodeURIComponent(fname)}` : '';
                                    if (
                                      target.dataset.retried !== '1' &&
                                      !target.src.includes('/api/uploads/') &&
                                      fallbackSrc &&
                                      isSafeMediaUrl(fallbackSrc)
                                    ) {
                                      target.dataset.retried = '1';
                                      target.src = fallbackSrc;
                                    } else {
                                      setBrokenSheetIds((prev) => ({ ...prev, [c.id]: true }));
                                    }
                                  }}
                                />
                              )}
                              <div className="absolute top-1.5 right-1.5 px-2 py-0.5 rounded-full bg-black/70 backdrop-blur-xs text-[9px] text-emerald-300 border border-emerald-500/30 flex items-center gap-1">
                                <Check className="w-2.5 h-2.5 text-emerald-400" />
                                <span>Planche Active</span>
                              </div>
                            </div>
                          );
                        })()}

                        {/* Physical Prompt */}
                        <p className="text-[11px] text-neutral-300 line-clamp-2 leading-relaxed">
                          {c.physicalPrompt}
                        </p>

                        {/* Visual Anchors badges */}
                        {c.visualAnchors && c.visualAnchors.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1">
                            {c.visualAnchors.map((tag) => (
                              <span
                                key={tag}
                                className="text-[10px] px-2 py-0.5 rounded-md bg-white/5 text-neutral-400 border border-white/5"
                              >
                                #{tag}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>

                      {/* Card Footer */}
                      <div className="mt-3 pt-2.5 border-t border-white/5 flex items-center justify-between gap-2 flex-wrap">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="text-[10px] text-neutral-400 uppercase font-mono truncate">
                            {c.voiceStyle || 'voix douce'}
                          </span>
                          {c.enginePreference && (
                            <span className="text-[9px] px-1.5 py-0.5 rounded bg-white/5 text-neutral-400 border border-white/5 uppercase font-mono shrink-0">
                              {c.enginePreference}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            disabled={generatingSheetId === c.id}
                            onClick={() => handleGenerateSheet(c.id)}
                            className="px-2.5 py-1 rounded-full bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-300 border border-indigo-500/30 text-[11px] font-semibold flex items-center gap-1 transition-colors whitespace-nowrap shrink-0"
                            title="Générer une planche de référence multi-angles avec NoctQ V4 pour figer l'apparence"
                          >
                            {generatingSheetId === c.id ? (
                              <>
                                <Loader2 className="w-3 h-3 animate-spin text-indigo-400 shrink-0" />
                                <span>Génération...</span>
                              </>
                            ) : (
                              <>
                                <Sparkles className="w-3 h-3 text-indigo-400 shrink-0" />
                                <span>{c.referenceImagePath ? 'Regénérer' : 'Planche Réf'}</span>
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleInsertToken(c.triggerToken)}
                            className="px-2.5 py-1 rounded-full bg-white/10 text-white hover:bg-white/20 border border-white/10 text-[11px] font-semibold flex items-center gap-1 transition-colors whitespace-nowrap shrink-0"
                          >
                            {copiedToken === c.triggerToken ? (
                              <>
                                <Check className="w-3 h-3 text-emerald-400" />
                                <span>Inséré !</span>
                              </>
                            ) : (
                              <>
                                <Plus className="w-3 h-3" />
                                <span>Insérer</span>
                              </>
                            )}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
};
