# Execution Plan: Validation terrain des estimations GPU (PR #59) *(ARCHIVÉ — 2026-12-21)*

## 📋 Target Invariant & Pre-requisites
- **Target Invariant**: `main` reste propre et fusionnable ; aucune modification de code pendant la validation pure — les constantes d'estimation ne sont recalibrées que via une micro-PR distincte, revue par reviewer sub-agent indépendant (Greptile cloud en pause : credits org épuisés, non payés).
- **Pre-requisites**:
  - Stack live : backend `:8000` healthy, worker `:8190` reachable (`curl http://127.0.0.1:8000/api/health`).
  - VRAM libérée : `nvidia-smi` pour identifier l'occupant (~14,6 Go actuellement résidés) ; décharger le LLM LM Studio si nécessaire avant les runs vidéo/lip-sync.
  - Méthode de mesure commune : `POST /api/generate/media` → poll `GET /api/tasks/{task_id}/status` jusqu'à terminal state ; temps mural = delta horodatages tâche ; pic VRAM = sampling `nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits` pendant le run.
  - Tolérance d'acceptation par scénario : temps mesuré dans **[0,5× ; 2×]** de l'estimation (au-delà → recalibration justifiée) ; pic VRAM mesuré cohérent avec `estimatedVramGb` (±3 Go).

## 🛠️ Step-by-Step Sequence

### Phase 0 — Préparer la station
- [x] **Action**: `nvidia-smi` pour lister les processus GPU ; décharger le modèle résidant (LM Studio `/api/models/switch` ou unload) afin d'au moins ~13 Go VRAM libres. → `lms ps` : `qwen4-35b-a3b-uncensored-gsq-rco` IDLE chargé ; `lms unload --all` → `Unloaded 1 model.`
- [x] **Verify**: `curl -s http://127.0.0.1:8190/health` → `vramFreeMb` élevé.
- **Verification Proof**:
```text
$ lms unload --all
Unloading "qwen4-35b-a3b-uncensored-gsq-rco"...
Unloaded 1 model.
$ nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
0 MiB, 15352 MiB
```
Note station avant Phase 0 : `14358 MiB` occupés / `15352` (LLM LM Studio résidant, hors pipeline worker), worker `EnVeilleVRAMLibre` `vramFreeMb: 472`.

