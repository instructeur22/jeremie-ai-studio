# Execution Plan: MiniMax H3 seul moteur vidéo — retrait LTX-2.5 (standard + Heretic)

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: MiniMax H3 reste le seul moteur vidéo du catalogue et des chemins de repli (T2V/I2V natif audio, segment 5 s, lip-sync portrait via Wan 2.2 I2V → LatentSync). Aucune chaîne vidéo ne doit référencer `ltx-2.5` / `ltx-2.5-heretic` après le retrait ; suite pytest/Vitest verte à chaque step ; budget PR ≤ 2000 LoC de code.
- **Pre-requisites**: A/B terrain déjà fait et tranché par le mainteneur (« je confirme MiniMax H3 comme gardé ») — `outputs/2026-12-24/gen_f2b681d083.mp4` (LTX heretic) vs `gen_2ca93e4e82.mp4` (H3, wardrobe stable, visages nets). Inventaire disque + références code fait en lecture seule. `main` = `b376543`, worktree propre. WSL : `/home/instructeur/.venvs/jeremie-ai-studio/bin/pytest`. Wan 2.2 I2V reste au catalogue (repli lip-sync non bloquant après re-câblage sur Wan seul).

## 🛠️ Step-by-Step Sequence

### Step 1: Purge station — poids LTX + workflows
- [ ] **Action**: Supprimer les 6 poids (~44,7 Go, aucun partage avec le stack H3) : `models/diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf` (14 G), `models/text_encoders/gemma4_12b_ltx25-int8.safetensors` (13 G), `models/text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors` (15 G), `models/vae/ltx-2.5-video-vae-bf16.safetensors` (1,4 G), `models/vae/ltx-2.5-audio-vae-bf16.safetensors` (348 M), `models/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors` (950 M) + workflows `_setup/LTX25_T2V_api.json`, `_setup/LTX25_I2V_api.json`, `_setup/LTX25_I2V_Heretic_api.json`. Vérifier qu'aucun autre modèle ne référence ces fichiers avant suppression.
- [x] **Action**: Suppression des 6 poids (~44,7 Go) + 3 workflows `_setup/LTX25_*_api.json` + résidu `_setup/sota_2026_finish_report.json` (rapport historique du script `finish_sota_2026.py`, aucun workflow actif ne référençait ces fichiers — vérifié avant purge).
- [x] **Verify**: `ls` des répertoires cibles après suppression + espace disque ; grep `_setup/*.json` pour `ltx`.
- **Verification Proof**:
```text
removed 'models/diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf'
removed 'models/text_encoders/gemma4_12b_ltx25-int8.safetensors'
removed 'models/text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors'
removed 'models/vae/ltx-2.5-video-vae-bf16.safetensors'
removed 'models/vae/ltx-2.5-audio-vae-bf16.safetensors'
removed 'models/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors'
removed '_setup/LTX25_T2V_api.json'
removed '_setup/LTX25_I2V_api.json'
removed '_setup/LTX25_I2V_Heretic_api.json'
removed '_setup/sota_2026_finish_report.json'
--- après purge ---
(aucun résidu ltx/gemma4 sur disque)
/dev/sdd       1007G  204G  753G  22% /
```

