"""Client HTTP asynchrone et gestion de cycle de vie des jobs ComfyUI locaux."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from app.local_worker.catalog import _current_comfyui_dir, _current_httpx

logger = logging.getLogger(__name__)


async def is_comfyui_available(comfy_base: str = "http://127.0.0.1:8188") -> bool:
    """Vérifie si le backend ComfyUI local répond sur `/system_stats`."""
    try:
        async with _current_httpx().AsyncClient(timeout=1.0) as client:
            r = await client.get(f"{comfy_base}/system_stats")
            return bool(r.status_code == 200)
    except Exception:
        return False


def load_workflow_graph(wf_path: Path) -> dict[str, Any]:
    """Charge un workflow JSON ComfyUI depuis le disque."""
    if not wf_path.is_file():
        raise FileNotFoundError(f"Workflow introuvable: {wf_path}")
    with open(wf_path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Workflow JSON invalide (dict attendu): {wf_path}")
    return data


async def extract_last_frame_ffmpeg(mp4_path: Path, output_png_path: Path) -> None:
    """Extrait la dernière image d'un MP4 pour conditionner le plan I2V suivant."""
    from app.services.video_frames import extract_last_frame

    await extract_last_frame(mp4_path, output_png_path)


def _locate_comfyui_output(raw_out: dict[str, Any], prefix: str) -> Path | None:
    comfy_output_root = (_current_comfyui_dir() / "output").resolve()
    for n_out in raw_out.values():
        if not isinstance(n_out, dict):
            continue
        for out_key in ("videos", "images", "audio", "gifs"):
            entries = n_out.get(out_key) or []
            if not isinstance(entries, list) or not entries:
                continue
            entry = entries[0]
            if not isinstance(entry, dict):
                continue
            subf = entry.get("subfolder", "")
            fn = entry.get("filename", "")
            if not isinstance(subf, str) or not isinstance(fn, str) or not fn:
                continue
            with contextlib.suppress(OSError, ValueError):
                cand = (comfy_output_root / subf / fn).resolve()
                if cand.is_relative_to(comfy_output_root) and cand.is_file():
                    return cand

    clean_name = os.path.basename(prefix)
    if clean_name and not any(ch in clean_name for ch in "*?[]"):
        for sub_dir, pat in (
            (comfy_output_root / "video", f"{clean_name}*.mp4"),
            (comfy_output_root / "audio", f"{clean_name}*.*"),
        ):
            if sub_dir.is_dir():
                disk_matches = sorted(
                    (p for p in sub_dir.glob(pat) if p.is_file()),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if disk_matches:
                    return disk_matches[0]
    return None


def _update_polling_progress(tasks: dict[str, dict[str, Any]], task_id: str) -> None:
    if task_id not in tasks or tasks[task_id].get("status") != "running":
        return
    cur_prog = int(tasks[task_id].get("progress") or 0)
    seq_idx = tasks[task_id].get("sequenceIndex")
    seq_total = tasks[task_id].get("sequenceTotal", 1)
    if seq_total and seq_total > 1 and seq_idx:
        seg_floor = int(round((seq_idx - 1) / seq_total * 100))
        seg_ceiling = int(round((seq_idx - 0.05) / seq_total * 100))
        target_max = max(seg_floor, seg_ceiling)
    else:
        target_max = 90
    if cur_prog < target_max:
        tasks[task_id]["progress"] = min(target_max, cur_prog + 1)
    current_step = str(tasks[task_id].get("step", "") or "")
    if "Plan " not in current_step:
        tasks[task_id]["step"] = f"Inférence GPU en cours ({tasks[task_id]['progress']}%)"


async def submit_and_wait_comfyui(
    graph: dict[str, Any],
    comfy_base: str,
    task_id: str,
    cancel_event: asyncio.Event,
    expected_prefix: str,
    *,
    tasks: dict[str, dict[str, Any]],
    poll_interval_sec: float = 1.5,
) -> Path:
    """Soumet un workflow à ComfyUI et attend sa complétion en gérant l'annulation."""
    httpx_mod = _current_httpx()
    req_body = {"prompt": graph, "client_id": f"worker_{task_id}"}

    try:
        async with httpx_mod.AsyncClient(timeout=15.0) as client:
            r = await client.post(f"{comfy_base}/prompt", json=req_body)
    except Exception as exc:
        raise RuntimeError(f"Échec de soumission à ComfyUI ({comfy_base}): {exc}") from exc

    if r.status_code != 200:
        err_msg = r.text
        with contextlib.suppress(Exception):
            err_json = r.json()
            if isinstance(err_json, dict):
                if err_json.get("node_errors"):
                    err_msg = str(err_json["node_errors"])
                elif "error" in err_json:
                    err_msg = str(err_json["error"])
        raise RuntimeError(f"ComfyUI ({r.status_code}): {err_msg}")

    raw_res = r.json()
    res = raw_res if isinstance(raw_res, dict) else {}
    pid = res.get("prompt_id")
    if not isinstance(pid, str) or not pid:
        err = res.get("error") or res.get("node_errors") or "Pas de prompt_id retourné"
        raise RuntimeError(f"Erreur rejet ComfyUI: {err}")

    if task_id in tasks:
        tasks[task_id]["promptId"] = pid

    poll_count = 0
    async with httpx_mod.AsyncClient(timeout=5.0) as poll_client:
        while True:
            if cancel_event.is_set():
                with contextlib.suppress(Exception):
                    await poll_client.post(f"{comfy_base}/interrupt")
                raise asyncio.CancelledError("Annulée par l'utilisateur")

            try:
                hr = await poll_client.get(f"{comfy_base}/history/{pid}")
                raw_hist = hr.json() if hr.status_code == 200 else {}
                hist = raw_hist if isinstance(raw_hist, dict) else {}
            except Exception as exc:
                logger.warning("Erreur polling ComfyUI history: %s", exc)
                hist = {}

            item = hist.get(pid)
            if isinstance(item, dict):
                raw_status = item.get("status")
                status_obj = raw_status if isinstance(raw_status, dict) else {}
                status_str = str(status_obj.get("status_str") or "")
                if status_str != "success":
                    msgs = status_obj.get("messages", [])
                    raise RuntimeError(f"Échec du rendu ComfyUI ({status_str}): {msgs}")

                raw_out = item.get("outputs")
                outputs = raw_out if isinstance(raw_out, dict) else {}
                found_path = await asyncio.to_thread(
                    _locate_comfyui_output, outputs, expected_prefix
                )
                if not found_path:
                    raise FileNotFoundError(f"Rendu ComfyUI introuvable pour {pid}: {outputs}")
                return found_path

            poll_count += 1
            if poll_count % 2 == 0:
                _update_polling_progress(tasks, task_id)
            with contextlib.suppress(asyncio.TimeoutError, TimeoutError):
                await asyncio.wait_for(cancel_event.wait(), timeout=poll_interval_sec)
