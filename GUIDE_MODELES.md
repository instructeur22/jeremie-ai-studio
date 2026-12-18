# Guide de répartition des modèles — Jeremie AI Studio (100 % Local)

Ce guide documente la répartition officielle des modèles IA locaux utilisés par **Jeremie AI Studio** sur la station de travail, sans aucun déport vers le cloud ni Google Colab. Toutes les tailles disque et identifiants ci-dessous correspondent à l'inventaire réel de la machine et à la détection dynamique de [`app/local_worker/catalog.py`](app/local_worker/catalog.py).

---

## 1. Profil matériel de référence

| Ressource | Valeur vérifiée | Impact sur l'allocation des modèles |
| :--- | :--- | :--- |
| **GPU** | `NVIDIA RTX 5000 Ada Generation Laptop GPU` (`15 352 MiB` VRAM) | Un seul modèle de diffusion lourd actif à la fois ; éviction séquentielle obligatoire avant tout basculement. |
| **RAM système** | `52 Gi` total | Marge large pour le déchargement temporaire des encodeurs texte, le streaming de génération et l'orchestration FastAPI (< 80 Mo). |
| **Swap** | `16 Gi` | Filet de sécurité lors du chargement des shards GGUF volumineux. |
| **Stockage ComfyUI** | `93 Gi` (`/home/instructeur/ComfyUI/models/`) | Héberge diffusion, encodeurs texte, VAEs, LoRAs, TTS, LatentSync, FlashVSR et Upscale image. |
| **Stockage LM Studio / Bionic** | `~34,2 Gi` (`/mnt/c/Users/HP/.lmstudio/models/`) | Héberge le LLM principal `Qwen4-35B-A3B` (2 shards + vision `mmproj`) et `sensevoice-small` (`whisper`). |
| **Cache Hugging Face** | `~320 Mo` (`~/.cache/huggingface/hub/`) | Dépendances auxiliaires (`sd-vae-ft-mse` pour LatentSync et métadonnées FlashVSR / LatentSync). |

> **Règle d'or VRAM (15 352 MiB)** : Si un service résident (ex. serveur LLM Bionic avec `Qwen4 35B-A3B` + vision `mmproj`) occupe une grande partie de la VRAM, il faut soit libérer la VRAM avant un rendu vidéo/image lourd, soit laisser le `ModelSwapper` local (`app/local_worker/model_swapper.py`) purger le pipeline actif (`del active_pipeline`, `gc.collect()`, `torch.cuda.empty_cache()`).

---

## 2. Matrice synthétique : fonction du Studio → modèle principal

| Fonction Jeremie AI Studio | ID catalogue (`/api/models`) | Modèle actif retenu | Moteur local | Rôle précis |
| :--- | :--- | :--- | :--- | :--- |
| **Image (T2I & édition multi-refs)** | `flux-2-klein-9b` | **FLUX.2 [klein 9B] Q8_0** | ComfyUI (`:8188`) | Génération d'images haute fidélité et édition jusqu'à 4 références (`4 steps`). |
| **Vidéo (T2V, I2V & Storyboard)** | `ltx-2.5` | **LTX-2.5 22B Distilled (UD-Q4_K_XL)** | ComfyUI (`:8188`) | Génération vidéo `5s`/`10s` + audio natif stéréo + upscaler latent spatial x2. |
| **Fluidité vidéo (48 / 60 fps)** | Post-traitement vidéo | **RIFE 4.26 (`rife426.pth`)** | ComfyUI Frame Interpolation | Interpolation optique de la cadence vidéo sans dégradation de mouvement. |
| **Lip-Sync (doublage vidéo existante)** | `latentsync` | **ByteDance LatentSync v1.6** | Worker Python (`~/tools/LatentSync`) | Synchronisation labiale précise sur une vidéo source + piste vocale. |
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

Modèle unique retenu pour éliminer toute redondance (NoctQ V4 et Z-Image-Turbo retirés du disque).

| Composant | Fichier | Taille |
| :--- | :--- | :--- |
| Diffusion | `ComfyUI/models/diffusion_models/flux-2-klein-9b-Q8_0.gguf` | `9,6 Go` |
| Encodeur texte | `ComfyUI/models/text_encoders/qwen_3_8b_fp8mixed.safetensors` | `8,1 Go` |
| VAE | `ComfyUI/models/vae/full_encoder_small_decoder.safetensors` | `238 Mo` |

- **Capacités déclarées** : `1:1`, `16:9`, `9:16`, `4:3`, `3:4` · `1024x1024`, `1536x1024`, `1024x1536` · jusqu'à `4` images de référence · `seed` supporté.
- **Note de compatibilité** : Si un ancien prompt cible `noctq-v4`, `z-image-turbo` ou `flux-kontext-dev`, l'interface et le catalogue n'exposent plus ces modèles tant que leurs poids ne sont pas réinstallés.

### 3.2. Vidéo & interpolation (`ltx-2.5` + `RIFE 4.26`)

