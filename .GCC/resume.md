# Session Handoff

## 🎯 Functional Outcome & Task Reality
- **Requested Task**: Supprimer FLUX.3 Klein Heretic et ses composants (station + code), Flux2 faisant mieux y compris côté « heretic ».
- **Functional Status**: SUCCESS — suppression station effectuée ; retrait code livré en PR dédiée ; catalogue revenu à `11` modèles.
- **Behavioral Proof**:
  - Station : `diffusion_models/flux3-image-klein-int8-convrot.safetensors` (5,5 Go), `text_encoders/flux3-klein-te-heretic-bf16.safetensors` (8,3 Go), `vae/flux2-vae.safetensors` (321 Mo) et `_setup/FLUX3Klein_api.json` supprimés (`rm -v` vérifié) ; `GET /api/models` → `flux-3-klein-heretic` absent ; disque `/` : `709G` libres.
  - Conclusion mainteneur consignée : Flux3 peut-être plus net mais plus doux que Flux2 là où il devrait exceller (encodeur 4B ablitéré décalibré vs Qwen3-8B).
  - Références résiduelles `flux3` dans `app/`, `tests/`, `GUIDE_MODELES.md` : `0` (grep vérifié) ; l'historique reste dans `.GCC/` (décisions Phases 1–3 + retrait).

## ⚡ Technical Diffs / Atomic Modifications
- **Station (hors dépôt)** : suppression des 3 poids ci-dessus + `_setup/FLUX3Klein_api.json` ; cache HF résiduel (`.lock`/`.metadata`) sans impact.
- **Code (PR de retrait)** :
  - `app/local_worker/catalog.py` : `_is_flux3_klein_heretic_ready` + entrée `flux-3-klein-heretic` retirés.
  - `app/local_worker/graphs.py` : `configure_flux3_klein_graph` retiré.
  - `app/local_worker/comfyui_media.py` : branche flux3, imports et garde `is_flux3_req` retirés ; log de repli klein restauré à l'original.
  - `app/api/routes_generation.py` : branche d'estimation flux3 retirée.
  - Tests : arbre catalogue, graphe (exports `22`), harnais de routage, estimation — cas flux3 retirés.
  - Docs : `GUIDE_MODELES.md` (matrice + section 3.1), décisions `.GCC/main.md`, addendum plan, ce handoff.

## 🛠️ Static Codebase Health
- **Verification Command Run**: `pytest tests/ -q` + `ruff check .` + pre-push complet de la PR de retrait.
- **Linter/Compiler Status**: suite verte après retrait (voir sortie PR) ; `0` référence flux3 résiduelle dans le code.

## 🚧 Unfinished Work & Technical Failures
- Les générations de test Flux3 déjà produites (`outputs/2026-12-24/gen_2afc80d15e.png`, `gen_7ccd203967.png`, `gen_b380b9e04f.png`, smoke `FLUX3KleinHeretic/`) sont conservées sur disque (pas de suppression demandée).
- ComfyUI peut conserver le modèle en cache VRAM tant qu'il n'est pas redémarré/libéré (`POST /free`) ; sans effet fonctionnel (fichier absent du disque).
- VM WSL instable en inactivité (`vmIdleTimeout=-1` non honoré, WSL 3.0.5) : maintenir une session attachée pendant les runs longs.

## 👉 Handover Directives for the Next Agent
1. **Target File**: `GUIDE_MODELES.md` (moteur image = Flux2 Klein 9B seul)
2. **Immediate Action**: test UI web de `ltx-2.5-heretic` / `longcat-avatar-1.5` ou suite Série 3 (Épisode 02) au choix du mainteneur.
3. **Verification Command**: `curl -s http://127.0.0.1:8000/api/models | jq -r '.[].id'` (attendu : `11` modèles, sans `flux-3-klein-heretic`) et `pytest tests/ -q`.
