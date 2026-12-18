# Architecture & Cartographie du Projet — Jeremie AI Studio

> **Statut documentaire — architecture 100 % locale.** Les documents numérotés décrivent l'évolution Jeremie AI Studio. Le déport Google Colab a été intégralement supprimé : le code actuel exécute exclusivement le moteur `local` via `app/local_worker/` (`/infer`, `/tasks/{task_id}/status`, `/tasks/{task_id}/cancel`, `/files/{path}`), ComfyUI Headless (`:8188`) et Bionic / LM Studio (`:1235`). Catalogue hors-ligne, LoRAs avancés, mode API externe et validation `acceptedInputTypes` restent des évolutions cibles. Voir [SPECIFICATION01.md](SPECIFICATION01.md) et [GUIDE_MODELES.md](GUIDE_MODELES.md).

**Catalogue cible** : le sélecteur lit uniquement `data/models.json` ; scans Local et imports custom y écrivent via `JSONDocumentStore`. Les signatures de `known_models_catalog.json` servent de gabarits en lecture seule. Voir le contrat détaillé dans [SPECIFICATION01.md](SPECIFICATION01.md).

## 1. Vue d'Ensemble du Système

**Jeremie AI Studio** est une plateforme de création multimédia assistée par IA structurée autour d'un backend local FastAPI ultra-léger (< 80 Mo de RAM) et d'une application monopage React (SPA) exposant un commutateur global **`[ Studio | Agents ]`**, un catalogue utilisateur cible (`data/models.json`, disponibilité hors-ligne à implémenter ; actuellement `GET /api/models` interroge le worker local et peut retourner 503), et une exécution **100 % locale** :
1. **`Local` (GPU PC)** : exécute les modèles sur la station via `app/local_worker/` (`:8190`), **ComfyUI en mode "Headless API"** (`127.0.0.1:8188`), **LatentSync v1.6** et **Bionic / LM Studio** (`:1235`). Voir [`GUIDE_MODELES.md`](GUIDE_MODELES.md) pour la répartition des poids.
2. **`API` (Clés API — cible optionnelle non active)** : appels directs aux fournisseurs externes configurés par l'utilisateur si activés ultérieurement.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                          MACHINE LOCALE (STATION 100 % LOCALE)                         │
│                                                                                        │
│   ┌──────────────────────────────────┐          ┌──────────────────────────────────┐   │
│   │        Frontend SPA React        │          │      Backend Local FastAPI       │   │
│   │  (Vite 5, Tailwind v3, Radix UI) │  HTTP /  │   (Python 3.10+, Orchestrateur)  │   │
│   │                                  │◄────────►│                                  │   │
│   │  • Switch : [ Studio | Agents ]  │   SSE    │  • WorkerGateway (local uniquement)│ │
│   │  • 6 Pôles : Image, Video,       │          │  • LocalModelRegistry & LoRAs    │   │
│   │    Audio, Lip sync,              │          │  • ComfyWorkflowCompiler         │   │
│   │    Upscaling, 3D Gen             │          │  • Persistance JSON & Médias     │   │
│   │  • Pilule LoRA & Filtre fichiers │          │                                  │   │
│   └──────────────────────────────────┘          └───┬──────────────┬───────────────┘   │
└─────────────────────────────────────────────────────┼──────────────┼───────────────────┘
                                                      │              │
                                       ┌──────────────┘              └────────────────────────┐
                                       ▼                                                      ▼
