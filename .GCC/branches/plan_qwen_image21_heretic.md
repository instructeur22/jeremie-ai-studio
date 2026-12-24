# Execution Plan: Intégration Qwen-Image 2.1 Heretic (image)

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: Qwen-Image 2.1 INT8 + encodeur Qwen3-VL 8B heretic fp8 exposé comme moteur image `qwen-image-2.1-heretic` (T2I + i2i par références intégrées à `TextEncodeQwenImage21`), sans dégrader le routage Flux2/NoctQ existant ; tout test GPU est précédé d'une **décharge du LLM Bionic/LM Studio** vérifiée par `nvidia-smi`.
- **Pre-requisites vérifiés (2026-12-24)** : poids téléchargés et SHA-256 vérifiés (DiT `cb74113c…`, TE `a927dd63…`, VAE présent) ; ComfyUI v0.49.1 support natif (`comfy/ldm/qwen_image21`, nœud `TextEncodeQwenImage21`) ; workflow `_setup/QwenImage21_api.json` installé et corrigé (`weight_dtype`, `resolution`) ; smoke direct `success` en `28 s`, pic `15 027 MiB`, image `1024x1024` conforme.
- **Source**: plan proposé par l'agent Bionic (2026-12-24), téléchargements repris et stabilisés via `curl -C -` après stalls `hf download`.

## 🛠️ Step-by-Step Sequence

### Phase A — Téléchargements + smoke direct (faits)
- [x] DiT INT8 convrot (7,26 Go, compatible `sm_89` — NVFP4 écarté Blackwell), TE heretic fp8 (9,34 Go, voie NVIDIA du README pottokao), VAE bf16 (680 Mo).
- [x] Smoke ComfyUI direct : `28 s`, pic `15 027 MiB`, `QwenImage21_smoke_00001_.png` inspectée (pêcheur à l'aube, conforme).

### Phase B — Intégration Studio (PR `feat/qwen-image-2.1-heretic`)
- [x] `catalog.py` : readiness `_is_qwen_image21_heretic_ready` + entrée modèle (neg=true, refs=true, max=4).
- [x] `graphs.py` : `configure_qwen_image21_graph` (TE `resolution=max(W,H)`, latent `EmptyLatentImage` sans refs / latent TE avec refs, KSampler 25 steps CFG 1).
- [x] `comfyui_media.py` : branche prioritaire `qwen-image-2.1` dans `prepare_image_graph`.
- [x] `routes_generation.py` : estimation calibrée smoke (`30s/45s`, `14,5 Go`).
- [x] Tests : catalogue, graphe (T2I + refs), routage (sans/avec refs), estimation.
- [x] **Verify**: suite verte + revue indépendante + E2E API **après `lms unload` vérifié** (VRAM avant E2E : `238 MiB`) ; PR-only delivery, CI verte avant merge.
- **Verification Proof**:
```text
pytest tests/ -q -> 366 passed | ruff check . -> All checks passed!
E2E API : catalogue 12 modeles, qwen-image-2.1-heretic present
T2I-9:16 gen_165a272c39 -> completed 24s, 768x1344 (EmptyLatentImage ratio OK)
I2I-ref gen_9b978d59f6 -> completed 44s, 1792x1024 (identite ref conservee, nuit)
```

### Checkpoint final
- [x] Catalogue live : `12` modèles avec `qwen-image-2.1-heretic` (vérifié `GET /api/models`).
- [x] Générations E2E API (T2I 9:16 `gen_165a272c39` 24 s + i2i réf `gen_9b978d59f6` 44 s) validées après décharge LLM (`nvidia-smi` 238 MiB).
- [x] Livraison PR [#83](https://github.com/instructeur22/jeremie-ai-studio/pull/83) fusionnée (`93cedbe` → merge `1b5db0d`, CI 11/11, ecc-tools 0 failed).
- [x] Teardown `.GCC/resume.md` (cette session).

**Archivage** : confirmé le 2026-12-24 — confirmation écrite du mainteneur (« je confirme l'archivage du plan »), Protocol D step 3 satisfait.

## ⚠️ Mitigations & Edge Cases
- **Risk**: pic VRAM proche de la limite (`15 027/15 352 MiB` au smoke) → OOM si unLLM résident subsiste.
  - **Mitigation**: décharge LLM Bionic (`lms unload --all`) + `/free` ComfyUI + contrôle `nvidia-smi` avant chaque run de test.
- **Risk**: latent T2I du nœud TE toujours carré (`resolution`).
  - **Mitigation**: `EmptyLatentImage` aux dimensions du ratio quand aucune référence ; avec références, le latent suit la première image (comportement natif).
- **Risk**: VM WSL qui s'arrête en inactivité pendant les téléchargements/runs longs.
  - **Mitigation**: session attachée ou script détaché + `curl -C -` à reprise réelle pour les téléchargements.

## 📊 Grille de résultats

| Scénario | Estimation | Mesure réelle | Verdict |
|---|---|---|---|
| qwen-image-2.1-heretic 1024×1024 direct ComfyUI | — | 28 s, pic 15 027 MiB | ✓ smoke OK |
| qwen-image-2.1-heretic E2E studio 9:16 | 30 s | 24 s (768×1344) | ✓ OK |
| qwen-image-2.1-heretic E2E studio i2i ref | — | 44 s (1792×1024) | ✓ OK |
