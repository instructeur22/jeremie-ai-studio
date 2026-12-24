"""Tests unitaires pour comfyui_client et comfyui_media dans app.local_worker."""

from __future__ import annotations

import asyncio
import json
import time
import types
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.local_worker import catalog, comfyui_client, comfyui_media, schemas
from app.local_worker import server as local_server
from app.local_worker.model_swapper import ModelSwapper
from app.services import audio_weaver, video_frames, video_postprocess


def _touch(path: Path, text: str = "{}") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _touch_graph(path: Path, *ids: str) -> None:
    _touch(path, json.dumps({nid: {"inputs": {}} for nid in ids}))


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, cls: type[Any]) -> None:
    monkeypatch.setattr(catalog, "httpx", types.SimpleNamespace(AsyncClient=lambda **_k: cls()))


@pytest.mark.asyncio
async def test_comfyui_client_availability_loader_and_frame_extract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Resp:
        def __init__(self, code: int) -> None:
            self.status_code = code

    class _ClientOk:
        async def __aenter__(self) -> _ClientOk:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def get(self, _u: str) -> _Resp:
            return _Resp(200)

    _patch_httpx(monkeypatch, _ClientOk)
    assert await comfyui_client.is_comfyui_available() is True

    class _ClientErr(_ClientOk):
        async def get(self, _u: str) -> _Resp:
            raise OSError("down")

    _patch_httpx(monkeypatch, _ClientErr)
    assert await comfyui_client.is_comfyui_available() is False

    wf_dir = tmp_path / "dir_not_file"
    wf_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        comfyui_client.load_workflow_graph(wf_dir)
    wf_bad = tmp_path / "bad.json"
    wf_bad.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        comfyui_client.load_workflow_graph(wf_bad)
    wf_ok = tmp_path / "ok.json"
    _touch_graph(wf_ok, "4")
    assert comfyui_client.load_workflow_graph(wf_ok) == {"4": {"inputs": {}}}

    called: list[tuple[Path, Path]] = []

    async def _fake_extract(src: Path, dst: Path) -> None:
        called.append((src, dst))

    monkeypatch.setattr(video_frames, "extract_last_frame", _fake_extract)
    await comfyui_client.extract_last_frame_ffmpeg(tmp_path / "a.mp4", tmp_path / "b.png")
    assert called == [(tmp_path / "a.mp4", tmp_path / "b.png")]


