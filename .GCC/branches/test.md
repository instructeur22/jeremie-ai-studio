# Test Execution Log

## Verification Runs

### Run: 2026-10-23 — Plan 01/05 Backend Storage & Domain Models
- **Date**: 2026-10-23
- **Target**: Plan 01/05 (`tests/unit/test_models.py`, `tests/unit/test_json_store.py`, `tests/unit/test_media_store.py`, `tests/api/test_crud_routes.py`)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  ============================== 31 passed in 0.46s ==============================
  - tests/unit/test_models.py : 14 passed (TaskStatus, Generation, Parameters, References, Snapshots, BrandKit, Project, StudioConfig + LocalConfig.workerUrl)
  - tests/unit/test_json_store.py : 6 passed (lecture/écriture atomique, sérialisation concurrente, absence de résidu .tmp, résilience sur écriture partielle)
  - tests/unit/test_media_store.py : 6 passed (isolation Project.storagePath, partitionnement par défaut et chronologique, suppression, sécurité anti-traversée)
  - tests/api/test_crud_routes.py : 5 passed (health check, générations avec filtres favorite/mediaType/q, favori PATCH, suppression binaire DELETE, projets avec validation de chemin, brand kits Blank/files/website, configuration local-url)
  - ruff check app tests : 0 erreur, 0 avertissement
  - psutil RSS : 47.63 Mo (< 80 Mo max)
  ```


## 2026-10-27 — PR #29, corrections documentaires

Périmètre : docs et libellés SVG ; aucun code runtime modifié. Aucun scénario de code supplémentaire introduit.

### `PYTHONPATH=. /home/vercel-sandbox/runtime/venv/bin/python /tmp/pr29-validate-docs.py`

```text
Documentation checks passed: 5 JSON blocks, current request/config schemas, 14 UML types, SVG XML, local links, statuses, ports and tokens.
```

### `python -m py_compile .github/scripts/*.py && ruff check .`

```text
All checks passed!
```

### `python -m pytest tests/ -q`

```text
........................................................................ [ 72%]
...........................                                              [100%]
99 passed in 9.18s
```

### `npm --prefix frontend run typecheck`

```text
npm error Missing script: "typecheck"
npm error
npm error To see a list of scripts, run:
npm error   npm run
npm error A complete log of this run can be found in: /home/vercel-sandbox/.npm/_logs/2026-10-27T16_16_11_469Z-debug-0.log
```

### `npm --prefix frontend run build`

```text

> jeremie-ai-studio-frontend@0.1.0 build
> tsc && vite build

vite v6.4.5 building for production...
transforming...
✓ 1666 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.81 kB │ gzip:   0.45 kB
dist/assets/index-B7FgmD5i.css   44.34 kB │ gzip:   7.63 kB
dist/assets/index-FJ2Dz8uL.js   350.06 kB │ gzip: 103.80 kB
✓ built in 3.46s
```

### `npm --prefix frontend test -- --run`

```text

> jeremie-ai-studio-frontend@0.1.0 test
> vitest --run


 RUN  v4.1.12 /home/vercel-sandbox/workspace/repos/github.com/personnal-agent/jeremie-ai-studio/frontend


 Test Files  9 passed (9)
      Tests  74 passed (74)
   Start at  16:16:21
   Duration  6.14s (transform 931ms, setup 938ms, import 3.36s, tests 3.83s, environment 6.78s)

```

### `PATH=/home/vercel-sandbox/runtime/venv/bin:$PATH .githooks/pre-push`

```text
[0;34m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m
[0;34m🚀 PRE-PUSH — Validation Globale, Secrets Historique & Tests Unitaires[0m
[0;34m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m

[0;34m[1/3] Détection de secrets sur l'historique complet (gitleaks)...[0m
[0;34m🔍 gitleaks 8.30.1 — historique du dépôt...[0m
4:17PM INF 67 commits scanned.
4:17PM INF scanned ~2400593 bytes (2.40 MB) in 457ms
4:17PM INF no leaks found
[0;32m✅ Aucun secret détecté[0m

[0;34m[2/3] Tests unitaires (timeout : 5 minutes)...[0m
[0;34m🧪 Recherche et exécution des suites de tests unitaires...[0m
[0;34m  Exécution des tests Python (pytest)...[0m
........................................................................ [ 72%]
...........................                                              [100%]
99 passed in 6.36s
[0;32m  ✓ Tests Python validés.[0m
[0;34m  Exécution des tests Frontend (npm test)...[0m

> jeremie-ai-studio-frontend@0.1.0 test
> vitest --run


 RUN  v4.1.12 /home/vercel-sandbox/workspace/repos/github.com/personnal-agent/jeremie-ai-studio/frontend


 Test Files  9 passed (9)
      Tests  74 passed (74)
   Start at  16:17:24
   Duration  6.11s (transform 978ms, setup 1.33s, import 3.39s, tests 3.93s, environment 6.84s)

[0;32m  ✓ Tests Frontend validés.[0m

[0;34m[3/3] Quality Gate intégrale (dépôt entier)...[0m
[0;34m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m
[0;34m🛡️  QUALITY GATE — Périmètre : full[0m
[0;34m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m
[0;34m[1/5] Vérification de sécurité (fichiers sensibles, secrets et configs)...[0m
[0;34m[1b/5] Scan gitleaks de l'index...[0m
[0;34m🔍 gitleaks 8.30.1 — index stagé...[0m
4:17PM INF 0 commits scanned.
4:17PM INF scanned ~0 bytes (0) in 244ms
4:17PM INF no leaks found
[0;32m✅ Aucun secret détecté[0m
[0;34m[2/5] Validation Backend Python...[0m
  Fichiers Python ciblés :
   • .github/scripts/verify_workflows.py
   • app/__init__.py
   • app/api/__init__.py
   • app/api/routes_config.py
   • app/api/routes_crud.py
   • app/api/routes_generation.py
   • app/api/routes_llm_proxy.py
   • app/api/routes_models.py
   • app/local_worker/model_swapper.py
   • app/local_worker/server.py
   • app/config.py
   • app/main.py
   • app/models/__init__.py
   • app/models/domain.py
   • app/services/__init__.py
   • app/services/brand_compiler.py
   • app/services/brand_extractor.py
   • app/services/task_orchestrator.py
   • app/services/worker_gateway.py
   • app/storage/__init__.py
   • app/storage/json_store.py
   • app/storage/media_store.py
   • tests/__init__.py
   • tests/api/__init__.py
   • tests/api/test_local_worker_api.py
   • tests/api/test_crud_routes.py
   • tests/api/test_execution_mode.py
   • tests/api/test_generation_sse.py
   • tests/api/test_health_and_models.py
   • tests/api/test_llm_proxy.py
   • tests/e2e/__init__.py
   • tests/e2e/test_full_pipeline.py
   • tests/e2e/test_memory_footprint.py
   • tests/unit/__init__.py
   • tests/unit/test_brand_compiler.py
   • tests/unit/test_json_store.py
   • tests/unit/test_media_store.py
   • tests/unit/test_model_swapper.py
   • tests/unit/test_models.py
   • tests/unit/test_notebook_structure.py
   • tests/unit/test_task_orchestrator.py
   • tests/unit/test_worker_gateway.py
  Exécution de Ruff...
All checks passed!
[0;32m  ✓ Contrôles Python validés.[0m
[0;34m[3/5] Validation Frontend TypeScript/React...[0m
  Fichiers Frontend ciblés :
   • frontend/.eslintrc.cjs
   • frontend/postcss.config.js
   • frontend/src/App.tsx
   • frontend/src/__tests__/api_client.test.ts
   • frontend/src/__tests__/app.test.tsx
   • frontend/src/__tests__/brand_kit.test.tsx
   • frontend/src/__tests__/dock_capabilities.test.tsx
   • frontend/src/__tests__/gallery.test.tsx
   • frontend/src/__tests__/header_projects.test.tsx
   • frontend/src/__tests__/llm_mode.test.tsx
   • frontend/src/__tests__/media_modal.test.tsx
   • frontend/src/__tests__/video_subsumption.test.tsx
   • frontend/src/components/brand-kit/BrandKitCreateModal.tsx
   • frontend/src/components/brand-kit/BrandKitHoverCard.tsx
   • frontend/src/components/brand-kit/BrandKitInspectorModal.tsx
   • frontend/src/components/brand-kit/BrandKitSelectorPopover.tsx
   • frontend/src/components/brand-kit/PromptEditorWithChip.tsx
   • frontend/src/components/dock/FloatingPromptDock.tsx
   • frontend/src/components/dock/LlmChatView.tsx
   • frontend/src/components/dock/ParameterRegistry.tsx
   • frontend/src/components/dock/conditioning/ConditioningTray.tsx
   • frontend/src/components/dock/conditioning/ReferenceSlot.tsx
   • frontend/src/components/dock/controls/AspectRatioPill.tsx
   • frontend/src/components/dock/controls/BatchCountPill.tsx
   • frontend/src/components/dock/controls/DurationControlPill.tsx
   • frontend/src/components/dock/controls/EnhancePromptPill.tsx
   • frontend/src/components/dock/controls/FineSettingsPopover.tsx
   • frontend/src/components/dock/controls/ModelSelectorPopover.tsx
   • frontend/src/components/dock/controls/NativeAudioPill.tsx
   • frontend/src/components/dock/controls/ResolutionPill.tsx
   • frontend/src/components/dock/controls/SeedControlPill.tsx
   • frontend/src/components/dock/controls/TalkingStylePill.tsx
   • frontend/src/components/dock/controls/UpscaleFrameRatePill.tsx
   • frontend/src/components/dock/controls/UpscaleQualityPill.tsx
   • frontend/src/components/dock/controls/UpscaleScalePill.tsx
   • frontend/src/components/gallery/MediaCard.tsx
   • frontend/src/components/gallery/MediaGallery.tsx
   • frontend/src/components/gallery/MediaPlayerModal.tsx
   • frontend/src/components/gallery/SearchAndFilterBar.tsx
   • frontend/src/components/gallery/TaskProgressCard.tsx
   • frontend/src/components/header/AskHelpDrawer.tsx
   • frontend/src/components/header/FavoriteFilterToggle.tsx
   • frontend/src/components/header/NotificationsPopover.tsx
   • frontend/src/components/header/ProjectsDrawer.tsx
   • frontend/src/components/header/TopNavBar.tsx
   • frontend/src/components/header/WorkerStatusAvatar.tsx
   • frontend/src/main.tsx
   • frontend/src/services/apiClient.ts
   • frontend/src/setupTests.ts
   • frontend/src/types/studio.ts
   • frontend/tailwind.config.js
   • frontend/vite.config.ts
  Audit des dépendances de production (npm audit high/critical)...
found 0 vulnerabilities
  Compilation TypeScript stricte (npx tsc --noEmit)...
  Analyse d'architecture et cycles de dépendances (dependency-cruiser)...

✔ no dependency violations found (57 modules, 203 dependencies cruised)

  Exécution du linter Frontend (zéro warning toléré)...

> jeremie-ai-studio-frontend@0.1.0 lint
> eslint src/ --max-warnings=0

[0;32m  ✓ Contrôles Frontend validés.[0m
[0;34m[4/5] Scan SAST sécurité (Semgrep)...[0m
Downloading pydantic-core (2.1MiB)
Downloading cryptography (4.5MiB)
Downloading pygments (1.2MiB)
Downloading semgrep (68.5MiB)
 Downloaded pygments
 Downloaded pydantic-core
 Downloaded cryptography
 Downloaded semgrep
Installed 66 packages in 257ms
[0;32m  ✓ Scan SAST Semgrep validé (0 vulnérabilité).[0m
[0;34m[5/5] Validation des invariants d'architecture et workflows...[0m
[0;32m  ✓ Invariants des workflows GitHub validés.[0m
[0;32m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m
[0;32m✅ Quality Gate passée avec succès (full).[0m
[0;32m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m

[0;32m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m
[0;32m✅ Pré-push validé (gitleaks history + tests + Quality Gate full). Envoi vers origin autorisé.[0m
[0;32m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m
```

Le script typecheck est absent ; couverture équivalente par tsc dans le build et tsc --noEmit dans le hook. Premier pre-push bloqué par gitleaks absent, puis installation vérifiée par SHA-256 et succès du hook complet. Revue locale initiale : neuf retours (un majeur, huit mineurs, dont trois répétitions de sujets), corrigés ; passe finale en attente. Inspection SVG via Chromium cloud, labels ports/états lisibles. Les tests antérieurs du backlog restent historiques et ne sont pas requalifiés par cette exécution.

### Instructions agents approuvées par l’utilisateur

Patch AGENTS.md et CLAUDE.md appliqué après accord explicite dans cette session.
```text
Agent guidance checks passed: AGENTS.md and CLAUDE.md identical; v3 references, UI registry, TPU memory contract and local links valid.
```
Revue indépendante ciblée en lecture seule : zéro finding résiduel. Références/précédence v3, registre UI six pôles et séquence TPU conformes ; aucune modification par le reviewer.

### Revue locale finale et corrections documentaires

CodeRabbit passe 1 : 9 remarques (1 majeure, 8 mineures, trois répétitions de sujets), traitées.
CodeRabbit passe 2 : 4 remarques mineures, traitées. Événement terminal observé :
```text
{"type":"complete","status":"review_completed","findings":4,"outcome":"completed","message":"Review completed"}
```
Revue ciblée des quatre derniers sujets : deux formulations normatives résiduelles dans README02 repérées puis retirées. Aucune passe CodeRabbit ultérieure à zéro finding n’est revendiquée.

Dernière commande : `PYTHONPATH=. /home/vercel-sandbox/runtime/venv/bin/python /home/vercel-sandbox/workspace/workspace-context/pr29-validate-docs.py` (exit 0).
```text
Documentation checks passed: 6 JSON blocks, current request/config schemas, 14 UML types, SVG XML, local links, statuses, ports and tokens.
Final review fixes passed: academic citations removed, 7 engineering rules retained, effective health URLs and current handoff verified.
```

`git diff --check` : sortie vide, exit 0. Application/tests/dépendances inchangés depuis le pre-push intégral vert ; résultats réutilisés. Aucun commit, push ni thread distant résolu.

### Corrections de la revue imposée par le hook

La tentative historique `npm --prefix frontend run typecheck` ci-dessus reste en échec observé (script absent). Les deux guides agents documentent maintenant la commande supportée, exécutée depuis la racine :
```sh
(cd frontend && npx tsc --noEmit)
```
Sortie stdout/stderr vide, exit 0. Les guides sont identiques et distinguent le worker manuel actuel des capacités OAuth/TPU/LRU cibles, ainsi que le téléchargement en mémoire actuel du streaming incrémental futur. Validation documentaire et `git diff --check` : exit 0. Suites applicatives/build/gate réutilisés, leurs entrées sont inchangées.

CodeRabbit passe 3 : événement terminal `review_completed`, 6 remarques mineures sur quatre sujets (deux doublons). Toutes traitées et vérifiées ; passe de confirmation lancée après terminaison.

CodeRabbit passe 4 : terminal `review_completed`, 5 remarques (1 majeure et 4 mineures, dont un doublon). Contrat `resource_v3` de `.hilo/index.sqlite` rétabli dans le plan, DoD avec URL effectives et test distinct des défauts, compte des passes harmonisé, première preuve 5 JSON explicitement historique. Toutes traitées.

Dernière validation documentaire : exit 0, six JSON. Assertions supplémentaires :
```text
Canonical SQLite index and effective endpoint DoD assertions passed.
```
`git diff --check` : exit 0, sortie vide.

### Clôture des revues locales

Cinq passes CodeRabbit terminées : 9, 4, 6, 5 puis 3 remarques (doublons inclus), toutes traitées. Dernière passe : trois mineures, vérifiées par assertions ciblées ; aucune nouvelle passe CLI à zéro finding revendiquée.
Passe 5 : RG-01 inclut config.json, description des trois moteurs qualifiée comme cible, références du socle conservées avec les cibles dans le registre agents. Commande exécutée (exit 0) :
`/home/vercel-sandbox/runtime/venv/bin/python /home/vercel-sandbox/workspace/workspace-context/pr29-validate-final.py`
```text
Final review checks passed: identical agent guides, baseline references, target capabilities, supported typecheck, config persistence, canonical SQLite index and effective endpoint DoD.
```
Dernier validateur documentaire : six JSON, schémas actuels, XML/liens/états/ports/tokens, sept règles conservées ; exit 0. Aucun commit/push effectué.


## Nouvelle revue distante de la PR #29 — 2026-10-27 après e985ef5

Premier lot publié au commit `e985ef5f5db3375b71761c67f1be4c966d3fb612` après autorisation explicite ; sixième passe locale zéro finding, CI distante ensuite verte. Le nouveau retour distant 5671529062 contient cinq remarques directes, un nitpick et un complément : Auth séparé et cycle de vie explicite, quatre sondes dont Local Service, coordinateur FastAPI unique / Gateway écrivain SQLite unique, publication no-replace avec preuve de propriété, dépendances externes de validation, prérequis local et inventaire handoff.

Revue indépendante en lecture seule : incohérence temporaire conservé/supprimé et état incertain après timeout SQLite repérés et corrigés ; aucune modification par le reviewer. Sources local officielles vérifiées via HTTPS (outil web indisponible 401), scope/allowlist/eligible/proxy-token confirmés. Les deux anciens fils Local/formats restent des limites runtime, non déclarées implémentées.

Commandes exécutées depuis la racine (exit 0) :
`PYTHONPATH=. /home/vercel-sandbox/runtime/venv/bin/python /home/vercel-sandbox/workspace/workspace-context/pr29-validate-docs.py`
```text
Documentation checks passed: 6 JSON blocks, current request/config schemas, 14 UML types, SVG XML, local links, statuses, ports and tokens.
Final review fixes passed: academic citations removed, 7 engineering rules retained, effective health URLs and current handoff verified.
```
`/home/vercel-sandbox/runtime/venv/bin/python /home/vercel-sandbox/workspace/workspace-context/pr29-validate-followup.py`
```text
Follow-up documentation checks passed: Auth lifecycle, four readiness probes, publication owner/no-replace/recovery, local prerequisites, portable handoff warning; 104 application/gate inputs unchanged.
```
`git diff --check` : sortie vide, exit 0. Les 99 tests backend, 74 frontend, build et gate du premier lot sont réutilisés après contrôle des empreintes inchangées. Le hook obligatoire sera exécuté normalement lors du push. Les scripts et logs `workspace-context/` sont externes à ce dépôt et absents d’un checkout indépendant.

Prochaine étape : revue CodeRabbit du nouveau diff, puis publication autorisée. Les événements terminaux et résultats de livraison seront conservés dans le registre externe de validation pour garder le patch effectivement relu inchangé.


### Revue locale du nouveau lot

La première session CodeRabbit a été interrompue par la reprise d’environnement, sans résultat terminal observé. La session relancée a terminé `review_completed`, exit 0, trois remarques (deux majeures, une mineure) : attendre la fin de l’opération local et ses erreurs, définir le prérequis de durabilité Windows, synchroniser l’index GCC de publication. Toutes corrigées. Les sources officielles operations.get/wait ont été consultées ; aucune garantie Windows actuellement implémentée ou testée n’est revendiquée.

Après corrections, les deux commandes documentaires ci-dessus ont été réexécutées : mêmes sorties, exit 0 ; `git diff --check` sortie vide, exit 0. Les assertions vérifient aussi Operation.done/error et le blocage de publication durable avant validation de l’adaptateur Windows. Passe de confirmation sélectionnée ; résultat terminal puis livraison seront enregistrés dans le registre externe `workspace-context/validation-record.md` et les logs associés sans modifier le patch relu.


### Résultat de la passe de confirmation

CodeRabbit : terminal `review_completed`, exit 0, neuf remarques mineures. Une précision valide corrigée : repli local manuel uniquement si URL/secret effectif déjà configurés et worker joignable ; sinon Local déjà configuré/joignable, ou état Configuration requise. Huit suggestions d’espacement non reproduites : aucun blanc répété dans les 28 lignes source citées, indentation Markdown préservée.

Commande : `/home/vercel-sandbox/runtime/venv/bin/python /home/vercel-sandbox/workspace/workspace-context/pr29-check-review-spacing.py`, exit 0 :
```text
Review spacing check passed: no repeated whitespace in 28 cited source lines (Markdown indentation preserved).
```
Les deux validateurs documentaires ont été réexécutés après correction, mêmes sorties, exit 0. `git diff --check` : sortie vide, exit 0. Bilan du nouveau lot : première session interrompue sans résultat, puis 3 remarques (2 majeures/1 mineure) corrigées, puis 9 mineures (1 corrigée/8 non reproduites). Aucune passe zéro finding revendiquée pour ce lot. Livraison autorisée sur la même PR ; preuve de publication et nouveaux résultats des hooks dans le registre externe.


## 2026-11-12 — Refonte UI façon Google Flow (Thème Sombre/Clair, Accueil Projets, Dock Progressif, Caméra, Ingrédients & Assistant)

- **Date**: 2026-11-12
- **Target**: `app/api/routes_crud.py`, `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/hooks/useTheme.ts`, `frontend/src/components/projects/ProjectsHome.tsx`, `frontend/src/components/dock/controls/CameraMotionPill.tsx`, `frontend/src/components/studio/StudioSidePanel.tsx`, `frontend/src/components/header/TopNavBar.tsx`, `frontend/src/components/dock/FloatingPromptDock.tsx`, `frontend/src/components/gallery/MediaCard.tsx`, `frontend/src/App.tsx`, `frontend/src/__tests__/flow_ui_refonte.test.tsx`
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  $ python3 -m py_compile .github/scripts/*.py && /home/instructeur/.venvs/jeremie-ai-studio/bin/ruff check .
  All checks passed!

  $ (cd frontend && npx tsc --noEmit)
  (0 errors)

  $ (cd frontend && npx eslint --max-warnings=0 src/)
  (0 errors, 0 warnings)

  $ npx --prefix frontend depcruise frontend/src --config .dependency-cruiser.cjs
  ✔ no dependency violations found (88 modules, 317 dependencies cruised)

  $ /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q
  180 passed in 38.21s

  $ npm --prefix frontend test -- --run
  Test Files  19 passed (19)
       Tests  133 passed (133)
  ```

### Run: 2026-11-13 — Lots 1 & 2 Refonte Google Flow + Validation complète pre-push
- **Date**: 2026-11-13
- **Target**: Lots 1 & 2 (`App.tsx`, `TopNavBar.tsx`, `CharactersModal.tsx`, `characterArchetypes.ts`, `FlowCharactersView.tsx`, `FlowNavRail.tsx`, `FlowAddMenu.tsx`, `FloatingPromptDock.tsx`, `PromptEditorWithChip.tsx`, `MediaGallery.tsx`, `SearchAndFilterBar.tsx`, `index.html`, `index.css`, tests Vitest associés)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  $ PATH="/home/instructeur/.venvs/jeremie-ai-studio/bin:$PATH" .githooks/pre-push
  [1/3] gitleaks 8.24.0 — 91 commits scanned, no leaks found
  [2/3] pytest : 180 passed in 34.68s
        vitest : Test Files  20 passed (20), Tests  138 passed (138)
  [3/3] QUALITY_GATE_SCOPE=full .githooks/pre-commit :
        All checks passed! (py_compile + ruff)
        npm audit high/critical (--omit=dev) : found 0 vulnerabilities
        npx tsc --noEmit : 0 error
        dependency-cruiser : ✔ no dependency violations found (93 modules, 341 dependencies cruised)
        eslint src/ --max-warnings=0 : 0 error, 0 warning
        Semgrep SAST : ✓ Scan SAST Semgrep validé (0 vulnérabilité).
        verify_workflows.py : ✓ Invariants des workflows GitHub validés.
  ✅ Pré-push validé (gitleaks history + tests + Quality Gate full). Envoi vers origin autorisé.

  Vérification navigateur (http://127.0.0.1:5173) :
  - Accueil Projets isolé sans dock ni rail ; espace projet avec FlowNavRail (224px / 68px), FlowAddMenu 3 colonnes, FlowCharactersView (6 archétypes + fallback SVG sans image brisée) et SearchAndFilterBar sans emoji en thème sombre sémantique.
  - Contrôle visuel final sur capture (final_step_33.png) : bouton Submit entièrement cadré dans FloatingPromptDock à 1920x1200 et 1024x768, 0 erreur JS console.
  ```

### Run: 2026-11-13 — Correctifs revue locale (`code-reviewer` + `react-reviewer`)
- **Date**: 2026-11-13
- **Target**: `app/models/domain.py`, `app/services/task_orchestrator.py`, `tests/unit/test_task_orchestrator.py`, `frontend/index.html`, `frontend/src/index.css`, `frontend/src/hooks/useTheme.ts`, `frontend/src/services/apiClient.ts`, `frontend/src/App.tsx`, `frontend/src/components/characters/characterArchetypes.ts`, `frontend/src/components/characters/CharactersModal.tsx`, `frontend/src/components/characters/FlowCharactersView.tsx`, `frontend/src/components/dock/FloatingPromptDock.tsx`, `frontend/src/components/dock/DockSettingsPopover.tsx`, `frontend/src/components/dock/MinimizedDockBar.tsx`, `frontend/src/components/dock/dockMediaHelpers.ts`, `frontend/src/components/dock/FlowAddMenu.tsx`, `frontend/src/components/dock/EngineSelectorPill.tsx`, `frontend/src/components/dock/controls/*.tsx`, `frontend/src/components/gallery/*.tsx`, `frontend/src/components/projects/ProjectsHome.tsx`, `frontend/src/components/studio/*.tsx`, `frontend/src/components/header/TopNavBar.tsx`, `frontend/src/components/brand-kit/PromptEditorWithChip.tsx`, `frontend/src/components/agents/AgentsWorkspaceView.tsx`, `frontend/src/__tests__/dock_capabilities.test.tsx`, `frontend/src/__tests__/flow_ui_refonte.test.tsx`, `frontend/src/__tests__/flow_lot2.test.tsx`
- **Status**: PASSED
- **Output / Evidence**:
  - `pytest` : `181 passed` (inclut `test_submit_generation_compiles_camera_motion_for_video`)
  - `vitest --run` : `Test Files  20 passed (20)`, `Tests  140 passed (140)` (inclut `resolveCharacterSheetSrc` XSS/backslash/slash et `MediaCard` `<article>` + `<button>`)
  - Scan emojis `frontend/src/**/*.tsx` : `0 emojis found in frontend/src components`
  - `wc -l frontend/src/components/dock/FloatingPromptDock.tsx` : `786` (< 800)
  - Validation complète `.githooks/pre-push` exécutée juste après cette mise à jour.

### Run: 2026-11-13 — Chaîne de livraison en 5 PRs atomiques (PR #12 à PR #16)
- **Date**: 2026-11-13
- **Target**: Découpage strict ≤ 2000 LoC et validation isolée par worktree + `.githooks/pre-push` + GitHub Actions CI :
  - PR #12 (`feat/backend-rebrand-camera-motion`, `873ab4f` -> `main`, `1,694` LoC) — **MERGED** (`8f61381`, release `v1.1.0`)
  - PR #13 (`feat/electron-theme-and-gallery`, `fe1409b` -> `main`, `1,652` LoC)
  - PR #14 (`feat/flow-characters-and-dock-helpers`, `dd7c101` -> `feat/electron-theme-and-gallery`, `1,938` LoC)
  - PR #15 (`feat/flow-dock-redesign`, `ce890a5` -> `feat/flow-characters-and-dock-helpers`, `1,782` LoC)
  - PR #16 (`feat/flow-app-shell-and-tests`, `e61436f` -> `feat/flow-dock-redesign`, `1,884` LoC)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  PR #16 worktree isolé (e61436f) :
  - tsc --noEmit : 0 error
  - eslint src/ --max-warnings=0 : 0 error, 0 warning
  - vitest run : Test Files  20 passed (20), Tests  143 passed (143)

  PR #16 .githooks/pre-push (e61436f) :
  - gitleaks 8.24.0 : 96 commits scanned, no leaks found
  - pytest : 180 passed in 24.53s
  - vitest --run : 20 files / 143 passed
  - dependency-cruiser : no dependency violations found (97 modules, 368 dependencies cruised)
  - eslint src/ --max-warnings=0 : 0 warning
  - Semgrep SAST : 0 vulnérabilité
  - verify_workflows.py : OK
  ```

