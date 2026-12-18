"""Tests de sécurité et de durcissement pour la PR 1 (API CRUD, Worker, MCP, Audio)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport

from app.api import routes_crud
from app.local_worker.media_io import _resolve_allowed_media_path
from app.local_worker.model_swapper import ModelSwapper
from app.local_worker.server import create_worker_app
from app.main import app


@pytest.mark.anyio
async def test_crud_upload_requires_trusted_origin_and_hardens_uploads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(routes_crud, "UPLOADS_DIR", uploads_dir)

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Blocage CSRF sur /api/upload
        res_csrf = await client.post(
            "/api/upload",
            headers={"Origin": "https://evil.example.com"},
            files={"file": ("evil.png", b"PNG", "image/png")},
        )
        assert res_csrf.status_code == 403

        # 2. Upload autorisé d'un SVG puis téléchargement forcé en pièce jointe (anti-XSS)
        res_ok = await client.post(
            "/api/upload",
            headers={"Origin": "http://localhost:5173"},
            files={"file": ("../../vector.svg", b"<svg></svg>", "image/svg+xml")},
        )
        assert res_ok.status_code == 200
        payload = res_ok.json()
        assert "/" not in payload["filename"] and ".." not in payload["filename"]

        res_get = await client.get(f"/api/uploads/{payload['filename']}")
        assert res_get.status_code == 200
        assert res_get.headers.get("x-content-type-options") == "nosniff"
        assert "attachment" in res_get.headers.get("content-disposition", "")

        # 3. Rejet traversée de chemin sur /api/uploads
        res_trav = await client.get("/api/uploads/..")
        assert res_trav.status_code in {400, 404}


def test_resolve_existing_file_confinement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    allowed_file = outputs_dir / "render.mp4"
    allowed_file.write_bytes(b"MP4")

    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("secret", encoding="utf-8")

    monkeypatch.setattr(routes_crud, "OUTPUTS_DIR", outputs_dir)
    monkeypatch.setattr(routes_crud._media_store, "outputs_dir", outputs_dir)
    monkeypatch.setattr(routes_crud, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(routes_crud, "UPLOADS_DIR", tmp_path / "uploads")

    assert routes_crud._resolve_existing_file(str(allowed_file)) == allowed_file.resolve()
    assert routes_crud._resolve_existing_file(str(outside_file)) is None


@pytest.mark.anyio
async def test_worker_auth_rejects_query_secret_and_filters_pipeline_kwargs(
    tmp_path: Path,
) -> None:
    import threading

    received: dict[str, object] = {}
    release_pipe = threading.Event()

    def mock_pipe(**kw: object) -> bytes:
        received.clear()
        received.update(kw)
        release_pipe.wait(timeout=1.0)
        return b"OK_PNG"

    sw = ModelSwapper()
    worker_app = create_worker_app(
        model_swapper=sw,
        storage_dir=tmp_path,
        worker_secret="top-secret",
        model_loaders={"flux-schnell": lambda _: mock_pipe},
        simulation_mode=False,
    )
    async with httpx.AsyncClient(
        transport=ASGITransport(app=worker_app), base_url="http://worker"
    ) as client:
        # Query ?secret= ne doit plus authentifier
        r_query = await client.get("/models?secret=top-secret")
        assert r_query.status_code == 401

        r_hdr = await client.get("/models", headers={"X-Worker-Secret": "top-secret"})
        assert r_hdr.status_code == 200

        r_infer = await client.post(
            "/infer",
            headers={"X-Worker-Secret": "top-secret"},
            json={
                "taskId": "kw_test",
                "modelId": "flux-schnell",
                "prompt": "a clean studio portrait",
                "parameters": {
                    "aspectRatio": "16:9",
                    "resolution": "1024x1024",
                    "cameraMotion": "orbit",
                    "agentEnabled": True,
                    "num_inference_steps": 4,
                },
            },
        )
        assert r_infer.status_code == 200

        # Duplicate taskId pendant exécution -> 409 strict
        r_dup = await client.post(
            "/infer",
            headers={"X-Worker-Secret": "top-secret"},
            json={"taskId": "kw_test", "modelId": "flux-schnell"},
        )
        release_pipe.set()
        assert r_dup.status_code == 409

        import asyncio

        for _ in range(30):
            st = (
                await client.get(
                    "/tasks/kw_test/status", headers={"X-Worker-Secret": "top-secret"}
                )
            ).json()
            if st["status"] == "completed":
                assert "cameraMotion" not in received
                assert "agentEnabled" not in received
                assert received.get("num_inference_steps") == 4
                break
            await asyncio.sleep(0.03)
        else:
            pytest.fail("Tâche worker non complétée")


def test_worker_media_path_confinement_blocks_traversal_and_wildcards(tmp_path: Path) -> None:
    out_dir = tmp_path / "worker_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    valid = out_dir / "shot.png"
    valid.write_bytes(b"PNG")
    outside = tmp_path / "etc_passwd"
    outside.write_text("root:x:0:0", encoding="utf-8")

    assert _resolve_allowed_media_path(str(valid), out_dir) == valid.resolve()
    assert _resolve_allowed_media_path(str(outside), out_dir) is None
    assert _resolve_allowed_media_path("*.png", out_dir) is None
    assert _resolve_allowed_media_path("../etc_passwd", out_dir) is None
