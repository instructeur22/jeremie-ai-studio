"""Tests unitaires de la mise à niveau SOTA 2026-12 (ComfyUI v0.49.1, RIFE, LTX-2.5, FLUX.2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.local_worker.catalog import (
    _discover_local_models,
    _resolve_bionic_model_target,
)
from app.local_worker.graphs import (
    SILENT_LIPS_AUDIO_LINE,
    SILENT_LIPS_NEGATIVE_TOKENS,
    compute_ltx25_segment_frames,
    configure_acestep_graph,
    configure_flashvsr_graph,
    configure_flux2_klein_graph,
    configure_ltx25_graph,
    configure_zimage_turbo_graph,
    should_use_silent_lips,
)
from app.local_worker.media_io import _split_upscale_chunks
from app.services.task_kind import is_audio_task, is_video_task, model_has_native_audio
from app.services.video_postprocess import (
    interpolate_video_fps_ffmpeg,
    interpolate_video_fps_rife,
)


def test_resolve_bionic_model_target_filters_non_chat_models() -> None:
    """Évite de router le chat vers phonon/whisper/embedding si Bionic liste ces modèles d'abord."""
    available = [
        "phonon-40m-multilingual",
        "text-embedding-nomic-embed-text-v1.5",
        "whisper",
        "qwen4-35b-a3b-uncensored-gsq-rco",
        "huihui-qwen3.8-27b-abliterated",
    ]
    assert (
        _resolve_bionic_model_target("llama-3-8b-instruct", available)
        == "qwen4-35b-a3b-uncensored-gsq-rco"
    )
    assert (
        _resolve_bionic_model_target("qwen3.8-27b", available)
        == "huihui-qwen3.8-27b-abliterated"
    )
    assert (
        _resolve_bionic_model_target("qwen4-35b-a3b", available)
        == "qwen4-35b-a3b-uncensored-gsq-rco"
    )


def test_task_kind_supports_ltx25_native_audio_and_acestep_audio() -> None:
    assert model_has_native_audio("ltx-2.5") is True
    assert model_has_native_audio("minimax-h3") is True
    assert model_has_native_audio("wan-2.2-i2v") is False
    assert is_audio_task("audio", "acestep-1.5", []) is True
    assert is_audio_task(None, "acestep-1.5", []) is True
    assert is_video_task("audio", "acestep-1.5", []) is False
    assert is_video_task(None, "ltx-2.5", []) is True
    assert should_use_silent_lips("ltx-2.5", "Vent doux sur la mer", {}, "video") is False
    assert (
        should_use_silent_lips("ltx-2.5", 'Alice dit : "Bonjour !"', {}, "video") is True
    )


def test_compute_ltx25_segment_frames_multiple_of_8_plus_1() -> None:
    for sec in (1.0, 2.5, 5.0, 8.0, 10.0):
        frames = compute_ltx25_segment_frames(sec)
        assert frames >= 25
        assert (frames - 1) % 8 == 0


def _load_or_synthetic(path_str: str, fallback: dict[str, Any]) -> dict[str, Any]:
    p = Path(path_str)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(json.dumps(fallback))


def test_configure_zimage_and_flux2_klein_workflows() -> None:
    z_wf = _load_or_synthetic(
        "/home/instructeur/ComfyUI/_setup/ZImageTurbo_api.json",
        {
            "4": {"inputs": {"text": ""}},
            "6": {"inputs": {"width": 1024, "height": 1024}},
            "8": {"inputs": {"seed": 1, "steps": 8}},
            "10": {"inputs": {"filename_prefix": "z"}},
        },
    )
    configure_zimage_turbo_graph(
        z_wf, prompt="Portrait cinématique", ratio="16:9", seed=77, steps=8, prefix="z_test"
    )
    assert z_wf["6"]["inputs"]["width"] == 1344
    assert z_wf["6"]["inputs"]["height"] == 768
    assert z_wf["8"]["inputs"]["seed"] == 77
    assert z_wf["8"]["inputs"]["steps"] == 8
    assert z_wf["10"]["inputs"]["filename_prefix"] == "z_test"

    f_wf = _load_or_synthetic(
        "/home/instructeur/ComfyUI/_setup/Flux2Klein9B_api.json",
        {
            "4": {"inputs": {"text": ""}},
            "6": {"inputs": {"width": 1024, "height": 1024}},
            "7": {"inputs": {"width": 1024, "height": 1024, "steps": 4}},
            "8": {"inputs": {"positive": ["4", 0], "negative": ["5", 0]}},
            "10": {"inputs": {"noise_seed": 1}},
            "13": {"inputs": {"filename_prefix": "flux"}},
        },
    )
    configure_flux2_klein_graph(
        f_wf,
        prompt="Le personnage tient une lanterne",
        ratio="9:16",
        seed=99,
        steps=4,
        prefix="f_test",
        image_filenames=["ref1.png", "ref2.png"],
    )
    assert f_wf["6"]["inputs"]["width"] == 768
    assert f_wf["7"]["inputs"]["width"] == 768
    assert f_wf["13"]["inputs"]["filename_prefix"] == "f_test"
    assert f_wf["20_1"]["inputs"]["image"] == "ref1.png"
    assert f_wf["20_2"]["inputs"]["image"] == "ref2.png"
    assert f_wf["8"]["inputs"]["positive"] == ["23_2", 0]
    assert f_wf["8"]["inputs"]["negative"] == ["24_2", 0]


