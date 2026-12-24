# Execution Plan: Intégration FLUX 3 Klein Heretic (image, côté qualité)

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: alignement « hérétique » côté image sur la station RTX 5000 Ada (`sm_89`, pas de FP4 matériel), via **FLUX 3 Image Klein distilled INT8 + encodeur texte heretic bf16** (refus 97→2, KL 0,037) — même profil que le gemma4 heretic déjà en place côté vidéo (LTX-2.5 Heretic).
- **Pre-requisites vérifiés sur la machine (2026-12-23)** :
  - ComfyUI v0.49.1 avec support `flux3` natif dans le cœur (`comfy.ldm.flux3.model.Flux3`, `CLIPLoader` type `flux3` = recipe qwen3-vl 4B) → **aucun custom node requis** pour la voie bf16.
  - Disque : `710G` libres sur `/`.
  - ⚠️ Repos BFL **gated** (`black-forest-labs/flux-3-image-klein-comfy`) → authentification HF requise ; aucun token WSL (`NO_TOKEN`, `HF_TOKEN_UNSET`, `NETRC_ABSENT`). CLI `hf` présent dans `/home/instructeur/.venvs/jeremie-ai-studio/bin/hf`.
  - Repo encodeur heretic `pottokao/FLUX.3-Klein-Text-Encoder-Heretic-DHQ-GGUF` : **vérifié non gated** (`gated:false`, licence Apache-2.0, API HF 2026-12-23) ; `flux3-klein-te-heretic-bf16.safetensors` confirmé à la racine du repo.
  - VAE : pas de `flux2-vae.safetensors` dans `models/vae/` (le `full_encoder_small_decoder.safetensors` servi par Klein 9B n'est pas confirmé identique) → télécharger le VAE officiel depuis Comfy-Org/Fibo-2.0, **chemin exact vérifié** : `vae/flux2-vae.safetensors` (repo non gated ; le probe 404 venait de l'absence du préfixe `vae/`). Commande : `hf download Comfy-Org/Fibo-2.0 vae/flux2-vae.safetensors --local-dir models/vae/`.

## 🛠️ Step-by-Step Sequence

### Phase 0 — Authentification Hugging Face (action utilisateur)
- [x] **Action**: `hf auth login --token <token>` dans WSL avec le venv — **fait 2026-12-23**, token saved dans `/home/instructeur/.cache/huggingface/token`.
- [x] **Action utilisateur**: accepter la licence FLUX Kommunity — **fait 2026-12-23** (« Agree » cliqué, validé par le CLI qui passe le gate ; le HEAD curl restait à `401`/`GatedRepo` par cache CloudFront, non bloquant).
- [x] **Verify**: `hf auth whoami` → `user: instructeur22`, token valid (`fineGrained`).
- **Verification Proof**:
```text
The token has been saved to /home/instructeur/.cache/huggingface/token
Login successful.
The current active token is: `hf`
user:  instructeur22
HEAD resolve flux3-image-klein-int8-convrot.safetensors → HTTP/2 401 (licence à accepter)
```
- **Bonus découvert**: le repo BFL gated contient aussi `vae/flux2-vae.safetensors` et des workflows officiels `workflows/flux3_klein_int8_t2i.json` — la Phase 2 calquera son `_setup/FLUX3Klein_api.json` sur ce workflow officiel plutôt que sur le template Klein 9B.

