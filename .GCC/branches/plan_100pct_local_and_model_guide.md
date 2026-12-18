# Execution Plan: Architecture 100 % Locale (Suppression moteur local) & Guide des Modèles

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**:
  - Zéro code, route, modal, configuration, notebook ou documentation orienté déportation cloud **moteur local**, **tunnel externe**, **tunnel distant** ou **TPU XLA** dans le dépôt.
  - Exécution exclusivement **100 % locale** sur station de travail GPU (`RTX 5000 Ada 15 352 MiB VRAM`, ComfyUI `:8188`, serveur LLM Bionic/LM Studio `:1235`, worker local `app/local_worker/` sur `:8190`, Backend FastAPI `:8000`, Frontend React `:5173`/`dist`).
  - Environnement système préservé (`/home/instructeur/.venvs/jeremie-ai-studio` et liens `node_modules` intacts pour ne pas casser l'exécution locale).
  - Chaque Pull Request reste strictement `<= 2 000 LoC` mesurés avec `git diff --numstat --no-renames` (`.github/workflows/governance.yml`), passe `.githooks/pre-commit`, `.githooks/pre-push` et revue indépendante `code-reviewer`.
  - Tout PR modifiant des fichiers sanctuarisés (`AGENTS.md`, `CLAUDE.md`, `.githooks/*`) reste soumis à l'approbation finale explicite du mainteneur avant fusion (`§5, invariant 4`).
- **Pre-requisites**:
  - Accords explicites du mainteneur reçus le `2026-12-18` via `ask_question` (`A1`: refonte propre 100 % locale + renommages `local_worker` / `studio_mcp_server` + `AGENTS.md`/`CLAUDE.md`, `A2`: mise à jour UML SVG+PNG, `A3`: guide dédié `GUIDE_MODELES.md`).

## 🛠️ Step-by-Step Sequence

### Step 1: Extraction modulaire `app/local_worker/` (Slices <= 1 800 LoC sans dépassement `--no-renames`)
- [x] **Action**: Extraction incrémentale sous `app/local_worker/` via PRs **#38** (`c5b8928`), **#39** (`4b5b534`), **#40** (`3d37d36`), **#41** (`1194c5e`), **#42** (`863213c`), **#43** (`e771861`), **#44** (`d3221ce`), **#45** (`8538dd1`).
- [x] **Verify**: `ruff check . && pytest -q tests/ && .githooks/pre-push` + CI/CodeQL verts.

### Step 2: Bascule `app/local_worker/`, suppression `worker local`, migration imports & renommage MCP (`studio_mcp_server.py`)
- [x] **Action**: Bascule complète vers `app/local_worker/` et suppression de `app/local_worker/`, `worker local` et `tests/unit/test_notebook_structure.py` (**PR #46**, `b6f71e3`) ; renommage `scripts/studio_mcp_server.py` → `scripts/studio_mcp_server.py` et outils `studio_*` (**PR #47**, `81e09cc`).
- [x] **Verify**: `307 passed` + `.githooks/pre-push` + CI/CodeQL verts.

### Step 3: Nettoyage Backend & Tests (suppression mode/routes local & tunnels)
- [x] **Action**: Suppression de `ExecutionMode.LOCAL`, `LocalConfig`, `/api/config/execution-mode`, `/api/health`, `X-Worker-Secret`, `LOCAL_STUDIO_*` et `tests/api/test_execution_mode.py` (**PR #48**, `f097daf`).
- [x] **Verify**: `302 passed` + `.githooks/pre-push` + CI/CodeQL verts.

### Step 4: Nettoyage Frontend SPA, Electron & Tests Vitest
- [x] **Action**: Restriction `ExecutionMode = 'local'`, suppression de `LocalConfig`, `switchExecutionMode`, `updateWorkerUrl`, jetons `--engine-local`, mise à jour `LlmChatView.tsx` et tests Vitest (**PR #49**, `8b0d142`).
- [x] **Verify**: `tsc --noEmit`, `eslint --max-warnings=0`, `vitest --run` (`20/20`, `156` tests), `vite build`, `.githooks/pre-push`, CI/CodeQL verts.

### Step 5: Rédaction de `GUIDE_MODELES.md`, purge local dans la documentation & mise à jour UML SVG
- [x] **Action**: Création de `GUIDE_MODELES.md` (inventaire vérifié `RTX 5000 Ada` / `93 Gi` ComfyUI / `~34,2 Gi` LM Studio), mise à jour des 10 Markdown racine, des 3 README de modélisation et des 22 diagrammes UML SVG (**PR #50**, `8d8df2e`). Note : aucun fichier `.png` n'est versionné dans `.modelisation/logiciel/diagrammes/`.
- [x] **Verify**: `XML OK (26 SVGs)`, `0` référence local/tunnel externe restante dans les SVG, `302 passed` pytest + Vitest + `.githooks/pre-push` + `10/10` checks requis verts.

### Step 6: Mise à jour finale des politiques sanctuarisées (`AGENTS.md`, `CLAUDE.md`)
- [x] **Action**: **PR #51** (`b4867c4`) approuvée explicitement par le mainteneur et fusionnée sur `main` : `AGENTS.md`, `CLAUDE.md` (parité stricte `diff -u` = 0 diff) et `.GCC/`. Conservation intentionnelle de `fichier de token` dans `.githooks/pre-commit` (défense en profondeur) et de `.venvs/jeremie-ai-studio` dans `.githooks/_common/run-tests.sh`.
- [x] **Verify**: `diff -u AGENTS.md CLAUDE.md` (0 diff), `.githooks/pre-push`, `10/10` checks requis verts, build frontend + services live `4/4 active` (`comfyui`, `jeremie-worker`, `jeremie-backend`, `jeremie-frontend`).
- **Statut** : **Complété et archivé le 2026-12-18** (avec confirmation explicite du mainteneur).

## ⚠️ Mitigations & Edge Cases
- **Risk**: `governance.yml` calcule les LoC avec `git diff --numstat --no-renames` — déplacer `app/local_worker/server.py` (`3 990` LoC) d'un coup ferait `7 980` LoC (`FAIL`).
  - **Mitigation**: Découpage incrémental en tranches `~750-850` lignes extraites par PR (`< 1 800` LoC total) avant suppression finale du reliquat `app/local_worker/`.
- **Risk**: Casser le service systemd `jeremie-worker.service` (`scripts/run_local_worker.py`) ou les tests utilisant `.venvs/jeremie-ai-studio` / symlinks `node_modules`.
  - **Mitigation**: Conserver l'environnement OS `/home/instructeur/.venvs/jeremie-ai-studio` et les liens symboliques `node_modules`, garder une ré-exportation transitoire pendant les PR d'extraction et redémarrer/tester `jeremie-worker` après bascule.
- **Risk**: Modifier les SVG `.modelisation/logiciel/diagrammes/*.svg` sans régénérer les PNG associés ou en cassant le XML.
  - **Mitigation**: Vérifier la validité XML de chaque `.svg` modifié et ré-exporter les `.png` correspondants (via Chromium/Inkscape/rsvg-convert/Playwright disponible sur le système).
