"""Post-traitement vidéo FFmpeg : sondage de flux, interpolation optique FPS et concaténation."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import shutil
import tempfile
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

logger = logging.getLogger("video_postprocess")


def resolve_ffmpeg_bin() -> str:
    """Résout le binaire `ffmpeg` portable sans dépendre du PATH système."""
    env_ffmpeg = os.environ.get("FFMPEG_PATH")
    if env_ffmpeg and Path(env_ffmpeg).is_file():
        return env_ffmpeg
    local_bin = Path.home() / ".local" / "bin" / "ffmpeg"
    if local_bin.is_file():
        return str(local_bin)
    return shutil.which("ffmpeg") or "ffmpeg"


def resolve_ffprobe_bin() -> str:
    """Résout le binaire `ffprobe` portable sans dépendre du PATH système."""
    env_ffprobe = os.environ.get("FFPROBE_PATH")
    if env_ffprobe and Path(env_ffprobe).is_file():
        return env_ffprobe
    local_bin = Path.home() / ".local" / "bin" / "ffprobe"
    if local_bin.is_file():
        return str(local_bin)
    return shutil.which("ffprobe") or "ffprobe"


async def terminate_timed_out_proc(proc: asyncio.subprocess.Process) -> None:
    """Interrompt proprement un sous-processus FFmpeg ayant dépassé son délai."""
    with contextlib.suppress(ProcessLookupError):
        proc.kill()
    with contextlib.suppress(Exception):
        await proc.wait()


async def run_subprocess_cancellable(
    cmd: list[str],
    *,
    timeout_sec: float,
    cancel_event: asyncio.Event | None = None,
) -> tuple[int | None, bytes, bytes, str | None]:
    """Exécute un sous-processus avec timeout strict et annulation coopérative."""
    if cancel_event is not None and cancel_event.is_set():
        raise asyncio.CancelledError

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        return None, b"", b"", "bin_missing"

    comm_task = asyncio.create_task(proc.communicate())
    cancel_task: asyncio.Task[bool] | None = (
        asyncio.create_task(cancel_event.wait()) if cancel_event is not None else None
    )
    waitables: set[asyncio.Task[Any]] = {comm_task}
    if cancel_task is not None:
        waitables.add(cancel_task)

    try:
        done, _ = await asyncio.wait(
            waitables,
            timeout=timeout_sec,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cancel_task

        if not done:
            comm_task.cancel()
            await terminate_timed_out_proc(proc)
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await comm_task
            return None, b"", b"", "timeout"

        if cancel_task is not None and cancel_task in done:
            if not comm_task.done():
                comm_task.cancel()
            await terminate_timed_out_proc(proc)
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await comm_task
            raise asyncio.CancelledError

        stdout, stderr = await comm_task
        return proc.returncode, stdout, stderr, None
    except asyncio.CancelledError:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cancel_task
        if not comm_task.done():
            comm_task.cancel()
        await terminate_timed_out_proc(proc)
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await comm_task
        raise


async def atomic_copy_replace(src: Path, dst: Path) -> None:
    """Remplace atomiquement `dst` par le contenu de `src` sur le même système de fichiers."""
    await asyncio.to_thread(dst.parent.mkdir, parents=True, exist_ok=True)
    tmp_dst = dst.parent / f".{dst.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        await asyncio.to_thread(shutil.copy2, src, tmp_dst)
        await asyncio.to_thread(os.replace, tmp_dst, dst)
    except Exception:
        await asyncio.to_thread(tmp_dst.unlink, missing_ok=True)
        raise


def parse_frame_rate(
    raw_value: Any,
    *,
    default_fps: int = 48,
    max_fps: int = 60,
) -> int | None:
    """Convertit un paramètre `frameRate` en fréquence cible (ou None si désactivé)."""
    if raw_value is None:
        return default_fps
    if isinstance(raw_value, bool):
        return default_fps

    if isinstance(raw_value, str):
        cleaned = raw_value.strip().lower()
        if not cleaned:
            return default_fps
        if cleaned in {
            "same as source",
            "source",
            "native",
            "off",
            "none",
            "disabled",
            "0",
            "0fps",
        }:
            return None
        numeric_str = cleaned.removesuffix("fps").strip()
        try:
            parsed = float(numeric_str)
        except ValueError:
            return default_fps
    elif isinstance(raw_value, (int, float)):
        parsed = float(raw_value)
    else:
        return default_fps

    if not math.isfinite(parsed):
        return default_fps
    if parsed <= 0:
        return None
    return max(1, min(max_fps, int(round(parsed))))


def resolve_target_fps(
    parameters: Mapping[str, Any] | None,
    *,
    default_fps: int = 48,
    max_fps: int = 60,
) -> int | None:
    """Résout le FPS d'interpolation cible à partir de `parameters.frameRate`."""
    raw = parameters.get("frameRate") if isinstance(parameters, Mapping) else None
    return parse_frame_rate(raw, default_fps=default_fps, max_fps=max_fps)


