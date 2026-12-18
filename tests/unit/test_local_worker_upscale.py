"""Tests unitaires atomiques de app.local_worker.upscale_runner et délégation worker."""

from __future__ import annotations

import asyncio
import time
import types
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.colab_worker import server as compat_server
from app.local_worker import catalog, schemas, upscale_runner
from app.local_worker.model_swapper import ModelSwapper
from app.services import video_postprocess


def _touch(path: Path, data: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.mark.asyncio
async def test_upscale_runner_errors_and_image_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir, comfy = tmp_path / "out", tmp_path / "comfy"
    out_dir.mkdir()
    (comfy / "output").mkdir(parents=True)
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)

    tasks: dict[str, dict[str, Any]] = {"u_err": {"status": "queued", "progress": 0, "step": ""}}
    with pytest.raises(FileNotFoundError):
        await upscale_runner.execute_upscale_infer(
            task_id="u_err",
            payload=schemas.InferRequest(
                modelId="ultrasharp-v2", type="upscale", references={"videoRefs": "bad-type"}
            ),
            file_path=out_dir / "out.png", cancel_event=asyncio.Event(),
            output_dir=out_dir, tasks=tasks,
            is_comfyui_available=lambda: asyncio.sleep(0, result=True),
            load_workflow_graph=lambda _: {},
            submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=out_dir),
        )

    img = out_dir / "src.png"
    img.write_bytes(b"png")
    seg_out = comfy / "output" / "res.png"
    seg_out.write_bytes(b"upscaled_png")
    seen_models: list[str] = []

    async def _submit_img(g: dict[str, Any], *_a: Any) -> Path:
        seen_models.append(g["2"]["inputs"]["model_name"])
        return seg_out

    for has_ultra in (False, True):
        if has_ultra:
            _touch(comfy / "models/upscale_models/4x-UltraSharpV2.safetensors")
        t_id = f"u_img_{has_ultra}"
        tasks[t_id] = {"status": "queued", "progress": 0, "step": ""}
        await upscale_runner.execute_upscale_infer(
            task_id=t_id,
            payload=schemas.InferRequest(
                modelId="ultrasharp-v2", type="upscale", references={"imageRefs": [str(img)]},
            ),
            file_path=out_dir / f"{t_id}.png", cancel_event=asyncio.Event(),
            output_dir=out_dir, tasks=tasks,
            is_comfyui_available=lambda: asyncio.sleep(0, result=True),
            load_workflow_graph=lambda _: {}, submit_and_wait_comfyui=_submit_img,
        )
        assert tasks[t_id]["progress"] == 100
    assert seen_models == ["RealESRGAN_x4plus.pth", "4x-UltraSharpV2.safetensors"]


@pytest.mark.asyncio
async def test_upscale_runner_chunked_seedvr2_mux_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir, comfy = tmp_path / "out", tmp_path / "comfy"
    out_dir.mkdir()
    (comfy / "output").mkdir(parents=True)
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    vid = out_dir / "clip.mp4"
    vid.write_bytes(b"vid")
    _touch(comfy / "_setup/SeedVR2_Video_Upscale_api.json", b"{}")
    _touch(comfy / "models/vae/ema_vae_fp16.safetensors")
    _touch(comfy / "models/diffusion_models/seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors")
    seg_mp4 = comfy / "output" / "seed_seg.mp4"
    seg_mp4.write_bytes(b"up_seg")

    monkeypatch.setattr(video_postprocess, "resolve_ffmpeg_bin", lambda: "ffmpeg")
    meta_9s = {"width": 640, "height": 360, "duration": 9.0, "fps": 24.0, "has_audio": True}
    monkeypatch.setattr(
        video_postprocess, "probe_video_info", lambda _p: asyncio.sleep(0, result=meta_9s)
    )

    async def _subproc_mix(
        cmd: list[str], **_kw: Any
    ) -> tuple[int | None, bytes, bytes, str | None]:
        if "-ss" in cmd:
            Path(cmd[-1]).write_bytes(b"part")
            return 0, b"", b"", None
        return 1, b"", b"mux_or_scale_fail", None

    async def _concat_ok(_parts: list[Path], dest: Path, **_kw: Any) -> bool:
        dest.write_bytes(b"joined")
        return True

    monkeypatch.setattr(video_postprocess, "run_subprocess_cancellable", _subproc_mix)
    monkeypatch.setattr(video_postprocess, "concat_video_segments_ffmpeg", _concat_ok)

    tasks: dict[str, dict[str, Any]] = {"u_svr": {"status": "queued", "progress": 0, "step": ""}}
    await upscale_runner.execute_upscale_infer(
        task_id="u_svr",
        payload=schemas.InferRequest(
            modelId="seedvr2-upscale", type="upscale",
            parameters={"resolution": "4K"}, references={"videoRefs": [str(vid)]},
        ),
        file_path=out_dir / "svr_out.mp4", cancel_event=asyncio.Event(),
        output_dir=out_dir, tasks=tasks,
        is_comfyui_available=lambda: asyncio.sleep(0, result=True),
        load_workflow_graph=lambda _: {k: {"inputs": {}} for k in ("1", "3", "5", "8", "92")},
        submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=seg_mp4),
    )
    assert tasks["u_svr"]["progress"] == 100 and (out_dir / "svr_out.mp4").read_bytes() == b"joined"