@pytest.mark.asyncio
async def test_submit_and_wait_comfyui_security_progress_and_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    comfy = tmp_path / "comfy"
    (comfy / "output" / "video").mkdir(parents=True)
    (comfy / "output" / "audio").mkdir(parents=True)
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"secret")

    out_file = comfy / "output" / "sub" / "img.png"
    _touch(out_file, "png")

    # Path traversal, empty dir, non-dict entries, trailing slash prefix blocked
    bad_outputs = {
        "str_node": "skip",
        "empty_entries": {"images": []},
        "non_dict_entry": {"images": ["bad"]},
        "abs_escape": {"images": [{"subfolder": "", "filename": str(outside)}]},
        "rel_escape": {"images": [{"subfolder": "../../", "filename": "secret.png"}]},
        "dir_entry": {"images": [{"subfolder": "", "filename": ""}]},
    }
    assert comfyui_client._locate_comfyui_output(bad_outputs, "video/") is None

    found = comfyui_client._locate_comfyui_output(
        {**bad_outputs, "ok": {"images": [{"subfolder": "sub", "filename": "img.png"}]}}, "pref"
    )
    assert found == out_file

    disk_mp4 = comfy / "output" / "video" / "clip_123.mp4"
    disk_mp4.write_bytes(b"mp4")
    assert comfyui_client._locate_comfyui_output({}, "video/clip") == disk_mp4
    assert comfyui_client._locate_comfyui_output({}, "video/nope") is None

    tasks: dict[str, dict[str, Any]] = {
        "q": {"status": "queued", "progress": 0},
        "s": {
            "status": "running",
            "progress": 10,
            "sequenceIndex": 1,
            "sequenceTotal": 2,
            "step": "Plan 1/2",
        },
        "n": {"status": "running", "progress": None, "step": ""},
    }
    comfyui_client._update_polling_progress(tasks, "q")
    comfyui_client._update_polling_progress(tasks, "s")
    comfyui_client._update_polling_progress(tasks, "n")
    assert tasks["q"]["progress"] == 0 and tasks["s"]["progress"] == 11
    assert tasks["n"]["progress"] == 1 and "Inférence GPU" in tasks["n"]["step"]

    class _FakeResp:
        def __init__(self, code: int, payload: Any = None, text: str = "") -> None:
            self.status_code, self._payload, self.text = code, payload, text

        def json(self) -> Any:
            if isinstance(self._payload, Exception):
                raise self._payload
            return self._payload

    for resp_or_exc in (
        OSError("conn refused"),
        _FakeResp(400, {"node_errors": {"4": "bad"}}),
        _FakeResp(400, {"error": "invalid"}),
        _FakeResp(500, ValueError("not json"), text="raw_500"),
        _FakeResp(200, ["unexpected_list"]),
        _FakeResp(200, {"error": "rejected"}),
    ):
        class _FailClient:
            def __init__(self, x: Any = resp_or_exc) -> None:
                self._x = x

            async def __aenter__(self) -> _FailClient:
                return self

            async def __aexit__(self, *_a: Any) -> None:
                return None

            async def post(self, *_a: Any, **_kw: Any) -> _FakeResp:
                if isinstance(self._x, Exception):
                    raise self._x
                return self._x

        _patch_httpx(monkeypatch, _FailClient)
        with pytest.raises(RuntimeError):
            await comfyui_client.submit_and_wait_comfyui(
                {}, "http://x", "n", asyncio.Event(), "pref", tasks=tasks, poll_interval_sec=0.0
            )

    ce = asyncio.Event()
    interrupts: list[str] = []

    class _PollClient:
        polls = 0

        async def __aenter__(self) -> _PollClient:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def post(self, url: str, **_kw: Any) -> _FakeResp:
            if url.endswith("/interrupt"):
                interrupts.append(url)
                return _FakeResp(200, {})
            return _FakeResp(200, {"prompt_id": "pid_1"})

        async def get(self, _url: str) -> _FakeResp:
            _PollClient.polls += 1
            if _PollClient.polls == 1:
                raise OSError("transient")
            if _PollClient.polls == 2:
                return _FakeResp(200, ["non_dict_hist"])
            ce.set()
            return _FakeResp(200, {})

    _patch_httpx(monkeypatch, _PollClient)
    with pytest.raises(asyncio.CancelledError):
        await comfyui_client.submit_and_wait_comfyui(
            {}, "http://x", "n", ce, "pref", tasks=tasks, poll_interval_sec=0.0
        )
    assert interrupts == ["http://x/interrupt"]

    for hist_payload, exc_type in (
        ({"pid_1": {"status": {"status_str": "error", "messages": ["oom"]}}}, RuntimeError),
        ({"pid_1": {"status": {"status_str": "success"}, "outputs": None}}, FileNotFoundError),
    ):
        class _HistErrClient(_PollClient):
            async def get(self, _u: str, p: Any = hist_payload) -> _FakeResp:
                return _FakeResp(200, p)

        _patch_httpx(monkeypatch, _HistErrClient)
        with pytest.raises(exc_type):
            await comfyui_client.submit_and_wait_comfyui(
                {}, "http://x", "missing_tid", asyncio.Event(), "missing",
                tasks=tasks, poll_interval_sec=0.0,
            )

    class _HistOkClient(_PollClient):
        async def get(self, _u: str) -> _FakeResp:
            return _FakeResp(
                200,
                {
                    "pid_1": {
                        "status": {"status_str": "success"},
                        "outputs": {
                            "1": {"images": [{"subfolder": "sub", "filename": "img.png"}]}
                        },
                    }
                },
            )

    _patch_httpx(monkeypatch, _HistOkClient)
    res_path = await comfyui_client.submit_and_wait_comfyui(
        {}, "http://x", "n", asyncio.Event(), "pref", tasks=tasks, poll_interval_sec=0.0
    )
    assert res_path == out_file


