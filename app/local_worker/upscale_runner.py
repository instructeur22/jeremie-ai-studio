"""Exécuteur de super-résolution 4K/8K locale (FlashVSR, SeedVR2, UltraSharpV2, FFmpeg)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app.local_worker.catalog import (
    _current_comfyui_dir,
    _current_httpx,
    _is_flashvsr_ready,
    _resolve_seedvr2_unet,
)
from app.local_worker.graphs import (
    _set_node_input,
    compute_upscale_dimensions,
    configure_flashvsr_graph,
)
from app.local_worker.media_io import _resolve_allowed_media_path, _split_upscale_chunks
from app.local_worker.schemas import InferRequest

logger = logging.getLogger(__name__)
_COMFY_BASE = "http://127.0.0.1:8188"
ClipConfigFn = Callable[[dict[str, Any], str, str, bool], None]


def _first_ref(references: dict[str, Any], key: str) -> str | None:
    val = references.get(key)
    return val[0] if isinstance(val, list) and val and isinstance(val[0], str) else None


def _decode_subproc_error(stderr: bytes, reason: str | None, limit: int = 240) -> str:
    msg = stderr.decode("utf-8", errors="ignore").strip()[:limit]
    return msg or reason or "unknown"


async def _submit_comfyui_with_timeout(
    submit_and_wait_comfyui: Callable[..., Awaitable[Path]],
    graph: dict[str, Any],
    task_id: str,
    cancel_event: asyncio.Event,
    expected_prefix: str,
    *,
    engine_name: str,
    context_tag: str,
    timeout_sec: float,
) -> Path:
    """Soumet un graphe ComfyUI sous timeout strict et interrompt ComfyUI en cas d'échéance."""
    try:
        return await asyncio.wait_for(
            submit_and_wait_comfyui(
                graph, _COMFY_BASE, task_id, cancel_event, expected_prefix
            ),
            timeout=timeout_sec,
        )
    except (asyncio.TimeoutError, TimeoutError) as exc:
        with contextlib.suppress(Exception):
            async with _current_httpx().AsyncClient(timeout=5.0) as ic:
                await ic.post(f"{_COMFY_BASE}/interrupt")
        raise RuntimeError(
            f"Délai {engine_name} dépassé sur {context_tag} (>{int(timeout_sec)}s)"
        ) from exc


def _configure_seedvr_graph(
    graph: dict[str, Any],
    *,
    unet_name: str,
    video_filename: str,
    target_w: int,
    target_h: int,
    prefix: str,
) -> None:
    """Configure les nœuds du graphe SeedVR2 de super-résolution vidéo."""
    _set_node_input(graph, "1", "unet_name", unet_name)
    _set_node_input(graph, "3", "file", video_filename)
    _set_node_input(graph, "5", "width", target_w)
    _set_node_input(graph, "5", "height", target_h)
    _set_node_input(graph, "8", "chunking_mode", "auto")
    _set_node_input(graph, "92", "filename_prefix", prefix)


