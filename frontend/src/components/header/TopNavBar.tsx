import React from 'react';
import {
  ArrowLeft,
  ListVideo,
  Moon,
  Shapes,
  Sparkles,
  Sun,
} from 'lucide-react';
import { AskHelpDrawer } from './AskHelpDrawer';
import { FavoriteFilterToggle } from './FavoriteFilterToggle';
import { type NotificationItem, NotificationsPopover } from './NotificationsPopover';
import { WorkerStatusAvatar } from './WorkerStatusAvatar';
import type { StudioTheme } from '../../hooks/useTheme';

interface TopNavBarProps {
  favoritesOnly: boolean;
  onToggleFavorites: () => void;
  isProjectView?: boolean;
  activeProjectName?: string | null;
  onBackToProjectsHome?: () => void;
  notifications?: NotificationItem[];
  theme?: StudioTheme;
  onToggleTheme?: () => void;
  sidePanelTab?: 'ingredients' | 'assistant' | null;
  onToggleSidePanel?: (tab: 'ingredients' | 'assistant') => void;
  scenebuilderOpen?: boolean;
  onToggleScenebuilder?: () => void;
  scenebuilderCount?: number;
}

export const TopNavBar: React.FC<TopNavBarProps> = ({
  favoritesOnly,
  onToggleFavorites,
  isProjectView = false,
  activeProjectName,
  onBackToProjectsHome,
  notifications = [],
  theme = 'dark',
  onToggleTheme,
  sidePanelTab = null,
  onToggleSidePanel,
  scenebuilderOpen = false,
  onToggleScenebuilder,
  scenebuilderCount = 0,
}) => {
  return (
    <header className="h-14 px-3 sm:px-6 bg-surface-base/95 backdrop-blur-md border-b border-border-subtle flex items-center justify-between gap-2 sticky top-0 z-30 overflow-x-auto">
      {/* Bloc Gauche : Logo (Accueil) ou Fil d'Ariane Projet + Favoris */}
      <div className="flex items-center gap-2 shrink-0 whitespace-nowrap">
        {isProjectView && onBackToProjectsHome ? (
          <>
            <button
              type="button"
              data-testid="back-to-projects-btn"
              aria-label={
                activeProjectName
                  ? `${activeProjectName} — Retour à la grille des projets`
                  : 'Retour à la grille des projets'
              }
              onClick={onBackToProjectsHome}
              className="h-8 px-2.5 rounded-xl bg-surface-card hover:bg-surface-hover border border-border-subtle text-content-primary text-xs font-semibold flex items-center gap-1.5 transition-colors shrink-0 whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus"
            >
              <ArrowLeft className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate max-w-[160px] hidden sm:inline">
                {activeProjectName || 'Tous les projets'}
              </span>
            </button>
            <FavoriteFilterToggle active={favoritesOnly} onToggle={onToggleFavorites} />
          </>
        ) : (
          <div className="flex items-center gap-2 pl-1">
            <span className="w-7 h-7 rounded-xl bg-accent text-content-on-accent flex items-center justify-center">
              <Sparkles className="w-3.5 h-3.5" />
            </span>
            <span className="text-sm font-semibold tracking-tight text-content-primary">
              Jeremie AI Studio
            </span>
          </div>
        )}
      </div>

      {/* Bloc Centre : Outils Flow (visibles dans un projet uniquement) */}
      <div className="flex items-center gap-1.5 sm:gap-2 shrink-0 whitespace-nowrap">
        {isProjectView && onToggleScenebuilder && (
          <button
            type="button"
            data-testid="toggle-scenebuilder-btn"
            aria-label="Scenebuilder"
            aria-pressed={scenebuilderOpen}
            onClick={onToggleScenebuilder}
            className={`h-8 px-2.5 sm:px-3 rounded-xl text-xs font-semibold flex items-center gap-1.5 border transition-colors shrink-0 whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus ${
              scenebuilderOpen
                ? 'bg-surface-selected text-content-primary border-border-strong'
                : 'bg-surface-card text-content-secondary border-border-subtle hover:text-content-primary hover:bg-surface-hover'
            }`}
          >
            <ListVideo className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden lg:inline">Scenebuilder</span>
            {scenebuilderCount > 0 && (
              <span className="px-1.5 py-0.5 rounded-full bg-accent-focus/20 text-accent-focus text-[10px] font-mono">
                {scenebuilderCount}
              </span>
            )}
          </button>
        )}

        {isProjectView && onToggleSidePanel && (
          <div className="flex items-center gap-1 p-0.5 rounded-xl bg-surface-sunken border border-border-subtle shrink-0 whitespace-nowrap">
            <button
              type="button"
              data-testid="toggle-ingredients-panel-btn"
              aria-label="Ingrédients"
              aria-pressed={sidePanelTab === 'ingredients'}
              onClick={() => onToggleSidePanel('ingredients')}
              className={`h-7 px-2.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus ${
                sidePanelTab === 'ingredients'
                  ? 'bg-surface-selected text-content-primary font-semibold'
                  : 'text-content-secondary hover:text-content-primary'
              }`}
            >
              <Shapes className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden lg:inline">Ingrédients</span>
            </button>
            <button
              type="button"
              data-testid="toggle-assistant-panel-btn"
              aria-label="Assistant"
              aria-pressed={sidePanelTab === 'assistant'}
              onClick={() => onToggleSidePanel('assistant')}
              className={`h-7 px-2.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus ${
                sidePanelTab === 'assistant'
                  ? 'bg-surface-selected text-content-primary font-semibold'
                  : 'text-content-secondary hover:text-content-primary'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden lg:inline">Assistant</span>
            </button>
          </div>
        )}
      </div>

      {/* Bloc Droit : Thème, Aide, Notifications & Compte */}
      <div className="flex items-center gap-1.5 sm:gap-2 shrink-0 whitespace-nowrap">
        {onToggleTheme && (
          <button
            type="button"
            data-testid="theme-toggle-btn"
            aria-label={theme === 'dark' ? 'Passer au thème clair' : 'Passer au thème sombre'}
            onClick={onToggleTheme}
            className="w-9 h-9 rounded-full border border-border-subtle bg-surface-card hover:bg-surface-hover text-content-secondary hover:text-content-primary flex items-center justify-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-focus"
          >
            {theme === 'dark' ? (
              <Sun className="w-4 h-4" />
            ) : (
              <Moon className="w-4 h-4" />
            )}
          </button>
        )}
        <AskHelpDrawer />
        <NotificationsPopover notifications={notifications} />
        <WorkerStatusAvatar />
      </div>
    </header>
  );
};
