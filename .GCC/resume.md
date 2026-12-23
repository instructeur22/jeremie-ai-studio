# Session Handoff

## 🎯 Functional Outcome & Task Reality
- **Requested Task**: Télécharger, configurer, benchmarker sur GPU local (`RTX 5000 Ada 16 Go`) puis intégrer **`LTX-2.5 22B Heretic`** (`ltx-2.5-heretic`) et **`LongCat-Avatar-1.5` (2 orateurs)** (`longcat-avatar-1.5`) dans Jeremie AI Studio ; nettoyer les 2 fichiers téléchargés inutilisés (`~2.9 Go`) ; tester `blocks_to_swap=16` ; livrer et fusionner les PRs #73 puis #74 (sync `.GCC/` + guide modèles).
- **Functional Status**: SUCCESS (`main` = `0b53c83`, PRs #73 et #74 fusionnées, services live `4/4 active`, `10` modèles exposés). État runtime revérifié le 2026-12-23 : `27` générations, `3` projets, `17` personnages.
- **Behavioral Proof**:
  - **Benchmarks GPU réels (2026-12-23, `RTX 5000 Ada 15 352 MiB`)** :
    - `LongCat-Avatar-1.5` 2 orateurs FR (`480×832 @ 25 fps`, `3.88s`, `97` f, `8 steps`) :
      - `blocks_to_swap=30` : **`499.04s`** (`442s` sampling), `max_reserved=10.281 GB` (`peak_vram=10 842 MiB`), séparation stricte gauche/droite vérifiée visuellement (`longcat_mouths_2x.png`).
      - `blocks_to_swap=16` : **`504.21s`** (`446s` sampling), `max_reserved=13.625 GB` (`peak_vram=14 272 MiB`) → **`bs=30` conservé** (goulot `sdpa`, `+3.34 Go` de marge VRAM).
    - `LTX-2.5` standard vs `Heretic` (`704×1280 @ 24 fps`, `5.04s`, `121` f, seed `777123`, scène confrontation dramatique) :
      - Standard (`gemma4_12b_ltx25-int8`) : `152.59s` (run à froid, TE staged `12 499 MB`), `peak_vram=14 644 MiB` (adoucit l'action demandée).
      - Heretic (`diverofdark` INT8 ConvRot) : `94.53s` (run à chaud, TE staged `14 612 MB`), `peak_vram=14 648 MiB` (respect net de la fente et du recul brusque).
  - **Catalogue live vérifié (`GET /api/models`)** : `11` modèles (`ltx-2.5`, `ltx-2.5-heretic`, `minimax-h3`, `flux-2-klein-9b`, `qwen4-35b-a3b`, `flashvsr-upscale`, `ultrasharp-v2`, `latentsync`, `longcat-avatar-1.5`, `wan2.2-s2v`, `acestep-1.5`).
  - **Estimations GPU vérifiées (`POST /api/generate/estimate`)** : `ltx-2.5-heretic` → `180s / 14.6 Go`, `longcat-avatar-1.5` → `500s / 10.8 Go`.
  - **Nettoyage disque vérifié** : suppression de `longcat-avatar-1.5-dmd_lora.safetensors` (`2.4G`) et `LongCat-Video-Avatar-vae.safetensors` (`485M`) ; `/home/instructeur/ComfyUI/models/` = **`123G`**, espace libre `/` = **`758G`**.
  - **État données runtime (2026-12-23, revérifié)** : `3` projets (`proj_d149a07e` *premiere série*, `proj_c973ed08` *La Couronne d'Ananas*, `proj_aa15823a` *La Clinique de Rodrigo*), `17` personnages (`data/characters.json`), **`27` générations** (`data/generations.json`). Masters enregistrés : `episode01_v6_master` (`gen_d86eab82e4`), `episode02_v4_master`, `episode03_v3_master`, `episode04_v1_master`, `s2_episode01_v2` → `s2_episode04_v1`, `s3_episode01_v1_master` (`gen_14949b230b`).

## ⚡ Technical Diffs / Atomic Modifications
- **PR #73 (`feat/ltx-heretic-and-longcat-multi`, fusionnée `35600b7`)** : `19 files changed, 1739 insertions(+), 61 deletions(-)` (commits `b5734b8`, `d78a503`, `6a28e17`).
  - Backend : `app/models/domain.py` (`characterVoiceStyles`, `characterVoiceSamplePaths`), `app/local_worker/catalog.py` (`_is_ltx25_heretic_ready`, `_is_longcat_avatar_ready`, `max_audio_refs`, `supports_video_ref`), `app/local_worker/graphs.py` (`text_encoder_name`, `compute_longcat_frame_count`, `configure_longcat_avatar_graph`), `app/local_worker/comfyui_runner.py` (`_ltx25_text_encoder_for_model`, `_resolve_ltx25_i2v_path`), `app/local_worker/server.py`, `app/local_worker/lipsync_runner.py`, `app/services/lipsync_dubber.py`, `app/services/longcat_avatar.py` (encodeur PNG pure stdlib `zlib`/`struct`, budget total 2 pistes, retry/interrupt/cleanup sûr), `app/services/media_refs.py` (garde anti-traversal `is_relative_to`), `app/services/task_orchestrator.py` (`_resolve_ordered_voice_ids`, préservation positionnelle `audioRefs`, `overall_timeout=2500s`), `app/api/routes_generation.py`.
  - Frontend : `frontend/src/types/studio.ts`, `frontend/src/components/dock/dockMediaHelpers.ts`, `frontend/src/components/dock/conditioning/ConditioningTray.tsx`, `frontend/src/components/dock/FloatingPromptDock.tsx`.
  - Tests : `tests/unit/test_local_worker_catalog.py`, `tests/unit/test_local_worker_graphs.py`, `tests/unit/test_longcat_and_ltx_heretic.py`, `frontend/src/__tests__/longcat_multi_audio.test.tsx`.
- **Fichiers hors dépôt (`/home/instructeur/ComfyUI/`)** :
  - Poids ajoutés : `text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors` (`14.32 GiB`), `diffusion_models/LongCat-Avatar-15_comfy-Q4_K_M.gguf` (`12G`), `audio_encoders/whisper-large-v3.safetensors` (`2.9G`), `loras/longcat-avatar-1.5-dmd_lora_comfy.safetensors` (`1.2G`).
  - Workflows ajoutés : `_setup/LTX25_I2V_Heretic_api.json`, `_setup/LongCatAvatar15_Multi_api.json`, `_setup/LongCatAvatar15_Single_api.json`.
  - Correctifs `custom_nodes/ComfyUI-WanVideoWrapper/` : `nodes_sampler.py:1462`, `LongCat/nodes.py:54-57`, `wanvideo/modules/model.py:1185-1270`, `LongCat/layers.py:203-208`.
- **Branche active docs-only `docs/sync-gcc-and-model-guide`** : fusionnée via PR #74 (`0b53c83`) ; worktree propre sur `main`.

## 🛠️ Static Codebase Health
- **Verification Command Run**: `pre-push` complet (`gitleaks`, `pytest`, `vitest`, `npm audit`, `tsc --noEmit`, `dependency-cruiser`, `eslint --max-warnings=0`, `Semgrep`, `verify_workflows.py`) + CI PR #73 (`11/11`).
- **Linter/Compiler Status**: `gitleaks` (`160` commits, `0` leak), `pytest` (`358 passed, 1 warning in 65.16s`), Vitest complet vert, `npm audit` (`0` vulnérabilité), `dependency-cruiser` (`0` violation / `100` modules), `Semgrep` (`0` vulnérabilité), `CI` `11/11` vert (`ecc-tools`: `2 passed · 2 neutral · 0 failed`, `Governance`: `pass`, `CodeRabbit`: skipped `< 10 stars`), `frontend/dist` reconstruit (`✓ built in 20.28s`).

## 🚧 Unfinished Work & Technical Failures
- Aucun blocage applicatif ouvert.
- `dist-electron/` (gitignoré) n'a pas été reconstruit depuis les PRs précédentes.
- Aucune génération GPU complète de bout en bout n'a encore été déclenchée depuis l'UI web sur `ltx-2.5-heretic` / `longcat-avatar-1.5` (seulement benchmarks API ComfyUI directs + probes live `/api/models` et `/api/generate/estimate`).

## 👉 Handover Directives for the Next Agent
1. **Target Files**: `.GCC/main.md`, `.GCC/resume.md`, `GUIDE_MODELES.md`.
2. **Immediate Action**: accompagner l'utilisateur sur le test UI de `ltx-2.5-heretic` / `longcat-avatar-1.5` (aucune génération complète déclenchée depuis l'UI web à ce jour) ou sur la suite de la **Série 3** (*La Clinique de Rodrigo*, `proj_aa15823a` — Épisode 02, après le master `s3_episode01_v1_master.mp4`).
3. **Verification Command**: `systemctl --user is-active comfyui jeremie-worker jeremie-backend jeremie-frontend && curl -sS http://127.0.0.1:8000/api/health`.
