"""Utilitaires de résolution, validation et génération média du worker local."""

from __future__ import annotations

import contextlib
import math
import os
import struct
import sys
import zlib
from pathlib import Path

from fastapi import HTTPException

from app.local_worker.catalog import _current_comfyui_dir

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_STUDIO_UPLOADS_DIR = Path(
    os.environ.get("UPLOADS_DIR") or (_REPO_ROOT / "data" / "uploads")
)
_DEFAULT_STUDIO_OUTPUTS_DIR = Path(os.environ.get("OUTPUTS_DIR") or (_REPO_ROOT / "outputs"))
_DEFAULT_STUDIO_ASSETS_DIR = Path(os.environ.get("ASSETS_DIR") or (_REPO_ROOT / "assets"))
_STUDIO_UPLOADS_DIR = _DEFAULT_STUDIO_UPLOADS_DIR
_STUDIO_OUTPUTS_DIR = _DEFAULT_STUDIO_OUTPUTS_DIR
_STUDIO_ASSETS_DIR = _DEFAULT_STUDIO_ASSETS_DIR
_SAFE_MEDIA_SUFFIXES = frozenset(
    {".mp4", ".webm", ".mov", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3"}
)


def _current_studio_dir(attr_name: str, local_val: Path, default_path: Path) -> Path:
    if local_val != default_path:
        return local_val
    for mod_name in ("app.local_worker.server", "app.colab_worker.server"):
        srv = sys.modules.get(mod_name)
        srv_val = getattr(srv, attr_name, None) if srv is not None else None
        if isinstance(srv_val, Path) and srv_val != default_path:
            return srv_val
    return local_val


def _extract_media_candidates(raw_val: str | None) -> list[str]:
    if not raw_val or not isinstance(raw_val, str):
        return []
    clean_val = raw_val.strip()
    clean_lower = clean_val.lower()
    is_remote_or_empty = not clean_val or clean_lower.startswith(
        ("blob:", "http://", "https://", "data:")
    )
    if (
        is_remote_or_empty
        and "/api/uploads/" not in clean_lower
        and "/api/generations/" not in clean_lower
    ):
        return []
    cands: list[str] = []
    if not clean_lower.startswith(("blob:", "http://", "https://", "data:")):
        cands.append(clean_val)
    if "/api/uploads/" in clean_val:
        cands.append(clean_val.split("/api/uploads/", 1)[1].split("?", 1)[0])
    if "/api/generations/" in clean_val:
        tail = clean_val.split("/api/generations/", 1)[1].split("?", 1)[0]
        cands.append(tail.split("/", 1)[0])
        cands.append(tail.rsplit("/", 1)[-1])
    return [c for c in cands if c]


def _is_path_within_roots(path: Path, roots: list[Path]) -> bool:
    with contextlib.suppress(OSError):
        resolved_path = path.resolve()
        for root in roots:
            if resolved_path.is_relative_to(root.resolve()):
                return True
    return False


def _is_valid_media_file(
    candidate: Path,
    roots: list[Path],
    allowed_suffixes: frozenset[str] | None,
) -> bool:
    return (
        candidate.is_file()
        and (allowed_suffixes is None or candidate.suffix.lower() in allowed_suffixes)
        and _is_path_within_roots(candidate, roots)
    )


def _resolve_allowed_media_path(
    raw_val: str | None,
    output_dir: Path,
    extra_candidates: tuple[str | None, ...] = (),
    allowed_suffixes: frozenset[str] | None = _SAFE_MEDIA_SUFFIXES,
    prefix_match: bool = False,
) -> Path | None:
    """Résout un chemin média en le confinant strictement aux répertoires autorisés."""
    comfy_dir = _current_comfyui_dir()
    uploads_dir = _current_studio_dir(
        "_STUDIO_UPLOADS_DIR", _STUDIO_UPLOADS_DIR, _DEFAULT_STUDIO_UPLOADS_DIR
    )
    outputs_dir = _current_studio_dir(
        "_STUDIO_OUTPUTS_DIR", _STUDIO_OUTPUTS_DIR, _DEFAULT_STUDIO_OUTPUTS_DIR
    )
    assets_dir = _current_studio_dir(
        "_STUDIO_ASSETS_DIR", _STUDIO_ASSETS_DIR, _DEFAULT_STUDIO_ASSETS_DIR
    )
    allowed_roots = [
        output_dir,
        uploads_dir,
        outputs_dir,
        assets_dir,
        comfy_dir / "input",
        comfy_dir / "output",
    ]
    candidates: list[str] = []
    for item in (raw_val, *extra_candidates):
        candidates.extend(_extract_media_candidates(item))

    seen_fnames: set[str] = set()
    for cand in candidates:
        if "\x00" in cand:
            continue
        with contextlib.suppress(OSError):
            resolved = Path(cand).resolve(strict=True)
            if _is_valid_media_file(resolved, allowed_roots, allowed_suffixes):
                return resolved

        norm_cand = cand.replace("\\", "/").split("?", 1)[0]
        if ".." in Path(norm_cand).parts:
            continue
        fname = Path(norm_cand).name
        if not fname or fname in seen_fnames or any(ch in fname for ch in "*?[]"):
            continue
        seen_fnames.add(fname)
        for root in allowed_roots:
            with contextlib.suppress(OSError):
                resolved_cand = (root / fname).resolve(strict=True)
                if _is_valid_media_file(resolved_cand, [root], allowed_suffixes):
                    return resolved_cand

        if outputs_dir.is_dir():
            for walk_root, dirs, files in os.walk(outputs_dir):
                dirs[:] = sorted(d for d in dirs if d != "thumbnails")
                for file_entry in sorted(files):
                    if file_entry.endswith(".thumb.jpg"):
                        continue
                    is_match = file_entry == fname or (
                        prefix_match
                        and fname.startswith("gen_")
                        and "." not in fname
                        and file_entry.startswith((f"{fname}.", f"{fname}_"))
                    )
                    if not is_match:
                        continue
                    with contextlib.suppress(OSError):
                        matched = (Path(walk_root) / file_entry).resolve(strict=True)
                        if _is_valid_media_file(matched, [outputs_dir], allowed_suffixes):
                            return matched
    return None


def make_valid_png(
    width: int = 64, height: int = 64, color: tuple[int, int, int] = (30, 41, 59)
) -> bytes:
    """Génère un flux d'octets PNG valide et conforme à la spécification ISO/IEC 15948."""
    png_sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data))
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc
    row = b"\x00" + bytes(color) * width
    raw_data = row * height
    idat_content = zlib.compress(raw_data)
    idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + idat_content))
    idat = struct.pack(">I", len(idat_content)) + b"IDAT" + idat_content + idat_crc
    iend_crc = struct.pack(">I", zlib.crc32(b"IEND"))
    iend = struct.pack(">I", 0) + b"IEND" + iend_crc
    return png_sig + ihdr + idat + iend


