# Spécifications graphiques & Design System (jetons) — Jeremie AI Studio (cible « Flow »)

> **Statut documentaire — cible à implémenter.** Ce document définit les jetons visuels de l'interface Flow décrite dans [UI_SPECIFICATION01.md](UI_SPECIFICATION01.md) (décision du mainteneur du 2026-11-12). Il ne prouve pas leur disponibilité dans le code. L'état d'avancement est suivi dans `.GCC/branches/plan_refonte_ui_flow.md`.

---

## 1. Philosophie visuelle

1. **Sombre par défaut, clair en option.** L'interface démarre en thème sombre (proche de Google Flow) et propose une bascule vers le thème clair. Le choix est mémorisé localement (`localStorage`, clé `jeremie.theme`). En l'absence de choix, le thème sombre s'applique.
2. **Jetons sémantiques uniquement.** Les composants n'utilisent jamais de couleur hexadécimale codée en dur, ni de variantes `dark:` ad hoc. Ils consomment des classes sémantiques (`bg-surface-base`, `text-content-primary`…) qui pointent vers des variables CSS. Changer de thème revient à changer la valeur des variables.
3. **Le média est la couleur.** Les surfaces restent neutres et peu contrastées entre elles, pour que les images et vidéos générées ressortent. Une seule couleur d'accent, réservée aux actions principales, au focus et à la progression.
4. **Zéro emoji Unicode.** Toutes les icônes sont des SVG filaires (`lucide-react` ou SVG dédiés), `stroke="currentColor"`, épaisseur `1.5` à `1.75`.
5. **Profondeur par la lumière, pas par les bordures.** Les éléments surélevés (barre de prompt, popovers, panneau latéral) se distinguent par leur surface et leur ombre ; les bordures restent très discrètes.

---

## 2. Implémentation des thèmes

- Variables CSS déclarées dans `frontend/src/index.css` :
  - `:root` porte le **thème sombre** (par défaut) ;
  - `:root[data-theme="light"]` porte le thème clair.
- Les valeurs sont des triplets RGB sans `rgb()` (ex. `--surface-base: 14 14 16;`) pour permettre l'opacité Tailwind.
- `tailwind.config.js` mappe chaque jeton : `'surface-base': 'rgb(var(--surface-base) / <alpha-value>)'`.
- L'attribut `data-theme` est posé sur `<html>` par un petit hook `useTheme()` avant le premier rendu, pour éviter le flash de thème.
- Les anciennes classes `studio-*` et les variantes `dark:` existantes sont migrées vers les jetons au fil des étapes de la refonte, puis supprimées.

---

## 3. Palette