def test_configure_ltx25_flashvsr_and_acestep_workflows() -> None:
    ltx_t2v = _load_or_synthetic(
        "/home/instructeur/ComfyUI/_setup/LTX25_T2V_api.json",
        {
            "6": {"inputs": {"text": ""}},
            "7": {"inputs": {"text": "neg"}},
            "8": {"inputs": {"frame_rate": 24.0}},
            "9": {"inputs": {"width": 640, "height": 352, "length": 121}},
            "10": {"inputs": {"frames_number": 121, "frame_rate": 24.0}},
            "12": {"inputs": {"noise_seed": 1}},
            "20": {"inputs": {"noise_seed": 2}},
            "28": {"inputs": {"fps": 24.0}},
            "29": {"inputs": {"filename_prefix": "video/ltx"}},
        },
    )
    configure_ltx25_graph(
        ltx_t2v,
        prompt="Océan agité au crépuscule",
        seed=12,
        duration_sec=5.0,
        ratio="16:9",
        prefix="video/ltx_t",
        silent_lips=True,
    )
    # Stage 1 (half-res) strictement multiple de 32
    assert ltx_t2v["9"]["inputs"]["width"] == 640
    assert ltx_t2v["9"]["inputs"]["height"] == 352
    assert ltx_t2v["9"]["inputs"]["width"] % 32 == 0
    assert ltx_t2v["9"]["inputs"]["height"] % 32 == 0
    assert ltx_t2v["9"]["inputs"]["length"] == 121
    assert SILENT_LIPS_AUDIO_LINE in ltx_t2v["6"]["inputs"]["text"]
    assert SILENT_LIPS_NEGATIVE_TOKENS in ltx_t2v["7"]["inputs"]["text"]

    vsr = _load_or_synthetic(
        "/home/instructeur/ComfyUI/_setup/FlashVSR_Upscale_api.json",
        {
            "1": {"inputs": {"file": "in.mp4"}},
            "3": {"inputs": {"preset": "Balanced (2x Quality)", "audio": ["2", 1]}},
            "4": {"inputs": {"width": 1920, "height": 1080}},
            "5": {"inputs": {"audio": ["3", 1]}},
            "6": {"inputs": {"filename_prefix": "video/flashvsr"}},
        },
    )
    configure_flashvsr_graph(
        vsr,
        video_filename="in.mp4",
        target_w=1920,
        target_h=1080,
        prefix="video/vsr_test",
        has_audio=False,
    )
    assert "audio" not in vsr["3"]["inputs"]
    assert "audio" not in vsr["5"]["inputs"]
    assert vsr["4"]["inputs"]["width"] == 1920

    ace = _load_or_synthetic(
        "/home/instructeur/ComfyUI/_setup/AceStep15_api.json",
        {
            "5": {"inputs": {"tags": "", "lyrics": "", "duration": 10.0, "seed": 1}},
            "7": {"inputs": {"seconds": 10.0}},
            "8": {"inputs": {"seed": 1}},
            "10": {"inputs": {"filename_prefix": "audio/ace"}},
        },
    )
    configure_acestep_graph(
        ace, tags="synthwave sombre 105 bpm", duration_sec=25.0, seed=7, prefix="audio/t"
    )
    assert ace["5"]["inputs"]["duration"] == 25.0
    assert ace["7"]["inputs"]["seconds"] == 25.0
    assert ace["10"]["inputs"]["filename_prefix"] == "audio/t"


