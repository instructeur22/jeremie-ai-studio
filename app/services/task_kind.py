"""Nature d'une tâche d'inférence (vidéo vs image) et règles d'ajout de bande sonore."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

_VIDEO_TYPES = {"video", "lipsync", "lip_sync"}
_AUDIO_TYPES = {"audio", "music"}
_NON_VIDEO_TYPES = {"image", "upscale", "text", "3d", "mesh_3d", "audio", "music"}
_VIDEO_SUFFIXES = {".mp4", ".webm", ".mov", ".mkv"}


def is_audio_task(
    payload_type: str | None,
    model_id: str | None,
    catalog: Iterable[Mapping[str, Any]],
) -> bool:
    """Vrai si la tâche produit un fichier audio/musical (ex. ACE-Step 1.5)."""
    ptype = (payload_type or "").strip().lower()
    if ptype in _AUDIO_TYPES:
        return True
    if ptype in _VIDEO_TYPES or ptype in {"image", "upscale", "text", "3d", "mesh_3d"}:
        return False
    mid = (model_id or "").lower()
    if any(m.get("id") == model_id and m.get("type") in _AUDIO_TYPES for m in catalog):
        return True
    return "acestep" in mid or "ace-step" in mid


def is_video_task(
    payload_type: str | None,
    model_id: str | None,
    catalog: Iterable[Mapping[str, Any]],
) -> bool:
    """Vrai si la tâche produit une vidéo.

    Le type explicite de la requête prime sur le nom du modèle : une image NoctQ ne doit
    jamais être traitée comme une vidéo (sinon le tisseur audio la réécrit en MP4).
    """
    ptype = (payload_type or "").strip().lower()
    if ptype in _VIDEO_TYPES:
        return True
    if ptype in _NON_VIDEO_TYPES:
        return False
    mid = (model_id or "").lower()
    if any(m.get("id") == model_id and m.get("type") in _VIDEO_TYPES for m in catalog):
        return True
    return "minimax" in mid or "wan" in mid or "ltx" in mid


def model_has_native_audio(model_id: str | None) -> bool:
    """Vrai si le workflow du modèle génère déjà sa propre piste audio (MiniMax H3, LTX-2.5)."""
    mid = (model_id or "").lower()
    return "minimax" in mid or "ltx" in mid


def should_weave_audio(
    is_video: bool,
    output_path: str,
    parameters: Mapping[str, Any],
    *,
    model_id: str | None = None,
    has_spoken_dialogues: bool = False,
) -> bool:
    """Ajoute la bande sonore synthétique ou TTS uniquement lorsque c'est pertinent.

    Préserve intégralement l'audio stéréo natif de MiniMax H3 (VAEDecodeAudio) tant qu'aucun
    dialogue cité explicite n'est demandé dans le prompt.
    """
    if not is_video:
        return False
    if Path(output_path).suffix.lower() not in _VIDEO_SUFFIXES:
        return False
    auto_vo = parameters.get("autoVoiceOver")
    if auto_vo is not None and not bool(auto_vo):
        return False
    return not (model_has_native_audio(model_id) and not has_spoken_dialogues)
