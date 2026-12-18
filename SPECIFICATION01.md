# Spécifications Fonctionnelles & Techniques — Jeremie AI Studio

> **Statut documentaire — architecture de référence 100 % locale.** Le code actuel de **Jeremie AI Studio** exécute exclusivement le moteur `local` via `app/local_worker/` (`:8190`, `/infer`, `/tasks/{task_id}/status`, `/tasks/{task_id}/cancel`, `/files/{path}`), ComfyUI Headless (`:8188`), `LatentSync v1.6` et Bionic / LM Studio (`:1235`). Le catalogue hors-ligne éditable, les LoRAs avancés, le mode API optionnel et la validation `acceptedInputTypes` sont des évolutions futures. Voir [GUIDE_MODELES.md](GUIDE_MODELES.md).

## 1. Vision du Projet

**Jeremie AI Studio** est un système **100 % local** de création multimédia par intelligence artificielle (image, vidéo, audio voix/musique/SFX, synchronisation labiale, upscaling et génération 3D future) exécuté sur la station de travail :
1. **`Local` (Worker GPU local `:8190` & ComfyUI Headless `:8188`)** : exécution locale complète via `app/local_worker/`, `ComfyUI` en arrière-plan, `LatentSync v1.6` et `Bionic / LM Studio` (`:1235`), sans aucun déport cloud ni tunnel public. Voir [`GUIDE_MODELES.md`](GUIDE_MODELES.md).
2. **`API` (Clés API externes — cible future optionnelle)** : appels directs aux fournisseurs d'inférence distants si activés ultérieurement.

**Cible à implémenter** : le catalogue de modèles n’est **jamais codé en dur** dans le serveur Python : il est persisté localement dans `data/models.json` (toujours accessible hors-ligne) et l'utilisateur peut librement **ajouter, configurer ou supprimer ses propres modèles** dans l'interface.

L'interface expose en barre supérieure un commutateur global **`[ Studio | Agents ]`** :
- **`Studio`** : l'interface de génération directe par galerie et *Floating Prompt Dock* modulaire.
- **`Agents`** : le point de bascule vers l'interface dédiée aux agents autonomes (connectée après harmonisation de sa palette de couleurs).

---

**Contrat cible du catalogue (commun aux trois moteurs)** : `data/models.json` est l'unique catalogue éditable et la source des sélecteurs hors-ligne. Chaque entrée porte un `id` unique et un `engine`. `data/known_models_catalog.json` est une bibliothèque de signatures et de gabarits en lecture seule, jamais une seconde liste affichée. Un scan ajoute ou actualise les entrées Local dans `models.json`, en conservant les choix utilisateur ; un import de workflow y écrit aussi ses bindings et capacités. Ajout, modification et suppression/masquage passent par `JSONDocumentStore` sur ce même document ; un modèle masqué conserve `hidden: true` pour qu’un scan ne le réactive pas. À la fusion par `id`, la valeur persistée de `hidden` a toujours priorité sur les valeurs par défaut du scan ; `hidden: false` est utilisé seulement à la création ou lors d’une réactivation explicite par l’utilisateur. Aucun fichier `custom_models.json` séparé n'est prévu. Ce catalogue local reste à implémenter : actuellement `GET /api/models` interroge le worker et peut retourner 503.

## 2. Architecture Globale

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│                                   MACHINE LOCALE (PC)                                   │
│                                                                                         │
│   ┌───────────────────────────────┐         ┌───────────────────────────────────────┐   │
│   │      Interface Web (UI)       │ <=====> │        Backend Local (FastAPI)        │   │
│   │                               │  HTTP   │                                       │   │
│   │  • Switch : [ Studio | Agents]│   SSE   │  • Gestionnaire d'état & configs      │   │
│   │  • 6 Pôles : Image, Video,    │         │  • Registre Modèles & LoRAs           │   │
│   │    Audio, Lip sync,           │         │  • Compilateur JSON -> ComfyUI API    │   │
│   │    Upscaling, 3D Gen          │         │  • Rapatriement auto des médias       │   │
│   │  • Pilule LoRA & Sélecteurs   │         │  • Persistance atomique JSON (data/)  │   │
│   └───────────────────────────────┘         └───┬───────────────┬───────────────┬───┘   │
└─────────────────────────────────────────────────┼───────────────┼───────────────┼───────┘
                                                  │               │               │
                                       ┌──────────────────────────┐
                                       │                          │
                                       ▼                          ▼
