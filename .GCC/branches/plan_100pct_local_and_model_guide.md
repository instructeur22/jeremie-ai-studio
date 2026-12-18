# Execution Plan: Architecture 100 % Locale (Suppression Google Colab) & Guide des Modèles

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**:
  - Zéro code, route, modal, configuration, notebook ou documentation orienté déportation cloud **Google Colab**, **ngrok**, **tunnel distant** ou **TPU XLA** dans le dépôt.
  - Exécution exclusivement **100 % locale** sur station de travail GPU (`RTX 5000 Ada 15 352 MiB VRAM`, ComfyUI `:8188`, serveur LLM Bionic/LM Studio `:1235`, worker local `app/local_worker/` sur `:8190`, Backend FastAPI `:8000`, Frontend React `:5173`/`dist`).
  - Environnement système préservé (`/home/instructeur/.venvs/colab-ai-studio` et liens `node_modules` intacts pour ne pas casser l'exécution locale).
  - Chaque Pull Request reste strictement `<= 2 000 LoC` mesurés avec `git diff --numstat --no-renames` (`.github/workflows/governance.yml`), passe `.githooks/pre-commit`, `.githooks/pre-push` et revue indépendante `code-reviewer`.
  - Tout PR modifiant des fichiers sanctuarisés (`AGENTS.md`, `CLAUDE.md`, `.githooks/*`) reste soumis à l'approbation finale explicite du mainteneur avant fusion (`§5, invariant 4`).
- **Pre-requisites**:
  - Accords explicites du mainteneur reçus le `2026-12-18` via `ask_question` (`A1`: refonte propre 100 % locale + renommages `local_worker` / `studio_mcp_server` + `AGENTS.md`/`CLAUDE.md`, `A2`: mise à jour UML SVG+PNG, `A3`: guide dédié `GUIDE_MODELES.md`).

## 🛠️ Step-by-Step Sequence

### Step 1: Extraction modulaire `app/local_worker/` (Slices <= 1 800 LoC sans dépassement `--no-renames`)
- [ ] **Action**: Découper `app/colab_worker/server.py` (`3 990` lignes) et `app/colab_worker/model_swapper.py` (`262` lignes) en modules spécialisés sous `app/local_worker/` (`model_swapper.py`, `catalog_and_graphs.py`, `media_helpers.py`, `inference_runners.py`, `server.py`), chaque PR déplaçant `~750-850` lignes pour rester sous le plafond `2 000` LoC même avec `--no-renames`.
- [ ] **Verify**: `ruff check . && /home/instructeur/.venvs/colab-ai-studio/bin/pytest -q tests/ && .githooks/pre-push`
- **Verification Proof**:
```text
[En attente d'exécution]
```

### Step 2: Bascule `app/local_worker/`, suppression `colab_worker.ipynb`, migration imports & renommage MCP (`studio_mcp_server.py`)
- [ ] **Action**: Mettre à jour tous les imports `app.colab_worker` vers `app.local_worker` dans les modules de tests (`test_model_swapper.py`, `test_local_worker_catalog.py`, `test_pr1_security.py`, `test_production_pipeline_fixes.py`, `test_prompt_sanitizer_and_thumbs.py`, `test_sota_2026_upgrades.py`, `test_minimax_video_steps.py`, `test_wan_t2i_and_video_fluidity.py`, `test_full_pipeline.py` et renommer `test_colab_worker_api.py` -> `test_local_worker_api.py`) ainsi que dans `scripts/run_local_worker.py` et `app/services/lipsync_dubber.py` ; supprimer `app/colab_worker/`, `colab_worker.ipynb` et `tests/unit/test_notebook_structure.py` ; renommer `scripts/colab_mcp_server.py` en `scripts/studio_mcp_server.py` (`studio_*` dans `app/api/routes_mcp.py`) et nettoyer `scripts/start.sh` / `scripts/stop.sh`.
- [ ] **Verify**: `pytest -q tests/ && .githooks/pre-push` + redémarrage `jeremie-worker`
- **Verification Proof**:
```text
[En attente d'exécution]
```

### Step 3: Nettoyage Backend & Tests (suppression mode/routes Colab & tunnels)
- [ ] **Action**: Supprimer `ExecutionMode.COLAB`, `ColabConfig`, `colabCredits`, `/api/config/colab-url`, `/api/config/execution-mode`, `X-Colab-Secret`, `COLAB_STUDIO_SECRET`, `get_colab_worker_url` dans `app/models/domain.py`, `app/config.py`, `app/services/worker_gateway.py`, `app/api/routes_config.py`, `app/api/routes_crud.py`, `app/api/routes_llm_proxy.py`, `app/services/task_orchestrator.py`, `app/services/brand_extractor.py`, `app/storage/sqlite_migrations.py`, et supprimer `tests/api/test_execution_mode.py` en adaptant les suites `test_crud_routes.py`, `test_health_and_models.py`, `test_llm_proxy.py`, `test_worker_gateway.py`, `test_models.py`, `test_pr1_security.py` et `test_local_worker_api.py`.
- [ ] **Verify**: `pytest -q tests/ && ruff check . && .githooks/pre-push`
- **Verification Proof**:
```text
[En attente d'exécution]
```

### Step 4: Nettoyage Frontend SPA, Electron & Tests Vitest
- [ ] **Action**: Simplifier `frontend/src/types/studio.ts`, `frontend/src/services/apiClient.ts`, `frontend/src/components/header/WorkerStatusAvatar.tsx` (télémétrie 100 % GPU locale sans état Colab), `frontend/src/components/dock/LlmChatView.tsx`, `frontend/src/index.css`, `electron/orchestrator.ts` et mettre à jour les tests Vitest associés.
- [ ] **Verify**: `(cd frontend && npx tsc --noEmit && npm run lint && npm test -- --run && npm run build) && ./frontend/node_modules/.bin/depcruise --config .dependency-cruiser.cjs frontend/src && .githooks/pre-push`
- **Verification Proof**:
```text
[En attente d'exécution]
```

### Step 5: Rédaction de `GUIDE_MODELES.md`, purge Colab dans la documentation & régénération UML SVG/PNG
- [ ] **Action**: Créer `GUIDE_MODELES.md` (matrice complète besoins-modèles pour toutes les fonctions de Jeremie AI Studio, VRAM/RAM/Disque, règles d'éviction GPU RTX 5000 Ada), mettre à jour `README.md`, `ARCHITECTURE*.md`, `SPECIFICATION*.md`, `UI_SPECIFICATION*.md`, `DESIGN_SPECIFICATION01.md`, `INTEGRATION_PLAN_V3.md`, `SECURITY.md`, `.modelisation/logiciel/README*.md`, `.modelisation/logiciel/diagrammes/*.svg` + régénération `.png`.
- [ ] **Verify**: `{ out=$(git grep -niE "colab|ngrok|tunnelUrl|torch_xla" -- . ':(exclude).GCC/*' ':(exclude).githooks/*' ':(exclude)AGENTS.md' ':(exclude)CLAUDE.md'); rc=$?; test "$rc" -eq 1 || { test "$rc" -eq 0 && { printf '%s\n' "$out" | sed 's|/home/instructeur/\.venvs/colab-ai-studio||g' | grep -qiE "colab|ngrok|tunnelUrl|torch_xla"; test "$?" -eq 1; }; }; } && .githooks/pre-push` (zéro occurrence résiduelle hors chemins venv OS conservés; validation XML des `.svg`).
- **Verification Proof**:
```text
[En attente d'exécution]
```

### Step 6: Mise à jour finale des politiques sanctuarisées (`AGENTS.md`, `CLAUDE.md`, `.githooks/`)
- [ ] **Action**: Ouvrir une PR dédiée alignant `AGENTS.md`, `CLAUDE.md` et `.githooks/pre-commit` (`ngrok.token` éventuel) sur l'architecture 100 % locale (soumise à approbation explicite du mainteneur avant fusion).
- [ ] **Verify**: `diff -u AGENTS.md CLAUDE.md && { out=$(git grep -niE "colab|ngrok|tunnelUrl|torch_xla" -- AGENTS.md CLAUDE.md .githooks/); rc=$?; test "$rc" -eq 1 || { test "$rc" -eq 0 && { printf '%s\n' "$out" | sed 's|/home/instructeur/\.venvs/colab-ai-studio||g' | grep -qiE "colab|ngrok|tunnelUrl|torch_xla"; test "$?" -eq 1; }; }; } && .githooks/pre-push` + vérification services live `4/4 active`.
- **Verification Proof**:
```text
[En attente d'exécution]
```

## ⚠️ Mitigations & Edge Cases
- **Risk**: `governance.yml` calcule les LoC avec `git diff --numstat --no-renames` — déplacer `app/colab_worker/server.py` (`3 990` LoC) d'un coup ferait `7 980` LoC (`FAIL`).
  - **Mitigation**: Découpage incrémental en tranches `~750-850` lignes extraites par PR (`< 1 800` LoC total) avant suppression finale du reliquat `app/colab_worker/`.
- **Risk**: Casser le service systemd `jeremie-worker.service` (`scripts/run_local_worker.py`) ou les tests utilisant `.venvs/colab-ai-studio` / symlinks `node_modules`.
  - **Mitigation**: Conserver l'environnement OS `/home/instructeur/.venvs/colab-ai-studio` et les liens symboliques `node_modules`, garder une ré-exportation transitoire pendant les PR d'extraction et redémarrer/tester `jeremie-worker` après bascule.
- **Risk**: Modifier les SVG `.modelisation/logiciel/diagrammes/*.svg` sans régénérer les PNG associés ou en cassant le XML.
  - **Mitigation**: Vérifier la validité XML de chaque `.svg` modifié et ré-exporter les `.png` correspondants (via Chromium/Inkscape/rsvg-convert/Playwright disponible sur le système).
