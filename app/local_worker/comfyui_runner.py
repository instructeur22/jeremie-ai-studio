"""Orchestrateur d'inférence ComfyUI locale (multi-plans Story, Vidéo, Image et Audio)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import re
import secrets
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app.local_worker import media_io
from app.local_worker.catalog import (
    AVAILABLE_MODELS,
    _current_comfyui_dir,
    _is_ltx25_heretic_ready,
    _is_ltx25_ready,
    _is_wan22_ready,
    _resolve_minimax_h3_weights,
)
from app.local_worker.comfyui_client import (
    extract_last_frame_ffmpeg,
    load_workflow_graph,
    submit_and_wait_comfyui,
)
from app.local_worker.comfyui_media import (
    generate_noctq_start_frame,
    postprocess_video_file,
    prepare_audio_graph,
    prepare_image_graph,
    stage_comfy_start_image,
)
from app.local_worker.graphs import (
    configure_ltx25_graph,
    configure_minimax_h3_graph,
    configure_wan22_graph,
    resolve_effective_steps,
    resolve_minimax_megapixels,
    should_use_silent_lips,
    split_wan_durations,
)
from app.local_worker.media_io import _resolve_allowed_media_path
from app.local_worker.schemas import InferRequest
from app.services.prompt_sanitizer import sanitize_diffusion_prompt

logger = logging.getLogger(__name__)
_COMFY_BASE = "http://127.0.0.1:8188"
_RATIO_MAP: dict[str, str] = {
    "16:9": "16:9 (Widescreen)",
    "9:16": "9:16 (Portrait Widescreen)",
    "1:1": "1:1 (Square)",
    "4:3": "4:3 (Standard)",
    "3:4": "3:4 (Portrait Standard)",
    "21:9": "21:9 (Ultrawide)",
    "2:3": "2:3 (Portrait Photo)",
    "3:2": "3:2 (Photo)",
}
SubmitFn = Callable[[dict[str, Any], str, str, asyncio.Event, str], Awaitable[Path]]
ChunkGraphFn = Callable[[int, float, str | None, str], Awaitable[dict[str, Any]]]


def _mark_cancelled(
    tasks: dict[str, dict[str, Any]],
    task_id: str,
    cancel_event: asyncio.Event | None = None,
) -> None:
    if cancel_event is not None:
        cancel_event.set()
    if task_id in tasks:
        tasks[task_id]["status"] = "cancelled"
        tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"


_LTX25_HERETIC_TE = "gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors"


def _ltx25_text_encoder_for_model(mid: str) -> str | None:
    """Retourne le fichier Gemma4 Heretic lorsque la variante heretic est demandée."""
    low = (mid or "").lower()
    return _LTX25_HERETIC_TE if "heretic" in low and "ltx" in low else None


def _resolve_ltx25_i2v_path(comfy_dir: Path, mid: str) -> Path:
    """Choisit LTX25_I2V_Heretic_api.json pour Heretic s'il existe, sinon LTX25_I2V_api.json."""
    low = (mid or "").lower()
    default_i2v = comfy_dir / "_setup/LTX25_I2V_api.json"
    if "heretic" in low and "ltx" in low:
        heretic_i2v = comfy_dir / "_setup/LTX25_I2V_Heretic_api.json"
        if heretic_i2v.is_file():
            return heretic_i2v
    return default_i2v


