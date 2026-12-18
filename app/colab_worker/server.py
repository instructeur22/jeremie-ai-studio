"""Serveur FastAPI du Worker Google Colab (app/colab_worker/server.py).

Expose l'ensemble des routes d'inférence, de contrôle et de streaming SSE
consommées par le backend local Jeremie AI Studio :
- GET /health
- GET /models
- POST /models/switch
- POST /infer
- GET /tasks/{task_id}/status
- POST /tasks/{task_id}/cancel
- POST /v1/chat/completions
- POST /v1/chat/cancel
- GET /files/{filename}
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import tempfile
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.local_worker.catalog import (
    AVAILABLE_MODELS,
    _discover_local_models,
    _get_bionic_endpoint,
    _resolve_bionic_model_target,
)
from app.local_worker.catalog import (
    _is_ltx25_ready as _is_ltx25_ready,
)
from app.local_worker.comfyui_client import (
    is_comfyui_available,
    load_workflow_graph,
    submit_and_wait_comfyui,
)
from app.local_worker.comfyui_runner import execute_comfyui_infer
from app.local_worker.graphs import (
    DEFAULT_NEGATIVE_PROMPT as DEFAULT_NEGATIVE_PROMPT,
)
from app.local_worker.graphs import (
    SILENT_LIPS_AUDIO_LINE as SILENT_LIPS_AUDIO_LINE,
)
from app.local_worker.graphs import (
    SILENT_LIPS_NEGATIVE_TOKENS as SILENT_LIPS_NEGATIVE_TOKENS,
)
from app.local_worker.graphs import (
    SILENT_LIPS_POSITIVE_TOKENS as SILENT_LIPS_POSITIVE_TOKENS,
)
from app.local_worker.graphs import (
    compute_ltx25_segment_frames as compute_ltx25_segment_frames,
)
from app.local_worker.graphs import (
    compute_upscale_dimensions as compute_upscale_dimensions,
)
from app.local_worker.graphs import (
    compute_wan_segment_frames as compute_wan_segment_frames,
)
from app.local_worker.graphs import (
    configure_acestep_graph as configure_acestep_graph,
)
from app.local_worker.graphs import (
    configure_flashvsr_graph as configure_flashvsr_graph,
)
from app.local_worker.graphs import (
    configure_flux2_klein_graph as configure_flux2_klein_graph,
)
from app.local_worker.graphs import (
    configure_ltx25_graph as configure_ltx25_graph,
)
from app.local_worker.graphs import (
    configure_minimax_h3_graph as configure_minimax_h3_graph,
)
from app.local_worker.graphs import (
    configure_noctq_graph as configure_noctq_graph,
)
from app.local_worker.graphs import (
    configure_noctq_multiref_edit_graph as configure_noctq_multiref_edit_graph,
)
from app.local_worker.graphs import (
    configure_wan22_graph as configure_wan22_graph,
)
from app.local_worker.graphs import (
    configure_zimage_turbo_graph as configure_zimage_turbo_graph,
)
from app.local_worker.graphs import (
    resolve_effective_steps as resolve_effective_steps,
)
from app.local_worker.graphs import (
    should_use_silent_lips as should_use_silent_lips,
)
from app.local_worker.graphs import (
    split_wan_durations as split_wan_durations,
)
from app.local_worker.lipsync_runner import execute_lipsync_infer
from app.local_worker.media_io import (
    _SAFE_MEDIA_SUFFIXES as _SAFE_MEDIA_SUFFIXES,
)
from app.local_worker.media_io import (
    _STUDIO_ASSETS_DIR as _STUDIO_ASSETS_DIR,
)
from app.local_worker.media_io import (
    _STUDIO_OUTPUTS_DIR as _STUDIO_OUTPUTS_DIR,
)
from app.local_worker.media_io import (
    _STUDIO_UPLOADS_DIR as _STUDIO_UPLOADS_DIR,
)
from app.local_worker.media_io import (
    _extract_media_candidates as _extract_media_candidates,
)
from app.local_worker.media_io import (
    _is_path_within_roots as _is_path_within_roots,
)
from app.local_worker.media_io import (
    _resolve_allowed_media_path as _resolve_allowed_media_path,
)
from app.local_worker.media_io import (
    _resolve_existing_output_file as _resolve_existing_output_file,
)
from app.local_worker.media_io import (
    _resolve_safe_output_path as _resolve_safe_output_path,
)
from app.local_worker.media_io import (
    _split_upscale_chunks as _split_upscale_chunks,
)
from app.local_worker.media_io import (
    _write_output_bytes as _write_output_bytes,
)
from app.local_worker.media_io import (
    make_valid_mp3 as make_valid_mp3,
)
from app.local_worker.media_io import (
    make_valid_mp4 as make_valid_mp4,
)
from app.local_worker.media_io import (
    make_valid_png as make_valid_png,
)
from app.local_worker.model_swapper import ModelSwapper
from app.local_worker.schemas import (
    ChatCancelRequest as ChatCancelRequest,
)
from app.local_worker.schemas import (
    ChatCompletionRequest as ChatCompletionRequest,
)
from app.local_worker.schemas import (
    ChatMessage as ChatMessage,
)
from app.local_worker.schemas import (
    InferRequest as InferRequest,
)
from app.local_worker.schemas import (
    SwitchModelRequest as SwitchModelRequest,
)
from app.local_worker.upscale_runner import execute_upscale_infer

logger = logging.getLogger(__name__)

_COMFYUI_DIR = Path(os.environ.get("COMFYUI_DIR") or (Path.home() / "ComfyUI"))
_ALLOWED_PIPELINE_KWARGS = frozenset(
    {
        "num_inference_steps",
        "guidance_scale",
        "num_frames",
        "fps",
        "strength",
        "eta",
        "clip_skip",
    }
)


def create_worker_app(
    model_swapper: ModelSwapper | None = None,
    storage_dir: Path | None = None,
    worker_secret: str | None = None,
    idle_check_interval: float = 1.0,
    model_loaders: dict[str, Any] | None = None,
    simulation_mode: bool | None = None,
) -> FastAPI:
    """Fabrique d'application FastAPI pour le worker Google Colab."""
    swapper = model_swapper or ModelSwapper()
    output_dir = storage_dir or (Path(tempfile.gettempdir()) / "colab_outputs")
    output_dir.mkdir(parents=True, exist_ok=True)
    secret = worker_secret or os.environ.get("COLAB_STUDIO_SECRET")
    loaders = model_loaders or {}
    sim_mode = (
        simulation_mode
        if simulation_mode is not None
        else (os.environ.get("COLAB_STUDIO_SIMULATION", "1" if not loaders else "0") == "1")
    )

    tasks: dict[str, dict[str, Any]] = {}
    cancel_events: dict[str, asyncio.Event] = {}
    background_tasks: set[asyncio.Task[Any]] = set()
    active_chat_cancels: set[str] = set()
    gpu_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop_event = asyncio.Event()

        async def _idle_checker():
            while not stop_event.is_set():
                try:
                    await asyncio.sleep(idle_check_interval)
                    busy = any(t.get("status") == "running" for t in tasks.values())
                    if not busy and not gpu_lock.locked():
                        swapper.check_idle_timeout()
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.debug("Erreur lors de la vérification d'inactivité du worker : %s", exc)

        checker_task = asyncio.create_task(_idle_checker())
        try:
            yield
        finally:
            stop_event.set()
            checker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await checker_task
            for bg_task in list(background_tasks):
                bg_task.cancel()
            if background_tasks:
                await asyncio.gather(*background_tasks, return_exceptions=True)

    app = FastAPI(title="Jeremie AI Studio Worker", version="1.0.0", lifespan=lifespan)

    origins = [f"http://{h}:{p}" for h in ("localhost", "127.0.0.1") for p in (5173, 8000, 8190)]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        """Intercepte les requêtes pour vérifier le secret du worker."""
        if request.method == "OPTIONS":
            return await call_next(request)

        if secret:
            auth = request.headers.get("authorization", "")
            x_sec = request.headers.get("x-colab-secret", "")
            bearer = auth[7:].strip() if auth.startswith("Bearer ") else ""
            authorized = (
                bool(x_sec) and hmac.compare_digest(x_sec, secret)
            ) or (
                bool(bearer) and hmac.compare_digest(bearer, secret)
            )
            if not authorized:
                return JSONResponse(status_code=401, content={"detail": "Non autorisé"})
        return await call_next(request)

    @app.get("/health")
    async def health_check() -> dict[str, Any]:
        """Retourne l'état de santé et la télémétrie GPU/VRAM du worker."""
        return {"status": "ok", **swapper.get_telemetry()}

    @app.get("/models")
    async def list_models() -> list[dict[str, Any]]:
        """Retourne uniquement les modèles locaux réels (ou catalogue complet en simulation)."""
        if sim_mode:
            return AVAILABLE_MODELS
        return await asyncio.to_thread(_discover_local_models)

    def _prepare_pipeline_kwargs(p: InferRequest) -> dict[str, Any]:
        """Convertit les paramètres de requête en arguments pour le pipeline d'inférence."""
        raw = dict(p.parameters)
        ratio = raw.pop("aspectRatio", "1:1")
        raw.pop("duration", None)
        res = raw.pop("resolution", None)
        tbl: dict[str, dict[str, tuple[int, int]]] = {
            "16:9": {
                "512x512": (512, 288),
                "768x768": (768, 432),
                "1024x1024": (1024, 576),
                "480p": (854, 480),
                "720p": (1280, 720),
                "1080p": (1920, 1080),
                "4K": (3840, 2160),
            },
            "9:16": {
                "512x512": (288, 512),
                "768x768": (432, 768),
                "1024x1024": (576, 1024),
                "480p": (480, 854),
                "720p": (720, 1280),
                "1080p": (1080, 1920),
                "4K": (2160, 3840),
            },
            "4:3": {"512x512": (512, 384), "768x768": (768, 576), "1024x1024": (1024, 768)},
            "3:4": {"512x512": (384, 512), "768x768": (576, 768), "1024x1024": (768, 1024)},
            "1:1": {
                "512x512": (512, 512),
                "768x768": (768, 768),
                "1024x1024": (1024, 1024),
                "480p": (480, 480),
                "720p": (720, 720),
                "1080p": (1080, 1080),
            },
        }
        fb = {"16:9": (1024, 576), "9:16": (576, 1024), "4:3": (1024, 768), "3:4": (768, 1024)}
        wh = tbl.get(ratio, {}).get(res) or fb.get(ratio, (1024, 1024))
        kw: dict[str, Any] = {"width": wh[0], "height": wh[1]}
        for key in _ALLOWED_PIPELINE_KWARGS:
            if key in raw and raw[key] is not None:
                kw[key] = raw[key]
        raw_seed = raw.get("seed")
        if isinstance(raw_seed, int) and not isinstance(raw_seed, bool) and raw_seed > 0:
            with contextlib.suppress(ImportError):
                import torch

                kw["generator"] = torch.Generator().manual_seed(raw_seed)
        if p.prompt:
            kw["prompt"] = p.prompt
        if p.negativePrompt:
            kw["negative_prompt"] = p.negativePrompt
        return kw

    @app.post("/models/switch")
    async def switch_model(payload: SwitchModelRequest) -> dict[str, Any]:
        """Charge ou permute le modèle actif en VRAM sous verrou GPU."""
        async with gpu_lock:
            swapper.ensure_model(payload.modelId, load_fn=loaders.get(payload.modelId))
        return {"status": "ok", "activeModel": payload.modelId}

    async def _is_comfyui_available() -> bool:
        return await is_comfyui_available()

    def _load_workflow_graph(wf_path: Path) -> dict[str, Any]:
        return load_workflow_graph(wf_path)

    async def _submit_and_wait_comfyui(
        graph: dict[str, Any],
        comfy_base: str,
        task_id: str,
        cancel_event: asyncio.Event,
        expected_prefix: str,
    ) -> Path:
        return await submit_and_wait_comfyui(
            graph, comfy_base, task_id, cancel_event, expected_prefix, tasks=tasks
        )

    async def _execute_comfyui_infer(
        task_id: str,
        payload: InferRequest,
        file_path: Path,
        cancel_event: asyncio.Event,
        *,
        skip_postprocess: bool = False,
    ) -> None:
        await execute_comfyui_infer(
            task_id=task_id,
            payload=payload,
            file_path=file_path,
            cancel_event=cancel_event,
            output_dir=output_dir,
            tasks=tasks,
            skip_postprocess=skip_postprocess,
            submit_fn=_submit_and_wait_comfyui,
        )

    async def _execute_upscale_infer(
        task_id: str,
        payload: InferRequest,
        file_path: Path,
        cancel_event: asyncio.Event,
    ) -> None:
        await execute_upscale_infer(
            task_id=task_id,
            payload=payload,
            file_path=file_path,
            cancel_event=cancel_event,
            output_dir=output_dir,
            tasks=tasks,
            is_comfyui_available=_is_comfyui_available,
            load_workflow_graph=_load_workflow_graph,
            submit_and_wait_comfyui=_submit_and_wait_comfyui,
        )

    async def _execute_lipsync_infer(
        task_id: str,
        payload: InferRequest,
        file_path: Path,
        cancel_event: asyncio.Event,
    ) -> None:
        await execute_lipsync_infer(
            task_id=task_id,
            payload=payload,
            file_path=file_path,
            cancel_event=cancel_event,
            output_dir=output_dir,
            tasks=tasks,
            sim_mode=sim_mode,
            is_comfyui_available=_is_comfyui_available,
            execute_comfyui_infer=_execute_comfyui_infer,
        )

    async def _execute_inference_task(task_id: str, payload: InferRequest) -> None:
        """Exécute une tâche d'inférence en arrière-plan sous verrou GPU."""
        cancel_event = cancel_events[task_id]
        tasks[task_id]["status"] = "running"
        total_steps = max(1, payload.steps or 5)

        try:
            async with gpu_lock:
                mid = (payload.modelId or "").lower()
                mtype = (payload.type or "").lower()
                is_upscale = (
                    mtype == "upscale"
                    or "upscale" in mid
                    or "topaz" in mid
                    or "esrgan" in mid
                    or "ultrasharp" in mid
                    or "seedvr" in mid
                    or "flashvsr" in mid
                )
                is_lipsync = mtype in {"lipsync", "lip_sync"} or mid in {
                    "latentsync",
                    "liveportrait",
                    "wav2lip",
                    "infinitetalk",
                    "wan2.2-s2v",
                    "wan-2.2-s2v",
                }

                if is_upscale:
                    src_val = (
                        payload.references.get("upscaleSource")
                        or payload.references.get("upscaleSourceFilename")
                        or (payload.references.get("videoRefs") or [None])[0]
                        or (payload.references.get("imageRefs") or [None])[0]
                        or ""
                    )
                    is_src_video = payload.references.get("upscaleSourceType") == "video" or any(
                        str(src_val).lower().endswith(vext)
                        for vext in (".mp4", ".mov", ".webm", ".mkv", ".avi")
                    )
                    ext = ".mp4" if is_src_video else ".png"
                    pipeline = None
                else:
                    from app.services.task_kind import is_audio_task as _is_audio_task
                    from app.services.task_kind import is_video_task as _is_video_task

                    loader = loaders.get(payload.modelId)
                    pipeline = swapper.ensure_model(payload.modelId, load_fn=loader)
                    is_audio = _is_audio_task(payload.type, payload.modelId, AVAILABLE_MODELS)
                    is_video = (not is_audio) and _is_video_task(
                        payload.type, payload.modelId, AVAILABLE_MODELS
                    )
                    ext = ".mp4" if is_video else (".mp3" if is_audio else ".png")

                filename = f"{task_id}{ext}"
                await asyncio.to_thread(output_dir.mkdir, parents=True, exist_ok=True)
                file_path = _resolve_safe_output_path(output_dir, filename)
                await asyncio.to_thread(file_path.parent.mkdir, parents=True, exist_ok=True)

                if not sim_mode:
                    if is_upscale:
                        await _execute_upscale_infer(task_id, payload, file_path, cancel_event)
                    elif callable(pipeline):
                        tasks[task_id]["step"] = 1
                        tasks[task_id]["progress"] = 50

                        def _run_real_infer():
                            kw = _prepare_pipeline_kwargs(payload)
                            if hasattr(pipeline, "callback_on_step_end"):

                                def _cb(p, s, t, cb_kw):
                                    if cancel_event.is_set():
                                        p._interrupt = True
                                    return cb_kw

                                kw["callback_on_step_end"] = _cb

                            out = pipeline(**kw)
                            if cancel_event.is_set():
                                return
                            if hasattr(out, "images") and out.images:
                                out.images[0].save(file_path)
                            elif hasattr(out, "frames") and out.frames:
                                from diffusers.utils import export_to_video

                                v_frames = out.frames
                                vid = v_frames[0] if isinstance(v_frames[0], list) else v_frames
                                export_to_video(vid, output_video_path=str(file_path), fps=8)
                            elif hasattr(out, "save"):
                                out.save(file_path)
                            elif isinstance(out, bytes):
                                file_path.write_bytes(out)
                            if not file_path.exists():
                                raise RuntimeError(f"Aucun fichier produit pour {payload.taskId}")

                        await asyncio.to_thread(_run_real_infer)
                    elif is_lipsync:
                        await _execute_lipsync_infer(task_id, payload, file_path, cancel_event)
                    else:
                        comfy_ok = await _is_comfyui_available()
                        comfy_keys = (
                            "minimax",
                            "noctq",
                            "qwen",
                            "flux",
                            "wan",
                            "cogvideo",
                            "ltx",
                            "z-image",
                            "zimage",
                            "klein",
                            "acestep",
                            "ace-step",
                        )
                        is_comfy_model = any(k in payload.modelId.lower() for k in comfy_keys)
                        if comfy_ok and is_comfy_model:
                            await _execute_comfyui_infer(task_id, payload, file_path, cancel_event)
                        else:
                            msg = (
                                f"Modèle {payload.modelId} indisponible en mode réel "
                                f"(ComfyUI actif: {comfy_ok})"
                            )
                            raise ValueError(msg)
                else:
                    for step in range(1, total_steps + 1):
                        if cancel_event.is_set() or tasks[task_id].get("status") == "cancelled":
                            tasks[task_id]["status"] = "cancelled"
                            tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                            return
                        await asyncio.sleep(0.04)
                        tasks[task_id]["step"] = step
                        tasks[task_id]["totalSteps"] = total_steps
                        tasks[task_id]["progress"] = int(round(step / total_steps * 100))

                    if ext == ".png":
                        valid_bytes = make_valid_png()
                    elif ext in {".mp3", ".wav"}:
                        valid_bytes = make_valid_mp3()
                    else:
                        valid_bytes = make_valid_mp4()
                    _write_output_bytes(file_path, valid_bytes)

            if cancel_event.is_set() or tasks[task_id].get("status") == "cancelled":
                tasks[task_id]["status"] = "cancelled"
                tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                return

            tasks[task_id]["status"] = "completed"
            tasks[task_id]["progress"] = 100
            tasks[task_id]["artifactUri"] = filename
            tasks[task_id]["outputUrl"] = f"/files/{filename}"

        except asyncio.CancelledError:
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
            return

        except Exception as exc:
            if "out of memory" in str(exc).lower():
                swapper.evict_vram()
            logger.exception("Erreur durant l'inférence tâche %s : %s", task_id, exc)
            tasks[task_id]["status"] = "failed"
            tasks[task_id]["error"] = str(exc)
            tasks[task_id]["errorMessage"] = str(exc)

    @app.post("/infer")
    async def infer(payload: InferRequest) -> dict[str, Any]:
        """Crée et lance une tâche asynchrone de génération multimédia."""
        task_id = payload.taskId or f"task_{uuid.uuid4().hex[:12]}"
        existing = tasks.get(task_id)
        if existing and existing.get("status") in {"pending", "running"}:
            raise HTTPException(
                status_code=409,
                detail=f"Une tâche active existe déjà avec l'identifiant '{task_id}'",
            )
        cancel_event = asyncio.Event()
        cancel_events[task_id] = cancel_event

        tasks[task_id] = {
            "taskId": task_id,
            "status": "pending",
            "progress": 0,
            "step": 0,
            "totalSteps": payload.steps or 5,
            "outputUrl": None,
            "artifactUri": None,
            "error": None,
            "errorMessage": None,
            "createdAt": time.time(),
        }

        bg_task = asyncio.create_task(_execute_inference_task(task_id, payload))
        background_tasks.add(bg_task)
        bg_task.add_done_callback(background_tasks.discard)
        return {"taskId": task_id, "status": "pending"}

    @app.get("/tasks/{task_id}/status")
    async def get_task_status(task_id: str) -> dict[str, Any]:
        """Retourne l'état courant et la progression d'une tâche d'inférence."""
        if task_id not in tasks:
            raise HTTPException(status_code=404, detail="Tâche introuvable")
        return tasks[task_id]

    @app.post("/tasks/{task_id}/cancel")
    async def cancel_task(task_id: str) -> dict[str, Any]:
        """Signale l'annulation d'une tâche d'inférence multimédia."""
        if task_id in cancel_events:
            cancel_events[task_id].set()
        if task_id in tasks:
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
        return {"status": "cancelled", "taskId": task_id}

    @app.get("/files/{filename}")
    async def download_file(filename: str) -> FileResponse:
        """Sert un fichier généré sécurisé depuis le répertoire de sortie."""
        clean_name = filename.strip().lstrip("/")
        if ".." in clean_name or "/" in clean_name or "\\" in clean_name:
            raise HTTPException(status_code=400, detail="Chemin de fichier interdit")

        file_path = _resolve_existing_output_file(output_dir, clean_name)
        if file_path is None:
            raise HTTPException(status_code=404, detail="Fichier introuvable sur le worker")

        if clean_name.endswith(".mp4"):
            media_type = "video/mp4"
        elif clean_name.endswith(".mp3"):
            media_type = "audio/mpeg"
        elif clean_name.endswith(".wav"):
            media_type = "audio/wav"
        else:
            media_type = "image/png"
        return FileResponse(file_path, media_type=media_type, filename=clean_name)

    @app.post("/v1/chat/cancel")
    async def cancel_chat(payload: ChatCancelRequest) -> dict[str, str]:
        """Enregistre l'annulation d'une session de chat conversationnel."""
        active_chat_cancels.add(payload.requestId)
        return {"status": "cancelled", "requestId": payload.requestId}

    @app.post("/v1/chat/completions")
    async def chat_completions(payload: ChatCompletionRequest, request: Request) -> Any:
        """Génère une complétion de chat LLM en mode direct ou streaming SSE."""
        request_id = payload.requestId or f"chat_{uuid.uuid4().hex[:10]}"
        last_user_msg = payload.messages[-1].content if payload.messages else "Bonjour"
        summary = last_user_msg[:40] + "..." if len(last_user_msg) > 40 else last_user_msg

        # Intégration transparente de Bionic (LM Studio local) sauf si loader custom injecté
        has_custom_loader = bool(loaders.get(payload.model))
        bionic_base, bionic_models = (
            (None, []) if has_custom_loader else await _get_bionic_endpoint()
        )
        if bionic_base and bionic_models:
            target_model = _resolve_bionic_model_target(payload.model, bionic_models)
            req_temp = getattr(payload, "temperature", None)
            req_max_tok = getattr(payload, "max_tokens", None)
            req_body: dict[str, Any] = {
                "model": target_model,
                "messages": [m.model_dump() for m in payload.messages],
                "temperature": req_temp if req_temp is not None else 0.7,
                "max_tokens": req_max_tok if req_max_tok else 1500,
            }

            if not payload.stream:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    resp = await client.post(f"{bionic_base}/chat/completions", json=req_body)
                    if resp.status_code != 200:
                        raise HTTPException(
                            status_code=502,
                            detail=f"Erreur Bionic ({resp.status_code}): {resp.text[:300]}",
                        )
                    res_json = resp.json()
                    for c in res_json.get("choices", []):
                        msg_obj = c.get("message", {})
                        if not msg_obj.get("content") and msg_obj.get("reasoning_content"):
                            msg_obj["content"] = msg_obj["reasoning_content"]
                    return res_json

            async def bionic_stream_generator() -> AsyncGenerator[str, None]:
                req_body["stream"] = True
                try:
                    async with httpx.AsyncClient(timeout=180.0) as client:
                        try:
                            async with client.stream(
                                "POST", f"{bionic_base}/chat/completions", json=req_body
                            ) as resp:
                                if resp.status_code != 200:
                                    err_body = await resp.aread()
                                    err_text = err_body.decode("utf-8", errors="replace")[:300]
                                    raise RuntimeError(
                                        f"HTTP {resp.status_code}: {err_text}"
                                    )
                                async for line in resp.aiter_lines():
                                    if (
                                        request_id in active_chat_cancels
                                        or await request.is_disconnected()
                                    ):
                                        return
                                    trimmed = line.strip()
                                    if not trimmed:
                                        continue
                                    yield f"{trimmed}\n\n"
                        except Exception as exc:
                            logger.warning("Erreur flux Bionic: %s", exc)
                            err_choice = {
                                "index": 0,
                                "delta": {"content": f" [Erreur Bionic: {exc}]"},
                                "finish_reason": "error",
                            }
                            err_chunk = {
                                "id": request_id,
                                "object": "chat.completion.chunk",
                                "created": int(time.time()),
                                "model": payload.model,
                                "choices": [err_choice],
                            }
                            yield f"data: {json.dumps(err_chunk)}\n\n"
                            yield "data: [DONE]\n\n"
                finally:
                    active_chat_cancels.discard(request_id)

            return StreamingResponse(
                bionic_stream_generator(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
            )

        if not payload.stream:
            async with gpu_lock:
                chat_model = swapper.ensure_model(payload.model, load_fn=loaders.get(payload.model))
                content = f"Voici une réponse synthétisée par {payload.model} pour : « {summary} »."
                if callable(chat_model) and not sim_mode:
                    prompt_in = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
                    try:
                        res = await asyncio.to_thread(chat_model, prompt_in, max_new_tokens=150)
                        if isinstance(res, list) and res and "generated_text" in res[0]:
                            content = res[0]["generated_text"].replace(prompt_in, "").strip()
                        else:
                            content = str(res)
                    except Exception as exc:
                        if "out of memory" in str(exc).lower():
                            swapper.evict_vram()
                        raise
            msg = {"role": "assistant", "content": content}
            choice = {"index": 0, "message": msg, "finish_reason": "stop"}
            return {
                "id": request_id,
                "object": "chat.completion",
                "created": int(time.time()),
                "model": payload.model,
                "choices": [choice],
            }

        async def chat_stream_generator() -> AsyncGenerator[str, None]:
            """Générateur asynchrone émettant les blocs SSE d'une complétion de chat."""
            async with gpu_lock:
                try:
                    chat_model = swapper.ensure_model(
                        payload.model, load_fn=loaders.get(payload.model)
                    )
                    words = [
                        "Bonjour",
                        " ! ",
                        "Voici",
                        " une",
                        " réponse",
                        " synthétisée",
                        " pour",
                        f" « {summary} »",
                        " par",
                        " le",
                        " worker",
                        " distant",
                        " Colab.",
                    ]
                    if callable(chat_model) and not sim_mode:
                        from threading import Thread

                        if request_id in active_chat_cancels or await request.is_disconnected():
                            return
                        prompt_in = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
                        tok = getattr(chat_model, "tokenizer", None)
                        streamer_cls = None
                        criteria_base = object
                        criteria_list_cls = list
                        if tok is not None:
                            custom_streamer = getattr(
                                tok, "TextIteratorStreamer", None
                            ) or getattr(chat_model, "TextIteratorStreamer", None)
                            if custom_streamer is not None:
                                streamer_cls = custom_streamer
                            else:
                                try:
                                    from transformers import TextIteratorStreamer
                                    from transformers.generation import (
                                        StoppingCriteria,
                                        StoppingCriteriaList,
                                    )

                                    streamer_cls = TextIteratorStreamer
                                    criteria_base = StoppingCriteria
                                    criteria_list_cls = StoppingCriteriaList
                                except ImportError:
                                    streamer_cls = None

                        if tok is not None and streamer_cls is not None:

                            class CancelCriteria(criteria_base):
                                """Critère d'interruption pour inférence avec tokenizer."""

                                def __call__(self, input_ids=None, scores=None, **kw):
                                    """Retourne True si une annulation est active."""
                                    return request_id in active_chat_cancels

                            streamer = streamer_cls(tok, skip_prompt=True, skip_special_tokens=True)
                            crit = criteria_list_cls([CancelCriteria()])
                            gen_kw = {
                                "max_new_tokens": 150,
                                "streamer": streamer,
                                "stopping_criteria": crit,
                            }
                            loop = asyncio.get_running_loop()
                            q: asyncio.Queue[tuple[str | None, Exception | None]] = asyncio.Queue()

                            def _worker():
                                """Thread de calcul pour la génération avec streamer."""
                                try:
                                    chat_model(prompt_in, **gen_kw)
                                except Exception as th_err:
                                    if "out of memory" in str(th_err).lower():
                                        swapper.evict_vram()
                                    loop.call_soon_threadsafe(q.put_nowait, (None, th_err))
                                finally:
                                    streamer.end()

                            def _stream_reader():
                                """Thread de lecture des tokens émis par le streamer."""
                                try:
                                    for token in streamer:
                                        if request_id in active_chat_cancels:
                                            break
                                        loop.call_soon_threadsafe(q.put_nowait, (token, None))
                                except Exception as s_err:
                                    loop.call_soon_threadsafe(q.put_nowait, (None, s_err))
                                finally:
                                    loop.call_soon_threadsafe(q.put_nowait, (None, None))

                            th_m = Thread(target=_worker, daemon=True)
                            th_s = Thread(target=_stream_reader, daemon=True)
                            th_m.start()
                            th_s.start()
                            try:
                                while True:
                                    if (
                                        request_id in active_chat_cancels
                                        or await request.is_disconnected()
                                    ):
                                        return
                                    try:
                                        token, err = await asyncio.wait_for(q.get(), timeout=60.0)
                                    except asyncio.TimeoutError:
                                        msg = "\n[Erreur: délai de génération dépassé]"
                                        ec = {
                                            "index": 0,
                                            "delta": {"content": msg},
                                            "finish_reason": "error",
                                        }
                                        echunk = {
                                            "id": request_id,
                                            "object": "chat.completion.chunk",
                                            "created": int(time.time()),
                                            "model": payload.model,
                                            "choices": [ec],
                                        }
                                        yield f"data: {json.dumps(echunk)}\n\n"
                                        yield "data: [DONE]\n\n"
                                        return
                                    if err is not None:
                                        raise err
                                    if token is None:
                                        break
                                    choice = {
                                        "index": 0,
                                        "delta": {"content": token},
                                        "finish_reason": None,
                                    }
                                    chunk = {
                                        "id": request_id,
                                        "object": "chat.completion.chunk",
                                        "created": int(time.time()),
                                        "model": payload.model,
                                        "choices": [choice],
                                    }
                                    yield f"data: {json.dumps(chunk)}\n\n"
                            finally:
                                active_chat_cancels.add(request_id)
                                streamer.end()
                                was_c = False
                                for th in (th_m, th_s):
                                    while th.is_alive():
                                        fut = loop.run_in_executor(None, th.join, 0.5)
                                        while not fut.done():
                                            try:
                                                await asyncio.shield(fut)
                                            except asyncio.CancelledError:
                                                was_c = True
                                if was_c:
                                    raise asyncio.CancelledError()
                            yield "data: [DONE]\n\n"
                            return

                        class NoTokCancelCriteria:
                            """Critère d'interruption pour inférence sans tokenizer."""

                            def __call__(self, input_ids=None, scores=None, **kw):
                                """Retourne True si une annulation est active."""
                                return request_id in active_chat_cancels

                        crit_no_tok = [NoTokCancelCriteria()]
                        loop = asyncio.get_running_loop()
                        res_holder: dict[str, Any] = {}
                        err_holder: dict[str, Exception] = {}

                        def _no_tok_worker():
                            """Thread de calcul exécutant le modèle sans tokenizer."""
                            try:
                                try:
                                    res_holder["res"] = chat_model(
                                        prompt_in, max_new_tokens=150, stopping_criteria=crit_no_tok
                                    )
                                except TypeError as exc:
                                    if "stopping_criteria" not in str(exc):
                                        raise
                                    res_holder["res"] = chat_model(prompt_in, max_new_tokens=150)
                            except Exception as th_exc:
                                if "out of memory" in str(th_exc).lower():
                                    swapper.evict_vram()
                                err_holder["err"] = th_exc

                        th_no_tok = Thread(target=_no_tok_worker, daemon=True)
                        th_no_tok.start()
                        cancelled = False
                        try:
                            while th_no_tok.is_alive():
                                if (
                                    request_id in active_chat_cancels
                                    or await request.is_disconnected()
                                ):
                                    cancelled = True
                                    active_chat_cancels.add(request_id)
                                    return
                                await asyncio.sleep(0.04)
                            if "err" in err_holder:
                                raise err_holder["err"]
                            res = res_holder.get("res")
                            if isinstance(res, list) and res and "generated_text" in res[0]:
                                txt = res[0]["generated_text"].replace(prompt_in, "").strip()
                                words = [w + " " for w in txt.split()]
                        except (Exception, asyncio.CancelledError):
                            cancelled = True
                            active_chat_cancels.add(request_id)
                            raise
                        finally:
                            if cancelled:
                                active_chat_cancels.add(request_id)
                            was_c_no_tok = False
                            while th_no_tok.is_alive():
                                fut = loop.run_in_executor(None, th_no_tok.join, 0.5)
                                while not fut.done():
                                    try:
                                        await asyncio.shield(fut)
                                    except asyncio.CancelledError:
                                        was_c_no_tok = True
                            if was_c_no_tok:
                                raise asyncio.CancelledError()

                    for word in words:
                        if request_id in active_chat_cancels or await request.is_disconnected():
                            logger.info("Chat LLM annulé pour %s.", request_id)
                            return

                        choice = {
                            "index": 0,
                            "delta": {"content": word},
                            "finish_reason": None,
                        }
                        chunk = {
                            "id": request_id,
                            "object": "chat.completion.chunk",
                            "created": int(time.time()),
                            "model": payload.model,
                            "choices": [choice],
                        }
                        yield f"data: {json.dumps(chunk)}\n\n"
                        await asyncio.sleep(0.04)

                    yield "data: [DONE]\n\n"
                finally:
                    active_chat_cancels.discard(request_id)

        return StreamingResponse(
            chat_stream_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    return app
