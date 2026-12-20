import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Film,
  Image as ImageIcon,
  ImageOff,
  Layers,
  LayoutGrid,
  Palette,
  Search,
  Sparkles,
  Upload,
  User,
  Users,
} from 'lucide-react';
import type { BrandKit, Character, Generation } from '../../types/studio';
import { getMediaFileUrl, getMediaThumbnailUrl } from '../../services/apiClient';
import { isVideoGeneration } from '../../services/mediaUtils';
import { resolveCharacterSheetSrc } from '../characters/characterArchetypes';
import type { DockMode } from './dockMediaHelpers';

type AddMenuCategory = 'all' | 'characters' | 'brand_kits' | 'images' | 'videos';
type AddMenuSort = 'recent' | 'name';

const HEX_COLOR_PATTERN = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;

const ADD_MENU_CATEGORIES: Array<{ id: AddMenuCategory; label: string; icon: React.ElementType }> = [
  { id: 'all', label: 'Tous', icon: LayoutGrid },
  { id: 'characters', label: 'Personnages', icon: Users },
  { id: 'brand_kits', label: 'Brand Kits', icon: Palette },
  { id: 'images', label: 'Images', icon: ImageIcon },
  { id: 'videos', label: 'Vidéos', icon: Film },
];

type AddMenuItem =
  | {
      key: string;
      kind: 'character';
      title: string;
      subtitle: string;
      thumbSrc: string | null;
      sortTime: number;
      character: Character;
    }
  | {
      key: string;
      kind: 'brand_kit';
      title: string;
      subtitle: string;
      thumbSrc: string | null;
      sortTime: number;
      brandKit: BrandKit;
    }
  | {
      key: string;
      kind: 'media';
      mediaKind: 'image' | 'video';
      title: string;
      subtitle: string;
      thumbSrc: string | null;
      mediaUrl: string;
      sortTime: number;
      generation: Generation;
    };

export interface FlowAddMenuProps {
  activeMode?: DockMode;
  activeProjectName?: string | null;
  characters: Character[];
  brandKits: BrandKit[];
  generations: Generation[];
  showRefsTray: boolean;
  onToggleRefsTray: () => void;
  onInsertCharacterToken: (token: string) => void;
  onSelectBrandKit: (kit: BrandKit) => void;
  onAttachMediaAsFrame: (mediaUrl: string, target: 'start' | 'end', mediaKind?: 'image' | 'video') => void;
  onUploadLocalFile?: (file: File) => void;
  onOpenCharactersView?: () => void;
  onClose: () => void;
}

