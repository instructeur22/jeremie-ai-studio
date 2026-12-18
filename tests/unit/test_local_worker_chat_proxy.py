"""Tests unitaires exhaustifs pour app/local_worker/chat_proxy.py."""

from __future__ import annotations

import asyncio
import json
import sys
import types
from typing import Any

import pytest
from fastapi import HTTPException
from starlette.responses import StreamingResponse

from app.local_worker import catalog, chat_proxy
from app.local_worker import server as worker_server
from app.local_worker.model_swapper import ModelSwapper
from app.local_worker.schemas import ChatCompletionRequest, ChatMessage


class _DummySwapper(ModelSwapper):
    def __init__(self, *, fail_evict: bool = False) -> None:
        super().__init__()
        self.evicted = 0
        self.fail_evict = fail_evict

    def ensure_model(self, model_id: str, load_fn: Any = None) -> Any:
        return load_fn(model_id) if callable(load_fn) else None

    def evict_vram(self) -> None:
        self.evicted += 1
        if self.fail_evict:
            raise RuntimeError("evict failed")


def _make_request(*, disconnects: list[bool] | None = None) -> Any:
    seq = list(disconnects or [False])

    class _Req:
        async def is_disconnected(self) -> bool:
            return seq.pop(0) if len(seq) > 1 else seq[0]

    return _Req()


async def _collect_sse(resp: StreamingResponse) -> list[str]:
    out: list[str] = []
    async for chunk in resp.body_iterator:
        out.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
    return out


async def _async_val(val: Any) -> Any:
    return val


def test_resolve_catalog_callable_and_compat_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Honore les monkeypatches sur chat_proxy, catalog et app.local_worker.server."""
    default_fn = chat_proxy._DEFAULT_GET_BIONIC_ENDPOINT
    assert chat_proxy._resolve_catalog_callable("_get_bionic_endpoint", default_fn, default_fn) is (
        default_fn
    )

    def via_server() -> Any:
        return ("http://srv", ["m"])

    def via_catalog() -> Any:
        return ("http://cat", ["m"])

    def via_local() -> Any:
        return ("http://loc", ["m"])

    monkeypatch.setattr(worker_server, "_get_bionic_endpoint", via_server, raising=False)
    assert (
        chat_proxy._resolve_catalog_callable("_get_bionic_endpoint", default_fn, default_fn)
        is via_server
    )
    monkeypatch.setattr(catalog, "_get_bionic_endpoint", via_catalog)
    assert (
        chat_proxy._resolve_catalog_callable("_get_bionic_endpoint", default_fn, default_fn)
        is via_catalog
    )
    assert (
        chat_proxy._resolve_catalog_callable("_get_bionic_endpoint", via_local, default_fn)
        is via_local
    )


def test_extract_generated_text_and_streamer_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Couvre _extract_generated_text et _resolve_streamer_tools sur tous les cas."""
    assert chat_proxy._extract_generated_text([123], "p") is None
    assert chat_proxy._extract_generated_text([{"generated_text": None}], "p") is None
    assert chat_proxy._extract_generated_text([{"generated_text": "p ok"}], "p") == "ok"
    assert chat_proxy._resolve_streamer_tools(object()) == (None, None, object, list)

    class _Tok:
        pass

    class _FakeTIS:
        pass

    class _FakeSC:
        pass

    class _FakeSCL(list):
        pass

    model_tok = types.SimpleNamespace(tokenizer=_Tok())
    fake_tf = types.SimpleNamespace(TextIteratorStreamer=_FakeTIS)
    fake_gen = types.SimpleNamespace(StoppingCriteria=_FakeSC, StoppingCriteriaList=_FakeSCL)
    monkeypatch.setitem(sys.modules, "transformers", fake_tf)
    monkeypatch.setitem(sys.modules, "transformers.generation", fake_gen)
    tok, tis, sc, scl = chat_proxy._resolve_streamer_tools(model_tok)
    assert tok is model_tok.tokenizer and tis is _FakeTIS and sc is _FakeSC and scl is _FakeSCL

    monkeypatch.setitem(sys.modules, "transformers", None)
    assert chat_proxy._resolve_streamer_tools(model_tok) == (
        model_tok.tokenizer, None, object, list
    )