┌─────────────────────────────────────────────┐  ┌──────────────────────────────────────┐
│  MOTEUR LOCAL : WORKER & COMFYUI (:8190)    │  │   MOTEUR FUTUR : CLÉS API (OPTION)   │
│                                             │  │                                      │
│  • `app/local_worker/` (RTX 5000 Ada 15 Go) │  │  • Appels directs fournisseurs       │
│  • ComfyUI Headless API (127.0.0.1:8188)    │  │    si activés ultérieurement         │
│  • LatentSync v1.6 & RIFE 4.26              │  │                                      │
│  • Proxy Bionic / LM Studio LLM (:1235)     │  │                                      │
└─────────────────────────────────────────────┘  └──────────────────────────────────────┘
```

---

## 3. Spécifications de l'Interface Utilisateur (UI/UX)

### 3.1. Commutateur Global `[ Studio | Agents ]`
Placé dans la barre supérieure :
- **`Studio`** : affiche la grille de galerie et le *Floating Prompt Dock* à 6 onglets.
- **`Agents`** : bouton de bascule réservé à l'ouverture de l'espace Agents (aucun sous-écran intermédiaire n'est généré côté `Studio`).

### 3.2. Mode `Studio` : 6 Pôles de Création & Modularité par Schéma (`capabilities`)

L'interface repose sur une modularité stricte : **aucun écran ou page n'est codé en dur par modèle**. Chaque contrôle est une entité composant isolée (**un fichier par responsabilité**) qui ne s'affiche que si le modèle sélectionné déclare la capacité correspondante dans son schéma `capabilities`.

Le *Floating Prompt Dock* regroupe **6 onglets de catégorie** (l'ancien onglet `[ LLM ]` est retiré du Dock Studio) :
1. **`Image`** : génération d'images fixes, posters, cartes et visuels.
2. **`Video`** : génération vidéo (UGC, cinématique, tous formats réseaux sociaux).
3. **`Audio`** : modèles de voix (TTS / clonage), musique et effets sonores (SFX / Foley), incluant les modèles polyvalents (ex. *SeedAudio 1.0*) et les modèles spécialisés.
4. **`Lip sync`** : synchronisation labiale à partir d'un visage source et d'une piste vocale.
5. **`Upscaling`** : rehaussement de résolution image et vidéo jusqu'à 4K.
6. **`3D Gen`** : modèles de génération 3D (scène 3D par description, objet 3D depuis une image ou plusieurs angles, auto-rigging et animation 3D).

#### 3.2.1. Réutilisation de la Zone de Prompt et des Fentes de Référence (Zéro Composant Superflu)
- **Zone de Prompt Unique** :
  - Gère directement la description visuelle/sonore, le texte parlé (TTS), les paroles structurées (`[verse]`, `[chorus]`) et les balises d'expression (`[laugh]`, `[whisper]`) sans créer d'éditeur ou de champ de texte secondaire redondant.
- **Fentes de Référence Existantes & Validation Stricte des Fichiers** :
  - Les fentes du plateau supérieur (`Start frame`, `End frame`, `Image refs`, `Video refs`, `Audio refs`, ainsi que `Mesh ref` en 3D) sont réutilisées pour tous les pôles :
    - Une vidéo à bruiter en Audio/SFX (Video-to-Audio / Foley) se dépose directement dans `Video refs` (ingrédient vidéo).
    - Un échantillon vocal pour le clonage de voix se dépose dans `Audio refs` (ou dans la fente dédiée `Voice clone` si le modèle distingue un ingrédient musical d'une empreinte vocale).
    - Les vues d'un objet à convertir en 3D se déposent dans `Image refs` (1 image ou jusqu'à 4 angles `Front`/`Back`/`Left`/`Right` selon le modèle), et le maillage à rigger/animer dans `Mesh ref` (`.glb`, `.obj`, `.fbx`).
  - **Blocage des fichiers incompatibles (`acceptedInputTypes`)** : le système vérifie systématiquement les types d'entrées supportés par le modèle actif et **empêche le chargement de tout fichier incompatible** (ex. rejet immédiat du dépôt d'une image sur un modèle purement audio, ou d'un fichier audio sur un modèle 3D).

#### 3.2.2. Conditionnement Vidéo & Règle de Subsomption
1. **Mode Ingrédients (*Ingredient Mode* / `reference-to-video`)** : maintien de l'identité sémantique (Dataset Bible : personnages, décors, objets, effets, ou clip vidéo précédent $N-1$). Jusqu'à 9 références.
2. **Mode Temporel (*Frame Chaining*)** : première image (`Start frame` / `first-frame-to-video`) et/ou dernière image (`End frame` / `first-last-frame-to-video`).
* **Règle de subsomption obligatoire** : tout modèle supportant le mode complet (`Start frame` + `End frame` + `Ingrédients`) supporte obligatoirement l'ensemble des modes partiels et unitaires.

#### 3.2.3. Pilule Dédiée `[ LoRA ]` dans la Rangée Inférieure du Dock
- **Emplacement** : pilule dédiée dans la rangée du bas du Dock (à côté du modèle, du ratio et de la résolution), affichée dès que `capabilities.supportsLora === true`.
- **Filtrage par compatibilité** : le popover n'affiche **que les LoRAs compatibles avec le modèle actif** (`baseModel` : ex. uniquement les LoRAs `wan2.1` lorsque *Wan 2.1* est sélectionné).
- **Sélection 1-clic & Curseur dépliable** :
  - Un clic active ou désactive le LoRA avec son poids automatique par défaut (ex. `0.8`). Plusieurs LoRAs peuvent être activés simultanément.
  - Un petit curseur de poids discret ou dépliable (`0.1` à `1.5`) permet d'affiner la force uniquement si l'utilisateur souhaite la modifier.
- **Ajout / Import de LoRA** : permet d'enregistrer un LoRA avec une **image d'aperçu**, un **nom** et un **mot-clé déclencheur (`triggerWord`)** qui est injecté automatiquement dans le prompt lors de la génération.

#### 3.2.4. Pilules Dynamiques Spécifiques aux Onglets `[ Audio ]` et `[ 3D Gen ]`
Affichées uniquement lorsque le modèle sélectionné les déclare dans `capabilities` :
- **En mode `[ Audio ]`** :
  - **Sous-mode (`audioSubMode`)** : `[Voice | Music | SFX]` pour les modèles hybrides (ex. *SeedAudio 1.0*).
  - **Voix / Langue (`voicePreset`)** : sélecteur de voix intégrée (ex. *Kokoro-82M*, *Qwen2.5-Omni*).
  - **Mode Vocal (`vocalMode`)** : `[Vocal + Inst | Instrumental]` pour les modèles musicaux (*ACE-Step*, *DiffRhythm*, *YuE*).
  - **Vitesse / Expressivité (`speed` / `emotion`)** : vitesse d'élocution (`0.5x–2.0x`) ou intensité émotionnelle (*Chatterbox*, *CosyVoice 2*).
  - **Durée (`duration`)** et **Format de sortie (`outputFormat`)** : `.wav`, `.mp3`, `.flac`.
- **En mode `[ 3D Gen ]`** :
  - **Sous-mode 3D (`threeDSubMode`)** : `Scene 3D`, `Object 3D (Single/Multi-view)`, `Rig & Animate`.
  - **Résolution Géométrique (`octreeResolution`)** : `256`, `384`, `512` (*Hunyuan3D-2*, *TripoSG*, *Step1X-3D*).
  - **Polycount (`targetPolycount`)** : `10k`, `40k`, `100k`, `Raw`.
  - **Texture PBR (`pbrTexture`)** : commutateur `[PBR On | Off]` (génération des textures Albedo/Normal/Metallic/Roughness vs géométrie seule).
  - **Topologie (`remeshTopology`)** : `[Triangle | Quad]`.
  - **Options de Rigging & Animation (`skeletonTemplate` / `animationPreset`)** : type de squelette (`Auto`, `Humanoid`, `Quadruped`) et animation (`T-Pose`, `Idle`, `Walk`, `Run`, ou référence mouvement) lorsque un modèle de rig/animation (*UniRig*, *Puppeteer*, *Make-It-Animatable*) est sélectionné.
  - **Format 3D (`outputFormat`)** : `.glb`, `.fbx`, `.obj`, `.ply`.

---

## 4. Spécifications du Moteur d'Exécution Local (`Local`, cible future `API`)

**Contrat actuel** : `ExecutionMode` et `WorkerGateway` acceptent exclusivement `executionMode: "local"`. Les anciennes valeurs de configuration sont normalisées vers `"local"` par `coerce_local_mode`. Le client API externe reste une évolution future.

### 4.1. Worker GPU Local (`app/local_worker/`) & Détection Matérielle
1. **Architecture 100 % locale sans tunnel externe** :
   - Le backend appelle directement `local.workerUrl` (par défaut `http://127.0.0.1:8190`) avec l'en-tête `X-Worker-Secret` (configuré via `LOCAL_STUDIO_SECRET` ; repli compatible `local.secret`).
   - Zéro tunnel public, zéro compte cloud requis pour générer images, vidéos, audio, lip-sync, upscale ou chat LLM.
