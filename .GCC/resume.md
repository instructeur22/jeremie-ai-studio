# Session Handoff

## 🎯 Functional Outcome & Task Reality
- **Requested Task**: Corriger les deux défauts découverts lors des tests E2E réels sur `http://127.0.0.1:8000/` (`BUG-E2E-01` : incrustation de `[Active Agent Directives: ...]` dans les images NoctQ V4 / Wan 2.2 avec Agent ON ; `BUG-E2E-02` : cartes vidéo noires avant mise en cache et accueil `ProjectsHome` bloqué sur « Projet prêt » + `404 /vite.svg`), puis valider avec les tests, la revue locale et une vérification en conditions réelles.
- **Functional Status**: SUCCESS
- **Behavioral Proof**:
  - `GET /api/generations/gen_97b149731e/thumbnail` retourne `200 OK` (`Content-Type: image/jpeg`, `X-Content-Type-Options: nosniff`, image JPEG `640×370`).
  - Playwright E2E réel sur `http://127.0.0.1:8000/` après reconstruction `frontend/dist` et redémarrage des services systemd (`jeremie-worker`, `jeremie-backend`, `jeremie-frontend`) :
    - `ProjectsHome` affiche `/api/generations/gen_97b149731e/thumbnail` (`640×370`, `complete=true`, zéro « Projet prêt »).
    - Galerie : `9` cartes vidéo présentes, aucune URL `/file` (`.mp4`) dans `poster`, zéro `404 /vite.svg`.
    - Génération **Wan 2.2** `5s` + **Agent ON** (`gen_24e6dc8d38`, `162s` sur RTX 5000 Ada) : `prompt` sauvegardé propre sans directives brutes, `compiledPrompt` déroulé en prose visuelle propre (`Plan large d'un phare isolé sur un cap rocheux battu par les vagues au crépuscule. Focale 35mm anamorphique, lumière naturelle tamisée`), `thumbnailPath` généré à la complétion (`gen_24e6dc8d38.mp4.thumb.jpg`), miniature visible sur la carte avant ouverture de la modale, et rendu `832×480` (`5.035s`, `readyState=4`) sans aucun texte incrusté.

## ⚡ Technical Diffs / Atomic Modifications
- **File**: `app/services/prompt_sanitizer.py` *(nouveau)*
- **Scope**: `ANTI_TEXT_NEGATIVE_TOKENS`, `sanitize_diffusion_prompt`
- **Exact Technical Change**: Extraction par parenthésage équilibré (`[` / `]`) des blocs internes (`[Active Agent Directives:]`, `[Camera Motion:]`, `[Brand Identity:]`, `[Character Identity Continuity Anchors:]`, `[Visual Anchors for ...:]`, `[<Name> Identity:]`, `[Anchors:]`), suppression des marqueurs de continuité, codes `#HEX` et lignes `Audio:`/`Palette:`/`Typography:`/`Style:`/`Guidelines:`, puis réinsertion des indices visuels en prose propre après la scène principale.

- **File**: `app/colab_worker/server.py`
- **Scope**: `configure_minimax_h3_graph`, `configure_noctq_graph`, `configure_wan22_graph`, `_generate_noctq_start_frame`, `_stage_comfy_start_image`, branches Case 1/2/Image Edit
- **Exact Technical Change**: Application systématique de `sanitize_diffusion_prompt` sans repli sur le texte brut, renforcement des négatifs anti-texte (`typography`/`watermark`), et extraction unifiée de la dernière frame via `_stage_comfy_start_image` lorsque `startFrame` / `imageRefs` est une vidéo.

- **File**: `app/services/video_frames.py`, `app/services/task_orchestrator.py`, `app/api/routes_crud.py`
- **Scope**: `extract_video_thumbnail`, `_communicate_with_timeout`, `_persist_lazy_thumbnail`, `get_generation_thumbnail`, persistance `TaskOrchestrator`
- **Exact Technical Change**: Extraction JPEG atomique par FFmpeg bornée par timeout (`15.0s`, capture `(asyncio.TimeoutError, TimeoutError, asyncio.CancelledError)` pour compatibilité Python 3.10+), extraction automatique à la sauvegarde des vidéos et segments chaînés, déduplication sous verrou `_THUMB_LOCKS` et régénération paresseuse / guérison de `thumbnailPath` sur `GET /api/generations/{id}/thumbnail`, plus correction d'annulation concurrente et nettoyage d'orphelin dans les segments chaînés.

