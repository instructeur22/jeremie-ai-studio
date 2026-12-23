"""Support LongCat-Avatar-1.5 (1 ou 2 orateurs avec masques gauche/droite)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
import struct
import uuid
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.local_worker.graphs import compute_longcat_frame_count, configure_longcat_avatar_graph
from app.services.audio_weaver import _atomic_copy_replace, _resolve_comfy_dir, _try_external_tts
from app.services.video_postprocess import probe_video_info

logger = logging.getLogger("longcat_avatar")

LONGCAT_FPS = 25.0
LONGCAT_MAX_FRAMES = 201
LONGCAT_TAIL_MARGIN_SEC = 0.2
LONGCAT_SAFE_VOCAL_SEC = (LONGCAT_MAX_FRAMES / LONGCAT_FPS) - LONGCAT_TAIL_MARGIN_SEC
LONGCAT_DEFAULT_BLOCKS_TO_SWAP = 30
ProgressFn = Callable[[int, str], None]


def resolve_longcat_dimensions(width: int, height: int) -> tuple[int, int]:
    """Retourne les dimensions LongCat (480x832, 832x480 ou 640x640) selon le ratio."""
    if height > width * 1.15:
        return 480, 832
    if width > height * 1.15:
        return 832, 480
    return 640, 640


def _write_split_mask_png(
    path: Path, width: int, height: int, split_x: int, *, fill_left: bool
) -> None:
    """Écrit un PNG RGB 8-bit (filtre 0) pure stdlib sans dépendance Pillow."""

    def _chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    left_rgb = b"\xff\xff\xff" if fill_left else b"\x00\x00\x00"
    right_rgb = b"\x00\x00\x00" if fill_left else b"\xff\xff\xff"
    row = b"\x00" + (left_rgb * split_x) + (right_rgb * (width - split_x))
    raw = row * height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, level=6))
        + _chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes)


def create_speaker_split_masks(
    width: int,
    height: int,
    left_mask_path: Path,
    right_mask_path: Path,
    *,
    split_ratio: float = 0.5,
) -> tuple[Path, Path]:
    """Génère deux masques binaires RGB (gauche/droite) pour la séparation 2 orateurs."""
    w = max(16, int(width))
    h = max(16, int(height))
    ratio = max(0.2, min(0.8, float(split_ratio)))
    split_x = max(1, min(w - 1, int(round(w * ratio))))

    _write_split_mask_png(left_mask_path, w, h, split_x, fill_left=True)
    _write_split_mask_png(right_mask_path, w, h, split_x, fill_left=False)
    return left_mask_path, right_mask_path


def _longcat_required_files(comfy_dir: Path, *, is_multi: bool) -> tuple[Path, ...]:
    comfy_models = comfy_dir / "models"
    wf_name = "LongCatAvatar15_Multi_api.json" if is_multi else "LongCatAvatar15_Single_api.json"
    return (
        comfy_dir / "_setup" / wf_name,
        comfy_models / "diffusion_models" / "LongCat-Avatar-15_comfy-Q4_K_M.gguf",
        comfy_models / "loras" / "longcat-avatar-1.5-dmd_lora_comfy.safetensors",
        comfy_models / "audio_encoders" / "whisper-large-v3.safetensors",
        comfy_models / "text_encoders" / "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        comfy_models / "vae" / "wan_2.1_vae.safetensors",
    )


async def is_longcat_ready_and_reachable(*, is_multi: bool = True) -> bool:
    """Vérifie avant TTS que les poids LongCat-1.5 existent et que ComfyUI répond."""
    import httpx

    comfy_dir = _resolve_comfy_dir()
    required = _longcat_required_files(comfy_dir, is_multi=is_multi)
    if not await asyncio.to_thread(lambda: all(p.is_file() for p in required)):
        return False
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            r = await client.get("http://127.0.0.1:8188/system_stats")
            return r.status_code == 200
    except Exception:
        return False


def _compute_two_speaker_caps(dur1: float, dur2: float, total_budget: float) -> tuple[float, float]:
    """Préserve les durées naturelles tant que la somme tient dans le budget GPU."""
    if dur1 <= 0.0 and dur2 <= 0.0:
        half = total_budget / 2.0
        return half, half
    if dur1 > 0.0 and dur2 > 0.0 and (dur1 + dur2) <= total_budget:
        return dur1, dur2
    half = total_budget / 2.0
    if 0.0 < dur1 <= half:
        return dur1, max(1.0, total_budget - dur1)
    if 0.0 < dur2 <= half:
        return max(1.0, total_budget - dur2), dur2
    return half, half


async def _trim_tracks_to_budget(
    tracks: list[Path],
    tmp_dir: Path,
    trim_fn: Any,
    *,
    cancel_event: asyncio.Event | None = None,
) -> list[Path]:
    """Applique le budget total `LONGCAT_SAFE_VOCAL_SEC` sans collision de fichiers."""
    if len(tracks) == 1:
        track_dir = tmp_dir / "speaker_1"
        await asyncio.to_thread(track_dir.mkdir, parents=True, exist_ok=True)
        return [
            await trim_fn(
                tracks[0], track_dir, LONGCAT_SAFE_VOCAL_SEC, cancel_event=cancel_event
            )
        ]

    durs: list[float] = []
    for p in tracks[:2]:
        info = await probe_video_info(p, timeout_sec=10.0, cancel_event=cancel_event)
        d = float(info.get("duration") or 0.0)
        if d <= 0.0:
            logger.warning("Durée audio illisible pour LongCat-1.5 (%s)", p)
        durs.append(d)
    cap1, cap2 = _compute_two_speaker_caps(durs[0], durs[1], LONGCAT_SAFE_VOCAL_SEC)
    capped: list[Path] = []
    for idx, (src, cap) in enumerate(zip(tracks[:2], (cap1, cap2), strict=True), start=1):
        track_dir = tmp_dir / f"speaker_{idx}"
        await asyncio.to_thread(track_dir.mkdir, parents=True, exist_ok=True)
        capped.append(await trim_fn(src, track_dir, cap, cancel_event=cancel_event))
    return capped


async def prepare_longcat_vocals(
    *,
    tmp_dir: Path,
    prompt_text: str,
    audio_sources: list[Path | None],
    dialogues: list[dict[str, str]],
    duration_sec: float,
    require_neural: bool,
    voice_styles: list[str] | None,
    voice_sample_paths: list[Path | None] | None,
    trim_fn: Any,
    cancel_event: asyncio.Event | None = None,
) -> tuple[list[Path], str]:
    """Prépare 1 ou 2 pistes vocales en conservant strictement l'ordre gauche/droite."""
    slots = list(audio_sources[:2])
    if any(p is not None for p in slots):
        if len(slots) >= 2 and slots[0] is None and slots[1] is not None:
            raise ValueError(
                "Voix 1 (Gauche) est vide alors que Voix 2 (Droite) est fournie. "
                "Renseignez les deux voix ou placez la voix seule dans Voix 1."
            )
        resolved_uploads: list[Path] = []
        for idx, src in enumerate(slots, start=1):
            if src is None:
                continue
            if not await asyncio.to_thread(src.is_file):
                raise FileNotFoundError(
                    f"Fichier audio introuvable pour l'orateur {idx} : {src}"
                )
            resolved_uploads.append(src)
        capped = await _trim_tracks_to_budget(
            resolved_uploads, tmp_dir, trim_fn, cancel_event=cancel_event
        )
        return capped, "uploaded"

    valid_dialogues = [d for d in dialogues if (d.get("text") or "").strip()][:2]
    if not valid_dialogues:
        valid_dialogues = [
            {
                "text": prompt_text.strip() or "Synchronisation vocale studio.",
                "voiceStyle": "feminine_soft",
            }
        ]

    styles = voice_styles or []
    samples = voice_sample_paths or []
    generated: list[Path] = []
    for idx, diag in enumerate(valid_dialogues):
        line = diag["text"].strip()
        wav_path = tmp_dir / f"longcat_speaker_{idx + 1}.wav"
        fallback_style = diag.get("voiceStyle") or "feminine_soft"
        raw_style = styles[idx] if idx < len(styles) else ""
        chosen_style = raw_style.strip() if isinstance(raw_style, str) and raw_style.strip() else (
            fallback_style
        )
        chosen_sample = samples[idx] if idx < len(samples) else None
        ok = await _try_external_tts(
            line,
            chosen_style,
            wav_path,
            voice_sample_path=chosen_sample,
            cancel_event=cancel_event,
        )
        if not ok:
            if require_neural:
                raise RuntimeError(
                    f"Synthèse vocale neurale impossible pour l'orateur {idx + 1} "
                    "(LongCat-Avatar-1.5). Fournissez un fichier audio ou vérifiez la réplique."
                )
            logger.warning(
                "TTS indisponible pour l'orateur %d (LongCat-Avatar-1.5, mode non-neural)",
                idx + 1,
            )
            continue
        generated.append(wav_path)

    if not generated:
        raise RuntimeError(
            "Aucune piste vocale disponible pour LongCat-Avatar-1.5 "
            f"(durée cible {duration_sec:.1f}s)."
        )
    capped = await _trim_tracks_to_budget(
        generated, tmp_dir, trim_fn, cancel_event=cancel_event
    )
    return capped, "tts"


