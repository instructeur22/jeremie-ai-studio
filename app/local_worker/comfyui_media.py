"""Préparation des médias d'entrée, post-traitement et graphes audio/image ComfyUI."""

from __future__ import annotations

import asyncio
import logging
import math
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app.local_worker.catalog import (
    _current_comfyui_dir,
    _is_acestep_ready,
    _is_flux2_klein_ready,
    _is_flux3_klein_heretic_ready,
    _is_noctq_ready,
    _is_zimage_turbo_ready,
)
from app.local_worker.comfyui_client import (
    extract_last_frame_ffmpeg,
    load_workflow_graph,
)
from app.local_worker.graphs import (
    DEFAULT_NEGATIVE_PROMPT,
    _set_node_input,
    configure_acestep_graph,
    configure_flux2_klein_graph,
    configure_flux3_klein_graph,
    configure_noctq_graph,
    configure_noctq_multiref_edit_graph,
    configure_zimage_turbo_graph,
)
from app.local_worker.media_io import _resolve_allowed_media_path
from app.local_worker.schemas import InferRequest
from app.services.prompt_sanitizer import sanitize_diffusion_prompt

logger = logging.getLogger(__name__)
_VIDEO_START_EXTS = frozenset({".mp4", ".webm", ".mov", ".mkv", ".avi"})