async def _run_chunked_video_upscale(
    *,
    task_id: str,
    source_file: Path,
    file_path: Path,
    cancel_event: asyncio.Event,
    tasks: dict[str, dict[str, Any]],
    load_workflow_graph: Callable[[Path], dict[str, Any]],
    submit_and_wait_comfyui: Callable[..., Awaitable[Path]],
    engine_name: str,
    wf_path: Path,
    stage_prefix: str,
    out_w: int,
    out_h: int,
    target_w: int,
    target_h: int,
    res_param: str,
    src_dur: float,
    src_fps: float,
    has_audio: bool,
    timeout_sec: float,
    should_chunk: bool,
    chunk_sec: float,
    min_frames: int,
    configure_clip: ClipConfigFn,
) -> None:
    """Exécute un upscale vidéo ComfyUI en tranches ou d'un bloc avec écriture finale atomique."""
    from app.services.video_postprocess import (
        atomic_copy_replace,
        concat_video_segments_ffmpeg,
        resolve_ffmpeg_bin,
        run_subprocess_cancellable,
    )

    comfy_in = _current_comfyui_dir() / "input"
    await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
    ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)

    async def _run_on_clip(
        clip_path: Path,
        out_mp4: Path,
        suffix_tag: str,
        clip_has_audio: bool,
    ) -> None:
        in_vname = f"{stage_prefix}_in_{task_id}_{suffix_tag}{clip_path.suffix}"
        staged_in = comfy_in / in_vname
        try:
            await asyncio.to_thread(shutil.copy2, clip_path, staged_in)
            graph = await asyncio.to_thread(load_workflow_graph, wf_path)
            clip_prefix = f"video/{stage_prefix}_{task_id}_{suffix_tag}"
            configure_clip(graph, in_vname, clip_prefix, clip_has_audio)
            seg_out = await _submit_comfyui_with_timeout(
                submit_and_wait_comfyui,
                graph,
                task_id,
                cancel_event,
                clip_prefix,
                engine_name=engine_name,
                context_tag=suffix_tag,
                timeout_sec=timeout_sec,
            )
            await asyncio.to_thread(shutil.copy2, seg_out, out_mp4)
        finally:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(staged_in.unlink, missing_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"{stage_prefix}_chunks_") as tmp_str:
        tmp_dir = Path(tmp_str)
        merged_mp4 = tmp_dir / f"{stage_prefix}_merged.mp4"
        chunks = (
            _split_upscale_chunks(
                src_dur, chunk_sec=chunk_sec, src_fps=src_fps, min_frames=min_frames
            )
            if should_chunk
            else []
        )
        if len(chunks) > 1:
            up_parts: list[Path] = []
            n_chunks = len(chunks)
            for idx, (start_t, span_t) in enumerate(chunks):
                if cancel_event.is_set():
                    raise asyncio.CancelledError("Annulé par l'utilisateur")
                tasks[task_id]["step"] = (
                    f"{engine_name} tranche {idx + 1}/{n_chunks} ({out_w}x{out_h})..."
                )
                tasks[task_id]["progress"] = 12 + int(75 * idx / n_chunks)
                raw_part = tmp_dir / f"in_{idx:02d}.mp4"
                split_cmd = [
                    ffmpeg_bin, "-nostdin", "-y",
                    "-ss", f"{start_t:.3f}", "-t", f"{span_t:.3f}",
                    "-i", str(source_file), "-an", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-crf", "12",
                    str(raw_part),
                ]
                sp_rc, _, sp_err, sp_reason = await run_subprocess_cancellable(
                    split_cmd, timeout_sec=180.0, cancel_event=cancel_event
                )
                raw_ok = await asyncio.to_thread(raw_part.is_file)
                if sp_rc != 0 or not raw_ok:
                    detail = _decode_subproc_error(sp_err, sp_reason, limit=200)
                    raise RuntimeError(
                        f"Échec découpage {engine_name} tranche {idx + 1}: {detail}"
                    )
                out_part = tmp_dir / f"up_{idx:02d}.mp4"
                await _run_on_clip(raw_part, out_part, f"c{idx:02d}", False)
                up_parts.append(out_part)

            tasks[task_id]["step"] = f"Assemblage {engine_name} et remux audio HD..."
            tasks[task_id]["progress"] = 90
            video_only_mp4 = tmp_dir / f"{stage_prefix}_video_only.mp4"
            merged_ok = await concat_video_segments_ffmpeg(
                up_parts, video_only_mp4, cancel_event=cancel_event
            )
            if not merged_ok or not await asyncio.to_thread(video_only_mp4.is_file):
                raise RuntimeError(f"Échec assemblage des tranches {engine_name}")
            mux_cmd = [
                ffmpeg_bin, "-nostdin", "-y",
                "-i", str(video_only_mp4), "-i", str(source_file),
                "-map", "0:v:0", "-map", "1:a?", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-shortest", str(merged_mp4),
            ]
            mp_rc, _, _, _ = await run_subprocess_cancellable(
                mux_cmd, timeout_sec=180.0, cancel_event=cancel_event
            )
            if mp_rc != 0 or not await asyncio.to_thread(merged_mp4.is_file):
                await asyncio.to_thread(shutil.copy2, video_only_mp4, merged_mp4)
        else:
            tasks[task_id]["step"] = f"Super-résolution {engine_name} ({out_w}x{out_h})..."
            tasks[task_id]["progress"] = 25
            await _run_on_clip(source_file, merged_mp4, "full", has_audio)

        if res_param in {"4K", "2160P", "8K"} and target_w > out_w:
            tasks[task_id]["step"] = (
                f"Finalisation {res_param} ({target_w}x{target_h}) après {engine_name}..."
            )
            tasks[task_id]["progress"] = 95
            fin_tmp = tmp_dir / f"{stage_prefix}_final.mp4"
            fin_cmd = [
                ffmpeg_bin, "-nostdin", "-y", "-i", str(merged_mp4),
                "-vf", f"scale=w={target_w}:h={target_h}:flags=lanczos+accurate_rnd",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
                "-crf", "16", "-c:a", "copy", str(fin_tmp),
            ]
            fp_rc, _, _, _ = await run_subprocess_cancellable(
                fin_cmd, timeout_sec=300.0, cancel_event=cancel_event
            )
            final_src = (
                fin_tmp if fp_rc == 0 and await asyncio.to_thread(fin_tmp.is_file) else merged_mp4
            )
            await atomic_copy_replace(final_src, file_path)
        else:
            await atomic_copy_replace(merged_mp4, file_path)

    tasks[task_id]["progress"] = 100
    tasks[task_id]["step"] = f"Rendu {engine_name} {res_param} terminé avec succès"


