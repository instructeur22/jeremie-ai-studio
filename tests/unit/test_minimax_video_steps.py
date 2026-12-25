"""Tests unitaires et bout-en-bout des steps vidéo et graphes ComfyUI MiniMax H3."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport

import app.local_worker.server as worker_server
from app.local_worker.graphs import (
    configure_minimax_h3_graph,
    resolve_effective_steps,
    resolve_minimax_megapixels,
)
from app.local_worker.model_swapper import ModelSwapper
from app.local_worker.server import create_worker_app


def _sample_t2v_graph() -> dict[str, dict[str, Any]]:
    return {
        "92": {"inputs": {"filename_prefix": "video/MiniMax_H3"}},
        "115": {"inputs": {"aspect_ratio": "16:9 (Widescreen)"}},
        "140:129": {"inputs": {"noise_seed": 1}},
        "140:131": {"inputs": {"prompt": ""}},
        "140:133": {"inputs": {"value": 5}},
        "140:137": {"inputs": {"value": 20}},
        "140:138": {"inputs": {"value": 8}},
        "140:139": {"inputs": {"value": False}},
    }


def _sample_i2v_graph() -> dict[str, dict[str, Any]]:
    return {
        "92": {"inputs": {"filename_prefix": "video/MiniMax_H3"}},
        "114": {"inputs": {"image": "init.png"}},
        "115": {"inputs": {"aspect_ratio": "16:9 (Widescreen)"}},
        "105:15": {"inputs": {"noise_seed": 1}},
        "105:104": {"inputs": {"prompt": ""}},
        "105:111": {"inputs": {"value": 5}},
        "105:124": {"inputs": {"value": 20}},
        "105:125": {"inputs": {"value": 8}},
        "105:126": {"inputs": {"value": False}},
    }


def _sample_noctq_graph() -> dict[str, dict[str, Any]]:
    return {
        "4": {"inputs": {"prompt": "", "negative_prompt": ""}},
        "5": {"inputs": {"width": 1024, "height": 1536}},
        "6": {"inputs": {"seed": 1, "steps": 20}},
        "8": {"inputs": {"filename_prefix": "task"}},
    }


@pytest.mark.parametrize(
    ("parameters", "fallback", "expected"),
    [
        (None, None, 25),
        ({}, None, 25),
        ({"steps": None}, None, 25),
        ({"steps": 0}, None, 25),
        ({"steps": -5}, 20, 20),
        ({"steps": True}, None, 25),
        ({}, True, 25),
        ({"steps": "bad"}, 22, 22),
        ({"steps": "25.0"}, None, 25),
        ({"steps": 20.0}, None, 20),
        ({"steps": float("inf")}, 22, 22),
        ({"steps": float("-inf")}, None, 25),
        ({"steps": float("nan")}, 21, 21),
        ({"steps": 20}, 30, 20),
        ({"steps": "25"}, None, 25),
        ({}, 24, 24),
        ({}, 80, 50),
        ({"steps": 80}, None, 50),
    ],
)
def test_resolve_effective_steps(
    parameters: dict[str, Any] | None, fallback: Any, expected: int
) -> None:
    """Résout le nombre d'étapes avec repli sûr à 25 et gestion des flottants/inf."""
    assert resolve_effective_steps(parameters, fallback) == expected


@pytest.mark.parametrize(
    ("resolution", "expected"),
    [
        (None, 0.4),
        ("", 0.4),
        ("480p", 0.4),
        ("720p", 0.9),
        ("1080p", 0.9),
        ("4K", 0.9),
        ("2160p", 0.9),
    ],
)
def test_resolve_minimax_megapixels(resolution: str | None, expected: float) -> None:
    """720p/1080p/4K câblent 0,9 MP (plafond VRAM) ; le reste reste en 0,4 MP rapide."""
    assert resolve_minimax_megapixels(resolution) == expected


