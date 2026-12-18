# Execution Plan: Video Fluidity (48 fps + Native H3 Audio + Remix Steps) & Wan 2.2 NoctQ Keyframe Bridge

## 📋 Target Invariant & Pre-requisites

- **Target Invariant**:
  1. **Fluidité vidéo (`MiniMax H3` & `Wan 2.2`)** : Les sorties vidéo générées (hors lipsync déjà calibré) appliquent par défaut une interpolation optique FFmpeg `minterpolate` vers `48 fps` (pilotable par `parameters.frameRate`, défaut `'48fps'`). L'audio stéréo natif de `MiniMax H3` (`VAEDecodeAudio`) est intégralement préservé lorsqu'aucun dialogue cité TTS (`extract_dialogues`) n'est demandé dans le prompt ; l'audio synthétique de `audio_weaver` ne s'active que pour les modèles muets (`wan-2.2-i2v`, etc.) ou en présence de dialogues TTS explicites, sans tronquer la piste vidéo (`-shortest` remplacé par une durée de WAV alignée à celle de la vidéo). Dans `FloatingPromptDock`, l'action **Réutiliser (Remix)** fusionne les paramètres sans laisser `null`/`undefined` écraser `steps: 25` ni `frameRate: '48fps'`.
  2. **Wan 2.2 (`wan-2.2-i2v`) sans image de départ & borne native 5 s / 81 frames** : Aucun appel `WanImageToVideo` (`node 12`) n'est jamais soumis à ComfyUI sans `start_image` (`node 11 LoadImage`). Lorsque `wan-2.2-i2v` est invoqué sans image de départ (T2V), le worker génère automatiquement la 1ʳᵉ image clé via `NoctQ_V4_api.json` avec le prompt, le ratio d'aspect et la graine de la tâche. Chaque segment `Wan 2.2` est borné à son horizon natif de `5.0s` (`81` frames @ `16 fps`) ; une durée demandée supérieure à `5s` (`10s` en clip simple ou timeline `auto` via `StoryDirector`) est automatiquement découpée et chaînée par segments de ≤ `5s` via extraction de dernière image (`extract_last_frame`) puis concaténée avant l'interpolation `48fps`.
