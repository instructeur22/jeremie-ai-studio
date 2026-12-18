# Architecture & Cartographie du Projet — Jeremie AI Studio

## 1. Vue d'Ensemble du Système

**Jeremie AI Studio** est une plateforme de création multimédia assistée par IA exécutée **100 % en local** sur la station de travail (GPU `NVIDIA RTX 5000 Ada`, `15 352 MiB` VRAM), combinant un backend local FastAPI léger, un worker d'inférence local (`app/local_worker/`), ComfyUI Headless (`:8188`) et Bionic / LM Studio (`:1235`). Aucun déport cloud ni tunnel public externe n'est requis.

```
┌────────────────────────────────────────────────────────────────────────┐
│                 MACHINE LOCALE (STATION 100 % LOCALE)                  │
│                                                                        │
│   ┌──────────────────────────┐          ┌──────────────────────────┐   │
│   │    Frontend SPA React    │          │  Backend Local FastAPI   │   │
│   │    (Vite 5, Tailwind v3, │  HTTP /  │  (Python 3.10+, Uvicorn, │   │
│   │     Radix UI, Lucide)    │◄────────►│   Orchestrateur asynchr.)│   │
│   │                          │   SSE    │                          │   │
│   │  • Floating Prompt Dock  │          │  • Proxy /v1/chat API    │   │
│   │  • Modes de création     │          │  • Persistance JSON data/│   │
│   │  • Interface adaptative  │          │  • Stockage outputs/     │   │
│   └──────────────────────────┘          └─────────────┬────────────┘   │
│                                                       │ HTTP localhost │
│                                                       │ X-Worker-Secret│
│                                                       ▼                │
│   ┌────────────────────────────────────────────────────────────────┐   │
│   │ Worker GPU Local (`app/local_worker/`, port :8190)             │   │
│   │                                                                │   │
│   │ • Dynamic Model Swapper (éviction VRAM gc/cuda cache)          │   │
│   │ • ComfyUI Headless (:8188) : FLUX.2, LTX-2.5, Wan 2.2 S2V,     │   │
│   │   FlashVSR 1.1, 4x-UltraSharpV2, ACE-Step 1.5, RIFE 4.26       │   │
│   │ • LatentSync v1.6 (`~/tools/LatentSync`)                       │   │
│   │ • Bionic / LM Studio (:1235) : Qwen4 35B-A3B, STT, TTS, Embed  │   │
│   └────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Cartographie des Répertoires

```
jeremie-ai-studio/
├── README.md                      # Présentation générale et guide de démarrage
├── GUIDE_MODELES.md               # Répartition des modèles locaux par fonction et budget VRAM
├── SPECIFICATION.md               # Spécifications fonctionnelles et techniques système
├── UI_SPECIFICATION.md            # Spécifications ergonomiques, composants et maquettes UI
├── DESIGN_SPECIFICATION.md        # Charte graphique, tokens de design et palette Tailwind
├── ARCHITECTURE.md                # Cartographie d'architecture et flux du système (ce fichier)
├── AGENTS.md                      # Règles de gouvernance et protocoles d'interaction IA
├── SECURITY.md                    # Procédure de divulgation des vulnérabilités de sécurité
│
├── .GCC/                          # Persistance de session et mémoire d'architecture
│   ├── PROTOCOL.md                # Spécification canonique et gabarits de session
│   ├── main.md                    # Registre global : jalons, backlog, journal de décisions
│   ├── resume.md                  # État de transition factuel et directives de reprise
│   └── branches/                  # Plans d'action tactiques et journaux de test
│       ├── test.md                # Journal d'exécution des tests et anomalies résolues
│       └── test_todo.md           # Scénarios et suites de test en attente
│
├── .gouvernance/                  # Politiques d'exécution et de revue de code
│   ├── accompanied-agent.md       # Matrice de droits allow/ask/deny (mode interactif par défaut)
│   ├── autonomous-agent.md        # Protocole d'exécution en boucle fermée (runners isolés)
│   ├── review-policy.md           # Mode Strict : l'IA n'approuve jamais son propre code
│   └── GOVERNANCE.md              # Cycle de vie GitHub, gestion des PRs et intégration continue
│
├── .githooks/                     # Garde-fous Git locaux (qualité et sécurité)
│   ├── pre-commit                 # Quality Gate ciblé sur le diff indexé + détection de secrets
│   ├── commit-msg                 # Validation Conventional Commits type(scope): description
│   └── pre-push                   # Tests unitaires + Quality Gate global (dépôt entier)
│
├── .github/                       # Workflows d'automatisation GitHub Actions
│   ├── workflows/                 # CI, gouvernance, sécurité, triage, hygiène
│   ├── ISSUE_TEMPLATE/            # Modèles d'anomalies, fonctionnalités et documentation
│   └── PULL_REQUEST_TEMPLATE.md   # Structure obligatoire de soumission de PR
│
├── ui-specifications/             # 17 captures d'écran et maquettes graphiques de référence
│
├── app/                           # Backend local FastAPI & Worker GPU local
│   ├── main.py                    # Point d'entrée de l'API locale et distribution SPA
│   ├── config.py                  # Configuration locale (`LOCAL_STUDIO_*`) et chemins locaux
│   ├── api/                       # Endpoints REST (/api/models, /api/generate, /v1/chat)
│   ├── services/                  # WorkerGateway, TaskOrchestrator & compiler
│   ├── local_worker/              # Serveur d'inférence GPU local (`catalog`, `server`, `comfyui_runner`, `chat_proxy`)
│   └── storage/                   # Gestionnaire documentaire JSON (data/) & SQLite
│
├── frontend/                      # Application React SPA (TypeScript strict)
│   ├── package.json               # Dépendances Vite, React, Radix UI, Lucide, Tailwind
│   ├── tailwind.config.js         # Configuration des tokens selon DESIGN_SPECIFICATION.md
│   └── src/                       # Composants atomiques (Dock, ParameterRegistry, boutons isolés), hooks et types
│
├── data/                          # Données applicatives locales (JSON légers)
│   ├── generations.json           # Journal exhaustif des créations (métadonnées complètes)
│   ├── brand_kits.json            # Profils de marque (logos, couleurs, polices, Do/Don't)
│   ├── projects.json              # Collections et regroupements thématiques
│   └── config.json                # Paramètres de configuration du mode local
│
├── outputs/                       # Sauvegarde locale sécurisée des binaires générés
│   └── YYYY-MM-DD/                # Partitionnement chronologique automatique (.mp4, .png)
│
└── scripts/
    ├── run_local_worker.py        # Lancement du worker GPU local (:8190)
    └── studio_mcp_server.py       # Serveur MCP local (outils `studio_*`)