def test_configure_minimax_h3_t2v_uses_full_steps_and_disables_turbo() -> None:
    """À 25 steps (défaut haute qualité), MiniMax T2V désactive le LoRA Turbo 8-step."""
    graph = _sample_t2v_graph()
    configure_minimax_h3_graph(
        graph,
        prompt="Plan drone glaciaire",
        seed=4242,
        duration_sec=10.0,
        ratio_str="9:16 (Portrait Widescreen)",
        prefix="video/task_abc",
        effective_steps=25,
    )

    assert graph["140:139"]["inputs"]["value"] is False
    assert graph["140:137"]["inputs"]["value"] == 25
    assert graph["140:138"]["inputs"]["value"] == 8
    assert graph["140:131"]["inputs"]["prompt"] == "Plan drone glaciaire"
    assert graph["140:129"]["inputs"]["noise_seed"] == 4242
    assert graph["140:133"]["inputs"]["value"] == 10.0
    assert graph["115"]["inputs"]["aspect_ratio"] == "9:16 (Portrait Widescreen)"
    assert graph["92"]["inputs"]["filename_prefix"] == "video/task_abc"


def test_configure_minimax_h3_i2v_uses_20_steps_without_turbo() -> None:
    """À 20 steps, MiniMax I2V désactive le switch Turbo et injecte 20 dans 105:124."""
    graph = _sample_i2v_graph()
    configure_minimax_h3_graph(
        graph,
        prompt="Transition fluide",
        seed=99,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="video/task_part_002",
        effective_steps=20,
        image_filename="frame_001.png",
    )

    assert graph["105:126"]["inputs"]["value"] is False
    assert graph["105:124"]["inputs"]["value"] == 20
    assert graph["105:125"]["inputs"]["value"] == 8
    assert graph["114"]["inputs"]["image"] == "frame_001.png"
    assert graph["105:104"]["inputs"]["prompt"] == "Transition fluide"
    assert graph["105:15"]["inputs"]["noise_seed"] == 99
    assert graph["105:111"]["inputs"]["value"] == 5.0
    assert graph["92"]["inputs"]["filename_prefix"] == "video/task_part_002"


def test_configure_minimax_h3_enables_turbo_for_8_and_disables_at_9() -> None:
    """Frontière Turbo/Qualité : <= 8 active le Turbo LoRA, >= 9 repasse en mode complet."""
    i2v_turbo = _sample_i2v_graph()
    configure_minimax_h3_graph(
        i2v_turbo,
        prompt="Aperçu rapide I2V",
        seed=7,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="video/task_fast_i2v",
        effective_steps=8,
        image_filename="frame.png",
    )
    assert i2v_turbo["105:126"]["inputs"]["value"] is True
    assert i2v_turbo["105:125"]["inputs"]["value"] == 8
    assert i2v_turbo["105:124"]["inputs"]["value"] == 20
    assert i2v_turbo["114_crop"]["class_type"] == "ImageScale"
    assert i2v_turbo["114_crop"]["inputs"]["crop"] == "center"
    assert i2v_turbo["105:104"]["inputs"]["first_frame"] == ["114_crop", 0]

    t2v_nine = _sample_t2v_graph()
    configure_minimax_h3_graph(
        t2v_nine,
        prompt="Frontière 9",
        seed=8,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="video/task_9",
        effective_steps=9,
    )
    assert t2v_nine["140:139"]["inputs"]["value"] is False
    assert t2v_nine["140:137"]["inputs"]["value"] == 9


def test_configure_minimax_h3_clamps_extremes_and_handles_malformed_nodes() -> None:
    """Borne effective_steps à [1, 50] et ignore proprement des nœuds incomplets."""
    t2v_high = _sample_t2v_graph()
    configure_minimax_h3_graph(
        t2v_high,
        prompt="Clamp haut",
        seed=1,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="video/high",
        effective_steps=100,
    )
    assert t2v_high["140:139"]["inputs"]["value"] is False
    assert t2v_high["140:137"]["inputs"]["value"] == 50

    t2v_low = _sample_t2v_graph()
    configure_minimax_h3_graph(
        t2v_low,
        prompt="Clamp bas",
        seed=1,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="video/low",
        effective_steps=0,
    )
    assert t2v_low["140:139"]["inputs"]["value"] is True
    assert t2v_low["140:138"]["inputs"]["value"] == 1

    malformed: dict[str, Any] = {"140:139": None, "140:137": {"inputs": "not-a-dict"}}
    configure_minimax_h3_graph(
        malformed,
        prompt="Safe",
        seed=1,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="video/safe",
        effective_steps=25,
    )