2. **Gestion VRAM Séquentielle (`ModelSwapper` CUDA)** :
   - Sur la station (`NVIDIA RTX 5000 Ada`, `15 352 MiB` VRAM), un seul modèle de diffusion lourd réside activement en VRAM.
   - Le worker mesure dynamiquement la VRAM libre réelle (`torch.cuda.mem_get_info()`) et évince le pipeline précédent (`del active_pipeline`, `gc.collect()`, `torch.cuda.empty_cache()`) dès que la mémoire disponible est insuffisante.
3. **Catalogue dynamique (`app/local_worker/catalog.py`)** :
   - Expose uniquement les modèles dont les poids et gabarits de workflow requis sont présents localement. Voir [`GUIDE_MODELES.md`](GUIDE_MODELES.md).

### 4.2. Moteur `Local` : Exécution sur PC via ComfyUI "Headless API"

**Contrat Local actuel** : `WorkerGateway` résout `local.workerUrl` (par défaut `http://127.0.0.1:8190`), appelle `POST /infer`, suit `GET /tasks/{task_id}/status`, annule via `POST /tasks/{task_id}/cancel` et télécharge via `GET /files/{path}`. Le backend attend ce protocole worker ; il ne peut pas pointer directement vers le serveur ComfyUI `:8188`.

