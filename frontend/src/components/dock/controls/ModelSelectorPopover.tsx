import React, { useState, useMemo } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Film, Search, Sparkles } from 'lucide-react';
import type { ModelDefinition } from '../../../types/studio';

interface ModelSelectorPopoverProps {
  activeModel?: ModelDefinition | null;
  models: ModelDefinition[];
  mode?: string;
  onSelect: (model: ModelDefinition) => void;
}

const CATEGORY_TABS = [
  { id: 'all', label: 'Tous' },
  { id: 'image', label: 'Image' },
  { id: 'video', label: 'Vidéo' },
  { id: 'lip_sync', label: 'Lip sync' },
  { id: 'upscale', label: 'Upscale' },
  { id: 'audio', label: 'Audio' },
  { id: 'text', label: 'LLM' },
];

export const ModelSelectorPopover: React.FC<ModelSelectorPopoverProps> = ({
  activeModel,
  models,
  mode,
  onSelect,
}) => {
  const defaultTab = mode === 'llm' ? 'text' : (mode || 'all');
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [selectedTab, setSelectedTab] = useState(defaultTab);

  React.useEffect(() => {
    if (open && mode) {
      setSelectedTab(mode === 'llm' ? 'text' : mode);
    }
  }, [open, mode]);

  const filteredModels = useMemo(() => {
    return models.filter((m) => {
      // Si en mode LLM, forcer text
      if (mode === 'llm' || mode === 'text') {
        if (m.type !== 'text' && m.type !== 'llm') return false;
      }
      if (search.trim()) {
        const q = search.toLowerCase().trim();
        const matchName = m.name.toLowerCase().includes(q);
        const matchDesc = m.description?.toLowerCase().includes(q);
        return Boolean(matchName || matchDesc);
      }
      if (selectedTab !== 'all') {
        const isLipSync = (selectedTab === 'lip_sync' || selectedTab === 'lipsync') && (m.type === 'lipsync' || m.type === 'lip_sync');
        const isText = (selectedTab === 'text' || selectedTab === 'llm') && (m.type === 'text' || m.type === 'llm');
        if (!isLipSync && !isText && m.type !== selectedTab) return false;
      }
      return true;
    });
  }, [models, mode, selectedTab, search]);

  const renderBadge = (badge?: string) => {
    if (!badge) return null;
    let colorClass = 'bg-surface-slot text-content-secondary border border-border-subtle';
    if (badge === 'New') colorClass = 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30';
    if (badge === 'Beta') colorClass = 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30';
    if (badge === 'Local') colorClass = 'bg-purple-500/15 text-purple-700 dark:text-purple-300 border border-purple-500/30';
    if (badge.includes('Slow')) colorClass = 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30';

    return (
      <span className={`text-[10px] px-1.5 py-0.5 rounded-md font-semibold ${colorClass}`}>
        {badge}
      </span>
    );
  };

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={`Modèle ${activeModel?.name || 'Sélectionner'}`}
          className="h-8 px-2.5 rounded-pill text-xs font-semibold border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-primary flex items-center gap-1.5 transition-colors select-none max-w-[200px]"
        >
          <Film className="w-3.5 h-3.5 text-content-muted shrink-0" />
          <span className="truncate">{activeModel?.name || 'Choisir un modèle'}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="start"
          sideOffset={8}
          className="z-50 w-80 p-3 rounded-2xl bg-surface-raised border border-border-strong shadow-raised text-content-primary text-xs flex flex-col gap-2.5 focus:outline-none"
        >
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-content-muted absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              aria-label="Rechercher un modèle"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Rechercher un modèle..."
              className="w-full pl-8 pr-3 py-1.5 rounded-xl bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent-focus"
            />
          </div>

          {mode !== 'llm' && mode !== 'text' && (
            <div className="flex gap-1 overflow-x-auto pb-1 scrollbar-none border-b border-border-subtle">
              {CATEGORY_TABS.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setSelectedTab(tab.id)}
                  className={`px-2 py-1 rounded-lg text-[11px] font-medium whitespace-nowrap transition-colors ${
                    selectedTab === tab.id
                      ? 'bg-accent text-content-on-accent'
                      : 'text-content-secondary hover:text-content-primary hover:bg-surface-hover'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          )}

          <div className="max-h-56 overflow-y-auto flex flex-col gap-1 pr-1">
            {filteredModels.length === 0 ? (
              <div className="py-6 text-center text-content-muted text-xs">
                Aucun modèle ne correspond à votre recherche.
              </div>
            ) : (
              filteredModels.map((m) => {
                const isSelected = activeModel?.id === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      onSelect(m);
                      setOpen(false);
                    }}
                    className={`p-2 rounded-xl text-left transition-colors flex items-start justify-between gap-2 ${
                      isSelected
                        ? 'bg-accent text-content-on-accent'
                        : 'hover:bg-surface-hover text-content-primary'
                    }`}
                  >
                    <div className="flex flex-col min-w-0">
                      <div className="flex items-center gap-1.5">
                        <Sparkles className={`w-3 h-3 ${isSelected ? 'text-content-on-accent' : 'text-content-muted'}`} />
                        <span className="font-semibold text-xs truncate">{m.name}</span>
                      </div>
                      {m.description && (
                        <p className={`text-[11px] truncate mt-0.5 ${isSelected ? 'opacity-80' : 'text-content-secondary'}`}>
                          {m.description}
                        </p>
                      )}
                    </div>
                    {renderBadge(m.badge)}
                  </button>
                );
              })
            )}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