@pytest.mark.asyncio
async def test_comfyui_media_postprocess_staging_audio_and_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    comfy, out_dir = tmp_path / "comfy", tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)

    await comfyui_media.postprocess_video_file(
        out_dir / "img.png", "p", 5.0, is_video_task=False, parameters={}, model_id="m",
        char_voice_style=None, char_voice_sample=None, target_fps=48, cancel_event=asyncio.Event(),
    )
    fps_calls: list[int] = []
    monkeypatch.setattr(audio_weaver, "extract_dialogues", lambda _p: ["Line"])

    async def _weave_boom(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError("tts down")

    async def _fake_interp(_p: Path, *, target_fps: int, **_kw: Any) -> bool:
        fps_calls.append(target_fps)
        return True

    monkeypatch.setattr(audio_weaver, "weave_audio_into_video_segment", _weave_boom)
    monkeypatch.setattr(video_postprocess, "interpolate_video_fps_ffmpeg", _fake_interp)
    await comfyui_media.postprocess_video_file(
        out_dir / "v.mp4", "Speaker: Hi", 5.0, is_video_task=True,
        parameters={"audio": True}, model_id="ltx-2.5", char_voice_style=None,
        char_voice_sample=None, target_fps=48, cancel_event=asyncio.Event(),
    )
    assert fps_calls == [48]

    ce = asyncio.Event()
    ce.set()
    with pytest.raises(asyncio.CancelledError):
        await comfyui_media.postprocess_video_file(
            out_dir / "v.mp4", "quiet", 5.0, is_video_task=True,
            parameters={"audio": False}, model_id="wan", char_voice_style=None,
            char_voice_sample=None, target_fps=48, cancel_event=ce,
        )

    async def _weave_cancel(*_a: Any, **_kw: Any) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(audio_weaver, "weave_audio_into_video_segment", _weave_cancel)
    with pytest.raises(asyncio.CancelledError):
        await comfyui_media.postprocess_video_file(
            out_dir / "v.mp4", "Speaker: Hi", 5.0, is_video_task=True,
            parameters={"audio": True}, model_id="ltx-2.5", char_voice_style=None,
            char_voice_sample=None, target_fps=48, cancel_event=asyncio.Event(),
        )

    cleanup: list[Path] = []
    kw_stage: dict[str, Any] = {
        "prefix": "p", "task_id": "t1", "output_dir": out_dir, "staged_cleanup_files": cleanup,
    }
    assert await comfyui_media.stage_comfy_start_image(None, **kw_stage) is None
    assert await comfyui_media.stage_comfy_start_image("missing.png", **kw_stage) is None
    img, vid = out_dir / "ref.png", out_dir / "vid.mp4"
    img.write_bytes(b"png")
    vid.write_bytes(b"mp4")

    async def _lf(_s: Path, dst: Path) -> None:
        dst.write_bytes(b"lf")

    monkeypatch.setattr(video_frames, "extract_last_frame", _lf)
    assert await comfyui_media.stage_comfy_start_image(str(img), **kw_stage) == "p_t1_ref.png"
    assert await comfyui_media.stage_comfy_start_image(str(vid), **kw_stage) == "p_chain_t1.png"

    with pytest.raises(RuntimeError, match="NoctQ"):
        await comfyui_media.generate_noctq_start_frame(
            prompt_text="p", seed_val=1, neg_prompt=None, task_id="t1", ratio="16:9",
            effective_steps=20, comfy_base="http://x", cancel_event=asyncio.Event(),
            staged_cleanup_files=cleanup,
            submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=img),
        )
    _touch_graph(comfy / "_setup/noctq/NoctQ_V4_api.json", "4", "5", "6", "6_noise", "8")
    kf1 = await comfyui_media.generate_noctq_start_frame(
        prompt_text="p", seed_val=1, neg_prompt=None, task_id="t1", ratio="16:9",
        effective_steps=20, comfy_base="http://x", cancel_event=asyncio.Event(),
        staged_cleanup_files=cleanup,
        submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=img),
    )
    assert kf1 == "wan_keyframe_t1.png"

    monkeypatch.setattr(comfyui_media, "_is_noctq_ready", lambda: False)
    monkeypatch.setattr(comfyui_media, "_is_flux2_klein_ready", lambda: True)
    _touch_graph(comfy / "_setup/Flux2Klein9B_api.json", "3", "4", "5", "6", "7", "8", "10", "13")
    kf2 = await comfyui_media.generate_noctq_start_frame(
        prompt_text="p", seed_val=1, neg_prompt="bad", task_id="t2", ratio="1:1",
        effective_steps=4, comfy_base="http://x", cancel_event=asyncio.Event(),
        staged_cleanup_files=cleanup,
        submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=img),
    )
    assert kf2 == "wan_keyframe_t2.png"

    with pytest.raises(RuntimeError, match="ACE-Step"):
        await comfyui_media.prepare_audio_graph(
            "t1", schemas.InferRequest(modelId="acestep-1.5", prompt="jazz"), 1
        )
    monkeypatch.setattr(comfyui_media, "_is_acestep_ready", lambda: True)
    _touch_graph(comfy / "_setup/AceStep15_api.json", "5", "7", "8", "10")
    for raw_dur, expected in (
        ("15s", 15.0),
        ("2s", 5.0),
        ("300s", 180.0),
        ("nan", 30.0),
        ("bad", 30.0),
    ):
        req_aud = schemas.InferRequest(
            modelId="acestep-1.5", prompt="jazz", parameters={"duration": raw_dur}
        )
        g_aud, pref_aud = await comfyui_media.prepare_audio_graph("t1", req_aud, 7)
        assert pref_aud == "audio/task_t1" and g_aud["7"]["inputs"]["seconds"] == expected

    _touch_graph(comfy / "_setup/ZImageTurbo_api.json", "4", "6", "8", "10")
    monkeypatch.setattr(comfyui_media, "_is_zimage_turbo_ready", lambda: True)

    async def _prep(
        tid: str, model: str, refs: dict[str, Any], steps: int
    ) -> tuple[dict[str, Any], str]:
        return await comfyui_media.prepare_image_graph(
            task_id=tid,
            payload=schemas.InferRequest(modelId=model, prompt="p", references=refs),
            mid=model, ratio="1:1", base_seed=1, effective_steps=steps,
            output_dir=out_dir, staged_cleanup_files=cleanup,
        )

    gz, pz = await _prep("z", "z-image-turbo", {}, 8)
    assert pz == "task_z" and gz["10"]["inputs"]["filename_prefix"] == "task_z"

    gk, pk = await _prep(
        "k", "unknown-img", {"imageRefs": [{"bad": 1}, str(img)]}, 4
    )
    assert pk == "task_k" and "20_1" in gk and gk["13"]["inputs"]["filename_prefix"] == "task_k"

    monkeypatch.setattr(comfyui_media, "_is_flux2_klein_ready", lambda: False)
    _touch_graph(comfy / "_setup/Flux1_Kontext_Dev_Edit_api.json", "4", "7", "11", "13")
    _touch(comfy / "models/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors", "")
    _touch(comfy / "models/vae/ae.safetensors", "")
    _touch_graph(comfy / "_setup/noctq/NoctQ_V4_Edit_Direct_api.json", "4", "5", "6", "8")
    _touch_graph(comfy / "_setup/noctq/NoctQ_V4_Turbo_api.json", "4", "5", "6", "6_noise", "8")
    _touch(comfy / "models/loras/qwen_image_2.1_turbo_lora_avg_rank_178_bf16.safetensors", "")

    gkx, pkx = await _prep("kx", "flux-kontext", {"startFrame": str(img)}, 20)
    gne, pne = await _prep("ne", "noctq-v4", {"imageRefs": [str(img)]}, 20)
    gnt, pnt = await _prep("nt", "noctq-v4", {}, 6)
    gns, pns = await _prep("ns", "noctq-v4", {}, 25)
    assert pkx == "task_kx" and gkx["7"]["inputs"]["text"] == "p"
    assert pne == "task_ne" and gne["5"]["inputs"]["prompt"] == "p"
    assert pnt == "task_nt" and gnt["6"]["inputs"]["steps"] == 6
    assert pns == "task_ns" and gns["6"]["inputs"]["steps"] == 25

    _touch_graph(
        comfy / "_setup/FLUX3Klein_api.json",
        "1", "2", "3", "4", "5", "6", "7", "8", "9", "10",
    )
    monkeypatch.setattr(comfyui_media, "_is_flux3_klein_heretic_ready", lambda: True)
    gf3, pf3 = await _prep("f3", "flux-3-klein-heretic", {}, 25)
    assert pf3 == "task_f3"
    assert gf3["4"]["inputs"]["text"] == "p"
    assert gf3["8"]["inputs"]["steps"] == 16 and gf3["8"]["inputs"]["cfg"] == 1.0
    assert gf3["10"]["inputs"]["filename_prefix"] == "task_f3"

    # Avec des références image : flux3 i2i/mi2i via ReferenceMultiLatent (nœud 11)
    monkeypatch.setattr(comfyui_media, "_is_flux2_klein_ready", lambda: True)
    gfr, pfr = await _prep("f3r", "flux-3-klein-heretic", {"imageRefs": [str(img)]}, 4)
    assert pfr == "task_f3r" and gfr["11"]["class_type"] == "ReferenceMultiLatent"
    assert gfr["8"]["inputs"]["positive"] == ["11", 0]
    assert gfr["8"]["inputs"]["negative"] == ["11", 1]

    # Poids flux3 absents : repli klein T2I
    monkeypatch.setattr(comfyui_media, "_is_flux3_klein_heretic_ready", lambda: False)
    gf3fb, pf3fb = await _prep("f3fb", "flux-3-klein-heretic", {}, 4)
    assert pf3fb == "task_f3fb" and gf3fb["13"]["inputs"]["filename_prefix"] == "task_f3fb"
    assert gf3fb["8"]["inputs"]["positive"] == ["4", 0]

    # Poids flux3 absents avec références : repli klein multi-ref (refs jamais perdues)
    gf3w, pf3w = await _prep(
        "f3w", "flux-3-klein-heretic", {"imageRefs": [str(img)]}, 4
    )
    assert pf3w == "task_f3w" and "20_1" in gf3w
    assert gf3w["13"]["inputs"]["filename_prefix"] == "task_f3w"