async def _upscale_video_ffmpeg(
    *,
    task_id: str,
    source_file: Path,
    file_path: Path,
    cancel_event: asyncio.Event,
    tasks: dict[str, dict[str, Any]],
    res_param: str,
    target_w: int,
    target_h: int,
) -> None:
    """Repli d'upscaling vidéo Lanczos + Accentuation via FFmpeg avec écriture atomique."""
    from app.services.video_postprocess import (
        atomic_copy_replace,
        resolve_ffmpeg_bin,
        run_subprocess_cancellable,
    )

    tasks[task_id]["step"] = f"Upscaling vidéo {res_param} ({target_w}x{target_h}) via FFmpeg..."
    tasks[task_id]["progress"] = 30
    ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)
    filter_str = (
        f"scale=w={target_w}:h={target_h}:flags=lanczos+accurate_rnd+full_chroma_int+full_chroma_inp,"
        "unsharp=5:5:0.8:5:5:0.0"
    )
    with tempfile.TemporaryDirectory(prefix="ffmpeg_up_") as tmp_str:
        tmp_out = Path(tmp_str) / f"up{file_path.suffix or '.mp4'}"
        cmd = [
            ffmpeg_bin, "-nostdin", "-y", "-i", str(source_file),
            "-vf", filter_str, "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-preset", "veryfast", "-crf", "17", "-c:a", "copy", str(tmp_out),
        ]
        rc, _, stderr_bytes, reason = await run_subprocess_cancellable(
            cmd, timeout_sec=600.0, cancel_event=cancel_event
        )
        if rc != 0 or not await asyncio.to_thread(tmp_out.is_file):
            raise RuntimeError(
                f"Échec de l'encodage vidéo 4K: {_decode_subproc_error(stderr_bytes, reason)}"
            )
        await atomic_copy_replace(tmp_out, file_path)
    tasks[task_id]["progress"] = 100
    tasks[task_id]["step"] = f"Rendu {res_param} 4K terminé avec succès"


