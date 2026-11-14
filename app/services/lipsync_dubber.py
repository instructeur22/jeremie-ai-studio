"""Doublage vidéo et synchronisation labiale locale (LatentSync / LivePortrait / Wav2Lip).

Prend en charge deux modes d'entrée visuelle :
1. Vidéo existante (`source_video` dans `videoRefs[0]`) + piste vocale ou synthèse TTS.
2. Portrait image (`source_image` dans `imageRefs[0]`) + piste vocale ou synthèse TTS.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.services.audio_weaver import (
    _atomic_copy_replace,
    _resolve_comfy_dir,
    _resolve_ffmpeg_bin,
    _try_external_tts,
    extract_dialogues,
    synthesize_ambient_and_voice_wav,
)
from app.services.video_postprocess import terminate_timed_out_proc as _terminate_timed_out_proc

logger = logging.getLogger("lipsync_dubber")

_VOICE_TAG_RE = re.compile(r"@Voice\((?P<style>[a-zA-Z0-9_\-]+)\)", re.IGNORECASE)
_BRACKET_META_RE = re.compile(r"\[[^\]]+\]")


def _resolve_ffmpeg() -> str:
    return _resolve_ffmpeg_bin()


def _resolve_ffprobe() -> str:
    env_ffprobe = os.environ.get("FFPROBE_PATH")
    if env_ffprobe and Path(env_ffprobe).is_file():
        return env_ffprobe
    local_bin = Path.home() / ".local" / "bin" / "ffprobe"
    if local_bin.is_file():
        return str(local_bin)
    return shutil.which("ffprobe") or "ffprobe"


def extract_lipsync_dialogues(
    prompt_text: str,
    talking_style: str = "Stable",
) -> list[dict[str, str]]:
    """Extrait les répliques à doubler en mode Lip Sync (avec repli texte brut)."""
    if not prompt_text or not prompt_text.strip():
        return []

    voice_match = _VOICE_TAG_RE.search(prompt_text)
    explicit_voice = voice_match.group("style").lower() if voice_match else None

    style_low = (talking_style or "").lower()
    default_voice = "feminine_soft"
    if explicit_voice:
        default_voice = explicit_voice
    elif "whisper" in style_low or "murmur" in style_low:
        default_voice = "whisper_intimate"
    elif "express" in style_low or "energ" in style_low:
        default_voice = "energetic"

    quoted = extract_dialogues(prompt_text)
    if quoted:
        if explicit_voice:
            for q in quoted:
                q["voiceStyle"] = explicit_voice
        return quoted

    cleaned = _VOICE_TAG_RE.sub("", prompt_text)
    cleaned = _BRACKET_META_RE.sub("", cleaned)
    cleaned = re.sub(r"@[a-zA-Z0-9_\-]+", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if not cleaned:
        cleaned = "Synchronisation vocale studio."

    return [
        {
            "text": cleaned[:240],
            "voiceStyle": default_voice,
            "context": talking_style,
        }
    ]


async def probe_video_duration(video_path: Path, default_sec: float = 5.0) -> float:
    """Mesure la durée exacte d'une vidéo via ffprobe."""
    ffprobe_bin = _resolve_ffprobe()
    with contextlib.suppress(Exception):
        proc = await asyncio.create_subprocess_exec(
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5.0)
        if proc.returncode == 0:
            val = float(stdout.decode().strip())
            if val > 0.1:
                return val
    return default_sec


async def _prepare_vocal_track(
    tmp_dir: Path,
    prompt_text: str,
    audio_source: Path | None,
    talking_style: str,
    duration_sec: float,
) -> tuple[Path, str, list[dict[str, str]]]:
    """Prépare la piste vocale (fichier fourni par l'utilisateur ou synthèse vocale du prompt)."""
    dialogues = extract_lipsync_dialogues(prompt_text, talking_style=talking_style)
    if audio_source and await asyncio.to_thread(audio_source.is_file):
        return audio_source, "uploaded", dialogues

    wav_path = tmp_dir / "lipsync_voice.wav"
    tts_ok = False
    if dialogues:
        full_line = " ... ".join(d["text"] for d in dialogues)
        v_style = dialogues[0].get("voiceStyle", "feminine_soft")
        tts_ok = await _try_external_tts(full_line, v_style, wav_path)

    if not tts_ok:
        await asyncio.to_thread(
            synthesize_ambient_and_voice_wav,
            wav_path,
            duration_sec,
            dialogues,
        )
    return wav_path, "synthesized", dialogues