async def _resolve_video_backend(
    mid: str, *, route_label: str
) -> tuple[bool, bool, tuple[str, str, bool] | None]:
    """Détermine le backend vidéo actif (Wan 2.2, LTX-2.5 ou MiniMax H3)."""
    wan22_ready = "wan" in mid and await asyncio.to_thread(_is_wan22_ready)
    wants_ltx_heretic = "ltx" in mid and "heretic" in mid
    if wants_ltx_heretic:
        ltx25_avail = await asyncio.to_thread(_is_ltx25_heretic_ready)
        if not ltx25_avail:
            raise RuntimeError(
                "L'encodeur Gemma4-12B Heretic ou les poids LTX-2.5 22B sont introuvables."
            )
    else:
        ltx25_avail = await asyncio.to_thread(_is_ltx25_ready)
    h3_weights = await asyncio.to_thread(_resolve_minimax_h3_weights)
    h3_avail = h3_weights is not None
    if "wan" in mid and not wan22_ready and not ltx25_avail:
        raise RuntimeError(
            "Le workflow Wan 2.2 I2V ou ses poids FP8 sont introuvables sur le worker ComfyUI."
        )
    if "ltx" in mid and not ltx25_avail:
        raise RuntimeError(
            "Le workflow LTX-2.5 22B ou ses poids GGUF sont introuvables sur le worker ComfyUI."
        )
    ltx25_ready = ltx25_avail and (
        "ltx" in mid
        or ("wan" in mid and not wan22_ready)
        or (not wan22_ready and not h3_avail)
    )
    if "wan" in mid and not wan22_ready and ltx25_ready:
        logger.info("Wan 2.2 I2V absent sur disque : routage %s vers LTX-2.5 22B.", route_label)
    elif "minimax" in mid and not h3_avail and ltx25_ready:
        logger.info("MiniMax H3 absent sur disque : routage %s vers LTX-2.5 22B.", route_label)
    return wan22_ready, ltx25_ready, h3_weights


def _parse_positive_duration(raw_val: Any, *, default: float, min_sec: float = 0.0) -> float:
    cleaned = str(raw_val if raw_val is not None else default).replace("s", "").strip()
    try:
        parsed = float(cleaned)
    except ValueError:
        return default
    if not math.isfinite(parsed) or parsed <= 0:
        return default
    return max(min_sec, parsed) if min_sec > 0 else parsed


async def _run_chained_video_chunks(
    *,
    task_id: str,
    file_path: Path,
    cancel_event: asyncio.Event,
    tasks: dict[str, dict[str, Any]],
    comfy_dir: Path,
    staged_cleanup_files: list[Path],
    step_label: str,
    tmp_prefix: str,
    frame_prefix: str,
    chunk_durations: list[float],
    initial_frame: str | None,
    merge_error_msg: str,
    submit_fn: SubmitFn,
    build_chunk_graph: ChunkGraphFn,
) -> bool:
    """Exécute séquentiellement plusieurs segments vidéo ComfyUI et les concatène."""
    from app.services.video_postprocess import concat_video_segments_ffmpeg

    comfy_input_dir = comfy_dir / "input"
    curr_frame = initial_frame
    with tempfile.TemporaryDirectory(prefix=f"{tmp_prefix}_") as chunk_tmp:
        chunk_tmp_dir = Path(chunk_tmp)
        chunk_paths: list[Path] = []
        total_chunks = len(chunk_durations)
        for c_idx, c_dur in enumerate(chunk_durations, start=1):
            if cancel_event.is_set():
                _mark_cancelled(tasks, task_id, cancel_event)
                return False
            tasks[task_id]["step"] = (
                f"{step_label} segment {c_idx}/{total_chunks} ({c_dur:.0f}s)..."
            )
            tasks[task_id]["progress"] = min(
                90, int(round(15 + (c_idx - 1) / total_chunks * 70))
            )
            c_prefix = f"video/task_{task_id}_c{c_idx:02d}"
            c_graph = await build_chunk_graph(c_idx, c_dur, curr_frame, c_prefix)
            try:
                chunk_out = await submit_fn(
                    c_graph, _COMFY_BASE, task_id, cancel_event, c_prefix
                )
            except asyncio.CancelledError:
                _mark_cancelled(tasks, task_id, cancel_event)
                return False
            local_chunk = chunk_tmp_dir / f"chunk_{c_idx:02d}.mp4"
            await asyncio.to_thread(shutil.copy2, chunk_out, local_chunk)
            chunk_paths.append(local_chunk)
            if c_idx < total_chunks:
                chain_name = f"{frame_prefix}_{task_id}_c{c_idx:02d}.png"
                chain_dest = comfy_input_dir / chain_name
                staged_cleanup_files.append(chain_dest)
                await extract_last_frame_ffmpeg(chunk_out, chain_dest)
                curr_frame = chain_name
        merged_ok = await concat_video_segments_ffmpeg(
            chunk_paths, file_path, cancel_event=cancel_event
        )
        if not merged_ok:
            raise RuntimeError(merge_error_msg)
    return True


