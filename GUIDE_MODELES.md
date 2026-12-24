# Guide de répartition des modèles — Jeremie AI Studio (100 % Local)

Ce guide documente la répartition officielle des modèles IA locaux utilisés par **Jeremie AI Studio** sur la station de travail (exécution **100 % locale**). Toutes les tailles disque et identifiants ci-dessous correspondent à l'inventaire réel de la machine et à la détection dynamique de [`app/local_worker/catalog.py`](app/local_worker/catalog.py).

---

## 1. Profil matériel de référence

| Ressource | Valeur vérifiée | Impact sur l'allocation des modèles |
| :--- | :--- | :--- |
| **GPU** | `NVIDIA RTX 5000 Ada Generation Laptop GPU` (`15 352 MiB` VRAM) | Un seul modèle de diffusion lourd actif à la fois ; éviction séquentielle obligatoire avant tout basculement. |
| **RAM système** | `52 Gi` total | Marge large pour le déchargement temporaire des encodeurs texte, le streaming de génération et l'orchestration FastAPI (< 80 Mo). |
| **Swap** | `16 Gi` | Filet de sécurité lors du chargement des shards GGUF volumineux. |
| **Stockage ComfyUI** | `123 Gi` (`/home/instructeur/ComfyUI/models/`) | Héberge diffusion (dont `LTX-2.5 Heretic` et `LongCat-Avatar-1.5`), encodeurs texte, VAEs, LoRAs, Whisper-large-v3, TTS, LatentSync, FlashVSR et Upscale image (`758 Gi` libres sur `/`). |
| **Stockage LM Studio / Bionic** | `~34,2 Gi` (`/mnt/c/Users/HP/.lmstudio/models/`) | Héberge le LLM principal `Qwen4-35B-A3B` (2 shards + vision `mmproj`) et `sensevoice-small` (`whisper`). |
| **Cache Hugging Face** | `~320 Mo` (`~/.cache/huggingface/hub/`) | Dépendances auxiliaires (`sd-vae-ft-mse` pour LatentSync et métadonnées FlashVSR / LatentSync). |

> **Règle d'or VRAM (15 352 MiB)** : Si un service résident (ex. serveur LLM Bionic avec `Qwen4 35B-A3B` + vision `mmproj`) occupe une grande partie de la VRAM, il faut soit libérer la VRAM avant un rendu vidéo/image lourd, soit laisser le `ModelSwapper` local (`app/local_worker/model_swapper.py`) purger le pipeline actif (`del active_pipeline`, `gc.collect()`, `torch.cuda.empty_cache()`).

---

## 2. Matrice synthétique : fonction du Studio → modèle principal