export const FlowAddMenu: React.FC<FlowAddMenuProps> = ({
  activeMode = 'video',
  activeProjectName,
  characters,
  brandKits,
  generations,
  showRefsTray,
  onToggleRefsTray,
  onInsertCharacterToken,
  onSelectBrandKit,
  onAttachMediaAsFrame,
  onUploadLocalFile,
  onOpenCharactersView,
  onClose,
}) => {
  const [category, setCategory] = useState<AddMenuCategory>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<AddMenuSort>('recent');
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [brokenThumbs, setBrokenThumbs] = useState<Record<string, boolean>>({});
  const fileInputRef = useRef<HTMLInputElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    searchInputRef.current?.focus();
  }, []);

  useEffect(() => {
    if (activeMode === 'image' && category === 'videos') {
      setCategory('all');
    }
  }, [activeMode, category]);

  const items = useMemo<AddMenuItem[]>(() => {
    const list: AddMenuItem[] = [];

    for (const char of characters) {
      list.push({
        key: `char-${char.id}`,
        kind: 'character',
        title: char.name,
        subtitle: `Personnage · ${char.triggerToken}`,
        thumbSrc: resolveCharacterSheetSrc(char.referenceImagePath),
        sortTime: Date.parse(char.createdAt || '') || 0,
        character: char,
      });
    }

    for (const kit of brandKits) {
      const firstLogo = kit.logos?.[0]?.filePath || kit.referenceImages?.[0]?.filePath || null;
      list.push({
        key: `bk-${kit.id}`,
        kind: 'brand_kit',
        title: kit.name,
        subtitle: `Brand Kit · ${kit.colors?.length || 0} couleur(s)`,
        thumbSrc: resolveCharacterSheetSrc(firstLogo),
        sortTime: Date.parse(kit.lastUsedAt || kit.updatedAt || kit.createdAt || '') || 0,
        brandKit: kit,
      });
    }

    for (const gen of generations) {
      if (gen.status !== 'completed') continue;
      const mediaUrl = getMediaFileUrl(gen);
      if (!mediaUrl) continue;
      const isVideo = isVideoGeneration(gen);
      list.push({
        key: `gen-${gen.id}`,
        kind: 'media',
        mediaKind: isVideo ? 'video' : 'image',
        title: gen.prompt?.trim() || gen.modelName || 'Création récente',
        subtitle: isVideo ? `Vidéo · ${gen.modelName || 'Vidéo'}` : `Image · ${gen.modelName || 'Image'}`,
        thumbSrc: getMediaThumbnailUrl(gen) || (!isVideo ? mediaUrl : null),
        mediaUrl,
        sortTime: Date.parse(gen.createdAt || '') || 0,
        generation: gen,
      });
    }

    const q = searchQuery.trim().toLowerCase();
    const filtered = list.filter((item) => {
      if (category === 'characters' && item.kind !== 'character') return false;
      if (category === 'brand_kits' && item.kind !== 'brand_kit') return false;
      if (category === 'images' && !(item.kind === 'media' && item.mediaKind === 'image')) return false;
      if (category === 'videos' && !(item.kind === 'media' && item.mediaKind === 'video')) return false;
      if (!q) return true;
      return (
        item.title.toLowerCase().includes(q) ||
        item.subtitle.toLowerCase().includes(q)
      );
    });

    return filtered.sort((a, b) =>
      sortBy === 'name' ? a.title.localeCompare(b.title) : b.sortTime - a.sortTime,
    );
  }, [characters, brandKits, generations, category, searchQuery, sortBy]);

  const activeItem = useMemo(() => {
    if (items.length === 0) return null;
    return items.find((item) => item.key === selectedKey) ?? items[0];
  }, [items, selectedKey]);

  const visibleCategories = useMemo(
    () =>
      activeMode === 'image'
        ? ADD_MENU_CATEGORIES.filter((cat) => cat.id !== 'videos')
        : ADD_MENU_CATEGORIES,
    [activeMode]
  );

  const handlePrimaryAction = (item: AddMenuItem) => {
    if (item.kind === 'character') {
      onInsertCharacterToken(item.character.triggerToken);
      onClose();
      return;
    }
    if (item.kind === 'brand_kit') {
      onSelectBrandKit(item.brandKit);
      onClose();
      return;
    }
    onAttachMediaAsFrame(item.mediaUrl, 'start', item.mediaKind);
    onClose();
  };

  const renderThumbFallback = (item: AddMenuItem) => {
    if (item.kind === 'character') return <User className="w-4 h-4 text-content-secondary" />;
    if (item.kind === 'brand_kit') {
      const hex = item.brandKit.colors?.[0]?.hex;
      return hex && HEX_COLOR_PATTERN.test(hex) ? (
        <span
          className="w-5 h-5 rounded-md border border-border-subtle"
          style={{ backgroundColor: hex }}
        />
      ) : (
        <Palette className="w-4 h-4 text-content-secondary" />
      );
    }
    return item.mediaKind === 'video' ? (
      <Film className="w-4 h-4 text-content-secondary" />
    ) : (
      <ImageIcon className="w-4 h-4 text-content-secondary" />
    );
  };

  return (
    <div
      data-testid="dock-add-popover"
      role="dialog"
      aria-label="Ajouter des ingrédients ou médias au prompt"
      className="w-[680px] max-w-[94vw] rounded-2xl border border-border-strong bg-surface-raised shadow-raised overflow-hidden text-left"
    >
      {/* Barre supérieure : Portée + Recherche + Tri */}
      <div className="flex flex-wrap items-center gap-2 p-2.5 border-b border-border-subtle bg-surface-card">
        <span className="h-8 px-3 rounded-xl bg-surface-slot border border-border-subtle text-xs font-medium text-content-primary inline-flex items-center max-w-[160px] truncate">
          {activeProjectName || 'Projet actuel'}
        </span>

        <div className="relative flex-1 min-w-[180px]">
          <Search className="w-3.5 h-3.5 text-content-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            ref={searchInputRef}
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Rechercher des éléments..."
            aria-label="Rechercher des éléments dans le menu +"
            className="w-full h-8 pl-8 pr-3 rounded-xl bg-surface-sunken border border-border-strong focus:border-accent-focus focus-visible:ring-2 focus-visible:ring-accent-focus text-xs text-content-primary placeholder:text-content-muted outline-none"
          />
        </div>

        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as AddMenuSort)}
          aria-label="Trier les éléments"
          className="h-8 px-2.5 rounded-xl bg-surface-slot border border-border-subtle text-xs text-content-secondary focus-visible:ring-2 focus-visible:ring-accent-focus outline-none cursor-pointer"
        >
          <option value="recent">Récents</option>
          <option value="name">Nom (A-Z)</option>
        </select>
      </div>

      {/* Catégories compactes sur petit écran (< md) */}
      <div className="flex md:hidden items-center gap-1 overflow-x-auto px-2.5 py-1.5 border-b border-border-subtle bg-surface-card/60 scrollbar-none">
        {visibleCategories.map((cat) => {
          const active = category === cat.id;
          return (
            <button
              key={`mobile-${cat.id}`}
              type="button"
              onClick={() => setCategory(cat.id)}
              aria-pressed={active}
              className={`px-2.5 py-1 rounded-full text-[11px] font-medium whitespace-nowrap transition-colors ${
                active
                  ? 'bg-surface-selected text-content-primary'
                  : 'text-content-secondary hover:bg-surface-hover'
              }`}
            >
              {cat.label}
            </button>
          );
        })}
      </div>

      {/* Corps à 3 colonnes façon Google Flow */}
      <div className="grid grid-cols-1 md:grid-cols-[152px_1fr_248px] grid-rows-[minmax(0,1fr)] h-[300px]">
        {/* Colonne 1 : Catégories & Actions rapides */}
        <div className="hidden md:flex flex-col justify-between p-2 border-r border-border-subtle bg-surface-card/60">
          <div className="flex flex-col gap-0.5">
            {visibleCategories.map((cat) => {
              const Icon = cat.icon;
              const active = category === cat.id;
              return (
                <button
                  key={cat.id}
                  type="button"
                  data-testid={`add-menu-cat-${cat.id}`}
                  aria-pressed={active}
                  onClick={() => setCategory(cat.id)}
                  className={`flex items-center gap-2.5 h-8 px-2.5 rounded-lg text-xs font-medium transition-colors ${
                    active
                      ? 'bg-surface-selected text-content-primary'
                      : 'text-content-secondary hover:text-content-primary hover:bg-surface-hover'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">{cat.label}</span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-col gap-1 pt-2 border-t border-border-subtle">
            <button
              type="button"
              data-testid="toggle-refs-strip-btn"
              onClick={() => {
                onToggleRefsTray();
                onClose();
              }}
              className="flex items-center gap-2 h-8 px-2.5 rounded-lg text-[11px] font-medium text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors"
            >
              <Layers className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">
                {showRefsTray ? 'Masquer Start/End' : 'Cadres Start / End'}
              </span>
            </button>

            {onUploadLocalFile && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept={activeMode === 'image' ? 'image/*' : 'image/*,video/*'}
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) {
                      onUploadLocalFile(file);
                      onClose();
                    }
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  data-testid="add-menu-import-btn"
                  onClick={() => fileInputRef.current?.click()}
                  className="flex items-center gap-2 h-8 px-2.5 rounded-lg text-[11px] font-medium text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors"
                >
                  <Upload className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">Importer un fichier</span>
                </button>
              </>
            )}
          </div>
        </div>

        {/* Colonne 2 : Liste filtrée des éléments */}
        <div className="flex flex-col min-h-0 overflow-y-auto p-1.5 border-r border-border-subtle space-y-1">
          {/* Sur petit écran (<md), garder toggle-refs & import accessibles */}
          <div className="flex md:hidden items-center justify-between gap-2 pb-1.5 mb-1 border-b border-border-subtle">
            <button
              type="button"
              onClick={() => {
                onToggleRefsTray();
                onClose();
              }}
              className="flex-1 h-7 px-2 rounded-lg bg-surface-slot text-[11px] text-content-primary font-medium flex items-center justify-center gap-1.5"
            >
              <Layers className="w-3 h-3" />
              <span>{showRefsTray ? 'Masquer Start/End' : 'Cadres Start / End'}</span>
            </button>
            {onUploadLocalFile && (
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="h-7 px-2.5 rounded-lg bg-surface-slot text-[11px] text-content-primary font-medium flex items-center gap-1"
              >
                <Upload className="w-3 h-3" />
                <span>Importer</span>
              </button>
            )}
          </div>

          {items.length === 0 ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center px-4 py-8 text-xs text-content-muted space-y-2">
              <Sparkles className="w-5 h-5 text-content-muted" />
              <p>Aucun élément correspondant dans cette catégorie.</p>
              {onOpenCharactersView && (
                <button
                  type="button"
                  onClick={() => {
                    onOpenCharactersView();
                    onClose();
                  }}
                  className="px-3 py-1 rounded-full bg-surface-slot hover:bg-surface-hover text-content-primary text-[11px] font-medium border border-border-subtle"
                >
                  Gérer les personnages
                </button>
              )}
            </div>
          ) : (
            items.map((item) => {
              const selected = activeItem?.key === item.key;
              const isBroken = Boolean(brokenThumbs[item.key]);
              return (
                <div
                  key={item.key}
                  className={`w-full flex items-center gap-2 p-1.5 rounded-xl transition-colors ${
                    selected
                      ? 'bg-surface-selected text-content-primary'
                      : 'hover:bg-surface-hover text-content-secondary'
                  }`}
                >
                  <button
                    type="button"
                    data-testid={`add-menu-item-${item.key}`}
                    aria-current={selected ? 'true' : undefined}
                    onClick={() => setSelectedKey(item.key)}
                    onDoubleClick={() => handlePrimaryAction(item)}
                    className="flex-1 min-w-0 flex items-center gap-2.5 text-left"
                  >
                    <div className="w-9 h-9 rounded-lg bg-surface-slot border border-border-subtle overflow-hidden shrink-0 flex items-center justify-center">
                      {item.thumbSrc && !isBroken ? (
                        <img
                          src={item.thumbSrc}
                          alt={item.title}
                          className="w-full h-full object-cover"
                          onError={() => setBrokenThumbs((prev) => ({ ...prev, [item.key]: true }))}
                        />
                      ) : (
                        renderThumbFallback(item)
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-medium text-content-primary truncate">{item.title}</p>
                      <p className="text-[11px] text-content-muted truncate">{item.subtitle}</p>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => handlePrimaryAction(item)}
                    aria-label={`Ajouter ${item.title} au prompt`}
                    className="md:hidden shrink-0 h-7 px-2.5 rounded-full bg-content-primary text-surface-base text-[11px] font-semibold"
                  >
                    Ajouter
                  </button>
                </div>
              );
            })
          )}
        </div>

        {/* Colonne 3 : Aperçu + Bouton CTA principal */}
        <div className="hidden md:flex flex-col justify-between p-3 bg-surface-base/40">
          {activeItem ? (
            <>
              <div className="flex-1 min-h-0 flex flex-col gap-2">
                <div className="relative w-full h-[176px] rounded-xl bg-surface-card border border-border-subtle overflow-hidden flex items-center justify-center">
                  {activeItem.thumbSrc && !brokenThumbs[activeItem.key] ? (
                    <img
                      src={activeItem.thumbSrc}
                      alt={activeItem.title}
                      className="w-full h-full object-cover"
                      onError={() =>
                        setBrokenThumbs((prev) => ({ ...prev, [activeItem.key]: true }))
                      }
                    />
                  ) : activeItem.kind === 'brand_kit' ? (
                    <div className="flex flex-col items-center gap-2 p-3 text-center">
                      <div className="flex items-center gap-1.5">
                        {(activeItem.brandKit.colors || []).slice(0, 4).map((c, idx) => (
                          <span
                            key={`${c.hex}-${idx}`}
                            className="w-6 h-6 rounded-full border border-border-subtle shadow-sm"
                            style={HEX_COLOR_PATTERN.test(c.hex) ? { backgroundColor: c.hex } : undefined}
                            title={c.hex}
                          />
                        ))}
                      </div>
                      <span className="text-xs font-semibold text-content-primary">
                        {activeItem.title}
                      </span>
                      {activeItem.brandKit.overview && (
                        <span className="text-[11px] text-content-muted line-clamp-2">
                          {activeItem.brandKit.overview}
                        </span>
                      )}
                    </div>
                  ) : (
                    <div className="flex flex-col items-center gap-1.5 text-content-muted px-3 text-center">
                      <ImageOff className="w-5 h-5" />
                      <span className="text-[11px] font-medium text-content-secondary line-clamp-2">
                        {activeItem.title}
                      </span>
                    </div>
                  )}
                </div>

                <div className="min-w-0">
                  <p className="text-xs font-semibold text-content-primary truncate">
                    {activeItem.title}
                  </p>
                  <p className="text-[11px] text-content-muted truncate">{activeItem.subtitle}</p>
                </div>
              </div>

              <div className="pt-2 flex flex-col gap-1.5">
                <button
                  type="button"
                  data-testid="add-menu-primary-cta"
                  onClick={() => handlePrimaryAction(activeItem)}
                  className="w-full h-9 rounded-full bg-content-primary text-surface-base hover:opacity-90 text-xs font-semibold transition-opacity flex items-center justify-center"
                >
                  {activeItem.kind === 'character'
                    ? `Ajouter ${activeItem.character.triggerToken} au prompt`
                    : activeItem.kind === 'brand_kit'
                    ? 'Appliquer au prompt'
                    : 'Ajouter au prompt (Start)'}
                </button>
                {activeItem.kind === 'media' && activeMode !== 'image' && activeMode !== 'upscale' && (
                  <button
                    type="button"
                    data-testid="add-menu-end-frame-cta"
                    onClick={() => {
                      onAttachMediaAsFrame(activeItem.mediaUrl, 'end', activeItem.mediaKind);
                      onClose();
                    }}
                    className="w-full h-7 rounded-full bg-surface-slot hover:bg-surface-hover text-content-secondary hover:text-content-primary border border-border-subtle text-[11px] font-medium transition-colors"
                  >
                    Définir comme End frame
                  </button>
                )}
              </div>
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-center text-xs text-content-muted px-3">
              Sélectionnez un élément à gauche pour prévisualiser et l’ajouter au prompt.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
