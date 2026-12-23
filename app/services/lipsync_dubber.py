"""Doublage vidéo et synchronisation labiale locale (LatentSync / LivePortrait / Wav2Lip).

Prend en charge deux modes d'entrée visuelle :
1. Vidéo existante (`source_video` dans `videoRefs[0]`) + piste vocale ou synthèse TTS.
2. Portrait image (`source_image` dans `imageRefs[0]`) + piste vocale ou synthèse TTS.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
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
from app.services.prompt_sanitizer import sanitize_diffusion_prompt
from app.services.video_postprocess import (
    probe_video_info,
    run_subprocess_cancellable,
)

logger = logging.getLogger("lipsync_dubber")

_VOICE_TAG_RE = re.compile(r"@Voice\((?P<style>[a-zA-Z0-9][a-zA-Z0-9_\-]*)\)", re.IGNORECASE)
_BRACKET_META_RE = re.compile(r"\[[^\[\]]+\]")
# Le wrapper LatentSync étire la vidéo jusqu'à x1.55 (setpts) pour coller à l'audio ;
# on borne à x1.5 pour garder une marge sous cette limite et garantir l'étirement.
VOCAL_OVER_VIDEO_MAX_RATIO = 1.5
# Paramètres Wan 2.2 S2V (multiple de 4 + 1 frames @ 16 fps, plafond VRAM 10,06 s).
WAN22_S2V_FPS = 16.0
WAN22_S2V_MAX_FRAMES = 161
WAN22_S2V_TAIL_MARGIN_SEC = 0.25
WAN22_S2V_SAFE_VOCAL_SEC = (WAN22_S2V_MAX_FRAMES / WAN22_S2V_FPS) - WAN22_S2V_TAIL_MARGIN_SEC


def compute_s2v_frame_count(
    duration_sec: float,
    vocal_duration_sec: float = 0.0,
    *,
    fps: float = WAN22_S2V_FPS,
    max_frames: int = WAN22_S2V_MAX_FRAMES,
) -> int:
    """Calcule le nombre de frames Wan 2.2 S2V (4k + 1) couvrant toute la piste vocale."""
    safe_fps = float(fps) if math.isfinite(fps) and fps > 0 else WAN22_S2V_FPS
    max_grid = ((max(1, int(max_frames)) - 1) // 4) * 4 + 1
    min_grid = min(41, max_grid)
    base_dur = float(duration_sec) if math.isfinite(duration_sec) and duration_sec > 0 else 5.0
    if math.isfinite(vocal_duration_sec) and vocal_duration_sec > 0:
        effective_sec = max(base_dur, vocal_duration_sec + WAN22_S2V_TAIL_MARGIN_SEC)
    else:
        effective_sec = base_dur
    # Clamp before ceil to avoid float overflow on extreme inputs, then snap to 4k + 1.
    max_sec = max_grid / safe_fps
    clamped_sec = min(effective_sec, max_sec)
    raw_frames = math.ceil(clamped_sec * safe_fps)
    return ((max(min_grid, raw_frames) - 1 + 3) // 4) * 4 + 1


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
    info = await probe_video_info(video_path, timeout_sec=10.0)
    dur = float(info.get("duration") or 0.0)
    return dur if dur > 0.1 else default_sec


async def _trim_vocal_to_video_duration(
    audio_path: Path,
    tmp_dir: Path,
    max_sec: float,
    cancel_event: asyncio.Event | None = None,
) -> Path:
    """Borne la piste vocale à la durée de la vidéo source.

    LatentSync diffuse une frame par frame d'audio : un audio plus long que la vidéo
    (ex. 30 s sur un plan de 5 s) démultiplie les fenêtres MultiDiffusion et dépasse
    le timeout de 900 s (mesuré terrain 2026-12-19 : ~750 frames pour 30 s d'audio).
    Un audio déjà plus court que la borne est retourné tel quel (aucun ré-encodage).
    ``max_sec <= 0`` (durée vidéo inconnue) désactive la borne.
    """
    if not math.isfinite(max_sec) or max_sec <= 0:
        return audio_path
    info = await probe_video_info(audio_path, timeout_sec=10.0)
    audio_dur = float(info.get("duration") or 0.0)
    if 0.0 < audio_dur <= max_sec:
        return audio_path
    ffmpeg_bin = await asyncio.to_thread(_resolve_ffmpeg)
    out_path = tmp_dir / f"vocal_capped_{int(round(max_sec * 1000))}ms.wav"
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-i",
        str(audio_path),
        "-t",
        f"{max_sec:.3f}",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(out_path),
    ]
    rc, _stdout_b, stderr_b, reason = await run_subprocess_cancellable(
        cmd, timeout_sec=120.0, cancel_event=cancel_event
    )
    if reason == "bin_missing":
        raise RuntimeError(f"ffmpeg introuvable pour le raccourcissement Lip Sync : {ffmpeg_bin}")
    if reason == "timeout":
        raise RuntimeError("Timeout du raccourcissement de la piste vocale Lip Sync (120 s)")
    out_ok = await asyncio.to_thread(lambda: out_path.is_file() and out_path.stat().st_size > 1000)
    if rc != 0 or not out_ok:
        tail = stderr_b.decode("utf-8", errors="replace")[-300:]
        raise RuntimeError(f"Échec du raccourcissement de la piste vocale Lip Sync : {tail}")
    return out_path


async def _prepare_vocal_track(
    tmp_dir: Path,
    prompt_text: str,
    audio_source: Path | None,
    talking_style: str,
    duration_sec: float,
    *,
    require_neural: bool = False,
    voice_style_override: str | None = None,
    voice_sample_path: Path | None = None,
    cancel_event: asyncio.Event | None = None,
    vocal_cap_sec: float | None = None,
    max_vocal_sec: float | None = None,
) -> tuple[Path, str, list[dict[str, str]]]:
    """Prépare la piste vocale (fichier fourni par l'utilisateur ou synthèse vocale du prompt).

    ``vocal_cap_sec`` est la base de la borne vocale (défaut : ``duration_sec``), multipliée
    par ``VOCAL_OVER_VIDEO_MAX_RATIO``. ``max_vocal_sec`` impose une borne absolue directe
    (prioritaire sur ``vocal_cap_sec``, ex. pour Wan 2.2 S2V). Passer ``0.0`` quand la durée
    vidéo n'a pas pu être réellement mesurée (probe en échec).
    """
    dialogues = extract_lipsync_dialogues(prompt_text, talking_style=talking_style)
    if max_vocal_sec is not None:
        cap_sec = max_vocal_sec
    else:
        base_cap = duration_sec if vocal_cap_sec is None else vocal_cap_sec
        cap_sec = base_cap * VOCAL_OVER_VIDEO_MAX_RATIO
    if audio_source and await asyncio.to_thread(audio_source.is_file):
        capped = await _trim_vocal_to_video_duration(
            audio_source, tmp_dir, cap_sec, cancel_event=cancel_event
        )
        return capped, "uploaded", dialogues

    wav_path = tmp_dir / "lipsync_voice.wav"
    tts_ok = False
    if dialogues:
        full_line = " ... ".join(d["text"] for d in dialogues)
        has_voice_tag = bool(_VOICE_TAG_RE.search(prompt_text or ""))
        v_style = (
            dialogues[0].get("voiceStyle", "feminine_soft")
            if (has_voice_tag or not voice_style_override)
            else voice_style_override
        )
        tts_ok = await _try_external_tts(
            full_line,
            v_style,
            wav_path,
            voice_sample_path=voice_sample_path,
            cancel_event=cancel_event,
        )

    if not tts_ok:
        if require_neural:
            raise RuntimeError(
                "Synthèse vocale neurale impossible (aucune piste Edge-TTS/Chatterbox générée). "
                "Vérifiez la réplique ou fournissez un fichier audio."
            )
        await asyncio.to_thread(
            synthesize_ambient_and_voice_wav,
            wav_path,
            duration_sec,
            dialogues,
        )
    # Le TTS neural peut produire un audio plus long que la vidéo : même borne que
    # pour un audio fourni, sinon LatentSync dépasse son timeout (frames indexées sur l'audio).
    capped_tts = await _trim_vocal_to_video_duration(
        wav_path, tmp_dir, cap_sec, cancel_event=cancel_event
    )
    return capped_tts, "synthesized", dialogues


def _resolve_latentsync_paths() -> tuple[Path, Path, Path]:
    """Localise le dépôt LatentSync 1.6, son Python et le wrapper d'inférence."""
    repo_dir = Path(os.environ.get("LATENTSYNC_ROOT", "/home/instructeur/tools/LatentSync"))
    py_bin = repo_dir / ".venv" / "bin" / "python"
    script_path = repo_dir / "run_lipsync.py"
    return repo_dir, py_bin, script_path


async def _free_comfyui_vram(comfy_base: str = "http://127.0.0.1:8188") -> None:
    """Libère la VRAM tenue par ComfyUI avant de charger LatentSync sur le même GPU."""
    import httpx

    with contextlib.suppress(Exception):
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                f"{comfy_base}/free",
                json={"unload_models": True, "free_memory": True},
            )
        await asyncio.sleep(1.0)


async def _try_latentsync_video(
    source_video: Path,
    vocal_path: Path,
    output_video: Path,
    *,
    require_neural: bool = False,
    cancel_event: asyncio.Event | None = None,
    steps: int = 20,
    guidance_scale: float = 1.5,
) -> bool:
    """Exécute LatentSync 1.6 sur une vidéo source + piste vocale et écrit le résultat."""
    repo_dir, py_bin, script_path = _resolve_latentsync_paths()
    ckpt_path = repo_dir / "checkpoints" / "latentsync_unet.pt"
    whisper_path = repo_dir / "checkpoints" / "whisper" / "tiny.pt"

    assets_ready = await asyncio.to_thread(
        lambda: py_bin.is_file()
        and script_path.is_file()
        and ckpt_path.is_file()
        and whisper_path.is_file()
    )
    if not assets_ready:
        if require_neural:
            raise RuntimeError(
                f"LatentSync 1.6 incomplet sur {repo_dir} (venv ou checkpoints manquants)."
            )
        return False

    await _free_comfyui_vram()

    with tempfile.TemporaryDirectory(prefix="latentsync_job_") as tmp_str:
        tmp_out = Path(tmp_str) / "latentsync_out.mp4"
        cmd = [
            str(py_bin),
            str(script_path),
            "--video",
            str(source_video),
            "--audio",
            str(vocal_path),
            "--out",
            str(tmp_out),
            "--steps",
            str(steps),
            "--guidance",
            str(guidance_scale),
        ]
        vocal_info = await probe_video_info(vocal_path, timeout_sec=10.0)
        vocal_dur = float(vocal_info.get("duration") or 0.0)
        # Coût mesuré terrain : ~51 s de diffusion par seconde d'audio (5 s -> 254 s).
        # Garde 60 s/s, plancher 900 s, plafond sous le timeout orchestrateur (1200 s).
        timeout_sec = min(1150.0, max(900.0, vocal_dur * 60.0))
        try:
            rc, stdout_b, stderr_b, reason = await run_subprocess_cancellable(
                cmd, timeout_sec=timeout_sec, cancel_event=cancel_event, cwd=repo_dir
            )
        except asyncio.CancelledError as exc:
            raise asyncio.CancelledError("Tâche Lip Sync annulée par l'utilisateur") from exc
        if reason == "timeout":
            raise RuntimeError(f"Timeout LatentSync 1.6 après {timeout_sec:.0f}s")

        out_ok = await asyncio.to_thread(
            lambda: tmp_out.is_file() and tmp_out.stat().st_size > 1000
        )
        if rc != 0 or not out_ok:
            tail = (stderr_b or stdout_b).decode("utf-8", errors="replace")[-500:]
            raise RuntimeError(f"Échec LatentSync 1.6 (rc={rc}): {tail}")

        await _atomic_copy_replace(tmp_out, output_video)
        return True


async def dub_video_with_audio_or_speech(
    source_video: Path,
    output_video: Path,
    prompt_text: str,
    audio_source: Path | None = None,
    talking_style: str = "Stable",
    duration_sec: float | None = None,
    *,
    require_neural: bool = False,
    voice_style_override: str | None = None,
    voice_sample_path: Path | None = None,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Synchronise les lèvres (LatentSync 1.6) et double une vidéo avec une piste vocale."""
    if not await asyncio.to_thread(source_video.is_file):
        raise FileNotFoundError(f"Vidéo source introuvable pour Lip Sync : {source_video}")

    ffmpeg_bin = await asyncio.to_thread(_resolve_ffmpeg)
    measured_dur = duration_sec or await probe_video_duration(source_video, default_sec=0.0)
    # Probe en échec (0.0) : garder 5 s pour la synthèse/mux, mais ne PAS borner la voix
    # sur une durée inventée (sinon troncature silencieuse de la piste vocale).
    vid_dur = measured_dur if measured_dur > 0.1 else 5.0
    vocal_cap_sec = measured_dur if measured_dur > 0.1 else 0.0
    await asyncio.to_thread(output_video.parent.mkdir, parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="lipsync_dub_") as tmp_str:
        tmp_dir = Path(tmp_str)
        vocal_path, audio_origin, dialogues = await _prepare_vocal_track(
            tmp_dir=tmp_dir,
            prompt_text=prompt_text,
            audio_source=audio_source,
            talking_style=talking_style,
            duration_sec=vid_dur,
            require_neural=require_neural,
            voice_style_override=voice_style_override,
            voice_sample_path=voice_sample_path,
            cancel_event=cancel_event,
            vocal_cap_sec=vocal_cap_sec,
        )

        # Synchronisation labiale neuronale réelle via LatentSync 1.6
        if require_neural or (
            not os.environ.get("PYTEST_CURRENT_TEST")
            and await asyncio.to_thread(lambda: _resolve_latentsync_paths()[2].is_file())
        ):
            is_expressive = talking_style.strip().lower() == "expressive"
            ls_steps = 22 if is_expressive else 20
            ls_guidance = 1.8 if is_expressive else 1.6
            ls_ok = await _try_latentsync_video(
                source_video=source_video,
                vocal_path=vocal_path,
                output_video=output_video,
                require_neural=require_neural,
                cancel_event=cancel_event,
                steps=ls_steps,
                guidance_scale=ls_guidance,
            )
            if ls_ok:
                out_dur = await probe_video_duration(output_video, default_sec=vid_dur)
                return {
                    "dubbed": True,
                    "engine": "latentsync-1.6",
                    "audioSource": audio_origin,
                    "durationSec": out_dur,
                    "dialoguesCount": len(dialogues),
                }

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

        rc, _, stderr, reason = await run_subprocess_cancellable(
            cmd, timeout_sec=120.0, cancel_event=cancel_event
        )
        if reason == "timeout":
            raise RuntimeError("Timeout FFmpeg lors du doublage Lip Sync")
        mux_ok = await asyncio.to_thread(
            lambda: muxed_tmp.is_file() and muxed_tmp.stat().st_size > 0
        )
        if rc != 0 or not mux_ok:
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
        comfy_models / "audio_encoders" / "wav2vec2-chinese-base_fp16.safetensors",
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


async def _try_comfyui_wan22_s2v(
    source_image: Path,
    vocal_path: Path,
    output_video: Path,
    prompt_text: str,
    duration_sec: float,
    *,
    cancel_event: asyncio.Event | None = None,
) -> bool:
    """Anime un portrait parlant avec corps/tête expressifs via Wan 2.2 S2V 14B Q4_K_M."""
    import json

    import httpx

    comfy_dir = _resolve_comfy_dir()
    comfy_models = comfy_dir / "models"
    wf_path = comfy_dir / "_setup" / "Wan22_S2V_api.json"
    required = (
        wf_path,
        comfy_models / "diffusion_models" / "Wan2.2-S2V-14B-Q4_K_M.gguf",
        comfy_models / "audio_encoders" / "wav2vec2_large_english_fp16.safetensors",
        comfy_models / "text_encoders" / "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        comfy_models / "vae" / "wan_2.1_vae.safetensors",
    )
    if not await asyncio.to_thread(lambda: all(p.is_file() for p in required)):
        return False

    comfy_base = "http://127.0.0.1:8188"
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            r = await client.get(f"{comfy_base}/system_stats")
            if r.status_code != 200:
                return False
    except Exception:
        return False

    src_info = await probe_video_info(source_image, cancel_event=cancel_event)
    iw = int(src_info.get("width") or 0)
    ih = int(src_info.get("height") or 0)
    if ih > iw * 1.15:
        target_w, target_h = 480, 832
    elif iw > ih * 1.15:
        target_w, target_h = 832, 480
    else:
        target_w, target_h = 640, 640
    has_lora = await asyncio.to_thread(
        lambda: (
            comfy_models
            / "loras"
            / "wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors"
        ).is_file()
    )

    staged_img_path: Path | None = None
    staged_aud_path: Path | None = None
    out_created: Path | None = None
    try:
        comfy_in = comfy_dir / "input"
        await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
        run_tag = uuid.uuid4().hex[:8]
        staged_img = f"wan22_s2v_img_{run_tag}{source_image.suffix or '.png'}"
        staged_aud = f"wan22_s2v_aud_{run_tag}{vocal_path.suffix or '.wav'}"
        staged_img_path = comfy_in / staged_img
        staged_aud_path = comfy_in / staged_aud
        await asyncio.to_thread(shutil.copy2, source_image, staged_img_path)
        await asyncio.to_thread(shutil.copy2, vocal_path, staged_aud_path)

        graph = json.loads(await asyncio.to_thread(wf_path.read_text, encoding="utf-8"))
        if "7" in graph:
            graph["7"]["inputs"]["image"] = staged_img
        if "8" in graph:
            graph["8"]["inputs"]["audio"] = staged_aud
        if "10" in graph and prompt_text.strip():
            graph["10"]["inputs"]["text"] = sanitize_diffusion_prompt(prompt_text)
        frames = 81
        if "12" in graph:
            vocal_info = await probe_video_info(
                vocal_path, timeout_sec=10.0, cancel_event=cancel_event
            )
            vocal_dur = float(vocal_info.get("duration") or 0.0)
            if vocal_dur <= 0.0:
                logger.warning(
                    "Durée vocale illisible pour Wan 2.2 S2V (%s) : repli sur %.2fs",
                    vocal_path,
                    duration_sec,
                )
            frames = compute_s2v_frame_count(duration_sec, vocal_dur)
            graph["12"]["inputs"]["width"] = target_w
            graph["12"]["inputs"]["height"] = target_h
            graph["12"]["inputs"]["length"] = frames
        if not has_lora:
            if "3" in graph:
                graph["3"]["inputs"]["model"] = ["1", 0]
            graph.pop("2", None)
            if "13" in graph:
                graph["13"]["inputs"]["steps"] = 20
                graph["13"]["inputs"]["cfg"] = 6.0
        prefix = f"video/wan22_s2v_{run_tag}"
        if "16" in graph:
            graph["16"]["inputs"]["filename_prefix"] = prefix

        async with httpx.AsyncClient(timeout=30.0) as client:
            sub = await client.post(
                f"{comfy_base}/prompt",
                json={"prompt": graph, "client_id": f"jeremie-s2v-{run_tag}"},
            )
            if sub.status_code != 200:
                return False
            pid = sub.json()["prompt_id"]

        max_polls = max(280, int(frames * 3.5))
        for _ in range(max_polls):
            if cancel_event is not None and cancel_event.is_set():
                async with httpx.AsyncClient(timeout=5.0) as client:
                    with contextlib.suppress(Exception):
                        await client.post(f"{comfy_base}/interrupt")
                raise asyncio.CancelledError("Annulé par l'utilisateur")
            await asyncio.sleep(1.5)
            async with httpx.AsyncClient(timeout=10.0) as client:
                hr = await client.get(f"{comfy_base}/history/{pid}")
                hist = hr.json() if hr.status_code == 200 else {}
                if pid in hist:
                    if hist[pid].get("status", {}).get("status_str") != "success":
                        return False
                    break
        else:
            async with httpx.AsyncClient(timeout=5.0) as client:
                with contextlib.suppress(Exception):
                    await client.post(f"{comfy_base}/interrupt")
            logger.warning("Timeout Wan 2.2 S2V (%d frames) après %.0fs", frames, max_polls * 1.5)
            return False

        def _collect_output() -> Path | None:
            matches = sorted(
                (comfy_dir / "output" / "video").glob(f"wan22_s2v_{run_tag}*.mp4"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            return matches[0] if matches and matches[0].is_file() else None

        out_created = await asyncio.to_thread(_collect_output)
        if out_created is not None:
            await _atomic_copy_replace(out_created, output_video)
            return True
        return False
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Repli après tentative Wan 2.2 S2V : %s", exc)
    finally:
        for tmp_p in (staged_img_path, staged_aud_path, out_created):
            if tmp_p is not None:
                with contextlib.suppress(OSError):
                    await asyncio.to_thread(tmp_p.unlink, missing_ok=True)
    return False


async def _generate_silent_portrait_base_video(
    source_image: Path,
    output_video: Path,
    prompt_text: str,
    duration_sec: float,
    *,
    cancel_event: asyncio.Event | None = None,
) -> bool:
    """Anime un portrait fixe à bouche fermée via Wan 2.2 I2V ou LTX-2.5 I2V avant LatentSync."""
    import json

    import httpx

    from app.local_worker.catalog import _is_ltx25_ready
    from app.local_worker.graphs import configure_ltx25_graph, configure_wan22_graph

    comfy_dir = _resolve_comfy_dir()
    wf_path = comfy_dir / "_setup" / "Wan22_I2V_LightX2V_api.json"
    ltx_wf_path = comfy_dir / "_setup" / "LTX25_I2V_api.json"
    comfy_models = comfy_dir / "models"
    required = (
        wf_path,
        comfy_models / "diffusion_models" / "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
        comfy_models / "diffusion_models" / "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
    )
    use_wan22 = await asyncio.to_thread(lambda: all(p.is_file() for p in required))
    use_ltx25 = (not use_wan22) and await asyncio.to_thread(
        lambda: ltx_wf_path.is_file() and _is_ltx25_ready()
    )
    if not use_wan22 and not use_ltx25:
        return False

    comfy_base = "http://127.0.0.1:8188"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(f"{comfy_base}/system_stats")
            if r.status_code != 200:
                return False
    except Exception:
        return False

    # Détecte l'orientation réelle du portrait (9:16 / 16:9 / 1:1)
    ratio = "9:16"
    with contextlib.suppress(Exception):
        from app.services.video_postprocess import probe_video_info

        src_info = await probe_video_info(source_image, cancel_event=cancel_event)
        w = int(src_info.get("width") or 0)
        h = int(src_info.get("height") or 0)
        if w > 0 and h > 0:
            if w > h * 1.15:
                ratio = "16:9"
            elif abs(w - h) <= max(w, h) * 0.15:
                ratio = "1:1"

    comfy_in = comfy_dir / "input"
    await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
    run_tag = uuid.uuid4().hex[:8]
    staged_img_name = f"ls_portrait_{run_tag}{source_image.suffix or '.png'}"
    staged_img_path = comfy_in / staged_img_name
    await asyncio.to_thread(shutil.copy2, source_image, staged_img_path)

    prefix = f"video/ls_base_{run_tag}"
    try:
        active_wf = ltx_wf_path if use_ltx25 else wf_path
        raw_wf = await asyncio.to_thread(active_wf.read_text, encoding="utf-8")
        graph = json.loads(raw_wf)
        clean_desc = _VOICE_TAG_RE.sub("", _BRACKET_META_RE.sub("", prompt_text or "")).strip()
        motion_prompt = (
            "Subtle natural breathing, gentle micro-head nods and eye blinks while listening, "
            f"lips gently closed, calm silent mouth. {clean_desc[:180]}"
        ).strip()
        seed_val = int(uuid.uuid4().int % 900000000) + 100000
        dur_val = min(5.0, max(2.0, duration_sec))
        if use_ltx25:
            configure_ltx25_graph(
                graph,
                prompt=motion_prompt,
                seed=seed_val,
                duration_sec=dur_val,
                ratio=ratio,
                prefix=prefix,
                image_filename=staged_img_name,
                silent_lips=True,
            )
        else:
            configure_wan22_graph(
                graph,
                prompt=motion_prompt,
                start_image_filename=staged_img_name,
                seed=seed_val,
                duration_sec=dur_val,
                ratio=ratio,
                prefix=prefix,
                silent_lips=True,
            )
        async with httpx.AsyncClient(timeout=30.0) as client:
            sub = await client.post(
                f"{comfy_base}/prompt",
                json={"prompt": graph, "client_id": f"jeremie-ls-base-{run_tag}"},
            )
            if sub.status_code != 200:
                return False
            pid = sub.json()["prompt_id"]

        for _ in range(300):
            if cancel_event is not None and cancel_event.is_set():
                async with httpx.AsyncClient(timeout=5.0) as ic:
                    with contextlib.suppress(Exception):
                        await ic.post(f"{comfy_base}/interrupt")
                raise asyncio.CancelledError("Tâche annulée")
            await asyncio.sleep(1.0)
            async with httpx.AsyncClient(timeout=10.0) as client:
                hist = await client.get(f"{comfy_base}/history/{pid}")
                if hist.status_code == 200:
                    data = hist.json()
                    if pid in data:
                        if data[pid].get("status", {}).get("status_str") != "success":
                            return False
                        break
        else:
            return False

        def _collect() -> Path | None:
            matches = sorted(
                (comfy_dir / "output" / "video").glob(f"ls_base_{run_tag}*.mp4"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            return matches[0] if matches and matches[0].is_file() else None

        collected = await asyncio.to_thread(_collect)
        if collected is None:
            return False
        await _atomic_copy_replace(collected, output_video)
        return True
    finally:
        with contextlib.suppress(OSError):
            await asyncio.to_thread(staged_img_path.unlink, missing_ok=True)


async def render_portrait_lipsync_video(
    source_image: Path,
    output_video: Path,
    prompt_text: str,
    audio_source: Path | None = None,
    talking_style: str = "Stable",
    duration_sec: float = 5.0,
    *,
    require_neural: bool = False,
    prefer_infinitetalk: bool = False,
    prefer_wan_s2v: bool = False,
    prefer_longcat_avatar: bool = False,
    audio_sources: list[Path | None] | None = None,
    voice_style_override: str | None = None,
    voice_sample_path: Path | None = None,
    voice_style_overrides: list[str] | None = None,
    voice_sample_paths: list[Path | None] | None = None,
    cancel_event: asyncio.Event | None = None,
    on_progress: Any = None,
) -> dict[str, Any]:
    """Anime un portrait fixe (LongCat-Avatar 1.5, Wan 2.2 S2V, LatentSync 1.6 ou InfiniteTalk)."""
    if not await asyncio.to_thread(source_image.is_file):
        raise FileNotFoundError(f"Portrait source introuvable pour Lip Sync : {source_image}")

    ffmpeg_bin = await asyncio.to_thread(_resolve_ffmpeg)
    dur = max(1.0, min(float(duration_sec), 30.0))
    await asyncio.to_thread(output_video.parent.mkdir, parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="lipsync_portrait_") as tmp_str:
        tmp_dir = Path(tmp_str)
        if prefer_longcat_avatar:
            from app.services.longcat_avatar import (
                is_longcat_ready_and_reachable,
                prepare_longcat_vocals,
                try_comfyui_longcat_avatar,
            )

            lc_dialogues = extract_lipsync_dialogues(prompt_text, talking_style=talking_style)
            raw_sources: list[Path | None] = (
                audio_sources
                if audio_sources
                else ([audio_source] if audio_source is not None else [])
            )
            valid_diag_count = len([d for d in lc_dialogues if (d.get("text") or "").strip()][:2])
            est_multi = (
                len([s for s in raw_sources[:2] if s is not None]) >= 2
                or (not any(raw_sources[:2]) and valid_diag_count >= 2)
            )
            if require_neural and not await is_longcat_ready_and_reachable(is_multi=est_multi):
                raise RuntimeError(
                    "LongCat-Avatar-1.5 indisponible (poids manquants ou ComfyUI injoignable)."
                )
            resolved_styles = (
                voice_style_overrides
                if (voice_style_overrides and any(s.strip() for s in voice_style_overrides if s))
                else ([voice_style_override] if voice_style_override else None)
            )
            resolved_samples = (
                voice_sample_paths
                if (voice_sample_paths and any(p is not None for p in voice_sample_paths))
                else ([voice_sample_path] if voice_sample_path else None)
            )
            lc_vocals, lc_origin = await prepare_longcat_vocals(
                tmp_dir=tmp_dir,
                prompt_text=prompt_text,
                audio_sources=raw_sources,
                dialogues=lc_dialogues,
                duration_sec=dur,
                require_neural=require_neural,
                voice_styles=resolved_styles,
                voice_sample_paths=resolved_samples,
                trim_fn=_trim_vocal_to_video_duration,
                cancel_event=cancel_event,
            )
            lc_ok = await try_comfyui_longcat_avatar(
                source_image=source_image,
                vocal_paths=lc_vocals,
                output_video=output_video,
                prompt_text=prompt_text,
                duration_sec=dur,
                cancel_event=cancel_event,
                on_progress=on_progress,
            )
            if lc_ok:
                out_dur = await probe_video_duration(output_video, default_sec=dur)
                return {
                    "dubbed": True,
                    "engine": "longcat-avatar-1.5",
                    "audioSource": lc_origin,
                    "speakersCount": len(lc_vocals),
                    "durationSec": out_dur,
                    "dialoguesCount": len(lc_dialogues),
                }
            if require_neural:
                raise RuntimeError(
                    "LongCat-Avatar-1.5 indisponible ou échoué sur ComfyUI local."
                )

        vocal_path, audio_origin, dialogues = await _prepare_vocal_track(
            tmp_dir=tmp_dir,
            prompt_text=prompt_text,
            audio_source=audio_source,
            talking_style=talking_style,
            duration_sec=dur,
            require_neural=require_neural,
            voice_style_override=voice_style_override,
            voice_sample_path=voice_sample_path,
            cancel_event=cancel_event,
            max_vocal_sec=WAN22_S2V_SAFE_VOCAL_SEC if prefer_wan_s2v else None,
        )

        if prefer_wan_s2v:
            s2v_ok = await _try_comfyui_wan22_s2v(
                source_image=source_image,
                vocal_path=vocal_path,
                output_video=output_video,
                prompt_text=prompt_text,
                duration_sec=dur,
                cancel_event=cancel_event,
            )
            if s2v_ok:
                out_dur = await probe_video_duration(output_video, default_sec=dur)
                return {
                    "dubbed": True,
                    "engine": "wan2.2-s2v",
                    "audioSource": audio_origin,
                    "durationSec": out_dur,
                    "dialoguesCount": len(dialogues),
                }

        if prefer_infinitetalk:
            neural_ok = await _try_comfyui_infinitetalk(
                source_image=source_image,
                vocal_path=vocal_path,
                output_video=output_video,
                prompt_text=prompt_text,
                duration_sec=dur,
            )
            if neural_ok:
                out_dur = await probe_video_duration(output_video, default_sec=dur)
                return {
                    "dubbed": True,
                    "engine": "infinitetalk-wan2.2",
                    "audioSource": audio_origin,
                    "durationSec": out_dur,
                    "dialoguesCount": len(dialogues),
                }

        # Pipeline réel production : I2V silencieux bouche fermée -> LatentSync 1.6
        if require_neural or (
            not os.environ.get("PYTEST_CURRENT_TEST")
            and await asyncio.to_thread(lambda: _resolve_latentsync_paths()[2].is_file())
        ):
            base_mp4 = tmp_dir / "portrait_silent_base.mp4"
            base_ok = await _generate_silent_portrait_base_video(
                source_image=source_image,
                output_video=base_mp4,
                prompt_text=prompt_text,
                duration_sec=dur,
                cancel_event=cancel_event,
            )
            if base_ok:
                base_dur = await probe_video_duration(base_mp4, default_sec=min(5.0, max(2.0, dur)))
                ls_vocal = await _trim_vocal_to_video_duration(
                    vocal_path,
                    tmp_dir,
                    base_dur * VOCAL_OVER_VIDEO_MAX_RATIO,
                    cancel_event=cancel_event,
                )
                is_expressive = talking_style.strip().lower() == "expressive"
                ls_steps = 22 if is_expressive else 20
                ls_guidance = 1.8 if is_expressive else 1.6
                ls_ok = await _try_latentsync_video(
                    source_video=base_mp4,
                    vocal_path=ls_vocal,
                    output_video=output_video,
                    require_neural=require_neural,
                    cancel_event=cancel_event,
                    steps=ls_steps,
                    guidance_scale=ls_guidance,
                )
                if ls_ok:
                    out_dur = await probe_video_duration(output_video, default_sec=dur)
                    return {
                        "dubbed": True,
                        "engine": "wan2.2-latentsync-1.6",
                        "audioSource": audio_origin,
                        "durationSec": out_dur,
                        "dialoguesCount": len(dialogues),
                    }
            if not prefer_wan_s2v:
                s2v_vocal = await _trim_vocal_to_video_duration(
                    vocal_path,
                    tmp_dir,
                    WAN22_S2V_SAFE_VOCAL_SEC,
                    cancel_event=cancel_event,
                )
                s2v_ok = await _try_comfyui_wan22_s2v(
                    source_image=source_image,
                    vocal_path=s2v_vocal,
                    output_video=output_video,
                    prompt_text=prompt_text,
                    duration_sec=dur,
                    cancel_event=cancel_event,
                )
                if s2v_ok:
                    out_dur = await probe_video_duration(output_video, default_sec=dur)
                    return {
                        "dubbed": True,
                        "engine": "wan2.2-s2v",
                        "audioSource": audio_origin,
                        "durationSec": out_dur,
                        "dialoguesCount": len(dialogues),
                    }
            if require_neural:
                raise RuntimeError(
                    "Animation portrait Lip Sync neuronale impossible (Wan 2.2 / LatentSync)."
                )

        if not prefer_wan_s2v and not require_neural and not os.environ.get("PYTEST_CURRENT_TEST"):
            s2v_vocal = await _trim_vocal_to_video_duration(
                vocal_path,
                tmp_dir,
                WAN22_S2V_SAFE_VOCAL_SEC,
                cancel_event=cancel_event,
            )
            s2v_ok = await _try_comfyui_wan22_s2v(
                source_image=source_image,
                vocal_path=s2v_vocal,
                output_video=output_video,
                prompt_text=prompt_text,
                duration_sec=dur,
                cancel_event=cancel_event,
            )
            if s2v_ok:
                out_dur = await probe_video_duration(output_video, default_sec=dur)
                return {
                    "dubbed": True,
                    "engine": "wan2.2-s2v",
                    "audioSource": audio_origin,
                    "durationSec": out_dur,
                    "dialoguesCount": len(dialogues),
                }

        if (
            not prefer_infinitetalk
            and not require_neural
            and not os.environ.get("PYTEST_CURRENT_TEST")
        ):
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

        rc, _, stderr, reason = await run_subprocess_cancellable(
            cmd, timeout_sec=120.0, cancel_event=cancel_event
        )
        if reason == "timeout":
            raise RuntimeError("Timeout FFmpeg lors du rendu portrait Lip Sync")
        out_ok = await asyncio.to_thread(
            lambda: out_tmp.is_file() and out_tmp.stat().st_size > 0
        )
        if rc != 0 or not out_ok:
            err_msg = stderr.decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Échec du rendu portrait Lip Sync : {err_msg}")

        await _atomic_copy_replace(out_tmp, output_video)

    return {
        "dubbed": True,
        "audioSource": audio_origin,
        "durationSec": dur,
        "dialoguesCount": len(dialogues),
    }
