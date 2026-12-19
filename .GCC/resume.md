# Session Handoff

## 🎯 Functional Outcome & Task Reality
- **Requested Task**: Validation terrain des estimations GPU (PR #59) puis recalibration des constantes et investigation du timeout LatentSync.
- **Functional Status**: SUCCESS pour le code (PR #62 fusionnée) ; la revalidation `latentsync` via l'application reste à faire.
- **Behavioral Proof**:
  - Mesures : klein 19 s froid / 2 s chaud (est. 17–25 s), flashvsr 1080p 373 s (est. 30 s), ltx-2.5 720p 124 s (est. 180 s), audio 30 s 13 s (est. 10 s), latentsync échec ×2 (timeout 900 s).
  - RCA LatentSync : la diffusion MultiDiffusion est indexée sur les frames d'audio (audio 2 s → 52 frames ; audio 5 s → 127 frames, 11 fenêtres). Preuve après borne : audio 5 s, 20 steps, guidance 1,6 → **254 s**, `EXIT=0`, `out5s_20steps.mp4` produit.
  - PR [#62](https://github.com/instructeur22/jeremie-ai-studio/pull/62) fusionnée : `main` = `bfbd0f8` (merge commit), 12 checks CI verts.

## ⚡ Technical Diffs / Atomic Modifications
- **File**: `app/api/routes_generation.py`
- **Scope**: `estimate_workload` (branches upscale, audio, image klein)
- **Exact Technical Change**: flashvsr 30 → 370 s (740 s 4K, détection `4k`/`2160`) ; VRAM audio 6,2 → 12,1 Go ; klein unifié à 20 s (hi-res 25 → 20) avec commentaire froid/chaud.
- **File**: `app/services/lipsync_dubber.py`
- **Scope**: `_trim_vocal_to_video_duration` (nouveau), `_prepare_vocal_track`, `dub_video_with_audio_or_speech`
- **Exact Technical Change**: borne de la piste vocale (audio fourni **et** TTS) à la durée vidéo, probe ffprobe d'abord (no-op si audio plus court), `run_subprocess_cancellable` 120 s + `cancel_event`, erreur explicite si ffmpeg absent, cap désactivé (`0.0`) si la durée vidéo n'a pas pu être mesurée.
- **File**: `tests/unit/test_sota_2026_upgrades.py`, `tests/unit/test_lipsync_dubber.py`
- **Exact Technical Change**: assertions 370/740 s, VRAM audio 12,1, klein 20/20 ; tests cap uploadé + TTS, no-op (durée 0/NaN/audio court), ffmpeg manquant, durée réelle via ffprobe.

## 🛠️ Static Codebase Health
- **Verification Command Run**: `pytest tests/ -q && npm --prefix frontend test -- --run && ruff check .` + pre-push complet.
- **Linter/Compiler Status**: `308 passed` (pytest), `156 passed` (Vitest, 20 fichiers), `All checks passed!` (ruff), tsc/eslint/depcruise/Semgrep/`npm audit` (0 vuln) verts en pre-push.

## 🚧 Unfinished Work & Technical Failures
- **Blocker / Failure Explanation**:
  - `latentsync` via l'application pas encore revalidé : les services en mémoire tournent sur le code d'avant la PR #62 ; redémarrer `jeremie-backend` et `jeremie-worker` avant le prochain essai UI.
  - Variantes non mesurées : T4 en 1080p (facteur 1,45) et T3 en 4K (740 s = extrapolation ×2).
  - Environnement : la VM WSL s'arrête à chaque inactivité (`vmIdleTimeout=-1` non honoré par WSL 3.0.5) → runs longs orphelins ; contourner avec `wsl -d Ubuntu -e sleep 3600` pendant les runs.

## 👉 Handover Directives for the Next Agent
1. **Target File**: `.GCC/branches/plan_gpu_estimate_validation.md`
2. **Immediate Action**: redémarrer les services (`systemctl --user restart jeremie-backend jeremie-worker`), rejouer un `latentsync` court via l'UI (portrait + audio ≤ durée vidéo) pour valider la correction de bout en bout, puis demander au mainteneur l'archivage du plan.
3. **Verification Command**: `pytest tests/ -q && npm --prefix frontend test -- --run` et `curl -s http://127.0.0.1:8190/health`.