| Jeton | Sombre (défaut) | Clair | Utilisation |
| :--- | :--- | :--- | :--- |
| `surface-base` | `#0E0E10` | `#F9FAFB` | Fond de l'application. |
| `surface-sunken` | `#09090B` | `#F3F4F6` | Zones en retrait : fond du Scenebuilder, champ de recherche. |
| `surface-card` | `#18181B` | `#FFFFFF` | Cartes de projet et de média (fond avant chargement), panneau latéral. |
| `surface-raised` | `#1F1F23` | `#FFFFFF` | Barre de prompt (à 90 % d'opacité avec `backdrop-blur-xl`), popovers, menus. |
| `surface-hover` | `#27272A` | `#F3F4F6` | Survol des items, pilules et boutons fantômes. |
| `surface-selected` | `#2E2E33` | `#EAECEF` | Segment actif, réglage ouvert, item sélectionné. |
| `surface-slot` | `#232327` | `#EFEFEF` | Vignettes de référence, emplacements vides, squelettes de chargement. |
| `content-primary` | `#F4F4F5` | `#111827` | Titres, prompt, valeurs actives. |
| `content-secondary` | `#A1A1AA` | `#4B5563` | Libellés, résumé des réglages, icônes au repos. |
| `content-muted` | `#71717A` | `#6B7280` | Placeholder, dates, métadonnées. |
| `content-on-accent` | `#0E0E10` | `#FFFFFF` | Texte et icônes posés sur l'accent. |
| `border-subtle` | `rgba(255,255,255,0.06)` | `rgba(0,0,0,0.06)` | Séparateurs, contour des cartes. |
| `border-strong` | `rgba(255,255,255,0.12)` | `#E5E7EB` | Contour de la barre de prompt, des popovers et des champs. |
| `accent` | `#E8EAED` | `#111827` | Bouton d'envoi, boutons principaux (`Nouveau projet`, `Exporter`). |
| `accent-focus` | `#8AB4F8` | `#2563EB` | Anneau de focus clavier, progression, liens, puces `@` d'ingrédient. |
| `overlay` | `rgba(0,0,0,0.60)` | `rgba(0,0,0,0.35)` | Voile derrière les modales et la visionneuse. |
| `status-ok` | `#34D399` | `#10B981` | Voyant moteur joignable, réussite. |
| `status-busy` | `#FBBF24` | `#F59E0B` | Moteur occupé ou lent, badge « Plus lent que d'habitude ». |
| `status-error` | `#F87171` | `#DC2626` | Moteur injoignable, échec, suppression. |
| `engine-local` | `#34D399` | `#10B981` | Anneau de l'avatar en mode Local. |
| `engine-colab` | `#60A5FA` | `#3B82F6` | Anneau de l'avatar en mode Colab. |
| `engine-api` | `#818CF8` | `#6366F1` | Anneau de l'avatar en mode API. |

Les contrastes texte/fond respectent au minimum WCAG 2.2 AA (4,5:1 pour le texte courant, 3:1 pour les icônes et grands textes) dans les deux thèmes.

---

## 4. Typographie, espacements, formes

| Élément | Valeur |
| :--- | :--- |
| Police | `Inter`, puis police système |
| Titre d'écran (`Mes projets`) | `text-xl font-semibold` |
| Nom de projet, titre de panneau | `text-sm font-semibold` |
| Texte courant, prompt | `text-[15px]` (prompt), `text-sm` (reste) |
| Métadonnées, résumé des réglages | `text-xs` / `text-[13px]` |
| Grille | `gap-3` (médias), `gap-4` (projets) ; cartes `aspect-video` par défaut, ratio réel du média dans la visionneuse |
| Rayons | cartes `rounded-2xl`, barre de prompt `rounded-3xl`, popovers `rounded-2xl`, items et pilules `rounded-xl`, boutons ronds `rounded-full` |
| Ombres | `shadow-raised` (barre de prompt, popovers) : `0 16px 40px -8px rgba(0,0,0,0.45)` en sombre, `0 20px 32px -6px rgba(0,0,0,0.12)` en clair |
| Hauteurs | barre supérieure `h-14`, boutons icône `w-9 h-9`, bouton d'envoi `w-10 h-10`, vignettes de référence `h-14` |
| Animations | apparition `150 ms ease-out` (fondu + échelle 0,95 → 1) ; désactivées si `prefers-reduced-motion` |

---

## 5. Icônes (`lucide-react`)

| Élément | Icône |
| :--- | :--- |
| Retour à l'accueil | `ArrowLeft` |
| Nouveau projet, ajouter `[+]` | `Plus` |
| Bascule de thème | `Moon` / `Sun` |
| Ingrédients | `Shapes` |
| Assistant | `Sparkles` |
| Réglages de la barre | `SlidersHorizontal` |
| Envoi | `ArrowUp` |
| Mode Vidéo / Image / Audio / Lip sync / Upscale / 3D | `Film` / `Image` / `AudioLines` / `MessageSquareText` (ou SVG lèvres dédié) / `Maximize2` / `Box` |
| Extend | `StepForward` |
| Jump to | `Scissors` + `ArrowRight` (SVG composé) ou `SkipForward` |
| Ajouter à la scène | `ListVideo` |
| Upscale | `Maximize2` |
| Remix | `Repeat2` |
| Favori | `Star` |
| Caméra | `Video` |
| Format, résolution, durée, audio, tirages, amélioration, seed | inchangées : rectangle proportionnel, cadre pointillé, `Clock`, `Volume2`, `Layers`, `WandSparkles`, `Dices` |
| Exporter | `Download` |

---

## 6. Gabarits des composants clés

### 6.1 Barre de prompt
`max-w-3xl mx-auto rounded-3xl bg-surface-raised/90 backdrop-blur-xl border border-border-strong shadow-raised p-3`. Ligne 1 : sélecteur de mode (bouton fantôme `h-8 px-2.5 rounded-xl`), `[+]`, zone de texte. Ligne 2 : résumé des réglages (`text-[13px] text-content-secondary hover:text-content-primary`), `⚙`, bouton d'envoi `w-10 h-10 rounded-full bg-accent text-content-on-accent`.

### 6.2 Carte média
`rounded-2xl overflow-hidden bg-surface-card border border-border-subtle`. Barre d'actions au survol : dégradé bas `from-black/60`, icônes `w-8 h-8 rounded-full bg-black/40 text-white hover:bg-black/60` (identique dans les deux thèmes, car posée sur le média). Progression : barre `h-1 bg-accent-focus` en bas de carte, pourcentage et bouton annuler en surimpression.

### 6.3 Carte projet
`rounded-2xl bg-surface-card border border-border-subtle hover:border-border-strong`, miniature `aspect-video`, pied `p-3` avec nom (`text-sm font-semibold`) et date (`text-xs text-content-muted`).

### 6.4 Panneau latéral
`w-80 bg-surface-card border-l border-border-subtle`. En-tête à onglets segmentés `Ingrédients | Assistant` sur `bg-surface-sunken`, segment actif `bg-surface-selected`.

### 6.5 Menus déroulants des réglages
Conteneur `min-w-[160px] p-1.5 rounded-2xl bg-surface-raised border border-border-strong shadow-raised`. Titre de section `px-3 py-1.5 text-xs text-content-muted`. Item `px-3 py-2 rounded-xl text-[13px] text-content-primary hover:bg-surface-hover`. Item sélectionné `bg-surface-selected` avec coche `Check` à droite. Même géométrie que les captures `ui-spec_image_aspect-ratio.png` et `ui-spec_image_resolution.png`.

### 6.6 Focus et accessibilité
Tout élément interactif a un anneau de focus visible `ring-2 ring-accent-focus ring-offset-2 ring-offset-surface-base`. Les boutons icône ont un `aria-label`. Les actions au survol sont aussi accessibles au clavier (focus sur la carte) et au toucher.
