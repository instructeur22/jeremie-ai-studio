"""Tests TDD : passerelle NoctQ -> Wan 2.2, chaînage 81 frames et persistance segments 64 Kio."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport

import app.local_worker.server as worker_server
from app.api.routes_crud import get_json_store
from app.local_worker.graphs import (
    compute_wan_segment_frames,
    split_wan_durations,
)
from app.local_worker.model_swapper import ModelSwapper
from app.local_worker.server import create_worker_app
from app.main import app as studio_app
from app.models.domain import GenerationParameters, GenerationReferences, TaskStatus
from app.services.brand_compiler import BrandContextCompiler
from app.services.task_orchestrator import GenerationCreateRequest, TaskOrchestrator
from app.storage.json_store import JSONDocumentStore
from app.storage.media_file_store_64k import MediaFileStore64k


def test_compute_wan_frames_and_duration_splitting() -> None:
    assert compute_wan_segment_frames(5.0) == 81
    assert compute_wan_segment_frames(10.0) == 81
    assert compute_wan_segment_frames(3.0) == 49
    assert compute_wan_segment_frames(1.0) == 41

    assert split_wan_durations(5.0) == [5.0]
    assert split_wan_durations(10.0) == [5.0, 5.0]
    assert split_wan_durations(12.0) == [5.0, 5.0, 2.0]


def _setup_mock_comfyui_for_wan_and_fluidity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, submitted: list[tuple[str, dict[str, Any]]]
) -> Path:
    comfy_dir = tmp_path / "ComfyUI"
    setup_dir = comfy_dir / "_setup"
    noctq_dir = setup_dir / "noctq"
    diff_dir = comfy_dir / "models" / "diffusion_models"
    te_h3_dir = comfy_dir / "models" / "text_encoders" / "H3"
    vae_dir = comfy_dir / "models" / "vae"
    out_video_dir = comfy_dir / "output" / "video"
    out_img_dir = comfy_dir / "output"
    for d in (setup_dir, noctq_dir, diff_dir, te_h3_dir, vae_dir, out_video_dir, out_img_dir):
        d.mkdir(parents=True, exist_ok=True)

    (diff_dir / "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors").write_bytes(b"W_HIGH")
    (diff_dir / "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors").write_bytes(b"W_LOW")
    (diff_dir / "NoctQ_V4_int8_convrot.safetensors").write_bytes(b"NOCTQ")
    # Poids MiniMax H3 INT8 complets (unet + TE + 2 VAE) pour _resolve_minimax_h3_weights
    (diff_dir / "minimax_h3_fl2va_pruned_int8_convrot.safetensors").write_bytes(b"MM")
    (te_h3_dir / "qwen3vl_32b_h3_ultra_uncensored_heretic_int8_convrot.safetensors").write_bytes(
        b"MMTE"
    )
    (vae_dir / "minimax_h3_video_vae_int8_convrot.safetensors").write_bytes(b"MMVVAE")
    (vae_dir / "minimax_h3_audio_vae_fp32.safetensors").write_bytes(b"MMAVAE")

    (setup_dir / "MiniMax_H3_T2V_Heretic_api.json").write_text(
        json.dumps(
            {
                "92": {"inputs": {"filename_prefix": "video/MiniMax_H3"}},
                "115": {"inputs": {"aspect_ratio": "16:9 (Widescreen)"}},
                "140:129": {"inputs": {"noise_seed": 1}},
                "140:131": {"inputs": {"prompt": ""}},
                "140:133": {"inputs": {"value": 5}},
                "140:137": {"inputs": {"value": 25}},
                "140:138": {"inputs": {"value": 8}},
                "140:139": {"inputs": {"value": False}},
            }
        ),
        encoding="utf-8",
    )
    (noctq_dir / "NoctQ_V4_api.json").write_text(
        json.dumps(
            {
                "4": {"inputs": {"prompt": "", "negative_prompt": ""}},
                "5": {"inputs": {"width": 1024, "height": 1536}},
                "6": {"inputs": {"seed": 1, "steps": 25}},
                "8": {"inputs": {"filename_prefix": "task"}},
            }
        ),
        encoding="utf-8",
    )
    (setup_dir / "Wan22_I2V_LightX2V_api.json").write_text(
        json.dumps(
            {
                "9": {"inputs": {"text": ""}},
                "10": {"inputs": {"text": "default_neg"}},
                "11": {"inputs": {"image": "placeholder.png"}},
                "12": {
                    "inputs": {
                        "width": 832,
                        "height": 480,
                        "length": 81,
                        "start_image": ["11", 0],
                    }
                },
                "13": {"inputs": {"noise_seed": 1}},
                "92": {"inputs": {"filename_prefix": "video/Wan22"}},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", comfy_dir)

    async def _fake_extract_last_frame(_mp4: Path, out_png: Path) -> None:
        out_png.write_bytes(b"PNG_CHAIN_FRAME")

    monkeypatch.setattr("app.services.video_frames.extract_last_frame", _fake_extract_last_frame)

    prompt_counter = 0

    class _MockResponse:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict[str, Any]:
            return self._payload

    class _MockAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _MockAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> _MockResponse:
            if url.endswith("/system_stats"):
                return _MockResponse(200, {"system": {}})
            if "/history/" in url:
                pid = url.rsplit("/", 1)[-1]
                if pid.startswith("noctq_"):
                    img_name = f"{pid}.png"
                    (out_img_dir / img_name).write_bytes(b"\x89PNG\r\n\x1a\nKEYFRAME")
                    outputs = {"8": {"images": [{"filename": img_name, "subfolder": ""}]}}
                else:
                    vid_name = f"{pid}.mp4"
                    (out_video_dir / vid_name).write_bytes(b"MP4_SEGMENT")
                    outputs = {
                        "92": {"videos": [{"filename": vid_name, "subfolder": "video"}]}
                    }
                return _MockResponse(
                    200, {pid: {"status": {"status_str": "success"}, "outputs": outputs}}
                )
            return _MockResponse(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None) -> _MockResponse:
            nonlocal prompt_counter
            if url.endswith("/prompt") and json is not None:
                graph = json["prompt"]
                prompt_counter += 1
                if "8" in graph:
                    kind = "noctq"
                    pid = f"noctq_{prompt_counter}"
                elif "12" in graph:
                    kind = "wan22"
                    pid = f"wan_{prompt_counter}"
                    assert (comfy_dir / "input" / graph["11"]["inputs"]["image"]).is_file()
                else:
                    kind = "minimax"
                    pid = f"mm_{prompt_counter}"
                submitted.append((kind, graph))
                return _MockResponse(200, {"prompt_id": pid})
            return _MockResponse(200, {})

    real_async_client = httpx.AsyncClient

    def _client_factory(*args: Any, **kwargs: Any) -> Any:
        if "transport" in kwargs:
            return real_async_client(*args, **kwargs)
        return _MockAsyncClient(*args, **kwargs)

    monkeypatch.setattr(worker_server.httpx, "AsyncClient", _client_factory)
    return comfy_dir


async def _wait_done(client: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    for _ in range(60):
        resp = await client.get(f"/tasks/{task_id}/status")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in ("completed", "error", "failed", "cancelled"):
            return data
        await asyncio.sleep(0.05)
    pytest.fail(f"Tâche {task_id} expirée")


@pytest.mark.asyncio
async def test_worker_wan22_t2v_bridges_noctq_and_chains_10s_while_minimax_keeps_native_audio(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    submitted: list[tuple[str, dict[str, Any]]] = []
    comfy_dir = _setup_mock_comfyui_for_wan_and_fluidity(monkeypatch, tmp_path, submitted)

    weave_calls: list[tuple[str, str]] = []
    interp_calls: list[int | None] = []

    async def _spy_weave(
        video_path: Path, prompt_text: str, duration_sec: float = 10.0, **kwargs: Any
    ) -> dict[str, Any]:
        weave_calls.append((video_path.name, prompt_text))
        return {"muxed": True, "dialoguesCount": 0, "dialogues": []}

    async def _spy_interp(
        video_path: Path, target_fps: int | None = 48, **kwargs: Any
    ) -> dict[str, Any]:
        interp_calls.append(target_fps)
        return {"interpolated": True, "targetFps": target_fps}

    async def _spy_concat(segments: list[Path], out: Path, **kwargs: Any) -> bool:
        out.write_bytes(b"".join(p.read_bytes() for p in segments))
        return True

    monkeypatch.setattr("app.services.audio_weaver.weave_audio_into_video_segment", _spy_weave)
    monkeypatch.setattr(
        "app.services.video_postprocess.interpolate_video_fps_ffmpeg", _spy_interp
    )
    monkeypatch.setattr(
        "app.services.video_postprocess.concat_video_segments_ffmpeg", _spy_concat
    )

    storage_dir = tmp_path / "worker_storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    user_img = storage_dir / "ref.png"
    user_img.write_bytes(b"\x89PNG\r\n\x1a\nREF")

    w_app = create_worker_app(
        model_swapper=ModelSwapper(),
        storage_dir=storage_dir,
        simulation_mode=False,
    )

    async with httpx.AsyncClient(
        transport=ASGITransport(app=w_app), base_url="http://worker"
    ) as client:
        # 1. Wan 2.2 SANS startFrame en 10s -> NoctQ V4 + 2 passes Wan 81 frames + 48fps
        r1 = await client.post(
            "/infer",
            json={
                "taskId": "wan_t2v_10s",
                "modelId": "wan-2.2-i2v",
                "type": "video",
                "prompt": "Drone over turquoise glacier crevasse",
                "parameters": {"aspectRatio": "16:9", "duration": "10s"},
            },
        )
        assert r1.status_code == 200
        assert (await _wait_done(client, "wan_t2v_10s"))["status"] == "completed"

        # 2. Wan 2.2 AVEC startFrame en 5s -> pas de NoctQ, 1 passe Wan 81 frames
        r2 = await client.post(
            "/infer",
            json={
                "taskId": "wan_i2v_5s",
                "modelId": "wan-2.2-i2v",
                "type": "video",
                "prompt": "Camera push in",
                "parameters": {"aspectRatio": "9:16", "duration": "5s", "frameRate": "60fps"},
                "references": {"startFrame": str(user_img)},
            },
        )
        assert r2.status_code == 200
        assert (await _wait_done(client, "wan_i2v_5s"))["status"] == "completed"

        # 3. MiniMax H3 sans dialogue -> Audio Weaver NON appelé, 48fps appelé
        r3 = await client.post(
            "/infer",
            json={
                "taskId": "mm_native_audio",
                "modelId": "minimax-h3",
                "type": "video",
                "prompt": "Waves crashing against volcanic cliffs",
                "parameters": {"aspectRatio": "16:9", "duration": "5s"},
            },
        )
        assert r3.status_code == 200
        assert (await _wait_done(client, "mm_native_audio"))["status"] == "completed"

        # 4. MiniMax H3 AVEC dialogue cité -> Audio Weaver appelé + 48fps
        r4 = await client.post(
            "/infer",
            json={
                "taskId": "mm_dialogue",
                "modelId": "minimax-h3",
                "type": "video",
                "prompt": 'A reporter says "Bienvenue au glacier"',
                "parameters": {"aspectRatio": "16:9", "duration": "5s"},
            },
        )
        assert r4.status_code == 200
        assert (await _wait_done(client, "mm_dialogue"))["status"] == "completed"

        # 5. Case 1 scriptPlan Wan 2.2 sans startFrame -> NoctQ V4 + 2 plans chaînés <= 81 frames
        r5 = await client.post(
            "/infer",
            json={
                "taskId": "wan_case1_chained",
                "modelId": "wan-2.2-i2v",
                "type": "video",
                "prompt": "Plan 1 glacier. Plan 2 rivière.",
                "parameters": {
                    "aspectRatio": "16:9",
                    "frameRate": "Same as source",
                    "scriptPlan": {
                        "segments": [
                            {"index": 1, "duration_sec": 8.0, "action_prompt": "Shot 1"},
                            {"index": 2, "duration_sec": 5.0, "action_prompt": "Shot 2"},
                        ]
                    },
                },
            },
        )
        assert r5.status_code == 200
        assert (await _wait_done(client, "wan_case1_chained"))["status"] == "completed"

    kinds = [k for k, _ in submitted]
    assert kinds == [
        "noctq",
        "wan22",
        "wan22",
        "wan22",
        "minimax",
        "minimax",
        "noctq",
        "wan22",
        "wan22",
    ]

    # Vérifie que NoctQ V4 a bien préparé l'image 16:9 (1344x768) et Wan22 81 frames
    noctq_graph = submitted[0][1]
    assert noctq_graph["5"]["inputs"] == {"width": 1344, "height": 768}

    wan_chunk_1 = submitted[1][1]
    wan_chunk_2 = submitted[2][1]
    assert "11" in wan_chunk_1
    assert wan_chunk_1["12"]["inputs"]["start_image"] == ["11", 0]
    assert wan_chunk_1["12"]["inputs"]["length"] == 81
    assert wan_chunk_1["11"]["inputs"]["image"] == "wan_keyframe_wan_t2v_10s.png"
    assert not (comfy_dir / "input" / wan_chunk_1["11"]["inputs"]["image"]).exists()
    assert wan_chunk_2["12"]["inputs"]["length"] == 81
    assert "chain_wan_t2v_10s_c" in wan_chunk_2["11"]["inputs"]["image"]

    # Case 1 Wan segment 1 borné à 81 frames et conditionné par NoctQ
    case1_seg1 = submitted[7][1]
    assert "11" in case1_seg1
    assert case1_seg1["12"]["inputs"]["length"] == 81

    # Audio Weaver : wan_t2v_10s, wan_i2v_5s, mm_dialogue, wan_case1 (PAS mm_native_audio)
    woven_files = [name for name, _ in weave_calls]
    assert "mm_native_audio.mp4" not in woven_files
    assert "mm_dialogue.mp4" in woven_files
    assert "wan_t2v_10s.mp4" in woven_files
    assert "wan_i2v_5s.mp4" in woven_files

    # Vérifie FPS interpolation : [48, 60, 48, 48] (Same as source sur Case 1 -> pas appelé)
    assert interp_calls == [48, 60, 48, 48]


@pytest.mark.asyncio
async def test_orchestrator_limits_wan_auto_timeline_to_5s_and_estimate_reflects_segments(
    tmp_path: Path,
) -> None:
    d_dir, o_dir = tmp_path / "data", tmp_path / "outputs"
    d_dir.mkdir()
    o_dir.mkdir()
    jstore = JSONDocumentStore(d_dir)
    mstore = MediaFileStore64k(o_dir, json_store=jstore)

    class _FakeGw:
        local_url = "http://127.0.0.1:8190"

        async def get_active_worker_url(self) -> tuple[str, str]:
            return "local", self.local_url

        async def list_models(self) -> list[dict[str, Any]]:
            return []

        async def infer(self, spec: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            return {"taskId": spec["taskId"], "status": "queued"}

        async def get_task_status(self, task_id: str, **kwargs: Any) -> dict[str, Any]:
            return {"status": "completed", "progress": 100, "artifactUri": f"{task_id}.mp4"}

        async def download_file(self, path: str, **kwargs: Any) -> bytes:
            return b"MP4"

        async def aclose(self) -> None:
            return None

    await jstore.write_list("generations.json", [])
    await jstore.write_list("characters.json", [])
    orch = TaskOrchestrator(
        jstore,
        mstore,
        _FakeGw(),
        BrandContextCompiler(),
        poll_interval=0.01,
    )
    gen = await orch.submit_generation(
        GenerationCreateRequest(
            prompt="Shot one opens cleanly. Shot two reveals the valley.",
            modelId="wan-2.2-i2v",
            type="video",
            parameters=GenerationParameters(aspectRatio="16:9", duration="auto", steps=25),
            references=GenerationReferences(),
        )
    )
    assert gen.parameters.scriptPlan is not None
    segs = gen.parameters.scriptPlan["segments"]
    assert all(seg["duration_sec"] <= 5.0 for seg in segs)
    await orch.wait_task(gen.id, timeout=2.0)

    studio_app.dependency_overrides[get_json_store] = lambda: jstore
    try:
        with TestClient(studio_app) as api_client:
            est = api_client.post(
                "/api/generate/estimate",
                json={
                    "prompt": "Glacier flyover",
                    "modelId": "wan-2.2-i2v",
                    "type": "video",
                    "duration": "10s",
                },
            )
            assert est.status_code == 200
            body = est.json()
            assert body["numSegments"] == 2
            assert body["isChained"] is True
    finally:
        studio_app.dependency_overrides.pop(get_json_store, None)


def test_configure_wan22_graph_requires_start_image() -> None:
    from app.local_worker.graphs import configure_wan22_graph

    with pytest.raises(ValueError, match="start_image"):
        configure_wan22_graph(
            {},
            prompt="Glacier aerial",
            start_image_filename="",
            seed=42,
            duration_sec=5.0,
            ratio="16:9",
            prefix="video/test",
        )


@pytest.mark.asyncio
async def test_worker_wan22_fails_cleanly_if_noctq_missing_and_cancels_multi_chunk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    submitted: list[tuple[str, dict[str, Any]]] = []
    comfy_dir = _setup_mock_comfyui_for_wan_and_fluidity(monkeypatch, tmp_path, submitted)
    noctq_wf = comfy_dir / "_setup" / "noctq" / "NoctQ_V4_api.json"
    noctq_wf.unlink()

    storage_dir = tmp_path / "worker_storage_err"
    storage_dir.mkdir(parents=True, exist_ok=True)
    w_app = create_worker_app(
        model_swapper=ModelSwapper(),
        storage_dir=storage_dir,
        simulation_mode=False,
    )

    async with httpx.AsyncClient(
        transport=ASGITransport(app=w_app), base_url="http://worker"
    ) as client:
        r_fail = await client.post(
            "/infer",
            json={
                "taskId": "wan_no_noctq",
                "modelId": "wan-2.2-i2v",
                "type": "video",
                "prompt": "Glacier drone",
                "parameters": {"aspectRatio": "16:9", "duration": "5s"},
            },
        )
        assert r_fail.status_code == 200
        fail_status = await _wait_done(client, "wan_no_noctq")
        assert fail_status["status"] == "failed"
        assert "NoctQ" in (fail_status.get("errorMessage") or "")
        assert submitted == []

    # Annulation propre pendant un pont NoctQ -> Wan 2.2
    (noctq_dir := comfy_dir / "_setup" / "noctq").mkdir(parents=True, exist_ok=True)
    (noctq_dir / "NoctQ_V4_api.json").write_text(
        json.dumps(
            {
                "4": {"inputs": {"prompt": "", "negative_prompt": ""}},
                "5": {"inputs": {"width": 1024, "height": 1536}},
                "6": {"inputs": {"seed": 1, "steps": 25}},
                "8": {"inputs": {"filename_prefix": "task"}},
            }
        ),
        encoding="utf-8",
    )
    user_img = storage_dir / "start.png"
    user_img.write_bytes(b"\x89PNG\r\n\x1a\nSTART")

    seen_chunks = 0

    async def _slow_concat(
        segments: list[Path], out: Path, *, cancel_event: asyncio.Event | None = None, **kwargs: Any
    ) -> bool:
        if cancel_event is not None:
            await cancel_event.wait()
            raise asyncio.CancelledError
        out.write_bytes(b"MERGED")
        return True

    async def _spy_extract(_mp4: Path, out_png: Path) -> None:
        nonlocal seen_chunks
        seen_chunks += 1
        out_png.write_bytes(b"PNG")

    monkeypatch.setattr(
        "app.services.video_postprocess.concat_video_segments_ffmpeg", _slow_concat
    )
    monkeypatch.setattr("app.services.video_frames.extract_last_frame", _spy_extract)

    async with httpx.AsyncClient(
        transport=ASGITransport(app=w_app), base_url="http://worker"
    ) as client:
        r_cancel = await client.post(
            "/infer",
            json={
                "taskId": "wan_cancel_test",
                "modelId": "wan-2.2-i2v",
                "type": "video",
                "prompt": "Aerial glacier pan",
                "parameters": {"aspectRatio": "16:9", "duration": "10s"},
                "references": {"startFrame": str(user_img)},
            },
        )
        assert r_cancel.status_code == 200
        for _ in range(40):
            if seen_chunks >= 1:
                break
            await asyncio.sleep(0.05)
        c_resp = await client.post("/tasks/wan_cancel_test/cancel")
        assert c_resp.status_code == 200
        cancel_status = await _wait_done(client, "wan_cancel_test")
        assert cancel_status["status"] == "cancelled"
        assert seen_chunks == 1


@pytest.mark.asyncio
async def test_completed_segments_staging_persists_to_media_store_and_serves_http(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api.routes_crud as routes_crud

    d_dir, o_dir = tmp_path / "data", tmp_path / "outputs"
    staging_dir = d_dir / "worker_staging" / "2026-11-13"
    d_dir.mkdir(parents=True)
    o_dir.mkdir(parents=True)
    staging_dir.mkdir(parents=True)

    seg1_staging = staging_dir / "seg_p01.mp4"
    seg2_staging = staging_dir / "seg_p02.mp4"
    seg1_staging.write_bytes(b"SEG1_MP4_OK")
    seg2_staging.write_bytes(b"SEG2_MP4_OK")

    jstore = JSONDocumentStore(d_dir)
    mstore = MediaFileStore64k(o_dir, json_store=jstore)
    await jstore.write_list("generations.json", [])
    await jstore.write_list("characters.json", [])

    class _SegmentedGw:
        local_url = "http://127.0.0.1:8190"

        async def get_active_worker_url(self) -> tuple[str, str]:
            return "local", self.local_url

        async def list_models(self) -> list[dict[str, Any]]:
            return []

        async def infer(self, spec: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            return {"taskId": spec["taskId"], "status": "queued"}

        async def get_task_status(self, task_id: str, **kwargs: Any) -> dict[str, Any]:
            return {
                "status": "completed",
                "progress": 100,
                "completedSegments": [
                    {
                        "index": 1,
                        "total": 2,
                        "duration": "5s",
                        "prompt": "Glacier opening",
                        "filename": f"{task_id}_p01.mp4",
                        "filePath": str(seg1_staging),
                    },
                    {
                        "index": 2,
                        "total": 2,
                        "duration": "5s",
                        "prompt": "Glacier ridge",
                        "filename": f"{task_id}_p02.mp4",
                        "filePath": str(seg2_staging),
                    },
                ],
            }

        async def download_file(self, path: str, **kwargs: Any) -> bytes:
            raise AssertionError(f"Ne devrait pas retélécharger un fichier local lisible : {path}")

        async def aclose(self) -> None:
            return None

    orch = TaskOrchestrator(
        jstore, mstore, _SegmentedGw(), BrandContextCompiler(), poll_interval=0.01
    )
    gen = await orch.submit_generation(
        GenerationCreateRequest(
            prompt="Plan 1: Glacier opening. Plan 2: Glacier ridge.",
            modelId="wan-2.2-i2v",
            type="video",
            parameters=GenerationParameters(aspectRatio="9:16", duration="auto", steps=25),
            references=GenerationReferences(),
        )
    )
    await orch.wait_task(gen.id, timeout=2.0)

    saved = await jstore.read_list("generations.json")
    by_id = {g["id"]: g for g in saved}
    assert gen.id in by_id
    assert f"{gen.id}_p02" in by_id

    for seg_id in (gen.id, f"{gen.id}_p02"):
        stored_path = Path(by_id[seg_id]["filePath"]).resolve()
        assert stored_path.is_relative_to(o_dir.resolve())
        assert "worker_staging" not in str(stored_path)
        assert by_id[seg_id]["parameters"]["duration"] == "5s"

    monkeypatch.setattr(routes_crud, "OUTPUTS_DIR", o_dir)
    monkeypatch.setattr(routes_crud, "_json_store", jstore)
    monkeypatch.setattr(routes_crud, "_media_store", mstore)
    with TestClient(studio_app) as client:
        r1 = client.get(f"/api/generations/{gen.id}/file")
        r2 = client.get(f"/api/generations/{gen.id}_p02/file")
        assert r1.status_code == 200 and r1.content == b"SEG1_MP4_OK"
        assert r2.status_code == 200 and r2.content == b"SEG2_MP4_OK"


@pytest.mark.asyncio
async def test_wan_fixed_duration_ignores_stale_remix_chaining_while_explicit_script_chains(
    tmp_path: Path,
) -> None:
    d_dir, o_dir = tmp_path / "data", tmp_path / "outputs"
    d_dir.mkdir()
    o_dir.mkdir()
    jstore = JSONDocumentStore(d_dir)
    mstore = MediaFileStore64k(o_dir, json_store=jstore)
    await jstore.write_list("generations.json", [])
    await jstore.write_list("characters.json", [])

    captured_specs: list[dict[str, Any]] = []

    class _SingleGw:
        local_url = "http://127.0.0.1:8190"

        async def get_active_worker_url(self) -> tuple[str, str]:
            return "local", self.local_url

        async def list_models(self) -> list[dict[str, Any]]:
            return []

        async def infer(self, spec: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            captured_specs.append(spec)
            return {"taskId": spec["taskId"], "status": "queued"}

        async def get_task_status(self, task_id: str, **kwargs: Any) -> dict[str, Any]:
            return {"status": "completed", "progress": 100, "artifactUri": f"{task_id}.mp4"}

        async def download_file(self, path: str, **kwargs: Any) -> bytes:
            return b"MP4_SINGLE"

        async def aclose(self) -> None:
            return None

    orch = TaskOrchestrator(jstore, mstore, _SingleGw(), BrandContextCompiler(), poll_interval=0.01)

    gen_fixed = await orch.submit_generation(
        GenerationCreateRequest(
            prompt="Plan aérien drone au-dessus d'une faille glaciaire au lever du soleil",
            modelId="wan-2.2-i2v",
            type="video",
            parameters=GenerationParameters(
                aspectRatio="9:16",
                duration="10s",
                steps=25,
                chaining=True,
                scriptPlan={
                    "num_segments": 1,
                    "segments": [{"index": 1, "duration_sec": 10.0, "action_prompt": "Old"}],
                },
            ),
            references=GenerationReferences(),
        )
    )
    await orch.wait_task(gen_fixed.id, timeout=2.0)

    assert gen_fixed.parameters.chaining is False
    assert gen_fixed.parameters.scriptPlan is None
    assert gen_fixed.sequenceTotal is None
    assert captured_specs[0]["parameters"].get("scriptPlan") is None

    gen_script = await orch.submit_generation(
        GenerationCreateRequest(
            prompt="Plan 1: Glacier crevasse at dawn. Plan 2: Frozen valley mist.",
            modelId="wan-2.2-i2v",
            type="video",
            parameters=GenerationParameters(aspectRatio="9:16", duration="10s", steps=25),
            references=GenerationReferences(),
        )
    )
    await orch.wait_task(gen_script.id, timeout=2.0)

    assert gen_script.parameters.scriptPlan is not None
    assert len(gen_script.parameters.scriptPlan["segments"]) >= 2
    assert gen_script.sequenceTotal is not None and gen_script.sequenceTotal >= 2
    assert all(seg["duration_sec"] <= 5.0 for seg in gen_script.parameters.scriptPlan["segments"])

    gen_img = await orch.submit_generation(
        GenerationCreateRequest(
            prompt="1. Portrait studio. 2. Soft backlight.",
            modelId="noctq-v4",
            type="image",
            parameters=GenerationParameters(aspectRatio="1:1", duration="auto", steps=25),
            references=GenerationReferences(),
        )
    )
    await orch.wait_task(gen_img.id, timeout=2.0)
    assert gen_img.parameters.scriptPlan is None
    assert gen_img.parameters.chaining is False
    assert gen_img.sequenceTotal is None
    assert "chained-series" not in gen_img.tags


@pytest.mark.asyncio
async def test_orchestrator_rejects_untrusted_segment_paths_and_incomplete_sequences(
    tmp_path: Path,
) -> None:
    d_dir, o_dir = tmp_path / "data", tmp_path / "outputs"
    d_dir.mkdir()
    o_dir.mkdir()
    secret_env = tmp_path / ".env"
    secret_env.write_text("API_KEY=secret\n", encoding="utf-8")

    jstore = JSONDocumentStore(d_dir)
    mstore = MediaFileStore64k(o_dir, json_store=jstore)
    await jstore.write_list("generations.json", [])
    await jstore.write_list("characters.json", [])

    downloads: list[str] = []

    class _EvilGw:
        local_url = "http://127.0.0.1:8190"

        async def get_active_worker_url(self) -> tuple[str, str]:
            return "local", self.local_url

        async def list_models(self) -> list[dict[str, Any]]:
            return []

        async def infer(self, spec: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            return {"taskId": spec["taskId"], "status": "queued"}

        async def get_task_status(self, task_id: str, **kwargs: Any) -> dict[str, Any]:
            return {
                "status": "completed",
                "progress": 100,
                "completedSegments": [
                    {
                        "index": 1,
                        "total": 2,
                        "duration": "5s",
                        "filename": f"{task_id}_p01.mp4",
                        "filePath": str(secret_env),
                    }
                ],
            }

        async def download_file(self, path: str, **kwargs: Any) -> bytes:
            downloads.append(path)
            raise RuntimeError("download blocked")

        async def aclose(self) -> None:
            return None

    orch = TaskOrchestrator(jstore, mstore, _EvilGw(), BrandContextCompiler(), poll_interval=0.01)
    gen = await orch.submit_generation(
        GenerationCreateRequest(
            prompt="Plan 1: Test secret path rejection. Plan 2: Should never materialize.",
            modelId="wan-2.2-i2v",
            type="video",
            parameters=GenerationParameters(duration="auto", steps=25),
            references=GenerationReferences(),
        )
    )
    await orch.wait_task(gen.id, timeout=2.0)

    assert len(downloads) == 1
    saved = await jstore.read_list("generations.json")
    by_id = {g["id"]: g for g in saved}
    assert by_id[gen.id]["status"] == TaskStatus.FAILED.value
    assert by_id[gen.id].get("filePath") is None
    assert f"{gen.id}_p02" not in by_id


@pytest.mark.asyncio
async def test_worker_fails_explicitly_without_wan22_files_and_clamps_nonfinite_duration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    submitted: list[tuple[str, dict[str, Any]]] = []
    comfy_dir = _setup_mock_comfyui_for_wan_and_fluidity(monkeypatch, tmp_path, submitted)
    diff_dir = comfy_dir / "models" / "diffusion_models"
    (comfy_dir / "_setup" / "Wan22_I2V_LightX2V_api.json").unlink()
    (diff_dir / "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors").unlink()
    (diff_dir / "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors").unlink()

    storage_dir = tmp_path / "worker_storage_wan_missing"
    storage_dir.mkdir(parents=True)
    w_app = create_worker_app(
        model_swapper=ModelSwapper(),
        storage_dir=storage_dir,
        simulation_mode=False,
    )

    async with httpx.AsyncClient(
        transport=ASGITransport(app=w_app), base_url="http://worker"
    ) as client:
        r_missing = await client.post(
            "/infer",
            json={
                "taskId": "wan_missing_files",
                "modelId": "wan-2.2-i2v",
                "type": "video",
                "prompt": "Glacier flight",
                "parameters": {"duration": "inf"},
            },
        )
        assert r_missing.status_code == 200
        st = await _wait_done(client, "wan_missing_files")
        assert st["status"] == "failed"
        assert "Wan 2.2" in (st.get("errorMessage") or "")
        assert submitted == []

    assert split_wan_durations(5.0) == [5.0]
    assert split_wan_durations(10.0) == [5.0, 5.0]
    assert split_wan_durations(float("inf")) == [5.0]
    assert split_wan_durations(float("nan")) == [5.0]
    assert compute_wan_segment_frames(float("inf")) == 81
    assert compute_wan_segment_frames(float("nan")) == 81