### Phase 1 — Téléchargement des poids (~15 Go)
- [x] **Diffusion** (`models/diffusion_models/`) : `flux3-image-klein-int8-convrot.safetensors` (5 827 874 779 octets) — téléchargé 2026-12-23, rangé à la racine `diffusion_models/` (doublon `diffusion_models/diffusion_models/` résorbé).
- [x] **Encodeur heretic** (`models/text_encoders/`) : `flux3-klein-te-heretic-bf16.safetensors` (8 875 719 408 octets).
- [x] **VAE** (`models/vae/`) : `flux2-vae.safetensors` (336 211 292 octets) depuis Comfy-Org/Fibo-2.0.
- [x] **Encodeur heretic + VAE (non gated)** : terminés 2026-12-23.
- [ ] Upsampler Qwen3.5 9B : **différé** (optionnel, 6,7–9,7 Go ; à ajouter seulement si prompts courts/vagues).
- [x] **Verify**: en-têtes safetensors valides (diffusion 650 tenseurs, encodeur 713, VAE 251) ; `0` fichier `.incomplete` ; aucun processus `hf` résiduel.
- **Verification Proof**:
```text
OK diffusion : 650 tenseurs, header 70896 octets
OK flux3-klein-te-heretic-bf16.safetensors : 713 tenseurs, header 87784 octets
OK flux2-vae.safetensors : 251 tenseurs, header 25792 octets
fichiers .incomplete : 0 | processus hf : aucun | disque libre : 695G
```

### Phase 2 — Workflow ComfyUI + smoke test GPU
- [x] **Workflow** : `_setup/FLUX3Klein_api.json` installé (calqué sur le workflow officiel BFL `workflows/flux3_klein_int8_t2i.json`) : UNETLoader (`flux3-image-klein-int8-convrot`) → CLIPLoader (`flux3`, encodeur heretic) → VAELoader (`flux2-vae`) → ModelSamplingFlux (`shift=log(16)=2.7726`) → EmptyFlux2LatentImage → KSampler **16 steps, CFG 1.0, euler/simple** → VAEDecode → SaveImage.
- [x] **Smoke test** : soumis sur `:8188` avec VRAM libre (2 MiB occupés au départ, LLM déjà déchargé) → `success` en **14 s**, pic VRAM **13 493 MiB** sampled, car les modèles restent en cache ComfyUI (`12 827 MiB` après).
- [x] **Verify**: image `output/FLUX3KleinHeretic/smoke_1mp_00001_.png` (`1024×1024`) conforme au prompt (renard roux dans la neige au lever du soleil, lumière dorée), inspection visuelle OK.
- **Verification Proof**:
```text
prompt_id 9fbde58d-fc50-4a16-97fa-a805d4292983 | node_errors {}
RESULT status=success elapsed=14s peakVram=13493MiB
OUTPUT: /home/instructeur/ComfyUI/output/FLUX3KleinHeretic/smoke_1mp_00001_.png
DIMENSIONS: 1024x1024
```