@pytest.mark.asyncio
async def test_bionic_non_stream_and_stream_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    """Couvre Bionic non-stream (succès, erreurs, JSON invalide) et SSE (succès/err/cancel)."""
    monkeypatch.setattr(
        catalog,
        "_get_bionic_endpoint",
        lambda: _async_val(("http://bionic/v1", ["qwen4"])),
    )

    class _Resp:
        def __init__(self, code: int, body: Any = None, lines: list[str] | None = None) -> None:
            self.status_code = code
            self._body = body
            self._lines = lines or []
            self.text = "backend error"

        def json(self) -> Any:
            return self._body

        async def aread(self) -> bytes:
            return b"stream failure"

        async def aiter_lines(self):
            for ln in self._lines:
                yield ln

    state: dict[str, Any] = {"mode": "ok_nonstream", "calls": []}

    class _Client:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, json: dict[str, Any]) -> _Resp:
            state["calls"].append(("POST", url, json))
            if state["mode"] == "http_err":
                return _Resp(500)
            if state["mode"] == "net_err":
                raise RuntimeError("boom")
            if state["mode"] == "bad_json":
                return _Resp(200, {"choices": None})
            return _Resp(
                200,
                {
                    "choices": [
                        "non-dict",
                        {"message": {"content": "", "reasoning_content": "raisonnement"}},
                    ]
                },
            )

        def stream(self, method: str, url: str, json: dict[str, Any]):
            state["calls"].append((method, url, json))
            mode = state["mode"]

            class _Ctx:
                async def __aenter__(self) -> _Resp:
                    if mode == "stream_http_err":
                        return _Resp(503)
                    if mode == "stream_net_err":
                        raise RuntimeError("socket reset")
                    return _Resp(200, lines=["", "data: ok1", "data: ok2"])

                async def __aexit__(self, *args: Any) -> None:
                    return None

            return _Ctx()

    monkeypatch.setattr(catalog, "httpx", types.SimpleNamespace(AsyncClient=_Client))

    payload_ns = ChatCompletionRequest(
        model="qwen4",
        messages=[ChatMessage(role="user", content="Salut")],
        stream=False,
        temperature=0.3,
        max_tokens=0,
    )
    res_ok = await chat_proxy.handle_chat_completions(
        payload=payload_ns,
        request=_make_request(),
        loaders={},
        swapper=_DummySwapper(),
        gpu_lock=asyncio.Lock(),
        sim_mode=False,
        active_chat_cancels=set(),
    )
    assert res_ok["choices"][1]["message"]["content"] == "raisonnement"
    assert state["calls"][-1][1] == "http://bionic/v1/chat/completions"
    assert state["calls"][-1][2]["model"] == "qwen4"
    assert state["calls"][-1][2]["temperature"] == 0.3
    assert state["calls"][-1][2]["max_tokens"] == 1500

    for mode_name in ("http_err", "net_err", "bad_json"):
        state["mode"] = mode_name
        with pytest.raises(HTTPException) as exc_info:
            await chat_proxy.handle_chat_completions(
                payload=payload_ns,
                request=_make_request(),
                loaders={},
                swapper=_DummySwapper(),
                gpu_lock=asyncio.Lock(),
                sim_mode=False,
                active_chat_cancels=set(),
            )
        assert exc_info.value.status_code == 502

    # sim_mode=True ignore Bionic
    sim_resp = await chat_proxy.handle_chat_completions(
        payload=payload_ns,
        request=_make_request(),
        loaders={},
        swapper=_DummySwapper(),
        gpu_lock=asyncio.Lock(),
        sim_mode=True,
        active_chat_cancels=set(),
    )
    assert "synthétisée" in sim_resp["choices"][0]["message"]["content"]

    # Stream pré-annulé n'ouvre pas de connexion upstream
    calls_before = len(state["calls"])
    payload_s = ChatCompletionRequest(
        model="qwen4",
        messages=[ChatMessage(role="user", content="Stream")],
        stream=True,
        requestId="b_pre",
    )
    cancels = {"b_pre"}
    resp_pre = await chat_proxy.handle_chat_completions(
        payload=payload_s,
        request=_make_request(),
        loaders={},
        swapper=_DummySwapper(),
        gpu_lock=asyncio.Lock(),
        sim_mode=False,
        active_chat_cancels=cancels,
    )
    assert await _collect_sse(resp_pre) == []
    assert len(state["calls"]) == calls_before and "b_pre" not in cancels

    # Stream normal puis déconnexion
    state["mode"] = "stream_ok"
    payload_s2 = ChatCompletionRequest(
        model="qwen4",
        messages=[ChatMessage(role="user", content="Stream")],
        stream=True,
        requestId="b_ok",
    )
    cancels_ok: set[str] = set()
    resp_ok = await chat_proxy.handle_chat_completions(
        payload=payload_s2,
        request=_make_request(disconnects=[False, False, False, True]),
        loaders={},
        swapper=_DummySwapper(),
        gpu_lock=asyncio.Lock(),
        sim_mode=False,
        active_chat_cancels=cancels_ok,
    )
    assert await _collect_sse(resp_ok) == ["data: ok1\n\n"]
    assert state["calls"][-1][2]["stream"] is True and "b_ok" not in cancels_ok

    # Stream HTTP 503 & erreur transport (sanitisées)
    for err_mode, expected_substr in (
        ("stream_http_err", "HTTP 503"),
        ("stream_net_err", "service indisponible"),
    ):
        state["mode"] = err_mode
        resp_err = await chat_proxy.handle_chat_completions(
            payload=payload_s2,
            request=_make_request(),
            loaders={},
            swapper=_DummySwapper(),
            gpu_lock=asyncio.Lock(),
            sim_mode=False,
            active_chat_cancels=cancels_ok,
        )
        err_chunks = await _collect_sse(resp_err)
        assert f"Erreur Bionic: {expected_substr}" in err_chunks[0]
        assert err_chunks[-1] == "data: [DONE]\n\n"
        assert "socket reset" not in err_chunks[0]