@pytest.mark.asyncio
async def test_upscale_runner_flashvsr_chunked_and_single_clip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir, comfy = tmp_path / "out", tmp_path / "comfy"
    out_dir.mkdir()
    (comfy / "output").mkdir(parents=True)
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    vid = out_dir / "clip.mp4"
    vid.write_bytes(b"vid")
    seg_mp4 = comfy / "output" / "vsr_seg.mp4"
    seg_mp4.write_bytes(b"up_seg")
    monkeypatch.setattr(upscale_runner, "_is_flashvsr_ready", lambda: True)
    monkeypatch.setattr(upscale_runner, "_resolve_seedvr2_unet", lambda _m: None)
    monkeypatch.setattr(video_postprocess, "resolve_ffmpeg_bin", lambda: "ffmpeg")

    async def _subproc_ok(
        cmd: list[str], **_kw: Any
    ) -> tuple[int | None, bytes, bytes, str | None]:
        Path(cmd[-1]).write_bytes(b"scaled_4k" if "-vf" in cmd else b"part_or_mux")
        return 0, b"", b"", None

    async def _concat_ok(_parts: list[Path], dest: Path, **_kw: Any) -> bool:
        dest.write_bytes(b"joined")
        return True

    monkeypatch.setattr(video_postprocess, "run_subprocess_cancellable", _subproc_ok)
    monkeypatch.setattr(video_postprocess, "concat_video_segments_ffmpeg", _concat_ok)

    meta_7s = {"width": 800, "height": 450, "duration": 7.0, "fps": 24.0}
    monkeypatch.setattr(
        video_postprocess, "probe_video_info", lambda _p: asyncio.sleep(0, result=meta_7s)
    )
    tasks: dict[str, dict[str, Any]] = {"u_4k": {"status": "queued", "progress": 0, "step": ""}}
    await upscale_runner.execute_upscale_infer(
        task_id="u_4k",
        payload=schemas.InferRequest(
            modelId="flashvsr-upscale", type="upscale",
            parameters={"resolution": "4K", "seed": True}, references={"videoRefs": [str(vid)]},
        ),
        file_path=out_dir / "vsr_4k.mp4", cancel_event=asyncio.Event(),
        output_dir=out_dir, tasks=tasks,
        is_comfyui_available=lambda: asyncio.sleep(0, result=True),
        load_workflow_graph=lambda _: {k: {"inputs": {}} for k in ("1", "3", "4", "5", "6")},
        submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=seg_mp4),
    )
    assert (out_dir / "vsr_4k.mp4").read_bytes() == b"scaled_4k"

    meta_2s = {"width": 640, "height": 360, "duration": 2.0, "fps": 24.0}
    monkeypatch.setattr(
        video_postprocess, "probe_video_info", lambda _p: asyncio.sleep(0, result=meta_2s)
    )
    tasks["u_1c"] = {"status": "queued", "progress": 0, "step": ""}
    await upscale_runner.execute_upscale_infer(
        task_id="u_1c",
        payload=schemas.InferRequest(
            modelId="flashvsr-upscale", type="upscale",
            parameters={"resolution": "4K", "seed": 77}, references={"videoRefs": [str(vid)]},
        ),
        file_path=out_dir / "vsr_1c.mp4", cancel_event=asyncio.Event(),
        output_dir=out_dir, tasks=tasks,
        is_comfyui_available=lambda: asyncio.sleep(0, result=True),
        load_workflow_graph=lambda _: {k: {"inputs": {}} for k in ("1", "3", "4", "5", "6")},
        submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=seg_mp4),
    )
    assert (out_dir / "vsr_1c.mp4").read_bytes() == b"up_seg"


