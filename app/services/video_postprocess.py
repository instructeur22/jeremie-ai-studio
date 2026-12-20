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
    cwd: Path | None = None,
) -> tuple[int | None, bytes, bytes, str | None]:
    """Exécute un sous-processus avec timeout strict et annulation coopérative."""
    if cancel_event is not None and cancel_event.is_set():
        raise asyncio.CancelledError

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(cwd) if cwd is not None else None,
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
        "width": 0,
        "height": 0,
        "v_codec": "",
        "a_codec": "",
        "sample_rate": 0,
        "channels": 0,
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
    width = 0
    height = 0
    v_codec = ""
    a_codec = ""
    sample_rate = 0
    channels = 0

    for st in streams:
        ctype = st.get("codec_type")
        if ctype == "video":
            if not v_codec:
                v_codec = str(st.get("codec_name") or "").lower()
            if width <= 0 or height <= 0:
                with contextlib.suppress(TypeError, ValueError):
                    w_val = int(st.get("width") or 0)
                    h_val = int(st.get("height") or 0)
                    if w_val > 0 and h_val > 0:
                        width, height = w_val, h_val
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
            if not a_codec:
                a_codec = str(st.get("codec_name") or "").lower()
                with contextlib.suppress(TypeError, ValueError):
                    sample_rate = int(st.get("sample_rate") or 0)
                    channels = int(st.get("channels") or 0)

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
        "width": width,
        "height": height,
        "v_codec": v_codec,
        "a_codec": a_codec,
        "sample_rate": sample_rate,
        "channels": channels,
    }