@pytest.mark.asyncio
async def test_local_non_stream_and_stream_edge_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    """Couvre non-stream local, pré-annulation, échec evict_vram et simulation annulée."""
    monkeypatch.setattr(chat_proxy, "_get_bionic_endpoint", lambda: _async_val((None, [])))
    swapper = _DummySwapper(fail_evict=True)

    for loader, expected in (
        (lambda _: (lambda p, **kw: [{"generated_text": f"{p} hello"}]), "hello"),
        (lambda _: (lambda p, **kw: "raw-reply"), "raw-reply"),
    ):
        res = await chat_proxy.handle_chat_completions(
            payload=ChatCompletionRequest(
                model="m",
                messages=[
                    ChatMessage(role="user", content="hi"),
                    ChatMessage(role="assistant", content="prev"),
                ],
                stream=False,
            ),
            request=_make_request(),
            loaders={"m": loader},
            swapper=swapper,
            gpu_lock=asyncio.Lock(),
            sim_mode=False,
            active_chat_cancels=set(),
        )
        assert res["choices"][0]["message"]["content"] == expected

    # Non-stream déconnecté avant chargement modèle
    with pytest.raises(HTTPException) as disc_exc:
        await chat_proxy.handle_chat_completions(
            payload=ChatCompletionRequest(
                model="m",
                messages=[ChatMessage(role="user", content="hi")],
                stream=False,
                requestId="ns_disc",
            ),
            request=_make_request(disconnects=[True]),
            loaders={"m": lambda _: (lambda p, **kw: "ignored")},
            swapper=swapper,
            gpu_lock=asyncio.Lock(),
            sim_mode=False,
            active_chat_cancels={"ns_disc"},
        )
    assert disc_exc.value.status_code == 499

    def oom_fn(p: str, **kw: Any) -> Any:
        raise RuntimeError("CUDA out of memory")

    # evict_vram() échoue mais l'erreur OOM initiale reste propagée
    with pytest.raises(RuntimeError, match="out of memory"):
        await chat_proxy.handle_chat_completions(
            payload=ChatCompletionRequest(
                model="m", messages=[ChatMessage(role="user", content="hi")], stream=False
            ),
            request=_make_request(),
            loaders={"m": lambda _: oom_fn},
            swapper=swapper,
            gpu_lock=asyncio.Lock(),
            sim_mode=False,
            active_chat_cancels=set(),
        )
    assert swapper.evicted == 1

    # Stream simulation annulé en cours + pré-annulation avant ensure_model
    resp_sim = await chat_proxy.handle_chat_completions(
        payload=ChatCompletionRequest(
            model="m",
            messages=[ChatMessage(role="user", content="S")],
            stream=True,
            requestId="sim_c",
        ),
        request=_make_request(disconnects=[False, False, True]),
        loaders={},
        swapper=swapper,
        gpu_lock=asyncio.Lock(),
        sim_mode=True,
        active_chat_cancels=set(),
    )
    assert len(await _collect_sse(resp_sim)) == 1

    loaded: list[str] = []
    resp_pre = await chat_proxy.handle_chat_completions(
        payload=ChatCompletionRequest(
            model="m", messages=[ChatMessage(role="user", content="X")], stream=True
        ),
        request=_make_request(disconnects=[True]),
        loaders={"m": lambda mid: loaded.append(mid)},
        swapper=swapper,
        gpu_lock=asyncio.Lock(),
        sim_mode=False,
        active_chat_cancels=set(),
    )
    assert await _collect_sse(resp_pre) == [] and loaded == []