async def try_comfyui_longcat_avatar(
    source_image: Path,
    vocal_paths: list[Path],
    output_video: Path,
    prompt_text: str,
    duration_sec: float,
    *,
    blocks_to_swap: int = LONGCAT_DEFAULT_BLOCKS_TO_SWAP,
    split_ratio: float = 0.5,
    cancel_event: asyncio.Event | None = None,
    on_progress: ProgressFn | None = None,
) -> bool:
    """Exécute LongCat-Avatar-1.5 (1 ou 2 orateurs) sur ComfyUI local avec retry/interrupt."""
    import httpx

    comfy_dir = _resolve_comfy_dir()
    is_multi = len(vocal_paths) >= 2
    required = _longcat_required_files(comfy_dir, is_multi=is_multi)
    wf_path = required[0]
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
    target_w, target_h = resolve_longcat_dimensions(
        int(src_info.get("width") or 0),
        int(src_info.get("height") or 0),
    )

    total_vocal_dur = 0.0
    for idx, vp in enumerate(vocal_paths[:2], start=1):
        vinfo = await probe_video_info(vp, timeout_sec=10.0, cancel_event=cancel_event)
        vdur = float(vinfo.get("duration") or 0.0)
        if vdur <= 0.0:
            logger.warning(
                "Durée vocale illisible pour LongCat-1.5 (orateur %d, %s) ; repli sur %.2fs",
                idx,
                vp,
                duration_sec / max(1, len(vocal_paths[:2])),
            )
            vdur = duration_sec / max(1, len(vocal_paths[:2]))
        total_vocal_dur += vdur
    frames = compute_longcat_frame_count(
        duration_sec,
        total_vocal_dur,
        fps=LONGCAT_FPS,
        max_frames=LONGCAT_MAX_FRAMES,
    )

    staged_files: list[Path] = []
    out_created: Path | None = None
    copied_ok = False
    submitted_pid: str | None = None
    try:
        comfy_in = comfy_dir / "input"
        await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
        run_tag = uuid.uuid4().hex[:8]

        img_name = f"lc_img_{run_tag}{source_image.suffix or '.png'}"
        img_dest = comfy_in / img_name
        staged_files.append(img_dest)
        await asyncio.to_thread(shutil.copy2, source_image, img_dest)

        aud_names: list[str] = []
        for idx, vp in enumerate(vocal_paths[:2], start=1):
            aud_name = f"lc_aud{idx}_{run_tag}{vp.suffix or '.wav'}"
            aud_dest = comfy_in / aud_name
            staged_files.append(aud_dest)
            await asyncio.to_thread(shutil.copy2, vp, aud_dest)
            aud_names.append(aud_name)

        mask_names: tuple[str, str] | None = None
        if is_multi:
            left_name = f"lc_mask_l_{run_tag}.png"
            right_name = f"lc_mask_r_{run_tag}.png"
            left_dest = comfy_in / left_name
            right_dest = comfy_in / right_name
            staged_files.extend([left_dest, right_dest])
            await asyncio.to_thread(
                create_speaker_split_masks,
                target_w,
                target_h,
                left_dest,
                right_dest,
                split_ratio=split_ratio,
            )
            mask_names = (left_name, right_name)

        graph = json.loads(await asyncio.to_thread(wf_path.read_text, encoding="utf-8"))
        prefix = f"longcat15_{run_tag}"
        seed_val = int(uuid.uuid4().int % 900000000) + 100000
        configure_longcat_avatar_graph(
            graph,
            image_filename=img_name,
            audio_filenames=aud_names,
            prompt=prompt_text,
            num_frames=frames,
            width=target_w,
            height=target_h,
            seed=seed_val,
            prefix=prefix,
            mask_filenames=mask_names,
            blocks_to_swap=blocks_to_swap,
        )

        max_polls = max(480, int(frames * 6.0))
        expected_polls = max(1, int((frames / 97.0) * 250))
        consecutive_errors = 0
        async with httpx.AsyncClient(timeout=30.0) as client:
            sub = await client.post(
                f"{comfy_base}/prompt",
                json={"prompt": graph, "client_id": f"jeremie-lc-{run_tag}"},
            )
            if sub.status_code != 200:
                logger.warning(
                    "Rejet ComfyUI LongCat-1.5 (%s): %s", sub.status_code, sub.text[:300]
                )
                return False
            submitted_pid = sub.json()["prompt_id"]

            for poll_idx in range(1, max_polls + 1):
                if cancel_event is not None and cancel_event.is_set():
                    with contextlib.suppress(Exception):
                        await client.post(f"{comfy_base}/interrupt", timeout=5.0)
                    raise asyncio.CancelledError("Annulé par l'utilisateur")
                await asyncio.sleep(2.0)
                if on_progress is not None and poll_idx % 5 == 0:
                    pct = min(90, 25 + int((poll_idx / expected_polls) * 65))
                    on_progress(
                        pct,
                        f"Dialogue LongCat-Avatar-1.5 en cours ({pct}%, "
                        f"{len(vocal_paths[:2])} orateur(s))...",
                    )
                try:
                    hr = await client.get(f"{comfy_base}/history/{submitted_pid}", timeout=10.0)
                    hist = hr.json() if hr.status_code == 200 else {}
                    consecutive_errors = 0
                except Exception as poll_exc:
                    consecutive_errors += 1
                    logger.warning(
                        "Erreur polling transitoire LongCat-1.5 (%d/5) : %s",
                        consecutive_errors,
                        poll_exc,
                    )
                    if consecutive_errors >= 5:
                        with contextlib.suppress(Exception):
                            await client.post(f"{comfy_base}/interrupt", timeout=5.0)
                        return False
                    continue
                if submitted_pid in hist:
                    if hist[submitted_pid].get("status", {}).get("status_str") != "success":
                        logger.warning(
                            "Échec ComfyUI LongCat-1.5: %s",
                            str(hist[submitted_pid].get("status", {}).get("messages", []))[:400],
                        )
                        return False
                    break
            else:
                with contextlib.suppress(Exception):
                    await client.post(f"{comfy_base}/interrupt", timeout=5.0)
                logger.warning(
                    "Timeout LongCat-1.5 (%d frames) après %.0fs", frames, max_polls * 2.0
                )
                return False

        def _collect_output() -> Path | None:
            for base in (comfy_dir / "output", comfy_dir / "output" / "video"):
                if not base.is_dir():
                    continue
                matches = sorted(
                    base.glob(f"{prefix}*.mp4"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if matches and matches[0].is_file():
                    return matches[0]
            return None

        out_created = await asyncio.to_thread(_collect_output)
        if out_created is not None:
            await _atomic_copy_replace(out_created, output_video)
            copied_ok = True
            return True
        return False
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        if submitted_pid is not None:
            with contextlib.suppress(Exception):
                async with httpx.AsyncClient(timeout=5.0) as ic:
                    await ic.post(f"{comfy_base}/interrupt")
        logger.warning("Échec tentative LongCat-Avatar-1.5 : %s", exc)
    finally:
        for tmp_p in staged_files:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(tmp_p.unlink, missing_ok=True)
        if copied_ok and out_created is not None:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(out_created.unlink, missing_ok=True)
    return False