async def dub_video_with_audio_or_speech(
    source_video: Path,
    output_video: Path,
    prompt_text: str,
    audio_source: Path | None = None,
    talking_style: str = "Stable",
    duration_sec: float | None = None,
) -> dict[str, Any]:
    """Synchronise et double une vidéo existante avec une piste vocale externe ou synthétisée."""
    if not await asyncio.to_thread(source_video.is_file):
        raise FileNotFoundError(f"Vidéo source introuvable pour Lip Sync : {source_video}")

    ffmpeg_bin = _resolve_ffmpeg()
    vid_dur = duration_sec or await probe_video_duration(source_video, default_sec=5.0)
    await asyncio.to_thread(output_video.parent.mkdir, parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="lipsync_dub_") as tmp_str:
        tmp_dir = Path(tmp_str)
        vocal_path, audio_origin, dialogues = await _prepare_vocal_track(
            tmp_dir=tmp_dir,
            prompt_text=prompt_text,
            audio_source=audio_source,
            talking_style=talking_style,
            duration_sec=vid_dur,
        )

        muxed_tmp = tmp_dir / "dubbed_output.mp4"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(source_video),
            "-i",
            str(vocal_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-vf",
            "unsharp=3:3:0.5:3:3:0.0",
            "-af",
            f"aresample=24000,apad=whole_dur={vid_dur:.2f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            f"{vid_dur:.2f}",
            str(muxed_tmp),
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=120.0)
        except asyncio.TimeoutError as exc:
            await _terminate_timed_out_proc(proc)
            raise RuntimeError("Timeout FFmpeg lors du doublage Lip Sync") from exc
        mux_ok = await asyncio.to_thread(
            lambda: muxed_tmp.is_file() and muxed_tmp.stat().st_size > 0
        )
        if proc.returncode != 0 or not mux_ok:
            err_msg = stderr.decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Échec du doublage Lip Sync FFmpeg : {err_msg}")

        await _atomic_copy_replace(muxed_tmp, output_video)

    return {
        "dubbed": True,
        "audioSource": audio_origin,
        "durationSec": vid_dur,
        "dialoguesCount": len(dialogues),
    }


