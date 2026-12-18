"""Tests unitaires ciblés pour le point d'entrée app/local_worker/server.py."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.colab_worker import server as compat_server
from app.local_worker import server as local_server


def test_local_env_secret_and_header_auth(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Valide LOCAL_STUDIO_SECRET, x-worker-secret et LOCAL_STUDIO_SIMULATION."""
    monkeypatch.setenv("LOCAL_STUDIO_SECRET", "s3cr3t-local")
    monkeypatch.delenv("COLAB_STUDIO_SECRET", raising=False)
    monkeypatch.setenv("LOCAL_STUDIO_SIMULATION", "1")
    monkeypatch.delenv("COLAB_STUDIO_SIMULATION", raising=False)

    assert compat_server.create_worker_app is local_server.create_worker_app
    app = local_server.create_worker_app(storage_dir=tmp_path)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 401
        ok = client.get("/health", headers={"x-worker-secret": "s3cr3t-local"})
        assert ok.status_code == 200 and ok.json()["status"] == "ok"
        models = client.get("/models", headers={"x-worker-secret": "s3cr3t-local"})
        assert models.status_code == 200 and len(models.json()) > 0
