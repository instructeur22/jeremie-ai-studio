"""Proxy et streaming SSE pour /v1/chat/completions (Bionic/LM Studio et modèles locaux)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
import threading
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import anyio
from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from app.local_worker import catalog
from app.local_worker.catalog import (
    _current_httpx,
    _get_bionic_endpoint,
    _resolve_bionic_model_target,
)
from app.local_worker.model_swapper import ModelSwapper
from app.local_worker.schemas import ChatCompletionRequest

logger = logging.getLogger(__name__)
_DEFAULT_GET_BIONIC_ENDPOINT = _get_bionic_endpoint
_DEFAULT_RESOLVE_BIONIC_MODEL_TARGET = _resolve_bionic_model_target


def _resolve_catalog_callable(attr_name: str, local_fn: Any, default_fn: Any) -> Any:
    """Résout dynamiquement un helper catalogue en honorant les monkeypatches de tests."""
    if local_fn is not default_fn:
        return local_fn
    cat_fn = getattr(catalog, attr_name, default_fn)
    if cat_fn is not default_fn:
        return cat_fn
    for mod_name in ("app.local_worker.server", "app.colab_worker.server"):
        mod = sys.modules.get(mod_name)
        mod_fn = getattr(mod, attr_name, default_fn) if mod is not None else default_fn
        if mod_fn is not default_fn:
            return mod_fn
    return default_fn


def _evict_if_oom(swapper: ModelSwapper, exc: BaseException) -> None:
    """Évince la VRAM sur OOM sans jamais masquer l'exception d'inférence initiale."""
    if "out of memory" in str(exc).lower():
        try:
            swapper.evict_vram()
        except Exception:
            logger.exception("Échec de l'éviction VRAM après OOM")


def _extract_generated_text(res: Any, prompt_in: str) -> str | None:
    """Extrait le texte généré d'une réponse transformers si le format est valide."""
    if (
        isinstance(res, list)
        and res
        and isinstance(res[0], dict)
        and isinstance(res[0].get("generated_text"), str)
    ):
        return res[0]["generated_text"].removeprefix(prompt_in).strip()
    return None


def _sse_chunk(
    request_id: str, model: str, content: str, finish_reason: str | None = None
) -> str:
    chunk = {
        "id": request_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"content": content},
                "finish_reason": finish_reason,
            }
        ],
    }
    return f"data: {json.dumps(chunk)}\n\n"


async def _join_threads_shielded(
    loop: asyncio.AbstractEventLoop, *threads: threading.Thread
) -> None:
    was_cancelled = False
    with anyio.CancelScope(shield=True):
        for th in threads:
            while th.is_alive():
                fut = loop.run_in_executor(None, th.join, 0.5)
                while not fut.done():
                    try:
                        await asyncio.shield(fut)
                    except asyncio.CancelledError:
                        was_cancelled = True
    if was_cancelled:
        raise asyncio.CancelledError()


def _resolve_streamer_tools(chat_model: Any) -> tuple[Any, Any, type, Any]:
    tok = getattr(chat_model, "tokenizer", None)
    if tok is None:
        return None, None, object, list

    custom_streamer = getattr(tok, "TextIteratorStreamer", None) or getattr(
        chat_model, "TextIteratorStreamer", None
    )
    if custom_streamer is not None:
        return tok, custom_streamer, object, list

    try:
        from transformers import TextIteratorStreamer
        from transformers.generation import StoppingCriteria, StoppingCriteriaList

        return tok, TextIteratorStreamer, StoppingCriteria, StoppingCriteriaList
    except ImportError:
        return tok, None, object, list


