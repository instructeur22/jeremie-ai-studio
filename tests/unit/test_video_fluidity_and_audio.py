"""Tests unitaires : interpolation vidéo 48 fps, concaténation FFmpeg et audio natif MiniMax H3."""

from __future__ import annotations

import asyncio
import shutil
import wave
from pathlib import Path
from typing import Any

import pytest

from app.services.audio_weaver import weave_audio_into_video_segment
from app.services.task_kind import is_video_task, model_has_native_audio, should_weave_audio
from app.services.video_postprocess import (
    concat_video_segments_ffmpeg,
    interpolate_video_fps_ffmpeg,
    parse_frame_rate,
    probe_video_info,
    resolve_target_fps,
)

FFMPEG = (
    "/home/instructeur/.local/bin/ffmpeg"
    if Path("/home/instructeur/.local/bin/ffmpeg").exists()
    else shutil.which("ffmpeg")
)


async def _make_test_clip(
    path: Path, *, seconds: float = 1.0, fps: int = 24, with_audio: bool = True
) -> None:
    cmd = [
        str(FFMPEG),
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration={seconds}:size=128x72:rate={fps}",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac"])
    cmd.append(str(path))
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    _, stderr = await proc.communicate()
    assert proc.returncode == 0, stderr.decode(errors="replace")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, 48),
        ("", 48),
        ("48fps", 48),
        ("48", 48),
        (48, 48),
        ("60fps", 60),
        ("90fps", 60),
        ("24fps", 24),
        ("Same as source", None),
        ("source", None),
        ("native", None),
        ("off", None),
        ("0", None),
        (True, 48),
        ("invalid", 48),
        (float("nan"), 48),
    ],
)
def test_parse_frame_rate_and_resolve_target_fps(raw: Any, expected: int | None) -> None:
    assert parse_frame_rate(raw) == expected
    assert resolve_target_fps({"frameRate": raw}) == expected


def test_should_weave_audio_preserves_minimax_native_audio_except_dialogue() -> None:
    assert model_has_native_audio("minimax-h3") is True
    assert model_has_native_audio("wan-2.2-i2v") is False
    assert is_video_task(None, "wan-2.2-i2v", []) is True
    assert is_video_task(None, "custom-lip", [{"id": "custom-lip", "type": "lip_sync"}]) is True
    assert is_video_task(None, "unknown-model", []) is False

    # Sans dialogue cité, MiniMax H3 conserve son audio natif (VAEDecodeAudio)
    assert (
        should_weave_audio(
            True, "out/a.mp4", {"autoVoiceOver": True}, model_id="minimax-h3"
        )
        is False
    )
    # Avec un dialogue cité, Audio Weaver peut tisser le TTS sur MiniMax H3
    assert (
        should_weave_audio(
            True,
            "out/a.mp4",
            {"autoVoiceOver": True},
            model_id="minimax-h3",
            has_spoken_dialogues=True,
        )
        is True
    )
    # Wan 2.2 n'a pas d'audio natif : Audio Weaver reste actif par défaut
    assert (
        should_weave_audio(
            True, "out/a.mp4", {"autoVoiceOver": True}, model_id="wan-2.2-i2v"
        )
        is True
    )
    assert (
        should_weave_audio(
            True,
            "out/wan.mp4",
            {"autoVoiceOver": None},
            model_id="wan-2.2-i2v",
        )
        is True
    )
    assert (
        should_weave_audio(
            True, "out/a.mp4", {"autoVoiceOver": False}, model_id="wan-2.2-i2v"
        )
        is False
    )


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg indisponible")
@pytest.mark.asyncio
async def test_ffmpeg_interpolate_concat_and_no_frame_truncation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clip1 = tmp_path / "clip1.mp4"
    clip2 = tmp_path / "clip2.mp4"
    await _make_test_clip(clip1, seconds=1.125, fps=24, with_audio=True)
    await _make_test_clip(clip2, seconds=1.0, fps=24, with_audio=True)

    # 1. Concaténation de 2 segments
    merged = tmp_path / "merged.mp4"
    assert await concat_video_segments_ffmpeg([clip1, clip2], merged) is True
    merged_info = await probe_video_info(merged)
    assert merged_info["duration"] >= 2.0

    # 2. Audio Weaver (mode mix dialogue TTS + audio natif) ne doit tronquer aucune frame vidéo
    async def _fake_tts(_line: str, _style: str, out_wav: Path) -> bool:
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            wf.writeframes(b"\x00\x00" * 11025)
        return True

    monkeypatch.setattr("app.services.audio_weaver._try_external_tts", _fake_tts)
    before_weave = await probe_video_info(clip1)
    assert before_weave["nb_frames"] >= 26
    weave_res = await weave_audio_into_video_segment(
        clip1, 'She whispers "Bonjour le monde" softly.', duration_sec=0.5
    )
    assert weave_res["muxed"] is True
    after_weave = await probe_video_info(clip1)
    assert after_weave["has_audio"] is True
    assert after_weave["nb_frames"] == before_weave["nb_frames"]

    # 3. Interpolation optique 48 fps avec conservation audio
    interp_res = await interpolate_video_fps_ffmpeg(clip1, target_fps=48)
    assert interp_res["interpolated"] is True
    after_interp = await probe_video_info(clip1)
    assert after_interp["fps"] == pytest.approx(48.0, rel=0.05)
    assert after_interp["has_audio"] is True
    assert after_interp["nb_frames"] >= 48