### Step 2: Retrait code backend + tests
- [ ] **Action**: Purger les références `ltx` dans : `app/local_worker/catalog.py` (`_is_ltx25_ready`, `_is_ltx25_heretic_ready`, 2 entrées catalogue), `app/local_worker/graphs.py` (`_LTX25_DIMS`, `compute_ltx25_segment_frames`, `configure_ltx25_graph`, garde audio L114 → `"minimax" in mid` seul), `app/local_worker/comfyui_runner.py` (62 refs — splice par marqueurs, `_LTX25_HERETIC_TE`, `_ltx25_text_encoder_for_model`, `_resolve_ltx25_i2v_path`), `app/local_worker/server.py` (clé `"ltx"` de `comfy_keys`), `app/services/task_kind.py` (L50/L56 → minimax seul pour native audio), `app/services/task_orchestrator.py` (segment max → règle H3), `app/api/routes_generation.py` (**default `modelId="ltx-2.5"` → `"minimax-h3"`, L189/L212 `wan|ltx`, L244 branche estimation**), `app/services/lipsync_dubber.py` (repli I2V portrait : retirer la chaîne Wan → LTX, garder Wan seul). Supprimer `tests/unit/test_longcat_and_ltx_heretic.py` (dédié) et traiter les 7 tests nommés dans les autres fichiers de test.
- [x] **Verify**: `pytest tests/ -q` + `ruff check .` ; `git grep -n 'ltx' -- app/ tests/` → 0 référence active.
- **Verification Proof** (2026-12-25, WSL venv `/home/instructeur/.venvs/jeremie-ai-studio/bin/`) :
```text
365 passed, 1 warning in 87.76s (0:01:27)
All checks passed!
RUFF_OK
0   # git grep -in 'ltx' -- app/ tests/ | wc -l
```
Note : 3 fichiers de test supplémentaires corrigés en vérification (non listés au handoff) :
- `test_local_worker_graphs.py` : décompte exports graphs 22 → 20 (retraits ltx).
- `test_minimax_video_steps.py` + `test_wan_t2i_and_video_fluidity.py` : fixtures complétées avec la paire TE INT8 (`text_encoders/H3/qwen3vl_32b_h3_ultra_uncensored_heretic_int8_convrot.safetensors`) + 2 VAE H3, requis par `_resolve_minimax_h3_weights`.
- `test_sota_2026_upgrades.py` : réécrit complet (docstring, imports, task-kind minimax, estimate 522 s/210 s, lean-stack Qwen+H3 avec nœud 92 et cas wan→failed "Wan 2.2", lipsync Wan absent → False sans HTTP).

### Step 3: Frontend + tests frontend
- [x] **Action**: Retirer les occurrences LTX dans 8 fichiers (`App.tsx`, `AgentsWorkspaceView.tsx`, `FloatingPromptDock.tsx`, `ProjectsHome.tsx` + 4 tests : `app.test.tsx`, `dock_capabilities.test.tsx`, `lipsync_visibility.test.tsx`, `prompt_dock_google_flow.test.tsx`) ; défauts vidéo → `minimax-h3`.
- [x] **Verify**: `npx tsc --noEmit` + `npm test -- --run` (attendu ≈ 168 passed / 22 files ajustés).
- **Verification Proof** (2026-12-25, WSL `/mnt/c/wamp64/www/jeremie-ai-studio/frontend`) :
```text
$ npx tsc --noEmit
(exit 0 — aucune erreur de type)

$ npm test -- --run
 Test Files  22 passed (22)
      Tests  168 passed (168)
   Duration  41.19s
```
Notes : stderr = warnings `act(...)` et `ECONNREFUSED :3000` préexistants dans les tests (fetch mocké absent), non liés au retrait LTX.

### Step 4: Docs GUIDE_MODELES.md + registre .GCC/main.md
- [x] **Action**: Mettre à jour `GUIDE_MODELES.md` — matrice (2 lignes LTX fusionnées en 1 ligne minimax « seul moteur retenu »), section 3.2 (table poids LTX + benchmark LTX supprimés, RIFE conservé), règle VRAM (`MiniMax H3` pic `14,3–14,9 Go`), étape 3 pipeline (H3 + audio natif + RIFE), catalogue corrigé à **`9` modèles** (décompte live vérifié via API — le « 10 » du handoff précédent était erroné : `wan-2.2-i2v` dormant faute de poids). Stockage ComfyUI remis à jour (`~128 G`, `753 G` libres mesurés). Entrée Active Branches + décision Protocol C déjà faites à l'ouverture du plan ; mise à jour finale au merge.
- [x] **Verify**: grep `ltx` sur `GUIDE_MODELES.md` → 0 référence active (une mention historique « Gemma4 » conservée dans la note de retrait).
- **Verification Proof** (2026-12-25) :
```text
$ git grep -in 'ltx' -- app/ tests/ frontend/src/ | wc -l
0
$ git grep -in 'ltx|gemma4' GUIDE_MODELES.md   # 1 hit : mention historique « encodeurs Gemma4 » dans la note de retrait, 0 référence active
$ curl -s http://127.0.0.1:8000/api/models | grep -oE '"id":"[^"]+"' | sort -u
acestep-1.5, flashvsr-upscale, latentsync, longcat-avatar-1.5, minimax-h3,
qwen4-35b-a3b, qwen-image-2.1-heretic, ultrasharp-v2, wan2.2-s2v   → 9 modèles live
```

