# Session Handoff

## 🎯 Functional Outcome & Task Reality
- **Requested Task**: Télécharger et intégrer **FLUX.3 [klein] Heretic INT8** (`flux-3-klein-heretic`) comme modèle image qualité dans Jeremie AI Studio (plan `.GCC/branches/plan_flux3_klein_heretic.md`, Phases 0–3).
- **Functional Status**: SUCCESS (PR #77 fusionnée sur `main` = `ac22300` ; téléchargements, workflow, smoke GPU et génération E2E API validés).
- **Behavioral Proof**:
  - Poids vérifiés (`models/`) : diffusion INT8 convrot `5 827 874 779 o` (650 tenseurs), encodeur heretic bf16 `8 875 719 408 o` (713), `flux2-vae` `336 211 292 o` (251) ; `0` `.incomplete`.
  - Smoke ComfyUI direct (`_setup/FLUX3Klein_api.json`) : `success` en **14 s**, pic VRAM **13 493 MiB**, image `1024×1024` conforme au prompt (renard dans la neige), inspection visuelle OK.
  - E2E API studio après redémarrage worker : catalogue `12` modèles avec `flux-3-klein-heretic` ; génération `gen_2afc80d15e` → `completed` en `8s` (chaud), `outputs/2026-12-24/gen_2afc80d15e.png` (phare heure dorée, photoréaliste).

## ⚡ Technical Diffs / Atomic Modifications
- **PR #77 (`feat/flux3-klein-heretic`, fusionnée `ac22300`, commit `f9e6b8e`)** :
  - `app/local_worker/catalog.py` : `_is_flux3_klein_heretic_ready()` + entrée `flux-3-klein-heretic` (T2I honnête : `supportsImageRef=false`, `maxImageRefs=0`, `supportsNegativePrompt=false`).
  - `app/local_worker/graphs.py` : `configure_flux3_klein_graph` (nœuds 4/5 texte, 6/7 dimensions, 8 KSampler 16 steps/CFG 1/euler/simple forcés, 10 préfixe).
  - `app/local_worker/comfyui_media.py` : branche prioritaire `flux3`/`flux-3` avant klein, garde `not staged_refs` (repli klein multi-ref), logs de repli et de steps ignorés.
  - `app/api/routes_generation.py` : estimation `15s/25s`, VRAM `13,2 Go` (avant la branche `klein`).
  - Tests : catalogue (arbre complet + caps), graphe (16/1.0/dims), routage (flux3, repli refs, repli poids absents), estimation ; compteur d'exports `23`.
  - Docs : `GUIDE_MODELES.md`, décision `.GCC/main.md`, plan d'exécution complet.
- **Hors dépôt** : `_setup/FLUX3Klein_api.json` déjà installé (calqué sur le workflow officiel BFL, nodes 1–10 vérifiés contre `/object_info`).

## 🛠️ Static Codebase Health
- **Verification Command Run**: `pytest tests/ -q` + pre-push complet + CI PR #77 (`12` checks verts, ecc-tools sans échec, gouvernance pass).
- **Linter/Compiler Status**: `366 passed` (pytest), `ruff check .` → `All checks passed!`, Quality Gate full verte.

## 🚧 Unfinished Work & Technical Failures
- Test depuis l'**UI web** non encore confirmé par l'utilisateur (validé via API uniquement).
- Ligne grille « hi-res (2K/4K natif) » non mesurée ; estimation hi-res `25s` extrapolée.
- Upsampler Qwen3.5 9B différé (optionnel).
- ComfyUI conserve les modèles en cache VRAM après génération (~12,8 Go) : libérer par `/free` si un autre modèle lourd enchaîne.
- VM WSL instable en inactivité (`vmIdleTimeout=-1` non honoré, WSL 3.0.5) : maintenir une session attachée pendant les runs (déjà constaté, contournement `sleep`).

## 👉 Handover Directives for the Next Agent
1. **Target File**: `.GCC/branches/plan_flux3_klein_heretic.md`
2. **Immediate Action**: confirmer une génération `flux-3-klein-heretic` depuis l'UI web (`http://127.0.0.1:5173`), puis archiver le plan sur confirmation du mainteneur. Pistes suivantes au choix : Série 3 Ép. 02 ou test UI `ltx-2.5-heretic` / `longcat-avatar-1.5`.
3. **Verification Command**: `curl -s http://127.0.0.1:8000/api/models | jq -r '.[].id'` (attendu : `flux-3-klein-heretic` présent, `12` modèles) et `pytest tests/ -q`.