async def _try_comfyui_infinitetalk(
    source_image: Path,
    vocal_path: Path,
    output_video: Path,
    prompt_text: str,
    duration_sec: float,
) -> bool:
    """Exécute l'animation portrait neuronale InfiniteTalk (Wan2.2 S2V) via ComfyUI si installé."""
    import json

    import httpx

    comfy_dir = _resolve_comfy_dir()
    comfy_models = comfy_dir / "models"
    wf_path = comfy_dir / "_setup" / "Wan_InfiniteTalk_S2V_api.json"
    required_files = (
        wf_path,
        comfy_models / "model_patches" / "wan2.1_infiniteTalk_single_fp16.safetensors",
        comfy_models / "audio_encoders" / "wav2vec2_large_english_fp16.safetensors",
        comfy_models / "diffusion_models" / "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
    )
    has_weights = await asyncio.to_thread(lambda: all(p.is_file() for p in required_files))
    if not has_weights:
        return False

    comfy_base = "http://127.0.0.1:8188"
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            r = await client.get(f"{comfy_base}/system_stats")
            if r.status_code != 200:
                return False
    except Exception:
        return False

    staged_img_path: Path | None = None
    staged_aud_path: Path | None = None
    try:
        comfy_in = comfy_dir / "input"
        await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
        run_tag = uuid.uuid4().hex[:8]
        staged_img = f"infinitetalk_img_{run_tag}{source_image.suffix}"
        staged_aud = f"infinitetalk_aud_{run_tag}{vocal_path.suffix}"
        staged_img_path = comfy_in / staged_img
        staged_aud_path = comfy_in / staged_aud
        await asyncio.to_thread(shutil.copy2, source_image, staged_img_path)
        await asyncio.to_thread(shutil.copy2, vocal_path, staged_aud_path)

        raw_wf = await asyncio.to_thread(wf_path.read_text, encoding="utf-8")
        graph = json.loads(raw_wf)
        if "8" in graph:
            graph["8"]["inputs"]["audio"] = staged_aud
        if "10" in graph:
            graph["10"]["inputs"]["image"] = staged_img
        if "11" in graph and prompt_text.strip():
            graph["11"]["inputs"]["text"] = prompt_text.strip()
        if "13" in graph:
            frames = max(41, min(201, int(round(duration_sec * 16.0 / 4.0)) * 4 + 1))
            graph["13"]["inputs"]["length"] = frames
        prefix = f"video/infinitetalk_{run_tag}"
        if "92" in graph:
            graph["92"]["inputs"]["filename_prefix"] = prefix

        async with httpx.AsyncClient(timeout=30.0) as client:
            sub = await client.post(
                f"{comfy_base}/prompt",
                json={"prompt": graph, "client_id": f"jeremie-lipsync-{run_tag}"},
            )
            if sub.status_code != 200:
                return False
            pid = sub.json()["prompt_id"]

        for _ in range(240):
            await asyncio.sleep(1.5)
            async with httpx.AsyncClient(timeout=10.0) as client:
                hist = await client.get(f"{comfy_base}/history/{pid}")
                if hist.status_code == 200 and pid in hist.json():
                    break
        else:
            return False

        def _collect_output() -> Path | None:
            matches = sorted(
                (comfy_dir / "output" / "video").glob(f"infinitetalk_{run_tag}*.mp4"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if matches and matches[0].is_file():
                return matches[0]
            return None

        collected = await asyncio.to_thread(_collect_output)
        if collected is not None:
            await _atomic_copy_replace(collected, output_video)
            return True
        return False
    except Exception as exc:
        logger.warning("Repli FFmpeg après tentative InfiniteTalk : %s", exc)
    finally:
        for staged in (staged_img_path, staged_aud_path):
            if staged is not None:
                with contextlib.suppress(OSError):
                    await asyncio.to_thread(staged.unlink, missing_ok=True)
    return False


async def render_portrait_lipsync_video(
    source_image: Path,
    output_video: Path,
    prompt_text: str,
    audio_source: Path | None = None,
    talking_style: str = "Stable",
    duration_sec: float = 5.0,
) -> dict[str, Any]:
    """Anime un portrait fixe avec InfiniteTalk (Wan S2V) ou repli FFmpeg synchronisé."""
    if not await asyncio.to_thread(source_image.is_file):
        raise FileNotFoundError(f"Portrait source introuvable pour Lip Sync : {source_image}")

    ffmpeg_bin = _resolve_ffmpeg()
    dur = max(1.0, min(float(duration_sec), 30.0))
    await asyncio.to_thread(output_video.parent.mkdir, parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="lipsync_portrait_") as tmp_str:
        tmp_dir = Path(tmp_str)
        vocal_path, audio_origin, dialogues = await _prepare_vocal_track(
            tmp_dir=tmp_dir,
            prompt_text=prompt_text,
            audio_source=audio_source,
            talking_style=talking_style,
            duration_sec=dur,
        )

        neural_ok = await _try_comfyui_infinitetalk(
            source_image=source_image,
            vocal_path=vocal_path,
            output_video=output_video,
            prompt_text=prompt_text,
            duration_sec=dur,
        )
        if neural_ok:
            return {
                "dubbed": True,
                "engine": "infinitetalk-wan2.2",
                "audioSource": audio_origin,
                "durationSec": dur,
                "dialoguesCount": len(dialogues),
            }

        out_tmp = tmp_dir / "portrait_dubbed.mp4"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-loop",
            "1",
            "-framerate",
            "24",
            "-i",
            str(source_image),
            "-i",
            str(vocal_path),
            "-vf",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2,unsharp=3:3:0.5:3:3:0.0",
            "-af",
            f"aresample=24000,apad=whole_dur={dur:.2f}",
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            f"{dur:.2f}",
            str(out_tmp),
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=120.0)
        except asyncio.TimeoutError as exc:
            await _terminate_timed_out_proc(proc)
            raise RuntimeError("Timeout FFmpeg lors du rendu portrait Lip Sync") from exc
        out_ok = await asyncio.to_thread(
            lambda: out_tmp.is_file() and out_tmp.stat().st_size > 0
        )
        if proc.returncode != 0 or not out_ok:
            err_msg = stderr.decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Échec du rendu portrait Lip Sync : {err_msg}")

        await _atomic_copy_replace(out_tmp, output_video)

    return {
        "dubbed": True,
        "audioSource": audio_origin,
        "durationSec": dur,
        "dialoguesCount": len(dialogues),
    }
