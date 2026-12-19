from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from app.services.audio_weaver import synthesize_ambient_and_voice_wav
from app.services.lipsync_dubber import (
    dub_video_with_audio_or_speech,
    extract_lipsync_dialogues,
    render_portrait_lipsync_video,
)

FFMPEG = (
    "/home/instructeur/.local/bin/ffmpeg"
    if Path("/home/instructeur/.local/bin/ffmpeg").exists()
    else shutil.which("ffmpeg")
)

pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg indisponible")


async def _make_silent_video(path: Path, seconds: float = 2.0) -> None:
    proc = await asyncio.create_subprocess_exec(
        str(FFMPEG), "-v", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=160x90:rate=24",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    assert proc.returncode == 0, stderr.decode(errors="replace")


async def _make_portrait_png(path: Path) -> None:
    proc = await asyncio.create_subprocess_exec(
        str(FFMPEG), "-v", "error", "-y",
        "-f", "lavfi", "-i", "color=c=navy:s=160x90:d=0.1",
        "-frames:v", "1", str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    assert proc.returncode == 0, stderr.decode(errors="replace")


def test_extract_lipsync_dialogues_falls_back_to_plain_prompt() -> None:
    res = extract_lipsync_dialogues(
        "@Voice(whisper_intimate) Nous devons sceller le portail avant la tempête.",
        talking_style="Stable",
    )
    assert len(res) == 1
    assert "Nous devons sceller le portail" in res[0]["text"]
    assert res[0]["voiceStyle"] == "whisper_intimate"


async def test_dub_video_with_uploaded_audio(tmp_path: Path) -> None:
    src_vid = tmp_path / "input.mp4"
    src_wav = tmp_path / "voice.wav"
    out_vid = tmp_path / "dubbed.mp4"

    await _make_silent_video(src_vid, 2.0)
    synthesize_ambient_and_voice_wav(
        src_wav,
        duration_sec=2.0,
        dialogues=[{"text": "Bonjour Astrid", "voiceStyle": "feminine_soft"}],
    )

    meta = await dub_video_with_audio_or_speech(
        source_video=src_vid,
        output_video=out_vid,
        prompt_text="Synchronisation labiale",
        audio_source=src_wav,
        talking_style="Expressive",
    )
    assert meta["dubbed"] is True
    assert meta["audioSource"] == "uploaded"
    assert out_vid.is_file()
    assert out_vid.stat().st_size > 1000


async def test_dub_video_with_prompt_speech(tmp_path: Path) -> None:
    src_vid = tmp_path / "input_silent.mp4"
    out_vid = tmp_path / "dubbed_tts.mp4"

    await _make_silent_video(src_vid, 2.0)

    meta = await dub_video_with_audio_or_speech(
        source_video=src_vid,
        output_video=out_vid,
        prompt_text="Le signal d'Elena est verrouillé sur le secteur nord.",
        audio_source=None,
        talking_style="Stable",
    )
    assert meta["dubbed"] is True
    assert meta["audioSource"] == "synthesized"
    assert out_vid.is_file()
    assert out_vid.stat().st_size > 1000


async def test_prepare_vocal_track_caps_uploaded_audio_to_video_duration(
    tmp_path: Path,
) -> None:
    from app.services.lipsync_dubber import (
        VOCAL_OVER_VIDEO_MAX_RATIO,
        _prepare_vocal_track,
        _trim_vocal_to_video_duration,
    )

    long_wav = tmp_path / "long.wav"
    synthesize_ambient_and_voice_wav(long_wav, duration_sec=4.0, dialogues=[])

    capped = await _trim_vocal_to_video_duration(long_wav, tmp_path, 1.5)
    assert capped.is_file()
    assert capped.name.startswith("vocal_capped")

    ffprobe = str(Path(FFMPEG).with_name("ffprobe")) if FFMPEG else "ffprobe"
    proc = await asyncio.create_subprocess_exec(
        ffprobe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(capped),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await proc.communicate()
    dur = float(out.decode().strip() or 0)
    assert 1.0 <= dur <= 1.7

    vocal, origin, _ = await _prepare_vocal_track(
        tmp_dir=tmp_path,
        prompt_text="Synchronisation",
        audio_source=long_wav,
        talking_style="Stable",
        duration_sec=1.5,
    )
    assert origin == "uploaded"
    assert vocal != long_wav
    assert vocal.name.startswith("vocal_capped")

    proc = await asyncio.create_subprocess_exec(
        ffprobe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(vocal),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await proc.communicate()
    dur_capped = float(out.decode().strip() or 0)
    assert dur_capped == pytest.approx(1.5 * VOCAL_OVER_VIDEO_MAX_RATIO, abs=0.1)


async def test_prepare_vocal_track_no_cap_when_duration_unknown(tmp_path: Path) -> None:
    from app.services.lipsync_dubber import _prepare_vocal_track

    wav = tmp_path / "voice.wav"
    synthesize_ambient_and_voice_wav(wav, duration_sec=4.0, dialogues=[])
    vocal, origin, _ = await _prepare_vocal_track(
        tmp_dir=tmp_path,
        prompt_text="Synchronisation",
        audio_source=wav,
        talking_style="Stable",
        duration_sec=1.5,
        vocal_cap_sec=0.0,
    )
    assert origin == "uploaded"
    assert vocal == wav


async def test_trim_vocal_noop_when_cap_disabled_or_audio_shorter(tmp_path: Path) -> None:
    from app.services.lipsync_dubber import _trim_vocal_to_video_duration

    short_wav = tmp_path / "short.wav"
    synthesize_ambient_and_voice_wav(short_wav, duration_sec=1.0, dialogues=[])

    assert await _trim_vocal_to_video_duration(short_wav, tmp_path, 0.0) == short_wav
    assert await _trim_vocal_to_video_duration(short_wav, tmp_path, float("nan")) == short_wav
    assert await _trim_vocal_to_video_duration(short_wav, tmp_path, 10.0) == short_wav


async def test_trim_vocal_raises_explicit_error_when_ffmpeg_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import lipsync_dubber as ld

    long_wav = tmp_path / "long.wav"
    synthesize_ambient_and_voice_wav(long_wav, duration_sec=2.0, dialogues=[])
    monkeypatch.setattr(ld, "_resolve_ffmpeg", lambda: "/nonexistent/ffmpeg-binary")

    with pytest.raises(RuntimeError, match="ffmpeg introuvable"):
        await ld._trim_vocal_to_video_duration(long_wav, tmp_path, 1.0)


async def test_prepare_vocal_track_caps_tts_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import lipsync_dubber as ld

    async def fake_tts(_text: str, _style: str, path: Path, **_kwargs: object) -> bool:
        synthesize_ambient_and_voice_wav(path, duration_sec=4.0, dialogues=[])
        return True

    monkeypatch.setattr(ld, "_try_external_tts", fake_tts)
    vocal, origin, _ = await ld._prepare_vocal_track(
        tmp_dir=tmp_path,
        prompt_text="Bonjour",
        audio_source=None,
        talking_style="Stable",
        duration_sec=1.5,
    )
    assert origin == "synthesized"
    assert vocal.name.startswith("vocal_capped")


async def test_render_portrait_lipsync_video(tmp_path: Path) -> None:
    portrait = tmp_path / "portrait.png"
    out_vid = tmp_path / "portrait_talking.mp4"
    await _make_portrait_png(portrait)

    meta = await render_portrait_lipsync_video(
        source_image=portrait,
        output_video=out_vid,
        prompt_text="Je vous écoute.",
        audio_source=None,
        talking_style="Whisper",
        duration_sec=2.0,
    )
    assert meta["dubbed"] is True
    assert out_vid.is_file()
    assert out_vid.stat().st_size > 1000