def _setup_mock_comfyui(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, submitted_graphs: list[dict[str, Any]]
) -> Path:
    """Prépare un environnement ComfyUI isolé dans tmp_path et intercepte les appels HTTP."""
    comfy_dir = tmp_path / "ComfyUI"
    setup_dir = comfy_dir / "_setup"
    noctq_dir = setup_dir / "noctq"
    out_video_dir = comfy_dir / "output" / "video"
    out_img_dir = comfy_dir / "output"
    diff_dir = comfy_dir / "models" / "diffusion_models"
    te_h3_dir = comfy_dir / "models" / "text_encoders" / "H3"
    vae_dir = comfy_dir / "models" / "vae"
    for d in (setup_dir, noctq_dir, out_video_dir, out_img_dir, diff_dir, te_h3_dir, vae_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Poids MiniMax H3 INT8 complets (unet + TE + 2 VAE) pour _resolve_minimax_h3_weights
    (diff_dir / "minimax_h3_fl2va_pruned_int8_convrot.safetensors").write_bytes(b"MM")
    (te_h3_dir / "qwen3vl_32b_h3_ultra_uncensored_heretic_int8_convrot.safetensors").write_bytes(
        b"MMTE"
    )
    (vae_dir / "minimax_h3_video_vae_int8_convrot.safetensors").write_bytes(b"MMVVAE")
    (vae_dir / "minimax_h3_audio_vae_fp32.safetensors").write_bytes(b"MMAVAE")

    (setup_dir / "MiniMax_H3_T2V_Heretic_api.json").write_text(
        json.dumps(_sample_t2v_graph()), encoding="utf-8"
    )
    (setup_dir / "MiniMax_H3_I2V_Heretic_api.json").write_text(
        json.dumps(_sample_i2v_graph()), encoding="utf-8"
    )
    (noctq_dir / "NoctQ_V4_api.json").write_text(
        json.dumps(_sample_noctq_graph()), encoding="utf-8"
    )

    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", comfy_dir)

    async def _fake_extract_last_frame(_mp4: Path, out_png: Path) -> None:
        out_png.write_bytes(b"PNG_FRAME")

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
            self.args = args
            self.kwargs = kwargs

        async def __aenter__(self) -> _MockAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> _MockResponse:
            if url.endswith("/system_stats"):
                return _MockResponse(200, {"system": {}})
            if "/history/" in url:
                pid = url.rsplit("/", 1)[-1]
                is_img = pid == "prompt_img"
                if is_img:
                    img_file = out_img_dir / "img_out.png"
                    img_file.write_bytes(b"PNG_DATA")
                    outputs = {"8": {"images": [{"filename": "img_out.png", "subfolder": ""}]}}
                else:
                    vid_name = f"{pid}.mp4"
                    (out_video_dir / vid_name).write_bytes(b"MP4_DATA")
                    outputs = {
                        "92": {"videos": [{"filename": vid_name, "subfolder": "video"}]}
                    }
                return _MockResponse(
                    200,
                    {pid: {"status": {"status_str": "success"}, "outputs": outputs}},
                )
            return _MockResponse(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None) -> _MockResponse:
            nonlocal prompt_counter
            if url.endswith("/prompt") and json is not None:
                graph = json["prompt"]
                submitted_graphs.append(graph)
                prompt_counter += 1
                pid = "prompt_img" if "8" in graph else f"prompt_{prompt_counter}"
                return _MockResponse(200, {"prompt_id": pid})
            return _MockResponse(200, {})

    real_async_client = httpx.AsyncClient

    def _client_factory(*args: Any, **kwargs: Any) -> Any:
        if "transport" in kwargs:
            return real_async_client(*args, **kwargs)
        return _MockAsyncClient(*args, **kwargs)

    monkeypatch.setattr(worker_server.httpx, "AsyncClient", _client_factory)
    return comfy_dir


async def _wait_task_completed(client: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    for _ in range(40):
        res = await client.get(f"/tasks/{task_id}/status")
        assert res.status_code == 200
        body = res.json()
        if body["status"] in ("completed", "error", "cancelled"):
            return body
        await asyncio.sleep(0.05)
    pytest.fail(f"Tâche {task_id} non terminée dans les délais")


@pytest.mark.asyncio
async def test_infer_routes_effective_steps_across_video_and_image_branches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Vérifie le câblage /infer -> ComfyUI pour T2V défaut 25, I2V 20, chaîné et image."""
    submitted_graphs: list[dict[str, Any]] = []
    _setup_mock_comfyui(monkeypatch, tmp_path, submitted_graphs)

    storage_dir = tmp_path / "worker_storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    seed_img = storage_dir / "start.png"
    seed_img.write_bytes(b"PNG_SEED")

    app = create_worker_app(
        model_swapper=ModelSwapper(),
        storage_dir=storage_dir,
        simulation_mode=False,
    )

    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://worker"
    ) as client:
        # 1. Clip T2V simple sans steps -> défaut MiniMax turbo 8 steps
        r1 = await client.post(
            "/infer",
            json={
                "taskId": "vid_t2v_default",
                "modelId": "minimax-h3",
                "type": "video",
                "prompt": "Glacier drone",
                "parameters": {"aspectRatio": "9:16", "duration": "5s", "steps": None},
            },
        )
        assert r1.status_code == 200
        assert (await _wait_task_completed(client, "vid_t2v_default"))["status"] == "completed"

        # 2. Clip I2V simple avec steps=20 -> 20 steps sans Turbo, 720p -> 0,9 MP
        r2 = await client.post(
            "/infer",
            json={
                "taskId": "vid_i2v_20",
                "modelId": "minimax-h3",
                "type": "video",
                "prompt": "Mouse rotation",
                "parameters": {
                    "aspectRatio": "16:9",
                    "duration": "5s",
                    "steps": 20,
                    "resolution": "720p",
                },
                "references": {"startFrame": str(seed_img)},
            },
        )
        assert r2.status_code == 200
        assert (await _wait_task_completed(client, "vid_i2v_20"))["status"] == "completed"

        # 3. Séquence chaînée 2 plans (T2V -> I2V) sans steps -> 25 steps sur les 2 plans
        r3 = await client.post(
            "/infer",
            json={
                "taskId": "vid_chained_2",
                "modelId": "minimax-h3",
                "type": "video",
                "prompt": "Plan 1. Plan 2.",
                "parameters": {
                    "aspectRatio": "16:9",
                    "scriptPlan": {
                        "segments": [
                            {"index": 1, "duration_sec": 5.0, "action_prompt": "Opening shot"},
                            {"index": 2, "duration_sec": 5.0, "action_prompt": "Follow-up shot"},
                        ]
                    },
                },
            },
        )
        assert r3.status_code == 200
        assert (await _wait_task_completed(client, "vid_chained_2"))["status"] == "completed"

        # 4. Image NoctQ avec steps=30 -> 30 dans le nœud 6
        r4 = await client.post(
            "/infer",
            json={
                "taskId": "img_noctq_30",
                "modelId": "noctq-v4",
                "type": "image",
                "prompt": "Portrait cinema",
                "parameters": {"aspectRatio": "16:9", "steps": 30},
            },
        )
        assert r4.status_code == 200
        assert (await _wait_task_completed(client, "img_noctq_30"))["status"] == "completed"

    assert len(submitted_graphs) == 5
    # 1: T2V simple défaut turbo 8 (resolution absente -> 0,4 MP)
    assert submitted_graphs[0]["140:139"]["inputs"]["value"] is True
    assert submitted_graphs[0]["140:138"]["inputs"]["value"] == 8
    assert submitted_graphs[0]["115"]["inputs"]["megapixels"] == 0.4
    # 2: I2V simple 20 steps sans turbo, 720p -> 0,9 MP
    assert submitted_graphs[1]["105:126"]["inputs"]["value"] is False
    assert submitted_graphs[1]["105:124"]["inputs"]["value"] == 20
    assert submitted_graphs[1]["115"]["inputs"]["megapixels"] == 0.9
    # 3: Chaîné plan 1 (T2V) et plan 2 (I2V) en turbo 8 par défaut
    assert submitted_graphs[2]["140:139"]["inputs"]["value"] is True
    assert submitted_graphs[2]["140:138"]["inputs"]["value"] == 8
    assert submitted_graphs[3]["105:126"]["inputs"]["value"] is True
    assert submitted_graphs[3]["105:125"]["inputs"]["value"] == 8
    # 4: Image NoctQ à 30
    assert submitted_graphs[4]["6"]["inputs"]["steps"] == 30
