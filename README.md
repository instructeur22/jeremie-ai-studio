# 🎬 Jeremie AI Studio

> **Studio de création IA 100 % local (Vidéo, Image, Lip Sync, Upscale, Musique, LLM) combinant une application React moderne, un backend FastAPI léger et un worker GPU local.**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18+-61DAFB.svg?logo=react&logoColor=black)](https://react.dev)
[![Vite](https://img.shields.io/badge/Vite-5+-646CFF.svg?logo=vite&logoColor=white)](https://vitejs.dev)
[![TailwindCSS](https://img.shields.io/badge/TailwindCSS-v3-38B2AC.svg?logo=tailwind-css&logoColor=white)](https://tailwindcss.com)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB.svg?logo=python&logoColor=white)](https://python.org)
[![Local GPU](https://img.shields.io/badge/Execution-100%25_Local-10B981.svg)](GUIDE_MODELES.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## 🌟 Points Forts

* **Application Locale Réactive & Moderne (React + Vite + Tailwind CSS)** :
  * Développée sous forme de SPA ultra-légère avec primitives accessibles sans style (**Radix UI**) et icônes **Lucide React**.
  * Consommation mémoire minimale (< 50 Mo de RAM en production) taillée sur mesure pour rester fluide même sur un processeur double-cœur et 8 Go de RAM.
  * Aucun serveur Node.js requis en production (cible d'architecture des Phases 2 et 3) : le bundle statique optimisé sera directement distribué par le serveur FastAPI local.

* **Interface Pilotée par les Schémas d'API (*Schema-Driven UI*)** :
  * **Aucun modèle n'est codé en dur** : Les modèles présentés dans les captures de spécification sont des illustrations de référence. L'interface interroge dynamiquement l'endpoint `/api/models` et s'adapte en temps réel aux capacités déclarées par le worker local (`app/local_worker/`).
  * **Station de Commande Flottante Adaptative (*Floating Prompt Dock*)** :
    * 🎨 **Mode Image** : Conditionnement par référence visuelle (`Image refs`), ratios personnalisés (8:1 à 2:3), résolutions (1K, 2K, 4K), réglages de qualité et tirages multiples.
    * 🎬 **Mode Vidéo** : Plateau complet de conditionnement temporel (5 fentes : *Start frame*, *End frame*, *Image refs*, *Video refs*, *Audio refs*), durées, cadences d'images (24 à 60 fps) et bascule audio.
    * 🗣️ **Mode Lip Sync** : Synchronisation labiale guidée (visage/vidéo source + piste vocale), **dialogue 1–2 orateurs dans un seul plan** (`LongCat-Avatar 1.5`, double fente audio gauche/droite ou TTS automatique), styles d'élocution (*Stable* vs *Expressive*), ratios dédiés (16:9, 9:16, 1:1).
    * 🔍 **Sous-modes Retouche & Upscaling** : Contraction automatique du dock pour les modèles de super-résolution locaux (`FlashVSR 1.1` vidéo 4K et `4x-UltraSharpV2` image 4K/8K) avec sélection du facteur d'échelle et de la qualité.
    * 💬 **Mode Chat LLM** : Dès la sélection d'un modèle conversationnel, l'interface bascule en messagerie fluide avec streaming Markdown mot à mot.

* **Passerelle d'API Locale pour LLM** :
  * Expose un endpoint local `http://localhost:8000/v1/chat/completions` (100% compatible standard OpenAI) pour brancher vos modèles locaux (via Bionic / LM Studio) dans n'importe quel outil externe (Cursor, Continue, LangChain, scripts Python).

* **Gestionnaire Dynamique de VRAM (*Model Swapper*)** :
  * Permet d'alterner proprement entre de gros modèles vidéo (`LTX-2.5 22B` et `LTX-2.5 22B Heretic`), d'image (`FLUX.2 [klein 9B]`), de lip-sync (`LatentSync v1.6`, `LongCat-Avatar 1.5`, `Wan 2.2 S2V`), d'upscale (`FlashVSR 1.1`), de musique (`ACE-Step 1.5 Turbo`) et de LLM (`Qwen4 35B-A3B`) sur le GPU local (`RTX 5000 Ada`, `15 352 MiB` VRAM) sans dépassement de mémoire (*Out Of Memory*). Voir [`GUIDE_MODELES.md`](GUIDE_MODELES.md).

* **Rapatriement Local Automatique & Organisation par Dossiers Physiques Dédiés** :
  * Toutes les créations (vidéos `.mp4`, images `.png`, pistes audio) sont immédiatement sauvegardées sur votre disque dur local dès la fin du calcul.
  * Le gestionnaire de projets et collections `[📁]` permet de visualiser l'arborescence physique réelle et de définir un dossier de destination sur mesure : l'intégralité des médias associés y est alors stockée exclusivement, sans duplication dans le dossier par défaut.
  * Architecture **100 % locale** : zéro déport cloud, zéro tunnel externe, zéro token tiers requis.

---

## 🏗️ Architecture du Système

```
[ Machine Locale (Station de travail — 100 % Local) ]
┌──────────────────────────────────────────┐       ┌──────────────────────────────────┐
│ • Frontend React + Vite + Tailwind       │       │ • Worker Local (`app/local_worker`)│
│   (Dock adaptatif, Radix UI, SSE)        │       │ • Dynamic Model Swapper (VRAM)   │
│ • Orchestrateur FastAPI local (:8000)    │◄─────►│ • ComfyUI Headless (:8188)       │
│ • Persistance atomique JSON (`data/`)    │ HTTP  │ • Bionic / LM Studio LLM (:1235) │
│ • Proxy API /v1/chat (OpenAI standard)   │ local │ • LatentSync v1.6 & RIFE 4.26    │
│ • Sauvegarde locale (`outputs/`)         │       │ • Exécution asynchrone           │
└──────────────────────────────────────────┘       └──────────────────────────────────┘
```

---

## 📚 Spécifications Détaillées du Projet

Le projet dispose d'une documentation technique et ergonomique complète :

* 🧠 **[GUIDE_MODELES.md](GUIDE_MODELES.md)** : Guide de répartition des modèles locaux installés par fonction du Studio, tailles disque exactes et règles d'orchestration VRAM (`RTX 5000 Ada 15 352 MiB`).
* 📑 **[SPECIFICATION.md](SPECIFICATION.md)** : Spécifications fonctionnelles et techniques générales du système 100 % local (architecture, protocoles internes, gestion VRAM).
* 🎨 **[UI_SPECIFICATION.md](UI_SPECIFICATION.md)** : Spécification ergonomique complète de l'interface utilisateur React (composants, flux de travail, contrat dynamique TypeScript pour `/api/models`, 24 captures existantes dont le Brand Kit).
* 📐 **[DESIGN_SPECIFICATION.md](DESIGN_SPECIFICATION.md)** : Charte graphique et tokens de Design System extraits des captures (palette chromatique, échelle typographique, espacements 4/8px, configuration `tailwind.config.js` et primitives Radix UI).

---

## 🚀 Démarrage Rapide

> [!NOTE]  
> **État du projet** : **Jeremie AI Studio** est opérationnel en exécution **100 % locale** sur la station de travail GPU (`NVIDIA RTX 5000 Ada`, `15 352 MiB` VRAM, `52 Gi` RAM) avec `4` services systemd utilisateur (`comfyui`, `jeremie-worker`, `jeremie-backend`, `jeremie-frontend`).

### 1. Sur la Machine Locale (Station GPU)

#### A. Backend FastAPI (`:8000`)
```bash
# 1. Cloner le dépôt
git clone https://github.com/instructeur22/jeremie-ai-studio.git
cd jeremie-ai-studio

# 2. Créer un environnement virtuel Python
python3 -m venv .venv
source .venv/bin/activate

# 3. Installer les dépendances Python légères
pip install -r requirements.txt
```

#### B. Frontend React (Build de Production)
```bash
# 4. Installer les dépendances et compiler l'interface React
cd frontend
npm install
npm run build
cd ..

# 5. Lancer le studio local
uvicorn app.main:app --reload --port 8000
```
L'interface sera accessible sur `http://localhost:8000`.

*(En développement frontend avec rechargement à chaud HMR, exécutez `npm run dev` dans le dossier `frontend` pour accéder à l'interface sur `http://localhost:5173`).*

---

### 2. Worker GPU Local (`app/local_worker/`)

1. Vérifiez que **ComfyUI** tourne en mode headless sur `http://127.0.0.1:8188` et que **Bionic / LM Studio** expose le LLM local sur le port `:1235`.
2. Lancez le worker local via `python3 scripts/run_local_worker.py` (port `:8190` par défaut, configuré par `LOCAL_STUDIO_SECRET` / `JEREMIE_STUDIO_API_URL`).
3. Vérifiez l'état des moteurs via `GET http://127.0.0.1:8000/api/health` et `GET http://127.0.0.1:8190/health`.
4. Consultez [`GUIDE_MODELES.md`](GUIDE_MODELES.md) pour la répartition des poids installés par fonction du Studio.

---

## 📂 Structure du Projet

```
jeremie-ai-studio/
├── README.md                  # Présentation générale et guide de démarrage
├── GUIDE_MODELES.md           # Répartition des modèles locaux par fonction et budget VRAM
├── SPECIFICATION.md           # Spécifications fonctionnelles globales du système
├── UI_SPECIFICATION.md        # Spécifications détaillées de l'interface React & flux UI/UX
├── DESIGN_SPECIFICATION.md    # Tokens graphiques, typographie, couleurs & configuration Tailwind
├── requirements.txt           # Dépendances Python locales légères (FastAPI, uvicorn, requests)
├── scripts/
│   ├── run_local_worker.py    # Lancement du worker d'inférence GPU local
│   └── studio_mcp_server.py   # Serveur MCP local (outils `studio_*`)
├── ui-specifications/         # Dossier des 24 captures et maquettes de référence
├── data/                      # Base documentaire JSON (generations, brand_kits, projects, config)
├── frontend/                  # Application Monopage (SPA) React + Vite + TypeScript
│   ├── src/
│   │   ├── components/        # Composants (FloatingPromptDock, MediaGrid, Popovers)
│   │   ├── hooks/             # Abonnements SSE (useTaskProgress) et statut worker local
│   │   ├── stores/            # Gestion d'état local réactive (studioStore)
│   │   └── types/api.ts       # Contrat d'interface TypeScript (/api/models, Tasks)
│   ├── package.json           # Dépendances React, Vite, Radix UI, Lucide
│   └── tailwind.config.js     # Thème personnalisé et tokens de design
├── app/                       # Orchestrateur local FastAPI & worker GPU local
│   ├── main.py                # Point d'entrée de l'API locale et distribution statique
│   ├── config.py              # Configuration locale (`LOCAL_STUDIO_*`) et persistance JSON
│   ├── api/                   # Endpoints (/api/models, /api/generate, /v1/chat)
│   ├── services/              # WorkerGateway, TaskOrchestrator & compilateur Brand Kit
│   └── local_worker/          # Worker d'inférence local (catalogue, ComfyUI, chat proxy, swapper)
└── outputs/                   # Dossier de sauvegarde locale sécurisée des médias générés
```

---

## 📄 Licence

Ce projet est distribué sous licence [MIT](LICENSE).
