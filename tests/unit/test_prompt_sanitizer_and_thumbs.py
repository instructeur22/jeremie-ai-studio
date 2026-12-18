"""Tests unitaires TDD pour l'assainissement des prompts de diffusion et les miniatures vidéo."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.local_worker.graphs import (
    configure_minimax_h3_graph,
    configure_noctq_graph,
    configure_wan22_graph,
)
from app.local_worker.server import _COMFYUI_DIR
from app.models.domain import GenerationParameters, TaskStatus
from app.services.brand_compiler import BrandContextCompiler
from app.services.prompt_sanitizer import ANTI_TEXT_NEGATIVE_TOKENS, sanitize_diffusion_prompt
from app.services.story_director import build_chained_segment_prompt
from app.services.task_orchestrator import GenerationCreateRequest, TaskOrchestrator
from app.services.video_frames import extract_video_thumbnail
from app.storage.json_store import JSONDocumentStore
from app.storage.media_store import MediaFileStore


class _DummyWorker:
    def __init__(self) -> None:
        self.inferred_specs: list[dict] = []

    async def get_active_worker_url(self) -> tuple[str, str]:
        return "local", "http://127.0.0.1:8190"

    async def infer(self, spec: dict, *args, **kwargs) -> dict:
        self.inferred_specs.append(spec)
        return {"taskId": spec["taskId"], "status": "queued"}

    async def get_task_status(self, task_id: str, *args, **kwargs) -> dict:
        return {"status": "completed", "progress": 100, "artifactUri": "out.mp4"}

    async def cancel_task(self, task_id: str, *args, **kwargs) -> dict:
        return {"status": "cancelled"}

    async def download_file(self, path: str, *args, **kwargs) -> bytes:
        return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


def test_sanitize_diffusion_prompt_unwraps_agent_directives_after_scene() -> None:
    raw = (
        "[Active Agent Directives:\n"
        "- Éclairage volumétrique doux: Focale 35mm anamorphique, lumière naturelle tamisée]\n"
        "Plan large d'un phare battu par les vagues "
        "[Camera Motion: smooth dolly-in camera movement]"
    )
    cleaned = sanitize_diffusion_prompt(raw)

    assert "[Active Agent Directives" not in cleaned
    assert "Éclairage volumétrique doux:" not in cleaned
    assert "[Camera Motion" not in cleaned
    assert "\n" not in cleaned
    assert "- " not in cleaned
    assert "Plan large d'un phare battu par les vagues" in cleaned
    assert "Focale 35mm anamorphique, lumière naturelle tamisée" in cleaned
    assert "smooth dolly-in camera movement" in cleaned
    assert cleaned.index("Plan large") < cleaned.index("Focale 35mm anamorphique")


def test_sanitize_diffusion_prompt_strips_story_director_scaffolding() -> None:
    chained = build_chained_segment_prompt(
        seg_idx=2,
        total_segs=2,
        action_prompt=(
            "[Active Agent Directives:\n- Ambiance: brume bleutée] "
            "Le faisceau éclaire l'écume"
        ),
        scene_overview="Tempête nocturne sur un cap rocheux",
        char_profiles=[{"label": "Gardien", "description": "manteau jaune ciré"}],
    )
    cleaned = sanitize_diffusion_prompt(chained)

    assert "<Picture 1>" not in cleaned
    assert "[Active Agent Directives" not in cleaned
    assert "[Character Identity Continuity Anchors" not in cleaned
    assert "Scene & Setting Overview:" not in cleaned
    assert "Current shot action" not in cleaned
    assert "Audio:" not in cleaned
    assert "\n" not in cleaned
    assert "Le faisceau éclaire l'écume" in cleaned
    assert "brume bleutée" in cleaned


def test_graph_configurators_sanitize_prompts_and_protect_i2v_bridge() -> None:
    noctq_wf = _COMFYUI_DIR / "_setup/noctq/NoctQ_V4_api.json"
    wan_wf = _COMFYUI_DIR / "_setup/Wan22_I2V_LightX2V_api.json"
    minimax_wf = _COMFYUI_DIR / "_setup/MiniMax_H3_T2V_Heretic_api.json"
    if not (noctq_wf.is_file() and wan_wf.is_file() and minimax_wf.is_file()):
        noctq_graph = {
            "4": {"inputs": {"prompt": "", "negative_prompt": ""}},
            "5": {"inputs": {"width": 0, "height": 0}},
            "6": {"inputs": {"seed": 0, "steps": 0}},
            "8": {"inputs": {"filename_prefix": ""}},
        }
        wan_graph = {
            "9": {"inputs": {"text": ""}},
            "10": {"inputs": {"text": ""}},
            "11": {"inputs": {"image": ""}},
            "12": {"inputs": {"width": 0, "height": 0, "length": 0}},
            "13": {"inputs": {"noise_seed": 0}},
            "92": {"inputs": {"filename_prefix": ""}},
        }
        minimax_graph = {
            "140:131": {"inputs": {"prompt": ""}},
            "140:133": {"inputs": {"value": 0}},
            "140:129": {"inputs": {"noise_seed": 0}},
            "140:139": {"inputs": {"value": False}},
            "140:137": {"inputs": {"value": 25}},
            "140:138": {"inputs": {"value": 8}},
            "115": {"inputs": {"aspect_ratio": ""}},
            "92": {"inputs": {"filename_prefix": ""}},
        }
    else:
        noctq_graph = json.loads(noctq_wf.read_text(encoding="utf-8"))
        wan_graph = json.loads(wan_wf.read_text(encoding="utf-8"))
        minimax_graph = json.loads(minimax_wf.read_text(encoding="utf-8"))

    raw_prompt = (
        "[Active Agent Directives:\n- Direction photo: Optique 50mm f/1.4] "
        "Phare isolé dans l'océan [Camera Motion: orbital tracking shot around subject]"
    )
    configure_noctq_graph(noctq_graph, prompt=raw_prompt, for_i2v_bridge=True)
    noctq_pos = noctq_graph["4"]["inputs"]["prompt"]
    noctq_neg = noctq_graph["4"]["inputs"]["negative_prompt"].lower()
    assert "[Active Agent Directives" not in noctq_pos
    assert "Direction photo:" not in noctq_pos
    assert "Phare isolé dans l'océan" in noctq_pos
    assert "Optique 50mm f/1.4" in noctq_pos
    for token in ("text", "typography", "subtitles", "watermark"):
        assert token in ANTI_TEXT_NEGATIVE_TOKENS
        assert token in noctq_neg

    configure_wan22_graph(
        wan_graph,
        prompt=raw_prompt,
        start_image_filename="kf.png",
        seed=42,
        duration_sec=5.0,
        ratio="16:9",
        prefix="test",
    )
    wan_pos = wan_graph["9"]["inputs"]["text"]
    assert "[Active Agent Directives" not in wan_pos
    assert "Direction photo:" not in wan_pos
    assert "Phare isolé dans l'océan" in wan_pos

    configure_minimax_h3_graph(
        minimax_graph,
        prompt=raw_prompt,
        seed=42,
        duration_sec=5.0,
        ratio_str="16:9 (Widescreen)",
        prefix="test",
        effective_steps=25,
    )
    minimax_pos = minimax_graph["140:131"]["inputs"]["prompt"]
    assert "[Active Agent Directives" not in minimax_pos
    assert "Optique 50mm f/1.4" in minimax_pos


@pytest.mark.asyncio
async def test_extract_video_thumbnail_writes_jpeg_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"FAKE_VIDEO")
    thumb = tmp_path / "thumbnails" / "clip.mp4.thumb.jpg"

    class _FakeProc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return b"", b""

    async def _fake_exec(*cmd, **kwargs):
        out_arg = Path(cmd[-2])
        out_arg.write_bytes(b"\xff\xd8\xff\xe0FAKE_JPEG\xff\xd9")
        return _FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)
    ok = await extract_video_thumbnail(vid, thumb)
    assert ok is True
    assert thumb.is_file() and thumb.read_bytes().startswith(b"\xff\xd8\xff\xe0")


@pytest.mark.asyncio
async def test_orchestrator_keeps_user_prompt_clean_and_saves_video_thumbnail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir, out_dir = tmp_path / "data", tmp_path / "outputs"
    data_dir.mkdir()
    out_dir.mkdir()
    js = JSONDocumentStore(data_dir)
    ms = MediaFileStore(out_dir)
    await js.write_list("generations.json", [])
    await js.write_list(
        "agent_instructions.json",
        [
            {
                "id": "inst_1",
                "title": "Éclairage volumétrique doux",
                "description": "Focale 35mm anamorphique",
                "isActive": True,
                "order": 0,
            }
        ],
    )

    async def _fake_thumb(video_path: Path, thumb_path: Path, width: int = 640) -> bool:
        thumb_path.parent.mkdir(parents=True, exist_ok=True)
        thumb_path.write_bytes(b"\xff\xd8\xff\xe0THUMB\xff\xd9")
        return True

    monkeypatch.setattr("app.services.task_orchestrator.extract_video_thumbnail", _fake_thumb)

    worker = _DummyWorker()
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.01)
    req = GenerationCreateRequest(
        prompt="Plan large d'un phare sous l'orage",
        modelId="wan-2.2-i2v",
        type="video",
        parameters=GenerationParameters(
            agentEnabled=True,
            duration="auto",
            activeInstructionIds=["inst_1"],
        ),
    )
    gen = await orch.submit_generation(req)
    await orch.wait_task(gen.id, timeout=3.0)

    saved_list = await js.read_list("generations.json")
    saved = next(g for g in saved_list if g["id"] == gen.id)
    assert saved["status"] == TaskStatus.COMPLETED.value
    assert "[Active Agent Directives" not in saved["prompt"]
    assert "Focale 35mm anamorphique" in (saved.get("compiledPrompt") or "")
    assert saved["thumbnailPath"] and Path(saved["thumbnailPath"]).is_file()


def test_sanitize_diffusion_prompt_handles_nested_anchors_and_brand_brief() -> None:
    chained = build_chained_segment_prompt(
        seg_idx=2,
        total_segs=2,
        action_prompt=(
            "Ruelle brumeuse [Brand Identity: Neon Corp]. "
            "Style: cyberpunk rainy street. Palette: #00FFCC, #112233. "
            "Typography: Space Grotesk. Guidelines: high contrast."
        ),
        scene_overview="Ville futuriste",
        char_profiles=[
            {
                "label": "Elena",
                "description": "blouson cuir noir",
                "visualAnchors": ["cicatrice joue gauche", "yeux verts"],
            }
        ],
    )
    cleaned = sanitize_diffusion_prompt(chained)

    assert "[" not in cleaned and "]" not in cleaned
    assert "#00FFCC" not in cleaned and "#112233" not in cleaned
    assert "Palette:" not in cleaned and "Typography:" not in cleaned
    assert "Style:" not in cleaned and "Guidelines:" not in cleaned
    assert "Strictly maintain" not in cleaned
    assert "Scene Continuity:" not in cleaned
    assert "Ruelle brumeuse" in cleaned
    assert "cicatrice joue gauche" in cleaned


@pytest.mark.asyncio
async def test_extract_video_thumbnail_cleans_temp_file_on_ffmpeg_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vid = tmp_path / "broken.mp4"
    vid.write_bytes(b"CORRUPT")
    thumb_dir = tmp_path / "thumbnails"
    thumb = thumb_dir / "broken.mp4.thumb.jpg"

    class _FailProc:
        returncode = 1

        async def communicate(self) -> tuple[bytes, bytes]:
            return b"", b"Invalid data"

    async def _fake_exec(*cmd, **kwargs):
        Path(cmd[-2]).write_bytes(b"partial")
        return _FailProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)
    ok = await extract_video_thumbnail(vid, thumb)
    assert ok is False
    assert not thumb.exists()
    assert list(thumb_dir.glob("*.tmp.jpg")) == []
