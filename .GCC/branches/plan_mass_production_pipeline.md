# Execution Plan: Mass Production Pipeline (Closed-Mouth Base I2V -> Expressive French TTS -> LatentSync 1.6 -> SeedVR2 9:16 -> Master Concat)

## 🎯 Target Invariant & Pre-requisites

- **Target Invariant**:
  1. **Base vidéo muette & bouche fermée (`Wan 2.2` / `MiniMax H3`)**: Aucun personnage ne chante ni ne marmonne hors synchro sur les clips de base avant doublage. `MiniMax_H3_I2V` injecte les directives visuelles bouche fermée + `Audio:` strictement ambiant lorsque l'audio natif chanté/parlé n'est pas activé ; `Wan22_I2V_LightX2V` bloque explicitement `talking, speaking, singing, open mouth, moving lips` via son encodeur négatif (`node 10`).
  2. **TTS neural français / multilingue (`edge-tts` + `kokoro` / `chatterbox`)**: Le doublage ne retombe jamais silencieusement sur des bips sinusoïdaux en production (`require_neural=True`). Chaque personnage résout une voix expressive adaptée à son `voiceStyle` (et `voiceSamplePath` si défini).
  3. **Lip Sync neural réel (`LatentSync 1.6`)**: `latentsync` libère d'abord la VRAM ComfyUI (`POST /free`) puis exécute `/home/instructeur/tools/LatentSync/run_lipsync.py` (détection visage tolérante aux personnages 3D stylisés fruits/légumes avec lissage temporel des boîtes). `infinitetalk` (anciennement cassé par mismatch Wan 2.1/2.2) est routé vers `[I2V bouche fermée -> LatentSync 1.6]`.
  4. **Upscale `SeedVR2` 9:16 fonctionnel**: Utilisation du checkpoint repacked `seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors` (`positive_conditioning` + `negative_conditioning` intégrés), `chunking_mode: "auto"` (format V3 string), et calcul proportionnel 9:16/16:9 sans écrasement carré (`<= 1920x1080`).
  5. **Composition multi-personnages & assemblage épisode**: `NoctQ_V4_Edit_Direct` câble `images.image_1..image_4` depuis `imageRefs`. Un endpoint `/api/generate/concat` + le chaînage Storyboard (`startFrameRef` + `9:16` + bouton d'assemblage master) permettent de produire un épisode complet prêt à publier.
- **Pre-requisites**: ComfyUI `:8188`, Backend `:8000`, Worker `:8190`, Frontend `:5173`, `/home/instructeur/.local/bin/{ffmpeg,ffprobe}`, modèles `LatentSync` (`latentsync_unet.pt`, `whisper/tiny.pt`), `NoctQ V4`, `Wan 2.2`, `MiniMax H3`, `FLUX.1 Kontext`, `SeedVR2`.

## 🛠️ Step-by-Step Sequence

### Step 1: Validation terrain & réparation des workflows ComfyUI + LatentSync 1.6
- [x] `FLUX.1 Kontext` Edit validé en direct (`test_kontext_marcus_00001_.png`).
- [x] `Wan 2.2 I2V LightX2V` bouche fermée 9:16 validé en direct (`test_wan22_marcus_silent_00001_.mp4`).
- [x] `NoctQ V4` T2I portrait + Edit Multi-Ref (`Marcus` + `Stella`) validés en direct (`test_stella_sheet_00001_.png`, `test_noctq_multichar_916_00001_.png`).
- [x] `SeedVR2` 9:16 (`seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors` + `chunking_mode: "auto"` + `SeedVR2_Video_Upscale_api.json`) validé en direct (`gen_af62f8e4c4.mp4` : `1064×1920`, `24fps`, `10.125s`, audio préservé).
- [x] `LatentSync 1.6` venv finalisé, wrapper `/home/instructeur/tools/LatentSync/run_lipsync.py` créé et testé sur `gen_94d180d257.mp4` + `plan_01_marcus.mp3` (`detected=169, held=0, fallback=0`) et en portrait live sur `:8000` (`gen_bafd6b4040.mp4`, `480×832`, `4.28s`, `mean=-21.1 dB`) avec inspection visuelle de frames.

### Step 2: TTS Neural Français + Lip Sync LatentSync 1.6 (`audio_weaver.py`, `lipsync_dubber.py`, `tts_infer.py`)
- [x] Mettre à jour `/home/instructeur/ComfyUI/_setup/tts_infer.py` et `app/services/audio_weaver.py` : support natif `edge-tts`, mappage `voiceStyle`, mode `require_neural` sans bips silencieux en prod, et compatibilité d'appel avec `voice_sample_path`.
- [x] Mettre à jour `app/services/lipsync_dubber.py` : exécution `LatentSync 1.6` avec `/free` ComfyUI + détection d'orientation via `ffprobe` (sans dépendance `PIL` sur le venv worker) + remplacement d'`infinitetalk` par `[I2V silencieux -> LatentSync 1.6]`.
- [x] Étendre la couverture unitaire (`tests/unit/test_lipsync_dubber.py`, `tests/unit/test_video_fluidity_and_audio.py`, `tests/unit/test_production_pipeline_fixes.py`).

### Step 3: Worker GPU & Orchestration Backend (`server.py`, `story_director.py`, `video_postprocess.py`, `routes_generation.py`)
- [x] `server.py` : garde-fous bouche fermée (`Wan 2.2` / `MiniMax H3`), `NoctQ_V4_Edit_Direct` 1–4 `imageRefs` (`maxImageRefs: 4` exposé pour `noctq-v4`), `SeedVR2` 9:16 proportionnel + détection dimensions via `ffprobe`, et `LatentSync 1.6` réel.
- [x] `routes_generation.py` & `video_postprocess.py` : endpoint `POST /api/generate/concat` + contrôle préalable d'homogénéité codec/résolution/FPS/fréquence audio évitant toute dérive `-c copy` sur flux hétérogènes via `filter_complex` normalisé.
- [x] Ajouter les tests unitaires & API (`tests/unit/test_production_pipeline_fixes.py`, `tests/api/test_concat_api.py`).

### Step 4: Frontend Studio & Production en Masse (`App.tsx`, `StoryboardTimeline.tsx`, `apiClient.ts`)
- [x] Corriger `App.tsx` (conservation `9:16` par défaut, chaînage séquentiel via `storyChaining.ts`, auto-concaténation finale et préservation de `taskId` / `outputUrl`).
- [x] Exposer les pilules ratio (`9:16`, `16:9`, `1:1`) et le bouton `"Assembler l'épisode (N)"` sur `StoryboardTimeline.tsx` & `apiClient.concatGenerations`.
- [x] Étendre les tests frontend (`storyboard_timeline.test.tsx`, `api_client.test.ts`).

### Step 5: Redémarrage des services, tests live E2E et vérification séquentielle complète
- [x] Redémarrer `jeremie-worker`, `jeremie-backend`, `jeremie-frontend` (`active`, `/api/health` sain sur `RTX 5000 Ada`).
- [x] Valider en direct sur `http://127.0.0.1:8000` : `noctq-v4` Multi-Ref (`gen_1684e51041`), `latentsync` portrait (`gen_bafd6b4040`), `wan-2.2-i2v` bouche fermée (`gen_5275ff2063`), `seedvr2-upscale` 9:16 (`gen_af62f8e4c4`), et `/api/generate/concat` hétérogène (`gen_566eb1477b` : `9.36s`, `25fps`, `48kHz stéréo`) avec contrôle `ffprobe` + inspection visuelle des frames extraites.
- [x] Exécuter la suite complète : `py_compile + ruff check app/ tests/ scripts/` (`All checks passed!`), `pytest tests/ -q` (`257 passed, 1 warning in 137.52s`), `tsc --noEmit` + `eslint src/ --max-warnings=0` + `vitest run` (`20 fichiers / 153 tests passés`), `depcruise` (`0` violation sur `97` modules / `370` dépendances), `npm run build:frontend` (`✓ built in 25.77s`).