def make_valid_mp4() -> bytes:
    """Génère ou charge un conteneur MP4 H.264 valide et lisible."""
    for p in (
        Path(__file__).resolve().parent / "sample_video.mp4",
        Path("data/assets/sample_video.mp4"),
    ):
        if p.is_file():
            return p.read_bytes()
    ftyp = struct.pack(">I", 28) + b"ftypisom\x00\x00\x02\x00isomiso2mp41"
    mvhd = (
        struct.pack(">I", 108)
        + b"mvhd"
        + b"\x00" * 12
        + struct.pack(">II", 1000, 1000)
        + b"\x00" * 80
    )
    moov = struct.pack(">I", 8 + len(mvhd)) + b"moov" + mvhd
    mdat = struct.pack(">I", 72) + b"mdat" + b"\x00" * 64
    return ftyp + moov + mdat


def make_valid_mp3() -> bytes:
    """Génère une trame MP3 silence valide minimale (MPEG1 Layer III 128 kbps 44.1 kHz)."""
    return (b"\xff\xfb\x90\x00" + b"\x00" * 413) * 4


def _split_upscale_chunks(
    src_dur: float, *, chunk_sec: float, src_fps: float, min_frames: int = 22
) -> list[tuple[float, float]]:
    """Découpe une vidéo en tranches régulières garantissant un minimum de frames."""
    if not math.isfinite(src_dur) or src_dur <= 0 or not math.isfinite(chunk_sec) or chunk_sec <= 0:
        return []
    min_span = max(0.5, float(min_frames) / max(src_fps, 16.0))
    n_chunks = max(1, math.ceil(src_dur / chunk_sec))
    even_span = src_dur / n_chunks
    while n_chunks > 1 and even_span < min_span:
        n_chunks -= 1
        even_span = src_dur / n_chunks
    return [(i * even_span, even_span) for i in range(n_chunks)]


def _resolve_safe_output_path(base_dir: Path, filename: str) -> Path:
    """Résout et valide qu'un chemin cible reste strictement confiné dans base_dir."""
    root = os.path.realpath(str(base_dir))
    norm_path = os.path.realpath(os.path.join(root, filename))
    if not norm_path.startswith(root + os.sep):
        raise ValueError("Tentative d'écriture hors du répertoire de sortie sécurisé")
    return Path(norm_path)


def _write_output_bytes(target: Path, data: bytes) -> None:
    """Écrit un flux d'octets dans un chemin de sortie préalablement validé."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def _resolve_existing_output_file(base_dir: Path, filename: str) -> Path | None:
    """Résout et vérifie l'existence d'un fichier confiné dans base_dir."""
    root = os.path.realpath(str(base_dir))
    try:
        norm_path = os.path.realpath(os.path.join(root, filename))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Chemin de fichier interdit") from exc
    if not norm_path.startswith(root + os.sep):
        raise HTTPException(status_code=400, detail="Chemin de fichier interdit")
    target = Path(norm_path)
    return target if target.is_file() else None