### Phase 3 — Intégration Jeremie AI Studio (PR `feat/flux3-klein-heretic`)
- [x] `app/local_worker/catalog.py` : readiness `_is_flux3_klein_heretic_ready` + entrée modèle `flux-3-klein-heretic` (capabilities image, T2I sans références — le workflow installé n'a pas de nœud image).
- [x] `app/local_worker/graphs.py` : `configure_flux3_klein_graph` (16 steps, CFG 1 forcés — distilled guidance-free).
- [x] `app/local_worker/comfyui_media.py` : branche prioritaire `flux3`/`flux-3` avant le routage klein (le nom contient « klein ») ; repli klein si les poids sont absents.
- [x] `app/api/routes_generation.py` : estimation calibrée smoke Phase 2 (`15 s` standard / `25 s` hi-res, VRAM `13,2 Go`), branchée avant `klein`.
- [x] Tests unitaires (`test_local_worker_catalog.py` arbre complet, `test_local_worker_graphs.py` graphe + compteur d'exports 23, `test_sota_2026_upgrades.py` estimation).
- [ ] **Verify**: `pytest tests/ -q` vert ; revue reviewer sub-agent indépendant (Greptile cloud en pause — credits épuisés) ; PR-only delivery, CI verte avant merge.
- **Verification Proof**:
```text
(pending — tests + revue ci-dessous)
```

### Checkpoint final
- [x] Catalogue live : `GET /api/models` expose `flux-3-klein-heretic` (`12` modèles, caps T2I `supportsImageRef=false`, `maxImageRefs=0`).
- [x] Génération de bout en bout via l'API studio validée (`gen_2afc80d15e`, `completed` en `8s` à chaud, `1536x1024`) ; test depuis l'UI web à confirmer par l'utilisateur.
- [x] Teardown `.GCC/resume.md`.

## ⚠️ Mitigations & Edge Cases
- **Risk**: repos BFL gated sans token → 401/403.
  - **Mitigation**: Phase 0 utilisateur (`hf auth login`) ; repo pottokao et VAE Comfy-Org vérifiés non gated (2026-12-23) — téléchargeables sans authentification.
- **Risk**: VRAM résidée par le LLM (~14,7 Go) pendant les téléchargements/tests.
  - **Mitigation**: téléchargements = disque seulement (pas de GPU) ; décharge LLM avant le smoke test Phase 2. Pic attendu : encodeur bf16 8,88 Go chargé puis déchargé après encodage → dominance diffusion INT8 ~6–8 Go, confortable sur 15 Go.
- **Risk**: `full_encoder_small_decoder.safetensors` (utilisé par Klein 9B) pourrait être le flux2-vae rebaptisé.
  - **Mitigation**: télécharger `flux2-vae.safetensors` officiel (336 Mo, gratuit) plutôt que supposer l'équivalence ; supprimer le doublon après confirmation si identique.
- **Risk**: licence FLUX Kommunity (plafond de revenus) vs klein 9B actuel (FLUX non-commercial).
  - **Mitigation**: usage perso/série sans revenue — conforme ; documenter dans `GUIDE_MODELES.md` à l'intégration.

## 📊 Grille de résultats à remplir (après Phase 2/3)

| Scénario | Estimation | Mesure réelle | Verdict |
|---|---|---|---|
| flux-3-klein-heretic 1 MP distilled 16 steps | — | 14 s, pic 13 493 MiB | ✓ OK (smoke 1024×1024) |
| flux-3-klein-heretic hi-res (2K/4K natif) | — | — | — |

## ➕ Addendum 2026-12-24 — Levier 1 : références image i2i/mi2i

- [x] Workflows officiels `flux3_klein_int8_i2i.json` / `flux3_klein_int8_mi2i.json` récupérés du repo gated et analysés : conditionnement par `ReferenceMultiLatent` (resize 1 MP), jusqu'à 4 images (`image_1`..`image_4`).
- [x] Sérialisation API validée par soumission réelle : `images.imageN` → `LoadImage`, `resolution="resize"`, `resolution.megapixels=1.0` (détail d'erreur ComfyUI), VAE `3` → nœud `11`, sorties vers KSampler `8` — génération `success` en `26 s`, identité conservée (inspection visuelle).
- [x] Intégration : `configure_flux3_klein_graph(image_filenames=...)`, branche `prepare_image_graph` sans garde `not staged_refs`, catalogue `supportsImageRef=true` / `maxImageRefs=4`.
- [x] A/B heretic (levier 3, 2026-12-24) : même prompt dramatique `@Marcus` + seed `777123`, `9:16` — Flux2 `gen_3405b411d9.png` (`26s`) vs Flux3 `gen_b380b9e04f.png` (`24s`) : les deux exécutent la confrontation intense (cri, doigt accusateur, poing sur table), identité conservée des deux côtés grâce aux références ; Flux3 colle même davantage au prompt (poing planté sur la table), Flux2 plus théâtral. Aucun refus/adoucissement observé côté heretic sur ce cas d'usage. Intégration livrée en PR #79 (`eb117e7`).
- **Conclusion mainteneur (2026-12-24)** : Flux3 heretic peut-être plus net, mais rendu plus doux que Flux2 (non heretic) ; conclusion inchangée pour l'instant. Routage par défaut de production : Flux2 en moteur principal, Flux3 en alternative propre/intense.
- **Retrait (2026-12-24)** : sur décision mainteneur, Flux3 et ses composants sont supprimés — poids station (`diffusion INT8 5,5 Go` + `encodeur heretic 8,3 Go` + `flux2-vae 321 Mo`), workflow `_setup/FLUX3Klein_api.json`, et code d'intégration (catalogue, graphe, routage, estimations, tests, guide) retirés en PR dédiée. Catalogue revenu à `11` modèles ; Flux2 Klein 9B reste le moteur image principal.