### Run: 2026-11-13 — Validation post-fusion complète sur `main` (`f977c6f`)
- **Date**: 2026-11-13
- **Target**: `main` après fusion complète des PRs #12, #13, #17, #18, #19, #20 et #21
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  $ python3 -m py_compile .github/scripts/*.py && ruff check .
  All checks passed!

  $ (cd frontend && npx tsc --noEmit && npx eslint src/ --max-warnings=0)
  (0 error, 0 warning)

  $ pytest tests/ -q
  187 passed in 28.15s

  $ npm --prefix frontend test -- --run
  Test Files  20 passed (20)
       Tests  143 passed (143)
    Duration  37.55s
  ```

### Run: 2026-11-13 — Correctif vidéo MiniMax H3 25 steps (PR #23, `120f90c` -> `main` `e54e2ed`)
- **Date**: 2026-11-13
- **Target**: `app/local_worker/server.py`, `frontend/src/components/dock/dockMediaHelpers.ts`, `frontend/src/components/dock/controls/FineSettingsPopover.tsx`, `frontend/src/components/dock/ParameterRegistry.tsx`, `tests/unit/test_minimax_video_steps.py`, `frontend/src/__tests__/dock_capabilities.test.tsx`, `frontend/src/__tests__/prompt_dock_google_flow.test.tsx`
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  $ python3 -m py_compile .github/scripts/*.py && /home/instructeur/.venvs/jeremie-ai-studio/bin/ruff check . && (cd frontend && npx tsc --noEmit && npx eslint src/ --max-warnings=0)
  All checks passed!

  $ /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q
  210 passed in 28.87s

  $ npm --prefix frontend test -- --run
  Test Files  20 passed (20)
       Tests  145 passed (145)
    Duration  38.72s

  CI GitHub PR #23 (commit 120f90c) :
  - Backend Quality Gate (Python) : success
  - Frontend Quality Gate (Node.js) : success
  - Validate title, commits and protected paths : success
  - Workflow & Security Hygiene : success
  - Verify action pins and workflow invariants : success
  - Apply pull request labels : success
  - CodeRabbit : success (0 commentaire actionnable)
  - Note repo : Review dependency changes & CodeQL upload échouent uniquement car Dependency graph / Code scanning ne sont pas activés sur le dépôt.
  ```

### Suite Fluidité Vidéo 48 fps, Audio Natif MiniMax H3, Remix Non Destructeur & Passerelle NoctQ V4 -> Wan 2.2 I2V (`fix/video-fluidity-wan-t2i-bridge`, 2026-11-13)

- **Couverture ajoutée** (`tests/unit/test_wan_t2i_and_video_fluidity.py`, `frontend/src/__tests__/dock_capabilities.test.tsx`, `frontend/src/__tests__/prompt_dock_google_flow.test.tsx`) :
  - Paramétrage `parse_frame_rate` / `resolve_target_fps` (défaut `48fps`, bornage `<= 60fps`, désactivation via `'Same as source'` / `'source'` / `'native'` / `'off'` / `'0'`).
  - Règles `task_kind` (`should_weave_audio`, `model_has_native_audio`, `is_video_task`) : préservation de l'audio stéréo natif MiniMax H3 hors dialogues cités TTS et maintien de l'audio natif même si le TTS externe échoue (`native_audio_preserved`).
  - Pipeline FFmpeg réel bout-en-bout (`test_ffmpeg_interpolate_concat_and_no_frame_truncation`, `test_silent_wan_pipeline_concat_weave_audio_and_interpolate_48fps`) : concaténation de clips, mix audio sans troncature ni blocage `apad`, interpolation optique `48fps` sur source `16fps` muette (`>= 88` frames, `duration >= 1.85 s`, audio conservé).
  - Cas d'erreur, timeouts et annulation coopérative (`run_subprocess_cancellable`) : `configure_wan22_graph` exigeant `start_image_filename`, échec propre si `NoctQ_V4_api.json` est absent sans soumission Wan non conditionnée, kill effectif du sous-processus sur timeout et `cancel_event`, annulation worker multi-chunks.
  - Intégration Dock / Remix : `DEFAULT_PARAMS.frameRate === '48fps'`, `mergeRemixParameters` ignorant `null`/`undefined` (conservation de `steps: 25`), sélection `'Same as source'` (`Natif`) et `'60fps'` dans `FineSettingsPopover`.
- **Résultats exécutés après les derniers correctifs de revue** :
  - `/home/instructeur/.venvs/jeremie-ai-studio/bin/python -m py_compile ... && /home/instructeur/.venvs/jeremie-ai-studio/bin/ruff check .` → `All checks passed!`
  - `/home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q` → `236 passed, 1 warning in 45.53s`
  - `(cd frontend && npx tsc --noEmit && npx eslint . --max-warnings=0)` → exit `0` (`0` erreur, `0` warning)
  - `npm --prefix frontend test -- --run` → `Test Files 20 passed (20)`, `Tests 147 passed (147)` in `43.23s`
  - `./frontend/node_modules/.bin/depcruise frontend/src --config .dependency-cruiser.cjs` → `✔ no dependency violations found (97 modules, 369 dependencies cruised)`
  - `npm run build:frontend` → `✓ built in 21.19s` (`frontend/dist`)

### Correctifs Post-Essai Live & Durcissement Sécurité (`fix/video-fluidity-wan-t2i-bridge`, 2026-11-14)

- **Couverture ajoutée** (`tests/unit/test_wan_t2i_and_video_fluidity.py`, `frontend/src/__tests__/dock_capabilities.test.tsx`, `frontend/src/__tests__/prompt_dock_google_flow.test.tsx`) :
  - `test_completed_segments_staging_persists_to_media_store_and_serves_http` : reproduction du chemin local `data/worker_staging/...` sur multi-plans (`idx == 1` et `idx == 2`) avec `MediaFileStore64k` (streaming 64 Kio + journal commit/suppression staging), vérification que `filePath` atterrit dans `outputs/` pour chaque plan, que `Plan 1/2` corrige `parameters.duration` à `"5s"` et que `GET /api/generations/{id}/file` répond `200 OK` sur tous les plans.
  - `test_wan_fixed_duration_ignores_stale_remix_chaining_while_explicit_script_chains` : purge d'un `chaining=True` / `scriptPlan` hérité d'un Remix sur durée fixe `"10s"`, chaînage conservé sur script explicite (`Plan 1: ... Plan 2: ...`), et non-activation de `StoryDirector` sur une requête `type="image"` même avec liste numérotée + `duration="auto"`.
  - `test_orchestrator_rejects_untrusted_segment_paths_and_incomplete_sequences` : rejet d'un chemin local hors racine autorisée (`.env`), repli download et passage propre à `failed` sans carte `COMPLETED` ni `filePath=None` sur séquence incomplète (`1/2`).
  - `test_worker_fails_explicitly_without_wan22_files_and_clamps_nonfinite_duration` : échec explicite si les poids Wan 2.2 sont absents et bornage `math.isfinite` sur `"inf"`.
  - `dock_capabilities.test.tsx` & `prompt_dock_google_flow.test.tsx` : suppression de `chaining`/`scriptPlan`/`characterAnchors` par `mergeRemixParameters` et réinitialisation de `startFrame`/`imageRefs` au Remix d'une génération T2V.
- **Résultats exécutés après les derniers correctifs** :
  - `/home/instructeur/.venvs/jeremie-ai-studio/bin/python -m py_compile .github/scripts/*.py app/services/task_orchestrator.py app/local_worker/server.py tests/unit/test_wan_t2i_and_video_fluidity.py && /home/instructeur/.venvs/jeremie-ai-studio/bin/ruff check .` → `All checks passed!`
  - `/home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q` → `240 passed, 1 warning in 45.91s`
  - `(cd frontend && npx tsc --noEmit && npx eslint . --max-warnings=0)` → exit `0`
  - `npm --prefix frontend test -- --run` → `Test Files 20 passed (20)`, `Tests 148 passed (148)` in `45.80s`
- `./frontend/node_modules/.bin/depcruise frontend/src --config .dependency-cruiser.cjs` → `✔ no dependency violations found (97 modules, 369 dependencies cruised)`
  - `npm run build:frontend` → `✓ built in 21.48s` (`dist/assets/index-Dtpm6YzZ.js`)

### Run: 2026-11-14 — Tests E2E Réels depuis l'interface Live (`http://127.0.0.1:8000/`, GPU RTX 5000 Ada)
- **Date**: 2026-11-14
- **Target**: Validation bout-en-bout UI réelle via Chrome headless + Playwright `1.64.1` et contrôle `ffprobe.exe` / `ffmpeg.exe volumedetect`
- **Status**: PARTIAL (fonctionnalités principales validées, 2 défauts visuels/UI découverts)
- **Output / Evidence**:
  ```text
  1. MiniMax H3 5s (48fps, 25 steps, Agent OFF, sans dialogue) -> gen_8d525b056b (290s)
     - Modale : 864x480, 5.167s, readyState=4, paused=false, webkitAudioDecodedByteCount=44287, webkitVideoDecodedByteCount=1347498
     - ffprobe : h264 48/1 fps (245 frames, 5.104s), audio aac stéréo 32000 Hz (mean=-36.4 dB, max=-15.1 dB)
  2. Réutiliser (Remix) sur gen_8d525b056b -> prompt restauré, refSlotsCount=0, Steps=25 et 48fps préservés
  3. Wan 2.2 5s sans image de départ (Agent OFF) -> gen_5e2a3d6285 (171s)
     - Modale : 832x480, 5.035s, voiture de sport réaliste (aucun bruit en damier), webkitVideoDecodedByteCount=541387
     - ffprobe : h264 48/1 fps (238 frames, 4.958s), audio aac mono 24000 Hz
  4. Wan 2.2 10s chaîné sans image de départ (Agent OFF) -> gen_15681cc74e (283s)
     - Modale : 832x480, 10.112s, renard roux réaliste dans la neige, webkitVideoDecodedByteCount=2911910
     - ffprobe : h264 48/1 fps (481 frames, 10.021s), audio aac mono 24000 Hz
  5. Wan 2.2 Auto (Scénarisé) + Agent ON -> gen_97b149731e (Plan 1/2) & gen_97b149731e_p02 (Plan 2/2) (292s)
     - Aucun 404 sur /api/generations/*/file, 2 vidéos 832x480 48/1 fps lisibles en modale
  - Défauts découverts :
    [BUG-E2E-01] Plan 1/2 (gen_97b149731e) incruste en blanc le texte "[Active Agent Directives: - Éclairage volumétrique doux: ...]" dans l'image NoctQ V4.
    [BUG-E2E-02] Les cartes vidéo nouvellement créées restent noires dans MediaCard (poster=.mp4 + preload="none") et ProjectsHome tombe en repli "Projet prêt" tant que thumbnailPath est null (+ 404 /vite.svg).
  ```

### Run: 2026-11-14 — Validation complète & E2E Live Post-Correctifs (`BUG-E2E-01` / `BUG-E2E-02` / `code-reviewer APPROVED`)
- **Date**: 2026-11-14
- **Target**: Suite statique/unitaire complète + vérification en conditions réelles sur `http://127.0.0.1:8000/` (`jeremie-worker` + `jeremie-backend` redémarrés, bundle `frontend/dist` reconstruit)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - python3 -m py_compile .github/scripts/*.py app/services/*.py app/api/*.py app/local_worker/*.py && ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 248 passed, 1 warning in 65.02s (0:01:05)
  - cd frontend && npx tsc --noEmit && npx eslint src/ --max-warnings=0 -> exit 0
  - npm --prefix frontend test -- --run -> Test Files 20 passed (20), Tests 151 passed (151) in 45.67s
  - ./frontend/node_modules/.bin/depcruise frontend/src --config .dependency-cruiser.cjs && npm --prefix frontend run build -> ✔ no dependency violations found (97 modules, 369 dependencies cruised), ✓ built in 23.14s (dist/assets/index-Cao_1V_Q.js)
  - GET http://127.0.0.1:8000/api/generations/gen_97b149731e/thumbnail -> 200 OK (image/jpeg, 640x370, x-content-type-options: nosniff)
  - Live UI E2E (Playwright + GPU RTX 5000 Ada) :
    - ProjectsHome -> miniature /api/generations/gen_97b149731e/thumbnail (640x370, complete=true, zéro "Projet prêt")
    - MediaCard galerie -> existingVideoPostersCount=9, anyMp4PosterBefore=false, zéro 404 /vite.svg
    - Wan 2.2 5s + Agent ON (gen_24e6dc8d38, 162s) :
      - prompt = "Plan large d'un phare isolé sur un cap rocheux battu par les vagues au crépuscule"
      - compiledPrompt = "... . Focale 35mm anamorphique, lumière naturelle tamisée"
      - cardHasRawDirectives = false, thumbnailPath présent (.mp4.thumb.jpg), poster="/api/generations/gen_24e6dc8d38/thumbnail" affiché avant ouverture de modale
      - Modale 832x480, 5.035s, readyState=4, zéro texte incrusté dans le ciel/océan
  ```


### Run: 2026-11-15 — Pipeline complet de production TikTok 9:16 & Lip Sync LatentSync 1.6 (`http://127.0.0.1:8000/`, RTX 5000 Ada)
- **Date**: 2026-11-15
- **Target**: Validation statique/unitaire complète + vérification E2E réelle sur GPU (`NoctQ Multi-Ref 9:16`, `LatentSync 1.6` portrait + TTS français, `Wan 2.2` bouche fermée, `SeedVR2` 9:16, `POST /api/generate/concat` sur flux hétérogènes)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - python3 -m py_compile ... && ruff check app/ tests/ scripts/ -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 257 passed, 1 warning in 137.52s (0:02:17)
  - frontend: npx tsc --noEmit && npx eslint src/ --max-warnings=0 && npx vitest run -> exit 0, Test Files 20 passed (20), Tests 153 passed (153)
  - ./frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src -> ✔ no dependency violations found (97 modules, 370 dependencies cruised)
  - npm run build:frontend -> ✓ built in 25.77s (dist/assets/index-iA3ArwHf.js)
  - Live E2E GPU (http://127.0.0.1:8000, non simulé) :
    1. NoctQ V4 Multi-Ref 9:16 (gen_1684e51041.png) -> 832x1248, Marcus + Stella réunis avec préservation fidèle d'identité et zéro texte incrusté.
    2. LatentSync 1.6 Portrait + Edge-TTS français (gen_bafd6b4040.mp4) -> 4.28s, h264 480x832 25/1 fps, audio aac 16000 Hz (mean=-21.1 dB, max=-5.7 dB), synchronisation labiale et clignement naturel inspectés sur frames 0.4s/1.2s/2.0s/3.0s.
    3. Wan 2.2 I2V Bouche Fermée 9:16 (gen_5275ff2063.mp4) -> 5.0625s, h264 480x832 16/1 fps, lèvres fermées vérifiées sur 1.0s/2.5s/4.0s (zéro chant parasite).
    4. SeedVR2 9:16 Video Upscale (gen_af62f8e4c4.mp4) -> 10.125s, h264 1064x1920 24/1 fps, audio aac 32000 Hz préservé (mean=-22.7 dB), zéro écrasement 16:9.
    5. POST /api/generate/concat après correctif d'homogénéité FFmpeg (gen_566eb1477b.mp4) -> assemblage 25fps/16kHz + 16fps/24kHz en 9.36s (234 frames, h264 480x832 25/1 fps, audio aac 48000 Hz stéréo 9.314s), /thumbnail 200 image/jpeg, frames 2.0s & 7.5s validées visuellement.
  ```


### Run: 2026-12-16 — Mise à niveau SOTA 2026 (`ComfyUI v0.49.1`, `RIFE v4.26`, `Z-Image-Turbo INT8`, routage multi-modèles)
- **Date**: 2026-12-16
- **Target**: Validation statique/unitaire complète + vérification GPU réelle sur RTX 5000 Ada (`RIFE v4.26`, `Z-Image-Turbo INT8` direct ComfyUI & bout-en-bout `:8000/api/generate/media`)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 268 passed, 1 warning in 130.17s (dont 8 tests SOTA 2026 dans tests/unit/test_sota_2026_upgrades.py et 18/18 test_local_worker_api.py)
  - frontend: npx tsc --noEmit && npx eslint src/ --max-warnings=0 && npx vitest run -> exit 0, Test Files 20 passed (20), Tests 155 passed (155)
  - ./frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src -> ✔ no dependency violations found (97 modules, 370 dependencies cruised)
  - Live GPU ComfyUI v0.49.1 (RTX 5000 Ada, sm_89 CUDA INT8/FP8) :
    1. RIFE v4.26 GPU Optical Flow (`RIFE_VFI_api.json` après filtrage `teacher.*`/`caltime.*`) -> clip audio 24fps->48fps en 1.63s (47 frames, audio préservé) ; clip muet 24fps->48fps en 0.50s–1.13s.
    2. Z-Image-Turbo INT8 ConvRot (`ZImageTurbo_api.json` 1344x768, 8 steps) -> 10.63s chargement à froid inclus, image architecturale nette sans artefact.
    3. Bout-en-bout Backend `:8000/api/generate/media` (`z-image-turbo`, 1024x1024) -> status=completed, PNG 1040402 octets validé visuellement puis nettoyé (`DELETE 200`).
  ```

### Run: 2026-12-16 (Poursuite) — Finition estimateur VRAM 16 Go, defaults SOTA UI, support Audio `acestep-1.5` & validation schémas ComfyUI
- **Date**: 2026-12-16
- **Target**: `app/api/routes_generation.py`, `app/services/task_orchestrator.py`, `frontend/src/App.tsx`, `FloatingPromptDock.tsx`, `ParameterRegistry.tsx`, `ModelSelectorPopover.tsx`, 9 workflows ComfyUI `_setup/*_api.json`, 41 URLs Hugging Face, services `:8000` / `:8190`.
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - python3 -m py_compile app/api/routes_generation.py app/services/task_orchestrator.py tests/unit/test_sota_2026_upgrades.py && ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 269 passed, 1 warning in 131.24s (0:02:11)
  - frontend: npx tsc --noEmit && npx eslint src/ --max-warnings=0 && npx vitest run -> exit 0, Test Files 20 passed (20), Tests 156 passed (156)
  - ./frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src -> ✔ no dependency violations found (97 modules, 370 dependencies cruised)
  - npm --prefix frontend run build -> ✓ built in 24.43s (dist/assets/index-COZJ3rqQ.js)
  - ComfyUI /object_info schema audit (http://127.0.0.1:8188/object_info) après nettoyage `format.codec` sur SaveVideo -> OK sur AceStep15, FlashVSR_Upscale, Flux2Klein9B, LTX25_I2V, LTX25_T2V, RIFE_VFI, Wan22_S2V, ZImageTurbo, SeedVR2_Video_Upscale, Wan22_I2V_LightX2V, Wan_InfiniteTalk_S2V, Flux1_Kontext_Dev_Edit.
  - Manifest HTTP HEAD audit (41 items download_sota_2026_12.py) -> 100% DONE (3 fichiers + ltx25_unet_gguf 13.04 GiB) ou HTTP 200 OK (0 erreur 401/403/404).
  - Live services : jeremie-backend active (43.1M RAM), jeremie-worker active (:8190 EnVeilleVRAMLibre 15352 MiB libre), POST :8000/api/generate/estimate ("ltx-2.5", "auto") -> numSegments=2, totalDurationSec=10.0, estimatedSecondsGpu=70, estimatedVramGb=14.2, vramTotalGb=16.0.
  - Live GPU LTX-2.5 22B Distilled E2E (`POST :8000/api/generate/media`, `gen_eacc582ba1.mp4`) :
    - Exécution 2-stage + Latent x2 + AudioVAE en 119.34s à froid (0 graph break, 0 OOM sur 16 Go VRAM) + RIFE v4.26 48fps en 11.35s.
    - ffprobe : h264 1280x704 48/1 fps (241 frames, 5.020833s, 3340043 octets), audio aac stéréo 48000 Hz (mean_volume=-19.4 dB, max_volume=-5.5 dB). Frames 1.0s & 4.0s validées visuellement, puis artefact supprimé proprement (`DELETE /api/generations/gen_eacc582ba1`).
  - Live GPU MiniMax H3 INT4-ConvRot E2E (`POST :8000/api/generate/media`, `minimax-h3` INT4, `gen_ed76efb0ca.mp4`) :
    - Bascule automatique INT8 -> INT4-ConvRot vérifiée sur `/api/models`, rendu `864x480` 8-steps + RIFE `48 fps` terminé en `120.6s`.
    - ffprobe : h264 864x480 48/1 fps (247 frames, 5.145844s, 7543565 octets), audio aac stéréo 32000 Hz (mean_volume=-21.1 dB, max_volume=-6.1 dB). Frame 2.0s validée visuellement puis artefact supprimé (`DELETE 200`).
  - Live GPU FLUX.2 [klein 9B] Q8_0 (T2I + Multi-Ref Edit) & NoctQ V4 Turbo 8-step E2E (`POST :8000/api/generate/media`) :
    - `flux-2-klein-9b` T2I (0 ref, 4 steps, `gen_6e632a58de.png`) -> `completed` en `20.2s` (cabane scandinave photoréaliste).
    - `flux-2-klein-9b` Édition I2I (1 ref `gen_6e632a58de.png`, 4 steps, `gen_aa2bf222b9.png`) -> `completed` en `24.3s`, géométrie et scène préservées à l'identique avec neige et aurore boréale ajoutées, puis nettoyé.
    - `noctq-v4` Turbo 8-step (`qwen_image_2.1_turbo_lora_avg_rank_178_bf16`, `gen_45be043c25.png`) -> `completed` en `22.3s`, visuel validé puis nettoyé (`DELETE 200`).
  - Live GPU FlashVSR 1.1, SeedVR2 7B Sharp & Wan 2.2 S2V 14B E2E (`POST :8000/api/generate/media`) :
    - `AILab_FlashVSR.py` corrigé (`allow_patterns=missing_files`) après récupération de `Prompt.safetensors` (`4.1 MiB`) et purge `.cache` ; `flashvsr-upscale` (`gen_17832ea71b.mp4`, 480x288 -> 1920x1152 24fps, audio 44.1kHz -21.1 dB) -> `completed` en `30.3s`.
    - `seedvr2-7b-sharp` (`gen_427bbff578.mp4`, 480x288 -> 1920x1152 24fps, audio 44.1kHz -21.1 dB) -> `completed` en `109.2s` sans OOM sur `16 Go VRAM`.
    - Portrait `z-image-turbo` (`gen_4d5685b0cf.png`, `15.2s`) -> `wan2.2-s2v` lip-sync français (`gen_7610fbd5b1.mp4`, 640x640, 81 frames 16fps 5.0625s, audio 24kHz mean=-19.7 dB) -> `completed` en `148.5s`, articulation et fidélité faciale validées visuellement puis artefacts nettoyés.
  - Live GPU ACE-Step 1.5 Turbo Audio E2E (`POST :8000/api/generate/media`, `acestep-1.5`, `type="audio"`, `gen_572286ad52.mp3`) :
    - Génération musique stéréo `15s` complétée en `15.1s` (`mp3 48000 Hz stéréo`, `15.024s`, `604023` octets, `mean_volume=-23.0 dB`, `max_volume=-4.6 dB`), puis nettoyé (`DELETE 200`).
  - Clôture `jeremie-sota-sync` (`2026-12-16T22:17:30Z`, `DONE 41/41`, `PENDING=0`) & Validation Post-Nettoyage :
    - `sota_2026_finish_report.json` : 10/10 vérifications `ok=true` (`z_image_turbo` 23.3s, `flux2_klein_9b` 32.2s, `noctq_v4_turbo` 15.1s, `minimax_h3_int4` 38.3s, `ltx_25` 85.6s, `acestep_15` 10.1s, `flashvsr_11` 22.4s, `wan22_s2v` 34.1s, `qwen3_tts` rc=0 bytes=99918, `llms_iq4xs` OK).
    - Purge validée : `119892122646` octets (`111.66 GiB`) supprimés (`flux1-dev-kontext_fp8_scaled`, `t5xxl_fp8`, `clip_l`, `Flux1_Kontext_Dev_Edit_api.json`, `minimax_h3 INT8` + `qwen3vl_32b INT8`, `tanarchy/Qwen4-35B-A3B-Uncensored-GSQ-RCO-GGUF`).
    - Catalogue `/api/models` (16 modèles actifs), `/api/health` (`healthy`, `38.8 Go` RAM libre, `15352 MiB` VRAM libre), `py_compile` + `ruff check .` (`All checks passed!`), `/home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q` (`269 passed, 1 warning in 139.91s`), Frontend `tsc --noEmit` + `eslint --max-warnings=0` + `vitest run` (`Test Files 20 passed (20)`, `Tests 156 passed (156)`) + `depcruise` (`0` violation sur `97` modules / `370` deps).
  ```

### Run: 2026-12-17 — Restauration `tanarchy Qwen4 v1.2 IQ2_S` + `n-gram Q8_0` & validation post-modification `server.py`
- **Date**: 2026-12-17
- **Target**: `app/local_worker/server.py`, `/home/instructeur/ComfyUI/_setup/restore_tanarchy_qwen4.py`, `jeremie-tanarchy-sync.service`, `/api/models`, suite Python complète
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - tanarchy_restore_report.json (2026-12-17T22:34:50Z, ok=true) :
    - shard1_iq2s : GGUF v3 tensors=911 kv=68 size=13386391840 (12.47 GiB VRAM)
    - shard2_ngram_q8 : GGUF v3 tensors=1 kv=3 size=21760487616 (20.27 GiB ISTA Q8_0)
    - mmproj_bf16 : GGUF v3 tensors=334 kv=26 size=902822048 (0.84 GiB)
    - removed_bytes : 32939362848 (30.68 GiB, Huihui-Qwen4-35B-A3B-abliterated-GGUF)
  - Services 4/4 actifs (comfyui, jeremie-worker, jeremie-backend, jeremie-frontend), GET /api/models -> ('qwen4-35b-a3b', 'Qwen4 35B-A3B Uncensored MoE', 'tanarchy Qwen4 35B-A3B GSQ-RCO v1.2 IQ2_S (12.47 GiB VRAM, 100% GPU + Vision)').
  - python3 -m py_compile app/local_worker/server.py /home/instructeur/ComfyUI/_setup/restore_tanarchy_qwen4.py /home/instructeur/ComfyUI/_setup/download_sota_2026_12.py && ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 269 passed, 1 warning in 216.13s (0:03:36).
  ```

### Run: 2026-12-18 — Suppression `Huihui-Qwen3.8-27B` & nettoyage `server.py` / `download_sota_2026_12.py`
- **Date**: 2026-12-18
- **Target**: `/mnt/c/Users/HP/.lmstudio/models/huihui-ai`, `app/local_worker/server.py`, `/home/instructeur/ComfyUI/_setup/download_sota_2026_12.py`, `/api/models`, suite Python complète
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - Suppression : REMOVED /mnt/c/Users/HP/.lmstudio/models/huihui-ai -> 15334642752 bytes (14.28 GiB), 180 GiB libres sur C:\.
  - Redémarrage jeremie-worker & jeremie-backend : TOTAL MODELS=15, TEXT MODELS=[('qwen4-35b-a3b', 'Qwen4 35B-A3B Uncensored MoE', 'tanarchy Qwen4 35B-A3B GSQ-RCO v1.2 IQ2_S (12.47 GiB VRAM, 100% GPU + Vision)')].
  - python3 -m py_compile app/local_worker/server.py /home/instructeur/ComfyUI/_setup/download_sota_2026_12.py && ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 269 passed, 1 warning in 249.14s (0:04:09).
  ```

### Run: 2026-12-18 (Poursuite) — Purge Bloc 1 / NoctQ V4 / Z-Image-Turbo / MiniMax H3 (`85.65 GiB`) & Repli `FLUX.2 [klein 9B]` / `LTX-2.5 22B`
- **Date**: 2026-12-18
- **Target**: `/home/instructeur/ComfyUI/models`, `app/local_worker/server.py`, `app/services/lipsync_dubber.py`, `app/api/routes_generation.py`, `frontend/src/App.tsx`, `FloatingPromptDock.tsx`, `AgentsWorkspaceView.tsx`, `tests/unit/test_sota_2026_upgrades.py`, `/api/models`, `/api/health`
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - Suppression disque : 91,967,098,944 octets (85.65 GiB) supprimés (/home/instructeur/ComfyUI/models 206G -> 121G, / 768G libres sur 1007G).
  - Test GPU réel fallback : POST http://127.0.0.1:8190/infer (modelId="noctq-v4", type="image", steps=4) -> completed en 28.7s via FLUX.2 [klein 9B], artefact temporaire supprimé.
  - python3 -m py_compile .github/scripts/*.py app/local_worker/server.py app/services/lipsync_dubber.py app/api/routes_generation.py tests/unit/test_sota_2026_upgrades.py && ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 271 passed, 1 warning in 187.61s (0:03:07).
  - frontend: npx tsc --noEmit && npx eslint src/ --max-warnings=0 && npx vitest run -> exit 0, Test Files 20 passed (20), Tests 156 passed (156) in 36.69s.
  - ./frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src -> ✔ no dependency violations found (97 modules, 370 dependencies cruised).
  - npm --prefix frontend run build -> ✓ built in 24.49s (dist/assets/index-BXOiqFTO.js 510.82 kB).
  - Redémarrage services : comfyui, jeremie-worker, jeremie-backend, jeremie-frontend = 4/4 active ; GET :8000/api/health healthy (42.1 Go RAM libre, 15352 MiB VRAM libre) ; GET :8000/api/models = 10 modèles (ltx-2.5, flux-2-klein-9b, qwen4-35b-a3b, flashvsr-upscale, seedvr2-7b-sharp, ultrasharp-v2, latentsync, wan2.2-s2v, infinitetalk, acestep-1.5).
  ```

### Run: 2026-12-18 (Final) — Purge `InfiniteTalk` + `SeedVR2 7B Sharp` (`27.64 GiB`) & Repli `FlashVSR 1.1`
- **Date**: 2026-12-18
- **Target**: `/home/instructeur/ComfyUI/models`, `app/local_worker/server.py`, `tests/unit/test_sota_2026_upgrades.py`, `/home/instructeur/ComfyUI/_setup/download_sota_2026_12.py`, `/api/models`
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - Suppression disque : 29,674,568,286 octets (27.64 GiB) supprimés (/home/instructeur/ComfyUI/models 121G -> 93G, / 796G libres sur 1007G).
  - Redémarrage jeremie-worker & jeremie-backend : comfyui, jeremie-worker, jeremie-backend, jeremie-frontend = 4/4 active ; GET :8000/api/models = 8 modèles non redondants (ltx-2.5, flux-2-klein-9b, qwen4-35b-a3b, flashvsr-upscale, ultrasharp-v2, latentsync, wan2.2-s2v, acestep-1.5).
  - python3 -m py_compile .github/scripts/*.py app/local_worker/server.py app/services/lipsync_dubber.py tests/unit/test_sota_2026_upgrades.py /home/instructeur/ComfyUI/_setup/download_sota_2026_12.py && ruff check . -> All checks passed!
  - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q -> 272 passed, 1 warning in 302.08s (0:05:02).
  - frontend: npx tsc --noEmit && npx eslint src/ --max-warnings=0 && npx vitest run -> exit 0, Test Files 20 passed (20), Tests 156 passed (156) in 36.01s.
  - ./frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src -> ✔ no dependency violations found (97 modules, 370 dependencies cruised).
  ```

### Run: 2026-12-18 (Post-Review Fixes & PR Delivery Stack #30–#36)
- **Date**: 2026-12-18
- **Target**: Arborescence complète post-correctifs (`scratch/full_tree`, `48` fichiers) puis découpage PR #30 (`feat/worker-models-and-bionic`), #31 (`feat/ui-dock-and-agents`), #32 (`feat/ui-storyboard-concat`), #33 (`feat/backend-video-audio-concat`), #34 (`feat/lipsync-portrait-and-s2v`), #35 (`feat/worker-sota-inference-execution`), #36 (`test/sota-2026-upgrades-and-docs`)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  - PR #30 (fix concurrence chat LM Studio + transformers) : test_local_worker_api.py -> 15 passed in 7.91s ; PRs #30-#34 fusionnées sur main, .githooks/pre-push vert sur PR #30-#35.
  - Validation arbre complet pré-découpage :
    - ruff check . -> All checks passed!
    - /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest -q tests/ -> 273 passed, 1 warning in 181.08s (0:03:01)
    - frontend: npx tsc --noEmit && npm run lint && npm test -- --run && npm run build -> exit 0, Test Files 20 passed (20), Tests 159 passed (159), built in 28.79s
    - frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src -> ✔ no dependency violations found (98 modules, 377 dependencies cruised)
    - semgrep scan --no-git-ignore --config p/default --metrics=off --disable-version-check --error -> Ran 452 rules on 206 files: 0 findings
  - Branche PR #36 (`test/sota-2026-upgrades-and-docs`) : pytest -q tests/unit/test_sota_2026_upgrades.py && ruff check tests/unit/test_sota_2026_upgrades.py -> 13 passed in 3.08s, All checks passed!
  ```

### Run: 2026-12-19 (Validation terrain des estimations GPU — RTX 5000 Ada)
- **Date**: 2026-12-19
- **Target**: `.GCC/branches/plan_gpu_estimate_validation.md` — 5 scénarios exécutables du catalogue live (klein, flashvsr, ltx-2.5, audio acestep, latentsync), mesurés via `POST /api/generate/media` + poll `GET /api/generations` + échantillonnage `nvidia-smi --query-gpu=memory.used`.
- **Status**: PARTIAL (T7 latentsync FAILED ×2)
- **Output / Evidence**:
  ```text
  klein 1024x1024     : est.  17 s | mesuré  19 s froid / 2 s chaud | VRAM pic 11 346 MiB (est. 13,2 Go)
  klein 1536x1024     : est.  25 s | mesuré   3 s froid / 2 s chaud | VRAM pic 10 202 MiB
  flashvsr 1080p 5 s  : est.  30 s | mesuré 373 s (12,4x)           | VRAM pic 10 202 MiB (est. 8,5 Go)
  ltx-2.5 5 s 720p    : est. 180 s | mesuré 124 s (0,69x)            | VRAM pic 14 636 MiB (est. 14,2 Go)
  audio acestep 30 s  : est.  10 s | mesuré  13 s (1,3x)             | VRAM pic 12 392 MiB (est. 6,2 Go)
  latentsync 720p     : est.  90 s | ÉCHEC ×2 : Timeout LatentSync 1.6 après 900 s | VRAM pic 9 960 / 6 635 MiB (est. 10,2 Go)
  ```
- **Bugs / Blocks found**:
  - `latentsync` : dépasse systématiquement le timeout de 900 s sur la station (2 essais : clip abstrait puis portrait), VRAM en plateau à 6,6 Go sans progression. Non fonctionnel dans cette limite.
  - Environnement : la VM WSL s'arrête à chaque inactivité (`vmIdleTimeout=-1` non honoré par WSL 3.0.5), ce qui relance les 4 services et orpheline les tâches en cours (`gen_61115054d1`, `gen_1cad7b0bc5`, `gen_a2ffa9a4fd` annulées via `POST /api/tasks/{id}/cancel`). Contournement utilisé : session de maintien `wsl -d Ubuntu -e sleep 3600`.

### Run: 2026-12-19 (Correctifs estimations GPU + borne vocale LatentSync)
- **Date**: 2026-12-19
- **Target**: PR #62 (`fix/gpu-estimates-and-latentsync-audio-cap`, fusionnée `bfbd0f8`)
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  pytest tests/ -q -> 308 passed, 1 warning in 64.82s
  vitest --run -> 156 passed (20 fichiers) [pre-push]
  ruff check . -> All checks passed!
  pre-push complet -> vert (gitleaks historique, tests, Quality Gate full)
  LatentSync hors app (audio 5 s, 20 steps, guidance 1.6) -> 127 frames, 11 fenetres, 254 s, EXIT=0
  CI PR #62 -> 12 checks verts ; ecc-tools 2 pass / 2 neutral / 0 failed ; governance pass (212 LoC)
  ```
- **Bugs / Blocks found**:
  - RCA LatentSync : frames de diffusion indexées sur la durée de l'audio (30 s ≈ 62 fenêtres × 20 steps > 1500 s → timeout 900 s). Corrigé par borne de la piste vocale à la durée vidéo.
  - VM WSL arrêtée à chaque inactivité (`vmIdleTimeout=-1` non honoré) → runs longs orphelins ; tâches orphelines annulées via `POST /api/tasks/{id}/cancel`.

### Run: 2026-12-21 (Correctifs pré-Épisode 02 — `fix/pre-episode02-cleanup`)
- **Date**: 2026-12-21
- **Target**: `app/api/routes_generation.py`, `app/local_worker/graphs.py`, `app/services/task_orchestrator.py`, `tests/unit/test_production_pipeline_fixes.py`, `tests/unit/test_sota_2026_upgrades.py`, `tests/unit/test_task_orchestrator.py`, `.GCC/main.md`, `.GCC/resume.md`, `.GCC/branches/plan_gpu_estimate_validation.md`
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  $ ruff check app/api/routes_generation.py app/local_worker/graphs.py app/services/task_orchestrator.py tests/unit/test_production_pipeline_fixes.py tests/unit/test_sota_2026_upgrades.py tests/unit/test_task_orchestrator.py
  All checks passed!

  $ /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/unit/test_production_pipeline_fixes.py tests/unit/test_sota_2026_upgrades.py tests/unit/test_task_orchestrator.py tests/unit/test_local_worker_graphs.py tests/unit/test_s2v_and_concat_loudnorm.py -q
  ...........................................                              [100%]
  43 passed in 5.76s

  $ systemctl --user restart jeremie-backend && systemctl --user is-active jeremie-backend
  active

  POST /api/generate/estimate {"type":"lip_sync","modelId":"latentsync","duration":"5s"}
  {"mediaType":"lip_sync","modelId":"latentsync","numSegments":1,"totalDurationSec":1.0,"isChained":false,"estimatedSecondsGpu":300,"estimatedVramGb":10.2,"vramTotalGb":16.0,"detectedCharacters":[],"detectedDialoguesCount":0}
  POST /api/generate/estimate {"type":"lipsync","modelId":"latentsync","duration":"5s"}
  {"mediaType":"lipsync","modelId":"latentsync","numSegments":1,"totalDurationSec":1.0,"isChained":false,"estimatedSecondsGpu":300,"estimatedVramGb":10.2,"vramTotalGb":16.0,"detectedCharacters":[],"detectedDialoguesCount":0}
  POST /api/generate/estimate {"type":"lip_sync","modelId":"wan2.2-s2v","duration":"5s"}
  {"mediaType":"lip_sync","modelId":"wan2.2-s2v","numSegments":1,"totalDurationSec":1.0,"isChained":false,"estimatedSecondsGpu":290,"estimatedVramGb":13.8,"vramTotalGb":16.0,"detectedCharacters":[],"detectedDialoguesCount":0}
  POST /api/generate/estimate {"type":"lipsync","modelId":"wan2.2-s2v","duration":"5s"}
  {"mediaType":"lipsync","modelId":"wan2.2-s2v","numSegments":1,"totalDurationSec":1.0,"isChained":false,"estimatedSecondsGpu":290,"estimatedVramGb":13.8,"vramTotalGb":16.0,"detectedCharacters":[],"detectedDialoguesCount":0}
  ```
- **Bugs / Blocks found**:
  - `app/api/routes_generation.py:279` dépassait 100 caractères (`E501`, 113 > 100) ; commentaire replié sur 2 lignes avant revalidation `ruff` verte.

### Run: 2026-12-23 (Benchmarks GPU & PR #73 — `ltx-2.5-heretic` + `longcat-avatar-1.5`)
- **Date**: 2026-12-23
- **Target**: PR #73 (`feat/ltx-heretic-and-longcat-multi`, merge `35600b7`) — `19` fichiers, `app/services/longcat_avatar.py`, `ComfyUI-WanVideoWrapper` (4 correctifs multi-locuteur).
- **Status**: PASSED
- **Output / Evidence**:
  ```text
  # Benchmarks GPU directs ComfyUI (RTX 5000 Ada 15 352 MiB)
  LongCat-Avatar-1.5 (2 orateurs FR, 480x832 @ 25fps, 3.88s, 97f, 8 steps, bs=30):
    Prompt executed in 499.04 seconds | max_memory=9.336 GB | max_reserved=10.281 GB | peak_vram=10842 MiB
    audio: aac 16000 Hz mono (mean -22.3 dB / max -5.1 dB) | séparation gauche/droite OK
  LongCat-Avatar-1.5 (mêmes entrées, bs=16):
    Prompt executed in 504.21 seconds | max_memory=12.555 GB | max_reserved=13.625 GB | peak_vram=14272 MiB
  LTX-2.5 Standard (704x1280 @ 24fps, 5.04s, 121f, seed 777123):
    Prompt executed in 152.59 seconds (froid, TE staged 12499MB) | peak_vram=14644 MiB
  LTX-2.5 Heretic (diverofdark INT8 ConvRot, mêmes entrées):
    Prompt executed in 94.53 seconds (chaud, TE staged 14612MB) | peak_vram=14648 MiB

  # Gates locales pre-push (commit 6a28e17) & CI PR #73
  gitleaks 8.24.0: 160 commits scanned, no leaks found
  pytest: 358 passed, 1 warning in 65.16s
  vitest --run: all passed (dont longcat_multi_audio.test.tsx 4/4)
  npm audit --audit-level=high --omit=dev: found 0 vulnerabilities
  dependency-cruiser: no dependency violations found (100 modules, 394 dependencies cruised)
  eslint src/ --max-warnings=0: exit 0
  Semgrep CLI: 0 vulnérabilité
  CI PR #73: 11/11 successful, 0 failing, 1 skipped (CodeRabbit < 10 stars)
  ecc-tools[bot]: 2 passed · 2 neutral · 0 failed | Governance: pass (1800 LoC)
  ```
- **Bugs / Blocks found**:
  - `ComfyUI-WanVideoWrapper` : 4 bugs amont bloquants pour le multi-locuteur LongCat (`nodes_sampler.py:1462` drop de `ref_target_masks`, `LongCat/nodes.py:54-57` rognage vertical `[2,832,480] -> [2,97,480]`, `wanvideo/modules/model.py:1185-1270` court-circuit self-attention LongCat, `LongCat/layers.py:203-208` mismatch `x_ref_attn_map`) — tous corrigés.
  - `code-reviewer` (2 passages) : `6 HIGH` + `7 MEDIUM` puis `2 MEDIUM` résiduels corrigés dans `b5734b8` et `d78a503` (0 CRITICAL / 0 HIGH restants).
  - `CI/Backend Quality Gate` sur `d78a503` : `ModuleNotFoundError: No module named 'PIL'` dans `test_longcat_and_ltx_heretic.py` — résolu dans `6a28e17` par encodeur PNG pure stdlib (`zlib`/`struct`).

### Run: 2026-12-24 — Qwen-Image 2.1 + encodeur Heretic pottokao (validation mainteneur)
- **Date**: 2026-12-24
- **Cible**: station `/home/instructeur/ComfyUI` — DiT `qwen_image_2.1_int8_convrot.safetensors`, TE `qwen3vl_8b_fp8_heretic.safetensors`, VAE `qwen_image_2.1_vae_bf16.safetensors`, workflow `_setup/QwenImage21_api.json`.
- **Status**: VALIDÉ PAR LE MAINTENEUR (« vraiment hérétique à fond, très fidèle et très propre, c'est parfait »).
- **Output / Evidence**:
  ```text
  Poids au taille exact attendue (ls -la vérifié) :
  diffusion_models/qwen_image_2.1_int8_convrot.safetensors  7 256 783 064 octets
  text_encoders/qwen3vl_8b_fp8_heretic.safetensors          9 343 905 176 octets
  vae/qwen_image_2.1_vae_bf16.safetensors                      675 509 688 octets
  Résidus cache HF (.incomplete des lancements interrompus) purgés ; aucun processus hf restant.
  Test terrain réalisé par le mainteneur sur la station (workflow 25 steps / cfg 1.0).
  ```
- **Bugs / Blocs rencontrés**:
  - Premier lancement `hf download` échoué (`nohup: failed to run command 'download'` — échappement `$HF` dans `wsl bash -lc`) → relance via script fichier (`scratchpad qwen_dl.sh`, `tr -d '\r' | bash`).
  - DiT figé à 280 Mo (socket morte) → kill du processus + relance ciblée, reprise Range OK depuis `280224044/7256783064`.
  - VAE en attente séquentielle derrière le DiT dans le même repo (comportement hf normal).
- **Suites restantes**: intégration studio non décidée ; `pytest tests/ -q` (365 passed) à rejouer avant toute PR d'intégration.