async def interpolate_video_fps_rife(
    video_path: Path,
    target_fps: int = 48,
    *,
    source_info: Mapping[str, Any] | None = None,
    timeout_sec: float = 120.0,
    cancel_event: asyncio.Event | None = None,
    comfy_base: str = "http://127.0.0.1:8188",
    comfy_dir: Path | None = None,
) -> dict[str, Any]:
    """Interpole la vidéo sur GPU via ComfyUI RIFE v4.26 (`RIFE_VFI_api.json`)."""
    if target_fps <= 0:
        return {"interpolated": False, "targetFps": target_fps, "reason": "disabled"}

    base_comfy = comfy_dir or Path("/home/instructeur/ComfyUI")
    wf_path = base_comfy / "_setup" / "RIFE_VFI_api.json"
    ckpt_path = (
        base_comfy
        / "custom_nodes"
        / "ComfyUI-Frame-Interpolation"
        / "ckpts"
        / "rife"
        / "rife426.pth"
    )
    has_assets = await asyncio.to_thread(lambda: wf_path.is_file() and ckpt_path.is_file())
    if not has_assets:
        return {"interpolated": False, "targetFps": target_fps, "reason": "rife_assets_missing"}

    try:
        import httpx
    except ImportError:
        return {"interpolated": False, "targetFps": target_fps, "reason": "httpx_missing"}

    info = dict(source_info) if source_info is not None else await probe_video_info(
        video_path, cancel_event=cancel_event
    )
    src_fps = float(info.get("fps") or 0.0)
    if src_fps <= 0 and float(info.get("duration") or 0.0) <= 0:
        return {"interpolated": False, "targetFps": target_fps, "reason": "unreadable_source"}
    if src_fps > 0 and src_fps >= (target_fps - 0.5):
        return {
            "interpolated": False,
            "targetFps": target_fps,
            "reason": "already_at_or_above_target",
        }

    eff_src_fps = src_fps if src_fps > 0 else 24.0
    multiplier = max(2, min(4, math.ceil(float(target_fps) / eff_src_fps)))
    out_fps = round(eff_src_fps * multiplier, 3)

    tag = uuid.uuid4().hex[:10]
    in_dir = base_comfy / "input"
    await asyncio.to_thread(in_dir.mkdir, parents=True, exist_ok=True)
    staged_name = f"rife_in_{tag}{video_path.suffix or '.mp4'}"
    staged_path = in_dir / staged_name
    prefix = f"video/rife_vfi_{tag}"

    try:
        async with httpx.AsyncClient(timeout=1.5) as probe_client:
            sys_resp = await probe_client.get(f"{comfy_base}/system_stats")
            if sys_resp.status_code != 200:
                return {
                    "interpolated": False,
                    "targetFps": target_fps,
                    "reason": "comfy_unavailable",
                }
    except Exception:
        return {"interpolated": False, "targetFps": target_fps, "reason": "comfy_unavailable"}

    created_outputs: list[Path] = []
    try:
        graph = json.loads(await asyncio.to_thread(wf_path.read_text, encoding="utf-8"))
        if "1" in graph and isinstance(graph["1"].get("inputs"), dict):
            graph["1"]["inputs"]["file"] = staged_name
        if "3" in graph and isinstance(graph["3"].get("inputs"), dict):
            graph["3"]["inputs"]["ckpt_name"] = "rife426.pth"
            graph["3"]["inputs"]["multiplier"] = multiplier
        if "4" in graph and isinstance(graph["4"].get("inputs"), dict):
            graph["4"]["inputs"]["fps"] = out_fps
            if not info.get("has_audio"):
                graph["4"]["inputs"].pop("audio", None)
        if "5" in graph and isinstance(graph["5"].get("inputs"), dict):
            graph["5"]["inputs"]["filename_prefix"] = prefix

        await asyncio.to_thread(shutil.copy2, video_path, staged_path)

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{comfy_base}/prompt",
                json={"prompt": graph, "client_id": f"rife_{tag}"},
            )
            if resp.status_code != 200:
                return {
                    "interpolated": False,
                    "targetFps": target_fps,
                    "reason": "rife_prompt_error",
                }
            pid = resp.json().get("prompt_id")
            if not pid:
                return {
                    "interpolated": False,
                    "targetFps": target_fps,
                    "reason": "rife_no_prompt_id",
                }

            deadline = asyncio.get_running_loop().time() + timeout_sec
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    with contextlib.suppress(Exception):
                        await client.post(f"{comfy_base}/interrupt")
                    raise asyncio.CancelledError("RIFE VFI annulé")
                if asyncio.get_running_loop().time() > deadline:
                    with contextlib.suppress(Exception):
                        await client.post(f"{comfy_base}/interrupt")
                    return {"interpolated": False, "targetFps": target_fps, "reason": "timeout"}

                hr_data: dict[str, Any] = {}
                with contextlib.suppress(httpx.HTTPError):
                    hr = await client.get(f"{comfy_base}/history/{pid}")
                    if hr.status_code == 200:
                        hr_data = hr.json()
                hist = hr_data
                if pid in hist:
                    item = hist[pid]
                    if item.get("status", {}).get("status_str") != "success":
                        return {
                            "interpolated": False,
                            "targetFps": target_fps,
                            "reason": "rife_exec_error",
                        }
                    comfy_out = (base_comfy / "output").resolve()
                    out_file: Path | None = None
                    for n_out in item.get("outputs", {}).values():
                        for key in ("videos", "images", "gifs"):
                            entries = n_out.get(key) or []
                            if entries:
                                sub = entries[0].get("subfolder", "")
                                fname = entries[0].get("filename", "")
                                cand = (comfy_out / sub / fname).resolve()
                                if cand.is_relative_to(comfy_out) and await asyncio.to_thread(
                                    cand.is_file
                                ):
                                    out_file = cand
                                    created_outputs.append(cand)
                                    break
                        if out_file is not None:
                            break
                    if out_file is None:
                        return {
                            "interpolated": False,
                            "targetFps": target_fps,
                            "reason": "rife_output_missing",
                        }
                    await atomic_copy_replace(out_file, video_path)
                    return {
                        "interpolated": True,
                        "engine": "rife426",
                        "targetFps": target_fps,
                        "effectiveFps": out_fps,
                        "sourceFps": src_fps,
                        "multiplier": multiplier,
                    }
                await asyncio.sleep(0.5)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Repli FFmpeg après erreur RIFE GPU : %s", exc)
        return {"interpolated": False, "targetFps": target_fps, "reason": "rife_exception"}
    finally:
        await asyncio.to_thread(staged_path.unlink, missing_ok=True)
        for p in created_outputs:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(p.unlink, missing_ok=True)