async def _upscale_image(
    *,
    task_id: str,
    source_file: Path,
    file_path: Path,
    cancel_event: asyncio.Event,
    tasks: dict[str, dict[str, Any]],
    submit_and_wait_comfyui: Callable[..., Awaitable[Path]],
) -> None:
    """Upscaling d'image fixe via ComfyUI (4x-UltraSharpV2 ou RealESRGAN) sous timeout borné."""
    from app.services.video_postprocess import atomic_copy_replace

    comfy_dir = _current_comfyui_dir()
    ultrasharp_path = comfy_dir / "models/upscale_models/4x-UltraSharpV2.safetensors"
    has_ultrasharp = await asyncio.to_thread(ultrasharp_path.is_file)
    upscale_model_name = (
        "4x-UltraSharpV2.safetensors" if has_ultrasharp else "RealESRGAN_x4plus.pth"
    )
    tasks[task_id]["step"] = f"Upscaling image haute fidélité ({upscale_model_name})..."
    tasks[task_id]["progress"] = 25

    comfy_input_dir = comfy_dir / "input"
    await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)
    input_img_name = f"upscale_{task_id}_{source_file.name}"
    comfy_dest_img = comfy_input_dir / input_img_name

    graph = {
        "1": {"inputs": {"image": input_img_name}, "class_type": "LoadImage"},
        "2": {"inputs": {"model_name": upscale_model_name}, "class_type": "UpscaleModelLoader"},
        "3": {
            "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]},
            "class_type": "ImageUpscaleWithModel",
        },
        "4": {
            "inputs": {"filename_prefix": f"upscale/task_{task_id}", "images": ["3", 0]},
            "class_type": "SaveImage",
        },
    }
    try:
        await asyncio.to_thread(shutil.copy2, source_file, comfy_dest_img)
        seg_out = await _submit_comfyui_with_timeout(
            submit_and_wait_comfyui,
            graph,
            task_id,
            cancel_event,
            f"upscale/task_{task_id}",
            engine_name="UltraSharp/RealESRGAN",
            context_tag="image",
            timeout_sec=180.0,
        )
        await atomic_copy_replace(seg_out, file_path)
        tasks[task_id]["progress"] = 100
        tasks[task_id]["step"] = "Upscale image terminé avec succès"
    finally:
        with contextlib.suppress(OSError):
            await asyncio.to_thread(comfy_dest_img.unlink, missing_ok=True)


