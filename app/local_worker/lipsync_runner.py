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
    raw_audio = _first_ref(payload.references, "audioRefs")

    visual_file = await asyncio.to_thread(_locate_media, raw_visual)
    audio_file = await asyncio.to_thread(_locate_media, raw_audio)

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
    dur_raw = str(payload.parameters.get("duration", "5s")).replace("s", "")
    try:
        dur_val = float(dur_raw)
    except ValueError:
        dur_val = 5.0
    if not math.isfinite(dur_val) or dur_val <= 0:
        dur_val = 5.0

    is_visual_video = bool(
        visual_file
        and visual_file.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv", ".avi"}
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

    mid_ls = (payload.modelId or "").lower()
    prefer_infinitetalk = mid_ls == "infinitetalk"
    prefer_wan_s2v = "s2v" in mid_ls

    async def _render_portrait(
        portrait_path: Path, progress_pct: int, *, allow_wan_s2v: bool
    ) -> None:
        tasks[task_id]["progress"] = progress_pct
        tasks[task_id]["step"] = f"Animation portrait Lip Sync ({portrait_path.name})..."
        await render_portrait_lipsync_video(
            source_image=portrait_path,
            output_video=file_path,
            prompt_text=payload.prompt,
            audio_source=audio_file,
            talking_style=talking_style,
            duration_sec=dur_val,
            require_neural=not sim_mode,
            prefer_infinitetalk=prefer_infinitetalk,
            prefer_wan_s2v=prefer_wan_s2v if allow_wan_s2v else False,
            voice_style_override=char_voice_style,
            voice_sample_path=char_voice_sample,
            cancel_event=cancel_event,
        )
        tasks[task_id]["progress"] = 100
        tasks[task_id]["step"] = "Animation portrait Lip Sync terminée avec succès"

    comfy_ok = await is_comfyui_available()
    has_visual = visual_file is not None and await asyncio.to_thread(visual_file.is_file)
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