**Cible des §4.2.1 à §4.2.3** : le gestionnaire de processus et l'adaptateur/compilateur ComfyUI direct restent à implémenter et à tester.

Sur PC, ComfyUI est utilisé exclusivement comme **moteur d'exécution en arrière-plan** pour sa gestion optimisée de la VRAM, sans jamais afficher de graphe de nœuds à l'utilisateur.

#### 4.2.1. Gestion Hybride du Processus ComfyUI (`ComfyProcessManager`)
1. **Connexion à une instance existante** : le backend vérifie si `http://127.0.0.1:8188/system_stats` répond et s'y rattache immédiatement si ComfyUI tourne déjà.
2. **Lancement / Arrêt en tâche de fond** : si aucune instance n'est active, Jeremie AI Studio peut lancer et arrêter lui-même le processus ComfyUI en arrière-plan à partir du chemin local configuré (`comfyRootPath`) avec l'option `--disable-auto-launch`.
3. **Purge VRAM (`POST /free`)** : permet de décharger les poids de la VRAM locale sur simple appel.

#### 4.2.2. Détection et Enregistrement Hybride des Modèles (`LocalModelRegistry`)
1. **Auto-détection des Modèles Connus** :
   - Jeremie AI Studio détecte dynamiquement les modèles installés localement dans `app/local_worker/catalog.py` (`FLUX.2 [klein 9B]`, `LTX-2.5 22B`, `LatentSync v1.6`, `Wan 2.2 S2V 14B`, `FlashVSR 1.1`, `4x-UltraSharpV2`, `ACE-Step 1.5 Turbo`, `Qwen4 35B-A3B`). Voir [`GUIDE_MODELES.md`](GUIDE_MODELES.md).
   - En interrogeant `GET http://127.0.0.1:8188/object_info` et les dossiers de poids de ComfyUI, dès que les fichiers `.safetensors` requis d'un modèle connu sont présents, **le modèle s'active automatiquement** avec l'ensemble de ses `capabilities` et de ses workflows pré-câblés (`T2V`, `I2V`, `First+Last Frame`, `Reference/Ingredients`).
2. **Modale "Add / Map Model" pour les Modèles et Workflows Custom** :
   - Pour tout nouveau modèle ou workflow personnalisé, l'utilisateur importe un fichier `workflow_api.json` (exporté au format API depuis ComfyUI) dans la modale **Add / Map Model**.
   - Il renseigne le nom, la catégorie (`Image`, `Video`, `Audio`, `Lip sync`, `Upscaling`, `3D Gen`), la famille de base (`baseModel` pour les LoRAs) et associe les entrées du Dock (`prompt`, `negativePrompt`, `seed`, `width`/`height`, `duration`/`frames`, `startFrame`, `endFrame`, `references`, `outputNode`) aux identifiants de nœuds du JSON. La configuration est enregistrée dans `data/models.json`.