```

---

## 3. Flux de Données & Responsabilités

### 3.1. Cycle de Génération Multimédia
1. L'utilisateur configure son prompt, sélectionne un modèle et ajoute des références dans le `FloatingPromptDock`.
2. Si un `Brand Kit` est actif, le `BrandContextCompiler` enrichit le brief et alloue les fentes disponibles.
3. La requête est transmise via l'API locale FastAPI (`POST /api/generate/media`).
4. Le backend local relaie la requête au worker GPU local (`http://127.0.0.1:8190`) avec l'en-tête `X-Worker-Secret`.
5. Le worker local exécute l'inférence asynchrone (avec éviction dynamique de VRAM si un autre modèle était chargé) et renvoie un `task_id`.
6. L'interface locale suit l'avancement en direct via Server-Sent Events (SSE).
7. Dès l'achèvement, le backend local enregistre automatiquement le fichier média dans son dossier de destination résolu (le répertoire dédié `storagePath` si le projet en définit un, le sous-dossier standard `outputs/projects/<id>/` par défaut, ou `outputs/YYYY-MM-DD/` hors projet) et persiste ses métadonnées dans `data/generations.json`.

### 3.2. Passerelle LLM Locale (`/v1/chat/completions`)
1. L'endpoint local FastAPI reçoit les requêtes compatibles avec l'API OpenAI standard.
2. La requête est streamée vers le worker local / Bionic (`:1235`).
3. Les tokens sont retransmis en streaming mot à mot vers l'outil client externe (Cursor, Continue, scripts).