@pytest.mark.asyncio
async def test_upscale_runner_timeout_interrupt_and_ffmpeg_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir, comfy = tmp_path / "out", tmp_path / "comfy"
    out_dir.mkdir()
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    vid = out_dir / "clip.mp4"
    vid.write_bytes(b"vid")
    interrupts: list[str] = []

    class _FakeIC:
        async def __aenter__(self) -> _FakeIC:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def post(self, url: str) -> None:
            interrupts.append(url)

    monkeypatch.setattr(
        catalog, "httpx", types.SimpleNamespace(AsyncClient=lambda **_k: _FakeIC())
    )

    async def _timeout(*_a: Any) -> Path:
        raise TimeoutError("timed out")

    # 1. Direct timeout helper assertion (verifies /interrupt and ensures no masking TypeError)
    with pytest.raises(RuntimeError, match="Délai EngineX dépassé"):
        await upscale_runner._submit_comfyui_with_timeout(
            _timeout, {}, "t_to", asyncio.Event(), "pref",
            engine_name="EngineX", context_tag="full", timeout_sec=10.0,
        )
    assert interrupts == ["http://127.0.0.1:8188/interrupt"]

    # 2. FlashVSR timeout -> SeedVR2 timeout -> FFmpeg fallback error decoding bytes/reason
    monkeypatch.setattr(upscale_runner, "_is_flashvsr_ready", lambda: True)
    monkeypatch.setattr(upscale_runner, "_resolve_seedvr2_unet", lambda _m: "seed.safetensors")
    monkeypatch.setattr(video_postprocess, "resolve_ffmpeg_bin", lambda: "ffmpeg")
    meta_2s = {"width": 640, "height": 360, "duration": 2.0, "fps": 24.0}
    monkeypatch.setattr(
        video_postprocess, "probe_video_info", lambda _p: asyncio.sleep(0, result=meta_2s)
    )

    async def _subproc_fail(*_a: Any, **_kw: Any) -> tuple[int | None, bytes, bytes, str | None]:
        return 1, b"", b"ffmpeg_bytes_err", "timeout"

    monkeypatch.setattr(video_postprocess, "run_subprocess_cancellable", _subproc_fail)
    tasks: dict[str, dict[str, Any]] = {"u_to": {"status": "queued", "progress": 0, "step": ""}}
    with pytest.raises(RuntimeError, match="ffmpeg_bytes_err"):
        await upscale_runner.execute_upscale_infer(
            task_id="u_to",
            payload=schemas.InferRequest(
                modelId="flashvsr-upscale", type="upscale",
                parameters={"resolution": "1080P"}, references={"videoRefs": [str(vid)]},
            ),
            file_path=out_dir / "missing_fail.mp4", cancel_event=asyncio.Event(),
            output_dir=out_dir, tasks=tasks,
            is_comfyui_available=lambda: asyncio.sleep(0, result=True),
            load_workflow_graph=lambda _: {}, submit_and_wait_comfyui=_timeout,
        )
    assert len(interrupts) == 3