async def _run_story_segments(
    *,
    task_id: str,
    payload: InferRequest,
    file_path: Path,
    cancel_event: asyncio.Event,
    output_dir: Path,
    tasks: dict[str, dict[str, Any]],
    comfy_dir: Path,
    mid: str,
    ratio: str,
    ratio_str: str,
    base_seed: int,
    effective_steps: int,
    wants_silent_lips: bool,
    script_plan_data: dict[str, Any] | None,
    script_segments: list[dict[str, Any]],
    staged_cleanup_files: list[Path],
    submit_fn: SubmitFn,
    postprocess_fn: Callable[[Path, str, float], Awaitable[None]],
) -> None:
    """Enchaîne séquentiellement les plans Story ComfyUI (T2V/keyframe -> I2V)."""
    from app.services.story_director import (
        build_chained_segment_prompt,
        extract_character_profiles,
        infer_scene_overview,
    )

    t2v_path = comfy_dir / "_setup/MiniMax_H3_T2V_Heretic_api.json"
    i2v_path = comfy_dir / "_setup/MiniMax_H3_I2V_Heretic_api.json"
    ltx_t2v_path = comfy_dir / "_setup/LTX25_T2V_api.json"
    ltx_i2v_path = _resolve_ltx25_i2v_path(comfy_dir, mid)
    wan22_wf_path = comfy_dir / "_setup/Wan22_I2V_LightX2V_api.json"

    wan22_ready, ltx25_ready, h3_weights = await _resolve_video_backend(
        mid, route_label="multi-plans"
    )

    comfy_input_dir = comfy_dir / "input"
    await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)
    total_segs = len(script_segments)
    prev_frame_filename: str | None = None
    completed_segments: list[dict[str, Any]] = []
    tasks[task_id]["completedSegments"] = completed_segments

    seg_prompts = [str(s.get("action_prompt") or "") for s in script_segments]
    raw_profiles = script_plan_data.get("character_profiles") if script_plan_data else None
    char_profiles = (
        [cp for cp in raw_profiles if isinstance(cp, dict)]
        if isinstance(raw_profiles, list)
        else None
    ) or extract_character_profiles(payload.prompt, seg_prompts)
    scene_overview = (
        str(script_plan_data.get("scene_overview") or "") if script_plan_data else ""
    ) or infer_scene_overview(payload.prompt, seg_prompts, char_profiles)

    character_anchors_map: dict[str, Any] = {}
    tasks[task_id]["characterAnchors"] = character_anchors_map

    initial_start_frame = payload.references.get("startFrame")
    if isinstance(initial_start_frame, str) and initial_start_frame:
        prev_frame_filename = await stage_comfy_start_image(
            initial_start_frame,
            prefix="init",
            task_id=task_id,
            output_dir=output_dir,
            staged_cleanup_files=staged_cleanup_files,
        )

    for seg_idx, seg in enumerate(script_segments, start=1):
        if cancel_event.is_set():
            _mark_cancelled(tasks, task_id, cancel_event)
            return

        seg_dur = min(
            10.0,
            _parse_positive_duration(
                seg.get("duration_sec", 10.0),
                default=(5.0 if wan22_ready else 10.0),
                min_sec=1.0,
            ),
        )
        seg_action = str(seg.get("action_prompt") or payload.prompt or "")
        seg_prefix = f"video/task_{task_id}_part_{seg_idx:03d}"
        seg_prompt = build_chained_segment_prompt(
            seg_idx=seg_idx,
            total_segs=total_segs,
            action_prompt=seg_action,
            scene_overview=scene_overview,
            char_profiles=char_profiles,
        )
        tasks[task_id]["sequenceIndex"] = seg_idx
        tasks[task_id]["sequenceTotal"] = total_segs
        actual_seg_dur = min(5.0, seg_dur) if (wan22_ready or ltx25_ready) else seg_dur
        seg_preview = sanitize_diffusion_prompt(seg_action) or seg_action
        tasks[task_id]["step"] = (
            f"Plan {seg_idx}/{total_segs} ({actual_seg_dur:.0f}s) : « {seg_preview[:55]} »"
        )
        tasks[task_id]["progress"] = int(round((seg_idx - 1) / total_segs * 100))

        if wan22_ready:
            if not prev_frame_filename:
                tasks[task_id]["step"] = (
                    f"Plan {seg_idx}/{total_segs} : 1ʳᵉ image clé via NoctQ V4..."
                )
                prev_frame_filename = await generate_noctq_start_frame(
                    prompt_text=seg_action,
                    seed_val=base_seed + seg_idx - 1,
                    neg_prompt=payload.negativePrompt,
                    task_id=task_id,
                    ratio=ratio,
                    effective_steps=effective_steps,
                    comfy_base=_COMFY_BASE,
                    cancel_event=cancel_event,
                    staged_cleanup_files=staged_cleanup_files,
                    submit_and_wait_comfyui=submit_fn,
                )
            graph = await asyncio.to_thread(load_workflow_graph, wan22_wf_path)
            configure_wan22_graph(
                graph,
                prompt=seg_prompt,
                start_image_filename=prev_frame_filename,
                seed=base_seed + seg_idx - 1,
                duration_sec=actual_seg_dur,
                ratio=ratio,
                prefix=seg_prefix,
                negative_prompt=payload.negativePrompt,
                silent_lips=wants_silent_lips,
            )
        elif ltx25_ready:
            use_ltx_i2v = bool(prev_frame_filename) and await asyncio.to_thread(
                ltx_i2v_path.is_file
            )
            graph = await asyncio.to_thread(
                load_workflow_graph, ltx_i2v_path if use_ltx_i2v else ltx_t2v_path
            )
            configure_ltx25_graph(
                graph,
                prompt=seg_prompt,
                seed=base_seed + seg_idx - 1,
                duration_sec=min(5.0, seg_dur),
                ratio=ratio,
                prefix=seg_prefix,
                image_filename=prev_frame_filename if use_ltx_i2v else None,
                negative_prompt=payload.negativePrompt,
                silent_lips=wants_silent_lips,
                text_encoder_name=_ltx25_text_encoder_for_model(mid),
            )
        elif seg_idx == 1 or not prev_frame_filename:
            graph = await asyncio.to_thread(load_workflow_graph, t2v_path)
            configure_minimax_h3_graph(
                graph,
                prompt=seg_prompt,
                seed=base_seed,
                duration_sec=seg_dur,
                ratio_str=ratio_str,
                prefix=seg_prefix,
                effective_steps=effective_steps,
                silent_lips=wants_silent_lips,
                weights=h3_weights,
                megapixels=resolve_minimax_megapixels(
                    str((payload.parameters or {}).get("resolution") or "")
                ),
            )
        else:
            graph = await asyncio.to_thread(load_workflow_graph, i2v_path)
            configure_minimax_h3_graph(
                graph,
                prompt=seg_prompt,
                seed=base_seed,
                duration_sec=seg_dur,
                ratio_str=ratio_str,
                prefix=seg_prefix,
                effective_steps=effective_steps,
                image_filename=prev_frame_filename,
                silent_lips=wants_silent_lips,
                weights=h3_weights,
                megapixels=resolve_minimax_megapixels(
                    str((payload.parameters or {}).get("resolution") or "")
                ),
            )

        try:
            seg_out = await submit_fn(
                graph, _COMFY_BASE, task_id, cancel_event, seg_prefix
            )
        except asyncio.CancelledError:
            _mark_cancelled(tasks, task_id, cancel_event)
            return

        part_filename = f"{file_path.stem}_p{seg_idx:02d}.mp4"
        part_path = file_path.parent / part_filename
        await asyncio.to_thread(shutil.copy2, seg_out, part_path)

        try:
            await postprocess_fn(part_path, seg_action, actual_seg_dur)
        except asyncio.CancelledError:
            _mark_cancelled(tasks, task_id, cancel_event)
            return

        if seg_idx == 1:
            await asyncio.to_thread(shutil.copy2, part_path, file_path)

        frame_name = f"chain_{task_id}_frame_{seg_idx:03d}.png"
        frame_path = comfy_input_dir / frame_name
        staged_cleanup_files.append(frame_path)
        await extract_last_frame_ffmpeg(seg_out, frame_path)
        prev_frame_filename = frame_name

        for cp in char_profiles or ():
            if cp.get("first_seen_segment") == seg_idx:
                raw_cid = str(cp.get("id") or f"char_{seg_idx}")
                cid = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_cid).strip("_") or f"char_{seg_idx}"
                anchor_fname = f"anchor_{task_id}_{cid}.png"
                anchor_dest = comfy_input_dir / anchor_fname
                staged_cleanup_files.append(anchor_dest)
                await asyncio.to_thread(shutil.copy2, frame_path, anchor_dest)

                uploads_dir = media_io._current_studio_dir(
                    "_STUDIO_UPLOADS_DIR",
                    media_io._STUDIO_UPLOADS_DIR,
                    media_io._DEFAULT_STUDIO_UPLOADS_DIR,
                )
                if await asyncio.to_thread(uploads_dir.exists):
                    await asyncio.to_thread(shutil.copy2, frame_path, uploads_dir / anchor_fname)

                character_anchors_map[cid] = {
                    "id": cid,
                    "label": cp.get("label", "Personnage"),
                    "description": cp.get("description", ""),
                    "sourceShotIndex": seg_idx,
                    "filename": anchor_fname,
                    "url": f"/api/uploads/{anchor_fname}",
                }

        completed_segments.append(
            {
                "index": seg_idx,
                "total": total_segs,
                "duration": f"{actual_seg_dur:.0f}s",
                "prompt": seg_action,
                "filename": part_filename,
                "filePath": str(part_path),
            }
        )
        tasks[task_id]["completedSegments"] = completed_segments
        tasks[task_id]["characterAnchors"] = character_anchors_map
        tasks[task_id]["progress"] = int(round(seg_idx / total_segs * 100))

    tasks[task_id]["progress"] = 100
    tasks[task_id]["step"] = f"Tous les {total_segs} plans terminés avec succès"
    tasks[task_id]["characterAnchors"] = character_anchors_map