async def execute_upscale_infer(
    *,
    task_id: str,
    payload: InferRequest,
    file_path: Path,
    cancel_event: asyncio.Event,
    output_dir: Path,
    tasks: dict[str, dict[str, Any]],
    is_comfyui_available: Callable[[], Awaitable[bool]],
    load_workflow_graph: Callable[[Path], dict[str, Any]],
    submit_and_wait_comfyui: Callable[..., Awaitable[Path]],
) -> None:
    """Exécute un upscaling 4K/8K réel via ComfyUI (FlashVSR/SeedVR2/UltraSharpV2) ou FFmpeg."""
    from app.services.video_postprocess import probe_video_info

    tasks[task_id]["status"] = "running"
    tasks[task_id]["progress"] = 15
    tasks[task_id]["step"] = "Localisation et analyse du média source..."

    raw_src = payload.references.get("upscaleSource")
    src_raw = (
        (raw_src if isinstance(raw_src, str) else None)
        or _first_ref(payload.references, "videoRefs")
        or _first_ref(payload.references, "imageRefs")
        or ""
    )
    raw_fn = payload.references.get("upscaleSourceFilename")
    src_fn = raw_fn if isinstance(raw_fn, str) else None
    source_file = await asyncio.to_thread(
        _resolve_allowed_media_path, src_raw, output_dir, (src_fn,)
    )
    if not source_file:
        raise FileNotFoundError(
            f"Média source introuvable sur disque pour l'upscale: {src_raw or src_fn}"
        )

    is_video = source_file.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv", ".avi"}
    if not is_video:
        await _upscale_image(
            task_id=task_id,
            source_file=source_file,
            file_path=file_path,
            cancel_event=cancel_event,
            tasks=tasks,
            submit_and_wait_comfyui=submit_and_wait_comfyui,
        )
        return

    src_info = await probe_video_info(source_file)
    src_w, src_h = int(src_info.get("width") or 0), int(src_info.get("height") or 0)
    res_param = str(payload.parameters.get("resolution") or "4K").upper()
    aspect_ratio = str(payload.parameters.get("aspectRatio") or "16:9")
    raw_seed = payload.parameters.get("seed")
    eff_seed = (
        raw_seed
        if isinstance(raw_seed, int) and not isinstance(raw_seed, bool) and raw_seed >= 0
        else 42
    )
    target_w, target_h = compute_upscale_dimensions(
        res_param, aspect_ratio, src_w, src_h, seedvr2=False
    )
    src_dur = float(src_info.get("duration") or 0.0)
    src_fps = float(src_info.get("fps") or 24.0)
    est_frames = int(src_info.get("nb_frames") or 0) or int(round(src_dur * max(src_fps, 16.0)))
    has_audio = bool(src_info.get("has_audio"))
    mid_up = (payload.modelId or "").lower()
    comfy_dir = _current_comfyui_dir()

    seedvr_unet = await asyncio.to_thread(_resolve_seedvr2_unet, mid_up)
    can_flashvsr = await asyncio.to_thread(
        lambda: ("flashvsr" in mid_up or ("seedvr" in mid_up and seedvr_unet is None))
        and _is_flashvsr_ready()
        and est_frames >= 21
    )
    if can_flashvsr and await is_comfyui_available():
        try:
            vsr_scale = 4 if (res_param in {"4K", "2160P", "8K"} and src_w <= 640) else 2
            vsr_w, vsr_h = (
                (target_w, target_h)
                if vsr_scale >= 4
                else compute_upscale_dimensions(
                    res_param, aspect_ratio, src_w, src_h, seedvr2=True
                )
            )
            vsr_preset = (
                "Long Video (Low VRAM)" if est_frames > 120 else "Balanced (2x Quality)"
            )
            await _run_chunked_video_upscale(
                task_id=task_id, source_file=source_file, file_path=file_path,
                cancel_event=cancel_event, tasks=tasks,
                load_workflow_graph=load_workflow_graph,
                submit_and_wait_comfyui=submit_and_wait_comfyui,
                engine_name="FlashVSR 1.1",
                wf_path=comfy_dir / "_setup/FlashVSR_Upscale_api.json",
                stage_prefix="flashvsr", out_w=vsr_w, out_h=vsr_h,
                target_w=target_w, target_h=target_h, res_param=res_param,
                src_dur=src_dur, src_fps=src_fps, has_audio=has_audio,
                timeout_sec=420.0, should_chunk=(src_dur > 6.5 and est_frames > 140),
                chunk_sec=4.0, min_frames=22,
                configure_clip=lambda g, in_vn, pref, clip_aud: configure_flashvsr_graph(
                    g, video_filename=in_vn, target_w=vsr_w, target_h=vsr_h, prefix=pref,
                    preset=vsr_preset, scale=vsr_scale, seed=eff_seed, has_audio=clip_aud,
                ),
            )
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Repli SeedVR2/FFmpeg après FlashVSR 1.1 : %s", exc)

    can_seedvr = ("seedvr" in mid_up or "flashvsr" in mid_up) and seedvr_unet is not None
    if can_seedvr and await is_comfyui_available():
        try:
            seed_w, seed_h = compute_upscale_dimensions(
                res_param, aspect_ratio, src_w, src_h, seedvr2=True
            )
            await _run_chunked_video_upscale(
                task_id=task_id, source_file=source_file, file_path=file_path,
                cancel_event=cancel_event, tasks=tasks,
                load_workflow_graph=load_workflow_graph,
                submit_and_wait_comfyui=submit_and_wait_comfyui,
                engine_name="SeedVR2",
                wf_path=comfy_dir / "_setup/SeedVR2_Video_Upscale_api.json",
                stage_prefix="seedvr2", out_w=seed_w, out_h=seed_h,
                target_w=target_w, target_h=target_h, res_param=res_param,
                src_dur=src_dur, src_fps=src_fps, has_audio=has_audio,
                timeout_sec=480.0, should_chunk=(src_dur > 4.5), chunk_sec=3.5, min_frames=16,
                configure_clip=lambda g, in_vn, pref, _ca: _configure_seedvr_graph(
                    g, unet_name=seedvr_unet, video_filename=in_vn,
                    target_w=seed_w, target_h=seed_h, prefix=pref,
                ),
            )
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Repli FFmpeg 4K après SeedVR2: %s", exc)

    await _upscale_video_ffmpeg(
        task_id=task_id, source_file=source_file, file_path=file_path,
        cancel_event=cancel_event, tasks=tasks, res_param=res_param,
        target_w=target_w, target_h=target_h,
    )
