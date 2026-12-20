"""Tests unitaires pour le calcul de frames Wan 2.2 S2V et loudnorm 2 passes dans concat."""

from __future__ import annotations

import asyncio
import math
import shutil
import struct
import wave
from pathlib import Path

import pytest

from app.services.lipsync_dubber import (
    WAN22_S2V_FPS,
    WAN22_S2V_MAX_FRAMES,
    WAN22_S2V_SAFE_VOCAL_SEC,
    compute_s2v_frame_count,
)
from app.services.video_postprocess import (
    concat_video_segments_ffmpeg,
    probe_video_info,
    resolve_ffmpeg_bin,
)

FFMPEG = resolve_ffmpeg_bin()


def _write_sine_wav(path: Path, *, sample_rate: int, amplitude: float, dur_s: float = 1.0) -> None:
    n = int(sample_rate * dur_s)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        samples = [
            int(amplitude * 32767 * math.sin(2 * math.pi * 440 * i / sample_rate))
            for i in range(n)
        ]
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))


def _segment_rms_db(wav_path: Path, start_s: float, end_s: float) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        wf.setpos(int(start_s * sr))
        raw = wf.readframes(int((end_s - start_s) * sr))
    vals = struct.unpack("<" + "h" * (len(raw) // 2), raw)
    if ch > 1:
        vals = vals[0::ch]
    if not vals:
        return -120.0
    rms = math.sqrt(sum(v * v for v in vals) / len(vals)) / 32767.0
    return 20.0 * math.log10(rms) if rms > 1e-9 else -120.0


async def _make_clip(
    path: Path,
    *,
    color: str,
    size: str,
    fps: int,
    wav_path: Path | None = None,
    stereo: bool = True,
    dur_s: float = 1.0,
) -> None:
    cmd = [
        FFMPEG,
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={size}:r={fps}:d={dur_s}",
    ]
    if wav_path is not None:
        cmd.extend(["-i", str(wav_path), "-c:a", "aac", "-shortest"])
        if stereo:
            cmd.extend(["-ac", "2"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)])
    proc = await asyncio.create_subprocess_exec(*cmd, stderr=asyncio.subprocess.PIPE)
    _, stderr = await proc.communicate()
    assert proc.returncode == 0, stderr.decode(errors="replace")


def test_compute_s2v_frame_count_tracks_vocal_duration_and_edges() -> None:
    """Wan 2.2 S2V couvre exactement la piste vocale + marge, sur la grille 4k + 1."""
    assert compute_s2v_frame_count(5.0, 7.25) == 121
    assert compute_s2v_frame_count(5.0, 7.42) == 125
    assert compute_s2v_frame_count(5.0, 8.69) == 145
    assert compute_s2v_frame_count(9.0, 2.0) == 145
    assert compute_s2v_frame_count(5.0, 9.75) == 161
    assert compute_s2v_frame_count(5.0, WAN22_S2V_SAFE_VOCAL_SEC) == WAN22_S2V_MAX_FRAMES
    assert compute_s2v_frame_count(5.0, 9.82) == WAN22_S2V_MAX_FRAMES
    assert compute_s2v_frame_count(5.0, 30.0) == WAN22_S2V_MAX_FRAMES
    assert compute_s2v_frame_count(1.0, 0.0) == 41
    assert compute_s2v_frame_count(float("nan"), float("inf")) == 81
    assert compute_s2v_frame_count(-3.0, -1.0) == 81
    assert compute_s2v_frame_count(1e308, 1e308) == WAN22_S2V_MAX_FRAMES
    # Non-4k+1 and <41 max_frames and invalid fps guards
    assert compute_s2v_frame_count(5.0, 10.0, max_frames=100) == 97
    assert compute_s2v_frame_count(5.0, 10.0, max_frames=25) == 25
    assert compute_s2v_frame_count(5.0, 7.25, fps=0.0) == 121
    assert (WAN22_S2V_MAX_FRAMES - 1) % 4 == 0
    assert WAN22_S2V_SAFE_VOCAL_SEC < WAN22_S2V_MAX_FRAMES / WAN22_S2V_FPS


@pytest.mark.skipif(
    shutil.which(FFMPEG) is None and not Path(FFMPEG).is_file(), reason="ffmpeg absent"
)
@pytest.mark.asyncio
async def test_concat_loudnorm_converges_volumes_and_preserves_silence(tmp_path: Path) -> None:
    """loudnorm 2 passes rapproche les niveaux parlés et préserve le quasi-silence."""
    quiet_wav = tmp_path / "quiet.wav"
    loud_wav = tmp_path / "loud.wav"
    silent_wav = tmp_path / "silent.wav"
    await asyncio.to_thread(_write_sine_wav, quiet_wav, sample_rate=48000, amplitude=0.03)
    await asyncio.to_thread(_write_sine_wav, loud_wav, sample_rate=16000, amplitude=0.5)
    await asyncio.to_thread(_write_sine_wav, silent_wav, sample_rate=48000, amplitude=0.0)

    c1 = tmp_path / "c1.mp4"
    c2 = tmp_path / "c2.mp4"
    c3 = tmp_path / "c3.mp4"
    await _make_clip(c1, color="blue", size="320x180", fps=24, wav_path=quiet_wav, stereo=True)
    await _make_clip(c2, color="red", size="240x136", fps=16, wav_path=loud_wav, stereo=False)
    await _make_clip(c3, color="black", size="320x180", fps=24, wav_path=silent_wav, stereo=True)

    out = tmp_path / "merged.mp4"
    assert await concat_video_segments_ffmpeg([c1, c2, c3], out, normalize_audio=True) is True
    info = await probe_video_info(out)
    assert info["has_audio"] is True
    assert info["sample_rate"] == 48000
    assert info["channels"] == 2
    assert 2.8 <= info["duration"] <= 3.3

    merged_wav = tmp_path / "merged.wav"
    proc = await asyncio.create_subprocess_exec(
        FFMPEG,
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-i",
        str(out),
        "-ac",
        "1",
        "-ar",
        "48000",
        str(merged_wav),
    )
    assert await proc.wait() == 0
    db1 = await asyncio.to_thread(_segment_rms_db, merged_wav, 0.2, 0.8)
    db2 = await asyncio.to_thread(_segment_rms_db, merged_wav, 1.2, 1.8)
    db3 = await asyncio.to_thread(_segment_rms_db, merged_wav, 2.2, 2.8)
    assert abs(db1 - db2) < 3.0, f"Loudnorm gap too large: {db1:.1f} vs {db2:.1f}"
    assert db3 < -60.0, f"Pure silence should not be boosted: {db3:.1f} dB"


@pytest.mark.skipif(
    shutil.which(FFMPEG) is None and not Path(FFMPEG).is_file(), reason="ffmpeg absent"
)
@pytest.mark.asyncio
async def test_concat_homogeneous_mismatched_loudness_honors_normalize_audio(
    tmp_path: Path,
) -> None:
    """Même avec des flux homogènes, normalize_audio=True doit exécuter loudnorm."""
    w1 = tmp_path / "h1.wav"
    w2 = tmp_path / "h2.wav"
    await asyncio.to_thread(_write_sine_wav, w1, sample_rate=48000, amplitude=0.03)
    await asyncio.to_thread(_write_sine_wav, w2, sample_rate=48000, amplitude=0.5)
    c1 = tmp_path / "h1.mp4"
    c2 = tmp_path / "h2.mp4"
    await _make_clip(c1, color="blue", size="320x180", fps=24, wav_path=w1, stereo=True)
    await _make_clip(c2, color="green", size="320x180", fps=24, wav_path=w2, stereo=True)

    out_norm = tmp_path / "norm.mp4"
    out_raw = tmp_path / "raw.mp4"
    assert await concat_video_segments_ffmpeg([c1, c2], out_norm, normalize_audio=True) is True
    assert await concat_video_segments_ffmpeg([c1, c2], out_raw, normalize_audio=False) is True

    wav_norm = tmp_path / "norm.wav"
    wav_raw = tmp_path / "raw.wav"
    for src, dst in ((out_norm, wav_norm), (out_raw, wav_raw)):
        p = await asyncio.create_subprocess_exec(
            FFMPEG,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-ac",
            "1",
            "-ar",
            "48000",
            str(dst),
        )
        assert await p.wait() == 0

    n1 = await asyncio.to_thread(_segment_rms_db, wav_norm, 0.2, 0.8)
    n2 = await asyncio.to_thread(_segment_rms_db, wav_norm, 1.2, 1.8)
    r1 = await asyncio.to_thread(_segment_rms_db, wav_raw, 0.2, 0.8)
    r2 = await asyncio.to_thread(_segment_rms_db, wav_raw, 1.2, 1.8)
    assert abs(n1 - n2) < 3.0, f"Homogeneous loudnorm failed: {n1:.1f} vs {n2:.1f}"
    assert abs(r1 - r2) > 15.0, f"Expected raw copy gap to remain: {r1:.1f} vs {r2:.1f}"