async def _bionic_chat_response(
    *,
    payload: ChatCompletionRequest,
    request: Request,
    request_id: str,
    bionic_base: str,
    bionic_models: list[str],
    active_chat_cancels: set[str],
) -> Any:
    resolve_fn = _resolve_catalog_callable(
        "_resolve_bionic_model_target",
        _resolve_bionic_model_target,
        _DEFAULT_RESOLVE_BIONIC_MODEL_TARGET,
    )
    target_model = resolve_fn(payload.model, bionic_models)
    req_temp = getattr(payload, "temperature", None)
    req_max_tok = getattr(payload, "max_tokens", None)
    max_tokens = (
        req_max_tok
        if isinstance(req_max_tok, int) and not isinstance(req_max_tok, bool) and req_max_tok > 0
        else 1500
    )
    req_body: dict[str, Any] = {
        "model": target_model,
        "messages": [m.model_dump() for m in payload.messages],
        "temperature": req_temp if req_temp is not None else 0.7,
        "max_tokens": max_tokens,
    }
    httpx_mod = _current_httpx()

    if not payload.stream:
        try:
            async with httpx_mod.AsyncClient(timeout=180.0) as client:
                resp = await client.post(f"{bionic_base}/chat/completions", json=req_body)
                if resp.status_code != 200:
                    logger.warning(
                        "Erreur Bionic HTTP %s: %s", resp.status_code, resp.text[:300]
                    )
                    raise HTTPException(
                        status_code=502,
                        detail=f"Erreur Bionic (HTTP {resp.status_code})",
                    )
                res_json = resp.json()
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("Erreur communication Bionic: %s", exc)
            raise HTTPException(
                status_code=502,
                detail="Erreur de communication avec le service Bionic local.",
            ) from exc

        if not isinstance(res_json, dict) or not isinstance(res_json.get("choices"), list):
            logger.warning("Réponse JSON Bionic invalide: %r", res_json)
            raise HTTPException(
                status_code=502,
                detail="Réponse invalide du service Bionic local.",
            )
        for choice in res_json["choices"]:
            if not isinstance(choice, dict):
                continue
            msg_obj = choice.get("message")
            if isinstance(msg_obj, dict) and not msg_obj.get("content") and msg_obj.get(
                "reasoning_content"
            ):
                msg_obj["content"] = msg_obj["reasoning_content"]
        return res_json

    async def bionic_stream_generator() -> AsyncGenerator[str, None]:
        req_body["stream"] = True
        try:
            if request_id in active_chat_cancels or await request.is_disconnected():
                return
            async with httpx_mod.AsyncClient(timeout=180.0) as client:
                try:
                    async with client.stream(
                        "POST", f"{bionic_base}/chat/completions", json=req_body
                    ) as resp:
                        if resp.status_code != 200:
                            err_body = await resp.aread()
                            err_text = err_body.decode("utf-8", errors="replace")[:300]
                            logger.warning(
                                "Erreur flux Bionic HTTP %s: %s", resp.status_code, err_text
                            )
                            yield _sse_chunk(
                                request_id,
                                payload.model,
                                f" [Erreur Bionic: HTTP {resp.status_code}]",
                                finish_reason="error",
                            )
                            yield "data: [DONE]\n\n"
                            return
                        async for line in resp.aiter_lines():
                            if (
                                request_id in active_chat_cancels
                                or await request.is_disconnected()
                            ):
                                return
                            trimmed = line.strip()
                            if trimmed:
                                yield f"{trimmed}\n\n"
                except Exception as exc:
                    logger.warning("Erreur flux Bionic: %s", exc)
                    yield _sse_chunk(
                        request_id,
                        payload.model,
                        " [Erreur Bionic: service indisponible]",
                        finish_reason="error",
                    )
                    yield "data: [DONE]\n\n"
        finally:
            active_chat_cancels.discard(request_id)

    return StreamingResponse(
        bionic_stream_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


async def _stream_with_tokenizer(
    *,
    chat_model: Any,
    tok: Any,
    streamer_cls: Any,
    criteria_base: type,
    criteria_list_cls: Any,
    prompt_in: str,
    request_id: str,
    model_name: str,
    request: Request,
    swapper: ModelSwapper,
    active_chat_cancels: set[str],
) -> AsyncGenerator[str, None]:
    class CancelCriteria(criteria_base):
        """Critère d'interruption pour inférence avec tokenizer."""

        def __call__(self, input_ids: Any = None, scores: Any = None, **kw: Any) -> bool:
            """Retourne True si une annulation est active."""
            return request_id in active_chat_cancels

    streamer = streamer_cls(tok, skip_prompt=True, skip_special_tokens=True)
    gen_kw = {
        "max_new_tokens": 150,
        "streamer": streamer,
        "stopping_criteria": criteria_list_cls([CancelCriteria()]),
    }
    loop = asyncio.get_running_loop()
    q: asyncio.Queue[tuple[str | None, Exception | None]] = asyncio.Queue()

    def _worker() -> None:
        try:
            chat_model(prompt_in, **gen_kw)
        except Exception as th_err:
            loop.call_soon_threadsafe(q.put_nowait, (None, th_err))
            _evict_if_oom(swapper, th_err)
        finally:
            with contextlib.suppress(Exception):
                streamer.end()

    def _stream_reader() -> None:
        try:
            for token in streamer:
                if request_id in active_chat_cancels:
                    break
                loop.call_soon_threadsafe(q.put_nowait, (token, None))
        except Exception as s_err:
            loop.call_soon_threadsafe(q.put_nowait, (None, s_err))
        finally:
            loop.call_soon_threadsafe(q.put_nowait, (None, None))

    th_m = threading.Thread(target=_worker, daemon=True)
    th_s = threading.Thread(target=_stream_reader, daemon=True)
    try:
        th_m.start()
        th_s.start()
        while True:
            if request_id in active_chat_cancels or await request.is_disconnected():
                return
            try:
                token, err = await asyncio.wait_for(q.get(), timeout=60.0)
            except (asyncio.TimeoutError, TimeoutError):
                yield _sse_chunk(
                    request_id,
                    model_name,
                    "\n[Erreur: délai de génération dépassé]",
                    finish_reason="error",
                )
                yield "data: [DONE]\n\n"
                return
            if err is not None:
                raise err
            if token is None:
                break
            yield _sse_chunk(request_id, model_name, token)
    finally:
        active_chat_cancels.add(request_id)
        with contextlib.suppress(Exception):
            streamer.end()
        await _join_threads_shielded(loop, th_m, th_s)
    yield "data: [DONE]\n\n"


async def _run_no_tok_callable(
    *,
    chat_model: Any,
    prompt_in: str,
    request_id: str,
    request: Request,
    swapper: ModelSwapper,
    active_chat_cancels: set[str],
    default_words: list[str],
) -> list[str] | None:
    class NoTokCancelCriteria:
        """Critère d'interruption pour inférence sans tokenizer."""

        def __call__(self, input_ids: Any = None, scores: Any = None, **kw: Any) -> bool:
            """Retourne True si une annulation est active."""
            return request_id in active_chat_cancels

    crit_no_tok = [NoTokCancelCriteria()]
    loop = asyncio.get_running_loop()
    res_holder: dict[str, Any] = {}
    err_holder: dict[str, Exception] = {}

    def _no_tok_worker() -> None:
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
            err_holder["err"] = th_exc
            _evict_if_oom(swapper, th_exc)

    th_no_tok = threading.Thread(target=_no_tok_worker, daemon=True)
    cancelled = False
    try:
        th_no_tok.start()
        while th_no_tok.is_alive():
            if request_id in active_chat_cancels or await request.is_disconnected():
                cancelled = True
                active_chat_cancels.add(request_id)
                return None
            await asyncio.sleep(0.04)
    except (Exception, asyncio.CancelledError):
        cancelled = True
        active_chat_cancels.add(request_id)
        raise
    finally:
        if cancelled:
            active_chat_cancels.add(request_id)
        await _join_threads_shielded(loop, th_no_tok)

    if "err" in err_holder:
        raise err_holder["err"]
    extracted = _extract_generated_text(res_holder.get("res"), prompt_in)
    if extracted is not None:
        return [w + " " for w in extracted.split()]
    return default_words


async def handle_chat_completions(
    *,
    payload: ChatCompletionRequest,
    request: Request,
    loaders: dict[str, Any],
    swapper: ModelSwapper,
    gpu_lock: asyncio.Lock,
    sim_mode: bool,
    active_chat_cancels: set[str],
) -> Any:
    """Traite /v1/chat/completions (Bionic/LM Studio, modèle local ou simulation)."""
    request_id = payload.requestId or f"chat_{uuid.uuid4().hex[:10]}"
    last_user_msg = next(
        (m.content for m in reversed(payload.messages) if m.role == "user"),
        payload.messages[-1].content if payload.messages else "Bonjour",
    )
    summary = last_user_msg[:40] + "..." if len(last_user_msg) > 40 else last_user_msg

    has_custom_loader = bool(loaders.get(payload.model))
    get_bionic_fn = _resolve_catalog_callable(
        "_get_bionic_endpoint", _get_bionic_endpoint, _DEFAULT_GET_BIONIC_ENDPOINT
    )
    bionic_base, bionic_models = (
        (None, []) if (has_custom_loader or sim_mode) else await get_bionic_fn()
    )
    if bionic_base and bionic_models:
        return await _bionic_chat_response(
            payload=payload,
            request=request,
            request_id=request_id,
            bionic_base=bionic_base,
            bionic_models=bionic_models,
            active_chat_cancels=active_chat_cancels,
        )

    if not payload.stream:
        async with gpu_lock:
            if request_id in active_chat_cancels or await request.is_disconnected():
                active_chat_cancels.discard(request_id)
                raise HTTPException(status_code=499, detail="Requête annulée")
            chat_model = swapper.ensure_model(payload.model, load_fn=loaders.get(payload.model))
            content = f"Voici une réponse synthétisée par {payload.model} pour : « {summary} »."
            if callable(chat_model) and not sim_mode:
                prompt_in = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
                try:
                    res = await asyncio.to_thread(chat_model, prompt_in, max_new_tokens=150)
                    extracted = _extract_generated_text(res, prompt_in)
                    content = extracted if extracted is not None else str(res)
                except Exception as exc:
                    _evict_if_oom(swapper, exc)
                    raise
        choice = {
            "index": 0,
            "message": {"role": "assistant", "content": content},
            "finish_reason": "stop",
        }
        return {
            "id": request_id,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": payload.model,
            "choices": [choice],
        }

    async def chat_stream_generator() -> AsyncGenerator[str, None]:
        async with gpu_lock:
            try:
                if request_id in active_chat_cancels or await request.is_disconnected():
                    return
                chat_model = swapper.ensure_model(payload.model, load_fn=loaders.get(payload.model))
                words = [
                    "Bonjour", " ! ", "Voici", " une", " réponse", " synthétisée",
                    " pour", f" « {summary} »", " par", " le", " worker", " local.",
                ]
                if callable(chat_model) and not sim_mode:
                    prompt_in = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
                    tok, streamer_cls, criteria_base, criteria_list_cls = _resolve_streamer_tools(
                        chat_model
                    )
                    if tok is not None and streamer_cls is not None:
                        async for sse in _stream_with_tokenizer(
                            chat_model=chat_model,
                            tok=tok,
                            streamer_cls=streamer_cls,
                            criteria_base=criteria_base,
                            criteria_list_cls=criteria_list_cls,
                            prompt_in=prompt_in,
                            request_id=request_id,
                            model_name=payload.model,
                            request=request,
                            swapper=swapper,
                            active_chat_cancels=active_chat_cancels,
                        ):
                            yield sse
                        return

                    out_words = await _run_no_tok_callable(
                        chat_model=chat_model,
                        prompt_in=prompt_in,
                        request_id=request_id,
                        request=request,
                        swapper=swapper,
                        active_chat_cancels=active_chat_cancels,
                        default_words=words,
                    )
                    if out_words is None:
                        return
                    words = out_words

                for word in words:
                    if request_id in active_chat_cancels or await request.is_disconnected():
                        logger.info("Chat LLM annulé pour %s.", request_id)
                        return
                    yield _sse_chunk(request_id, payload.model, word)
                    await asyncio.sleep(0.04)
                yield "data: [DONE]\n\n"
            finally:
                active_chat_cancels.discard(request_id)

    return StreamingResponse(
        chat_stream_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