def test_worker_app_routes_acestep_audio_through_comfyui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    comfy, out_dir = tmp_path / "comfy_aud", tmp_path / "out_aud"
    out_dir.mkdir()
    _touch_graph(comfy / "_setup/AceStep15_api.json", "5", "7", "8", "10")
    out_wav = comfy / "output" / "audio" / "task_aud_1.mp3"
    out_wav.parent.mkdir(parents=True)
    out_wav.write_bytes(b"mp3data")
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    monkeypatch.setattr(comfyui_media, "_is_acestep_ready", lambda: True)

    class _Resp:
        def __init__(self, payload: Any) -> None:
            self.status_code, self._payload, self.text = 200, payload, ""

        def json(self) -> Any:
            return self._payload

    class _AudioClient:
        async def __aenter__(self) -> _AudioClient:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def get(self, url: str) -> _Resp:
            if url.endswith("/system_stats"):
                return _Resp({"system": {"os": "linux"}})
            entry = {"subfolder": "audio", "filename": "task_aud_1.mp3"}
            res = {"status": {"status_str": "success"}, "outputs": {"10": {"audio": [entry]}}}
            return _Resp({"pid_a": res})

        async def post(self, _url: str, **_kw: Any) -> _Resp:
            return _Resp({"prompt_id": "pid_a"})

    _patch_httpx(monkeypatch, _AudioClient)
    app = local_server.create_worker_app(
        model_swapper=ModelSwapper(), storage_dir=out_dir, simulation_mode=False
    )
    with TestClient(app) as client:
        assert client.post(
            "/infer",
            json={"taskId": "aud_1", "modelId": "acestep-1.5", "type": "audio", "prompt": "piano"},
        ).status_code == 200
        st: dict[str, Any] = {}
        for _ in range(50):
            st = client.get("/tasks/aud_1/status").json()
            if st["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)
        assert st.get("status") == "completed"