| Fonction Jeremie AI Studio | ID catalogue (`/api/models`) | Modèle actif retenu | Moteur local | Rôle précis |
| :--- | :--- | :--- | :--- | :--- |
| **Image (T2I & édition multi-refs)** | `flux-2-klein-9b` | **FLUX.2 [klein 9B] Q8_0** | ComfyUI (`:8188`) | Génération d'images haute fidélité et édition jusqu'à 4 références (`4 steps`). |
| **Image qualité renforcée (heretic)** | `flux-3-klein-heretic` | **FLUX.3 [klein] INT8 + encodeur heretic bf16** | ComfyUI (`:8188`) | T2I + i2i/mi2i par références (`ReferenceMultiLatent` officiel BFL) distilled `16 steps` CFG 1 (`14 s` mesurés en `1024x1024` T2I, pic `13 493 MiB` ; référence testée `26 s`). Licence FLUX Kommunity (usage perso/série sans revenue). |
| **Vidéo (T2V, I2V & Storyboard)** | `ltx-2.5` | **LTX-2.5 22B Distilled (UD-Q4_K_XL)** | ComfyUI (`:8188`) | Génération vidéo `5s`/`10s` + audio natif stéréo + upscaler latent spatial x2. |
| **Vidéo dramatique (non adoucie)** | `ltx-2.5-heretic` | **LTX-2.5 22B Heretic (Gemma4 INT8 ConvRot)** | ComfyUI (`:8188`) | Variante `diverofdark` (22 tenseurs refus patchés) : respect accru des scènes intenses/dramatiques. |
| **Vidéo cinéma (scènes dynamiques)** | `minimax-h3` | **MiniMax H3 Video (FL2V Turbo 8-step)** | ComfyUI (`:8188`) | Chorégraphie/action dramatique multi-plans fidèle, zéro étirement (`114_crop`), `8 steps` turbo (20–25 qualité max), `720p` → `0,9 MP`. |
| **Fluidité vidéo (48 / 60 fps)** | Post-traitement vidéo | **RIFE 4.26 (`rife426.pth`)** | ComfyUI Frame Interpolation | Interpolation optique de la cadence vidéo sans dégradation de mouvement. |
| **Lip-Sync (doublage vidéo existante)** | `latentsync` | **ByteDance LatentSync v1.6** | Worker Python (`~/tools/LatentSync`) | Synchronisation labiale précise sur une vidéo source + piste vocale. |
| **Lip-Sync (1–2 orateurs, 1 plan)** | `longcat-avatar-1.5` | **LongCat-Avatar-1.5 (Q4_K_M + Whisper-v3)** | ComfyUI (`:8188`) | Dialogue 1 ou 2 personnages dans un seul plan (`maxAudioRefs=2`, masques gauche/droite automatiques). |
| **Lip-Sync (avatar parlant complet)** | `wan2.2-s2v` | **Wan 2.2 S2V 14B (Q4_K_M)** | ComfyUI (`:8188`) | Animation expressive tête/corps/regard à partir d'un portrait et d'une voix. |
| **Upscale vidéo 4K** | `flashvsr-upscale` | **FlashVSR 1.1 Streaming** | ComfyUI (`:8188`) | Super-résolution vidéo 1-pass rapide avec cohérence temporelle (`1080p`/`4K`). |
| **Upscale image 4K / 8K** | `ultrasharp-v2` | **4x-UltraSharpV2** | ComfyUI (`:8188`) | Agrandissement net d'images (et mise à l'échelle vidéo FFmpeg de secours). |
| **Musique & SFX** | `acestep-1.5` | **ACE-Step 1.5 Turbo** | ComfyUI (`:8188`) | Synthèse musicale et bandes-son stéréo (`15s`/`30s`/`60s`, `8 steps`). |
| **Synthèse vocale (TTS)** | Service TTS local | **Qwen3-TTS 1.7B Base** / **Kokoro v1.0** / **Phonon 40M** | ComfyUI (`models/tts/`) & Bionic (`:1235`) | Doublage multilingue (`Qwen3-TTS`), voix rapide légère (`Kokoro`), TTS API Bionic (`Phonon`). |
| **Transcription (STT)** | Service STT local | **SenseVoice / Whisper** | Bionic (`:1235`) | Transcription audio → texte pour sous-titres et pipelines vocaux. |
| **LLM / Agents / Brand Kit / Story Director** | `qwen4-35b-a3b` | **tanarchy Qwen4 35B-A3B GSQ-RCO v1.2 IQ2_S** (+ vision `mmproj`) | Bionic / LM Studio (`:1235`) | Chat (`/v1/chat/completions`), découpage de scénarios, compilation Brand Kit, analyse d'images. |
| **Embeddings sémantiques** | Service embedding | **nomic-embed-text-v1.5** | Bionic / LM Studio (`:1235`) | Indexation et recherche sémantique locale. |

---

## 3. Détail complet des poids installés par pôle

### 3.1. Image (`flux-2-klein-9b`)

Modèle unique retenu pour la génération et l'édition d'images.

| Composant | Fichier | Taille |
| :--- | :--- | :--- |
| Diffusion | `ComfyUI/models/diffusion_models/flux-2-klein-9b-Q8_0.gguf` | `9,6 Go` |
| Encodeur texte | `ComfyUI/models/text_encoders/qwen_3_8b_fp8mixed.safetensors` | `8,1 Go` |
| VAE | `ComfyUI/models/vae/full_encoder_small_decoder.safetensors` | `238 Mo` |

- **Capacités déclarées** : `1:1`, `16:9`, `9:16`, `4:3`, `3:4` · `1024x1024`, `1536x1024`, `1024x1536` · jusqu'à `4` images de référence · `seed` supporté.

**FLUX.3 [klein] Heretic (`flux-3-klein-heretic`)** :

| Composant | Fichier | Taille |
| :--- | :--- | :--- |
| Diffusion INT8 convrot | `ComfyUI/models/diffusion_models/flux3-image-klein-int8-convrot.safetensors` | `5,5 Go` |
| Encodeur texte heretic bf16 | `ComfyUI/models/text_encoders/flux3-klein-te-heretic-bf16.safetensors` | `8,3 Go` |
| VAE | `ComfyUI/models/vae/flux2-vae.safetensors` | `321 Mo` |