@pytest.mark.asyncio
async def test_upscale_runner_chunk_errors_and_cancellation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir, comfy = tmp_path / "out", tmp_path / "comfy"
    out_dir.mkdir()
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    vid = out_dir / "clip.mp4"
    vid.write_bytes(b"vid")
    monkeypatch.setattr(upscale_runner, "_is_flashvsr_ready", lambda: True)
    monkeypatch.setattr(video_postprocess, "resolve_ffmpeg_bin", lambda: "ffmpeg")
    meta_2s = {"width": 640, "height": 360, "duration": 2.0, "fps": 24.0}
    monkeypatch.setattr(
        video_postprocess, "probe_video_info", lambda _p: asyncio.sleep(0, result=meta_2s)
    )

    async def _cancel(*_a: Any) -> Path:
        raise asyncio.CancelledError("user")

    for mid in ("flashvsr-upscale", "seedvr2-upscale"):
        monkeypatch.setattr(
            upscale_runner,
            "_resolve_seedvr2_unet",
            (lambda _m: None) if mid == "flashvsr-upscale" else (lambda _m: "u.safetensors"),
        )
        with pytest.raises(asyncio.CancelledError):
            await upscale_runner.execute_upscale_infer(
                task_id="u_can",
                payload=schemas.InferRequest(modelId=mid, references={"videoRefs": [str(vid)]}),
                file_path=out_dir / "c.mp4", cancel_event=asyncio.Event(),
                output_dir=out_dir,
                tasks={"u_can": {"status": "queued", "progress": 0, "step": ""}},
                is_comfyui_available=lambda: asyncio.sleep(0, result=True),
                load_workflow_graph=lambda _: {}, submit_and_wait_comfyui=_cancel,
            )

    ce_set = asyncio.Event()
    ce_set.set()
    with pytest.raises(asyncio.CancelledError):
        await upscale_runner._run_chunked_video_upscale(
            task_id="u_ce", source_file=vid, file_path=out_dir / "o.mp4",
            cancel_event=ce_set, tasks={"u_ce": {}},
            load_workflow_graph=lambda _: {},
            submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=vid),
            engine_name="E", wf_path=comfy / "w.json", stage_prefix="e",
            out_w=640, out_h=360, target_w=640, target_h=360, res_param="1080P",
            src_dur=9.0, src_fps=24.0, has_audio=False, timeout_sec=10.0,
            should_chunk=True, chunk_sec=3.0, min_frames=10, configure_clip=lambda *_: None,
        )

    async def _split_fail(*_a: Any, **_kw: Any) -> tuple[int | None, bytes, bytes, str | None]:
        return 1, b"", b"", "bin_missing"

    monkeypatch.setattr(video_postprocess, "run_subprocess_cancellable", _split_fail)
    with pytest.raises(RuntimeError, match="bin_missing"):
        await upscale_runner._run_chunked_video_upscale(
            task_id="u_sp", source_file=vid, file_path=out_dir / "o.mp4",
            cancel_event=asyncio.Event(), tasks={"u_sp": {}},
            load_workflow_graph=lambda _: {},
            submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=vid),
            engine_name="E", wf_path=comfy / "w.json", stage_prefix="e",
            out_w=640, out_h=360, target_w=640, target_h=360, res_param="1080P",
            src_dur=9.0, src_fps=24.0, has_audio=False, timeout_sec=10.0,
            should_chunk=True, chunk_sec=3.0, min_frames=10, configure_clip=lambda *_: None,
        )

    async def _split_ok(cmd: list[str], **_kw: Any) -> tuple[int | None, bytes, bytes, str | None]:
        Path(cmd[-1]).write_bytes(b"p")
        return 0, b"", b"", None

    monkeypatch.setattr(video_postprocess, "run_subprocess_cancellable", _split_ok)
    monkeypatch.setattr(
        video_postprocess,
        "concat_video_segments_ffmpeg",
        lambda *_, **__: asyncio.sleep(0, result=False),
    )
    with pytest.raises(RuntimeError, match="assemblage"):
        await upscale_runner._run_chunked_video_upscale(
            task_id="u_cc", source_file=vid, file_path=out_dir / "o.mp4",
            cancel_event=asyncio.Event(), tasks={"u_cc": {}},
            load_workflow_graph=lambda _: {},
            submit_and_wait_comfyui=lambda *_: asyncio.sleep(0, result=vid),
            engine_name="E", wf_path=comfy / "w.json", stage_prefix="e",
            out_w=640, out_h=360, target_w=640, target_h=360, res_param="1080P",
            src_dur=9.0, src_fps=24.0, has_audio=False, timeout_sec=10.0,
            should_chunk=True, chunk_sec=3.0, min_frames=10, configure_clip=lambda *_: None,
        )


def test_worker_app_delegates_upscale_ffmpeg_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "w_up"
    out_dir.mkdir()
    vid = out_dir / "src.mp4"
    vid.write_bytes(b"mp4")
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", tmp_path / "empty_comfy")
    monkeypatch.setattr(video_postprocess, "resolve_ffmpeg_bin", lambda: "ffmpeg")
    probe_meta = {"width": 640, "height": 360, "duration": 2.0, "fps": 24.0}
    monkeypatch.setattr(
        video_postprocess, "probe_video_info", lambda _p: asyncio.sleep(0, result=probe_meta),
    )

    async def _ff_ok(cmd: list[str], **_kw: Any) -> tuple[int | None, bytes, bytes, str | None]:
        Path(cmd[-1]).write_bytes(b"4k_mp4")
        return 0, b"", b"", None

    monkeypatch.setattr(video_postprocess, "run_subprocess_cancellable", _ff_ok)
    app = compat_server.create_worker_app(
        model_swapper=ModelSwapper(), storage_dir=out_dir, simulation_mode=False
    )
    with TestClient(app) as client:
        assert client.post(
            "/infer",
            json={
                "taskId": "up_ff_1", "modelId": "ffmpeg-4k", "type": "upscale",
                "references": {"videoRefs": [str(vid)]},
            },
        ).status_code == 200
        st: dict[str, Any] = {}
        for _ in range(50):
            st = client.get("/tasks/up_ff_1/status").json()
            if st["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)
        assert st.get("status") == "completed"
