# Spécification Fonctionnelle & Ergonomique de l'Interface (UI/UX) — Jeremie AI Studio (cible « Flow »)

> **Statut documentaire — cible à implémenter.** Ce document décrit l'interface cible de Jeremie AI Studio, inspirée de Google Flow (décision du mainteneur du 2026-11-12, voir `.GCC/main.md`). Il ne prouve pas la disponibilité des fonctions : l'état réel est suivi dans le tableau du §12 et dans `.GCC/branches/plan_refonte_ui_flow.md`. Côté moteurs, le code actuel accepte seulement `colab` et `local` via le contrat worker (`/infer`, `/tasks/{task_id}/status`, `/tasks/{task_id}/cancel`, `/files/{path}`) ; OAuth Colab automatique, TPU/LRU, mode API, catalogue hors-ligne et validation `acceptedInputTypes` restent des objectifs (voir [SPECIFICATION01.md](SPECIFICATION01.md#4-spécifications-des-3-moteurs-dexécution-colab--local--api)).
>
> Les 24 captures de [`ui-specifications/`](./ui-specifications/) ne définissent plus la mise en page. Elles restent la référence pour les icônes, les menus déroulants des pilules (§6.5) et le sélecteur de modèles (§11).

---

## 1. Principes directeurs

1. **Le contenu d'abord.** Les médias générés occupent l'écran. Les outils apparaissent au survol, à la sélection ou à la demande. Aucun bandeau décoratif permanent.
2. **Simplicité par divulgation progressive, sans perte de fonction.** Chaque fonction existante reste accessible, au plus à deux clics. Rien n'est supprimé : les fonctions sont regroupées ou masquées jusqu'à ce qu'on en ait besoin.
3. **Un seul point d'entrée de création.** Toute génération part de la **barre de prompt** en bas de l'espace projet (§6). Les actions sur une carte (Extend, Upscale, Lip sync, Remix…) ne font que pré-remplir cette barre.
4. **Projet obligatoire.** L'accueil est la grille des projets. Toute génération, tout ingrédient de projet et toute scène appartient à un projet.
5. **Assistant intégré, pas de mode séparé.** Le mode `Agents` disparaît en tant qu'écran distinct. L'orchestrateur multi-agents devient un **panneau Assistant** dans l'espace projet (§9), et son canevas / storyboard devient le **Scenebuilder** (§8).
6. **Thème sombre par défaut**, avec bascule vers le clair. Les couleurs passent exclusivement par les jetons de [`DESIGN_SPECIFICATION01.md`](DESIGN_SPECIFICATION01.md).
7. **Zéro emoji Unicode** dans le code React : uniquement des icônes SVG filaires (`lucide-react` ou SVG dédiés). Les symboles des schémas ci-dessous sont purement illustratifs.
8. **Jamais d'écran nu.** Premier lancement sans projet : invitation « Créer votre premier projet » et galerie d'exemples à remixer. Projet vide : invitation centrée et exemples. Jamais une grille vide ni un simple cadre en pointillés.

---

## 2. Architecture des écrans

```mermaid
flowchart LR
  A["Accueil : grille des projets"] -->|ouvrir / créer| B["Espace projet"]
  B --> C["Grille des médias"]
  B --> D["Barre de prompt"]
  B --> E["Panneau latéral : Ingrédients | Assistant"]
  B --> F["Scenebuilder repliable"]
  C -->|clic| G["Visionneuse plein écran"]
  B -->|← fil d'Ariane| A
```

Il n'y a que deux écrans de premier niveau (Accueil, Espace projet). Tout le reste se fait par panneaux, popovers ou la visionneuse.

---

## 3. Barre supérieure

```
Accueil : │ ◆ Jeremie AI Studio                                   [◐] (●)[avatar] │
Projet  : │ ← Pub Nitro ▾                     [Ingrédients] [Assistant] [◐] (●)[avatar] │
```

| Élément | Comportement |
| :--- | :--- |
| Logo / fil d'Ariane | À l'accueil : logo et nom de l'application. Dans un projet : flèche retour vers l'accueil, puis nom du projet avec un menu (renommer, dupliquer, dossier de stockage `storagePath`, supprimer). |
| `Ingrédients`, `Assistant` | Ouvrent le panneau latéral droit sur l'onglet correspondant (§7, §9). Visibles seulement dans un projet. |
| Bascule de thème `[◐]` | Sombre ↔ clair, mémorisée localement. |
| Voyant moteur `(●)` | Pastille intégrée à l'avatar : vert = worker joignable, orange = occupé ou lent, rouge = injoignable. Couleur de l'anneau selon le moteur (`Local`, `Colab`, `API`). |
| Avatar | Menu : moteur et compte (§10), notifications (point bleu s'il y en a), aide `Ask`, préférences. Remplace les anciens boutons `Ask`, Dossiers et Notifications. |

Hauteur `h-14`, fond `surface-base`, séparation par `border-subtle`.

---

## 4. Accueil : grille des projets

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Mes projets                         🔍 Rechercher   [ + Nouveau projet ] │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐                     │
│  │ miniature│ │ miniature│ │ ░░ 42 %  │ │    +     │                     │
│  │ Pub Nitro│ │ Clip Mia │ │ Teaser   │ │ Nouveau  │                     │
│  │ il y a 2h│ │ hier     │ │ en cours │ │ projet   │                     │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘                     │
│  Exemples à remixer  ▾                                                   │
└──────────────────────────────────────────────────────────────────────────┘
```

- **Carte projet** : miniature (dernier média ou couverture choisie), nom, date relative, nombre de médias, indicateur de génération en cours. Menu `⋯` : renommer, dupliquer, supprimer (avec confirmation).
- **Nouveau projet** : popover avec nom (obligatoire), dossier de stockage optionnel, Brand Kit optionnel. Après validation, ouverture directe de l'espace projet.
- **Exemples à remixer** : galerie repliable de créations d'exemple. Un clic ouvre la visionneuse, et `Remix` crée un projet pré-rempli avec ce prompt.
- **Générations orphelines** : les générations existantes sans `projectId` sont regroupées dans un projet système **« Non classé »**, créé automatiquement. Ses médias peuvent être déplacés vers un autre projet. Aucune donnée n'est perdue ni masquée.

---

## 5. Espace projet : grille des médias

```
┌──────────────────────────────────────────────────────────────┬───────────┐
│  [Tout] [Images] [Vidéos] [Audio] [Lip sync] [3D]  [★]  🔍   │ Panneau   │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐                 │ latéral   │
│  │ média  │ │ média  │ │ ░░ 42% │ │ média  │                 │ (§7 / §9) │
│  └────────┘ └────────┘ └────────┘ └────────┘                 │           │
├──────────────────────────────────────────────────────────────┴───────────┤
│  Scenebuilder (§8)                                                       │
├──────────────────────────────────────────────────────────────────────────┤
│  Barre de prompt (§6)                                                    │
└──────────────────────────────────────────────────────────────────────────┘
```

### 5.1 Filtres et recherche
- Rangée de filtres en segments (`Tout`, `Images`, `Vidéos`, `Audio`, `Lip sync`, `3D`), favoris `★`, recherche sur le prompt. Remplace les puces `+ Image…` et la sous-navigation `Explore | History`.

### 5.2 Carte média
- Aperçu plein cadre, sans libellé permanent. Vidéo : lecture muette au survol. Audio : forme d'onde. 3D : rotation au survol.
- **Barre d'actions au survol** (icônes avec infobulle) :
  - Vidéo : `Extend`, `Jump to`, `Ajouter à la scène`, `Upscale`, `Lip sync`, `Remix`, `★`, `⋯`.
  - Image : `Animer` (→ Vidéo, image de départ), `Éditer` (→ Image > Éditer), `Ajouter comme ingrédient`, `Upscale`, `Remix`, `★`, `⋯`.
  - Audio : `Utiliser pour un lip sync`, `Remix`, `★`, `⋯`.
  - Menu `⋯` : télécharger, ouvrir le dossier, déplacer vers un projet, copier le prompt, supprimer.
- **Génération en cours** : la carte affiche sa propre progression (pourcentage, étape, bouton annuler). La grande bannière de progression globale est supprimée. Plusieurs générations peuvent apparaître en même temps.
- **Échec** : la carte affiche la cause et un bouton `Réessayer`.
- **Clic** : ouvre la visionneuse plein écran (prompt, paramètres, modèle, durée de calcul, mêmes actions, navigation ← → entre médias, historique des versions issues d'Extend / Remix).

### 5.3 Projet vide
- Invitation centrée « Décrivez votre premier plan », 3 exemples de prompts cliquables (ils remplissent la barre) et lien vers les exemples à remixer.

---

## 6. Barre de prompt

### 6.1 Disposition (niveau 1 : toujours visible)

```
┌────────────────────────────────────────────────────────────────────────┐
│ [Vidéo ▾]  [+]  Décrivez votre plan, citez @Mia…                       │
│ Wan 2.2 · 16:9 · 5s · 720p · ×1                       ⚙        [↑]    │
└────────────────────────────────────────────────────────────────────────┘
```

- Largeur `max-w-3xl`, centrée, ancrée en bas de l'espace projet, fond `surface-raised` translucide (`backdrop-blur-xl`), coins `rounded-3xl`.
- **Sélecteur de mode** `[Vidéo ▾]` : liste des modes et de leurs sous-modes (§6.2). Remplace le rail de 6 onglets.
- **Bouton `[+]`** : ajouter un ingrédient (§7), une image de départ / de fin, ou importer un fichier (image, vidéo, audio, maillage). Les fichiers peuvent aussi être glissés sur la barre.
- **Zone de texte** : extensible jusqu'à 6 lignes. `@` ouvre l'autocomplétion des ingrédients (puces insérées dans le texte). `Entrée` envoie, `Maj+Entrée` passe à la ligne.
- **Ligne de résumé** : les réglages actifs en texte lisible. Un clic sur le résumé ou sur `⚙` ouvre le panneau de réglages (niveau 2).
- **Bouton d'envoi** `[↑]` : rond, `action-primary`. Désactivé, avec infobulle explicative, si le prompt est vide, si un réglage requis manque ou si le moteur est injoignable.
- **Bandeau Remix** : lorsqu'une action de carte pré-remplit la barre, une puce « Remix de … ✕ » apparaît au-dessus du texte.

### 6.2 Modes et sous-modes

| Mode | Sous-modes | Fentes affichées automatiquement |
| :--- | :--- | :--- |
| Vidéo | `Texte`, `Images de départ / fin`, `Ingrédients`, `Extend`, `Jump to` | Image de départ / fin (sous-mode Images), clip source (Extend / Jump to) |
| Image | `Créer`, `Éditer` | Image source (Éditer) |
| Audio | `Voix`, `Musique`, `Effets sonores` | Échantillon de voix à cloner (optionnel), vidéo à sonoriser (Effets sonores) |
| Lip sync | `Portrait parlant`, `Doublage vidéo` | Visage (image) ou vidéo, puis audio ou texte à dire |
| Upscale | `Image`, `Vidéo` | Média source |
| 3D | `Depuis une image`, `Depuis un texte` | Jusqu'à 4 vues ou un maillage |

Changer de mode conserve le texte du prompt et les ingrédients compatibles.

### 6.3 Fentes de référence (niveau 3 : seulement si utile)
- Elles apparaissent au-dessus du texte sous forme de **vignettes compactes** (`h-14`, coins `rounded-xl`, bouton ✕) quand le sous-mode l'exige, quand un fichier est glissé, ou via `[+]`. Une fente vide requise s'affiche en pointillé avec son libellé (« Image de départ »).
- Validation `acceptedInputTypes` (cible) : refus avec explication si le fichier n'est pas compatible. Le serveur revérifie avant soumission.

### 6.4 Panneau de réglages (niveau 2)
Popover ancré au-dessus de la barre, sections repliables. Seuls les réglages prévus par le modèle choisi (`capabilities`) sont affichés :

| Section | Réglages (composants existants réutilisés) |
| :--- | :--- |
| Modèle | `ModelSelectorPopover` (§11), LoRA si `supportsLora` |
| Cadre | Format (`AspectRatioPill`), Résolution (`ResolutionPill`), Durée (`DurationControlPill`), Caméra (préréglages : fixe, pan gauche / droite, tilt, travelling avant / arrière, orbite, zoom) |
| Son | Audio natif (`NativeAudioPill`), Style d'élocution (`TalkingStylePill`) |
| Upscale | Facteur (`UpscaleScalePill`), Qualité (`UpscaleQualityPill`), Images par seconde (`UpscaleFrameRatePill`) |
| Sortie | Nombre de tirages 1–4 (`BatchCountPill`), Amélioration du prompt (`EnhancePromptPill`), Seed (`SeedControlPill`), réglages fins (`FineSettingsPopover`) |
| Marque | Brand Kit actif (sélecteur, aperçu au survol) |
| Moteur | Moteur ciblé (`EngineSelectorPill`) et capacité restante (VRAM libre ou quota) |

### 6.5 Menus des réglages
Les menus déroulants gardent le gabarit des captures (`ui-spec_image_aspect-ratio.png`, `ui-spec_image_resolution.png`, `ui-spec_upscaling-video_quality.png`) : titre de section, items arrondis, coche à droite sur l'item sélectionné, couleurs issues des jetons du thème actif.

---

## 7. Panneau latéral : Ingrédients

- Panneau droit repliable (`w-80`), onglet **Ingrédients**. Regroupe ce qui était dispersé entre Personnages, Ingrédients et Brand Kit.
- Sections : **Personnages** (ancres de cohérence), **Objets**, **Décors / styles**, **Brand Kit** du projet.
- Chaque ingrédient : vignette, nom `@Nom`, type, menu (renommer, remplacer l'image, supprimer). Glisser un ingrédient sur la barre ou cliquer `Utiliser` l'insère dans le prompt.
- `+ Nouvel ingrédient` : depuis un fichier, depuis un média du projet (« Ajouter comme ingrédient » sur une carte) ou génération dédiée.
- Les ingrédients sont propres au projet, avec une option « Bibliothèque globale » pour les réutiliser ailleurs.
- Le Brand Kit garde ses modales de création et d'inspection existantes (`BrandKitCreateModal`, `BrandKitInspectorModal`).

---

## 8. Scenebuilder

```
│ Scenebuilder ▾   [plan 1 · 5s]─[plan 2 · 5s]─[plan 3 · 8s]─[ + ]   ▶ 0:18   Exporter │
```

- Bande repliable entre la grille et la barre de prompt. Repliée par défaut tant que la scène est vide. Elle s'ouvre automatiquement au premier « Ajouter à la scène ».
- Plans glissables (réordonner), rognage début / fin, suppression, lecture enchaînée, durée totale.
- Sur un plan : `Extend` (prolonger ce plan), `Jump to` (nouveau plan qui démarre sur la dernière image de celui-ci), `Remplacer` (régénérer avec le même prompt).
- `[ + ]` en fin de piste ouvre la barre de prompt en sous-mode `Jump to` à partir du dernier plan.
- `Exporter` : assemblage FFmpeg en un seul fichier dans le dossier du projet.
- Repose sur `StoryboardTimeline` et sur l'enchaînement de segments existant (`sequenceId`, `segment_completed`, ancres de personnage).

---

## 9. Panneau latéral : Assistant (ex-mode Agents)

- Onglet **Assistant** du panneau droit. Il remplace l'écran `Agents` et le sélecteur `[ Studio | Agents ]`.
- Conversation avec le LLM local (Qwen3-30B-A3B via LM Studio, proxy `/v1/chat/completions`) dans le contexte du projet (ingrédients, scène, Brand Kit).
- Capacités reprises de `AgentsWorkspaceView` et du Story Director : découper une idée en plans, proposer les prompts, puis **créer les plans dans le Scenebuilder** et lancer les générations après confirmation. Instructions d'agent (`AgentInstructionsDrawer`) accessibles depuis l'en-tête du panneau.
- Chaque proposition de l'assistant est une carte avec `Appliquer` / `Modifier` / `Ignorer`. Rien n'est généré sans validation explicite.

---

## 10. Moteur et compte (menu de l'avatar)

Popover à trois onglets. Contenu fonctionnel inchangé par rapport à la spécification précédente :

1. **Local (ComfyUI headless `:8188` et worker `:8190`)** : état du worker et de ComfyUI, GPU et VRAM libre réels, `Purger la VRAM`, `Scanner les modèles locaux`.
2. **Colab** : cible connexion par compte Google (OAuth, sans URL ngrok ni secret manuel). Accès conditionnel : projet sur l'allowlist de l'API Colab bêta, service `colaboratory.googleapis.com` activé, consentement `https://www.googleapis.com/auth/colaboratory`, accélérateurs `eligible: true` via `runtimespecs.list`. En cas d'échec, afficher la cause. Ne proposer le Colab manuel que si `colab.tunnelUrl` et le secret effectif sont déjà configurés et le worker joignable, sinon seulement le Local joignable. Sinon « Configuration requise ». Aucun basculement silencieux (détails : [SPECIFICATION01.md §4.1](SPECIFICATION01.md)).
3. **API** : gestion des clés des fournisseurs externes (jamais affichées en clair).

---

## 11. Sélecteur de modèles (`ModelSelectorPopover`)

Inchangé sur le fond (référence visuelle : `ui-spec_image_model-selector.png`, `ui-spec_video_model-selector.png`, `ui-spec_lip-sync_model-selector.png`) :

1. En-tête : recherche `Rechercher un modèle…`. Filtre de catégorie calé sur le mode actif de la barre. Puces de tags (`Réaliste`, `Édition`, `Rapide`, `Local`…).
2. Carte modèle : vignette, nom, badges (`Local`, `Beta`, `New`, `Plus lent que d'habitude`, VRAM requise), description sur une ligne.
3. Liste modifiable par l'utilisateur (cible) : `+ Ajouter un modèle` (Hugging Face / Safetensors pour Colab, workflow `.api.json` mappé pour Local, endpoint pour API), `Masquer` sur chaque modèle, réinitialisation. Catalogue lu depuis `data/models.json` (cible, disponible hors-ligne).

---

## 12. Correspondance avec l'existant et état d'implémentation

| Cible | Point de départ dans le code | État |
| :--- | :--- | :--- |
| Barre supérieure réduite, bascule de thème | `TopNavBar`, `WorkerStatusAvatar`, `NotificationsPopover`, `AskHelpDrawer` | À faire (étape 1) |
| Accueil Projets, projet obligatoire, « Non classé » | `ProjectsDrawer`, `/api/projects` | À faire (étape 1) |
| Barre de prompt sur 3 niveaux, modes et sous-modes | `FloatingPromptDock`, `ParameterRegistry`, `ConditioningTray`, `ReferenceSlot`, pilules `dock/controls/*` | À faire (étape 2) |
| Grille filtrée, actions au survol, progression dans la carte | `MediaGallery`, `MediaCard`, `TaskProgressCard`, `MediaPlayerModal` | À faire (étape 3) |
| Panneau Ingrédients | `IngredientsPopover`, `CharactersModal`, `PromptEditorWithChip`, `brand-kit/*` | À faire (étape 4) |
| Scenebuilder, Extend, Jump to | `StoryboardTimeline`, chaînage `sequenceId` | À faire (étape 5) |
| Panneau Assistant (fin du mode Agents) | `AgentsWorkspaceView`, `LlmChatView`, `AgentInstructionsDrawer`, `routes_story_director` | À faire (étape 6) |
| Préréglages de caméra | Nouveau (paramètre `cameraMotion` vers le prompt) | À faire (étape 2 ou 6) |

Le découpage détaillé, les commandes de validation et les preuves sont tenus dans `.GCC/branches/plan_refonte_ui_flow.md`.