### Phase 1 — Images (fail-fast, runs courts)
- [ ] ~~**Task T1** — `z-image-turbo`~~ : **N/A — modèle absent de la machine** (poids purgé le 2026-12-18 ; confirmé via `GET /api/models`, catalogue live = `ltx-2.5, flux-2-klein-9b, qwen4-35b-a3b, flashvsr-upscale, ultrasharp-v2, latentsync, wan2.2-s2v, acestep-1.5`).
- [x] **Task T2** — `flux-2-klein-9b` : mesuré 19 s froid / 2 s chaud (1024x1024) et 3 s / 2 s (1536x1024) ; pic VRAM 11 346–11 378 MiB.
- [x] **Acceptance**: runs terminaux OK ; écart « à chaud » documenté (l'estimation couvre le chargement à froid).

### Phase 2 — Upscale
- [x] **Task T3** — `flashvsr-upscale` 1080p sur clip 5 s : mesuré **373 s** (est. 30 s → 12,4×, hors tolérance) ; pic VRAM 10 202 MiB (≈ 9,96 Go vs 8,5 Go est. → Δ 1,46 Go ✓). Résultat `gen_558156ce0e`.
- [x] **Acceptance**: terminé mais hors tolérance → recalibration candidate. Incident : `gen_61115054d1` / `gen_1cad7b0bc5` orphelines après redémarrages des services WSL, annulées, T3 rejoué.

### Phase 3 — Vidéo (runs longs, après libération VRAM complète)
- [x] **Task T4** — `ltx-2.5`, 5 s : mesuré **124 s** à 720p (est. 180 s → 0,69× ✓) ; pic VRAM 14 636 MiB (≈ 14,29 Go vs 14,2 Go est. ✓). Résultat `gen_1f5b8f041a`. 1080p non mesuré (facultatif).
- [x] ~~**Task T5**~~ N/A (modèle purgé).

### Checkpoint: après Phases 1–3
- [x] Tableau comparatif estimation vs mesure rempli (grille ci-dessous).
- [x] Décision : `flashvsr` à 12,4× → recalibration candidate ; `klein` sur-estimé à chaud ; `ltx-2.5` conforme.

### Phase 4 — Audio & Lip-Sync
- [x] **Task T6** — audio `acestep-1.5` 30 s : mesuré 13 s (est. 10 s → 1,2× ✓) ; pic VRAM 12 392 MiB (≈ 12,1 Go vs 6,2 Go est. → écart VRAM à documenter). Résultat `gen_cc94cd6374`.
- [x] **Task T7** — lip-sync `latentsync` : 1ᵉʳ essai ÉCHEC (`Timeout LatentSync 1.6 après 900s`) sur clip sans visage ; rejoué sur portrait (voir ci-dessous).

### Checkpoint: final
- [x] Tous les scénarios exécutés ou explicitement reportés : T7 en ÉCHEC répété (2 essais, `Timeout LatentSync 1.6 après 900s`), T4 1080p et T3 4K non mesurés (variantes optionnelles).
- [x] Résultats consolidés dans `.GCC/branches/test.md` ; `.GCC/resume.md` mis à jour en teardown.

**Bilan calibration (à livrer en micro-PR distincte, revue indépendante)** : `flashvsr-upscale` 12,4× sous-estimé ; VRAM audio 12,1 Go mesurés vs 6,2 Go estimés ; klein sur-estimé à chaud (2 s réels) ; `ltx-2.5` conforme ; LatentSync non fonctionnel dans la limite de 900 s sur la station.

## ⚠️ Mitigations & Edge Cases
- **Risk**: VRAM résidée par le LLM (14,6 Go occupés) → runs vidéo/OOM lents.
  - **Mitigation**: Phase 0 décharge explicite avant chaque run lourd ; sinon le ModelSwapper gère l'éviction séquentielle — vérifier qu'il purge bien le pipeline actif entre les tâches.
- **Risk**: écart dû au chargement à froid du modèle (poids disque → VRAM) non couvert par les estimations.
  - **Mitigation**: mesurer un second run « à chaud » du même scénario pour distinguer coût fixe de chargement vs coût d'inférence ; la recalibration éventuelle inclut le composant de chargement seulement si l'écart est systématique.
- **Risk**: quota temps GPU (runs longs en série).
  - **Mitigation**: Phases ordonnées du plus rapide au plus lourd ; périmètre décidable par l'utilisateur.
- **Reality check (2026-12-19)** : `z-image-turbo`, `noctq-v4` et `minimax-h3` absents du catalogue live (`GET /api/models`) — leurs lignes de grille passent N/A ; la validation ne porte que sur les 5 scénarios réellement exécutables (klein, flashvsr, ltx-2.5, audio acestep, latentsync/wan2.2-s2v).

## 📊 Grille de résultats à remplir (estimation vs mesure)

| Scénario | Estimation (`/generate/estimate`) | Mesure réelle | Ratio | Verdict |
|---|---|---|---|---|
| ~~z-image-turbo~~ (absent) | 10 s | N/A | — | modèle purgé |
| flux-2-klein-9b standard | 17 s | 19 s (froid) / 2 s (chaud) | 1,12× / 0,12× | froid OK ; chaud trop rapide (chargement non compris dans l'estimation) |
| flux-2-klein-9b hi-res | 25 s | 3 s (froid, 1er run après cargaison) / 2 s (chaud) | 0,12× / 0,08× | sur-estimation (même cause : inférence chaude ~2 s) |
| flashvsr non-4K | 30 s | 373 s | 12,4× | SOUS-estimation majeure → recalibration candidate |
| ltx-2.5 5 s défaut | 180 s | 124 s | 0,69× | ✓ dans la tolérance |
| ~~minimax-h3~~ (absent) | 210 s | N/A | — | modèle purgé |
| audio 30 s | ~11 s | 13 s | 1,2× | ✓ temps ; VRAM 12,1 Go vs 6,2 Go est. → écart VRAM |
| latentsync clip court | 90 s | 902 s (échec) | ≥ 10× (échec) | timeout LatentSync 900 s ×2 (portrait inclus) |

**Notes de mesure (2026-12-19)** :
- VRAM pic observée : klein `11346–11378 MiB` (≈ 11,1 Go, est. 13,2 Go → Δ 2,1 Go ✓) ; flashvsr `10202 MiB` (≈ 9,96 Go, est. 8,5 Go → Δ 1,46 Go ✓).
- Incident d'environnement : 2 tâches flashvsr orphelines (`gen_61115054d1`, `gen_1cad7b0bc5`) après redémarrages des services WSL ; annulées via `POST /api/tasks/{id}/cancel`, puis T3 rejoué avec succès (`gen_558156ce0e`).

## ✅ Correctifs implémentés (2026-12-19, branche locale)

- **`app/api/routes_generation.py`** : `flashvsr-upscale` 30 s → `370 s` (`740 s` en 4K) ; VRAM audio `6.2` → `12.1` Go ; `klein` hi-res `25 s` → `20 s` + commentaire froid/chaud (inférence chaude ~2 s).
- **`app/services/lipsync_dubber.py`** : `_trim_vocal_to_video_duration` borne la piste vocale fournie à la durée de la vidéo avant LatentSync (frames de diffusion indexées sur l'audio). RCA : audio 30 s ≈ 62 fenêtres × 20 steps > 1500 s → timeout 900 s.
- **Preuve comportementale LatentSync** : audio 5 s, 20 steps, guidance 1.6 → `127` frames, `11` fenêtres, **`254 s`**, `EXIT=0`, sortie `out5s_20steps.mp4` (`1 897 341` octets).
- **Tests** : `pytest tests/ -q` → **`305 passed`** ; `ruff check .` → `All checks passed!`.
- **Revue indépendante** : sub-agent `code-reviewer` (Greptile cloud en pause, crédits org épuisés).
- **Livraison** : PR [#62](https://github.com/instructeur22/jeremie-ai-studio/pull/62) fusionnée sur `main` (`bfbd0f8`) le 2026-12-19, 12 checks CI verts, ecc-tools 2 pass / 2 neutral / 0 failed, governance pass (212 LoC).
- **Recalibration complémentaire pré-Épisode 02 (`fix/pre-episode02-cleanup`, 2026-12-21)** :
  - `latentsync` : `90 s` → **`300 s`** (MultiDiffusion mesurée `254–404 s` sur Épisode 01).
  - `wan2.2-s2v` : `180 s` (`120–163 s` pré-v5 `LoRA=1.0, 4 steps`) → **`290 s`** (v5 `LoRA=0.75, 8 steps` : 6 plans en `29m10s` ≈ `292 s/plan`).