| Composant | Fichier | Taille |
| :--- | :--- | :--- |
| Diffusion | `ComfyUI/models/diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf` | `14 Go` |
| Encodeur texte | `ComfyUI/models/text_encoders/gemma4_12b_ltx25-int8.safetensors` | `13 Go` |
| VAE vidéo | `ComfyUI/models/vae/ltx-2.5-video-vae-bf16.safetensors` | `1,4 Go` |
| VAE audio | `ComfyUI/models/vae/ltx-2.5-audio-vae-bf16.safetensors` | `348 Mo` |
| Upscaler latent x2 | `ComfyUI/models/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors` | `950 Mo` |
| Interpolation optique | `ComfyUI/custom_nodes/ComfyUI-Frame-Interpolation/ckpts/rife/rife426.pth` | `24 Mo` |

- **Capacités déclarées** : `16:9`, `9:16`, `1:1`, `4:3`, `3:4` · `720p`, `1080p` · `5s`, `10s`, `auto` · `fps` (`Same as source`, `24fps`, `48fps`, `60fps`) · jusqu'à `2` images de référence · audio natif stéréo.
- **Remarque** : Les modèles vidéo `MiniMax H3` et `Wan 2.2 I2V` ne sont pas installés sur la station afin d'éviter la duplication avec `LTX-2.5`. La détection dans `catalog.py` ne les affiche donc pas tant que leurs poids sont absents.

### 3.3. Lip-Sync (`latentsync` & `wan2.2-s2v`)

Les deux moteurs couvrent des besoins complémentaires non redondants (`InfiniteTalk` a été supprimé) :

| Moteur | Cas d'usage idéal | Composants clés | Taille |
| :--- | :--- | :--- | :--- |
| **LatentSync v1.6** | Doublage d'une vidéo existante (re-synchro labiale sans refaire le cadrage ni la scène) | `ComfyUI/models/latentsync/latentsync_unet.pt` + `auxiliary/` + `whisper/` (`symlink` depuis `~/tools/LatentSync/checkpoints`) + cache `sd-vae-ft-mse` | `5,4 Go` + `320 Mo` |
| **Wan 2.2 S2V 14B** | Génération d'avatar parlant à partir d'une image fixe et d'un audio (mouvements de tête et du haut du corps) | `diffusion_models/Wan2.2-S2V-14B-Q4_K_M.gguf` (`13 Go`) + `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (`6,3 Go`) + `audio_encoders/wav2vec2_large_english_fp16.safetensors` (`602 Mo`) + `vae/wan_2.1_vae.safetensors` (`243 Mo`) + `loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors` (`1,2 Go`) | `~21,3 Go` |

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

1. **Un seul moteur lourd actif en VRAM** : `LTX-2.5 22B` (`14 Go`), `FLUX.2 [klein 9B]` (`9,6 Go`), `Wan 2.2 S2V 14B` (`13 Go`), `FlashVSR 1.1` (`5,3 Go`) et `Qwen4 35B-A3B` (`~12,5 GiB`) ne peuvent pas résider simultanément sur les `15 352 MiB` de la RTX 5000 Ada.
2. **Séquence recommandée pour un film court complet** :
   - **Étape 1 (Texte / Storyboard)** : `Qwen4 35B-A3B` découpe le script en plans et enrichit les prompts (Brand Kit + personnages `@Nom`).
   - **Étape 2 (Images clés / Ancres)** : `FLUX.2 [klein 9B]` génère les visuels clés et références d'identité (`4 steps`).
   - **Étape 3 (Vidéo + audio)** : `LTX-2.5 22B` anime les plans (`5s` ou `10s`) avec interpolation optique `RIFE 4.26` (`48fps`).
   - **Étape 4 (Voix & Lip-Sync)** : `Qwen3-TTS` / `Kokoro` / `Phonon` produit les dialogues, puis `LatentSync v1.6` (doublage) ou `Wan 2.2 S2V` (avatar parlant) synchronise le visage.
   - **Étape 5 (Musique)** : `ACE-Step 1.5 Turbo` génère l'habillage musical stéréo.
   - **Étape 6 (Finition 4K)** : `FlashVSR 1.1` met à l'échelle les vidéos finales, `4x-UltraSharpV2` traite les images fixes.
3. **Ne pas dupliquer les rôles** : Les modèles redondants ou vieillissants (`NoctQ V4`, `Z-Image-Turbo`, `MiniMax H3`, `Wan 2.2 I2V`, `InfiniteTalk`, `Huihui-Qwen3.8-27B`) ne font plus partie de la cible locale afin de préserver l'espace disque et simplifier le sélecteur de modèles.
4. **Détection dynamique** : La source de vérité exécutée au démarrage du worker local reste [`app/local_worker/catalog.py`](app/local_worker/catalog.py) ; un modèle n'apparaît comme `Local` dans `/api/models` que si l'ensemble de ses poids et gabarits de workflow requis est présent sur disque.
