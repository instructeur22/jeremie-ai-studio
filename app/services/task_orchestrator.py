"""Orchestrateur de tâches asynchrones et flux SSE (app/services/task_orchestrator.py)."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import logging
import re
import shutil
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.config import (
    AGENT_INSTRUCTIONS_FILE,
    BRAND_KITS_FILE,
    CHARACTERS_FILE,
    CONFIG_FILE,
    DATA_DIR,
    GENERATIONS_FILE,
    OUTPUTS_DIR,
    PROJECTS_FILE,
    UPLOADS_DIR,
)
from app.models.domain import (
    BrandKit,
    Generation,
    GenerationParameters,
    GenerationReferences,
    Project,
    StudioConfig,
    TaskStatus,
    _utc_now_iso,
)
from app.services.brand_compiler import BrandContextCompiler
from app.services.media_refs import (
    extract_ingredient_refs,
    is_image_path,
    resolve_media_ref,
)
from app.services.video_frames import extract_video_thumbnail
from app.services.worker_gateway import WorkerGateway
from app.storage.json_store import JSONDocumentStore
from app.storage.media_file_store_64k import MediaFileStore64k
from app.storage.media_store import MediaFileStore

logger = logging.getLogger(__name__)

_ALLOWED_SEGMENT_SUFFIXES = frozenset(
    {".mp4", ".webm", ".mov", ".mkv", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav"}
)


async def _async_iter_file_chunks(
    file_path: Path, chunk_size: int = 64 * 1024
) -> AsyncGenerator[bytes, None]:
    """Lit un fichier local par blocs asynchrones bornés sans saturer la RAM."""
    handle = await asyncio.to_thread(open, file_path, "rb")
    try:
        while True:
            chunk = await asyncio.to_thread(handle.read, chunk_size)
            if not chunk:
                break
            yield chunk
    finally:
        await asyncio.to_thread(handle.close)


class GenerationCreateRequest(BaseModel):
    prompt: str
    negativePrompt: str | None = None
    modelId: str
    modelName: str | None = None
    type: str = "video"
    parameters: GenerationParameters = Field(default_factory=lambda: GenerationParameters(seed=0))
    references: GenerationReferences = Field(default_factory=GenerationReferences)
    brandKitId: str | None = None
    projectId: str | None = None
    tags: list[str] = Field(default_factory=list)
    cameraAngleLabel: str | None = None
    loras: list[dict[str, Any]] = Field(default_factory=list)


def _resolve_ordered_voice_ids(
    prompt_src: str,
    matched_char_ids: list[str],
    char_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    """Associe chaque réplique (>= 2 car.) à la dernière mention @Perso qui la précède."""
    from app.services.audio_weaver import DIALOGUE_RE

    def _mention_positions(cid: str) -> list[int]:
        ch = char_by_id.get(cid)
        if not ch:
            return []
        tokens: list[str] = []
        trig = str(ch.get("triggerToken") or "").strip()
        if trig:
            tokens.append(trig)
        nm = str(ch.get("name") or "").strip()
        if nm:
            tokens.append(f"@{nm}")
        pos_list: list[int] = []
        for t_clean in tokens:
            pat = rf"(?<!\w){re.escape(t_clean)}(?!\w)"
            for m in re.finditer(pat, prompt_src, re.I):
                pos_list.append(m.start())
        return pos_list

    all_mentions: list[tuple[int, str]] = [
        (pos, cid) for cid in matched_char_ids for pos in _mention_positions(cid)
    ]
    ordered: list[str] = []
    for q_match in DIALOGUE_RE.finditer(prompt_src):
        q_text = (q_match.group("quote_en") or q_match.group("quote_fr") or "").strip()
        if len(q_text) < 2:
            continue
        preceding = [m for m in all_mentions if m[0] < q_match.start()]
        ordered.append(max(preceding, key=lambda x: x[0])[1] if preceding else "")
    if any(ordered):
        return ordered
    return sorted(
        matched_char_ids,
        key=lambda cid: min(_mention_positions(cid) or [len(prompt_src)]),
    )


class TaskOrchestrator:
    """Service d'orchestration asynchrone des générations et diffusion SSE."""

    def __init__(
        self,
        json_store: JSONDocumentStore | None = None,
        media_store: MediaFileStore | None = None,
        worker_gateway: WorkerGateway | None = None,
        brand_compiler: BrandContextCompiler | None = None,
        poll_interval: float = 1.0,
        task_timeout: float = 1200.0,
    ) -> None:
        self._json_store = json_store or JSONDocumentStore(DATA_DIR)
        self._media_store = media_store or MediaFileStore(OUTPUTS_DIR)
        self._gateway = worker_gateway or WorkerGateway(self._json_store)
        self._compiler = brand_compiler or BrandContextCompiler()
        self._poll_interval = poll_interval
        self._task_timeout = task_timeout
        self.coordination_lock: asyncio.Lock = asyncio.Lock()

        self._active_tasks: dict[str, asyncio.Task[None]] = {}
        self._listeners: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._task_directives: dict[str, str] = {}

    async def _ensure_video_thumbnail(
        self,
        media_path: Path | str,
        media_type: str,
        existing_thumb: Path | str | None = None,
    ) -> str | None:
        """Extrait et retourne la miniature JPEG d'une vidéo/lip-sync terminée."""
        path_obj = Path(media_path)
        existing_obj = Path(existing_thumb) if existing_thumb else None
        if existing_obj and await asyncio.to_thread(existing_obj.is_file):
            return str(existing_obj)
        if media_type not in {"video", "lipsync", "lip_sync"} and path_obj.suffix.lower() not in {
            ".mp4",
            ".webm",
            ".mov",
            ".mkv",
            ".avi",
        }:
            return str(existing_obj) if existing_obj else None
        thumb_path = path_obj.parent / "thumbnails" / f"{path_obj.name}.thumb.jpg"
        ok = await extract_video_thumbnail(path_obj, thumb_path)
        return str(thumb_path) if ok else None

    def _clean_segment_display_prompt(self, gen_id: str, raw_prompt: str) -> str:
        """Retire les directives agent internes du libellé UI d'un plan généré."""
        cleaned = re.sub(r"\[Active Agent Directives:[^\]]*\]\s*", "", raw_prompt).strip()
        directives_suffix = self._task_directives.get(gen_id, "")
        if directives_suffix and cleaned.endswith(directives_suffix):
            head = cleaned[: -len(directives_suffix)].rstrip(" ,.")
            if head:
                return head
        return cleaned

    async def get_task(self, task_id: str) -> Generation | None:
        """Récupère une génération par son identifiant."""
        gens = await self._json_store.read_list(GENERATIONS_FILE.name)
        match = next((g for g in gens if g.get("id") == task_id), None)
        return Generation.model_validate(match) if match else None

    async def submit_generation(self, req: GenerationCreateRequest) -> Generation:
        """Crée une tâche de génération, compile la marque si demandée et lance le worker."""
        async with self.coordination_lock:
            cfg_dict = await self._json_store.read_dict(
                CONFIG_FILE.name, default=StudioConfig().model_dump()
            )
            cfg = StudioConfig.model_validate(cfg_dict)

            worker_url = None
            if hasattr(self._gateway, "get_active_worker_url"):
                try:
                    _, worker_url = await self._gateway.get_active_worker_url()
                except Exception:
                    worker_url = None
            else:
                worker_url = getattr(self._gateway, "base_url", "http://127.0.0.1:8190")

            kit: BrandKit | None = None
            if req.brandKitId:
                kits = await self._json_store.read_list(BRAND_KITS_FILE.name)
                match = next((k for k in kits if k.get("id") == req.brandKitId), None)
                if match:
                    kit = BrandKit.model_validate(match)

            max_image_refs = 4
            if req.type == "text":
                max_image_refs = 0
            else:
                found_in_catalog = False
                try:
                    models = await self._gateway.list_models()
                    m_info = next((m for m in models if m.get("id") == req.modelId), None)
                    if m_info:
                        found_in_catalog = True
                        if m_info.get("type") == "text":
                            max_image_refs = 0
                        else:
                            caps = m_info.get("capabilities", {})
                            max_image_refs = (
                                caps.get("maxImageRefs", 4)
                                if caps.get("supportsImageRef", True)
                                else 0
                            )
                except Exception as e:
                    logger.debug("Échec détection capacités modèle %s : %s", req.modelId, e)

                if not found_in_catalog and (
                    "text" in req.modelId.lower() or "llm" in req.modelId.lower()
                ):
                    max_image_refs = 0

            # Compilation des Fiches Personnages (@Nom) (Module B) et Ingrédients ([Video:gen_...])
            from app.api.routes_characters import compile_character_mentions

            all_gens_for_ref = await self._json_store.read_list(GENERATIONS_FILE.name)
            cleaned_prompt, ingredient_imgs, ingredient_vids = extract_ingredient_refs(
                req.prompt, all_gens_for_ref
            )
            params = req.parameters.model_copy()

            chars_raw = await self._json_store.read_list(CHARACTERS_FILE.name)
            char_prompt, matched_char_ids, matched_char_imgs, char_seed = (
                compile_character_mentions(cleaned_prompt or req.prompt, chars_raw)
            )
            if char_seed and (params.seed is None or params.seed <= 0):
                params.seed = char_seed
            if matched_char_ids:
                voice_uploads_dir = (
                    self._json_store.data_dir / "uploads"
                    if self._json_store.data_dir != DATA_DIR
                    else UPLOADS_DIR
                )
                prompt_src = cleaned_prompt or req.prompt
                char_by_id = {str(c.get("id")): c for c in chars_raw if c.get("id")}
                ordered_voice_ids = _resolve_ordered_voice_ids(
                    prompt_src, matched_char_ids, char_by_id
                )
                multi_styles: list[str] = []
                multi_samples: list[str] = []
                for cid in ordered_voice_ids[:2]:
                    ch = char_by_id.get(cid) if cid else None
                    if not ch:
                        multi_styles.append("")
                        multi_samples.append("")
                        continue
                    multi_styles.append(str(ch["voiceStyle"]) if ch.get("voiceStyle") else "")
                    resolved_sample = ""
                    if ch.get("voiceSamplePath"):
                        resolved_voice = await asyncio.to_thread(
                            resolve_media_ref,
                            str(ch["voiceSamplePath"]),
                            all_gens_for_ref,
                            voice_uploads_dir,
                        )
                        if resolved_voice:
                            resolved_sample = resolved_voice
                    multi_samples.append(resolved_sample)
                if multi_styles:
                    first_style = next((s for s in multi_styles if s), "")
                    first_sample = next((s for s in multi_samples if s), "")
                    if not params.characterVoiceStyle and first_style:
                        params.characterVoiceStyle = first_style
                    if not params.characterVoiceSamplePath and first_sample:
                        params.characterVoiceSamplePath = first_sample
                    if len(multi_styles) >= 2 and any(multi_styles) and (
                        not params.characterVoiceStyles
                    ):
                        params.characterVoiceStyles = multi_styles
                        if any(multi_samples):
                            params.characterVoiceSamplePaths = multi_samples

            merged_user_img_refs = list(req.references.imageRefs or [])
            for ing_img in ingredient_imgs:
                if ing_img not in merged_user_img_refs:
                    merged_user_img_refs.append(ing_img)

            # Compilation du Brand Kit avec llm_config
            compiled = await self._compiler.compile(
                prompt=char_prompt,
                brand_kit=kit,
                user_refs=merged_user_img_refs,
                max_image_refs=max_image_refs,
                llm_config=cfg.compilerLlm,
            )

            # Injection des Directives Agent actives (placées après le sujet pour éviter
            # tout rendu textuel dans la diffusion et sans polluer gen.prompt)
            directives_suffix = ""
            if getattr(params, "agentEnabled", False):
                inst_raw = await self._json_store.read_list(AGENT_INSTRUCTIONS_FILE.name)
                active_ids = getattr(params, "activeInstructionIds", None)
                active_inst = [
                    i
                    for i in inst_raw
                    if i.get("isActive", True)
                    and (not active_ids or i.get("id") in active_ids)
                ]
                active_inst.sort(key=lambda x: int(x.get("order", 0)))
                if active_inst:
                    directive_parts = [
                        str(i.get("description") or i.get("title") or "").strip()
                        for i in active_inst
                    ]
                    directives_suffix = ", ".join(p for p in directive_parts if p)

            camera_motion = (getattr(params, "cameraMotion", None) or "").strip().lower()
            motion_suffix = ""
            if req.type == "video" and camera_motion and camera_motion != "static":
                camera_motion_hints = {
                    "dolly-in": "smooth dolly-in camera movement",
                    "dolly-out": "smooth dolly-out camera pull-back",
                    "pan-left": "cinematic pan left camera movement",
                    "pan-right": "cinematic pan right camera movement",
                    "tilt-up": "vertical tilt up camera movement",
                    "orbit": "orbital tracking shot around subject",
                    "handheld": "subtle organic handheld 35mm camera motion",
                }
                motion_directive = camera_motion_hints.get(camera_motion, camera_motion)
                motion_suffix = f"[Camera Motion: {motion_directive}]"

            def _apply_prompt_modifiers(base_prompt: str) -> str:
                text = base_prompt.strip()
                if motion_suffix and motion_suffix not in text:
                    text = f"{text} {motion_suffix}".strip()
                if directives_suffix and directives_suffix not in text:
                    if text.endswith((",", ";")):
                        sep = ", "
                    elif text and not text.endswith((".", "!", "?")):
                        sep = ". "
                    else:
                        sep = " "
                    text = f"{text}{sep}{directives_suffix}".strip()
                return text

            compiled = dataclasses.replace(
                compiled, prompt=_apply_prompt_modifiers(compiled.prompt)
            )

            # Routage moteur local GPU (RTX 5000 Ada)
            if getattr(params, "enginePreference", None) == "local":
                worker_url = getattr(self._gateway, "local_url", "http://127.0.0.1:8190")

            from app.services.story_director import StoryDirector, parse_explicit_script_segments

            is_video_gen = req.type == "video" and "noctq" not in req.modelId.lower()
            normalized_duration = (params.duration or "").strip().lower()
            explicit_segs: list[str] = []
            if is_video_gen:
                _, explicit_segs = parse_explicit_script_segments(char_prompt)
            has_explicit_script = len(explicit_segs) >= 2

            is_auto_timeline = is_video_gen and (
                normalized_duration == "auto"
                or has_explicit_script
                or (
                    not normalized_duration
                    and getattr(params, "chaining", False) is True
                )
            )
            if not is_auto_timeline:
                # Une durée fixe sans script multi-plans (ou une requête non vidéo)
                # reste une génération unique, même après Remix.
                params.chaining = False
                params.scriptPlan = None
            script_plan = None
            compiled_initial_prompt: str | None = None
            first_seg_clean_prompt: str | None = None
            if is_auto_timeline:
                director = StoryDirector()
                max_seg_sec = (
                    5.0
                    if ("wan" in req.modelId.lower() or "ltx" in req.modelId.lower())
                    else 10.0
                )
                script_plan = await director.plan_timeline(
                    char_prompt, max_segment_sec=max_seg_sec
                )
                if script_plan.segments:
                    for idx_seg, seg_obj in enumerate(script_plan.segments):
                        base_seg = seg_obj.action_prompt
                        if matched_char_ids:
                            base_seg, _, _, _ = compile_character_mentions(base_seg, chars_raw)
                        if idx_seg == 0:
                            first_seg_clean_prompt = base_seg.strip()
                            seg0_compiled = await self._compiler.compile(
                                prompt=base_seg,
                                brand_kit=kit,
                                user_refs=merged_user_img_refs,
                                max_image_refs=max_image_refs,
                                llm_config=cfg.compilerLlm,
                            )
                            compiled_initial_prompt = _apply_prompt_modifiers(seg0_compiled.prompt)
                        seg_obj.action_prompt = _apply_prompt_modifiers(base_seg)
                params.duration = f"{script_plan.total_duration_sec:.0f}s"
                params.scriptPlan = script_plan.model_dump()
                params.chaining = len(script_plan.segments) > 1

            gen_id = f"gen_{uuid.uuid4().hex[:10]}"
            if directives_suffix:
                self._task_directives[gen_id] = directives_suffix
            refs = req.references.model_copy()
            # Remplacement systématique de refs.imageRefs par le résultat compilé (même vide)
            refs.imageRefs = await asyncio.to_thread(
                lambda: [
                    resolve_media_ref(r, all_gens_for_ref, UPLOADS_DIR)
                    for r in compiled.image_refs
                    if r
                ]
            )
            refs.videoRefs = await asyncio.to_thread(
                lambda: [
                    resolve_media_ref(r, all_gens_for_ref, UPLOADS_DIR)
                    for r in (refs.videoRefs or [])
                    if r
                ]
            )
            for ing_vid in ingredient_vids:
                if ing_vid not in refs.videoRefs:
                    refs.videoRefs.append(ing_vid)
            resolved_audio_slots = await asyncio.to_thread(
                lambda: [
                    resolve_media_ref(r, all_gens_for_ref, UPLOADS_DIR)
                    if (isinstance(r, str) and r.strip())
                    else ""
                    for r in (refs.audioRefs or [])
                ]
            )
            while resolved_audio_slots and not resolved_audio_slots[-1]:
                resolved_audio_slots.pop()
            refs.audioRefs = resolved_audio_slots
            # Chaînage inter-plans : startFrame = id/URL du plan précédent -> chemin disque.
            # Le worker en extrait la dernière image pour conditionner le plan suivant (I2V).
            if refs.startFrame:
                refs.startFrame = await asyncio.to_thread(
                    resolve_media_ref, refs.startFrame, all_gens_for_ref, UPLOADS_DIR
                )

            for c_img in matched_char_imgs:
                if not await asyncio.to_thread(is_image_path, c_img):
                    if c_img:
                        logger.warning(
                            "Référence personnage ignorée (fichier absent ou non-image) : %s",
                            c_img,
                        )
                    continue
                if c_img not in refs.imageRefs and len(refs.imageRefs) < max_image_refs:
                    refs.imageRefs.append(c_img)
                if c_img and not refs.startFrame and req.type == "video":
                    refs.startFrame = c_img

            # Résolution de la source d'upscaling
            if refs.upscaleSource:
                refs.upscaleSource = await asyncio.to_thread(
                    resolve_media_ref, refs.upscaleSource, all_gens_for_ref, UPLOADS_DIR
                )

            seq_total = script_plan.num_segments if script_plan else None
            seq_idx = 1 if (seq_total and seq_total > 1) else None
            seq_id = gen_id if (seq_total and seq_total > 1) else None
            initial_prompt = (
                first_seg_clean_prompt
                if (script_plan and seq_total and seq_total > 1 and first_seg_clean_prompt)
                else req.prompt
            )

            auto_tags = list(req.tags or [])
            if seq_total and seq_total > 1 and "chained-series" not in auto_tags:
                auto_tags.append("chained-series")

            gen = Generation(
                id=gen_id,
                status=TaskStatus.PENDING,
                mediaType=req.type,
                prompt=initial_prompt,
                negativePrompt=req.negativePrompt or compiled.negative_prompt,
                compiledPrompt=(
                    compiled_initial_prompt
                    if (seq_total and seq_total > 1 and compiled_initial_prompt)
                    else compiled.prompt
                ),
                modelId=req.modelId,
                modelName=req.modelName or req.modelId,
                parameters=params,
                references=refs,
                brandKitSnapshot=compiled.snapshot,
                tags=auto_tags,
                characterIds=matched_char_ids,
                cameraAngleLabel=req.cameraAngleLabel,
                projectId=req.projectId,
                progress=0,
                workerUrl=worker_url,
                sequenceId=seq_id,
                sequenceIndex=seq_idx,
                sequenceTotal=seq_total,
            )

            async with self._json_store.lock_for(GENERATIONS_FILE.name):
                gens = await self._json_store.read_list_unlocked(GENERATIONS_FILE.name)
                gens.insert(0, gen.model_dump())
                await self._json_store.write_list_unlocked(GENERATIONS_FILE.name, gens)

            self._cancel_events[gen_id] = asyncio.Event()
            bg_task = asyncio.create_task(self._run_task(gen_id, req, gen))
            self._active_tasks[gen_id] = bg_task

            return gen

    async def wait_task(self, task_id: str, timeout: float = 10.0) -> None:
        """Attente de fin d'une tâche de fond (utilitaire de synchronisation)."""
        task = self._active_tasks.get(task_id)
        if task:
            with contextlib.suppress(asyncio.TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout=timeout)

    async def _emit_event(self, task_id: str, event: dict[str, Any]) -> None:
        """Diffuse un événement à tous les clients abonnés au flux SSE de cette tâche."""
        for queue in list(self._listeners.get(task_id, [])):
            await queue.put(event)

    async def _update_generation(
        self, gen_id: str, allow_from_terminal: bool = False, **kwargs: Any
    ) -> Generation | None:
        """Met à jour atomiquement une génération en sanctuarisant les états terminaux."""
        async with self._json_store.lock_for(GENERATIONS_FILE.name):
            gens = await self._json_store.read_list_unlocked(GENERATIONS_FILE.name)
            for idx, g in enumerate(gens):
                if g.get("id") == gen_id:
                    old_status = g.get("status")
                    terminal_statuses = {
                        TaskStatus.COMPLETED.value,
                        TaskStatus.CANCELLED.value,
                        TaskStatus.FAILED.value,
                    }
                    if not allow_from_terminal and old_status in terminal_statuses:
                        logger.warning(
                            "Tâche %s déjà dans l'état terminal '%s'. Rejet écrasement vers '%s'.",
                            gen_id,
                            old_status,
                            kwargs.get("status"),
                        )
                        return Generation.model_validate(g)

                    clean_kwargs: dict[str, Any] = {}
                    for k, v in kwargs.items():
                        if hasattr(v, "model_dump"):
                            clean_kwargs[k] = v.model_dump()
                        else:
                            clean_kwargs[k] = v
                    g.update(clean_kwargs)
                    gens[idx] = g
                    await self._json_store.write_list_unlocked(GENERATIONS_FILE.name, gens)
                    return Generation.model_validate(g)
        return None

    async def _link_character_sheet(self, gen: Generation, dest_file: Path) -> None:
        """Associe la planche générée au personnage et l'expose via /api/uploads."""
        char_tag = next((t for t in (gen.tags or []) if t.startswith("char_")), None)
        if not char_tag or not await asyncio.to_thread(is_image_path, str(dest_file)):
            return

        def _mirror_to_uploads() -> Path:
            uploads_dir = (
                self._json_store.data_dir / "uploads"
                if self._json_store.data_dir != DATA_DIR
                else UPLOADS_DIR
            )
            uploads_dir.mkdir(parents=True, exist_ok=True)
            target = uploads_dir / dest_file.name
            if dest_file.resolve() != target.resolve():
                shutil.copy2(dest_file, target)
            return target if target.is_file() else dest_file

        try:
            linked_path = await asyncio.to_thread(_mirror_to_uploads)
            async with self._json_store.lock_for(CHARACTERS_FILE.name):
                chars = await self._json_store.read_list_unlocked(CHARACTERS_FILE.name)
                for c in chars:
                    if c.get("id") != char_tag:
                        continue
                    c["referenceImagePath"] = str(linked_path)
                    if getattr(gen.parameters, "seed", None):
                        c["defaultSeed"] = gen.parameters.seed
                    c["updatedAt"] = _utc_now_iso()
                    await self._json_store.write_list_unlocked(CHARACTERS_FILE.name, chars)
                    logger.info("Planche liée au personnage %s: %s", char_tag, linked_path)
                    break
        except Exception as exc:
            logger.warning("Liaison planche personnage %s échouée: %s", char_tag, exc)

    async def _persist_segment_media(
        self,
        *,
        gen_id: str,
        project_id: str | None,
        idx: int,
        save_name: str,
        seg_file_path: str | None,
        part_filename: str,
        target_worker_url: str | None,
        project: Project | None,
    ) -> tuple[Path, str | None, Path | None]:
        """Résout, confine et publie un segment média via MediaFileStore/64k."""
        local_src: Path | None = None
        already_in_dest = False
        local_url = getattr(self._gateway, "local_url", "http://127.0.0.1:8190")
        is_local_worker = target_worker_url is None or target_worker_url == local_url

        if seg_file_path and is_local_worker:

            def _validate_local() -> tuple[Path | None, bool]:
                dest_dir = self._media_store.resolve_destination_dir(project).resolve()
                p_obj = Path(seg_file_path).resolve()
                if p_obj.suffix.lower() not in _ALLOWED_SEGMENT_SUFFIXES:
                    logger.warning("Extension segment locale rejetée : %s", seg_file_path)
                    return None, False
                allowed_roots = (
                    (self._json_store.data_dir / "worker_staging").resolve(),
                    (DATA_DIR / "worker_staging").resolve(),
                    self._media_store.outputs_dir.resolve(),
                    OUTPUTS_DIR.resolve(),
                    dest_dir,
                )
                if not any(p_obj.is_relative_to(root) for root in allowed_roots):
                    logger.warning(
                        "Chemin segment hors répertoires autorisés rejeté : %s",
                        seg_file_path,
                    )
                    return None, False
                if not p_obj.is_file() or p_obj.stat().st_size <= 0:
                    logger.warning("Fichier segment local absent ou vide : %s", seg_file_path)
                    return None, False
                return p_obj, p_obj.is_relative_to(dest_dir)

            try:
                local_src, already_in_dest = await asyncio.to_thread(_validate_local)
            except OSError as exc:
                logger.warning(
                    "Validation fichier segment local échouée (%s) : %s", seg_file_path, exc
                )
        elif seg_file_path and not is_local_worker:
            logger.warning(
                "Chemin local ignoré pour worker distant (%s) : %s",
                target_worker_url,
                seg_file_path,
            )

        if local_src is not None and already_in_dest:
            return local_src, None, None

        part_bytes: bytes | None = None
        staging_cleanup = local_src
        if local_src is None:
            try:
                part_bytes = await self._gateway.download_file(
                    part_filename, base_url=target_worker_url
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Échec téléchargement segment {idx} ({part_filename}) : {exc}"
                ) from exc
            if not part_bytes:
                raise RuntimeError(f"Segment {idx} téléchargé vide ({part_filename})")

        if isinstance(self._media_store, MediaFileStore64k):
            op_id = f"op_{gen_id}_p{idx:02d}"
            chunks = (
                _async_iter_file_chunks(local_src)
                if local_src is not None
                else [part_bytes or b""]
            )
            temp_path, digest, size = await self._media_store.stream_write_temp(
                save_name, chunks, project=project
            )
            if size <= 0:
                await asyncio.to_thread(Path(temp_path).unlink, missing_ok=True)
                raise RuntimeError(f"Segment {idx} vide après streaming ({save_name})")
            resource_key = f"{project_id or 'default'}::{gen_id}::seg_{idx:02d}"
            await self._media_store.stage_operation(
                operation_id=op_id,
                resource_key=resource_key,
                temp_path=temp_path,
                final_filename=save_name,
                sha256_digest=digest,
                byte_size=size,
                project=project,
            )
            published_str = await self._media_store.publish_no_replace(op_id)
            return Path(published_str), op_id, staging_cleanup

        raw_bytes = (
            await asyncio.to_thread(local_src.read_bytes)
            if local_src is not None
            else (part_bytes or b"")
        )
        saved_path, _ = await self._media_store.save_media(
            filename=save_name,
            content=raw_bytes,
            project=project,
        )
        return Path(saved_path), None, staging_cleanup

    async def _run_task(self, gen_id: str, req: GenerationCreateRequest, gen: Generation) -> None:
        """Cycle de vie asynchrone d'exécution de la tâche."""
        cancel_evt = self._cancel_events.get(gen_id) or asyncio.Event()
        start_time = time.monotonic()
        target_worker_url = gen.workerUrl

        try:
            # 1. Passage à RUNNING
            await self._update_generation(gen_id, status=TaskStatus.RUNNING.value, progress=5)
            await self._emit_event(gen_id, {"type": "running", "status": "running", "progress": 5})

            # 2. Soumission au worker
            task_spec = {
                "taskId": gen_id,
                "prompt": gen.compiledPrompt or gen.prompt,
                "negativePrompt": gen.negativePrompt,
                "modelId": gen.modelId,
                "type": gen.mediaType,
                "parameters": gen.parameters.model_dump(),
                "references": gen.references.model_dump(),
                "loras": req.loras,
            }
            await self._gateway.infer(task_spec, base_url=target_worker_url)

            # Résolution préalable du projet
            project: Project | None = None
            if gen.projectId:
                projects = await self._json_store.read_list(PROJECTS_FILE.name)
                p_dict = next((p for p in projects if p.get("id") == gen.projectId), None)
                if p_dict:
                    project = Project.model_validate(p_dict)

            # 3. Boucle de suivi d'avancement
            synced_segments: set[int] = set()
            expected_total = 1
            primary_file_path: str | None = None
            primary_thumb_path: str | None = None
            last_progress_time = time.monotonic()
            last_seen_progress = 0
            total_segs_planned = 1
            consecutive_status_errors = 0
            if gen.parameters and gen.parameters.scriptPlan:
                total_segs_planned = int(gen.parameters.scriptPlan.get("num_segments", 1))

            # Timeout dynamique par segment (1200s par défaut sur GPU local)
            segment_timeout = self._task_timeout
            overall_timeout = segment_timeout * max(1, total_segs_planned)
            if gen.mediaType == "upscale" and segment_timeout >= 30.0:
                overall_timeout = max(overall_timeout, 5400.0)
            elif "longcat" in (gen.modelId or "").lower() and segment_timeout >= 30.0:
                overall_timeout = max(overall_timeout, 2500.0)

            while True:
                if cancel_evt.is_set():
                    logger.info("Tâche %s interrompue par annulation utilisateur", gen_id)
                    break

                now = time.monotonic()
                if (now - last_progress_time) > segment_timeout or (
                    now - start_time
                ) > overall_timeout:
                    with contextlib.suppress(Exception):
                        await self._gateway.cancel_task(gen_id, base_url=target_worker_url)
                    raise TimeoutError(
                        f"Timeout d'exécution dépassé (inactivité="
                        f"{now - last_progress_time:.0f}s, total={now - start_time:.0f}s)"
                    )

                try:
                    status_resp = await self._gateway.get_task_status(
                        gen_id, base_url=target_worker_url
                    )
                    consecutive_status_errors = 0
                except Exception as we:
                    consecutive_status_errors += 1
                    logger.warning(
                        "Glitch temporaire get_task_status pour %s (%d/5) : %s",
                        gen_id,
                        consecutive_status_errors,
                        we,
                    )
                    if consecutive_status_errors >= 5:
                        raise
                    await asyncio.sleep(self._poll_interval)
                    continue
                remote_status = status_resp.get("status")
                progress_pct = status_resp.get("progress", 0)
                if progress_pct != last_seen_progress:
                    last_seen_progress = progress_pct
                    last_progress_time = now

                # Traitement incrémental des segments complétés (chaînage)
                remote_anchors = status_resp.get("characterAnchors")
                if remote_anchors and not getattr(gen.parameters, "characterAnchors", None):
                    gen.parameters.characterAnchors = remote_anchors
                    await self._update_generation(
                        gen_id,
                        allow_from_terminal=True,
                        parameters=gen.parameters.model_dump(),
                    )

                completed_segs = status_resp.get("completedSegments") or []
                if completed_segs:
                    expected_total = max(expected_total, len(completed_segs))
                for seg in completed_segs:
                    idx = seg.get("index")
                    if idx and idx not in synced_segments:
                        last_progress_time = (
                            time.monotonic()
                        )  # Réinitialise le watchdog pour le plan suivant
                        total_segs = int(seg.get("total", 1) or 1)
                        expected_total = max(expected_total, total_segs)
                        seg_dur = seg.get("duration", "10s")
                        seg_prompt = seg.get("prompt", gen.prompt)
                        seg_file_path = seg.get("filePath")
                        part_filename = seg.get("filename") or f"{gen_id}_p{idx:02d}.mp4"
                        save_name = part_filename or (
                            Path(seg_file_path).name
                            if seg_file_path
                            else f"{gen_id}_p{idx:02d}.mp4"
                        )

                        dest_path, seg_op_id, staging_cleanup = await self._persist_segment_media(
                            gen_id=gen_id,
                            project_id=gen.projectId,
                            idx=idx,
                            save_name=save_name,
                            seg_file_path=seg_file_path,
                            part_filename=part_filename,
                            target_worker_url=target_worker_url,
                            project=project,
                        )
                        dest_file_path = str(dest_path)
                        seg_thumb_path = await self._ensure_video_thumbnail(
                            dest_path, gen.mediaType
                        )

                        try:
                            if idx == 1 and total_segs > 1:
                                primary_file_path = dest_file_path
                                primary_thumb_path = seg_thumb_path
                                if seg_dur:
                                    gen.parameters.duration = seg_dur
                                up_seg = await self._update_generation(
                                    gen_id,
                                    status=TaskStatus.RUNNING.value,
                                    progress=int(round(idx / total_segs * 100)),
                                    filePath=dest_file_path,
                                    thumbnailPath=seg_thumb_path,
                                    parameters=gen.parameters.model_copy(),
                                )
                                if up_seg and up_seg.status == TaskStatus.CANCELLED:
                                    cancel_evt.set()
                                    if seg_thumb_path:
                                        with contextlib.suppress(OSError):
                                            await asyncio.to_thread(
                                                Path(seg_thumb_path).unlink,
                                                missing_ok=True,
                                            )
                                    if seg_op_id and isinstance(
                                        self._media_store, MediaFileStore64k
                                    ):
                                        await self._media_store.abort_and_compensate(seg_op_id)
                                    break
                            elif idx > 1:
                                sub_gen_id = f"{gen_id}_p{idx:02d}"
                                sub_params = gen.parameters.model_copy()
                                sub_params.duration = seg_dur
                                seg_display_prompt = self._clean_segment_display_prompt(
                                    gen_id, seg_prompt
                                )
                                sub_gen = Generation(
                                    id=sub_gen_id,
                                    status=TaskStatus.COMPLETED,
                                    mediaType=gen.mediaType,
                                    prompt=seg_display_prompt,
                                    compiledPrompt=seg_prompt,
                                    modelId=gen.modelId,
                                    modelName=gen.modelName,
                                    parameters=sub_params,
                                    references=gen.references,
                                    brandKitSnapshot=gen.brandKitSnapshot,
                                    tags=list(gen.tags or []),
                                    characterIds=list(gen.characterIds or []),
                                    projectId=gen.projectId,
                                    progress=100,
                                    filePath=dest_file_path,
                                    thumbnailPath=seg_thumb_path,
                                    workerUrl=gen.workerUrl,
                                    sequenceId=gen_id,
                                    sequenceIndex=idx,
                                    sequenceTotal=total_segs,
                                )
                                async with self._json_store.lock_for(GENERATIONS_FILE.name):
                                    cur_gens = await self._json_store.read_list_unlocked(
                                        GENERATIONS_FILE.name
                                    )
                                    if not any(g.get("id") == sub_gen_id for g in cur_gens):
                                        cur_gens.insert(0, sub_gen.model_dump())
                                        await self._json_store.write_list_unlocked(
                                            GENERATIONS_FILE.name, cur_gens
                                        )
                        except Exception:
                            if seg_thumb_path:
                                with contextlib.suppress(OSError):
                                    await asyncio.to_thread(
                                        Path(seg_thumb_path).unlink, missing_ok=True
                                    )
                            if seg_op_id and isinstance(self._media_store, MediaFileStore64k):
                                with contextlib.suppress(Exception):
                                    await self._media_store.abort_and_compensate(seg_op_id)
                            raise

                        if seg_op_id and isinstance(self._media_store, MediaFileStore64k):
                            await self._media_store.commit_operation(seg_op_id)
                        if staging_cleanup is not None:
                            with contextlib.suppress(OSError):
                                await asyncio.to_thread(staging_cleanup.unlink, missing_ok=True)
                        synced_segments.add(idx)

                        step_msg = f"Plan {idx}/{total_segs} généré avec succès"
                        await self._emit_event(
                            gen_id,
                            {
                                "type": "segment_completed",
                                "status": "running" if idx < total_segs else "completed",
                                "progress": progress_pct,
                                "step": step_msg,
                                "segment": {**seg, "filePath": dest_file_path},
                                "taskId": gen_id,
                            },
                        )

                if remote_status == "running":
                    await self._update_generation(
                        gen_id,
                        allow_from_terminal=True,
                        status=TaskStatus.RUNNING.value,
                        progress=progress_pct,
                    )
                    await self._emit_event(
                        gen_id,
                        {
                            "type": "running",
                            "status": "running",
                            "progress": progress_pct,
                            "step": status_resp.get("step"),
                        },
                    )
                elif remote_status == "cancelled":
                    up = await self._update_generation(
                        gen_id,
                        status=TaskStatus.CANCELLED.value,
                        errorMessage="Annulée sur le worker distant",
                    )
                    if up and up.status == TaskStatus.CANCELLED:
                        await self._emit_event(
                            gen_id, {"type": "cancelled", "status": "cancelled", "taskId": gen_id}
                        )
                    break
                elif remote_status == "completed":
                    if cancel_evt.is_set():
                        up = await self._update_generation(
                            gen_id,
                            status=TaskStatus.CANCELLED.value,
                            errorMessage="Annulée par l'utilisateur",
                        )
                        if up and up.status == TaskStatus.CANCELLED:
                            await self._emit_event(
                                gen_id,
                                {"type": "cancelled", "status": "cancelled", "taskId": gen_id},
                            )
                        break

                    # En mode chaînage multi-plans, vérifier l'intégralité de la séquence
                    if expected_total > 1 or len(synced_segments) > 1 or len(completed_segs) > 1:
                        if len(synced_segments) != expected_total or not primary_file_path:
                            raise RuntimeError(
                                "Séquence multi-plans incomplète "
                                f"({len(synced_segments)}/{expected_total} plans matérialisés)"
                            )
                        final_anchors = status_resp.get("characterAnchors") or getattr(
                            gen.parameters, "characterAnchors", None
                        )
                        if final_anchors:
                            gen.parameters.characterAnchors = final_anchors
                        saved_gen = await self._update_generation(
                            gen_id,
                            allow_from_terminal=True,
                            status=TaskStatus.COMPLETED.value,
                            progress=100,
                            filePath=primary_file_path,
                            thumbnailPath=primary_thumb_path,
                            parameters=gen.parameters.model_dump(),
                        )
                        await self._emit_event(
                            gen_id,
                            {
                                "type": "completed",
                                "status": "completed",
                                "progress": 100,
                                "taskId": gen_id,
                                "filePath": primary_file_path,
                                "generation": (saved_gen.model_dump() if saved_gen else None),
                            },
                        )
                        break

                    # Rapatriement du binaire standard (mode simple)
                    artifact_uri = status_resp.get("artifactUri")
                    if not artifact_uri:
                        output_url = status_resp.get("outputUrl", "")
                        if output_url.startswith("/files/"):
                            artifact_uri = output_url[len("/files/") :]
                        else:
                            if gen.mediaType == "image":
                                ext = "png"
                            elif gen.mediaType == "audio":
                                ext = "mp3"
                            else:
                                ext = "mp4"
                            artifact_uri = f"{gen_id}.{ext}"
                    media_bytes = await self._gateway.download_file(
                        artifact_uri, base_url=target_worker_url
                    )

                    if cancel_evt.is_set():
                        await self._update_generation(
                            gen_id,
                            status=TaskStatus.CANCELLED.value,
                            errorMessage="Annulée par l'utilisateur",
                        )
                        await self._emit_event(
                            gen_id,
                            {"type": "cancelled", "status": "cancelled", "taskId": gen_id},
                        )
                        break

                    # Résolution du projet et sauvegarde
                    project: Project | None = None
                    if gen.projectId:
                        projects = await self._json_store.read_list(PROJECTS_FILE.name)
                        p_dict = next((p for p in projects if p.get("id") == gen.projectId), None)
                        if p_dict:
                            project = Project.model_validate(p_dict)

                    if artifact_uri and "." in artifact_uri:
                        ext = artifact_uri.split(".")[-1].lower()
                    elif gen.mediaType == "audio":
                        ext = "mp3"
                    else:
                        is_v = (
                            (gen.mediaType or "").strip().lower()
                            in {"video", "lipsync", "lip_sync"}
                            or gen.references.upscaleSourceType == "video"
                        )
                        ext = "mp4" if is_v else "png"
                    filename = f"{gen_id}.{ext}"
                    op_id = f"op_{gen_id}"
                    if isinstance(self._media_store, MediaFileStore64k):
                        temp_path, digest, size = await self._media_store.stream_write_temp(
                            filename, [media_bytes], project=project
                        )
                        resource_key = f"{gen.projectId or 'default'}::{gen_id}::primary"
                        await self._media_store.stage_operation(
                            operation_id=op_id,
                            resource_key=resource_key,
                            temp_path=temp_path,
                            final_filename=filename,
                            sha256_digest=digest,
                            byte_size=size,
                            project=project,
                        )
                        published_str = await self._media_store.publish_no_replace(op_id)
                        dest_file = Path(published_str)
                        thumb_file = None
                    else:
                        saved_file, saved_thumb = await self._media_store.save_media(
                            filename, media_bytes, project=project
                        )
                        dest_file = Path(saved_file)
                        thumb_file = Path(saved_thumb) if saved_thumb else None

                    if cancel_evt.is_set():
                        if isinstance(self._media_store, MediaFileStore64k):
                            await self._media_store.abort_and_compensate(op_id)
                        else:
                            dest_file.unlink(missing_ok=True)
                            if thumb_file:
                                thumb_file.unlink(missing_ok=True)
                        await self._update_generation(
                            gen_id,
                            status=TaskStatus.CANCELLED.value,
                            errorMessage="Annulée par l'utilisateur",
                        )
                        await self._emit_event(
                            gen_id,
                            {"type": "cancelled", "status": "cancelled", "taskId": gen_id},
                        )
                        break

                    thumb_str = await self._ensure_video_thumbnail(
                        dest_file, gen.mediaType, existing_thumb=thumb_file
                    )
                    if thumb_str:
                        thumb_file = Path(thumb_str)

                    try:
                        saved_gen = await self._update_generation(
                            gen_id,
                            status=TaskStatus.COMPLETED.value,
                            filePath=str(dest_file),
                            thumbnailPath=thumb_str,
                            progress=100,
                        )
                    except Exception:
                        if thumb_file:
                            with contextlib.suppress(OSError):
                                await asyncio.to_thread(thumb_file.unlink, missing_ok=True)
                        if isinstance(self._media_store, MediaFileStore64k):
                            with contextlib.suppress(Exception):
                                await self._media_store.abort_and_compensate(op_id)
                        raise

                    # Si l'annulation a gagné entre-temps sous le verrou
                    if saved_gen and saved_gen.status == TaskStatus.CANCELLED:
                        if thumb_file:
                            with contextlib.suppress(OSError):
                                await asyncio.to_thread(thumb_file.unlink, missing_ok=True)
                        if isinstance(self._media_store, MediaFileStore64k):
                            await self._media_store.abort_and_compensate(op_id)
                        else:
                            dest_file.unlink(missing_ok=True)
                        break

                    if isinstance(self._media_store, MediaFileStore64k):
                        await self._media_store.commit_operation(op_id)

                    # Liaison automatique de la planche de référence au personnage
                    await self._link_character_sheet(gen, dest_file)

                    await self._emit_event(
                        gen_id,
                        {
                            "type": "completed",
                            "status": "completed",
                            "progress": 100,
                            "filePath": str(dest_file),
                            "generation": (saved_gen.model_dump() if saved_gen else None),
                        },
                    )
                    break
                elif remote_status == "failed":
                    err_msg = (
                        status_resp.get("error")
                        or status_resp.get("errorMessage")
                        or "Erreur distante inconnue"
                    )
                    with contextlib.suppress(Exception):
                        await self._gateway.cancel_task(gen_id, base_url=target_worker_url)
                    up = await self._update_generation(
                        gen_id, status=TaskStatus.FAILED.value, errorMessage=err_msg
                    )
                    if up and up.status == TaskStatus.FAILED:
                        await self._emit_event(
                            gen_id, {"type": "failed", "status": "failed", "error": err_msg}
                        )
                    break

                await asyncio.sleep(self._poll_interval)

        except Exception as e:
            if not cancel_evt.is_set():
                logger.exception("Échec exécution tâche %s : %s", gen_id, e)
                with contextlib.suppress(Exception):
                    await self._gateway.cancel_task(gen_id, base_url=target_worker_url)
                if len(synced_segments) > 0:
                    logger.info(
                        "Tâche %s interrompue mais %d segments ont été sauvés.",
                        gen_id,
                        len(synced_segments),
                    )
                    up_partial = await self._update_generation(
                        gen_id,
                        allow_from_terminal=True,
                        status=TaskStatus.COMPLETED.value,
                        progress=100,
                        errorMessage=(
                            f"Terminée partiellement "
                            f"({len(synced_segments)} segment(s) sauvegardé(s)) : {e}"
                        ),
                    )
                    if up_partial and up_partial.status == TaskStatus.COMPLETED:
                        await self._emit_event(
                            gen_id,
                            {
                                "type": "completed",
                                "status": "completed",
                                "progress": 100,
                                "taskId": gen_id,
                                "generation": up_partial.model_dump(),
                            },
                        )
                else:
                    up = await self._update_generation(
                        gen_id,
                        allow_from_terminal=True,
                        status=TaskStatus.FAILED.value,
                        errorMessage=str(e),
                    )
                    if up and up.status == TaskStatus.FAILED:
                        await self._emit_event(
                            gen_id, {"type": "failed", "status": "failed", "error": str(e)}
                        )
        finally:
            self._active_tasks.pop(gen_id, None)
            self._task_directives.pop(gen_id, None)
            if not self._listeners.get(gen_id):
                self._cancel_events.pop(gen_id, None)

    async def subscribe_task(
        self, task_id: str, keepalive_timeout: float = 15.0
    ) -> AsyncGenerator[str, None]:
        """Générateur SSE pour streamer les événements d'une tâche avec keep-alive."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._listeners[task_id].append(queue)

        def _sse_event(g: dict[str, Any]) -> str:
            st = g.get("status")
            p = {
                "type": st,
                "status": st,
                "progress": g.get("progress", 0),
                "filePath": g.get("filePath"),
                "error": g.get("errorMessage"),
                "generation": g,
            }
            return f"event: {st}\ndata: {json.dumps(p)}\n\n"

        try:
            gens = await self._json_store.read_list(GENERATIONS_FILE.name)
            current = next((g for g in gens if g.get("id") == task_id), None)
            if current:
                cur_status = current.get("status")
                yield _sse_event(current)
                if cur_status in {
                    TaskStatus.COMPLETED.value,
                    TaskStatus.FAILED.value,
                    TaskStatus.CANCELLED.value,
                }:
                    return

            while True:
                # Dépiler d'abord tous les événements disponibles dans la file
                while not queue.empty():
                    event = queue.get_nowait()
                    ev_type = event.get("type", "message")
                    yield f"event: {ev_type}\ndata: {json.dumps(event)}\n\n"
                    if ev_type in {"completed", "failed", "cancelled"}:
                        return

                # Si la tâche n'est plus active en arrière-plan, vérifier l'état persistant final
                if task_id not in self._active_tasks:
                    gens = await self._json_store.read_list(GENERATIONS_FILE.name)
                    latest = next((g for g in gens if g.get("id") == task_id), None)
                    if latest and latest.get("status") in {
                        TaskStatus.COMPLETED.value,
                        TaskStatus.FAILED.value,
                        TaskStatus.CANCELLED.value,
                    }:
                        yield _sse_event(latest)
                    return

                try:
                    event = await asyncio.wait_for(queue.get(), timeout=keepalive_timeout)
                    ev_type = event.get("type", "message")
                    yield f"event: {ev_type}\ndata: {json.dumps(event)}\n\n"
                    if ev_type in {"completed", "failed", "cancelled"}:
                        break
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            if task_id in self._listeners:
                if queue in self._listeners[task_id]:
                    self._listeners[task_id].remove(queue)
                if not self._listeners[task_id]:
                    self._listeners.pop(task_id, None)
                    if task_id not in self._active_tasks:
                        self._cancel_events.pop(task_id, None)

    async def cancel_task(self, task_id: str) -> dict[str, Any]:
        """Annule une tâche de façon idempotente et atomique."""
        evt = self._cancel_events.get(task_id)
        if evt:
            evt.set()

        worker_url = None
        async with self._json_store.lock_for(GENERATIONS_FILE.name):
            gens = await self._json_store.read_list_unlocked(GENERATIONS_FILE.name)
            target = next((g for g in gens if g.get("id") == task_id), None)
            if not target:
                return {"status": "not_found", "taskId": task_id}

            cur_status = target.get("status")
            if cur_status in {
                TaskStatus.COMPLETED.value,
                TaskStatus.CANCELLED.value,
                TaskStatus.FAILED.value,
            }:
                return {
                    "status": cur_status,
                    "taskId": task_id,
                    "detail": f"Tâche déjà dans l'état terminal '{cur_status}'",
                }

            worker_url = target.get("workerUrl")
            target["status"] = TaskStatus.CANCELLED.value
            target["errorMessage"] = "Annulée par l'utilisateur"
            await self._json_store.write_list_unlocked(GENERATIONS_FILE.name, gens)

        # Notification au worker en dehors du verrou
        if worker_url:
            await self._gateway.cancel_task(task_id, base_url=worker_url)
        else:
            await self._gateway.cancel_task(task_id)

        await self._emit_event(
            task_id,
            {
                "type": "cancelled",
                "status": "cancelled",
                "taskId": task_id,
            },
        )

        return {"status": "cancelled", "taskId": task_id}

    async def aclose(self) -> None:
        """Ferme proprement l'orchestrateur, annule les tâches actives et ferme la passerelle."""
        for _tid, task in list(self._active_tasks.items()):
            task.cancel()
        if self._active_tasks:
            await asyncio.gather(*self._active_tasks.values(), return_exceptions=True)
        self._active_tasks.clear()
        self._listeners.clear()
        self._cancel_events.clear()
        await self._gateway.aclose()