#### 4.2.3. Routage des Workflows ComfyUI derrière le JSON Simple de l'UI (`ComfyWorkflowCompiler`)
**Exemple compatible avec `GenerationCreateRequest` actuel** (`type` est le champ reçu ; `mediaType` est le champ persisté) :
```json
{
  "modelId": "wan-2.1",
  "type": "video",
  "prompt": "Un plan cinématique...",
  "negativePrompt": "flou, basse qualité",
  "brandKitId": null,
  "parameters": {
    "seed": 428910,
    "aspectRatio": "16:9",
    "resolution": "720p",
    "duration": "5s"
  },
  "references": {
    "startFrame": "data/assets/start.png",
    "endFrame": null,
    "imageRefs": [],
    "videoRefs": [],
    "audioRefs": []
  }
}
```
`brandKitId` doit être au premier niveau : l'orchestrateur lit `req.brandKitId`. L'API actuelle ne transmet ni `loras` ni `meshRef` ; ces champs ne doivent pas être envoyés comme s'ils étaient pris en charge.

**Extension cible, non prise en charge par l'API actuelle** : ajouter un champ typé `loras: [{id, weight}]` et `references.meshRef`, les persister et les transmettre jusqu'au compilateur et au worker avant d'activer ces contrôles.

Le futur `ComfyWorkflowCompiler` devra exécuter cinq opérations transparentes :
1. **Sélection automatique du gabarit de workflow selon les références** :
   - Aucune référence visuelle $\rightarrow$ gabarit `text_to_video.api.json` (ou `text_to_image` / `text_to_audio` / `text_to_3d`).
   - `startFrame` seul $\rightarrow$ gabarit `first_frame_to_video.api.json`.
   - `endFrame` seul $\rightarrow$ gabarit `last_frame_to_video.api.json`.
   - `startFrame` + `endFrame` $\rightarrow$ gabarit `first_last_frame_to_video.api.json`.
   - `imageRefs` ou `videoRefs` (sans start/end) $\rightarrow$ gabarit `reference_to_video.api.json` (Mode Ingrédients).
   - `startFrame` (+ `endFrame`) + `imageRefs` $\rightarrow$ gabarit `hybrid_reference_flf.api.json`.
   - En 3D Gen : `single_image_to_3d.api.json`, `multiview_to_3d.api.json` (2 à 4 images dans `imageRefs`), ou `rig_animate_3d.api.json` (`meshRef` présent).
2. **Téléversement des médias** : envoi des fichiers de `references` à ComfyUI via `POST /upload/image` (ou dossier `input/`).
3. **Injection des paramètres et des *Trigger Words*** : écriture dans les nœuds cibles du `prompt` (auquel sont automatiquement ajoutés les `triggerWord` des LoRAs actifs), du `seed`, des dimensions `(width, height)` calculées depuis `(aspectRatio, resolution)`, et du nombre de frames calculé depuis `duration`.
4. **Chaînage dynamique des LoRAs** : pour chaque LoRA actif dans `loras[]`, insertion dynamique d'un nœud `LoraLoader` entre le chargeur du modèle et le sampler avec le poids choisi (`0.8` par défaut ou valeur affinée au curseur).
5. **Exécution, suivi WebSocket $\rightarrow$ SSE et rapatriement** : soumission à `POST /prompt`, conversion temps réel des événements WebSocket `/ws` de ComfyUI en flux SSE `/api/tasks/{task_id}/status`, annulation via `POST /interrupt`, et rapatriement du fichier généré (`GET /view`) vers le dossier local résolu via `MediaFileStore`.

### 4.3. Moteur `API` : Exécution Directe par Clés API (Cible future)
**Prévu, indisponible actuellement.** Si une intégration fournisseur externe est activée ultérieurement, `WorkerGateway` pourra appeler directement les endpoints HTTP configurés dans `data/config.json` (sans passer par ComfyUI), suivre la tâche et enregistrer le fichier final sur le disque local.

---

## 5. Architecture de Stockage Local & Base de Données JSON (`data/`)

**Arborescence cible** : les fichiers de catalogue et LoRA et les champs de configuration étendus restent à implémenter. Toutes les écritures JSON passent exclusivement par `JSONDocumentStore` (`asyncio.Lock` par fichier + écriture `.tmp` + `os.replace`) :