async def interpolate_video_fps_ffmpeg(
    video_path: Path,
    target_fps: int | None = 48,
    *,
    timeout_sec: float = 180.0,
    cancel_event: asyncio.Event | None = None,
    use_rife: bool | None = None,
) -> dict[str, Any]:
    """Lisse la fluidité d'un clip MP4 via GPU RIFE v4.26 ou repli FFmpeg `minterpolate`."""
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

    rife_enabled = (
        use_rife
        if use_rife is not None
        else (
            not os.environ.get("PYTEST_CURRENT_TEST")
            and not os.environ.get("JEREMIE_DISABLE_COMFY_RIFE")
        )
    )
    if rife_enabled:
        rife_res = await interpolate_video_fps_rife(
            video_path,
            target_fps=target_fps,
            source_info=info,
            timeout_sec=min(120.0, timeout_sec),
            cancel_event=cancel_event,
        )
        if rife_res.get("interpolated"):
            return rife_res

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


async def _probe_concat_segment(
    video_path: Path,
    *,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Sonde les flux vidéo et audio d'un segment pour vérifier l'homogénéité concat."""
    return await probe_video_info(video_path, cancel_event=cancel_event)


def _are_segments_stream_compatible(infos: list[dict[str, Any]]) -> bool:
    """Vérifie si les segments partagent exactement les mêmes codecs, dimensions, FPS et audio."""
    if not infos:
        return False
    first = infos[0]
    w0, h0 = int(first.get("width") or 0), int(first.get("height") or 0)
    if w0 <= 0 or h0 <= 0:
        return False
    fps0 = float(first.get("fps") or 0.0)
    if fps0 <= 0.0:
        return False
    v0 = str(first.get("v_codec") or "")
    has_a0 = bool(first.get("has_audio"))
    a0 = str(first.get("a_codec") or "")
    sr0 = int(first.get("sample_rate") or 0)
    ch0 = int(first.get("channels") or 0)
    if has_a0 and (not a0 or sr0 <= 0):
        return False
    for inf in infos[1:]:
        if (int(inf.get("width") or 0), int(inf.get("height") or 0)) != (w0, h0):
            return False
        if not v0 or str(inf.get("v_codec") or "") != v0:
            return False
        if abs(float(inf.get("fps") or 0.0) - fps0) > 0.05:
            return False
        if bool(inf.get("has_audio")) != has_a0:
            return False
        if has_a0 and (
            str(inf.get("a_codec") or "") != a0
            or int(inf.get("sample_rate") or 0) != sr0
            or int(inf.get("channels") or 0) != ch0
        ):
            return False
    return True


async def _measure_loudnorm_filter(
    ffmpeg_bin: str,
    seg_path: Path,
    *,
    target_i: float = -16.0,
    target_tp: float = -1.5,
    target_lra: float = 11.0,
    silence_floor_lufs: float = -55.0,
    timeout_sec: float = 60.0,
    cancel_event: asyncio.Event | None = None,
) -> str | None:
    """Mesure EBU R128 pour loudnorm linéaire 2 passes ; ignore les silences / quasi-silences."""
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-i",
        str(seg_path),
        "-vn",
        "-af",
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json",
        "-f",
        "null",
        "-",
    ]
    rc, _, stderr_b, reason = await run_subprocess_cancellable(
        cmd, timeout_sec=timeout_sec, cancel_event=cancel_event
    )
    if reason is not None or rc != 0:
        return None
    text = stderr_b.decode("utf-8", errors="ignore")
    start = text.rfind("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        stats = json.loads(text[start : end + 1])
        ii = float(stats["input_i"])
        itp = float(stats["input_tp"])
        ilra = float(stats["input_lra"])
        ith = float(stats["input_thresh"])
        offset = float(stats["target_offset"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None
    if not all(math.isfinite(v) for v in (ii, itp, ilra, ith, offset)):
        return None
    if ii < silence_floor_lufs:
        return None
    return (
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:"
        f"measured_I={ii:.2f}:measured_TP={itp:.2f}:measured_LRA={ilra:.2f}:"
        f"measured_thresh={ith:.2f}:offset={offset:.2f}:linear=true,"
    )


async def concat_video_segments_ffmpeg(
    segment_paths: list[Path],
    output_path: Path,
    *,
    timeout_sec: float = 180.0,
    cancel_event: asyncio.Event | None = None,
    normalize_audio: bool = True,
) -> bool:
    """Assemble bout à bout plusieurs segments MP4 (copy si homogènes, sinon filter_complex)."""
    valid_segments = await asyncio.to_thread(
        lambda: [p.resolve() for p in segment_paths if p.is_file()]
    )
    if not valid_segments:
        return False
    if len(valid_segments) == 1:
        await atomic_copy_replace(valid_segments[0], output_path)
        return True

    infos = await asyncio.gather(
        *(_probe_concat_segment(seg, cancel_event=cancel_event) for seg in valid_segments)
    )
    is_homogeneous = _are_segments_stream_compatible(infos)

    ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)
    with tempfile.TemporaryDirectory(prefix="video_concat_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        out_mp4 = tmp_path / "concat_output.mp4"

        if is_homogeneous and not normalize_audio:
            list_file = tmp_path / "concat_list.txt"
            lines = [
                f"file '{str(seg).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'"
                for seg in valid_segments
            ]
            await asyncio.to_thread(
                list_file.write_text, "\n".join(lines) + "\n", encoding="utf-8"
            )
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

        # Normalisation filter_complex (résolutions / FPS / fréquences audio hétérogènes)
        ref_w = next((int(inf["width"]) for inf in infos if int(inf.get("width") or 0) > 0), 1080)
        ref_h = next((int(inf["height"]) for inf in infos if int(inf.get("height") or 0) > 0), 1920)
        ref_w += ref_w % 2
        ref_h += ref_h % 2
        max_fps = max((float(inf.get("fps") or 0.0) for inf in infos), default=25.0)
        target_fps = max(24, min(60, round(max_fps) if max_fps > 0 else 25))
        any_audio = any(bool(inf.get("has_audio")) for inf in infos)

        fc_cmd = [ffmpeg_bin, "-nostdin", "-v", "error", "-y"]
        filter_parts: list[str] = []
        concat_inputs: list[str] = []
        for idx, (seg, inf) in enumerate(zip(valid_segments, infos, strict=True)):
            fc_cmd.extend(["-i", str(seg)])
            filter_parts.append(
                f"[{idx}:v]fps={target_fps},"
                f"scale={ref_w}:{ref_h}:force_original_aspect_ratio=decrease,"
                f"pad={ref_w}:{ref_h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
                f"setpts=PTS-STARTPTS[v{idx}]"
            )
            concat_inputs.append(f"[v{idx}]")
            if any_audio:
                if inf.get("has_audio"):
                    norm_chain = (
                        await _measure_loudnorm_filter(
                            ffmpeg_bin, seg, cancel_event=cancel_event
                        )
                        if normalize_audio
                        else None
                    )
                    if norm_chain:
                        filter_parts.append(
                            f"[{idx}:a]aformat=channel_layouts=stereo,{norm_chain}"
                            f"aresample=48000,aformat=sample_rates=48000:"
                            f"channel_layouts=stereo,asetpts=PTS-STARTPTS[a{idx}]"
                        )
                    else:
                        filter_parts.append(
                            f"[{idx}:a]aresample=48000,aformat=sample_rates=48000:"
                            f"channel_layouts=stereo,asetpts=PTS-STARTPTS[a{idx}]"
                        )
                else:
                    dur_s = max(0.2, float(inf.get("duration") or 5.0))
                    filter_parts.append(
                        f"anullsrc=r=48000:cl=stereo:d={dur_s:.3f}[a{idx}]"
                    )
                concat_inputs.append(f"[a{idx}]")

        a_flag = "1" if any_audio else "0"
        filter_parts.append(
            f"{''.join(concat_inputs)}concat=n={len(valid_segments)}:v=1:a={a_flag}"
            + ("[vout][aout]" if any_audio else "[vout]")
        )
        fc_cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[vout]"])
        if any_audio:
            fc_cmd.extend(["-map", "[aout]", "-ar", "48000", "-c:a", "aac", "-b:a", "192k"])
        fc_cmd.extend(
            [
                "-r",
                str(target_fps),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-movflags",
                "+faststart",
                str(out_mp4),
            ]
        )
        await asyncio.to_thread(out_mp4.unlink, missing_ok=True)
        rc, _, stderr, reason = await run_subprocess_cancellable(
            fc_cmd, timeout_sec=timeout_sec * 2.0, cancel_event=cancel_event
        )
        ok = await asyncio.to_thread(
            lambda: out_mp4.is_file() and out_mp4.stat().st_size > 500
        )
        if reason is None and rc == 0 and ok:
            await atomic_copy_replace(out_mp4, output_path)
            return True
        detail = stderr.decode("utf-8", errors="ignore")[:240].strip() or str(reason)
        logger.warning("Échec concat filter_complex : %s", detail)
    return False