┌────────────────────────────────────────────────┐  ┌────────────────────────────────────────────────┐
│       MOTEUR LOCAL (COMFYUI HEADLESS)          │  │    WORKER LOCAL (`app/local_worker/` :8190)    │
│                                                │  │                                                │
│  • ComfyUI Headless API (127.0.0.1:8188)       │  │  • Dynamic Model Swapper (RTX 5000 Ada 15 Go)  │
│  • FLUX.2, LTX-2.5, Wan 2.2 S2V, ACE-Step 1.5  │  │  • LatentSync v1.6 (`~/tools/LatentSync`)      │
│  • FlashVSR 1.1, 4x-UltraSharpV2, RIFE 4.26    │  │  • Proxy Bionic / LM Studio LLM (:1235)        │
└────────────────────────────────────────────────┘  └────────────────────────────────────────────────┘
```

---

## 2. Cartographie des Répertoires

```
jeremie-ai-studio/
├── SPECIFICATION01.md             # Spécifications fonctionnelles et techniques Jeremie AI Studio
├── UI_SPECIFICATION01.md          # Spécifications ergonomiques (6 pôles, LoRA, Local, Switch)
├── DESIGN_SPECIFICATION01.md      # Tokens de design, pilule LoRA, switch Studio/Agents
├── ARCHITECTURE01.md              # Cartographie d'architecture et flux du système (ce fichier)
│
├── app/                           # Backend local FastAPI
│   ├── main.py                    # Point d'entrée de l'API locale et distribution SPA
│   ├── config.py                  # Configuration globale (Local Worker, ComfyUI, Bionic)
│   ├── models/
│   │   └── domain.py              # Modèles Pydantic v2 (Generation, LoraConfig, ModelSpec...)
│   ├── api/                       # Routeurs HTTP & SSE
│   │   ├── routes_config.py       # Configuration locale & processus ComfyUI
│   │   ├── routes_models.py       # Scan des modèles connus, ajout de workflow custom & LoRAs
│   │   ├── routes_generation.py   # Génération multimédia (6 pôles) + validation des fichiers
│   │   └── routes_crud.py         # Générations, Favoris, Projets, Brand Kits
│   ├── services/                  # Logique métier et orchestration
│   │   ├── worker_gateway.py      # Routage local vers `app/local_worker/` (`X-Worker-Secret`)
│   │   ├── comfy_process.py       # Gestion hybride du processus ComfyUI Headless (:8188)
│   │   ├── model_registry.py      # Catalogue utilisateur dynamique (data/models.json) + auto-scan
│   │   ├── lora_registry.py       # Registre et import des LoRAs (baseModel, triggerWord, aperçu)
│   │   ├── comfy_compiler.py      # Compilation JSON simple -> Workflow API ComfyUI + LoRA
│   │   ├── api_provider_client.py # Exécution directe via clés API externes
│   │   ├── brand_compiler.py      # Compilation déterministe du Brand Kit
│   │   └── task_orchestrator.py   # Cycle de vie des tâches, bus SSE et annulation
│   ├── local_worker/              # Serveur d'inférence GPU local (`:8190`)
│   │   ├── server.py              # Application FastAPI locale (`create_worker_app`)
│   │   ├── catalog.py             # Détection dynamique des modèles locaux installés
│   │   ├── comfyui_runner.py      # Orchestration des workflows ComfyUI
│   │   ├── chat_proxy.py          # Proxy LLM vers Bionic / LM Studio (:1235)
│   │   └── model_swapper.py       # Gestionnaire VRAM séquentiel (CUDA)
│   └── storage/                   # Persistance atomique
│       ├── json_store.py          # JSONDocumentStore (asyncio.Lock + .tmp + os.replace)
│       └── media_store.py         # MediaFileStore (isolation storagePath et outputs/)
│
├── workflows/                     # Gabarits ComfyUI API (.api.json) des modèles connus
│   ├── video/                     # text_to_video.api.json, first_frame_to_video.api.json, last_frame_to_video.api.json, first_last_frame_to_video.api.json, reference_to_video.api.json, hybrid_reference_flf.api.json
│   ├── image/                     # text_to_image.api.json, image_reference.api.json
│   ├── audio/                     # text_to_audio.api.json, voice_clone.api.json, music.api.json, video_to_audio.api.json
│   ├── lipsync/                   # lipsync.api.json
│   ├── upscale/                   # upscale_image.api.json, upscale_video.api.json
│   └── 3d/                        # text_to_3d.api.json, single_image_to_3d.api.json, multiview_to_3d.api.json, rig_animate_3d.api.json
│
├── frontend/                      # Application React SPA (TypeScript strict)
│   └── src/
│       ├── components/
│       │   ├── layout/            # TopNavBar avec Switch [ Studio | Agents ] & Sélecteur Moteur
│       │   ├── gallery/           # Grille média (7 types de cartes dont 3D) et modale Remix
│       │   ├── dock/              # FloatingPromptDock (6 onglets, LoraPillControl, contrôles atomiques)
│       │   ├── models/            # Modale Add / Map Model (import workflow_api.json)
│       │   └── brandkit/          # Popover et modales Brand Kit
│       ├── context/               # État réactif (mode Studio/Agents, moteur actif, modèle, LoRAs)
│       └── services/              # Client API et SSE typé
│
├── data/                          # Persistance JSON locale
│   ├── generations.json
│   ├── brand_kits.json
│   ├── projects.json
│   ├── config.json
│   ├── known_models_catalog.json
│   ├── models.json                # Catalogue unique éditable, workflows custom inclus
│   └── loras.json
│
└── outputs/                       # Binaires générés (.mp4, .png, .wav, .mp3, .flac, .glb, .fbx, .obj)
```

---

## 3. Flux de Données & Responsabilités

### 3.1. Cycle de Génération Local (`local`)
**État actuel Local** : les requêtes passent par `local.workerUrl` (`:8190`) avec l'en-tête `X-Worker-Secret` : `POST /infer`, `GET /tasks/{task_id}/status`, `POST /tasks/{task_id}/cancel`, `GET /files/{path}`.

1. L’utilisateur choisit son mode (`Image`, `Video`, `Audio`, `Lip sync`, `Upscaling`, `3D Gen`), sélectionne un modèle local, active éventuellement un ou plusieurs **LoRAs** compatibles et dépose ses références.
2. La requête JSON simple est envoyée à `POST /api/generate/media`.
3. `WorkerGateway` achemine la tâche vers le worker local (`http://127.0.0.1:8190/infer`) qui exécute :
   - **Via ComfyUI Headless (`:8188`)** : `comfyui_runner.py` prépare le workflow API correspondant aux références fournies et soumet le graphe.
   - **Via LatentSync v1.6** : `lipsync_runner.py` lance le pipeline de doublage labial dans `~/tools/LatentSync`.
   - **Via Bionic / LM Studio (`:1235`)** : `chat_proxy.py` relaie les requêtes LLM en streaming.
4. La progression est diffusée en direct via Server-Sent Events (`GET /api/tasks/{task_id}/status`).
5. Dès l'achèvement, `MediaFileStore` enregistre le binaire dans le dossier résolu (`storagePath` du projet, `outputs/projects/<id>/` ou `outputs/YYYY-MM-DD/`) et `JSONDocumentStore` met à jour `data/generations.json`.