@pytest.mark.asyncio
async def test_interpolate_and_concat_edge_paths_timeout_and_cancellation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from app.services import video_postprocess

    dummy = tmp_path / "dummy.mp4"
    dummy.write_bytes(b"\x00" * 1024)

    disabled = await interpolate_video_fps_ffmpeg(dummy, target_fps=None)
    assert disabled == {"interpolated": False, "targetFps": None, "reason": "disabled"}

    unreadable = await interpolate_video_fps_ffmpeg(tmp_path / "missing.mp4", target_fps=48)
    assert unreadable["reason"] == "unreadable_source"

    assert await concat_video_segments_ffmpeg([], tmp_path / "empty.mp4") is False
    single_out = tmp_path / "single.mp4"
    assert await concat_video_segments_ffmpeg([dummy], single_out) is True
    assert single_out.read_bytes() == dummy.read_bytes()

    async def _fake_probe(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"fps": 16.0, "duration": 2.0, "nb_frames": 32, "has_audio": False}

    monkeypatch.setattr(video_postprocess, "probe_video_info", _fake_probe)

    async def _fake_probe_high(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"fps": 60.0, "duration": 2.0, "nb_frames": 120, "has_audio": False}

    monkeypatch.setattr(video_postprocess, "probe_video_info", _fake_probe_high)
    at_target = await interpolate_video_fps_ffmpeg(dummy, target_fps=48)
    assert at_target["reason"] == "already_at_or_above_target"

    monkeypatch.setattr(video_postprocess, "probe_video_info", _fake_probe)

    class _FakeProc:
        def __init__(self, *, hang: bool = False, rc: int = 1) -> None:
            self.returncode = rc
            self._hang = hang
            self.killed = False

        async def communicate(self) -> tuple[bytes, bytes]:
            if self._hang:
                await asyncio.sleep(5.0)
            return b"", b"simulated error"

        def kill(self) -> None:
            self.killed = True

        async def wait(self) -> int:
            return self.returncode

    spawned: list[_FakeProc] = []

    async def _fake_exec_error(*args: Any, **kwargs: Any) -> _FakeProc:
        proc = _FakeProc(hang=False, rc=1)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec_error)
    err_res = await interpolate_video_fps_ffmpeg(dummy, target_fps=48)
    assert err_res["reason"] == "ffmpeg_error"

    second = tmp_path / "second.mp4"
    second.write_bytes(b"\x00" * 1024)
    assert await concat_video_segments_ffmpeg([dummy, second], tmp_path / "fail.mp4") is False

    spawned.clear()

    async def _fake_exec_hang(*args: Any, **kwargs: Any) -> _FakeProc:
        proc = _FakeProc(hang=True, rc=-9)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec_hang)
    timeout_res = await interpolate_video_fps_ffmpeg(dummy, target_fps=48, timeout_sec=0.05)
    assert timeout_res["reason"] == "timeout"
    assert spawned and spawned[-1].killed is True

    spawned.clear()
    concat_timeout = await concat_video_segments_ffmpeg(
        [dummy, second], tmp_path / "timeout.mp4", timeout_sec=0.05
    )
    assert concat_timeout is False
    assert spawned and spawned[-1].killed is True

    spawned.clear()
    cancel_ev = asyncio.Event()

    async def _trigger_cancel() -> None:
        await asyncio.sleep(0.03)
        cancel_ev.set()

    trigger_task = asyncio.create_task(_trigger_cancel())
    with pytest.raises(asyncio.CancelledError):
        await interpolate_video_fps_ffmpeg(
            dummy, target_fps=48, timeout_sec=5.0, cancel_event=cancel_ev
        )
    await trigger_task
    assert spawned and spawned[-1].killed is True


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg indisponible")
@pytest.mark.asyncio
async def test_silent_wan_pipeline_concat_weave_audio_and_interpolate_48fps(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    s1 = tmp_path / "wan_seg1.mp4"
    s2 = tmp_path / "wan_seg2.mp4"
    await _make_test_clip(s1, seconds=1.0, fps=16, with_audio=False)
    await _make_test_clip(s2, seconds=1.0, fps=16, with_audio=False)

    merged = tmp_path / "wan_merged.mp4"
    assert await concat_video_segments_ffmpeg([s1, s2], merged) is True

    async def _no_tts(*args: Any, **kwargs: Any) -> bool:
        return False

    monkeypatch.setattr("app.services.audio_weaver._try_external_tts", _no_tts)
    weave_res = await weave_audio_into_video_segment(
        merged, "Glacier mist drifting over sea ice", duration_sec=2.0
    )
    assert weave_res["muxed"] is True

    interp_res = await interpolate_video_fps_ffmpeg(merged, target_fps=48)
    assert interp_res["interpolated"] is True
    final_info = await probe_video_info(merged)
    assert final_info["has_audio"] is True
    assert final_info["fps"] == pytest.approx(48.0, rel=0.05)
    assert final_info["nb_frames"] >= 88
    assert final_info["duration"] >= 1.85


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg indisponible")
@pytest.mark.asyncio
async def test_weave_audio_preserves_native_audio_when_tts_fails_despite_dialogue(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clip = tmp_path / "minimax_native.mp4"
    await _make_test_clip(clip, seconds=1.0, fps=24, with_audio=True)
    original_bytes = clip.read_bytes()

    async def _failing_tts(*args: Any, **kwargs: Any) -> bool:
        return False

    monkeypatch.setattr("app.services.audio_weaver._try_external_tts", _failing_tts)
    res = await weave_audio_into_video_segment(
        clip, 'The host says "Bienvenue" into the mic.', duration_sec=1.0
    )
    assert res["muxed"] is False
    assert res.get("reason") == "native_audio_preserved"
    assert clip.read_bytes() == original_bytes