- **Pre-requisites**: `main` à `5dc7152` (PRs #23 et #24 fusionnées), `/home/instructeur/.local/bin/{ffmpeg,ffprobe}`, workflows ComfyUI `MiniMax_H3_{T2V,I2V}_Heretic_api.json`, `Wan22_I2V_LightX2V_api.json` et `noctq/NoctQ_V4_api.json` présents sur l'hôte.

## 🛠️ Step-by-Step Sequence

### Step 1: Post-traitement vidéo `app/services/video_postprocess.py`, audio natif (`task_kind.py` + `audio_weaver.py`) et tests TDD

- [x] **Action**: Exposer `resolve_ffmpeg_bin` / `resolve_ffprobe_bin` / `run_subprocess_cancellable` / `probe_video_info` / `interpolate_video_fps_ffmpeg` / `concat_video_segments_ffmpeg` dans `app/services/video_postprocess.py` (réutilisés par `video_frames.py`, `audio_weaver.py`, `lipsync_dubber.py`). Étendre `should_weave_audio` (`app/services/task_kind.py`) avec `model_id` et `has_spoken_dialogues` pour préserver l'audio natif MiniMax H3 hors dialogues TTS explicites (`extract_dialogues`) et même si le TTS externe échoue. Corriger `audio_weaver.py` (`weave_audio_into_video_segment`) pour mesurer la durée vidéo réelle, borner `apad=whole_dur=...` et ne plus tronquer les dernières frames ni écraser l'audio stéréo natif MiniMax H3.
- [x] **Verify**: `/home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q`
- **Verification Proof**:

```text
All checks passed!
........................................................................ [ 30%]
........................................................................ [ 61%]
........................................................................ [ 91%]
....................                                                     [100%]
236 passed, 1 warning in 45.53s
```

### Step 2: Worker `app/local_worker/server.py` & orchestrateur `task_orchestrator.py` / `routes_generation.py`

- [x] **Action**:
  - Sur `TaskOrchestrator` (`app/services/task_orchestrator.py`) et `estimate_workload` (`app/api/routes_generation.py`) : borner `max_segment_sec=5.0` pour tout modèle contenant `wan` lors de la découpe timeline `auto`/scriptée, refléter `numSegments` dans `/api/generate/estimate` et garder `total_duration_sec` avec `math.isfinite`.
  - Sur `app/local_worker/server.py` :
    - Déclarer `fps: ["Same as source", "24fps", "48fps", "60fps"]` dans `_discover_local_models` pour `minimax-h3` et `wan-2.2-i2v`.
    - Extraire la génération automatique de 1ʳᵉ image clé `_generate_noctq_start_frame` via `NoctQ_V4_api.json` quand `wan-2.2-i2v` n'a pas de `startFrame`/`imageRefs`.
    - Borner `WanImageToVideo.inputs.length` à `81` (`min(seg_dur, 5.0) * 16`), et lorsque Case 2 `use_wan22_single` demande `dur_val > 5.0` (ex. `10s`), enchaîner `ceil(dur_val / 5.0)` passes I2V de `<= 5s` via `_extract_last_frame_ffmpeg` puis concaténer avec `concat_video_segments_ffmpeg`.
    - Appliquer `interpolate_video_fps_ffmpeg` (`resolve_target_fps(..., default_fps=48)`), `should_weave_audio(..., model_id=mid, has_spoken_dialogues=...)` et la capture `asyncio.CancelledError` dans `_execute_inference_task`.
- [x] **Verify**: `/home/instructeur/.venvs/jeremie-ai-studio/bin/python -m py_compile .github/scripts/*.py app/services/*.py app/local_worker/*.py app/api/*.py tests/unit/test_wan_t2i_and_video_fluidity.py && /home/instructeur/.venvs/jeremie-ai-studio/bin/ruff check . && /home/instructeur/.venvs/jeremie-ai-studio/bin/pytest tests/ -q`
- **Verification Proof**:

```text
All checks passed!
236 passed, 1 warning in 45.53s
```

### Step 3: Frontend Dock — `frameRate: '48fps'` par défaut et fusion Remix non destructrice (`steps: 25`)

- [x] **Action**:
  - Dans `frontend/src/components/dock/dockMediaHelpers.ts` : ajouter `frameRate: '48fps'` dans `DEFAULT_PARAMS` et exporter `mergeRemixParameters(base, remix)` en filtrant `null`/`undefined`.
  - Dans `frontend/src/components/dock/FloatingPromptDock.tsx`, `ParameterRegistry.tsx` et `FineSettingsPopover.tsx` : utiliser `mergeRemixParameters` dans l'effet `remixContext`, exposer le choix `frameRate` (`['Same as source', '24fps', '48fps', '60fps']`, affiché `Natif`, `24fps`, `48fps`, `60fps`) dans `FineSettingsPopover` en mode `video` et dans `handleSubmit`.
  - Étendre `frontend/src/__tests__/dock_capabilities.test.tsx` et `frontend/src/__tests__/prompt_dock_google_flow.test.tsx`.
- [x] **Verify**: `(cd frontend && npx tsc --noEmit && npx eslint . --max-warnings=0) && npm --prefix frontend test -- --run && ./frontend/node_modules/.bin/depcruise frontend/src --config .dependency-cruiser.cjs && npm run build:frontend`
- **Verification Proof**:

```text
(cd frontend && npx tsc --noEmit && npx eslint . --max-warnings=0) -> exit 0
Test Files  20 passed (20)
     Tests  147 passed (147)
  Duration  43.23s
✔ no dependency violations found (97 modules, 369 dependencies cruised)
✓ 1683 modules transformed.
dist/index.html                   1.28 kB │ gzip:   0.65 kB
dist/assets/index-Pdkl-PxO.css   69.72 kB │ gzip:  11.52 kB
dist/assets/index-Cc6VM1PJ.js   511.72 kB │ gzip: 139.40 kB
✓ built in 21.19s
```

### Step 4: Validation locale, redémarrage des services systemd, revue IA locale & PR

- [x] **Action**: Redémarrer `jeremie-worker`, `jeremie-backend` et `jeremie-frontend`, vérifier les endpoints `/api/health` et `/api/models`, finaliser la revue locale (`code-reviewer`) et synchroniser `.GCC/` avant livraison PR.
- [x] **Verify**: `systemctl --user is-active jeremie-worker jeremie-backend jeremie-frontend && curl -sS http://127.0.0.1:8000/api/health`
- **Verification Proof**:

```text
active
active
active
{"status":"healthy","service":"Jeremie AI Studio Local Backend","version":"1.0.0","host":{"cpu":"Intel Core i9-13950HX","cpuRaw":"13th Gen Intel(R) Core(TM) i9-13950HX","threads":32,"physicalCores":16,"ram":"52.9 Go","ramAvailableGb":41.2,"gpu":null},"executionMode":"local","worker":{"reachable":true,"latencyMs":115.7,"gpu":"NVIDIA RTX 5000 Ada Generation Laptop GPU","vramFreeMb":15352.0,"error":null}}
[('minimax-h3', ['Same as source', '24fps', '48fps', '60fps']), ('wan-2.2-i2v', ['Same as source', '24fps', '48fps', '60fps'])]
```

### Step 5: Correctifs post-essai live (persistance `completedSegments` hors `worker_staging` & garde Remix `chaining`)

- [x] **Action**:
  - Dans `app/services/task_orchestrator.py` :
    - Router systématiquement les fichiers locaux des plans chaînés (`completedSegments`) via `self._media_store.save_media(...)` dans `outputs/projects/<id>/` (ou `storagePath` projet) dès que le fichier source (ex. `data/worker_staging/...`) n'est pas déjà dans le dossier de destination autorisé, évitant ainsi les `404` sur `/api/generations/{id}/file`.
    - Mettre à jour `parameters.duration` avec `seg_dur` (`5s`) pour `Plan 1/N` (`idx == 1` et `total_segs > 1`), pas uniquement les sous-générations `_p02+`.
    - Protéger `is_auto_timeline` pour qu'une durée fixe explicite (`5s` / `10s`) sans script multi-plans explicite (`Plan 1: ... Plan 2: ...`) ignore un `chaining=True` résiduel (et nettoie `params.chaining` / `params.scriptPlan`), tout en ne positionnant `params.chaining = True` que lorsque `len(script_plan.segments) > 1`.
  - Dans `frontend/src/components/dock/dockMediaHelpers.ts` : filtrer les métadonnées transitoires d'orchestration (`chaining`, `scriptPlan`, `characterAnchors`) dans `mergeRemixParameters`.
  - Tests de régression ajoutés dans `tests/unit/test_wan_t2i_and_video_fluidity.py` et `frontend/src/__tests__/dock_capabilities.test.tsx`.
- [x] **Verify**: suite séquentielle complète (`py_compile`, `ruff`, `pytest`, `tsc`, `eslint`, `vitest`, `depcruise`, `build:frontend`) + redémarrage systemd + `/api/health` et `/api/models`.
- **Verification Proof**:

```text
py_compile + ruff check . -> All checks passed!
pytest tests/ -q -> 240 passed, 1 warning in 45.91s
tsc --noEmit && eslint . --max-warnings=0 -> exit 0
npm --prefix frontend test -- --run -> Test Files 20 passed (20), Tests 148 passed (148) in 45.80s
depcruise -> ✔ no dependency violations found (97 modules, 369 dependencies cruised)
npm run build:frontend -> ✓ built in 21.48s
systemctl --user is-active -> active / active / active
```

### Step 6: Durcissement suite à la passe `code-reviewer` (confinement `worker_staging`, streaming 64 Kio & bornes non finies)

- [x] **Action**:
  - Dans `app/services/task_orchestrator.py` : extraction de `_persist_segment_media` et `_async_iter_file_chunks` avec confinement strict des chemins locaux (uniquement lorsque `target_worker_url` est le worker local, extension média autorisée et chemin sous `worker_staging`/`outputs`/`dest_dir`, taille > 0), streaming asynchrone 64 Kio via `MediaFileStore64k` (`stream_write_temp` / `stage_operation` / `publish_no_replace` / `commit_operation` et `abort_and_compensate` en cas d'erreur), échec propre sans carte `COMPLETED` vide si un segment manque, vérification `len(synced_segments) == expected_total`, événement SSE `completed` complet (`filePath` + `generation`), garde `is_video_gen` sur `is_auto_timeline`, et déduplication de `directives_block` dans `_apply_prompt_modifiers`.
  - Dans `app/local_worker/server.py` : extraction `_is_wan22_ready()` (portabilité via `_COMFYUI_DIR`), exposition conditionnelle de `wan-2.2-i2v`, erreur `RuntimeError` explicite si les poids Wan 2.2 sont absents (zéro repli silencieux vers MiniMax H3), gardes `math.isfinite` sur `duration`/`seg_dur` et utilisation de `_STUDIO_UPLOADS_DIR`.
  - Dans `frontend/src/components/dock/FloatingPromptDock.tsx` : réinitialisation de `references` lors d'un Remix pour éviter les fuites de `startFrame`/`imageRefs`.
  - Extension de `tests/unit/test_wan_t2i_and_video_fluidity.py` et `frontend/src/__tests__/prompt_dock_google_flow.test.tsx`.

## ⚠️ Mitigations & Edge Cases

- **Risk**: `minterpolate` à `48fps` ou `60fps` ajoute ~25–35 s de temps CPU post-génération ou échoue sur un flux corrompu ; risque d'écraser l'original en cas d'annulation.
- **Mitigation**: Travail dans un répertoire temporaire + remplacement atomique (`shutil.copy2` / `os.replace`) ; contrôle d'annulation avant/après interpolation ; repli propre sans échec fatal si FFmpeg est absent dans un environnement de test minimal.
- **Risk**: `NoctQ_V4_api.json` ou les poids `NoctQ_V4_int8_convrot.safetensors` sont absents lors de tests unitaires isolés.
- **Mitigation**: Helper dédié `_generate_noctq_start_frame` vérifiant la présence du workflow et mockable proprement en test, générant une image PNG au ratio exact de la requête Wan (`16:9` -> `1344x768`, `9:16` -> `768x1344`, `1:1` -> `1024x1024`, `4:3` -> `1152x864`, `3:4` -> `864x1152`) et levant une erreur explicite si ni image ni `NoctQ V4` ne sont disponibles plutôt que de lancer `WanImageToVideo` sans `start_image`.