### Step 5: Livraison PR gated
- [x] **Action**: Branche `chore/remove-ltx25-minimax-h3-sole-video`, commit Conventional (`33b77de`), push pre-push complet vert, PR #88 via template (body complété après reviews bots), `gh pr merge --merge` → `main` = `086d823`, `git pull --ff-only`. Post-merge : catalogue live vérifié.
- [x] **Verify**: CI verte (10/11 pass, CodeRabbit skipping arbitré comme #85/#86), ecc-tools `neutral` 0 finding actionnable, 0 thread non résolu, catalogue live → **9 modèles** sans ltx (cible corrigée : le « 10 » du handoff était erroné ; `wan-2.2-i2v` dormant faute de poids high/low noise).
- **Verification Proof** (2026-12-25) :
```text
$ git push origin chore/remove-ltx25-minimax-h3-sole-video
✅ Pré-push validé (gitleaks history + tests + Quality Gate full). Envoi vers origin autorisé.
dependency-cruiser: no dependency violations found (100 modules, 394 dependencies cruised)
$ gh pr create → https://github.com/instructeur22/jeremie-ai-studio/pull/88
$ gh pr checks 88 → tout pass sauf CodeRabbit skipping (< 10 étoiles, arbitré)
$ gh pr merge 88 --merge
Updating b376543..086d823 / Fast-forward — 27 files changed, 286 insertions(+), 653 deletions(-)
$ curl -s http://127.0.0.1:8000/api/models → 9 ids : acestep-1.5, flashvsr-upscale,
latentsync, longcat-avatar-1.5, minimax-h3, qwen4-35b-a3b, qwen-image-2.1-heretic,
ultrasharp-v2, wan2.2-s2v — aucun ltx ✅
```

## ⚠️ Mitigations & Edge Cases
- **Risk**: `comfyui_runner.py` le plus dense (62 refs) — splice par marqueurs déjà éprouvé pour Flux2/Flux3 ; risque de casser la garde audio partagée.
  - **Mitigation**: après retrait, `"minimax" in mid` seul pour native audio (H3 garde `VAEDecodeAudio`) ; tests dédié `test_task_kind_supports_ltx25_native_audio_and_acestep_audio` réécrit sur minimax/acestep uniquement.
- **Risk**: Perte de redondance lip-sync portrait — repli LTX I2V disparaît, chaîne devient Wan 2.2 I2V → LatentSync.
  - **Mitigation**: Wan reste au catalogue (non bloquant) ; test `test_latentsync_silent_portrait_falls_back_to_ltx25_i2v_when_wan22_absent` réécrit en `test_latentsync_silent_portrait_returns_false_when_wan22_absent` (Wan absent ⇒ False propre, sans HTTP). Décision Bionic seule, à signaler au mainteneur.
- **Risk**: `routes_generation.py` default `modelId` — changer le défaut sans vérifier la règle segment H3.
  - **Mitigation**: H3 a son propre `ResolutionSelector` (nœud 115, `0,4 MP`/`0,9 MP`) ; vérifier L189/L212 : si la règle devançait 5 s pour `wan|ltx`, évaluer le segment max H3 avant de simplifier.
- **Risk**: Suppression poids irréversible (~44,7 Go, re-téléchargement gated).
  - **Mitigation**: purge Step 1 seulement après vérification qu'aucun workflow restant ne référence ces fichiers ; A/B déjà archivé (`outputs/2026-12-24/`) comme preuve de la décision.