async def postprocess_video_file(
    target_path: Path,
    prompt_text: str,
    duration_sec: float,
    *,
    is_video_task: bool,
    parameters: dict[str, Any],
    model_id: str,
    char_voice_style: str | None,
    char_voice_sample: Path | None,
    target_fps: int | None,
    cancel_event: asyncio.Event,
) -> None:
    """Enrichit un segment vidéo généré (audio TTS/dialogues + interpolation FPS)."""
    if not is_video_task:
        return
    from app.services.audio_weaver import extract_dialogues, weave_audio_into_video_segment
    from app.services.task_kind import should_weave_audio
    from app.services.video_postprocess import interpolate_video_fps_ffmpeg

    has_spoken = bool(extract_dialogues(prompt_text))
    if should_weave_audio(
        True,
        str(target_path),
        parameters,
        model_id=model_id,
        has_spoken_dialogues=has_spoken,
    ):
        try:
            await weave_audio_into_video_segment(
                target_path,
                prompt_text,
                duration_sec=duration_sec,
                cancel_event=cancel_event,
                voice_style_override=char_voice_style,
                voice_sample_path=char_voice_sample,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Audio weaver ignoré sur %s : %s", target_path, exc)
    if cancel_event.is_set():
        raise asyncio.CancelledError
    if target_fps:
        await interpolate_video_fps_ffmpeg(
            target_path,
            target_fps=target_fps,
            cancel_event=cancel_event,
        )


async def stage_comfy_start_image(
    src_str: str | None,
    *,
    prefix: str,
    task_id: str,
    output_dir: Path,
    staged_cleanup_files: list[Path],
) -> str | None:
    """Résout et copie une image (ou extrait la dernière frame d'une vidéo) pour ComfyUI."""
    if not src_str:
        return None
    src_path = await asyncio.to_thread(_resolve_allowed_media_path, src_str, output_dir)
    if not src_path or not await asyncio.to_thread(src_path.is_file):
        logger.warning("Référence média non résolue sur le disque : %s", src_str)
        return None
    comfy_in = _current_comfyui_dir() / "input"
    await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
    if src_path.suffix.lower() in _VIDEO_START_EXTS:
        staged = f"{prefix}_chain_{task_id}.png"
        dest = comfy_in / staged
        staged_cleanup_files.append(dest)
        await extract_last_frame_ffmpeg(src_path, dest)
    else:
        staged = f"{prefix}_{task_id}_{src_path.name}"
        dest = comfy_in / staged
        staged_cleanup_files.append(dest)
        await asyncio.to_thread(shutil.copy2, src_path, dest)
    logger.info("Référence injectée dans ComfyUI : %s -> %s", src_path, dest)
    return staged


async def generate_noctq_start_frame(
    *,
    prompt_text: str,
    seed_val: int,
    neg_prompt: str | None,
    task_id: str,
    ratio: str,
    effective_steps: int,
    comfy_base: str,
    cancel_event: asyncio.Event,
    staged_cleanup_files: list[Path],
    submit_and_wait_comfyui: Callable[..., Awaitable[Path]],
) -> str:
    """Génère une 1ʳᵉ image clé locale (NoctQ V4 ou repli FLUX.2 [klein 9B])."""
    comfy_dir = _current_comfyui_dir()
    noctq_wf = comfy_dir / "_setup/noctq/NoctQ_V4_api.json"
    noctq_ready = await asyncio.to_thread(_is_noctq_ready)
    noctq_wf_ok = await asyncio.to_thread(noctq_wf.is_file)
    klein_ready = await asyncio.to_thread(_is_flux2_klein_ready)
    if not noctq_ready and klein_ready:
        flux_wf = comfy_dir / "_setup/Flux2Klein9B_api.json"
        kf_prefix = f"keyframe_{task_id}"
        kf_graph = await asyncio.to_thread(load_workflow_graph, flux_wf)
        configure_flux2_klein_graph(
            kf_graph, prompt=prompt_text, ratio=ratio, seed=seed_val, steps=4, prefix=kf_prefix,
        )
    elif noctq_wf_ok:
        kf_prefix = f"keyframe_{task_id}"
        kf_graph = await asyncio.to_thread(load_workflow_graph, noctq_wf)
        configure_noctq_graph(
            kf_graph,
            prompt=prompt_text,
            negative_prompt=(neg_prompt or "").strip() or DEFAULT_NEGATIVE_PROMPT,
            ratio=ratio,
            seed=seed_val,
            steps=min(25, effective_steps),
            prefix=kf_prefix,
            for_i2v_bridge=True,
        )
    else:
        raise RuntimeError(
            "Wan 2.2 requiert une image de départ et NoctQ V4 est introuvable"
        )
    kf_out = await submit_and_wait_comfyui(
        kf_graph, comfy_base, task_id, cancel_event, kf_prefix
    )
    in_dir = comfy_dir / "input"
    await asyncio.to_thread(in_dir.mkdir, parents=True, exist_ok=True)
    staged_name = f"wan_keyframe_{task_id}.png"
    dest_staged = in_dir / staged_name
    await asyncio.to_thread(shutil.copy2, kf_out, dest_staged)
    staged_cleanup_files.append(dest_staged)
    logger.info("1ʳᵉ image clé générée pour chaînage vidéo : %s", staged_name)
    return staged_name


async def prepare_audio_graph(
    task_id: str, payload: InferRequest, base_seed: int
) -> tuple[dict[str, Any], str]:
    """Charge et configure le graphe ACE-Step 1.5 Turbo pour génération audio."""
    ace_wf = _current_comfyui_dir() / "_setup/AceStep15_api.json"
    if not await asyncio.to_thread(lambda: ace_wf.is_file() and _is_acestep_ready()):
        raise RuntimeError("ACE-Step 1.5 Turbo ou ses poids sont introuvables.")
    graph = await asyncio.to_thread(load_workflow_graph, ace_wf)
    prefix = f"audio/task_{task_id}"
    dur_raw = str(payload.parameters.get("duration", "30s")).replace("s", "")
    try:
        parsed_audio_dur = float(dur_raw)
        audio_dur = (
            max(5.0, min(180.0, parsed_audio_dur))
            if math.isfinite(parsed_audio_dur)
            else 30.0
        )
    except ValueError:
        audio_dur = 30.0
    configure_acestep_graph(
        graph,
        tags=payload.prompt,
        lyrics=str(payload.parameters.get("lyrics") or "[Instrumental]"),
        duration_sec=audio_dur,
        seed=base_seed,
        prefix=prefix,
        language=str(payload.parameters.get("language") or "fr"),
    )
    return graph, prefix


async def prepare_image_graph(
    *,
    task_id: str,
    payload: InferRequest,
    mid: str,
    ratio: str,
    base_seed: int,
    effective_steps: int,
    output_dir: Path,
    staged_cleanup_files: list[Path],
) -> tuple[dict[str, Any], str]:
    """Résout les images de référence et prépare le graphe image ComfyUI optimal."""
    comfy_dir = _current_comfyui_dir()
    img_refs = payload.references.get("imageRefs") or []
    start_ref = payload.references.get("startFrame")
    valid_imgs = (
        [r for r in img_refs if isinstance(r, str) and r.strip()]
        if isinstance(img_refs, list)
        else []
    )
    raw_refs = list(
        dict.fromkeys(
            [
                *valid_imgs,
                *([start_ref] if isinstance(start_ref, str) and start_ref.strip() else []),
            ]
        )
    )[:4]
    staged_refs: list[str] = []
    for ref_idx, ref_val in enumerate(raw_refs, start=1):
        staged_name = await stage_comfy_start_image(
            ref_val,
            prefix=f"noctq_in_{ref_idx}",
            task_id=task_id,
            output_dir=output_dir,
            staged_cleanup_files=staged_cleanup_files,
        )
        if staged_name and staged_name not in staged_refs:
            staged_refs.append(staged_name)
    staged_img_name = staged_refs[0] if staged_refs else None

    effective_neg = (payload.negativePrompt or "").strip() or DEFAULT_NEGATIVE_PROMPT
    has_zimage = await asyncio.to_thread(_is_zimage_turbo_ready)
    has_klein = await asyncio.to_thread(_is_flux2_klein_ready)
    has_flux3 = await asyncio.to_thread(_is_flux3_klein_heretic_ready)
    has_noctq = await asyncio.to_thread(_is_noctq_ready)
    kontext_wf = comfy_dir / "_setup/Flux1_Kontext_Dev_Edit_api.json"
    has_kontext = await asyncio.to_thread(
        lambda: ("kontext" in mid or "flux" in mid)
        and kontext_wf.is_file()
        and (
            comfy_dir / "models/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors"
        ).is_file()
        and (comfy_dir / "models/vae/ae.safetensors").is_file()
    )
    noctq_turbo_wf = comfy_dir / "_setup/noctq/NoctQ_V4_Turbo_api.json"
    has_noctq_turbo = await asyncio.to_thread(
        lambda: noctq_turbo_wf.is_file()
        and (
            comfy_dir / "models/loras/qwen_image_2.1_turbo_lora_avg_rank_178_bf16.safetensors"
        ).is_file()
    )

    is_zimage_req = "z-image" in mid or "zimage" in mid
    is_flux3_req = "flux3" in mid or "flux-3" in mid
    is_klein_req = "klein" in mid or "flux-2" in mid or "flux2" in mid or (
        "flux" in mid and "kontext" not in mid
    )
    use_klein = has_klein and (
        is_klein_req
        or (
            not (is_zimage_req and has_zimage and not staged_refs)
            and not (len(staged_refs) == 1 and staged_img_name and has_kontext)
            and not has_noctq
        )
    )
    prefix = f"task_{task_id}"
    if is_flux3_req and has_flux3 and not staged_refs:
        # T2I pur : avec des refs, on retombe sur klein multi-ref ci-dessous
        # plutôt que de les copier puis les ignorer silencieusement.
        if effective_steps != 16:
            logger.info(
                "FLUX.3 Klein distilled : steps utilisateur %s ignorés (16 steps forcés).",
                effective_steps,
            )
        graph = await asyncio.to_thread(
            load_workflow_graph, comfy_dir / "_setup/FLUX3Klein_api.json"
        )
        configure_flux3_klein_graph(
            graph, prompt=payload.prompt, ratio=ratio, seed=base_seed, prefix=prefix
        )
    elif is_zimage_req and has_zimage and not staged_refs:
        graph = await asyncio.to_thread(
            load_workflow_graph, comfy_dir / "_setup/ZImageTurbo_api.json"
        )
        configure_zimage_turbo_graph(
            graph, prompt=payload.prompt, ratio=ratio, seed=base_seed,
            steps=effective_steps if effective_steps <= 12 else 8, prefix=prefix,
        )
    elif use_klein:
        if not is_klein_req or is_flux3_req:
            logger.info(
                "Modèle image '%s' routé vers FLUX.2 [klein 9B] "
                "(poids flux3 absents ou références image).",
                payload.modelId,
            )
        graph = await asyncio.to_thread(
            load_workflow_graph, comfy_dir / "_setup/Flux2Klein9B_api.json"
        )
        configure_flux2_klein_graph(
            graph, prompt=payload.prompt, ratio=ratio, seed=base_seed,
            steps=effective_steps if effective_steps <= 12 else 4,
            prefix=prefix, image_filenames=staged_refs,
        )
    elif len(staged_refs) == 1 and staged_img_name and has_kontext:
        graph = await asyncio.to_thread(load_workflow_graph, kontext_wf)
        _set_node_input(graph, "4", "image", staged_img_name)
        _set_node_input(graph, "7", "text", sanitize_diffusion_prompt(payload.prompt))
        _set_node_input(graph, "11", "seed", base_seed)
        _set_node_input(graph, "11", "steps", min(35, effective_steps))
        _set_node_input(graph, "13", "filename_prefix", prefix)
    elif staged_refs:
        graph = await asyncio.to_thread(
            load_workflow_graph, comfy_dir / "_setup/noctq/NoctQ_V4_Edit_Direct_api.json"
        )
        configure_noctq_multiref_edit_graph(
            graph, prompt=payload.prompt, negative_prompt=effective_neg,
            image_filenames=staged_refs, ratio=ratio, seed=base_seed,
            steps=effective_steps, prefix=prefix,
        )
    elif effective_steps <= 8 and has_noctq_turbo:
        graph = await asyncio.to_thread(load_workflow_graph, noctq_turbo_wf)
        configure_noctq_graph(
            graph, prompt=payload.prompt, negative_prompt=effective_neg,
            ratio=ratio, seed=base_seed, steps=max(4, min(8, effective_steps)), prefix=prefix,
        )
    else:
        graph = await asyncio.to_thread(
            load_workflow_graph, comfy_dir / "_setup/noctq/NoctQ_V4_api.json"
        )
        configure_noctq_graph(
            graph, prompt=payload.prompt, negative_prompt=effective_neg,
            ratio=ratio, seed=base_seed, steps=min(50, effective_steps), prefix=prefix,
        )
    return graph, prefix