@pytest.mark.asyncio
async def test_tokenizer_and_no_tokenizer_workers_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Couvre OOM/timeout/erreur itérateur avec tokenizer et fallback sans tokenizer."""
    swapper = _DummySwapper(fail_evict=True)

    class _Streamer:
        def __init__(self, tok: Any, **kw: Any) -> None:
            self.tokens = ["a", "b"]
            self.raise_on_iter = getattr(tok, "raise_iter", False)
            self.raise_on_end = getattr(tok, "raise_end", False)

        def end(self) -> None:
            if self.raise_on_end:
                raise RuntimeError("end failed")

        def __iter__(self):
            if self.raise_on_iter:
                raise ValueError("reader fail")
            yield from self.tokens

    # 1. Stream nominal + stopping_criteria=False + streamer.end() qui lève
    tok_ok = types.SimpleNamespace(
        TextIteratorStreamer=_Streamer, raise_iter=False, raise_end=True
    )
    sc_values: list[bool] = []
    sse_ok: list[str] = []
    async for sse in chat_proxy._stream_with_tokenizer(
        chat_model=lambda *a, **kw: sc_values.append(kw["stopping_criteria"][0]()),
        tok=tok_ok, streamer_cls=_Streamer, criteria_base=object,
        criteria_list_cls=list, prompt_in="hi", request_id="t_ok", model_name="m",
        request=_make_request(), swapper=swapper, active_chat_cancels=set(),
    ):
        sse_ok.append(sse)
    assert sc_values == [False]
    assert any('"a"' in chunk for chunk in sse_ok) and sse_ok[-1] == "data: [DONE]\n\n"

    # 2. OOM worker avec evict_vram() en échec -> l'OOM est propagé
    tok_oom = types.SimpleNamespace(TextIteratorStreamer=_Streamer, raise_iter=False)
    oom_sc_values: list[bool] = []

    def oom_model(prompt: str, **kw: Any) -> None:
        oom_sc_values.append(kw["stopping_criteria"][0]())
        raise RuntimeError("Out of Memory")

    with pytest.raises(RuntimeError, match="Out of Memory"):
        async for _ in chat_proxy._stream_with_tokenizer(
            chat_model=oom_model, tok=tok_oom, streamer_cls=_Streamer, criteria_base=object,
            criteria_list_cls=list, prompt_in="hi", request_id="t_oom", model_name="m",
            request=_make_request(), swapper=swapper, active_chat_cancels=set(),
        ):
            pass
    assert swapper.evicted == 1 and oom_sc_values == [False]

    # 3. Reader break sur active_chat_cancels + déconnexion
    br_out: list[str] = []
    br_sc: list[bool] = []
    async for sse in chat_proxy._stream_with_tokenizer(
        chat_model=lambda *a, **kw: br_sc.append(kw["stopping_criteria"][0]()),
        tok=tok_oom, streamer_cls=_Streamer, criteria_base=object, criteria_list_cls=list,
        prompt_in="hi", request_id="t_br", model_name="m",
        request=_make_request(disconnects=[True]), swapper=swapper, active_chat_cancels={"t_br"},
    ):
        br_out.append(sse)
    assert br_out == [] and br_sc == [True]

    # 4. Timeout sur queue
    async def fake_timeout(coro: Any, timeout: float) -> Any:
        coro.close()
        raise asyncio.TimeoutError

    out_to: list[str] = []
    with monkeypatch.context() as mp:
        mp.setattr(asyncio, "wait_for", fake_timeout)
        async for sse in chat_proxy._stream_with_tokenizer(
            chat_model=lambda *a, **kw: None, tok=tok_oom, streamer_cls=_Streamer,
            criteria_base=object, criteria_list_cls=list, prompt_in="hi", request_id="t_to",
            model_name="m", request=_make_request(), swapper=swapper, active_chat_cancels=set(),
        ):
            out_to.append(sse)
    assert json.loads(out_to[0].removeprefix("data: "))["choices"][0]["finish_reason"] == "error"

    # 5. _stream_reader error
    tok_err = types.SimpleNamespace(TextIteratorStreamer=_Streamer, raise_iter=True)
    with pytest.raises(ValueError, match="reader fail"):
        async for _ in chat_proxy._stream_with_tokenizer(
            chat_model=lambda *a, **kw: None, tok=tok_err, streamer_cls=_Streamer,
            criteria_base=object, criteria_list_cls=list, prompt_in="hi", request_id="t_re",
            model_name="m", request=_make_request(), swapper=swapper, active_chat_cancels=set(),
        ):
            pass

    # 6. _run_no_tok_callable : stopping_criteria fallback, default_words, OOM, autre TypeError
    def model_no_sc(prompt: str, max_new_tokens: int = 150) -> str:
        return "not-a-list"

    res_words = await chat_proxy._run_no_tok_callable(
        chat_model=model_no_sc, prompt_in="hi", request_id="nt1", request=_make_request(),
        swapper=swapper, active_chat_cancels=set(), default_words=["fb"],
    )
    assert res_words == ["fb"]

    nt_sc: list[bool] = []

    def model_other_err(prompt: str, **kw: Any) -> Any:
        nt_sc.append(kw["stopping_criteria"][0]())
        raise RuntimeError("CUDA out of memory")

    nt_cancels: set[str] = set()
    with pytest.raises(RuntimeError, match="out of memory"):
        await chat_proxy._run_no_tok_callable(
            chat_model=model_other_err, prompt_in="hi", request_id="nt2", request=_make_request(),
            swapper=swapper, active_chat_cancels=nt_cancels, default_words=["fb"],
        )
    assert swapper.evicted == 2 and nt_sc == [False] and "nt2" not in nt_cancels

    def model_bad_te(prompt: str, **kw: Any) -> Any:
        raise TypeError("other type issue")

    with pytest.raises(TypeError, match="other type issue"):
        await chat_proxy._run_no_tok_callable(
            chat_model=model_bad_te, prompt_in="hi", request_id="nt3", request=_make_request(),
            swapper=swapper, active_chat_cancels=set(), default_words=["fb"],
        )


@pytest.mark.asyncio
async def test_join_threads_shielded_re_raises_cancelled() -> None:
    """Vérifie que _join_threads_shielded attend la fin du thread puis relance CancelledError."""
    import threading

    started = threading.Event()
    release = threading.Event()

    def _job() -> None:
        started.set()
        release.wait(timeout=2.0)

    th = threading.Thread(target=_job, daemon=True)
    th.start()
    assert await asyncio.to_thread(started.wait, 2.0)
    task = asyncio.create_task(chat_proxy._join_threads_shielded(asyncio.get_running_loop(), th))
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.sleep(0.05)
    assert th.is_alive()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not th.is_alive()
