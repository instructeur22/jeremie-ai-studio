# Execution Plan: Production Pack Episode 01 — « Le Sang de la Salade (Le Test ADN) » *(ARCHIVÉ — 2026-12-21)*

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: chaque plan suit strictement la chaîne du pack : `[1. Image]` (FLUX.2 [klein 9B] Q8, 9:16, 1024x1536) → `[2. Video muette]` (LTX-2.5 22B Distilled, bouche fermée, zéro voix) → `[3. Lip sync]` (LatentSync 1.6 ou Wan 2.2 S2V sur gros plans face caméra) ; aucun guillemet ni mot parlé dans l'onglet Video ; assemblage final 9:16 dans l'ordre `01 → 17A → 17B → 18`.
- **Pre-requisites**: Studio vidé (fait 2026-12-19), projet `premiere série`, 5 fiches personnages (`Marcus`, `Stella`, `DrBroccoli`, `Rodrigo`, `GoldenCorn`) avec planches de référence, services `jeremie-backend` / `jeremie-worker` actifs, modèles live `flux-2-klein-9b`, `ltx-2.5`, `latentsync`, `wan2.2-s2v`, `flashvsr-upscale`.
- **Source**: `Production Pack Episode 01.pdf` fourni par le mainteneur (Antigravity) le 2026-12-19.

## 🛠️ Step-by-Step Sequence

### Step 1: Projet + fiches personnages + planches de référence
- [x] **Action**: projet `premiere série` (`proj_d149a07e`) et 5 fiches créées : `@Marcus` `char_56f382a3`, `@Stella` `char_99bd9217`, `@DrBroccoli` `char_f8e73994`, `@Rodrigo` `char_4a7a4622`, `@GoldenCorn` `char_0acb7e03`.
- [x] **Action**: 5 planches générées via FLUX.2 [klein 9B] (9:16, 1024x1536) et attachées (`referenceImagePath`).
- [x] **Verify**: `GET /api/characters` (5 fiches avec `referenceImagePath`), `GET /api/generations` (5 planches `completed`).
- **Verification Proof**:
```text
PROJECT proj_d149a07e premiere série
CHAR Marcus char_56f382a3 @Marcus        SHEET -> outputs/2026-12-19/gen_e605f3c5f1.png
CHAR Stella char_99bd9217 @Stella        SHEET -> outputs/2026-12-19/gen_e793d8b723.png
CHAR DrBroccoli char_f8e73994 @DrBroccoli SHEET -> outputs/2026-12-19/gen_5cc36db408.png
CHAR Rodrigo char_4a7a4622 @Rodrigo      SHEET -> outputs/2026-12-19/gen_0250f66be8.png
CHAR GoldenCorn char_0acb7e03 @GoldenCorn SHEET -> outputs/2026-12-19/gen_9ad459a8aa.png
```