async def _prepare_single_video(
    *,
    task_id: str,
    payload: InferRequest,
    file_path: Path,
    cancel_event: asyncio.Event,
    output_dir: Path,
    tasks: dict[str, dict[str, Any]],
    comfy_dir: Path,
    mid: str,
    ratio: str,
    ratio_str: str,
    base_seed: int,
    effective_steps: int,
    wants_silent_lips: bool,
    staged_cleanup_files: list[Path],
    submit_fn: SubmitFn,
) -> tuple[dict[str, Any], str, float, bool, bool]:
    """Prépare ou exécute en segments une génération vidéo simple (LTX-2.5, Wan 2.2 ou MiniMax)."""
    user_img_refs = payload.references.get("imageRefs") or []
    start_ref = payload.references.get("startFrame")
    first_img = (
        user_img_refs[0]
        if isinstance(user_img_refs, list) and user_img_refs and isinstance(user_img_refs[0], str)
        else None
    )
    start_frame_ref = start_ref if isinstance(start_ref, str) and start_ref else first_img
    staged_i2v_img = await stage_comfy_start_image(
        start_frame_ref,
        prefix="i2v_in",
        task_id=task_id,
        output_dir=output_dir,
        staged_cleanup_files=staged_cleanup_files,
    )
    dur_val = _parse_positive_duration(payload.parameters.get("duration", "5s"), default=5.0)
    wan22_single_path = comfy_dir / "_setup/Wan22_I2V_LightX2V_api.json"
    use_wan22_single, use_ltx25_single, h3_weights = await _resolve_video_backend(
        mid, route_label="vidéo"
    )

    comfy_input_dir = comfy_dir / "input"
    if use_ltx25_single:
        ltx_t2v_path = comfy_dir / "_setup/LTX25_T2V_api.json"
        ltx_i2v_path = _resolve_ltx25_i2v_path(comfy_dir, mid)
        ltx_chunks = split_wan_durations(dur_val)
        await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)
        if len(ltx_chunks) == 1:
            use_i2v = bool(staged_i2v_img) and await asyncio.to_thread(ltx_i2v_path.is_file)
            graph = await asyncio.to_thread(
                load_workflow_graph, ltx_i2v_path if use_i2v else ltx_t2v_path
            )
            prefix = f"video/task_{task_id}"
            ltx_te = _ltx25_text_encoder_for_model(mid)
            configure_ltx25_graph(
                graph, prompt=payload.prompt, seed=base_seed, duration_sec=ltx_chunks[0],
                ratio=ratio, prefix=prefix, image_filename=staged_i2v_img if use_i2v else None,
                negative_prompt=payload.negativePrompt, silent_lips=wants_silent_lips,
                text_encoder_name=ltx_te,
            )
            return graph, prefix, dur_val, False, False

        async def _build_ltx(
            c_idx: int, c_dur: float, frame: str | None, c_pref: str
        ) -> dict[str, Any]:
            use_i2v = bool(frame) and await asyncio.to_thread(ltx_i2v_path.is_file)
            cg = await asyncio.to_thread(
                load_workflow_graph, ltx_i2v_path if use_i2v else ltx_t2v_path
            )
            configure_ltx25_graph(
                cg, prompt=payload.prompt, seed=base_seed + c_idx - 1, duration_sec=c_dur,
                ratio=ratio, prefix=c_pref, image_filename=frame if use_i2v else None,
                negative_prompt=payload.negativePrompt, silent_lips=wants_silent_lips,
                text_encoder_name=_ltx25_text_encoder_for_model(mid),
            )
            return cg

        ok = await _run_chained_video_chunks(
            task_id=task_id, file_path=file_path, cancel_event=cancel_event, tasks=tasks,
            comfy_dir=comfy_dir, staged_cleanup_files=staged_cleanup_files,
            step_label="LTX-2.5", tmp_prefix="ltx_chunks", frame_prefix="chain_ltx",
            chunk_durations=ltx_chunks, initial_frame=staged_i2v_img,
            merge_error_msg="Échec d'assemblage des segments LTX-2.5 chaînés",
            submit_fn=submit_fn, build_chunk_graph=_build_ltx,
        )
        return {}, "", dur_val, True, not ok

    if use_wan22_single:
        if not staged_i2v_img:
            tasks[task_id]["step"] = "Génération de la 1ʳᵉ image clé via NoctQ V4..."
            tasks[task_id]["progress"] = 12
            staged_i2v_img = await generate_noctq_start_frame(
                prompt_text=payload.prompt, seed_val=base_seed,
                neg_prompt=payload.negativePrompt, task_id=task_id, ratio=ratio,
                effective_steps=effective_steps, comfy_base=_COMFY_BASE,
                cancel_event=cancel_event, staged_cleanup_files=staged_cleanup_files,
                submit_and_wait_comfyui=submit_fn,
            )
        chunk_durations = split_wan_durations(dur_val)
        await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)
        if len(chunk_durations) == 1:
            graph = await asyncio.to_thread(load_workflow_graph, wan22_single_path)
            prefix = f"video/task_{task_id}"
            configure_wan22_graph(
                graph, prompt=payload.prompt, start_image_filename=staged_i2v_img,
                seed=base_seed, duration_sec=chunk_durations[0], ratio=ratio, prefix=prefix,
                negative_prompt=payload.negativePrompt, silent_lips=wants_silent_lips,
            )
            return graph, prefix, dur_val, False, False

        async def _build_wan(
            c_idx: int, c_dur: float, frame: str | None, c_pref: str
        ) -> dict[str, Any]:
            cg = await asyncio.to_thread(load_workflow_graph, wan22_single_path)
            configure_wan22_graph(
                cg, prompt=payload.prompt, start_image_filename=frame or "",
                seed=base_seed + c_idx - 1, duration_sec=c_dur, ratio=ratio, prefix=c_pref,
                negative_prompt=payload.negativePrompt, silent_lips=wants_silent_lips,
            )
            return cg

        ok = await _run_chained_video_chunks(
            task_id=task_id, file_path=file_path, cancel_event=cancel_event, tasks=tasks,
            comfy_dir=comfy_dir, staged_cleanup_files=staged_cleanup_files,
            step_label="Wan 2.2", tmp_prefix="wan_chunks", frame_prefix="chain",
            chunk_durations=chunk_durations, initial_frame=staged_i2v_img,
            merge_error_msg="Échec d'assemblage des segments Wan 2.2 chaînés",
            submit_fn=submit_fn, build_chunk_graph=_build_wan,
        )
        return {}, "", dur_val, True, not ok

    wf_path = comfy_dir / (
        "_setup/MiniMax_H3_I2V_Heretic_api.json"
        if staged_i2v_img
        else "_setup/MiniMax_H3_T2V_Heretic_api.json"
    )
    graph = await asyncio.to_thread(load_workflow_graph, wf_path)
    prefix = f"video/task_{task_id}"
    configure_minimax_h3_graph(
        graph, prompt=payload.prompt, seed=base_seed, duration_sec=dur_val,
        ratio_str=ratio_str, prefix=prefix, effective_steps=effective_steps,
        image_filename=staged_i2v_img, silent_lips=wants_silent_lips, weights=h3_weights,
        megapixels=resolve_minimax_megapixels(
            str((payload.parameters or {}).get("resolution") or "")
        ),
    )
    return graph, prefix, dur_val, False, False


