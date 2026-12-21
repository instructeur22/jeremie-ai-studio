"""Tests unitaires des correctifs du pipeline de production TikTok / LipSync / SeedVR2 / NoctQ."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from app.local_worker.graphs import (
    SILENT_LIPS_AUDIO_LINE,
    SILENT_LIPS_NEGATIVE_TOKENS,
    SILENT_LIPS_POSITIVE_TOKENS,
    compute_upscale_dimensions,
    configure_minimax_h3_graph,
    configure_noctq_multiref_edit_graph,
    configure_wan22_graph,
    should_use_silent_lips,
)
from app.services import lipsync_dubber
from app.services.story_director import build_chained_segment_prompt
from app.services.video_postprocess import (
    concat_video_segments_ffmpeg,
    probe_video_info,
    resolve_ffmpeg_bin,
    run_subprocess_cancellable,
)


def test_should_use_silent_lips_triggers_for_dialogue_and_lipsync() -> None:
    assert should_use_silent_lips("latentsync-1.6", "Bonjour", {}, "lip_sync") is True
    assert (
        should_use_silent_lips(
            "wan-2.2-i2v",
            '@Marcus dit : "Je ne suis pas tombé du camion !"',
            {},
            "video",
        )
        is True
    )
    assert (
        should_use_silent_lips("minimax-h3", "Un coucher de soleil silencieux.", {}, "video")
        is False
    )
    assert (
        should_use_silent_lips(
            "noctq-v4",
            '@Marcus dit : "Salut"',
            {},
            "image",
        )
        is False
    )


def test_compute_upscale_dimensions_preserves_portrait_source() -> None:
    # Même si UI envoie 16:9 par défaut, une source 9:16 (480x832) reste portrait en multiples de 8
    w_svr, h_svr = compute_upscale_dimensions(
        "4K", "16:9", src_width=480, src_height=832, seedvr2=True
    )
    assert h_svr == 1920
    assert w_svr < h_svr
    assert w_svr % 8 == 0 and h_svr % 8 == 0
    assert 1072 <= w_svr <= 1112

    w_4k, h_4k = compute_upscale_dimensions(
        "4K", "16:9", src_width=480, src_height=832, seedvr2=False
    )
    assert h_4k == 3840
    assert w_4k < h_4k
    assert w_4k % 8 == 0 and h_4k % 8 == 0

    w_land, h_land = compute_upscale_dimensions(
        "1080P", "9:16", src_width=832, src_height=480, seedvr2=True
    )
    assert w_land == 1920
    assert h_land < w_land


def _has_ffmpeg() -> bool:
    try:
        bin_path = resolve_ffmpeg_bin()
        return bool(shutil.which(bin_path) or Path(bin_path).is_file())
    except Exception:
        return False


def _load_or_synthetic_wf(path_str: str, fallback: dict) -> dict:
    p = Path(path_str)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(json.dumps(fallback))


def test_configure_noctq_multiref_edit_graph_wires_up_to_4_refs() -> None:
    graph = _load_or_synthetic_wf(
        "/home/instructeur/ComfyUI/_setup/noctq/NoctQ_V4_Edit_Direct_api.json",
        {
            "3": {"inputs": {}},
            "4": {"inputs": {"image": ""}},
            "5": {"inputs": {"prompt": "", "negative_prompt": ""}},
            "6": {"inputs": {"latent_image": ["5", 2], "seed": 1, "steps": 25}},
            "8": {"inputs": {"filename_prefix": ""}},
        },
    )
    configure_noctq_multiref_edit_graph(
        graph,
        prompt="@Marcus et @Stella dans un salon rose",
        image_filenames=["marcus.png", "stella.png", "extra.png"],
        seed=42,
        steps=20,
        prefix="test_multiref",
    )
    assert graph["4"]["inputs"]["image"] == "marcus.png"
    assert graph["4_2"]["inputs"]["image"] == "stella.png"
    assert graph["4_3"]["inputs"]["image"] == "extra.png"
    assert graph["5"]["inputs"]["images.image_2"] == ["4_2", 0]
    assert graph["5"]["inputs"]["images.image_3"] == ["4_3", 0]
    assert graph["6"]["inputs"]["seed"] == 42


def test_silent_lips_guards_injected_only_when_requested() -> None:
    g_silent = _load_or_synthetic_wf(
        "/home/instructeur/ComfyUI/_setup/Wan22_I2V_LightX2V_api.json",
        {
            "9": {"inputs": {"text": ""}},
            "10": {"inputs": {"text": "blurry"}},
            "11": {"inputs": {"image": ""}},
            "12": {"inputs": {"width": 832, "height": 480, "length": 81}},
            "13": {"inputs": {"noise_seed": 1}},
            "92": {"inputs": {"filename_prefix": "w"}},
        },
    )
    configure_wan22_graph(
        g_silent,
        prompt="Marcus regarde une enveloppe",
        start_image_filename="marcus.png",
        seed=7,
        duration_sec=5.0,
        ratio="9:16",
        prefix="test_w",
        silent_lips=True,
    )
    pos_text = g_silent["9"]["inputs"]["text"]
    neg_text = g_silent["10"]["inputs"]["text"]
    assert SILENT_LIPS_POSITIVE_TOKENS in pos_text
    assert SILENT_LIPS_NEGATIVE_TOKENS in neg_text
    forbidden_re = re.compile(r"\b(?:talking|speaking|singing|speech|voice|zero|no|non)\b", re.I)
    assert not forbidden_re.search(SILENT_LIPS_POSITIVE_TOKENS)
    assert not forbidden_re.search(SILENT_LIPS_AUDIO_LINE)

    g_mm = _load_or_synthetic_wf(
        "/home/instructeur/ComfyUI/_setup/MiniMax_H3_I2V_Heretic_api.json",
        {
            "105:104": {"inputs": {"prompt": ""}},
            "105:109": {"inputs": {"value": 5}},
            "105:111": {"inputs": {"noise_seed": 1}},
            "105:112": {"inputs": {"value": False}},
            "105:113": {"inputs": {"value": 8}},
            "105:110": {"inputs": {"value": 25}},
            "114": {"inputs": {"image": ""}},
            "115": {"inputs": {"aspect_ratio": "16:9 (Widescreen)"}},
            "92": {"inputs": {"filename_prefix": "mm"}},
        },
    )
    configure_minimax_h3_graph(
        g_mm,
        prompt="Marcus tient un verre",
        seed=9,
        duration_sec=5.0,
        ratio_str="9:16 (Portrait / Mobile)",
        prefix="test_m",
        image_filename="marcus.png",
        silent_lips=True,
    )
    assert SILENT_LIPS_AUDIO_LINE in g_mm["105:104"]["inputs"]["prompt"]


def test_story_director_anti_singing_guard() -> None:
    prompt = build_chained_segment_prompt(
        seg_idx=1,
        total_segs=2,
        action_prompt="Plan d'ouverture calme",
    )
    assert "zero singing" in prompt
    assert "no singing" not in prompt


@pytest.mark.asyncio
async def test_latentsync_require_neural_raises_when_assets_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_root = tmp_path / "missing_ls"
    fake_root.mkdir()
    monkeypatch.setenv("LATENTSYNC_ROOT", str(fake_root))
    with pytest.raises(RuntimeError, match="LatentSync 1.6 incomplet"):
        await lipsync_dubber._try_latentsync_video(
            tmp_path / "in.mp4",
            tmp_path / "in.wav",
            tmp_path / "out.mp4",
            require_neural=True,
        )


@pytest.mark.skipif(not _has_ffmpeg(), reason="ffmpeg binary unavailable")
@pytest.mark.asyncio
async def test_concat_video_segments_mixed_audio_streams(tmp_path: Path) -> None:
    ffmpeg_bin = resolve_ffmpeg_bin()
    clip1 = tmp_path / "clip_silent.mp4"
    clip2 = tmp_path / "clip_audio.mp4"
    out_mp4 = tmp_path / "merged.mp4"

    rc1, *_ = await run_subprocess_cancellable(
        [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=480x864:r=25:d=0.6",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(clip1),
        ],
        timeout_sec=30.0,
    )
    assert rc1 == 0
    rc2, *_ = await run_subprocess_cancellable(
        [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=480x864:r=25:d=0.6",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            "0.6",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(clip2),
        ],
        timeout_sec=30.0,
    )
    assert rc2 == 0

    ok = await concat_video_segments_ffmpeg([clip1, clip2], out_mp4)
    assert ok is True
    assert out_mp4.is_file() and out_mp4.stat().st_size > 1000
    info = await probe_video_info(out_mp4)
    assert info["width"] == 480
    assert info["height"] == 864
    assert info["duration"] >= 0.9


@pytest.mark.skipif(not _has_ffmpeg(), reason="ffmpeg binary unavailable")
@pytest.mark.asyncio
async def test_concat_video_segments_heterogeneous_fps_and_sample_rate(tmp_path: Path) -> None:
    """Empêche la désynchronisation lors du montage de plans à FPS/sample_rate différents."""
    ffmpeg_bin = resolve_ffmpeg_bin()
    clip_25fps = tmp_path / "lipsync_25fps_16k.mp4"
    clip_16fps = tmp_path / "wan22_16fps_24k.mp4"
    out_mp4 = tmp_path / "episode_synced.mp4"

    rc1, *_ = await run_subprocess_cancellable(
        [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=480x832:r=25:d=0.8",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-t",
            "0.8",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(clip_25fps),
        ],
        timeout_sec=30.0,
    )
    assert rc1 == 0
    rc2, *_ = await run_subprocess_cancellable(
        [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=480x832:r=16:d=0.8",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=stereo",
            "-t",
            "0.8",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(clip_16fps),
        ],
        timeout_sec=30.0,
    )
    assert rc2 == 0

    ok = await concat_video_segments_ffmpeg([clip_25fps, clip_16fps], out_mp4)
    assert ok is True
    info = await probe_video_info(out_mp4)
    assert info["width"] == 480
    assert info["height"] == 832
    assert 1.4 <= info["duration"] <= 1.85
    assert info["fps"] == pytest.approx(25.0, abs=0.5)