def _parse_rate_fraction(rate_str: str | None) -> float:
    if not rate_str or "/" not in rate_str:
        try:
            val = float(rate_str or 0.0)
            return val if math.isfinite(val) else 0.0
        except ValueError:
            return 0.0
    num_s, den_s = rate_str.split("/", 1)
    try:
        num = float(num_s)
        den = float(den_s)
    except ValueError:
        return 0.0
    if den <= 0 or not math.isfinite(num / den):
        return 0.0
    return num / den


async def probe_video_info(
    video_path: Path,
    *,
    timeout_sec: float = 20.0,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Lit les métadonnées vidéo/audio réelles via `ffprobe` (repli sûr si illisible)."""
    default_info: dict[str, Any] = {
        "fps": 0.0,
        "duration": 0.0,
        "nb_frames": 0,
        "has_audio": False,
    }
    if not await asyncio.to_thread(lambda: video_path.is_file() and video_path.stat().st_size > 0):
        return default_info

    ffprobe_bin = await asyncio.to_thread(resolve_ffprobe_bin)
    rc, stdout, _, reason = await run_subprocess_cancellable(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(video_path),
        ],
        timeout_sec=timeout_sec,
        cancel_event=cancel_event,
    )
    if reason or rc != 0:
        return default_info

    try:
        data = json.loads(stdout.decode("utf-8", errors="ignore"))
    except json.JSONDecodeError:
        return default_info

    streams = data.get("streams") or []
    fps = 0.0
    duration = 0.0
    nb_frames = 0
    has_audio = False

    for st in streams:
        ctype = st.get("codec_type")
        if ctype == "video":
            if fps <= 0:
                fps = _parse_rate_fraction(st.get("avg_frame_rate")) or _parse_rate_fraction(
                    st.get("r_frame_rate")
                )
            if duration <= 0:
                with contextlib.suppress(TypeError, ValueError):
                    parsed_dur = float(st.get("duration") or 0.0)
                    if math.isfinite(parsed_dur) and parsed_dur > 0:
                        duration = parsed_dur
            if nb_frames <= 0:
                with contextlib.suppress(TypeError, ValueError):
                    parsed_frames = int(st.get("nb_frames") or 0)
                    if parsed_frames > 0:
                        nb_frames = parsed_frames
        elif ctype == "audio":
            has_audio = True

    if duration <= 0:
        fmt = data.get("format")
        if isinstance(fmt, dict):
            with contextlib.suppress(TypeError, ValueError):
                fmt_dur = float(fmt.get("duration") or 0.0)
                if math.isfinite(fmt_dur) and fmt_dur > 0:
                    duration = fmt_dur

    return {
        "fps": fps,
        "duration": duration,
        "nb_frames": nb_frames,
        "has_audio": has_audio,
    }


async def interpolate_video_fps_ffmpeg(
    video_path: Path,
    target_fps: int | None = 48,
    *,
    timeout_sec: float = 180.0,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Lisse la fluidité d'un clip MP4 par interpolation optique FFmpeg `minterpolate`."""
    if target_fps is None or target_fps <= 0:
        return {"interpolated": False, "targetFps": target_fps, "reason": "disabled"}

    info = await probe_video_info(video_path, cancel_event=cancel_event)
    if info["fps"] <= 0 and info["nb_frames"] <= 0 and info["duration"] <= 0:
        return {"interpolated": False, "targetFps": target_fps, "reason": "unreadable_source"}

    if info["fps"] > 0 and info["fps"] >= (target_fps - 0.5):
        return {
            "interpolated": False,
            "targetFps": target_fps,
            "reason": "already_at_or_above_target",
        }

    ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)
    filter_expr = (
        f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    )

    with tempfile.TemporaryDirectory(prefix="video_interp_") as tmp_dir:
        out_mp4 = Path(tmp_dir) / "interpolated.mp4"
        cmd = [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            filter_expr,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        rc, _, stderr, reason = await run_subprocess_cancellable(
            cmd,
            timeout_sec=timeout_sec,
            cancel_event=cancel_event,
        )
        if reason == "bin_missing":
            return {"interpolated": False, "targetFps": target_fps, "reason": "ffmpeg_missing"}
        if reason == "timeout":
            logger.warning("Timeout FFmpeg interpolation %dfps sur %s", target_fps, video_path)
            return {"interpolated": False, "targetFps": target_fps, "reason": "timeout"}

        ok = await asyncio.to_thread(lambda: out_mp4.is_file() and out_mp4.stat().st_size > 500)
        if rc == 0 and ok:
            await atomic_copy_replace(out_mp4, video_path)
            return {
                "interpolated": True,
                "targetFps": target_fps,
                "sourceFps": info["fps"],
            }

        logger.warning(
            "Interpolation %dfps ignorée sur %s : %s",
            target_fps,
            video_path,
            stderr.decode("utf-8", errors="ignore")[:240],
        )
        return {"interpolated": False, "targetFps": target_fps, "reason": "ffmpeg_error"}


async def concat_video_segments_ffmpeg(
    segment_paths: list[Path],
    output_path: Path,
    *,
    timeout_sec: float = 180.0,
    cancel_event: asyncio.Event | None = None,
) -> bool:
    """Assemble bout à bout plusieurs segments MP4 via FFmpeg concat demuxer."""
    valid_segments = await asyncio.to_thread(
        lambda: [p.resolve() for p in segment_paths if p.is_file()]
    )
    if not valid_segments:
        return False
    if len(valid_segments) == 1:
        await atomic_copy_replace(valid_segments[0], output_path)
        return True

    ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)
    with tempfile.TemporaryDirectory(prefix="video_concat_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        list_file = tmp_path / "concat_list.txt"
        lines: list[str] = []
        for seg in valid_segments:
            escaped = str(seg).replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
        await asyncio.to_thread(list_file.write_text, "\n".join(lines) + "\n", encoding="utf-8")

        out_mp4 = tmp_path / "concat_output.mp4"
        for mode_args in (
            ["-c", "copy", "-movflags", "+faststart"],
            [
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
            ],
        ):
            await asyncio.to_thread(out_mp4.unlink, missing_ok=True)
            cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                *mode_args,
                str(out_mp4),
            ]
            rc, _, stderr, reason = await run_subprocess_cancellable(
                cmd,
                timeout_sec=timeout_sec,
                cancel_event=cancel_event,
            )
            if reason in {"bin_missing", "timeout"}:
                logger.warning("Échec concat FFmpeg : %s", reason)
                return False

            ok = await asyncio.to_thread(
                lambda: out_mp4.is_file() and out_mp4.stat().st_size > 500
            )
            if rc == 0 and ok:
                await atomic_copy_replace(out_mp4, output_path)
                return True
            logger.debug(
                "Repli concat réencodé après erreur stream copy : %s",
                stderr.decode("utf-8", errors="ignore")[:200],
            )
    return False
