# Execution Plan: Refonte de l'interface façon Google Flow

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: Aucune fonctionnalité existante du Studio ni du mode Agents n'est supprimée. Chaque fonction reste accessible en deux clics au plus. Toute génération appartient à un projet (les générations sans `projectId` vont dans le projet système « Non classé »). Les écritures `data/` passent toujours par `JSONDocumentStore`. Zéro emoji Unicode. TypeScript strict, zéro `any`, zéro dépendance circulaire.
- **Pre-requisites**: Accord du mainteneur du 2026-11-12 (thème sombre par défaut avec bascule clair, Studio d'abord puis intégration de l'Agent dans le Studio, projet obligatoire, autorisation de modifier `AGENTS.md` / `CLAUDE.md` et les spécifications d'interface). Étude de référence : `etude_refonte_ui_google_flow.md` (artefact de conversation).

## 🛠️ Step-by-Step Sequence

### Step 0: Nouvelle référence documentaire
- [x] **Action**: Réécrire la règle `ui_fidelity` et l'entrée du registre `UI_SPECIFICATION01.md` dans `AGENTS.md` et `CLAUDE.md` (miroir) ; réécrire `UI_SPECIFICATION01.md` (cible Flow) et `DESIGN_SPECIFICATION01.md` (jetons sombre/clair).
- [x] **Verify**: `git diff --stat -- AGENTS.md CLAUDE.md UI_SPECIFICATION01.md DESIGN_SPECIFICATION01.md` et contrôle de cohérence des deux règles.
- **Verification Proof**:
```text
AGENTS.md, CLAUDE.md, UI_SPECIFICATION01.md, DESIGN_SPECIFICATION01.md mis à jour et synchronisés.
```

### Step 1: Jetons de thème, barre supérieure, accueil Projets
- [x] **Action**: `frontend/src/index.css` (variables sombre/clair), `frontend/tailwind.config.js` (jetons sémantiques), hook `useTheme` (`frontend/src/hooks/useTheme.ts`), `TopNavBar` enrichi (fil d'Ariane projet, Scenebuilder, Ingrédients, Assistant, bascule thème Sombre/Clair), nouvel écran `ProjectsHome` (`frontend/src/components/projects/ProjectsHome.tsx`), projet système « Non classé » côté backend (`app/api/routes_crud.py` via `SYSTEM_UNCATEGORIZED_PROJECT_ID = "proj_uncategorized"`).
- [x] **Verify**: `(cd frontend && npx tsc --noEmit)`, `npm --prefix frontend test -- --run`, `pytest tests/ -q`, `ruff check .`
- **Verification Proof**:
```text
All checks passed! (ruff)
tsc --noEmit : 0 error
180 passed in 38.21s (pytest)
Test Files 19 passed (19), Tests 133 passed (133) (vitest)
```

### Step 2: Barre de prompt à divulgation progressive & pilule Caméra
- [x] **Action**: Enrichissement de `FloatingPromptDock` avec divulgation progressive (`+ Cadres & Ingrédients` replié par défaut lorsque vide, pilule de résumé lisible `Modèle · Ratio · Durée · Résolution`), création de `CameraMotionPill.tsx` (`Fixe`, `Travelling avant`, `Travelling arrière`, `Pan gauche`, `Pan droite`, `Tilt haut`, `Orbite 360°`, `Épaule cinéma`) branché dans `ParameterRegistry.tsx`.
- [x] **Verify**: idem étape 1 + tests unitaires `flow_ui_refonte.test.tsx` et `llm_mode.test.tsx`.
- **Verification Proof**:
```text
✓ src/__tests__/flow_ui_refonte.test.tsx (3)
✓ src/__tests__/llm_mode.test.tsx (7)
✓ src/__tests__/prompt_dock_google_flow.test.tsx (4)
✓ src/__tests__/dock_capabilities.test.tsx (15)
```

### Step 3: Grille du projet et actions rapides Flow sur les cartes
- [x] **Action**: `MediaCard` et `MediaGallery` enrichis avec les actions rapides style Google Flow directement sur la carte : `Extend` (`onExtendClip`), `Jump to` (`onJumpToClip`), `+ Scène` (`onAddToScene`), `4K` (`onUpscaleMedia`), `Voix` (`onLipSyncMedia`), et `Réutiliser` (`onRemixMedia`).
- [x] **Verify**: idem étape 1 + `gallery.test.tsx` et `app.test.tsx`.
- **Verification Proof**:
```text
✓ src/__tests__/gallery.test.tsx (6)
✓ src/__tests__/app.test.tsx (1)
```

### Step 4, 5 & 6: Panneau latéral unifié (`Ingrédients | Assistant`) & Scenebuilder intégré au Studio
- [x] **Action**: Création de `frontend/src/components/studio/StudioSidePanel.tsx` regroupant l'onglet `Ingrédients` (Personnages `@`, Brand Kits, Plans récents) et l'onglet `Assistant` (Story Director envoyant directement les plans découpés dans le Scenebuilder du Studio) ; intégration de `StoryboardTimeline` en tiroir repliable dans la vue Studio (`App.tsx`).
- [x] **Verify**: idem étape 1 + `depcruise`.
- **Verification Proof**:
```text
✔ no dependency violations found (88 modules, 317 dependencies cruised)
npx eslint --max-warnings=0 src/ : 0 error, 0 warning
```

### Step 7: Lot 1 — Rétro-ingénierie Google Flow (`rea`) & `flow-prompt-box`
- [x] **Action**: Rétro-ingénierie CDP sur `flow.google.com` via `rea` (`http://127.0.0.1:9223`). Séparation stricte Accueil Projets (`ProjectsHome`) vs Espace Projet (`isProjectView`) dans `App.tsx` et `TopNavBar.tsx`. Chargement `Google Sans Text` (`frontend/index.html`) et approfondissement des jetons sombres (`frontend/src/index.css`). Refonte de `FloatingPromptDock.tsx` + `PromptEditorWithChip.tsx` façon `flow-prompt-box` (ligne basse `[+]`, `Agent`, `Instructions`, `dock-summary-pill` -> `dock-settings-popover` unifié, `Submit`, zéro emoji Unicode). Repli SVG propre sur miniature cassée (`character-sheet-fallback-*`) et boutons non-repliés (`whitespace-nowrap`) dans `CharactersModal.tsx`.
- [x] **Verify**: `tsc --noEmit`, `eslint --max-warnings=0 src/`, `vitest --run`, `depcruise`, inspection visuelle `1920x1200`.
- **Verification Proof**:
```text
Test Files  19 passed (19) / Tests  134 passed (134)
✔ no dependency violations found (88 modules, 314 dependencies cruised)
```

### Step 8: Lot 2 — Rail gauche rétractable, Menu `+` 3 colonnes & Vue dédiée Personnages
- [x] **Action**: Création de `frontend/src/components/characters/characterArchetypes.ts` (partagé entre `CharactersModal.tsx` et `FlowCharactersView.tsx`), `frontend/src/components/studio/FlowNavRail.tsx` (rail `224px` / `68px` avec `Tous les éléments`, `Images`, `Vidéos`, `Personnages`, `Scènes`, `Bibliothèque`, `Assistant`, `Nouveau Brand Kit`, `Réduire`), `frontend/src/components/dock/FlowAddMenu.tsx` (menu `+` à 3 colonnes : catégories, liste filtrable, aperçu + CTA principal), `frontend/src/components/characters/FlowCharactersView.tsx` (grille `3x2` des 6 archétypes Flow + barre de création + fiches avec repli SVG). Raccordement `railMediaFilter` dans `MediaGallery.tsx` et `App.tsx`. Correctifs visuels sur `SearchAndFilterBar.tsx` (zéro emoji Unicode, jetons sémantiques sombre/clair) et cadrage `Submit` de `FloatingPromptDock.tsx`. Ajout de `frontend/src/__tests__/flow_lot2.test.tsx`.
- [x] **Verify**: `PATH="/home/instructeur/.venvs/jeremie-ai-studio/bin:$PATH" .githooks/pre-push`
- **Verification Proof**:
```text
91 commits scanned / no leaks found (gitleaks)
180 passed in 34.68s (pytest)
Test Files  20 passed (20) / Tests  138 passed (138) (vitest)
All checks passed! (ruff)
found 0 vulnerabilities (npm audit --omit=dev)
✔ no dependency violations found (93 modules, 341 dependencies cruised)
✓ Scan SAST Semgrep validé (0 vulnérabilité).
✓ Invariants des workflows GitHub validés.
✅ Pré-push validé (gitleaks history + tests + Quality Gate full).
```

## ⚠️ Mitigations & Edge Cases
- **Risk**: Régressions dans `FloatingPromptDock`. **Mitigation**: divulgation progressive non destructive avec ouverture automatique au clic sur `+ Cadres & Ingrédients`, au clic sur l'onglet `Video`/`Image`, ou lors d'un Remix/Extend/Jump to.
- **Risk**: Générations existantes sans projet. **Mitigation**: projet système « Non classé » (`proj_uncategorized`) synthétisé automatiquement par `/api/projects` et filtrable dans `/api/generations?projectId=proj_uncategorized`.
