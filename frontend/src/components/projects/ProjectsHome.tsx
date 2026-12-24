import React, { useEffect, useMemo, useState } from 'react';
import {
  Folder,
  FolderPlus,
  Search,
  Sparkles,
  Trash2,
  Film,
  Image as ImageIcon,
  ChevronDown,
  ChevronRight,
  ArrowRight,
  Clock,
} from 'lucide-react';
import { apiClient, getMediaThumbnailUrl } from '../../services/apiClient';
import type { Generation, Project } from '../../types/studio';

export interface ProjectsHomeProps {
  onOpenProject: (project: Project) => void;
  onRemixExample?: (prompt: string, mode: 'video' | 'image') => void;
  generations?: Generation[];
}

interface InspirationExample {
  id: string;
  title: string;
  mode: 'video' | 'image';
  aspectRatio: string;
  modelLabel: string;
  prompt: string;
  gradient: string;
}

const INSPIRATION_EXAMPLES: InspirationExample[] = [
  {
    id: 'ex-cyber-rain',
    title: 'Ruelle néon sous l’orage',
    mode: 'video',
    aspectRatio: '16:9',
    modelLabel: 'LTX-2.5 22B Distilled',
    prompt:
      'Travelling avant lent dans une ruelle néon sous la pluie battante, reflets cyan et ambre sur les flaques, vapeur atmosphérique, 35mm anamorphique.',
    gradient: 'from-sky-900/80 via-indigo-950 to-zinc-950',
  },
  {
    id: 'ex-editorial-portrait',
    title: 'Portrait éditorial lumière dorée',
    mode: 'image',
    aspectRatio: '16:9',
    modelLabel: 'Qwen-Image 2.1 Heretic',
    prompt:
      'Portrait cinématographique en contre-jour doré, grain pellicule 50mm f/1.4, regard intense, ombres douces et texture de peau ultra-naturelle.',
    gradient: 'from-amber-900/70 via-stone-900 to-zinc-950',
  },
  {
    id: 'ex-nordic-glacier',
    title: 'Expédition sur glacier arctique',
    mode: 'video',
    aspectRatio: '16:9',
    modelLabel: 'LTX-2.5 22B Distilled',
    prompt:
      'Plan aérien drone au-dessus d’une faille glaciaire turquoise au lever du soleil, brume rasante soulevée par le vent polaire.',
    gradient: 'from-teal-900/70 via-slate-900 to-zinc-950',
  },
];