async def execute_comfyui_infer(
    *,
    task_id: str,
    payload: InferRequest,
    file_path: Path,
    cancel_event: asyncio.Event,
    output_dir: Path,
    tasks: dict[str, dict[str, Any]],
    skip_postprocess: bool = False,
    submit_fn: SubmitFn | None = None,
) -> None:
    """Exécute une inférence complète (Story, Audio, Vidéo, Image) sur le worker ComfyUI local."""
    from app.services.task_kind import is_audio_task as _is_audio_task
    from app.services.task_kind import is_video_task as _is_video_task
    from app.services.video_postprocess import resolve_target_fps

    comfy_dir = _current_comfyui_dir()
    mid = (payload.modelId or "").lower()
    active_submit: SubmitFn = submit_fn or (
        lambda g, b, tid, ce, pref: submit_and_wait_comfyui(g, b, tid, ce, pref, tasks=tasks)
    )
    is_audio_gen = _is_audio_task(payload.type, payload.modelId, AVAILABLE_MODELS)
    is_video_task = (not is_audio_gen) and _is_video_task(
        payload.type, payload.modelId, AVAILABLE_MODELS
    )
    # MiniMax H3 : 8 steps = LoRA turbo (défaut rapide) ; 20–25 = qualité maximale.
    default_steps = 8 if "minimax" in mid else 25
    effective_steps = resolve_effective_steps(
        payload.parameters, payload.steps, default=default_steps
    )
    target_fps = resolve_target_fps(payload.parameters, default_fps=48)
    wants_silent_lips = should_use_silent_lips(
        mid, payload.prompt, payload.parameters, payload.type
    )
    char_voice_style = (
        str(payload.parameters.get("characterVoiceStyle")).strip()
        if payload.parameters.get("characterVoiceStyle")
        else None
    )
    raw_voice_sample = payload.parameters.get("characterVoiceSamplePath")
    char_voice_sample = (
        await asyncio.to_thread(_resolve_allowed_media_path, str(raw_voice_sample), output_dir)
        if raw_voice_sample
        else None
    )
    ratio = str(payload.parameters.get("aspectRatio") or "16:9")
    ratio_str = _RATIO_MAP.get(ratio, "16:9 (Widescreen)")
    raw_seed = getattr(payload, "seed", None) or payload.parameters.get("seed")
    base_seed = (
        raw_seed
        if isinstance(raw_seed, int) and not isinstance(raw_seed, bool) and raw_seed > 0
        else (secrets.randbelow(899999999) + 100000)
    )

    script_plan_data = payload.parameters.get("scriptPlan")
    raw_segments = script_plan_data.get("segments") if isinstance(script_plan_data, dict) else None
    script_segments = (
        raw_segments
        if isinstance(raw_segments, list) and all(isinstance(s, dict) for s in raw_segments)
        else None
    )
    if not script_segments and is_video_task:
        from app.services.story_director import (
            calculate_segments_duration,
            parse_explicit_script_segments,
        )

        _, explicit_segs = parse_explicit_script_segments(payload.prompt)
        if len(explicit_segs) > 1:
            max_seg = 5.0 if ("wan" in mid or "ltx" in mid) else 10.0
            durations = calculate_segments_duration(float(len(explicit_segs) * max_seg), max_seg)
            script_segments = [
                {"index": i + 1, "duration_sec": d, "action_prompt": explicit_segs[i]}
                for i, d in enumerate(durations)
            ]

    async def _postprocess(target_path: Path, prompt_text: str, dur_s: float) -> None:
        if skip_postprocess:
            return
        await postprocess_video_file(
            target_path, prompt_text, dur_s, is_video_task=is_video_task,
            parameters=payload.parameters, model_id=mid, char_voice_style=char_voice_style,
            char_voice_sample=char_voice_sample, target_fps=target_fps, cancel_event=cancel_event,
        )

    staged_cleanup_files: list[Path] = []
    try:
        if is_video_task and "noctq" not in mid and script_segments and len(script_segments) > 1:
            await _run_story_segments(
                task_id=task_id, payload=payload, file_path=file_path, cancel_event=cancel_event,
                output_dir=output_dir, tasks=tasks, comfy_dir=comfy_dir, mid=mid,
                ratio=ratio, ratio_str=ratio_str, base_seed=base_seed,
                effective_steps=effective_steps, wants_silent_lips=wants_silent_lips,
                script_plan_data=script_plan_data if isinstance(script_plan_data, dict) else None,
                script_segments=script_segments, staged_cleanup_files=staged_cleanup_files,
                submit_fn=active_submit, postprocess_fn=_postprocess,
            )
            return

        direct_output_ready = False
        video_dur = 5.0
        if is_audio_gen:
            graph, prefix = await prepare_audio_graph(task_id, payload, base_seed)
        elif is_video_task and "noctq" not in mid:
            graph, prefix, video_dur, direct_output_ready, cancelled = await _prepare_single_video(
                task_id=task_id, payload=payload, file_path=file_path, cancel_event=cancel_event,
                output_dir=output_dir, tasks=tasks, comfy_dir=comfy_dir, mid=mid,
                ratio=ratio, ratio_str=ratio_str, base_seed=base_seed,
                effective_steps=effective_steps, wants_silent_lips=wants_silent_lips,
                staged_cleanup_files=staged_cleanup_files, submit_fn=active_submit,
            )
            if cancelled:
                return
        else:
            graph, prefix = await prepare_image_graph(
                task_id=task_id, payload=payload, mid=mid, ratio=ratio, base_seed=base_seed,
                effective_steps=effective_steps, output_dir=output_dir,
                staged_cleanup_files=staged_cleanup_files,
            )

        if not direct_output_ready:
            try:
                single_out = await active_submit(
                    graph, _COMFY_BASE, task_id, cancel_event, prefix
                )
            except asyncio.CancelledError:
                _mark_cancelled(tasks, task_id, cancel_event)
                return
            await asyncio.to_thread(shutil.copy2, single_out, file_path)

        if is_video_task and "noctq" not in mid and not skip_postprocess:
            try:
                await _postprocess(file_path, payload.prompt, video_dur)
            except asyncio.CancelledError:
                _mark_cancelled(tasks, task_id, cancel_event)
                return
        tasks[task_id]["progress"] = 100
    finally:
        for spath in staged_cleanup_files:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(spath.unlink, missing_ok=True)
