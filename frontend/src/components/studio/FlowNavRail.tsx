import React from 'react';
import {
  Clapperboard,
  Film,
  FolderOpen,
  Image as ImageIcon,
  LayoutGrid,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Sparkles,
  Users,
} from 'lucide-react';

export type FlowNavItem = 'all' | 'image' | 'video' | 'characters' | 'scenes';

export interface FlowNavRailProps {
  activeNav: FlowNavItem;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelectNav: (nav: FlowNavItem) => void;
  scenebuilderOpen?: boolean;
  sceneCount?: number;
  sidePanelTab?: 'ingredients' | 'assistant' | null;
  onOpenIngredients?: () => void;
  onOpenAssistant?: () => void;
  onOpenBrandKitCreate?: () => void;
  onOpenNewCharacter?: () => void;
}

export const FlowNavRail: React.FC<FlowNavRailProps> = ({
  activeNav,
  collapsed,
  onToggleCollapse,
  onSelectNav,
  scenebuilderOpen = false,
  sceneCount = 0,
  sidePanelTab = null,
  onOpenIngredients,
  onOpenAssistant,
  onOpenBrandKitCreate,
  onOpenNewCharacter,
}) => {
  const navItems: Array<{
    id: FlowNavItem;
    label: string;
    testId: string;
    icon: React.ElementType;
    badge?: number;
  }> = [
    { id: 'all', label: 'Tous les éléments', testId: 'flow-rail-all', icon: LayoutGrid },
    { id: 'image', label: 'Images', testId: 'flow-rail-images', icon: ImageIcon },
    { id: 'video', label: 'Vidéos', testId: 'flow-rail-videos', icon: Film },
    { id: 'characters', label: 'Personnages', testId: 'flow-rail-characters', icon: Users },
    {
      id: 'scenes',
      label: 'Scènes',
      testId: 'flow-rail-scenes',
      icon: Clapperboard,
      badge: sceneCount > 0 ? sceneCount : undefined,
    },
  ];

  return (
    <aside
      data-testid="flow-nav-rail"
      aria-label="Navigation du projet"
      className={`hidden md:flex flex-col shrink-0 border-r border-border-subtle bg-surface-base/95 transition-[width] duration-200 select-none ${
        collapsed ? 'w-[68px] px-2 py-3' : 'w-[224px] px-3 py-3'
      }`}
    >
      {/* Navigation principale Flow */}
      <nav className="flex flex-col gap-1">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isToggle = item.id === 'scenes';
          const isCurrentPage = !isToggle && activeNav === item.id;
          const isPressed = isToggle && (activeNav === 'scenes' || scenebuilderOpen);
          const isActive = isCurrentPage || isPressed;

          return (
            <button
              key={item.id}
              type="button"
              data-testid={item.testId}
              aria-label={item.label}
              title={collapsed ? item.label : undefined}
              aria-current={isCurrentPage ? 'page' : undefined}
              aria-pressed={isToggle ? isPressed : undefined}
              onClick={() => onSelectNav(item.id)}
              className={`group flex items-center gap-3 rounded-xl text-xs font-medium transition-colors ${
                collapsed ? 'justify-center h-10 px-0' : 'h-10 px-3 justify-between'
              } ${
                isActive
                  ? 'bg-surface-selected text-content-primary border border-border-default shadow-xs'
                  : 'text-content-secondary hover:text-content-primary hover:bg-surface-hover border border-transparent'
              }`}
            >
              <span className="flex items-center gap-3 min-w-0">
                <Icon className="w-4 h-4 shrink-0" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </span>
              {!collapsed && item.badge !== undefined && (
                <span className="px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-accent-focus/15 text-accent-focus tabular-nums">
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Séparateur Bibliothèque / Ingrédients */}
      <div className="my-3 border-t border-border-subtle" />

      <div className="flex flex-col gap-1">
        <div
          className={`flex items-center ${
            collapsed ? 'justify-center' : 'justify-between px-3'
          } py-1`}
        >
          <button
            type="button"
            data-testid="flow-rail-ingredients"
            aria-label="Bibliothèque & Ingrédients"
            aria-pressed={sidePanelTab === 'ingredients'}
            title={collapsed ? 'Bibliothèque & Ingrédients' : undefined}
            onClick={() => onOpenIngredients?.()}
            className={`flex items-center gap-2.5 text-xs font-medium transition-colors rounded-lg ${
              collapsed ? 'p-2' : 'py-1 pr-2'
            } ${
              sidePanelTab === 'ingredients'
                ? 'text-content-primary'
                : 'text-content-secondary hover:text-content-primary'
            }`}
          >
            <FolderOpen className="w-4 h-4 shrink-0" />
            {!collapsed && <span>Bibliothèque</span>}
          </button>

          {!collapsed && onOpenNewCharacter && (
            <button
              type="button"
              data-testid="flow-rail-quick-new-character"
              onClick={onOpenNewCharacter}
              aria-label="Créer un personnage"
              title="Créer un personnage"
              className="w-6 h-6 rounded-lg flex items-center justify-center text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <button
          type="button"
          data-testid="flow-rail-assistant"
          aria-label="Assistant réalisateur"
          aria-pressed={sidePanelTab === 'assistant'}
          title={collapsed ? 'Assistant réalisateur' : undefined}
          onClick={() => onOpenAssistant?.()}
          className={`flex items-center gap-3 rounded-xl text-xs font-medium transition-colors ${
            collapsed ? 'justify-center h-10 px-0' : 'h-10 px-3'
          } ${
            sidePanelTab === 'assistant'
              ? 'bg-accent-focus/15 text-content-primary border border-accent-focus/30'
              : 'text-content-secondary hover:text-content-primary hover:bg-surface-hover border border-transparent'
          }`}
        >
          <Sparkles className="w-4 h-4 shrink-0 text-accent-focus" />
          {!collapsed && <span className="truncate">Assistant</span>}
        </button>

        {onOpenBrandKitCreate && (
          <button
            type="button"
            data-testid="flow-rail-brand-kit"
            aria-label="Nouveau Brand Kit"
            title={collapsed ? 'Nouveau Brand Kit' : undefined}
            onClick={onOpenBrandKitCreate}
            className={`flex items-center gap-3 rounded-xl text-xs font-medium transition-colors text-content-secondary hover:text-content-primary hover:bg-surface-hover ${
              collapsed ? 'justify-center h-10 px-0' : 'h-10 px-3'
            }`}
          >
            <Palette className="w-4 h-4 shrink-0" />
            {!collapsed && <span className="truncate">Nouveau Brand Kit</span>}
          </button>
        )}
      </div>

      {/* Pied du rail : Réduire / Déplier */}
      <div className="mt-auto pt-3 border-t border-border-subtle flex flex-col gap-1">
        <button
          type="button"
          data-testid="flow-rail-toggle"
          onClick={onToggleCollapse}
          aria-expanded={!collapsed}
          aria-label={collapsed ? 'Déplier le menu latéral' : 'Réduire le menu latéral'}
          className={`flex items-center gap-3 rounded-xl text-xs font-medium text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors ${
            collapsed ? 'justify-center h-10 px-0' : 'h-10 px-3'
          }`}
        >
          {collapsed ? (
            <PanelLeftOpen className="w-4 h-4 shrink-0" />
          ) : (
            <>
              <PanelLeftClose className="w-4 h-4 shrink-0" />
              <span>Réduire</span>
            </>
          )}
        </button>
      </div>
    </aside>
  );
};