export const ProjectsHome: React.FC<ProjectsHomeProps> = ({
  onOpenProject,
  onRemixExample,
  generations: generationsProp,
}) => {
  const [projects, setProjects] = useState<Project[]>([]);
  const [fetchedGenerations, setFetchedGenerations] = useState<Generation[]>([]);
  const generations = generationsProp ?? fetchedGenerations;
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newName, setNewName] = useState('');
  const [newDescription, setNewDescription] = useState('');
  const [newStoragePath, setNewStoragePath] = useState('');
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showInspiration, setShowInspiration] = useState(true);
  const [brokenThumbs, setBrokenThumbs] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let cancelled = false;
    const loadData = async () => {
      setLoading(true);
      try {
        const [projList, genList] = await Promise.all([
          apiClient.listProjects ? apiClient.listProjects() : Promise.resolve([]),
          generationsProp !== undefined
            ? Promise.resolve(generationsProp)
            : apiClient.listGenerations
              ? apiClient.listGenerations()
              : Promise.resolve([]),
        ]);
        if (cancelled) return;
        setProjects(projList);
        if (generationsProp === undefined) {
          setFetchedGenerations(genList);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Impossible de charger les projets.');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };
    void loadData();
    return () => {
      cancelled = true;
    };
  }, [generationsProp]);

  const enrichedProjects = useMemo(() => {
    const list = [...projects];
    const hasOrphans = generations.some((g) => !g.projectId);
    const hasUncat = list.some((p) => p.id === 'proj_uncategorized');
    if (hasOrphans && !hasUncat) {
      list.unshift({
        id: 'proj_uncategorized',
        name: 'Non classé',
        description: 'Créations existantes générées hors projet',
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      });
    }
    return list.filter((p) => {
      if (!searchQuery.trim()) return true;
      const q = searchQuery.toLowerCase().trim();
      return (
        p.name.toLowerCase().includes(q) ||
        (p.description || '').toLowerCase().includes(q)
      );
    });
  }, [projects, generations, searchQuery]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !apiClient.createProject) return;
    setCreating(true);
    setError(null);
    try {
      const created = await apiClient.createProject({
        name: newName.trim(),
        description: newDescription.trim() || undefined,
        storagePath: newStoragePath.trim() || undefined,
      });
      setNewName('');
      setNewDescription('');
      setNewStoragePath('');
      setShowCreateForm(false);
      setProjects((prev) => [created, ...prev]);
      onOpenProject(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la création du projet.');
    } finally {
      setCreating(false);
    }
  };

  const handleDeleteProject = async (proj: Project, e: React.MouseEvent) => {
    e.stopPropagation();
    if (proj.id === 'proj_uncategorized' || !apiClient.deleteProject) return;
    if (!window.confirm(`Supprimer le projet « ${proj.name} » ?`)) return;
    try {
      await apiClient.deleteProject(proj.id);
      setProjects((prev) => prev.filter((p) => p.id !== proj.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de supprimer ce projet.');
    }
  };

  const mediaStatsByProject = useMemo(() => {
    const grouped = new Map<string, Generation[]>();
    for (const g of generations) {
      const key = g.projectId || 'proj_uncategorized';
      const arr = grouped.get(key);
      if (arr) arr.push(g);
      else grouped.set(key, [g]);
    }
    const result = new Map<
      string,
      { count: number; thumbnail: string | null; previewId: string | null; runningProgress: number | null }
    >();
    grouped.forEach((matching, key) => {
      const visualItems = matching.filter(
        (g) => g.mediaType !== 'audio' && !brokenThumbs[g.id],
      );
      const previewGen =
        visualItems.find((g) => Boolean(g.thumbnailPath)) ??
        visualItems.find((g) => g.status === 'completed' && Boolean(g.filePath)) ??
        visualItems.find(
          (g) => g.status !== 'failed' && g.status !== 'cancelled' && Boolean(g.filePath),
        ) ??
        null;
      const running = matching.find((g) => g.status === 'running' || g.status === 'pending');
      result.set(key, {
        count: matching.length,
        thumbnail: previewGen ? getMediaThumbnailUrl(previewGen) : null,
        previewId: previewGen?.id ?? null,
        runningProgress: running?.progress ?? null,
      });
    });
    return result;
  }, [generations, brokenThumbs]);

  return (
    <section
      aria-label="Grille des projets"
      data-testid="projects-home-view"
      className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-8"
    >
      {/* En-tête Mes projets */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-content-primary tracking-tight">
            Mes projets
          </h2>
          <p className="text-xs text-content-secondary mt-0.5">
            Sélectionnez un projet pour ouvrir la table de montage et la barre de création Flow.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-content-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Rechercher un projet..."
              aria-label="Rechercher un projet"
              className="h-9 pl-8 pr-3 rounded-xl bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-accent-focus"
            />
          </div>

          <button
            type="button"
            data-testid="open-create-project-btn"
            onClick={() => setShowCreateForm((v) => !v)}
            className="h-9 px-3.5 rounded-xl bg-accent text-content-on-accent text-xs font-semibold flex items-center gap-1.5 hover:opacity-90 transition-opacity shadow-sm"
          >
            <FolderPlus className="w-3.5 h-3.5" />
            <span>Nouveau projet</span>
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="p-3 rounded-xl bg-status-error/10 border border-status-error/30 text-xs text-status-error">
          {error}
        </div>
      )}

      {/* Formulaire de création inline repliable */}
      {showCreateForm && (
        <form
          onSubmit={handleCreateProject}
          data-testid="create-project-inline-form"
          className="p-4 rounded-2xl bg-surface-card border border-border-strong space-y-3 max-w-xl animate-in fade-in"
        >
          <div className="text-xs font-semibold text-content-primary flex items-center gap-1.5">
            <FolderPlus className="w-4 h-4 text-accent-focus" />
            <span>Créer un nouveau projet</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              aria-label="Nom du projet"
              placeholder="Nom du projet *"
              required
              className="h-9 px-3 rounded-xl bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-accent-focus"
            />
            <input
              type="text"
              value={newDescription}
              onChange={(e) => setNewDescription(e.target.value)}
              aria-label="Description courte du projet"
              placeholder="Description courte (optionnel)"
              className="h-9 px-3 rounded-xl bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-accent-focus"
            />
          </div>
          <input
            type="text"
            value={newStoragePath}
            onChange={(e) => setNewStoragePath(e.target.value)}
            aria-label="Chemin de stockage personnalisé"
            placeholder="Chemin de stockage personnalisé (optionnel)"
            className="w-full h-9 px-3 rounded-xl bg-surface-sunken border border-border-subtle text-xs text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-2 focus:ring-accent-focus"
          />
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCreateForm(false)}
              className="h-8 px-3 rounded-xl text-xs text-content-secondary hover:bg-surface-hover"
            >
              Annuler
            </button>
            <button
              type="submit"
              disabled={creating || !newName.trim()}
              className="h-8 px-4 rounded-xl bg-accent text-content-on-accent text-xs font-semibold disabled:opacity-50"
            >
              {creating ? 'Création...' : 'Ouvrir le projet'}
            </button>
          </div>
        </form>
      )}

      {/* Grille des cartes de projet */}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
        {loading
          ? [1, 2, 3].map((n) => (
              <div
                key={n}
                className="aspect-video rounded-2xl bg-surface-card border border-border-subtle animate-pulse"
              />
            ))
          : enrichedProjects.map((proj) => {
              const stats = mediaStatsByProject.get(proj.id) ?? {
                count: 0,
                thumbnail: null,
                previewId: null,
                runningProgress: null,
              };
              const safeColorTag =
                proj.colorTag && /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(proj.colorTag)
                  ? proj.colorTag
                  : null;
              return (
                <article
                  key={proj.id}
                  className="group relative rounded-2xl bg-surface-card border border-border-subtle hover:border-border-strong overflow-hidden flex flex-col transition-all focus-within:ring-2 focus-within:ring-accent-focus"
                >
                  <button
                    type="button"
                    data-testid={`project-card-${proj.id}`}
                    aria-label={`Ouvrir le projet ${proj.name}`}
                    onClick={() => onOpenProject(proj)}
                    className="w-full text-left flex flex-col flex-1 cursor-pointer focus:outline-none"
                  >
                    <div className="relative aspect-video w-full bg-surface-slot overflow-hidden flex items-center justify-center">
                      {stats.thumbnail && stats.previewId && !brokenThumbs[stats.previewId] ? (
                        <img
                          src={stats.thumbnail}
                          alt={proj.name}
                          loading="lazy"
                          onError={() =>
                            setBrokenThumbs((prev) =>
                              stats.previewId ? { ...prev, [stats.previewId]: true } : prev,
                            )
                          }
                          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                        />
                      ) : (
                        <div className="flex flex-col items-center justify-center text-content-muted gap-1.5">
                          <Folder className="w-8 h-8 stroke-[1.5]" />
                          <span className="text-[11px]">Projet prêt</span>
                        </div>
                      )}
                      <div className="absolute top-2.5 left-2.5 px-2 py-0.5 rounded-full bg-black/60 backdrop-blur-sm text-white text-[10px] font-medium">
                        {stats.count} {stats.count > 1 ? 'médias' : 'média'}
                      </div>
                      {stats.runningProgress !== null && (
                        <div className="absolute bottom-2 left-2 right-2 px-2.5 py-1 rounded-lg bg-black/75 backdrop-blur-sm text-white text-[10px] font-mono flex items-center justify-between">
                          <span>Rendu en cours</span>
                          <span>{stats.runningProgress}%</span>
                        </div>
                      )}
                    </div>
                    <div className="p-3.5 flex items-center justify-between gap-2 w-full">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`w-2 h-2 rounded-full flex-shrink-0 ${safeColorTag ? '' : 'bg-accent-focus'}`}
                            style={safeColorTag ? { backgroundColor: safeColorTag } : undefined}
                          />
                          <h3 className="text-sm font-semibold text-content-primary truncate">
                            {proj.name}
                          </h3>
                        </div>
                        {proj.description && (
                          <p className="text-xs text-content-muted truncate mt-0.5">
                            {proj.description}
                          </p>
                        )}
                      </div>
                      <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-content-primary group-hover:translate-x-0.5 transition-all flex-shrink-0" />
                    </div>
                  </button>
                  {proj.id !== 'proj_uncategorized' && (
                    <button
                      type="button"
                      aria-label={`Supprimer le projet ${proj.name}`}
                      onClick={(e) => handleDeleteProject(proj, e)}
                      className="absolute top-2.5 right-2.5 z-10 w-7 h-7 rounded-full bg-black/50 hover:bg-status-error text-white flex items-center justify-center opacity-0 group-hover:opacity-100 focus-visible:opacity-100 group-focus-within:opacity-100 transition-opacity"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </article>
              );
            })}

        {/* Tuile d'action rapide + Nouveau projet */}
        <button
          type="button"
          onClick={() => setShowCreateForm(true)}
          className="aspect-video rounded-2xl border border-dashed border-border-strong bg-surface-card/40 hover:bg-surface-hover flex flex-col items-center justify-center gap-2 text-content-secondary hover:text-content-primary transition-colors p-4"
        >
          <div className="w-10 h-10 rounded-full bg-surface-selected flex items-center justify-center">
            <FolderPlus className="w-5 h-5 text-accent-focus" />
          </div>
          <span className="text-xs font-semibold">Créer un projet</span>
          <span className="text-[11px] text-content-muted text-center max-w-[180px]">
            Organisez vos plans, ingrédients et scènes comme dans Google Flow
          </span>
        </button>
      </div>

      {/* Section Inspiration / Exemples à remixer (Zero Bare Empty State) */}
      <div className="pt-2 border-t border-border-subtle">
        <button
          type="button"
          aria-expanded={showInspiration}
          onClick={() => setShowInspiration((v) => !v)}
          className="flex items-center gap-2 text-xs font-semibold text-content-secondary hover:text-content-primary py-1"
        >
          {showInspiration ? (
            <ChevronDown className="w-3.5 h-3.5" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5" />
          )}
          <Sparkles className="w-3.5 h-3.5 text-accent-focus" />
          <span>Modèles d&apos;inspiration</span>
        </button>

        {showInspiration && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-3">
            {INSPIRATION_EXAMPLES.map((ex) => (
              <div
                key={ex.id}
                data-testid={`inspiration-card-${ex.id}`}
                className="rounded-2xl bg-surface-card border border-border-subtle overflow-hidden flex flex-col justify-between"
              >
                <div
                  className={`p-4 bg-gradient-to-br ${ex.gradient} text-white flex flex-col justify-between min-h-[128px]`}
                >
                  <div className="flex items-center justify-between text-[11px] text-white/80">
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-black/40 backdrop-blur-sm">
                      {ex.mode === 'video' ? (
                        <Film className="w-3 h-3" />
                      ) : (
                        <ImageIcon className="w-3 h-3" />
                      )}
                      <span>{ex.modelLabel}</span>
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono">
                      <Clock className="w-3 h-3" />
                      {ex.aspectRatio}
                    </span>
                  </div>
                  <div className="mt-4">
                    <h4 className="text-sm font-semibold text-white">{ex.title}</h4>
                    <p className="text-xs text-white/80 line-clamp-2 mt-1">{ex.prompt}</p>
                  </div>
                </div>
                <div className="px-4 py-2.5 flex items-center justify-between bg-surface-card">
                  <span className="text-[11px] text-content-muted">Préréglage SOTA local</span>
                  <button
                    type="button"
                    data-testid={`use-inspiration-${ex.id}`}
                    onClick={() => onRemixExample?.(ex.prompt, ex.mode)}
                    className="h-7 px-3 rounded-lg bg-surface-selected hover:bg-surface-hover text-content-primary text-xs font-medium transition-colors"
                  >
                    Utiliser ce modèle
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
};