### 3.3. Modularité Atomique UI & Registre de Paramètres
1. Zéro page ou écran codé en dur : chaque bouton/contrôle de paramètre est une entité composant isolée (1 fichier = 1 responsabilité).
2. Paramètres universels (tirages `⚏ 1`–`4`, prompt) injectés automatiquement dans tous les groupes.
3. Contrôles spécifiques montés dynamiquement selon les capacités (`capabilities`) du modèle actif : Mode Ingrédients (Dataset Bible, vidéo précédente), Frame Chaining (First/Last Frame avec règle de subsomption), durée (intervalle continu ou paliers discrets), résolutions et audio natif.

### 3.4. Alignement Architectural Google Flow Pro
1. **Fiches Personnages & Acteurs récurrents** :
   - 6 archétypes dramatiques fondamentaux (`The Eccentric`, `The Professional`, `The Wildcard`, `The Familiar`, `The Wicked`, `The Fantastical`).
   - Gestionnaire d'ancres visuelles multi-angles (`visualAnchors`) injectées automatiquement sous balise `[Visual Anchors for @Nom: ...]`.
   - Profil vocal persistant (Audio Weaver) et préférence moteur dédiée par acteur.
2. **Tiroir des Instructions Agentiques (`AgentInstructionsDrawer`)** :
   - Directives empilables réordonnables (priorité ordonnée) avec bascule individuelle ON/OFF sans altérer le prompt utilisateur.
   - Injection ordonnée dans le prompt système du TaskOrchestrator dès que le commutateur `Agent [ON/OFF]` de la barre centrale est activé.
3. **Menu Popover des Ingrédients (`IngredientsPopover`)** :
   - Déclenché instantanément à la saisie de `@` ou au clic sur le bouton `@ Ingrédients`.
   - 5 onglets dédiés : *Personnages*, *Images*, *Vidéos*, *Voix*, *Uploads & Brand Kits*.
   - Recherche en temps réel et injection directe du tag d'actif correspondant dans le prompt.
4. **Exécution 100 % Locale (`local`)** :
   - Tous les traitements d'inférence, de découpage narratif et de rendu haute fidélité s'exécutent localement sur la station (`RTX 5000 Ada`, ComfyUI `:8188`, Bionic `:1235`, `LatentSync v1.6`).

### 3.5. Canevas Multi-Agents & Story Director (Storyboard & Chaînage Visuel)
1. **Endpoint de Découpage Narratif (`POST /api/story-director/breakdown`)** :
   - Analyse et décompose un scénario narratif complet en plans chronologiques successifs (`Plan 1`, `Plan 2`...).
   - Résolution sémantique des personnages récurrents balisés (`@Astrid`, etc.) via `characters.json`.
   - Injection automatique des ancres visuelles de continuité (`platinum braid`, `cyan glowing runes`, `silver winged armor`) et des règles temporelles inter-plans (*Shot 1: establishing shot*, *Shot 2+: camera motion cues & visual continuity*).
2. **Timeline de Storyboard (`StoryboardTimeline.tsx`)** :
   - Bandeau horizontal dynamique sous le canevas de composition `AgentsWorkspaceView`.
   - Cartes de plans consécutifs avec badges de durée (5s), type de prise de vue (`Cinematic`, etc.), indicateurs de statut (`En attente`, `En cours GPU`, `Prêt`, `Échec`).
   - Badges d'ancres visuelles par personnage pour contrôle de cohérence direct.
   - Déclencheurs de rendu individuels par plan ou globaux séquentiels (`Lancer la séquence complète`).
3. **Orchestration Hybride Swarm** :
   - Commande directe via la barre d'outils du canevas ou les slash-commands de discussion (`/story <prompt>`, `/script <prompt>`).
   - Journalisation et retour d'état en direct dans l'essaim multi-agents Hilo (Planner, Leader, Coder).

---

## 4. Contraintes Matérielles & Garde-fous d'Exécution

- **Machine Hôte** : Station de travail locale équipée d'un GPU dédié (`NVIDIA RTX 5000 Ada`, `15 352 MiB` VRAM, `52 Gi` RAM).
- **Budget Mémoire Cible** : Backend FastAPI < 80 Mo RAM, Frontend statique servi par FastAPI < 50 Mo RAM.
- **Sobriété d'Exécution** : Exécution 100 % locale sans déport cloud, avec éviction VRAM séquentielle entre modèles lourds (voir [`GUIDE_MODELES.md`](GUIDE_MODELES.md)).
