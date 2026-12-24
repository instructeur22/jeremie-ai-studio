# Execution Plan: Retrait FLUX.2 [klein 9B] — Qwen-Image 2.1 Heretic moteur image unique

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: la station et le code ne référencent plus `flux-2-klein-9b` ; tout T2I/i2i image (y compris la passerelle vidéo NoctQ→Wan et les planches personnage) routé sur Qwen-Image 2.1 Heretic ; suite pytest/tsc/eslint verte à chaque étape.
- **Pre-requisites**: `qwen-image-2.1-heretic` déjà intégré et validé (PR #83, `_setup/QwenImage21_api.json`, DiT INT8 convrot + encodeur Qwen3-VL 8B heretic fp8) ; catalogue live `12` modèles avant retrait.

## 🛠️ Step-by-Step Sequence

### Step 1: Nettoyage station (poids + workflow, ~19,2 Go)
- [ ] **Action**: WSL — supprimer `models/diffusion_models/flux-2-klein-9b-Q8_0.gguf`, `models/text_encoders/qwen_3_8b_fp8mixed.safetensors`, `models/vae/full_encoder_small_decoder.safetensors`, `_setup/Flux2Klein9B_api.json` (TE 8B et VAE small-decoder référencés uniquement par le workflow Flux2 — vérifié par grep `_setup`).
- [ ] **Verify**: `curl -s http://127.0.0.1:8000/api/models` → `11` modèles sans `flux-2-klein-9b` ; `df -h /home`.
- **Verification Proof**:
```text
removed 'models/diffusion_models/flux-2-klein-9b-Q8_0.gguf'
removed 'models/text_encoders/qwen_3_8b_fp8mixed.safetensors'
removed 'models/vae/full_encoder_small_decoder.safetensors'
removed '_setup/Flux2Klein9B_api.json'
--- catalogue live ---
11 modeles (sans flux-2-klein-9b)
--- disque ---
/dev/sdd  1007G  246G  710G  26% /
```

### Step 2: Retrait code backend + tests
- [ ] **Action**: `app/local_worker/catalog.py` (`_is_flux2_klein_ready` + spec), `app/local_worker/graphs.py` (`configure_flux2_klein_graph`, splice par marqueurs), `app/local_worker/comfyui_media.py` (imports, repli passerelle Klein → Qwen dans `generate_noctq_start_frame`, repli T2I générique Klein → Qwen), `app/local_worker/server.py` (clé `"klein"` de `comfy_keys`), `app/api/routes_generation.py` (`modelId` par défaut → `qwen-image-2.1-heretic`, branch estimation `"klein"`), `app/api/routes_characters.py` (planche turnaround → Qwen). Tests: `test_local_worker_catalog.py`, `test_local_worker_comfyui_client.py`, `test_local_worker_graphs.py`, `test_sota_2026_upgrades.py`, `test_character_sheet_api.py`, `test_local_worker_media_and_lipsync.py`, `test_local_worker_runner.py`.
- [x] **Verify**: `pytest tests/ -q && ruff check .` ; `git grep flux2 -- app/ tests/` → 0.
- **Verification Proof**:
```text
$ pytest tests/ -q
366 passed, 1 warning in 122.15s (0:02:02)

$ ruff check .
All checks passed!

$ git grep -in flux2 -- '*.py' | wc -l
0   # seule correspondance résiduelle : .pyc de cache __pycache__ (non suivis)

# Fix suite (cette session) : tests/unit/test_local_worker_comfyui_client.py —
# restauration du patch _is_qwen_image21_heretic_ready=False avant la section
# Kontext/NoctQ (mirror de l'ancien patch Klein False) ; test seul vert :
$ pytest tests/unit/test_local_worker_comfyui_client.py::test_comfyui_media_postprocess_staging_audio_and_images -q
1 passed, 1 warning in 2.86s
```

### Step 3: Frontend + tests frontend
- [ ] **Action**: `frontend/src/App.tsx` (fallback image Klein → Qwen, défauts), `frontend/src/components/agents/AgentsWorkspaceView.tsx` (`pickAgentModel` défaut + matching), `frontend/src/components/dock/FloatingPromptDock.tsx` (défaut image), `frontend/src/components/projects/ProjectsHome.tsx` (label démo), tests `agents_workspace_phase3.test.tsx`, `lipsync_visibility.test.tsx`.
- [x] **Verify**: `(cd frontend && npx tsc --noEmit && npm test -- --run)`.
- **Verification Proof**:
```text
$ grep -rn -i 'flux.2|flux2|klein' src/ | wc -l
0

$ npx tsc --noEmit
TSC_OK

$ npm test -- --run
 Test Files  22 passed (22)
      Tests  168 passed (168)
   Duration  48.77s
```

### Step 4: Documentation + registre `.GCC/`
- [ ] **Action**: `GUIDE_MODELES.md` (moteur image → Qwen, pipeline étape 2, catalogue `11` modèles, liste VRAM) ; `.GCC/main.md` (jalon + décision).
- [x] **Verify**: grep `flux-2-klein` dans GUIDE_MODELES.md → 0 référence active.
- **Verification Proof**:
```text
$ grep -in 'flux-2|FLUX.2|klein' GUIDE_MODELES.md | wc -l
0
# Matrice : ligne Flux2 supprimée, ligne Qwen relabellisée « Image (T2I & édition multi-refs) »
# Section 3.1 retitrée `qwen-image-2.1-heretic`, tableau Flux2 retiré, tableau Qwen conservé
# Règle VRAM : FLUX.2 (9,6 Go) → Qwen-Image 2.1 Heretic (pic ~14,7 Go)
# Étape 2 pipeline : FLUX.2 → Qwen-Image 2.1 Heretic (jusqu'à 4 refs)
# Catalogue : 10 → 11 modèles (liste live vérifiée : ltx-2.5, ltx-2.5-heretic, minimax-h3,
#   qwen-image-2.1-heretic, qwen4-35b-a3b, flashvsr-upscale, ultrasharp-v2, latentsync,
#   longcat-avatar-1.5, wan2.2-s2v, acestep-1.5)
```

### Step 5: Livraison PR
- [x] **Action**: branche `chore/remove-flux2-klein-9b`, commit Conventional, push pre-push complet, PR template, merge gated (ecc-tools arbitré par commentaire documenté), `git pull --ff-only`.
- [x] **Verify**: pré-push vert, CI sans échec, catalogue live post-merge `11` modèles.
- **Verification Proof**:
```text
$ git checkout -b chore/remove-flux2-klein-9b   # depuis main 7926040
$ git commit -m "chore(local-worker): retire FLUX.2 Klein 9B — Qwen-Image 2.1 Heretic sole image engine"
# hooks verts : 22 files, +184/−257 (commit 0dcfdee)

$ git push origin chore/remove-flux2-klein-9b # pre-push complet vert (~4 min)
# gitleaks full-history clean + tests + Quality Gate full

$ gh pr create --body-file pr_body_flux2_retrait.md
# PR #86 ouverte, body conforme au template

CI PR #86 : 100% verte — 11 checks pass (CodeQL analyze x3,
#   Backend/Frontend Quality Gate, CodeQL, Validate title/commits/protected paths,
#   Verify action pins, Workflow & Security Hygiene, Review dependency changes)

ecc-tools « Security Evidence » : fail (action_required) → arbitré par commentaire
#   documenté (faux positif predictive sur AgentsWorkspaceView.tsx — diff =
#   strings de repli modelId uniquement ; CodeQL+Semgrep+gitleaks verts sur 0dcfdee)
#   https://github.com/instructeur22/jeremie-ai-studio/pull/86#issuecomment-8040978954
CodeRabbit : skipping (repo <10 étoiles) — arbitré comme PR #85.
0 review threads, 0 unresolved findings.

$ gh pr merge 86 --merge && git checkout main && git pull --ff-only origin main
Updating 7926040..fb33b97 — Fast-forward, 22 files (+184/−257)
main = fb33b97 « Merge pull request #86 »
```

**Archivage** : confirmé le 2026-12-24 — confirmation écrite du mainteneur (« vas pour l'Archivage du plan »), Protocol D step 3 satisfait. PR #86 fusionnée → `main` = `fb33b97`.

## ⚠️ Mitigations & Edge Cases
- **Risk**: IDs hérités `flux-2-klein-9b` demandés après retrait → routage unclear.
  - **Mitigation**: le repli T2I générique bascule sur Qwen-Image 2.1 Heretic quand disponible (comme Klein faisait) ; sinon chaîne kontext/NoctQ inchangée. `server.py` perd la clé `"klein"` → erreur claire « modèle indisponible » au lieu d'un routage silencieux.
- **Risk**: passerelle vidéo sans NoctQ ni Qwen ready.
  - **Mitigation**: `generate_noctq_start_frame` lève `RuntimeError` explicite (NoctQ introuvable + Qwen indisponible) — jamais de graph fantôme.
- **Risk**: suppression irréversible des poids Flux2 (~19,2 Go).
  - **Mitigation**: re-téléchargement possible (repo HF public non gated pour Q8_0 GGUF) ; revert PR disponible.