- **File**: `frontend/src/services/apiClient.ts`, `frontend/src/components/gallery/MediaCard.tsx`, `frontend/src/components/projects/ProjectsHome.tsx`, `frontend/src/components/dock/IngredientsPopover.tsx`, `frontend/index.html`, `frontend/public/assets/favicon.svg`
- **Scope**: `getMediaThumbnailUrl`, `isSafeClientMediaUrl`, `MediaCard`, `ProjectsHome`, favicon
- **Exact Technical Change**: Routage des aperçus vidéo (`video`, `lip_sync`, `lipsync`, `upscale` vidéo) vers `/api/generations/{id}/thumbnail`, filtrage `data:` raster strict sans `//`, `preload="metadata"` sans `.mp4` dans `poster`, garde `mediaType !== 'audio'` dans `MediaCard`, sélection d'un aperçu visuel valide et suivi par ID dans `ProjectsHome` (sans hex codé en dur `#8AB4F8`), et favicon SVG statique `frontend/public/assets/favicon.svg` servi via `/assets/favicon.svg` dans `frontend/index.html`.

- **File**: `tests/unit/test_prompt_sanitizer_and_thumbs.py` *(nouveau)*, `tests/api/test_crud_routes.py`, `frontend/src/__tests__/api_client.test.ts`, `frontend/src/__tests__/gallery.test.tsx`, `frontend/src/__tests__/flow_ui_refonte.test.tsx`
- **Scope**: Couverture unitaire et d'intégration des correctifs backend et frontend.

## 🛠️ Static Codebase Health
- **Verification Command Run**:
  1. `python3 -m py_compile .github/scripts/*.py app/services/*.py app/api/*.py app/colab_worker/*.py && ruff check .`
  2. `/home/instructeur/.venvs/colab-ai-studio/bin/pytest tests/ -q`
  3. `cd frontend && npx tsc --noEmit && npx eslint src/ --max-warnings=0`
  4. `npm --prefix frontend test -- --run`
  5. `./frontend/node_modules/.bin/depcruise frontend/src --config .dependency-cruiser.cjs && npm --prefix frontend run build`
  6. `systemctl --user is-active jeremie-worker jeremie-backend jeremie-frontend && curl -sS http://127.0.0.1:8000/api/health`
- **Linter/Compiler Status**:
  - `All checks passed!` (`py_compile` + `ruff`)
  - `248 passed, 1 warning in 65.02s (0:01:05)` (`pytest`)
  - `tsc --noEmit` + `eslint --max-warnings=0`: exit `0`
  - `Test Files  20 passed (20)` / `Tests  151 passed (151)` (`vitest --run`)
  - `✔ no dependency violations found (97 modules, 369 dependencies cruised)` + `✓ built in 23.14s`
  - Revue locale `code-reviewer` (`2afa1bcf-5e44-40a3-bc94-7503f9c9dfb6`): `APPROVED` (sa dernière remarque `LOW` sur `asyncio.TimeoutError` Python 3.10 a été appliquée ensuite dans `app/services/video_frames.py`).

## 🚧 Unfinished Work & Technical Failures
- **Blocker / Failure Explanation**: Aucun blocage technique. Autorisation accordée par le mainteneur (`.gouvernance/accompanied-agent.md`) pour la livraison sur `fix/prompt-sanitizer-video-thumbnails` : commit, `.githooks/pre-push`, push et ouverture de la Pull Request pour revue en ligne.

## 👉 Handover Directives for the Next Agent
1. **Target File**: `.gouvernance/review-policy.md`
2. **Immediate Action**: Inspecter 100 % des commentaires complets de CodeRabbit, Greptile, Codex et des workflows CI sur la PR de `fix/prompt-sanitizer-video-thumbnails`, corriger et résoudre tous les fils avant fusion par le mainteneur.
3. **Verification Command**: `gh pr view --comments && git status && /home/instructeur/.venvs/colab-ai-studio/bin/pytest tests/ -q`