```
jeremie-ai-studio/
├── data/
│   ├── generations.json           # Journal actuel ; extension LoRA et 3D/Audio prévue
│   ├── brand_kits.json            # Profils de marque
│   ├── projects.json              # Collections et dossiers physiques isolés (storagePath)
│   ├── config.json                # Mode d'exécution (`local`), URL worker & ComfyUI
│   ├── known_models_catalog.json  # Signatures et bindings des modèles connus pour ComfyUI
│   ├── models.json                # Catalogue éditable unique (tous moteurs, workflows custom inclus)
│   ├── loras.json                 # Registre des LoRAs (nom, aperçu, baseModel, triggerWord, defaultWeight)
│   └── assets/                    # Actifs importés + miniatures de LoRAs
├── workflows/                     # Gabarits ComfyUI (.api.json) des modèles connus
└── outputs/                       # Fichiers générés (.png, .mp4, .wav, .mp3, .flac, .glb, .fbx, .obj)
    ├── YYYY-MM-DD/                # Partitionnement chronologique hors projet
    └── projects/<id>/             # Partitionnement par projet par défaut (si storagePath est null)
```

**Formats de sortie — état actuel** : `TaskOrchestrator` nomme `video` en `.mp4` et tout autre type en `.png`. Ce repli ne garantit pas la prise en charge audio, lip-sync, upscale vidéo ou 3D et peut attribuer une extension/MIME incorrecte. Ne pas les annoncer disponibles avant correction.

**Contrat cible à implémenter avant activation** : le worker doit fournir un format validé, conservé dans la génération ; extension et MIME doivent être dérivés ensemble de ce format. Rejeter tout format absent ou incompatible, sans repli PNG silencieux.

| Média cible | Formats et MIME autorisés |
| :--- | :--- |
| Image / upscale image | `.png` → `image/png`, `.jpg` → `image/jpeg` |
| Vidéo / lip-sync / upscale vidéo | `.mp4` → `video/mp4` |
| Audio | `.wav` → `audio/wav`, `.mp3` → `audio/mpeg`, `.flac` → `audio/flac` |
| 3D | `.glb` → `model/gltf-binary`, `.obj` → `model/obj`, `.fbx` → `application/octet-stream`, `.ply` → `application/octet-stream` |

### 5.1. Schéma d'un LoRA dans `data/loras.json`
```json
[
  {
    "id": "lora_neon_cinema_wan21",
    "name": "Neon Cinema Lighting",
    "fileName": "wan21_neon_cinema_v2.safetensors",
    "baseModel": "wan2.1",
    "triggerWord": "neon_cinema_style",
    "defaultWeight": 0.8,
    "minWeight": 0.1,
    "maxWeight": 1.5,
    "thumbnailPath": "data/assets/loras/neon_cinema.jpg",
    "createdAt": "2026-10-25T04:00:00Z"
  }
]
```

### 5.2. Schéma d'un Modèle / Workflow dans `data/known_models_catalog.json` et `data/models.json`
```json
[
  {
    "id": "wan-2.1-local",
    "name": "Wan 2.1",
    "type": "video",
    "baseModel": "wan2.1",
    "engine": "local",
    "hidden": false,
    "requiredFiles": [
      { "folder": "diffusion_models", "pattern": "*wan2.1*t2v*.safetensors" },
      { "folder": "vae", "pattern": "*wan_2.1_vae*.safetensors" }
    ],
    "capabilities": {
      "acceptedInputTypes": ["image", "video"],
      "aspectRatios": ["16:9", "9:16", "1:1", "4:3", "21:9"],
      "resolutions": ["480p", "720p", "1080p"],
      "duration": { "type": "discrete", "values": ["5s", "10s"] },
      "supportsStartFrame": true,
      "supportsEndFrame": true,
      "supportsImageRefs": true,
      "maxImageRefs": 4,
      "supportsVideoRefs": true,
      "supportsLora": true,
      "supportsNegativePrompt": true,
      "supportsSeed": true
    },
    "topologies": {
      "t2v": {
        "workflowFile": "workflows/video/text_to_video.api.json",
        "bindings": {
          "prompt": "6.inputs.text",
          "negativePrompt": "7.inputs.text",
          "seed": "3.inputs.seed",
          "width": "5.inputs.width",
          "height": "5.inputs.height",
          "frames": "5.inputs.length",
          "modelOut": ["1", 0],
          "clipOut": ["2", 0],
          "samplerModelIn": "3.inputs.model",
          "positiveClipIn": "6.inputs.clip",
          "negativeClipIn": "7.inputs.clip",
          "outputNode": "8"
        }
      },
      "i2v_start": {
        "workflowFile": "workflows/video/first_frame_to_video.api.json",
        "bindings": {
          "prompt": "6.inputs.text",
          "negativePrompt": "7.inputs.text",
          "startFrame": "10.inputs.image",
          "seed": "3.inputs.seed",
          "width": "5.inputs.width",
          "height": "5.inputs.height",
          "frames": "5.inputs.length",
          "outputNode": "8"
        }
      }
    }
  }
]
```