def test_split_upscale_chunks_avoids_short_tail_clips_for_flashvsr() -> None:
    chunks = _split_upscale_chunks(8.5, chunk_sec=4.0, src_fps=24.0, min_frames=22)
    assert len(chunks) == 3
    for _start, span in chunks:
        assert span * 24.0 >= 22.0
    assert sum(span for _, span in chunks) == pytest.approx(8.5, abs=1e-6)


@pytest.mark.asyncio
async def test_interpolate_video_fps_rife_mocked_comfyui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Vérifie le calcul de multiplicateur RIFE v4.26 et le remplacement atomique."""
    comfy_dir = tmp_path / "comfy"
    wf_dir = comfy_dir / "_setup"
    ckpt_dir = comfy_dir / "custom_nodes/ComfyUI-Frame-Interpolation/ckpts/rife"
    out_dir = comfy_dir / "output/video"
    wf_dir.mkdir(parents=True)
    ckpt_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    rife_wf = _load_or_synthetic(
        "/home/instructeur/ComfyUI/_setup/RIFE_VFI_api.json",
        {
            "1": {"inputs": {"file": "in.mp4"}},
            "2": {"inputs": {"video": ["1", 0]}},
            "3": {"inputs": {"multiplier": 2, "frames": ["2", 0]}},
            "4": {"inputs": {"images": ["3", 0], "audio": ["2", 1], "fps": ["2", 2]}},
            "5": {"inputs": {"filename_prefix": "video/rife_vfi", "video": ["4", 0]}},
        },
    )
    (wf_dir / "RIFE_VFI_api.json").write_text(json.dumps(rife_wf), encoding="utf-8")
    (ckpt_dir / "rife426.pth").write_bytes(b"stub_rife")

    src_video = tmp_path / "clip.mp4"
    src_video.write_bytes(b"original_clip_bytes")
    rife_produced = out_dir / "rife_vfi_00001_.mp4"
    rife_produced.write_bytes(b"interpolated_48fps_mp4_payload" * 50)

    captured_prompt: dict[str, Any] = {}

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def get(self, url: str) -> _FakeResp:
            if url.endswith("/system_stats"):
                return _FakeResp(200, {"system": {}})
            if "/history/" in url:
                return _FakeResp(
                    200,
                    {
                        "pid_rife_1": {
                            "status": {"status_str": "success"},
                            "outputs": {
                                "5": {
                                    "videos": [
                                        {
                                            "filename": rife_produced.name,
                                            "subfolder": "video",
                                        }
                                    ]
                                }
                            },
                        }
                    },
                )
            return _FakeResp(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None) -> _FakeResp:
            if json and "prompt" in json:
                captured_prompt.update(json["prompt"])
            return _FakeResp(200, {"prompt_id": "pid_rife_1"})

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)

    res = await interpolate_video_fps_rife(
        src_video,
        target_fps=48,
        source_info={"fps": 16.0, "duration": 5.0, "has_audio": False},
        comfy_dir=comfy_dir,
    )
    assert res["interpolated"] is True
    assert res["engine"] == "rife426"
    assert res["multiplier"] == 3
    assert res["effectiveFps"] == 48.0
    assert captured_prompt["3"]["inputs"]["multiplier"] == 3
    assert "audio" not in captured_prompt["4"]["inputs"]
    assert src_video.read_bytes().startswith(b"interpolated_48fps_mp4_payload")
    assert not rife_produced.exists()


@pytest.mark.asyncio
async def test_interpolate_video_fps_ffmpeg_uses_rife_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import video_postprocess

    dummy = tmp_path / "vid.mp4"
    dummy.write_bytes(b"stub")

    async def _fake_probe(path: Path, cancel_event: Any = None) -> dict[str, Any]:
        return {"fps": 24.0, "nb_frames": 120, "duration": 5.0, "has_audio": True}

    async def _fake_rife(path: Path, **kwargs: Any) -> dict[str, Any]:
        return {"interpolated": True, "engine": "rife426", "targetFps": 48}

    monkeypatch.setattr(video_postprocess, "probe_video_info", _fake_probe)
    monkeypatch.setattr(video_postprocess, "interpolate_video_fps_rife", _fake_rife)

    res = await interpolate_video_fps_ffmpeg(dummy, target_fps=48, use_rife=True)
    assert res["interpolated"] is True
    assert res["engine"] == "rife426"


def test_discover_local_models_runs_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.local_worker.server as worker_server

    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", tmp_path)
    models = _discover_local_models()
    assert isinstance(models, list)
    ids = [m["id"] for m in models]
    assert len(ids) == len(set(ids))


@pytest.mark.asyncio
async def test_estimate_workload_supports_sota_2026_models(tmp_path: Path) -> None:
    from app.api.routes_generation import WorkloadEstimateRequest, estimate_workload
    from app.storage.json_store import JSONDocumentStore

    store = JSONDocumentStore(tmp_path)

    ltx_est = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Plan sur une rue pluvieuse la nuit. La caméra glisse lentement vers un néon.",
            modelId="ltx-2.5",
            type="video",
            duration="auto",
        ),
        store=store,
    )
    assert ltx_est["vramTotalGb"] == 16.0
    assert ltx_est["estimatedVramGb"] <= 16.0
    assert ltx_est["estimatedSecondsGpu"] == 522

    ltx_720_est = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Plan sur une rue pluvieuse la nuit.",
            modelId="ltx-2.5",
            type="video",
            duration="5s",
            resolution="720p",
        ),
        store=store,
    )
    assert ltx_720_est["estimatedSecondsGpu"] == 180

    zimg_est = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Portrait réaliste studio",
            modelId="z-image-turbo",
            type="image",
        ),
        store=store,
    )
    assert zimg_est["estimatedSecondsGpu"] == 10
    assert zimg_est["vramTotalGb"] == 16.0

    vsr_est = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Upscale 4K",
            modelId="flashvsr-upscale",
            type="upscale",
        ),
        store=store,
    )
    assert vsr_est["estimatedSecondsGpu"] == 370
    assert vsr_est["estimatedVramGb"] == 8.5

    vsr_4k_est = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Upscale 4K",
            modelId="flashvsr-upscale",
            type="upscale",
            resolution="4K",
        ),
        store=store,
    )
    assert vsr_4k_est["estimatedSecondsGpu"] == 740

    ace_est = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Synthwave 110 bpm",
            modelId="acestep-1.5",
            type="audio",
            duration="30s",
        ),
        store=store,
    )
    assert ace_est["totalDurationSec"] == 30.0
    assert ace_est["estimatedSecondsGpu"] >= 6
    assert ace_est["estimatedVramGb"] == 12.1

    for ls_type in ("lip_sync", "lipsync"):
        ls_est = await estimate_workload(
            WorkloadEstimateRequest(
                prompt='@Marcus "Test"',
                modelId="latentsync",
                type=ls_type,
            ),
            store=store,
        )
        assert ls_est["estimatedSecondsGpu"] == 300
        assert ls_est["estimatedVramGb"] == 10.2

        s2v_est = await estimate_workload(
            WorkloadEstimateRequest(
                prompt='@Marcus "Test"',
                modelId="wan2.2-s2v",
                type=ls_type,
            ),
            store=store,
        )
        assert s2v_est["estimatedSecondsGpu"] == 290
        assert s2v_est["estimatedVramGb"] == 13.8


@pytest.mark.asyncio
async def test_estimate_klein_uses_cold_load_calibration(tmp_path: Path) -> None:
    from app.api.routes_generation import WorkloadEstimateRequest, estimate_workload
    from app.storage.json_store import JSONDocumentStore

    store = JSONDocumentStore(tmp_path)
    std = await estimate_workload(
        WorkloadEstimateRequest(prompt="Pomme rouge", modelId="flux-2-klein-9b", type="image"),
        store=store,
    )
    hires = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Pomme rouge",
            modelId="flux-2-klein-9b",
            type="image",
            resolution="1536x1024",
        ),
        store=store,
    )
    # 19 s mesurés à froid : l'estimation couvre le chargement, indépendamment de la résolution.
    assert std["estimatedSecondsGpu"] == 20
    assert hires["estimatedSecondsGpu"] == 20


@pytest.mark.asyncio
async def test_estimate_qwen_image21_heretic_calibrated(tmp_path: Path) -> None:
    from app.api.routes_generation import WorkloadEstimateRequest, estimate_workload
    from app.storage.json_store import JSONDocumentStore

    store = JSONDocumentStore(tmp_path)
    std = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Pêcheur à l'aube", modelId="qwen-image-2.1-heretic", type="image"
        ),
        store=store,
    )
    hires = await estimate_workload(
        WorkloadEstimateRequest(
            prompt="Pêcheur à l'aube",
            modelId="qwen-image-2.1-heretic",
            type="image",
            resolution="1536x1024",
        ),
        store=store,
    )
    # Smoke direct ComfyUI (2026-12-24) : 28 s en 1024x1024, pic total 15 027 MiB.
    assert std["estimatedSecondsGpu"] == 30
    assert std["estimatedVramGb"] == 14.5
    assert hires["estimatedSecondsGpu"] == 45


@pytest.mark.asyncio
async def test_lean_stack_fallback_routes_legacy_ids_to_flux2_klein_and_ltx25(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Si seuls FLUX.2 [klein 9B] et LTX-2.5 existent, les IDs hérités routent sans erreur."""
    import asyncio

    import httpx
    from httpx import ASGITransport

    import app.local_worker.server as worker_server
    from app.local_worker.model_swapper import ModelSwapper
    from app.local_worker.server import create_worker_app

    comfy_dir = tmp_path / "ComfyUI"
    setup_dir = comfy_dir / "_setup"
    m_dir = comfy_dir / "models"
    diff_dir = m_dir / "diffusion_models"
    te_dir = m_dir / "text_encoders"
    vae_dir = m_dir / "vae"
    ups_dir = m_dir / "latent_upscale_models"
    out_video = comfy_dir / "output" / "video"
    out_root = comfy_dir / "output"
    for d in (setup_dir, diff_dir, te_dir, vae_dir, ups_dir, out_video, out_root):
        d.mkdir(parents=True, exist_ok=True)

    # Poids présents uniquement pour FLUX.2 [klein 9B] et LTX-2.5 22B
    (diff_dir / "flux-2-klein-9b-Q8_0.gguf").write_bytes(b"FK9B")
    (te_dir / "qwen_3_8b_fp8mixed.safetensors").write_bytes(b"Q38B")
    (vae_dir / "full_encoder_small_decoder.safetensors").write_bytes(b"SDVAE")
    (diff_dir / "ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf").write_bytes(b"LTX")
    (te_dir / "gemma4_12b_ltx25-int8.safetensors").write_bytes(b"GEMMA")
    (vae_dir / "ltx-2.5-video-vae-bf16.safetensors").write_bytes(b"LVAE")
    (vae_dir / "ltx-2.5-audio-vae-bf16.safetensors").write_bytes(b"LAVAE")
    (ups_dir / "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors").write_bytes(b"LUPS")

    flux_graph = {
        "4": {"inputs": {"text": ""}},
        "6": {"inputs": {"width": 1024, "height": 1024}},
        "7": {"inputs": {"width": 1024, "height": 1024, "steps": 4}},
        "8": {"inputs": {"positive": ["4", 0], "negative": ["5", 0]}},
        "10": {"inputs": {"noise_seed": 1}},
        "13": {"inputs": {"filename_prefix": "flux"}},
    }
    ltx_graph = {
        "6": {"inputs": {"text": ""}},
        "7": {"inputs": {"text": "neg"}},
        "8": {"inputs": {"frame_rate": 24.0}},
        "9": {"inputs": {"width": 640, "height": 352, "length": 121}},
        "10": {"inputs": {"frames_number": 121, "frame_rate": 24.0}},
        "12": {"inputs": {"noise_seed": 1}},
        "20": {"inputs": {"noise_seed": 2}},
        "28": {"inputs": {"fps": 24.0}},
        "29": {"inputs": {"filename_prefix": "video/ltx"}},
        "30": {"inputs": {"image": "start.png"}},
        "31": {"inputs": {"width": 1280, "height": 704}},
    }
    (setup_dir / "Flux2Klein9B_api.json").write_text(json.dumps(flux_graph), encoding="utf-8")
    (setup_dir / "LTX25_T2V_api.json").write_text(json.dumps(ltx_graph), encoding="utf-8")
    (setup_dir / "LTX25_I2V_api.json").write_text(json.dumps(ltx_graph), encoding="utf-8")
    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", comfy_dir)

    async def _noop_weave(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {"muxed": False}

    async def _noop_interp(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {"interpolated": False}

    async def _fake_last_frame(_src: Path, dst: Path) -> None:
        dst.write_bytes(b"\x89PNG\r\n\x1a\nFRAME")

    monkeypatch.setattr("app.services.audio_weaver.weave_audio_into_video_segment", _noop_weave)
    monkeypatch.setattr("app.services.video_postprocess.interpolate_video_fps_ffmpeg", _noop_interp)
    monkeypatch.setattr("app.services.video_frames.extract_last_frame", _fake_last_frame)

    submitted: list[tuple[str, dict[str, Any]]] = []
    counter = 0

    class _Resp:
        def __init__(self, code: int, body: dict[str, Any] | None = None, raw: bytes = b"") -> None:
            self.status_code = code
            self._body = body or {}
            self.content = raw
            self.text = json.dumps(self._body)

        def json(self) -> dict[str, Any]:
            return self._body

    class _Client:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> _Resp:
            if url.endswith("/system_stats"):
                return _Resp(200, {"system": {}})
            if "/history/" in url:
                pid = url.rsplit("/", 1)[-1]
                if pid.startswith("flux_"):
                    fname = f"task_{pid}.png"
                    (out_root / fname).write_bytes(b"\x89PNG\r\n\x1a\nOUT")
                    flux_hist = {
                        pid: {
                            "status": {"status_str": "success"},
                            "outputs": {"13": {"images": [{"filename": fname, "subfolder": ""}]}},
                        }
                    }
                    return _Resp(200, flux_hist)
                vname = f"ltx_{pid}.mp4"
                (out_video / vname).write_bytes(b"\x00\x00\x00\x18ftypmp42")
                ltx_hist = {
                    pid: {
                        "status": {"status_str": "success"},
                        "outputs": {"29": {"gifs": [{"filename": vname, "subfolder": "video"}]}},
                    }
                }
                return _Resp(200, ltx_hist)
            return _Resp(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None) -> _Resp:
            nonlocal counter
            if url.endswith("/prompt") and json is not None:
                counter += 1
                g = json["prompt"]
                is_flux = "13" in g and "29" not in g
                kind = "flux" if is_flux else "ltx"
                pid = f"{kind}_{counter}"
                submitted.append((kind, g))
                return _Resp(200, {"prompt_id": pid})
            return _Resp(200, {})

    real_async_client = httpx.AsyncClient

    def _factory(*args: Any, **kwargs: Any) -> Any:
        if "transport" in kwargs:
            return real_async_client(*args, **kwargs)
        return _Client(*args, **kwargs)

    monkeypatch.setattr(worker_server.httpx, "AsyncClient", _factory)

    storage = tmp_path / "storage"
    storage.mkdir(parents=True, exist_ok=True)
    w_app = create_worker_app(
        model_swapper=ModelSwapper(),
        storage_dir=storage,
        simulation_mode=False,
    )

    async def _wait(client: httpx.AsyncClient, tid: str) -> dict[str, Any]:
        for _ in range(40):
            r = await client.get(f"/tasks/{tid}/status")
            d = r.json()
            if d["status"] in ("completed", "failed", "error"):
                return d
            await asyncio.sleep(0.05)
        pytest.fail(f"Timeout {tid}")

    async with httpx.AsyncClient(transport=ASGITransport(app=w_app), base_url="http://w") as client:
        for tid, mid, mtype, extra in (
            ("img_noctq", "noctq-v4", "image", {"steps": 25}),
            ("img_zimg", "z-image-turbo", "image", {"steps": 8}),
            ("vid_mm", "minimax-h3", "video", {"duration": "5s"}),
            (
                "vid_wan_chain",
                "wan-2.2-i2v",
                "video",
                {
                    "scriptPlan": {
                        "segments": [
                            {"index": 1, "duration_sec": 5.0, "action_prompt": "Plan 1"},
                            {"index": 2, "duration_sec": 5.0, "action_prompt": "Plan 2"},
                        ]
                    }
                },
            ),
        ):
            r = await client.post(
                "/infer",
                json={
                    "taskId": tid,
                    "modelId": mid,
                    "type": mtype,
                    "prompt": "Studio test",
                    "parameters": extra,
                },
            )
            assert r.status_code == 200
            done = await _wait(client, tid)
            assert done["status"] == "completed", done

    assert [k for k, _ in submitted] == ["flux", "flux", "ltx", "ltx", "ltx"]
    assert submitted[0][1]["13"]["inputs"]["filename_prefix"].startswith("task_")


@pytest.mark.asyncio
async def test_latentsync_silent_portrait_falls_back_to_ltx25_i2v_when_wan22_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Si Wan 2.2 high-noise est absent, LatentSync anime le portrait via LTX-2.5 I2V."""
    import httpx

    import app.local_worker.server as worker_server
    import app.services.lipsync_dubber as ls_dub

    comfy_dir = tmp_path / "ComfyUI"
    setup_dir = comfy_dir / "_setup"
    m_dir = comfy_dir / "models"
    out_vid = comfy_dir / "output" / "video"
    for d in (
        setup_dir,
        m_dir / "diffusion_models",
        m_dir / "text_encoders",
        m_dir / "vae",
        m_dir / "latent_upscale_models",
        out_vid,
    ):
        d.mkdir(parents=True, exist_ok=True)

    (m_dir / "diffusion_models" / "ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf").write_bytes(b"LTX")
    (m_dir / "text_encoders" / "gemma4_12b_ltx25-int8.safetensors").write_bytes(b"GEMMA")
    (m_dir / "vae" / "ltx-2.5-video-vae-bf16.safetensors").write_bytes(b"LVAE")
    (m_dir / "vae" / "ltx-2.5-audio-vae-bf16.safetensors").write_bytes(b"LAVAE")
    (
        m_dir / "latent_upscale_models" / "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
    ).write_bytes(b"LUPS")
    ltx_graph = {
        "6": {"inputs": {"text": ""}},
        "7": {"inputs": {"text": "neg"}},
        "8": {"inputs": {"frame_rate": 24.0}},
        "9": {"inputs": {"width": 640, "height": 352, "length": 121}},
        "10": {"inputs": {"frames_number": 121, "frame_rate": 24.0}},
        "12": {"inputs": {"noise_seed": 1}},
        "20": {"inputs": {"noise_seed": 2}},
        "28": {"inputs": {"fps": 24.0}},
        "29": {"inputs": {"filename_prefix": "video/LTX25_i2v"}},
        "30": {"inputs": {"image": "start.png"}},
        "31": {"inputs": {"width": 1280, "height": 704}},
    }
    (setup_dir / "LTX25_T2V_api.json").write_text(json.dumps(ltx_graph), encoding="utf-8")
    (setup_dir / "LTX25_I2V_api.json").write_text(json.dumps(ltx_graph), encoding="utf-8")
    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", comfy_dir)
    monkeypatch.setattr(ls_dub, "_resolve_comfy_dir", lambda: comfy_dir)

    posted: list[dict[str, Any]] = []

    class _Resp:
        def __init__(self, code: int, body: dict[str, Any]) -> None:
            self.status_code = code
            self._body = body

        def json(self) -> dict[str, Any]:
            return self._body

    class _Client:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> _Resp:
            if url.endswith("/system_stats"):
                return _Resp(200, {"system": {}})
            if "/history/" in url:
                pid = url.rsplit("/", 1)[-1]
                return _Resp(200, {pid: {"status": {"status_str": "success"}}})
            return _Resp(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None) -> _Resp:
            if url.endswith("/prompt") and json is not None:
                g = json["prompt"]
                posted.append(g)
                pref = g["29"]["inputs"]["filename_prefix"].split("/")[-1]
                (out_vid / f"{pref}_00001.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
                return _Resp(200, {"prompt_id": "ls_ltx_1"})
            return _Resp(200, {})

    monkeypatch.setattr(httpx, "AsyncClient", _Client)

    src_img = tmp_path / "portrait.png"
    src_img.write_bytes(b"\x89PNG\r\n\x1a\nPORTRAIT")
    out_mp4 = tmp_path / "base.mp4"
    ok = await ls_dub._generate_silent_portrait_base_video(src_img, out_mp4, "Sourire naturel", 3.0)
    assert ok is True
    assert out_mp4.is_file()
    assert len(posted) == 1
    assert "30" in posted[0] and posted[0]["30"]["inputs"]["image"].startswith("ls_portrait_")


@pytest.mark.asyncio
async def test_video_upscale_seedvr2_falls_back_to_flashvsr_when_seedvr2_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Si SeedVR2 7B/3B est absent, FlashVSR 1.1 prend le relais pour tout upscale vidéo."""
    import asyncio

    import httpx
    from httpx import ASGITransport

    import app.local_worker.server as worker_server
    from app.local_worker.model_swapper import ModelSwapper
    from app.local_worker.server import create_worker_app

    comfy_dir = tmp_path / "ComfyUI"
    setup_dir = comfy_dir / "_setup"
    fvsr_dir = comfy_dir / "models" / "FlashVSR"
    out_vid = comfy_dir / "output" / "video"
    for d in (setup_dir, fvsr_dir, out_vid, comfy_dir / "input"):
        d.mkdir(parents=True, exist_ok=True)
    for fn in ("FlashVSR1_1.safetensors", "LQ_proj_in.safetensors", "TCDecoder.safetensors"):
        (fvsr_dir / fn).write_bytes(b"FVSR")

    fvsr_graph = {
        "1": {"inputs": {"file": "in.mp4"}},
        "3": {"inputs": {"preset": "Balanced (2x Quality)", "audio": ["2", 1]}},
        "4": {"inputs": {"width": 1920, "height": 1080}},
        "5": {"inputs": {"audio": ["3", 1]}},
        "6": {"inputs": {"filename_prefix": "video/flashvsr"}},
    }
    (setup_dir / "FlashVSR_Upscale_api.json").write_text(json.dumps(fvsr_graph), encoding="utf-8")
    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", comfy_dir)

    async def _fake_probe(_p: Path) -> dict[str, Any]:
        return {"width": 640, "height": 360, "fps": 24.0, "duration": 2.0, "nb_frames": 48}

    monkeypatch.setattr("app.services.video_postprocess.probe_video_info", _fake_probe)

    submitted: list[dict[str, Any]] = []

    class _Resp:
        def __init__(self, code: int, body: dict[str, Any]) -> None:
            self.status_code = code
            self._body = body
            self.text = json.dumps(body)

        def json(self) -> dict[str, Any]:
            return self._body

    class _Client:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> _Resp:
            if url.endswith("/system_stats"):
                return _Resp(200, {"system": {}})
            if "/history/" in url:
                pid = url.rsplit("/", 1)[-1]
                vname = f"flashvsr_up_{pid}.mp4"
                (out_vid / vname).write_bytes(b"\x00\x00\x00\x18ftypmp42")
                hist = {
                    pid: {
                        "status": {"status_str": "success"},
                        "outputs": {"6": {"gifs": [{"filename": vname, "subfolder": "video"}]}},
                    }
                }
                return _Resp(200, hist)
            return _Resp(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None) -> _Resp:
            if url.endswith("/prompt") and json is not None:
                submitted.append(json["prompt"])
                return _Resp(200, {"prompt_id": "fvsr_1"})
            return _Resp(200, {})

    real_async_client = httpx.AsyncClient

    def _factory(*args: Any, **kwargs: Any) -> Any:
        if "transport" in kwargs:
            return real_async_client(*args, **kwargs)
        return _Client(*args, **kwargs)

    monkeypatch.setattr(worker_server.httpx, "AsyncClient", _factory)

    storage = tmp_path / "storage"
    storage.mkdir(parents=True, exist_ok=True)
    src_mp4 = storage / "clip.mp4"
    src_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    w_app = create_worker_app(
        model_swapper=ModelSwapper(),
        storage_dir=storage,
        simulation_mode=False,
    )
    async with httpx.AsyncClient(transport=ASGITransport(app=w_app), base_url="http://w") as client:
        r = await client.post(
            "/infer",
            json={
                "taskId": "up_fallback",
                "modelId": "seedvr2-7b-sharp",
                "type": "upscale",
                "prompt": "Upscale 4K",
                "parameters": {"resolution": "4K", "aspectRatio": "16:9"},
                "references": {"upscaleSourceFilename": "clip.mp4"},
            },
        )
        assert r.status_code == 200
        for _ in range(40):
            st = (await client.get("/tasks/up_fallback/status")).json()
            if st["status"] in ("completed", "failed", "error"):
                break
            await asyncio.sleep(0.05)
        assert st["status"] == "completed", st

    assert len(submitted) == 1
    assert submitted[0]["6"]["inputs"]["filename_prefix"].startswith("video/flashvsr_")
    assert submitted[0]["3"]["inputs"]["preset"] == "Balanced (2x Quality)"
