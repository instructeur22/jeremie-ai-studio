# Session Handoff

## 🎯 Functional Outcome & Task Reality
- **Requested Task**: (1) Activer la fluidité vidéo à **48 fps** par interpolation optique (`frameRate` réglable, avec option `'Same as source'`), préserver l'audio natif **MiniMax H3** (`VAEDecodeAudio`) hors dialogues TTS explicites et empêcher **Réutiliser (Remix)** d'écraser `steps: 25` ; (2) Conditionner **Wan 2.2 (`wan-2.2-i2v`)** sans image de départ via une 1ʳᵉ image clé **NoctQ V4**, borner chaque segment Wan à **5 s / 81 frames** avec chaînage automatique au-delà de 5 s, et corriger les cartes vides `Plan 1/2` / `Plan 2/2` (`404` sur `data/worker_staging`, fuite `chaining`/références lors d'un Remix et durcissements sécurité/fiabilité `code-reviewer`).
- **Functional Status**: PR #25 (Lot 1 — fluidité 48 fps, audio H3 natif, dock Remix) fusionnée sur `main` (`6b60b82`, `v1.6.0`) ; passe `code-reviewer` locale `APPROVED` ; Lot 2 (`fix/video-fluidity-wan-t2i-bridge` : passerelle NoctQ V4 -> Wan 2.2, chaînage 81 frames, persistance 64 Kio et `tests/unit/test_wan_t2i_and_video_fluidity.py`) prêt pour push et PR #26.
- **Behavioral Proof**:
  - `tests/unit/test_video_fluidity_and_audio.py` (fusionné en PR #25) et `tests/unit/test_wan_t2i_and_video_fluidity.py` valident en conditions réelles FFmpeg/FFprobe et API FastAPI/Worker : interpolation `48fps`, concaténation multi-segments Wan `5s` + `5s`, préservation de l'audio stéréo natif MiniMax H3 (y compris si TTS échoue), génération NoctQ V4 `1344x768` devant Wan 2.2 I2V, échec propre sans NoctQ V4 ni poids Wan 2.2, bornage `math.isfinite`, confinement local strict + streaming 64 Kio `MediaFileStore64k` des `completedSegments` (`GET /api/generations/{id}/file` -> `200`), rejet d'un chemin `.env` hors racine et purge d'un `chaining` hérité sur durée fixe `10s`.
  - Les trois services systemd (`jeremie-worker`, `jeremie-backend`, `jeremie-frontend`) sont `active` après rebuild `frontend/dist`, `/api/health` retourne `"healthy"`, et `GET /api/models` expose `fps: ['Same as source', '24fps', '48fps', '60fps']` sur `minimax-h3` et `wan-2.2-i2v`.

## ⚡ Technical Diffs / Atomic Modifications
- **File**: `app/services/video_postprocess.py`, `app/services/video_frames.py`, `app/services/lipsync_dubber.py`
- **Scope**: `resolve_ffmpeg_bin`, `resolve_ffprobe_bin`, `run_subprocess_cancellable`, `atomic_copy_replace`, `parse_frame_rate`, `resolve_target_fps`, `probe_video_info`, `interpolate_video_fps_ffmpeg`, `concat_video_segments_ffmpeg`.
- **Exact Technical Change**: Post-traitement FFmpeg/FFprobe partagé avec annulation coopérative, remplacement atomique et interpolation optique `minterpolate` vers `48fps` (plafonné `60fps`, désactivable via `'Same as source'`).

- **File**: `app/services/task_kind.py`, `app/services/audio_weaver.py`
- **Scope**: `is_video_task`, `model_has_native_audio`, `should_weave_audio`, `weave_audio_into_video_segment`.
- **Exact Technical Change**: Préservation de l'audio natif MiniMax H3 hors dialogues TTS explicites (`extract_dialogues`), alignement WAV sur durée vidéo (`apad=whole_dur=...`) sans troncature de frames.

- **File**: `app/colab_worker/server.py`, `app/services/task_orchestrator.py`, `app/api/routes_generation.py`
- **Scope**: `_is_wan22_ready`, `_discover_local_models`, `compute_wan_segment_frames`, `split_wan_durations`, `_generate_noctq_start_frame`, `configure_wan22_graph`, `_persist_segment_media`, `_async_iter_file_chunks`, `submit_generation`, `_run_task`.
- **Exact Technical Change**: Pont automatique NoctQ V4 -> Wan 2.2 I2V, borne `81` frames / `5.0s`, échec explicite sans Wan 2.2, gardes `math.isfinite`, confinement local + streaming 64 Kio `MediaFileStore64k` des `completedSegments`, rejet séquences incomplètes, garde `is_video_gen` sur `is_auto_timeline`, déduplication `directives_block` et protection contre `chaining` résiduel de Remix.

- **File**: `frontend/src/components/dock/dockMediaHelpers.ts`, `frontend/src/components/dock/FloatingPromptDock.tsx`, `frontend/src/components/dock/ParameterRegistry.tsx`, `frontend/src/components/dock/controls/FineSettingsPopover.tsx`
- **Scope**: `DEFAULT_PARAMS`, `mergeRemixParameters`, effet `remixContext`, sélecteur `frameRate` dans `FineSettingsPopover`.
- **Exact Technical Change**: Défaut `frameRate: '48fps'`, fusion Remix filtrant `null`/`undefined` + `chaining`/`scriptPlan`/`characterAnchors`, réinitialisation des `references` au Remix, boutons FPS en mode `video`.

## 🛠️ Static Codebase Health
- **Verification Command Run**: `py_compile + ruff check . && pytest tests/ -q && (cd frontend && npx tsc --noEmit && npx eslint . --max-warnings=0) && npm --prefix frontend test -- --run && ./frontend/node_modules/.bin/depcruise frontend/src --config .dependency-cruiser.cjs && npm run build:frontend`
- **Linter/Compiler Status**: `All checks passed!`, `240 passed, 1 warning in 45.91s`, `tsc` + `eslint --max-warnings=0` exit `0`, `Test Files 20 passed (20)` / `Tests 148 passed (148)` in `45.80s`, `✔ no dependency violations found (97 modules, 369 dependencies cruised)`, `✓ built in 21.48s`.

## 🚧 Unfinished Work & Technical Failures
- PR #26 (`fix/video-fluidity-wan-t2i-bridge`, Lot 2) à pousser et soumettre à relecture complète (CI + bots CodeRabbit / Greptile) avant merge humain sur `main`.

## 👉 Handover Directives for the Next Agent
1. **Target File**: `.GCC/branches/plan_video_fluidity_wan_t2i.md`
2. **Immediate Action**: Finaliser la relecture et la fusion humaine de la PR #26 (`fix/video-fluidity-wan-t2i-bridge`) puis archiver `plan_video_fluidity_wan_t2i.md` sur confirmation écrite du mainteneur.
3. **Verification Command**: `systemctl --user is-active jeremie-worker jeremie-backend jeremie-frontend && curl -sS http://127.0.0.1:8000/api/health`