### 5.3. Schéma de `data/config.json`

**Configuration Local actuelle** (gabarit sans secret réel) :
```json
{
  "executionMode": "local",
  "local": {
    "workerUrl": "http://127.0.0.1:8190"
  }
}
```
Fournir le secret d'authentification partagé entre backend et worker via la variable d'environnement `LOCAL_STUDIO_SECRET`. Ne jamais copier une valeur réelle dans les fichiers versionnés.

**Extension cible** (les champs ComfyUI/API ci-dessous restent optionnels et cibles) :
```json
{
  "executionMode": "local",
  "local": {
    "workerUrl": "http://127.0.0.1:8190",
    "comfyUrl": "http://127.0.0.1:8188",
    "comfyRootPath": "/home/instructeur/ComfyUI",
    "autoManageProcess": true
  },
  "api": {
    "providers": {
      "openai": { "apiKeyEnv": "OPENAI_API_KEY", "apiKey": null },
      "gemini": { "apiKeyEnv": "GEMINI_API_KEY", "apiKey": null },
      "fal": { "apiKeyEnv": "FAL_KEY", "apiKey": null }
    }
  },
  "compilerLlm": {
    "provider": "gemini",
    "model": "gemini-1.5-flash",
    "apiKeyEnv": "COMPILER_LLM_API_KEY",
    "apiKey": null
  },
  "defaultStoragePath": "outputs/"
}
```

---

## 6. Endpoints Locaux Principaux (FastAPI)

**État actuel** : `/api/health`, `/api/models` (worker local, 503 si indisponible), `/api/models/switch`, `/api/generate/media`, les flux/annulations de tâches et le CRUD existant sont implémentés. `/api/generate/media` valide le schéma Pydantic mais ne vérifie pas encore `acceptedInputTypes` contre les capacités du modèle.

**Catalogue cible des endpoints** : les ajouts ComfyUI, scan/custom, CRUD du catalogue hors-ligne, LoRA, mode API et validation de références décrits ci-dessous sont prévus.

* `GET /api/health` : État du moteur local (`app/local_worker/`, ComfyUI Headless `:8188`, Bionic `:1235`), latence et VRAM libre.
* `POST /api/local/comfy/start` & `POST /api/local/comfy/stop` : Lancement et arrêt du processus ComfyUI en arrière-plan.
* `GET /api/models` : Liste des modèles disponibles pour le moteur actif avec leurs `capabilities`.
* `POST /api/models/scan` : Scan de ComfyUI (`/object_info` et dossiers de poids) pour activer les modèles connus et détecter les LoRAs.
* `POST /api/models/custom` : Enregistrement d'un nouveau modèle/workflow via la modale *Add / Map Model*.
* `GET /api/loras` : Liste des LoRAs compatibles avec le `baseModel` demandé (`?baseModel=wan2.1`).
* `POST /api/loras` & `PATCH /api/loras/{id}` : Ajout/import ou modification d'un LoRA (nom, miniature, `baseModel`, `triggerWord`, `defaultWeight`).
* `POST /api/generate/media` : Lancement d'une génération (image, vidéo, audio, lip-sync, upscale, 3D) avec validation stricte des types de fichiers de référence et injection des `loras[]`.
* `GET /api/tasks/{task_id}/status` : Flux SSE de progression temps réel.
* `POST /api/tasks/{task_id}/cancel` : Annulation idempotente de la tâche en cours.
* `GET /api/generations`, `PATCH /api/generations/{id}/favorite`, `DELETE /api/generations/{id}`.
* `GET /api/brand-kits`, `POST /api/brand-kits`, `GET /api/projects`, `POST /api/projects`.
