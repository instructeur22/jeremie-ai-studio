"""Tests d'intégration de l'endpoint POST /api/generate/concat."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.routes_crud import get_json_store, get_media_store
from app.config import GENERATIONS_FILE, PROJECTS_FILE
from app.main import app
from app.services.video_postprocess import resolve_ffmpeg_bin, run_subprocess_cancellable
from app.storage.json_store import JSONDocumentStore
from app.storage.media_store import MediaFileStore


def _has_ffmpeg() -> bool:
    try:
        bin_path = resolve_ffmpeg_bin()
        return bool(shutil.which(bin_path) or Path(bin_path).is_file())
    except Exception:
        return False


async def _make_dummy_mp4(dest: Path, *, with_audio: bool, color: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = resolve_ffmpeg_bin()
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=480x864:r=25:d=0.6",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.6", "-c:a", "aac"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)])
    rc, _, err, _ = await run_subprocess_cancellable(cmd, timeout_sec=30.0)
    assert rc == 0, f"ffmpeg failed: {err}"


@pytest.mark.skipif(not _has_ffmpeg(), reason="ffmpeg binary unavailable")
@pytest.mark.asyncio
async def test_concat_endpoint_merges_and_persists_generation(tmp_path: Path) -> None:
    store = JSONDocumentStore(tmp_path / "data")
    media = MediaFileStore(tmp_path / "outputs")

    clip1 = tmp_path / "outputs" / "plan1.mp4"
    clip2 = tmp_path / "outputs" / "plan2.mp4"
    clip3 = tmp_path / "outputs" / "plan3_lipsync.mp4"
    await _make_dummy_mp4(clip1, with_audio=False, color="green")
    await _make_dummy_mp4(clip2, with_audio=True, color="red")
    await _make_dummy_mp4(clip3, with_audio=True, color="blue")

    await store.write_list(
        PROJECTS_FILE.name,
        [{"id": "proj_ep1", "name": "Épisode 1", "createdAt": "2026-11-15T12:00:00Z"}],
    )
    await store.write_list(
        GENERATIONS_FILE.name,
        [
            {
                "id": "gen_plan1",
                "status": "completed",
                "mediaType": "video",
                "prompt": "Plan 1 Marcus",
                "filePath": str(clip1),
                "modelId": "wan-2.2-i2v-14b-lightx2v",
                "modelName": "Wan 2.2",
                "parameters": {"aspectRatio": "9:16", "resolution": "1080p", "duration": "1s"},
                "projectId": "proj_ep1",
            },
            {
                "id": "gen_plan2",
                "status": "completed",
                "mediaType": "video",
                "prompt": "Plan 2 Stella",
                "filePath": str(clip2),
                "modelId": "wan-2.2-i2v-14b-lightx2v",
                "modelName": "Wan 2.2",
                "parameters": {"aspectRatio": "9:16", "resolution": "1080p", "duration": "1s"},
                "projectId": "proj_ep1",
            },
            {
                "id": "gen_plan3_lipsync",
                "status": "completed",
                "mediaType": "lipsync",
                "prompt": "Plan 3 Broccoli lip sync",
                "filePath": str(clip3),
                "modelId": "latentsync",
                "modelName": "LatentSync 1.6",
                "parameters": {"aspectRatio": "9:16", "resolution": "720p", "duration": "1s"},
                "projectId": "proj_ep1",
            },
        ],
    )

    app.dependency_overrides[get_json_store] = lambda: store
    app.dependency_overrides[get_media_store] = lambda: media
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                "/api/generate/concat",
                json={
                    "generationIds": ["gen_plan1", "gen_plan2", "gen_plan3_lipsync"],
                    "aspectRatio": "9:16",
                },
            )
            assert res.status_code == 200, res.text
            body = res.json()
            assert body["generationId"].startswith("gen_")
            merged_path = Path(body["filePath"])
            assert merged_path.is_file()
            assert body["generation"]["modelId"] == "ffmpeg-concat"
            assert body["generation"]["projectId"] == "proj_ep1"
            assert body["generation"]["parameters"]["aspectRatio"] == "9:16"
            assert body["generation"]["thumbnailPath"]
            assert Path(body["generation"]["thumbnailPath"]).is_file()

            all_gens = await store.read_list(GENERATIONS_FILE.name)
            assert all_gens[0]["id"] == body["generationId"]

            missing_res = await client.post(
                "/api/generate/concat",
                json={"generationIds": ["gen_plan1", "gen_does_not_exist"]},
            )
            assert missing_res.status_code == 404
    finally:
        app.dependency_overrides.clear()