### Step 2: Boucle de production des 19 plans (image → vidéo → lip sync → upscale)
- [x] **Pilot Plan 01** : image `gen_bfbe96a89e` (21 s) → vidéo `gen_3cdf4d05f3` (157 s) → lip-sync `gen_4df5e5dabf` (298 s, `completed`) : chaîne validée de bout en bout dans l'application (le cap vocal LatentSync fonctionne).
- [x] **Batch Plans 03 → 18** : produits de nuit (23:08 → 01:14), tous `OK` (03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17A, 17B, 18). État persisté : `episode01_state.json`.
- [x] **Correction borne vocale** (suite retour mainteneur + revue) : cap = 1,5× durée vidéo (PR [#64](https://github.com/instructeur22/jeremie-ai-studio/pull/64), `b9fa21d`), lip-syncs refaits à partir du Plan 03.
- [x] **Rattrapage** : lip-sync du Plan 01 refait (`gen_50a2c7181c`, 353 s) + Plan 02 complet (`gen_0b3329699a` image, `gen_621c2bbb9b` vidéo, `gen_43683e9c4d` lip 386 s) → 19/19 plans produits.
- [ ] **Action restante**: upscale FlashVSR 1080p des 19 clips validés (optionnel dans le pack).
- **Verification Proof**:
```text
IMAGE gen_bfbe96a89e -> completed in 21s
VIDEO gen_3cdf4d05f3 -> completed in 157s
LIPSYNC gen_4df5e5dabf -> completed in 298s (filePath outputs/2026-12-19/gen_4df5e5dabf.mp4)
Batch 03->18 : LIP 03 311s, LIP 04 398s, LIP 05 350s, LIP 06 301s, LIP 07 (S2V) 120s, LIP 08 389s, LIP 09 398s,
VIDEO/LIP 10 170s/250s, 11 134s/380s, 12 154s/314s, 13 (S2V) 163s, 14 216s/368s, 15 160s/359s,
16 136s/404s, 17A (S2V) 132s, 17B (video only) 190s, 18 142s/269s -> BATCH DONE
```
- **Index des plans** (routing du pack) :

| Plan | Personnage(s) | Suite | Lip sync | Réplique |
|---|---|---|---|---|
| 01 | Marcus | Image → Video | LatentSync · Expressive | Stella... dis-moi que les résultats de ce laboratoire sont faux. Dis-le-moi droit dans les yeux ! |
| 02 | Stella | Image → Video | LatentSync · Expressive | Marcus... range cette enveloppe tout de suite. Tu vas encore faire un scandale devant tout le quartier ! |
| 03 | DrBroccoli | Image → Video | LatentSync · Stable | Les analyses chromatographiques ne mentent jamais, Madame. La génétique est formelle. |
| 04 | Marcus | Image → Video | LatentSync · Expressive | Zéro pour cent ! Zéro pour cent de compatibilité avec le petit ! À qui tu as osé me comparer ?! |
| 05 | Stella | Image → Video | LatentSync · Expressive | Tu étais toujours en déplacement d'affaires dans le bac du haut ! Tu ne m'as jamais regardée comme une femme ! |
| 06 | Marcus + Stella | Image → Video | LatentSync · Expressive | Alors donne-moi son nom ! Dis-moi quel légume a osé entrer dans ma maison ! |
| 07 | Stella | Image → S2V (ou Video) | Wan 2.2 S2V · Stable | C'était une erreur d'un soir... C'était le concombre du club de gym, lors du gala de mardi... |
| 08 | DrBroccoli | Image → Video | LatentSync · Stable | Impossible, Madame. Le sang du bébé présente un taux de capsaïcine pure de niveau huit sur l'échelle de Scoville. |
| 09 | Marcus | Image → Video | LatentSync · Expressive | De la capsaïcine...? Non... Ne me dis pas que c'est lui... Pas sous mon propre toit ! |
| 10 | Stella + Rodrigo | Image → Video | LatentSync · Stable | Il avait cette chaleur que tu as perdue depuis des années, Marcus... |
| 11 | Marcus | Image → Video | LatentSync · Expressive | Rodrigo le Habanero ! Le soi-disant baron de la sauce piquante que j'avais invité à notre mariage ! |
| 12 | Rodrigo | Image → Video | LatentSync · Stable | On m'a dit qu'on parlait de moi dans ce salon... Quelqu'un a besoin qu'on relève un peu la température ? |
| 13 | Rodrigo | Image → S2V (ou Video) | Wan 2.2 S2V · Stable | Regarde-toi, Marcus. Tu es mou, tu es fade. Elle méritait un homme avec du piquant. |
| 14 | Marcus | Image → Video | LatentSync · Expressive | Tu es entré chez moi, tu as brisé ma famille... Ce soir, je te réduis en purée de piment ! |
| 15 | Stella + Marcus + Rodrigo | Image → Video | LatentSync · Expressive | Arrêtez tous les deux ! Si vous vous battez maintenant, la presse people va nous dévorer tout crus ! |
| 16 | DrBroccoli | Image → Video | LatentSync · Expressive | Stop ! Silence immédiat ! Je viens de recevoir la deuxième page du rapport du laboratoire ! |
| 17A | DrBroccoli | Image → S2V direct | Wan 2.2 S2V · Expressive | Rodrigo n'est pas le père non plus ! L'ADN correspond à quatre-vingt-dix-neuf pour cent... à un Maïs Doux du domaine privé ! |
| 17B | Marcus + Stella + Rodrigo | Image → Video | AUCUN (réaction muette) | — |
| 18 | GoldenCorn | Image → Video | LatentSync · Stable | Abonnez-vous pour l'épisode deux... La récolte ne fait que commencer. |

### Step 3: Assemblage final et export
- [x] **Action**: concat des 19 clips dans l'ordre via `POST /api/generate/concat` (9:16) → `gen_8f319de4c8.mp4`.
- [x] **Verify**: `ffprobe` du fichier final : 9:16, audio stéréo, durée cohérente avec la somme des plans.
- **Verification Proof**:
```text
gen_8f319de4c8.mp4 42 535 542 octets
video: h264 704x1280 (9:16) 48 fps | audio: aac 48000 Hz stéréo | duration: 119.15 s
```

## 🔎 Vérifications & constats (2026-12-20, retour mainteneur)

- Épisode assemblé vérifié : dialogue globalement propre, mais défauts constatés (liste non exhaustive selon le mainteneur) :
  1. **Voix partagée** : au Plan 12 (71,46–77,80 s) l'entrée de Rodrigo sonne comme Marcus. Cause : tous les masculins ont `voiceStyle: masculine_deep` → même voix edge-tts (`fr-FR-HenriNeural`, `app/services/audio_weaver.py:229-240`).
  2. **Plan 08** (44,35–52,22 s) : DrBroccoli boit le flacon rouge au lieu de l'examiner en ajustant ses lunettes.
  3. **Plan 14** (82,86–89,65 s) : Marcus marche à l'extérieur du manoir au lieu du salon.
  4. **Dérive d'identité** entre plans (tête « poire » vs planche avocat, visages différents).
- Timeline des 19 clips (durées réelles) disponible via `episode01_state.json` + ffprobe ; total `118,86 s` (épisode `119,15 s` après normalisation concat).

## ✅ Actions requises maintenant

- [x] **Voix** : PR [#67](https://github.com/instructeur22/jeremie-ai-studio/pull/67) (`5a58ea9`) fusionnée ; `EDGE_VOICE_MAP` + `resolve_edge_voice()` synchronisés avec `/home/instructeur/ComfyUI/_setup/tts_infer.py` et `characterArchetypes.ts` ; voix uniques assignées via `PUT /api/characters/{id}` (`Marcus`: `masculine_deep`/`fr-FR-HenriNeural`, `DrBroccoli`: `masculine_scholar`/`fr-FR-YvesNeural`, `Rodrigo`: `masculine_charismatic`/`fr-FR-RemyMultilingualNeural`, `GoldenCorn`: `masculine_aristocrat`/`fr-BE-GerardNeural`, `Stella`: `feminine_soft`/`fr-FR-DeniseNeural`).
- [x] **Visibilité UI Lip Sync** : PR [#68](https://github.com/instructeur22/jeremie-ai-studio/pull/68) (`4ca8237`) fusionnée + `frontend/dist` reconstruit (`✓ built in 26.01s`) ; les 28+ clips `mediaType: "lipsync"` sont visibles sous **Vidéos**, **+ Lip sync**, **Tous les éléments**, **FlowAddMenu** et **IngredientsPopover**.
- [x] **Audit des 19 plans & fiches** : `task_orchestrator.py:406` injecte déjà les fiches dans `imageRefs` ; la tête « en poire » de Marcus vient de sa fiche `gen_e605f3c5f1.png` (cohérente sur ses 8 plans). Défauts réels identifiés : `08` (fiole collée aux lunettes), `14` (extérieur manoir), `10`/`12`/`13` (double paire de lunettes sur Rodrigo ; 3ᵉ main sur premier essai `10 v2` corrigée en `10 v3`).
- [x] **Option B régénération (9/9 OK, 56 min 05 s)** :
  - `08` : img `gen_20b96e1252.png`, vid `gen_d7368efa0c.mp4` (`250s`), lip `gen_5f35eb3307.mp4` (`403s`, `Yves`, `7.968s`) — note mineure : la fiole rouge disparaît dans LTX-2.5 entre `t=1s` et `t=4s` avant l'ajustement des lunettes à `t=6.5s` (il ne boit plus la fiole).
  - `14` : img `gen_aa0988a695.png`, vid `gen_d4a587dad7.mp4` (`136s`), lip `gen_9d43fd8baf.mp4` (`363s`, `Henri`, `6.792s`) — Marcus bien à l'intérieur du salon.
  - `12` : img `gen_2010f0cc77.png`, vid `gen_25ac5d81e5.mp4` (`161s`), lip `gen_a2b3b8575f.mp4` (`309s`, `Remy`, `6.048s`) — 1 paire de lunettes.
  - `10` : img `gen_7d3c5f2954.png` (v3, 2 mains propres), vid `gen_212bb4be87.mp4` (`197s`), lip `gen_3cd347eef1.mp4` (`245s`, `Denise`, `4.752s`) — 1 paire de lunettes.
  - `13` : img `gen_bda360419b.png`, S2V `gen_1c135dc001.mp4` (`132s`, `Remy`, `5.0625s`) — 1 paire de lunettes.
  - `03` : lip `gen_44241c22b8.mp4` (`329s`, `Yves`, `6.384s`).
  - `16` : lip `gen_3f674cf916.mp4` (`402s`, `Yves`, `7.531s`).
  - `17A` : S2V `gen_dee4732988.mp4` (`128s`, `Yves`, `5.0625s`).
  - `18` : lip `gen_4d3c652afc.mp4` (`301s`, `Gerard`, `5.472s`).
- [x] **Réassemblage v2** : `POST /api/generate/concat` (9:16, ordre `01 → 17A → 17B → 18`) → `gen_b53efddcf8.mp4` (`43 327 549` octets, `119.325 s`, `704×1280`, `h264 48 fps`, `AAC 48000 Hz stéréo`, `bit_rate=2904843`).
- [x] **Audit forensique v2 (19 plans) & PR #69 (`0d3e637`)** : 8 anomalies critiques (`06, 07, 08, 10, 13, 15, 17A, 17B`) + 6 moyennes (`02, 03, 04, 09, 11, 16`) documentées ; `WAN22_S2V_MAX_FRAMES=161` + `compute_s2v_frame_count()` (`lipsync_dubber.py`) et `loudnorm` 2 passes EBU R128 (`video_postprocess.py`) fusionnés (`345` pytest, `21/21` Vitest / `163` tests, `code-reviewer` `PASS`, CI 11/11 verte).
- [x] **Régénération chirurgicale v3 (14 plans réparés, 5 conservés : `01, 05, 12, 14, 18`)** :
  - **6 keyframes `flux-2-klein-9b` validées visuellement** : `06` (`gen_b49e5a67ac.png`), `07` (`gen_43f84dde37.png`), `08` (`gen_c7d59b3c6b.png`, zéro fiole en main, fiole scellée sur rack à gauche), `09` (`gen_03f80d7c3d.png`), `10` (`gen_b07f6cbbef.png`, retouche front nu Rodrigo), `11` (`gen_fb803206f7.png`, retouche verre de jus centré loin des mains).
  - **14 vidéos `ltx-2.5` prompts 100 % affirmatifs (`video_cfg=1.0`, `autoVoiceOver=false`)** + montage FFmpeg propre sur débuts avant dérive sourire/morph (`10`: `v3_clean_plan10.mp4` `4.92s`, `15`: `v3_clean_plan15.mp4` `6.38s`, `17B`: `v3_clean_plan17B.mp4` `4.00s` `48 fps` stéréo muet).
  - **13 passes `latentsync` (`704×1280 @ 25 fps`, stéréo `48 kHz`) validées visuellement** (`02`: `gen_0b39db679c.mp4`, `03`: `gen_5f61f199f1.mp4`, `04`: `gen_c42d0f7b44.mp4`, `06`: `gen_2834e3fccd.mp4`, `07`: `gen_eb6d4da788.mp4`, `08`: `gen_d46d0f1e71.mp4`, `09`: `gen_3ec6344f7d.mp4`, `10`: `gen_be3d128a1e.mp4`, `11`: `gen_4148fc8a84.mp4`, `13`: `gen_ae30f51be2.mp4`, `15`: `gen_e6ba3ac5f6.mp4`, `16`: `gen_cc2db46e13.mp4`, `17A`: `gen_8d3706638a.mp4`).
- [x] **Assemblage & ré-audit forensique v3** : `outputs/projects/proj_d149a07e/episode01_v3_master.mp4` (`49 842 305 B`, `127.000 s`, `704×1280 @ 48 fps`, `aac 48000 Hz 2ch`, `mean=-20.3 dB`, `max=-1.5 dB`, `blacks=0`, `freezes=[]`). Écart audio des 18 plans parlés : `min=-21.2 dB`, `max=-18.8 dB`, **`spread=2.4 dB`** ; `trail_sil=0.89s–1.05s` (`tail_ratio=0.00`) ; `17B` : `-91.0 dB` (silence préservé).
- [x] **Bascule v4 `Wan 2.2 S2V 14B` (18/18 plans parlés) + durcissement `run_lipsync.py`** :
  - **Cause racine v3** (8 captures mainteneur) : `LatentSync 1.6` collait des bouches humaines beiges sur Marcus (`09`, `11`), une barbe masculine sur Stella + sauts (`15`) et une bouche dans le lustre (`01` via `det_thresh=0.18` / `max_area`).
  - **Durcissement hors-dépôt `/home/instructeur/tools/LatentSync/run_lipsync.py`** : `--det-thresh=0.50`, `max(threshold, self.det_thresh)`, filtres taille/aspect (`0.45..1.50`), verrouillage temporel anti-saut (`--lock-track`, IoU/distance, interpolation occlusion, réacquisition sur cut franc), 6/6 tests CPU passés (`CUDA_VISIBLE_DEVICES=""`).
  - **Pilote `01, 11, 15` (`8m25s`) + batch 15 plans (`39m12s`)** : `18/18` plans générés nativement en `Wan 2.2 S2V 14B` (post-PR #69), zéro patch humain, zéro barbe sur Stella, zéro lustre parlant, fiole `08` intacte, Rodrigo `10` silencieux ; **tous vérifiés sur zooms visage à `2 fps`**.
  - **Assemblage & audit v4** : `frames 0–2` remplacées par `frame 3` (0 ms drift audio) + `lanczos 704×1280 @ 48 fps` + `17B` muet + `loudnorm` 2 passes → `outputs/projects/proj_d149a07e/episode01_v4_s2v_master.mp4` (`27 704 793 B`, `127.128 s`, `704×1280 @ 48 fps`, `aac 48000 Hz 2ch`, `mean=-20.3 dB`, `max=-1.3 dB`, `spread=2.4 dB`, `blacks=0`, `trail_sil=0.89–1.05s`, `17B=-91.0 dB`). Planche de preuve directe : `scratch/audit_v4/master_v4_proof.jpg`.
- [x] **Passe v5 anti-rémanence mains (`01, 05, 12, 14, 15, 16`)** : A/B test sur `15` prouvant l'origine brute `16 fps` dans `Wan22_S2V_api.json` (`LoRA T2V high_noise=1.0`, `steps=4`, `shift=8.0`, `uni_pc`) ; `B_12s_noL` rejeté (tasse hallucinée, profil) ; **`A_8s_l075` (`LoRA=0.75`, `steps=8`, `cfg=1.0`, `shift=4.0`, `euler`)** gagnant net. 6/6 plans régénérés en `29m10s` en conservant les pistes TTS exactes v4 + prompts de mains calmes ; `outputs/projects/proj_d149a07e/episode01_v5_master.mp4` (`27 984 357 B`, `127.128 s`, `704×1280 @ 48 fps`, `aac 48000 Hz 2ch`, `mean=-20.3 dB`, `max=-1.3 dB`, `blacks=0`). Preuve directe : `scratch/episode01_v5_hands/master_v5_proof.jpg`.
- [x] **Écoute et visionnage final v5 validés par le mainteneur** (2026-12-21 : « cette fois c'est propre, rien à signaler »).
- [x] **Propagation `Wan22_S2V_api.json` (hors dépôt)** : `/home/instructeur/ComfyUI/_setup/Wan22_S2V_api.json` mis à jour (`strength_model: 0.75`, `shift: 4.0`, `steps: 8`, `cfg: 1.0`, `sampler_name: "euler"`, négatif anti-ghosting).
- [x] **Inscription galerie UI** : `gen_4d8a8fd105` ajouté atomiquement via `JSONDocumentStore` (`episode01_v5_master.mp4`, miniature `81 591 B`, HTTP `200`/`206` vérifiés).
- [x] **Purge des vidéos intermédiaires** : `771.2 MiB` (`808 698 691 B`) supprimés (`119` `.mp4` sous `outputs/`, `107` miniatures orphelines, `153` `.mp4` sous `ComfyUI/output/video/`, `27` `.mp4` sous `scratch/`) ; `107` entrées `.mp4` retirées de `data/generations.json` ; seul `projects/proj_d149a07e/episode01_v5_master.mp4` conservé (+ keyframes/planches PNG intactes).
- [x] **Upscale FlashVSR** *(non requis — master v5 validé tel quel par le mainteneur)*.
- [x] **Clôture & archivage** : PR docs-only `.GCC/` ouverte et fusionnée sur autorisation explicite du mainteneur.

## ⚠️ Mitigations & Edge Cases
- **Risk**: LatentSync long par plan (mesuré 254 s pour 5 s d'audio à 20 steps) → 15+ plans parlés = plusieurs heures GPU.
  - **Mitigation**: pilot Plan 01 d'abord ; privilégier Wan 2.2 S2V sur les gros plans face caméra (Plans 07, 13, 17A) comme le préconise le pack.
- **Risk**: multi-personnages (Plans 06, 10, 15, 17B) → dérive d'identité.
  - **Mitigation**: réutiliser les planches de référence via `imageRefs` (max 4).
- **Risk**: VM WSL qui s'arrête en inactivité (constat 2026-12-19).
  - **Mitigation**: session de maintien `wsl -d Ubuntu -e sleep` pendant les batchs longs.
