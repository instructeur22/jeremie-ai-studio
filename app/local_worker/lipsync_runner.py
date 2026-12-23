"""Exécuteur d'inférence Lip Sync (doublage vidéo LatentSync / portrait Wan 2.2 S2V)."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app.local_worker.media_io import _resolve_allowed_media_path
from app.local_worker.schemas import InferRequest


def _first_ref(references: dict[str, Any], key: str) -> str | None:
    val = references.get(key)
    return val[0] if isinstance(val, list) and val and isinstance(val[0], str) else None


async def execute_lipsync_infer(
    *,
    task_id: str,
    payload: InferRequest,
    file_path: Path,
    cancel_event: asyncio.Event,
    output_dir: Path,
    tasks: dict[str, dict[str, Any]],
    sim_mode: bool,
    is_comfyui_available: Callable[[], Awaitable[bool]],
    execute_comfyui_infer: Callable[..., Awaitable[None]],
) -> None:
    """Exécute un doublage vidéo ou animation portrait Lip Sync (LatentSync / Wan 2.2 S2V)."""
    from app.services.lipsync_dubber import (
        dub_video_with_audio_or_speech,
        render_portrait_lipsync_video,
    )

    tasks[task_id]["status"] = "running"
    tasks[task_id]["progress"] = 15
    tasks[task_id]["step"] = "Analyse des pistes média (vidéo / portrait / voix)..."

    def _locate_media(raw_val: str | None) -> Path | None:
        return _resolve_allowed_media_path(raw_val, output_dir, prefix_match=True)

    raw_start = payload.references.get("startFrame")
    raw_visual = (
        _first_ref(payload.references, "videoRefs")
        or _first_ref(payload.references, "imageRefs")
        or (raw_start if isinstance(raw_start, str) else None)
    )
    raw_audio_list = payload.references.get("audioRefs")
    raw_slots = raw_audio_list[:2] if isinstance(raw_audio_list, list) else []
    resolved_audio_slots: list[Path | None] = []
    for slot_idx, raw_item in enumerate(raw_slots, start=1):
        cleaned = raw_item.strip() if isinstance(raw_item, str) else ""
        if not cleaned:
            resolved_audio_slots.append(None)
            continue
        loc = await asyncio.to_thread(_locate_media, cleaned)
        if loc is None:
            raise FileNotFoundError(
                f"Piste audio introuvable pour l'orateur {slot_idx} : {cleaned}"
            )
        resolved_audio_slots.append(loc)
    while resolved_audio_slots and resolved_audio_slots[-1] is None:
        resolved_audio_slots.pop()

    visual_file = await asyncio.to_thread(_locate_media, raw_visual)
    audio_file = next((p for p in resolved_audio_slots if p is not None), None)

    talking_style = str(payload.parameters.get("talkingStyle", "Stable"))
    char_voice_style = (
        str(payload.parameters.get("characterVoiceStyle")).strip()
        if payload.parameters.get("characterVoiceStyle")
        else None
    )
    raw_voice_sample = payload.parameters.get("characterVoiceSamplePath")
    char_voice_sample = (
        await asyncio.to_thread(
            _resolve_allowed_media_path, str(raw_voice_sample), output_dir
        )
        if raw_voice_sample
        else None
    )
    raw_multi_styles = payload.parameters.get("characterVoiceStyles")
    char_voice_styles = (
        [str(s).strip() if s is not None else "" for s in raw_multi_styles[:2]]
        if isinstance(raw_multi_styles, list)
        else None
    )
    raw_multi_samples = payload.parameters.get("characterVoiceSamplePaths")
    char_voice_samples: list[Path | None] | None = None
    if isinstance(raw_multi_samples, list):
        char_voice_samples = []
        for rs in raw_multi_samples[:2]:
            if isinstance(rs, str) and rs.strip():
                char_voice_samples.append(
                    await asyncio.to_thread(_resolve_allowed_media_path, rs.strip(), output_dir)
                )
            else:
                char_voice_samples.append(None)
    dur_raw = str(payload.parameters.get("duration", "5s")).replace("s", "")
    try:
        dur_val = float(dur_raw)
    except ValueError:
        dur_val = 5.0
    if not math.isfinite(dur_val) or dur_val <= 0:
        dur_val = 5.0

    mid_ls = (payload.modelId or "").lower()
    prefer_infinitetalk = mid_ls == "infinitetalk"
    prefer_wan_s2v = "s2v" in mid_ls
    prefer_longcat = "longcat" in mid_ls

    is_visual_video = bool(
        visual_file
        and visual_file.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv", ".avi"}
    )

    if prefer_longcat and is_visual_video:
        raise ValueError(
            "LongCat-Avatar-1.5 requiert une image fixe (2 personnages ou portrait), "
            "pas une vidéo source. Utilisez LatentSync pour doubler une vidéo existante."
        )

    if is_visual_video and visual_file is not None:
        tasks[task_id]["progress"] = 45
        tasks[task_id]["step"] = (
            f"Synchronisation labiale LatentSync sur {visual_file.name}..."
        )
        await dub_video_with_audio_or_speech(
            source_video=visual_file,
            output_video=file_path,
            prompt_text=payload.prompt,
            audio_source=audio_file,
            talking_style=talking_style,
            require_neural=not sim_mode,
            voice_style_override=char_voice_style,
            voice_sample_path=char_voice_sample,
            cancel_event=cancel_event,
        )
        tasks[task_id]["progress"] = 100
        tasks[task_id]["step"] = "Doublage vidéo Lip Sync terminé avec succès"
        return

    def _report_progress(pct: int, step_msg: str) -> None:
        if task_id in tasks and tasks[task_id].get("status") == "running":
            tasks[task_id]["progress"] = pct
            tasks[task_id]["step"] = step_msg

    async def _render_portrait(
        portrait_path: Path, progress_pct: int, *, allow_wan_s2v: bool
    ) -> None:
        tasks[task_id]["progress"] = progress_pct
        step_label = (
            "Animation dialogue LongCat-Avatar-1.5"
            if prefer_longcat
            else "Animation portrait Lip Sync"
        )
        tasks[task_id]["step"] = f"{step_label} ({portrait_path.name})..."
        await render_portrait_lipsync_video(
            source_image=portrait_path,
            output_video=file_path,
            prompt_text=payload.prompt,
            audio_source=audio_file,
            audio_sources=resolved_audio_slots or None,
            talking_style=talking_style,
            duration_sec=dur_val,
            require_neural=not sim_mode,
            prefer_infinitetalk=prefer_infinitetalk,
            prefer_wan_s2v=prefer_wan_s2v if allow_wan_s2v else False,
            prefer_longcat_avatar=prefer_longcat if allow_wan_s2v else False,
            voice_style_override=char_voice_style,
            voice_sample_path=char_voice_sample,
            voice_style_overrides=char_voice_styles,
            voice_sample_paths=char_voice_samples,
            cancel_event=cancel_event,
            on_progress=_report_progress if prefer_longcat else None,
        )
        tasks[task_id]["progress"] = 100
        tasks[task_id]["step"] = "Animation portrait Lip Sync terminée avec succès"

    comfy_ok = await is_comfyui_available()
    has_visual = visual_file is not None and await asyncio.to_thread(visual_file.is_file)
    if prefer_longcat and not comfy_ok and not sim_mode:
        raise RuntimeError(
            "LongCat-Avatar-1.5 nécessite ComfyUI actif en local (http://127.0.0.1:8188)."
        )
    if prefer_longcat and not has_visual:
        raise FileNotFoundError(
            "LongCat-Avatar-1.5 requiert une image source valide (2 personnages ou portrait)."
        )
    if comfy_ok and visual_file is not None and has_visual:
        await _render_portrait(visual_file, 25, allow_wan_s2v=True)
        return

    if comfy_ok:
        tasks[task_id]["progress"] = 25
        tasks[task_id]["step"] = "Animation faciale I2V et synchronisation vocale..."
        await execute_comfyui_infer(
            task_id, payload, file_path, cancel_event, skip_postprocess=True
        )
        if cancel_event.is_set():
            return
        tasks[task_id]["progress"] = 75
        tasks[task_id]["step"] = "Synchronisation labiale finale..."
        await dub_video_with_audio_or_speech(
            source_video=file_path,
            output_video=file_path,
            prompt_text=payload.prompt,
            audio_source=audio_file,
            talking_style=talking_style,
            require_neural=not sim_mode,
            voice_style_override=char_voice_style,
            voice_sample_path=char_voice_sample,
            cancel_event=cancel_event,
        )
        tasks[task_id]["progress"] = 100
        tasks[task_id]["step"] = "Animation portrait Lip Sync terminée avec succès"
        return

    if visual_file is not None and has_visual:
        await _render_portrait(visual_file, 50, allow_wan_s2v=False)
        return

    raise FileNotFoundError(
        "Aucune vidéo ou image source valide trouvée pour la synchronisation labiale."
    )
