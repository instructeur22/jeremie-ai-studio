"""Tests unitaires pour media_io, schemas et lipsync_runner dans app.local_worker."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.colab_worker import server as compat_server
from app.local_worker import lipsync_runner, media_io, schemas
from app.local_worker.model_swapper import ModelSwapper
from app.services import lipsync_dubber


def test_compat_media_and_schema_reexports() -> None:
    for name in (
        "_SAFE_MEDIA_SUFFIXES", "_STUDIO_ASSETS_DIR", "_STUDIO_OUTPUTS_DIR", "_STUDIO_UPLOADS_DIR",
        "_extract_media_candidates", "_is_path_within_roots", "_resolve_allowed_media_path",
        "_resolve_existing_output_file", "_resolve_safe_output_path", "_split_upscale_chunks",
        "_write_output_bytes", "make_valid_mp3", "make_valid_mp4", "make_valid_png",
    ):
        assert getattr(compat_server, name) == getattr(media_io, name)
    for name in (
        "SwitchModelRequest", "InferRequest", "ChatMessage",
        "ChatCompletionRequest", "ChatCancelRequest",
    ):
        assert getattr(compat_server, name) == getattr(schemas, name)


def test_media_io_candidates_security_and_builders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert media_io._extract_media_candidates(None) == []
    assert media_io._extract_media_candidates("https://example.com/a.png") == []
    assert media_io._extract_media_candidates("blob:http://localhost/123") == []
    assert media_io._extract_media_candidates("data:image/png;base64,AAA") == []
    assert media_io._extract_media_candidates("/api/uploads/hero.png?v=1") == [
        "/api/uploads/hero.png?v=1", "hero.png"
    ]
    gen_url = "http://localhost:8000/api/generations/g_1/clip.mp4"
    assert media_io._extract_media_candidates(gen_url) == ["g_1", "clip.mp4"]

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    direct_img = out_dir / "shot.png"
    direct_img.write_bytes(media_io.make_valid_png(4, 4))
    assert direct_img.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert len(media_io.make_valid_mp3()) > 100

    # Test both synthetic MP4 fallback and on-disk sample_video.mp4 deterministically on CI
    monkeypatch.chdir(tmp_path)
    assert media_io.make_valid_mp4().startswith(b"\x00\x00\x00\x1cftyp")
    sample_mp4 = tmp_path / "data" / "assets" / "sample_video.mp4"
    sample_mp4.parent.mkdir(parents=True)
    sample_mp4.write_bytes(b"realmp4bytes")
    assert media_io.make_valid_mp4() == b"realmp4bytes"

    # Security: external file, forbidden suffix, symlink escape, .. traversal, null byte
    outside_png = tmp_path / "outside.png"
    outside_png.write_bytes(b"x")
    bad_ext = out_dir / "notes.txt"
    bad_ext.write_text("txt")
    esc_link = out_dir / "escape.png"
    esc_link.symlink_to(outside_png)
    assert media_io._resolve_allowed_media_path(str(outside_png), out_dir) is None
    assert media_io._resolve_allowed_media_path(str(bad_ext), out_dir) is None
    assert media_io._resolve_allowed_media_path(str(esc_link), out_dir) is None
    assert media_io._resolve_allowed_media_path("../shot.png", out_dir) is None
    assert media_io._resolve_allowed_media_path("a\x00b.png", out_dir) is None
    assert media_io._resolve_allowed_media_path("*.png", out_dir) is None
    assert not media_io._is_path_within_roots(out_dir / ".." / "outside.png", [out_dir])

    # Walk outputs dir with non-match, thumbnail skip, prefix boundary, & compat server override
    studio_out = tmp_path / "studio_outputs"
    sub = studio_out / "2026-12-18"
    thumbs = sub / "thumbnails"
    sub.mkdir(parents=True)
    thumbs.mkdir()
    (thumbs / "gen_42.mp4.thumb.jpg").write_bytes(b"thumb")
    (sub / "gen_42.mp4.thumb.jpg").write_bytes(b"stray_thumb")
    (sub / "gen_420_other.png").write_bytes(b"wrong")
    (sub / "other.png").write_bytes(b"other")
    gen_file = sub / "gen_42_final.png"
    gen_file.write_bytes(b"png")

    monkeypatch.setattr(compat_server, "_STUDIO_OUTPUTS_DIR", studio_out)
    monkeypatch.setattr(media_io, "_STUDIO_UPLOADS_DIR", tmp_path / "up")
    monkeypatch.setattr(media_io, "_STUDIO_ASSETS_DIR", tmp_path / "as")
    found_gen = media_io._resolve_allowed_media_path(
        "/api/generations/gen_42", out_dir, prefix_match=True
    )
    assert found_gen == gen_file.resolve()
    assert media_io._resolve_allowed_media_path("/api/uploads/absent.png", out_dir) is None
    assert media_io._resolve_allowed_media_path("/api/uploads/shot.png", out_dir) == (
        direct_img.resolve()
    )

    target = media_io._resolve_safe_output_path(out_dir, "nested/test.bin")
    media_io._write_output_bytes(target, b"ok")
    assert media_io._resolve_existing_output_file(out_dir, "nested/test.bin") == target.resolve()
    assert media_io._resolve_existing_output_file(out_dir, "missing.bin") is None
    with pytest.raises(ValueError):
        media_io._resolve_safe_output_path(out_dir, "../escape.bin")
    for bad_name in ("../escape.bin", "bad\x00.png"):
        with pytest.raises(HTTPException) as exc:
            media_io._resolve_existing_output_file(out_dir, bad_name)
        assert exc.value.status_code == 400
    assert media_io._split_upscale_chunks(0.0, chunk_sec=4.0, src_fps=24.0) == []
    assert media_io._split_upscale_chunks(float("nan"), chunk_sec=4.0, src_fps=24.0) == []
    assert len(media_io._split_upscale_chunks(3.1, chunk_sec=2.0, src_fps=24.0, min_frames=40)) == 1


def test_schemas_task_id_validation() -> None:
    assert schemas.InferRequest(modelId="flux-2-klein-9b").taskId is None
    assert schemas.InferRequest(taskId="task_1-A", modelId="flux-2-klein-9b").taskId == "task_1-A"
    for bad_id in ("../bad", "task_1\n"):
        with pytest.raises(ValidationError):
            schemas.InferRequest(taskId=bad_id, modelId="flux-2-klein-9b")


@pytest.mark.asyncio
async def test_lipsync_runner_all_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    vid, img, voice = out_dir / "clip.mp4", out_dir / "face.png", out_dir / "ref.wav"
    for p in (vid, img, voice):
        p.write_bytes(b"data")

    dub_calls: list[dict[str, Any]] = []
    portrait_calls: list[dict[str, Any]] = []
    i2v_calls: list[str] = []

    async def _fake_dub(**kw: Any) -> dict[str, Any]:
        dub_calls.append(kw)
        return {"ok": True}

    async def _fake_portrait(**kw: Any) -> dict[str, Any]:
        portrait_calls.append(kw)
        return {"ok": True}

    async def _fake_i2v(tid: str, _p: Any, _fp: Path, _ce: asyncio.Event, **_kw: Any) -> None:
        i2v_calls.append(tid)

    monkeypatch.setattr(lipsync_dubber, "dub_video_with_audio_or_speech", _fake_dub)
    monkeypatch.setattr(lipsync_dubber, "render_portrait_lipsync_video", _fake_portrait)
    monkeypatch.setattr(media_io, "_STUDIO_OUTPUTS_DIR", tmp_path / "empty_out")

    async def _run(
        task_id: str, payload: schemas.InferRequest, *, comfy_ok: bool, cancel: bool = False
    ) -> dict[str, Any]:
        tasks: dict[str, dict[str, Any]] = {
            task_id: {"status": "queued", "progress": 0, "step": ""}
        }
        ce = asyncio.Event()
        if cancel:
            ce.set()
        await lipsync_runner.execute_lipsync_infer(
            task_id=task_id, payload=payload, file_path=out_dir / f"{task_id}.mp4",
            cancel_event=ce, output_dir=out_dir, tasks=tasks, sim_mode=True,
            is_comfyui_available=lambda: asyncio.sleep(0, result=comfy_ok),
            execute_comfyui_infer=_fake_i2v,
        )
        return tasks[task_id]

    for bad_dur in ("bad", "nan", "-2s"):
        st1 = await _run(
            f"t_{bad_dur}",
            schemas.InferRequest(
                modelId="latentsync", prompt="Bonjour",
                references={"videoRefs": [str(vid)]},
                parameters={
                    "characterVoiceStyle": "warm",
                    "characterVoiceSamplePath": str(voice),
                    "duration": bad_dur,
                },
            ),
            comfy_ok=True,
        )
        assert st1["progress"] == 100
    assert dub_calls[0]["voice_sample_path"] == voice.resolve()

    st2 = await _run(
        "t_s2v",
        schemas.InferRequest(
            modelId="wan2.2-s2v", prompt="Salut", references={"imageRefs": [str(img)]},
        ),
        comfy_ok=True,
    )
    assert st2["progress"] == 100 and portrait_calls[-1]["prefer_wan_s2v"] is True

    txt_req = schemas.InferRequest(
        modelId="latentsync", prompt="Test", references={"videoRefs": "not-a-list"}
    )
    await _run("t_txt_cancel", txt_req, comfy_ok=True, cancel=True)
    await _run("t_txt_ok", txt_req, comfy_ok=True, cancel=False)
    assert i2v_calls == ["t_txt_cancel", "t_txt_ok"]

    st4 = await _run(
        "t_nocf",
        schemas.InferRequest(
            modelId="wan2.2-s2v", prompt="Salut", references={"imageRefs": [str(img)]},
        ),
        comfy_ok=False,
    )
    assert st4["progress"] == 100 and portrait_calls[-1]["prefer_wan_s2v"] is False

    with pytest.raises(FileNotFoundError):
        await _run(
            "t_missing", schemas.InferRequest(modelId="latentsync", prompt="x"), comfy_ok=False,
        )


def test_worker_app_delegates_lipsync_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "worker_out"
    out_dir.mkdir()
    vid = out_dir / "src.mp4"
    vid.write_bytes(b"mp4")

    async def _fake_dub(**kw: Any) -> dict[str, Any]:
        kw["output_video"].write_bytes(b"dubbed")
        return {"ok": True}

    monkeypatch.setattr(lipsync_dubber, "dub_video_with_audio_or_speech", _fake_dub)
    app = compat_server.create_worker_app(
        model_swapper=ModelSwapper(), storage_dir=out_dir, simulation_mode=False
    )
    with TestClient(app) as client:
        res = client.post(
            "/infer",
            json={
                "taskId": "ls_route_1",
                "modelId": "latentsync",
                "type": "lip_sync",
                "prompt": "Bonjour",
                "references": {"videoRefs": [str(vid)]},
            },
        )
        assert res.status_code == 200
        st: dict[str, Any] = {}
        for _ in range(50):
            st = client.get("/tasks/ls_route_1/status").json()
            if st["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)
        assert st.get("status") == "completed"