- **Réglages validés** : workflow `_setup/FLUX3Klein_api.json` (calqué sur l'officiel BFL) — `ModelSamplingFlux` shift `log(16)=2.7726`, KSampler **16 steps, CFG 1.0, euler/simple** (distilled guidance-free). Smoke test GPU (`1024x1024`) : **14 s**, pic VRAM **13 493 MiB**. Profil « heretic » aligné sur LTX-2.5 Heretic (refus 97→2, KL 0,037) ; licence FLUX Kommunity — usage perso/série sans revenue. Upsampler Qwen3.5 9B différé (optionnel).
- **Références i2i/mi2i (2026-12-24)** : `configure_flux3_klein_graph` câble jusqu'à `4` références via `ReferenceMultiLatent` (`resize` 1 MP, sérialisation API `images.imageN` + `resolution.megapixels`) comme les workflows officiels `flux3_klein_int8_i2i/mi2i.json` ; test réel : renard de référence conservé (`26 s`). Catalogue : `supportsImageRef=true`, `maxImageRefs=4`.

### 3.2. Vidéo & interpolation (`ltx-2.5`, `ltx-2.5-heretic`, `minimax-h3` + `RIFE 4.26`)

| Composant | Fichier | Taille |
| :--- | :--- | :--- |
| Diffusion | `ComfyUI/models/diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf` | `14 Go` |
| Encodeur texte (standard) | `ComfyUI/models/text_encoders/gemma4_12b_ltx25-int8.safetensors` | `13 Go` |
| Encodeur texte (Heretic) | `ComfyUI/models/text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors` | `15 Go` (`14,32 GiB`) |
| VAE vidéo | `ComfyUI/models/vae/ltx-2.5-video-vae-bf16.safetensors` | `1,4 Go` |
| VAE audio | `ComfyUI/models/vae/ltx-2.5-audio-vae-bf16.safetensors` | `348 Mo` |
| Upscaler latent x2 | `ComfyUI/models/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors` | `950 Mo` |
| Interpolation optique | `ComfyUI/custom_nodes/ComfyUI-Frame-Interpolation/ckpts/rife/rife426.pth` | `24 Mo` |

- **Capacités déclarées** : `16:9`, `9:16`, `1:1`, `4:3`, `3:4` · `720p`, `1080p` · `5s`, `10s`, `auto` · `fps` (`Same as source`, `24fps`, `48fps`, `60fps`) · jusqu'à `2` images de référence · audio natif stéréo.
- **Benchmark GPU (`704×1280 @ 24 fps`, `5,04s`)** : `ltx-2.5` standard `152,6s` (froid) / `14 644 MiB` ; `ltx-2.5-heretic` `94,5s` (chaud) / `14 648 MiB` (respect net des scènes dramatiques intenses).

**MiniMax H3 Video (`minimax-h3`)** :

| Composant | Fichier | Taille |
| :--- | :--- | :--- |
| Diffusion | `ComfyUI/models/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `21,0 Go` |
| LoRA turbo 8-step | `ComfyUI/models/loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors` | `1,9 Go` |
| Encodeur texte/vision | `ComfyUI/models/text_encoders/H3/qwen3vl_32b_h3_ultra_uncensored_heretic_int8_convrot.safetensors` | `24,55 GiB` |
| VAE vidéo | `ComfyUI/models/vae/minimax_h3_video_vae_int8_convrot.safetensors` | `2,7 Go` |
| VAE audio | `ComfyUI/models/vae/minimax_h3_audio_vae_fp32.safetensors` | `578 Mo` |

- **Résolution & steps (calibré 2026-12-23)** : la résolution passe par le nœud `115 ResolutionSelector` (`megapixels`, multiple 32) : `720p`/`1080p`/`4K` → `0,9 MP` (ex. `736×1280` en 9:16), sinon `0,4 MP` (`480×864`, option rapide). `8 steps` = LoRA turbo (défaut) ; `20–25` = qualité maximale. Le `114_crop` (ImageScale center/lanczos) recadre le first-frame au ratio cible.
- **Benchmark GPU (9:16, seed `777123`, même image/prompt que LTX)** : `0,4 MP` turbo 8 steps → `103,7s` / pic `14 286 MiB` ; `0,9 MP` turbo 8 steps → `213,3s` / pic `14 926 MiB`. Chorégraphie fidèle (poussée bras tendu, recul genoux fléchis, zéro collision de membres) là où LTX-2.5 standard transformait la dispute en câlin.

### 3.3. Lip-Sync (`latentsync`, `longcat-avatar-1.5` & `wan2.2-s2v`)

Les trois moteurs couvrent des besoins complémentaires :

| Moteur | Cas d'usage idéal | Composants clés | Taille |
| :--- | :--- | :--- | :--- |
| **LatentSync v1.6** | Doublage d'une vidéo existante (re-synchro labiale sans refaire le cadrage ni la scène) | `ComfyUI/models/latentsync/latentsync_unet.pt` + `auxiliary/` + `whisper/` (`symlink` depuis `~/tools/LatentSync/checkpoints`) + cache `sd-vae-ft-mse` | `5,4 Go` + `320 Mo` |
| **LongCat-Avatar-1.5** | Dialogue 1 ou 2 personnages dans un seul plan depuis 1 image fixe + 2 audios (`Voix 1 / Voix 2`) ou 2 répliques TTS `@Perso "..."` | `diffusion_models/LongCat-Avatar-15_comfy-Q4_K_M.gguf` (`12 Go`) + `audio_encoders/whisper-large-v3.safetensors` (`2,9 Go`) + `loras/longcat-avatar-1.5-dmd_lora_comfy.safetensors` (`1,2 Go`) + `umt5_xxl` + `wan_2.1_vae` (partagés) | `~16,1 Go` dédiés |
| **Wan 2.2 S2V 14B** | Génération d'avatar parlant à partir d'une image fixe et d'un audio (mouvements de tête et du haut du corps) | `diffusion_models/Wan2.2-S2V-14B-Q4_K_M.gguf` (`13 Go`) + `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (`6,3 Go`) + `audio_encoders/wav2vec2_large_english_fp16.safetensors` (`602 Mo`) + `vae/wan_2.1_vae.safetensors` (`243 Mo`) + `loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors` (`1,2 Go`) | `~21,3 Go` |

- **Benchmark `LongCat-Avatar-1.5` (`480×832 @ 25 fps`, `3,88s`, `97` f, `8 steps`)** : **`blocks_to_swap=30` retenu** (`499,0s`, `max_reserved=10,281 GB`, `peak_vram=10 842 MiB`) face à `bs=16` (`504,2s`, `max_reserved=13,625 GB`). Requiert une image fixe (`supportsVideoRef=false`) et les 4 correctifs appliqués dans `ComfyUI/custom_nodes/ComfyUI-WanVideoWrapper/`.

### 3.4. Upscale (`flashvsr-upscale` & `ultrasharp-v2`)

| Moteur | Cible | Composants clés | Taille |
| :--- | :--- | :--- | :--- |
| **FlashVSR 1.1** | Super-résolution vidéo (`1080p` → `4K`) en 1 passe streaming | `FlashVSR/FlashVSR1_1.safetensors` (`5,3 Go`), `LQ_proj_in.safetensors` (`550 Mo`), `TCDecoder.safetensors` (`173 Mo`), `Wan2.1_VAE.safetensors` (`243 Mo`), `Prompt.safetensors` (`4,1 Mo`) | `6,3 Go` |
| **4x-UltraSharpV2** | Agrandissement d'images fixes (`1080p` / `4K` / `8K`) et fallback FFmpeg | `upscale_models/4x-UltraSharpV2.safetensors` | `134 Mo` |

### 3.5. Audio, Musique, TTS & STT

| Usage | Modèle | Fichiers / service | Taille |
| :--- | :--- | :--- | :--- |
| **Musique & SFX (`acestep-1.5`)** | ACE-Step 1.5 Turbo | `diffusion_models/acestep_v1.5_turbo.safetensors` (`4,5 Go`) + `text_encoders/qwen_1.7b_ace15.safetensors` (`3,5 Go`) + `qwen_0.6b_ace15.safetensors` (`1,2 Go`) + `vae/ace_1.5_vae.safetensors` (`322 Mo`) | `~9,5 Go` |
| **TTS haute qualité** | Qwen3-TTS 1.7B Base | `ComfyUI/models/tts/qwen3-tts-1.7b-base/` (`model.safetensors` `3,6 Go` + `speech_tokenizer`) | `4,3 Go` |
| **TTS rapide léger** | Kokoro v1.0 | `ComfyUI/models/tts/kokoro/kokoro-v1_0.pth` + `voices/` | `314 Mo` |
| **TTS API Bionic** | Phonon 40M Multilingual | Servi par Bionic (`:1235/v1/models`) | Externe Bionic |
| **STT (transcription)** | SenseVoice / Whisper | `.lmstudio/models/koboldcpp/whisper/sensevoice-small-q8-audiocpp-v1.gguf` (servi via `whisper` sur Bionic) | `243 Mo` |

### 3.6. LLM, Vision, Agents & Brand Kit (`qwen4-35b-a3b`)

| Composant | Fichier / ID Bionic | Taille | Rôle |
| :--- | :--- | :--- | :--- |
| **LLM principal (MoE)** | `tanarchy/Qwen4-35B-A3B-Uncensored-GSQ-RCO-GGUF/*-IQ2_S-0000{1,2}-of-00002.gguf` (`qwen4-35b-a3b-uncensored-gsq-rco`) | `13 Go` + `21 Go` (`34 Go` disque, `~12,5 GiB` actifs VRAM en mode 100 % GPU avec `n-gram` Q8_0 déporté) | Proxy `/v1/chat/completions`, assistant Studio, `StoryDirector`, compilation Brand Kit, agents. |
| **Vision multimodale** | `tanarchy/Qwen4-35B-A3B-Uncensored-GSQ-RCO-GGUF/mmproj-Qwen4-35B-A3B-BF16.gguf` | `861 Mo` | Analyse d'images de référence, extraction visuelle Brand Kit. |
| **Embeddings** | `text-embedding-nomic-embed-text-v1.5` | Servi par Bionic (`:1235`) | Vecteurs sémantiques locaux. |

---

## 4. Règles d'orchestration VRAM et bonnes pratiques

1. **Un seul moteur lourd actif en VRAM** : `LTX-2.5 22B` / `Heretic` (`14–14,6 Go`), `FLUX.2 [klein 9B]` (`9,6 Go`), `LongCat-Avatar-1.5` (`10,8 Go` avec `bs=30`), `Wan 2.2 S2V 14B` (`13 Go`), `FlashVSR 1.1` (`5,3 Go`) et `Qwen4 35B-A3B` (`~12,5 GiB`) ne peuvent pas résider simultanément sur les `15 352 MiB` de la RTX 5000 Ada.
2. **Séquence recommandée pour un film court complet** :
   - **Étape 1 (Texte / Storyboard)** : `Qwen4 35B-A3B` découpe le script en plans et enrichit les prompts (Brand Kit + personnages `@Nom`).
   - **Étape 2 (Images clés / Ancres)** : `FLUX.2 [klein 9B]` génère les visuels clés et références d'identité (`4 steps`).
   - **Étape 3 (Vidéo + audio)** : `LTX-2.5 22B` (ou `LTX-2.5 22B Heretic` pour scènes dramatiques intenses) anime les plans (`5s` ou `10s`) avec interpolation optique `RIFE 4.26` (`48fps`).
   - **Étape 4 (Voix & Lip-Sync)** : `Qwen3-TTS` / `Kokoro` / `Phonon` / `edge-tts` produit les dialogues, puis `LatentSync v1.6` (doublage vidéo), `LongCat-Avatar-1.5` (dialogue 2 orateurs dans un seul plan depuis image fixe) ou `Wan 2.2 S2V` (avatar parlant solo) synchronise les visages.
   - **Étape 5 (Musique)** : `ACE-Step 1.5 Turbo` génère l'habillage musical stéréo.
   - **Étape 6 (Finition 4K)** : `FlashVSR 1.1` met à l'échelle les vidéos finales, `4x-UltraSharpV2` traite les images fixes.
3. **Catalogue actif ciblé** : La station expose **`10` modèles locaux** dans `/api/models` (`ltx-2.5`, `ltx-2.5-heretic`, `flux-2-klein-9b`, `qwen4-35b-a3b`, `flashvsr-upscale`, `ultrasharp-v2`, `latentsync`, `longcat-avatar-1.5`, `wan2.2-s2v`, `acestep-1.5`), plus les modèles auxiliaires TTS/STT/RIFE/Embeddings.
4. **Détection dynamique** : La source de vérité exécutée au démarrage du worker local reste [`app/local_worker/catalog.py`](app/local_worker/catalog.py) ; un modèle n'apparaît comme `Local` dans `/api/models` que si l'ensemble de ses poids et gabarits de workflow requis est présent sur disque.
