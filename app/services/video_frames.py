"""Extraction d'images d'ancrage et miniatures JPEG depuis une vidéo via ffmpeg."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import uuid
from pathlib import Path

from app.services.video_postprocess import resolve_ffmpeg_bin

logger = logging.getLogger(__name__)

# Un décalage trop court (-0.1 s) ne produit parfois aucune image selon le GOP du clip :
# on élargit progressivement la fenêtre de recherche depuis la fin.
_SEEK_OFFSETS = ("-0.1", "-0.3", "-0.5", "-1")


_FFMPEG_FRAME_TIMEOUT_SEC = 15.0


def _ffmpeg_bin() -> str:
    return resolve_ffmpeg_bin()


async def _communicate_with_timeout(
    proc: asyncio.subprocess.Process,
    timeout_sec: float = _FFMPEG_FRAME_TIMEOUT_SEC,
) -> tuple[bytes, bytes]:
    """Attend la fin de `proc.communicate()` avec arrêt forcé sur timeout/annulation."""
    try:
        return await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except (asyncio.TimeoutError, TimeoutError, asyncio.CancelledError):
        kill_fn = getattr(proc, "kill", None)
        wait_fn = getattr(proc, "wait", None)
        if callable(kill_fn):
            with contextlib.suppress(ProcessLookupError, OSError):
                kill_fn()
        if callable(wait_fn):
            with contextlib.suppress(Exception):
                await wait_fn()
        raise


async def extract_video_thumbnail(
    video_path: Path,
    output_jpg: Path,
    width: int = 640,
) -> bool:
    """Extrait la 1ʳᵉ frame représentative d'une vidéo vers un JPEG atomique.

    Retourne False sans lever d'exception si ffmpeg échoue ou est indisponible.
    """
    if not await asyncio.to_thread(video_path.is_file):
        return False

    clamped_w = max(64, int(width))
    await asyncio.to_thread(output_jpg.parent.mkdir, parents=True, exist_ok=True)
    tmp_jpg = output_jpg.with_name(f"{output_jpg.stem}.{uuid.uuid4().hex[:8]}.tmp.jpg")

    try:
        proc = await asyncio.create_subprocess_exec(
            _ffmpeg_bin(),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"scale='min({clamped_w},iw)':-2",
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(tmp_jpg),
            "-y",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await _communicate_with_timeout(proc)
        produced = await asyncio.to_thread(
            lambda: tmp_jpg.is_file() and tmp_jpg.stat().st_size > 0
        )
        if proc.returncode == 0 and produced:
            await asyncio.to_thread(os.replace, tmp_jpg, output_jpg)
            return True
        err_msg = stderr.decode("utf-8", errors="ignore").strip()
        logger.warning(
            "Échec extraction miniature vidéo (%s, rc=%s) : %s",
            video_path,
            proc.returncode,
            err_msg,
        )
        return False
    except (OSError, asyncio.TimeoutError, TimeoutError) as exc:
        logger.warning("Erreur extraction miniature vidéo (%s) : %s", video_path, exc)
        return False
    finally:
        with contextlib.suppress(OSError):
            await asyncio.to_thread(tmp_jpg.unlink, missing_ok=True)


async def extract_last_frame(video_path: Path, output_png: Path) -> None:
    """Écrit la dernière image de `video_path` dans `output_png` (PNG).

    Lève RuntimeError si aucun décalage ne produit d'image.
    """
    last_err = ""
    for offset in _SEEK_OFFSETS:
        await asyncio.to_thread(output_png.unlink, missing_ok=True)
        proc = await asyncio.create_subprocess_exec(
            _ffmpeg_bin(), "-nostdin", "-v", "error", "-sseof", offset, "-i", str(video_path),
            "-update", "1", "-q:v", "2", str(output_png), "-y",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await _communicate_with_timeout(proc)
        except (asyncio.TimeoutError, TimeoutError):
            last_err = f"Timeout ffmpeg (-sseof {offset})"
            continue
        produced = await asyncio.to_thread(
            lambda: output_png.is_file() and output_png.stat().st_size > 0
        )
        if proc.returncode == 0 and produced:
            return
        last_err = stderr.decode("utf-8", errors="ignore")
    raise RuntimeError(f"Échec extraction dernière frame via ffmpeg: {last_err}")
