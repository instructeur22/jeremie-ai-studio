"""Tests unitaires de la sélection de voix neuronales distinctes dans audio_weaver."""

from __future__ import annotations

import asyncio
import re
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.models.domain import GenerationParameters
from app.services import audio_weaver
from app.services.audio_weaver import (
    EDGE_VOICE_MAP,
    _try_inline_edge_tts,
    resolve_edge_voice,
    synthesize_ambient_and_voice_wav,
)

ROOT = Path(__file__).resolve().parents[2]
ARCHETYPES_TS = ROOT / "frontend" / "src" / "components" / "characters" / "characterArchetypes.ts"


def _load_ui_voice_styles() -> list[str]:
    text = ARCHETYPES_TS.read_text(encoding="utf-8")
    block_match = re.search(
        r"export const VOICE_STYLE_OPTIONS[^=]*=\s*\[(.*?)\];",
        text,
        re.DOTALL,
    )
    assert block_match is not None, "VOICE_STYLE_OPTIONS introuvable dans characterArchetypes.ts"
    return re.findall(r"value:\s*'([^']+)'", block_match.group(1))


def test_episode01_characters_have_distinct_french_voice_ids() -> None:
    """Chaque personnage d'Épisode 01 doit recevoir un voice ID edge-tts distinct."""
    episode_styles = {
        "Marcus": "masculine_deep",
        "DrBroccoli": "masculine_scholar",
        "Rodrigo": "masculine_charismatic",
        "GoldenCorn": "masculine_aristocrat",
        "Stella": "feminine_soft",
    }
    resolved = {name: resolve_edge_voice("fr", style) for name, style in episode_styles.items()}
    voice_ids = [triple[0] for triple in resolved.values()]
    assert len(set(voice_ids)) == len(episode_styles), f"Collision de voix : {resolved}"
    assert resolved["Marcus"][0] == "fr-FR-HenriNeural"
    assert resolved["DrBroccoli"][0] == "fr-FR-YvesNeural"
    assert resolved["Rodrigo"][0] == "fr-FR-RemyMultilingualNeural"
    assert resolved["GoldenCorn"][0] == "fr-BE-GerardNeural"
    assert resolved["Stella"][0] == "fr-FR-DeniseNeural"


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_all_ui_voice_styles_have_distinct_profiles_and_valid_ssml(lang: str) -> None:
    """Chaque style exposé dans l'UI doit produire un triplet (voice, rate, pitch) unique."""
    ui_styles = _load_ui_voice_styles()
    assert len(ui_styles) >= 11
    profiles = {style: resolve_edge_voice(lang, style) for style in ui_styles}
    assert len(set(profiles.values())) == len(ui_styles), f"Doublons ({lang}) : {profiles}"
    prefix = "fr-" if lang == "fr" else "en-"
    for style, (voice, rate, pitch) in profiles.items():
        assert voice.startswith(prefix), f"Voix ({lang}) invalide pour {style} : {voice}"
        assert re.fullmatch(r"[+-]\d+%", rate), f"Rate invalide pour {style} : {rate}"
        assert re.fullmatch(r"[+-]\d+Hz", pitch), f"Pitch invalide pour {style} : {pitch}"


def test_warm_narrator_and_energetic_youth_are_not_female_default() -> None:
    """warm_narrator et energetic_youth ne doivent plus retomber sur Denise/Vivienne."""
    female_defaults = {"fr-FR-DeniseNeural", "fr-FR-VivienneMultilingualNeural"}
    assert resolve_edge_voice("fr", "warm_narrator")[0] not in female_defaults
    assert resolve_edge_voice("fr", "energetic_youth")[0] not in female_defaults
    assert resolve_edge_voice("fr", "warm_narrator")[0] == "fr-CH-FabriceNeural"
    assert resolve_edge_voice("fr", "energetic_youth")[0] == "fr-FR-RemyMultilingualNeural"


@pytest.mark.parametrize(
    ("lang", "style", "expected_voice"),
    [
        ("fr", "female", "fr-FR-DeniseNeural"),
        ("fr", "female_soft", "fr-FR-DeniseNeural"),
        ("fr", "feminine_warm", "fr-FR-DeniseNeural"),
        ("fr", "feminine_narrator", "fr-FR-DeniseNeural"),
        ("fr", "feminine_quirky", "fr-FR-VivienneMultilingualNeural"),
        ("fr", "masculine_deep_raspy", "fr-FR-HenriNeural"),
        ("fr", "masculine_calm", "fr-FR-YvesNeural"),
        ("fr", "masculine_quirky", "fr-BE-GerardNeural"),
        ("fr", "masculine_young", "fr-FR-RemyMultilingualNeural"),
        ("fr", "masculine", "fr-FR-RemyMultilingualNeural"),
        ("fr", "masculine_whisper", "fr-FR-EloiseNeural"),
        ("fr", "whisper_soft", "fr-FR-EloiseNeural"),
        ("fr", "feminine_dramatic", "fr-FR-VivienneMultilingualNeural"),
        ("fr", "feminine_mature", "fr-FR-YvetteNeural"),
        ("fr", "unknown_custom", "fr-FR-DeniseNeural"),
        ("en", "female", "en-US-AvaMultilingualNeural"),
        ("en", "masculine_deep", "en-US-AndrewMultilingualNeural"),
        ("en", "masculine_scholar", "en-US-ChristopherNeural"),
        ("en", "masculine_aristocrat", "en-GB-RyanNeural"),
        ("en", "warm_narrator", "en-US-RogerNeural"),
        ("en", "feminine_soft", "en-US-AvaMultilingualNeural"),
    ],
)
def test_resolve_edge_voice_exact_and_fallback_matching(
    lang: str, style: str, expected_voice: str
) -> None:
    assert resolve_edge_voice(lang, style)[0] == expected_voice
    assert lang in EDGE_VOICE_MAP


@pytest.mark.parametrize("bad_style", ["-h", "--out", "-masculine"])
def test_character_voice_style_rejects_leading_dash(bad_style: str) -> None:
    with pytest.raises(ValidationError):
        GenerationParameters(characterVoiceStyle=bad_style)


@pytest.mark.asyncio
async def test_try_inline_edge_tts_forwards_resolved_voice_params(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, Any] = {}
    ffmpeg_cmd: list[str] = []

    class _FakeCommunicate:
        def __init__(self, text: str, *, voice: str, rate: str, pitch: str) -> None:
            captured.update({"text": text, "voice": voice, "rate": rate, "pitch": pitch})

        async def save(self, out_path: str) -> None:
            Path(out_path).write_bytes(b"MP3" * 200)

    fake_mod = types.SimpleNamespace(Communicate=_FakeCommunicate)
    monkeypatch.setitem(sys.modules, "edge_tts", fake_mod)

    async def _fake_ffmpeg(
        cmd: list[str], *, timeout_sec: float, cancel_event: Any = None
    ) -> tuple[int, bytes, bytes, str | None]:
        ffmpeg_cmd.extend(cmd)
        Path(cmd[-1]).write_bytes(b"WAV" * 250)
        return 0, b"", b"", None

    monkeypatch.setattr(audio_weaver, "_run_subprocess_cancellable", _fake_ffmpeg)
    out_wav = tmp_path / "rodrigo.wav"
    ok = await _try_inline_edge_tts(
        "On m'a dit qu'on parlait de moi.",
        "fr",
        "masculine_charismatic",
        out_wav,
    )
    assert ok is True
    assert captured["text"] == "On m'a dit qu'on parlait de moi."
    assert captured["voice"] == "fr-FR-RemyMultilingualNeural"
    assert captured["rate"] == "+3%"
    assert captured["pitch"] == "+1Hz"
    assert "-ac" in ffmpeg_cmd and "1" in ffmpeg_cmd
    assert "-ar" in ffmpeg_cmd and "24000" in ffmpeg_cmd
    assert "pcm_s16le" in ffmpeg_cmd


@pytest.mark.asyncio
async def test_try_inline_edge_tts_cancels_promptly_and_cleans_partial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cancel_ev = asyncio.Event()

    class _SlowCommunicate:
        def __init__(self, text: str, *, voice: str, rate: str, pitch: str) -> None:
            del text, voice, rate, pitch

        async def save(self, out_path: str) -> None:
            del out_path
            await asyncio.sleep(5.0)

    monkeypatch.setitem(
        sys.modules,
        "edge_tts",
        types.SimpleNamespace(Communicate=_SlowCommunicate),
    )
    out_wav = tmp_path / "cancelled.wav"
    out_wav.write_bytes(b"partial")

    async def _cancel_soon() -> None:
        await asyncio.sleep(0.03)
        cancel_ev.set()

    trigger = asyncio.create_task(_cancel_soon())
    with pytest.raises(asyncio.CancelledError):
        await _try_inline_edge_tts(
            "Bonjour", "fr", "masculine_deep", out_wav, cancel_event=cancel_ev
        )
    await trigger
    assert not out_wav.exists()


@pytest.mark.asyncio
async def test_try_external_tts_skips_duplicate_edge_subprocess_on_inline_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    comfy_dir = tmp_path / "comfy"
    tts_script = comfy_dir / "_setup" / "tts_infer.py"
    tts_script.parent.mkdir(parents=True)
    tts_script.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setenv("COMFYUI_DIR", str(comfy_dir))

    calls: list[list[str]] = []

    async def _fail_inline(
        text: str,
        lang: str,
        voice_style: str,
        out_wav: Path,
        cancel_event: Any = None,
    ) -> bool:
        del text, lang, voice_style, out_wav, cancel_event
        return False

    async def _spy_subprocess(
        cmd: list[str], *, timeout_sec: float, cancel_event: Any = None
    ) -> tuple[int, bytes, bytes, str | None]:
        del timeout_sec, cancel_event
        calls.append(cmd)
        return 1, b"", b"boom", None

    monkeypatch.setattr(audio_weaver, "_try_inline_edge_tts", _fail_inline)
    monkeypatch.setattr(audio_weaver, "_has_inline_edge_tts", lambda: True)
    monkeypatch.setattr(audio_weaver, "_run_subprocess_cancellable", _spy_subprocess)

    out_wav = tmp_path / "fail.wav"
    assert await audio_weaver._try_external_tts("Bonjour", "masculine_scholar", out_wav) is False
    assert all("--engine=edge" not in cmd for cmd in calls)


@pytest.mark.asyncio
async def test_try_external_tts_prefers_inline_edge_tts_before_subprocess(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("COMFYUI_DIR", str(tmp_path / "isolated_comfy"))
    calls: list[str] = []

    async def _fake_inline(
        text: str,
        lang: str,
        voice_style: str,
        out_wav: Path,
        cancel_event: Any = None,
    ) -> bool:
        del text, cancel_event
        calls.append(f"inline:{lang}:{voice_style}")
        out_wav.write_bytes(b"WAV" * 200)
        return True

    async def _fail_subprocess(*args: Any, **kwargs: Any) -> tuple[int, bytes, bytes, str | None]:
        del args, kwargs
        calls.append("subprocess")
        raise AssertionError("tts_infer.py subprocess ne devrait pas être appelé si inline réussit")

    monkeypatch.setattr(audio_weaver, "_try_inline_edge_tts", _fake_inline)
    monkeypatch.setattr(audio_weaver, "_run_subprocess_cancellable", _fail_subprocess)

    out_wav = tmp_path / "drbroccoli.wav"
    ok = await audio_weaver._try_external_tts(
        "Les analyses chromatographiques ne mentent jamais.",
        "masculine_scholar",
        out_wav,
    )
    assert ok is True
    assert calls == ["inline:fr:masculine_scholar"]


def test_synthesize_ambient_and_voice_wav_respects_voice_style_override(tmp_path: Path) -> None:
    female_wav = tmp_path / "female.wav"
    male_wav = tmp_path / "male.wav"
    whisper_wav = tmp_path / "whisper.wav"
    dialogues = [{"text": "Bonjour tout le monde", "voiceStyle": "feminine_soft"}]

    synthesize_ambient_and_voice_wav(female_wav, 2.0, dialogues, voice_style="female")
    synthesize_ambient_and_voice_wav(male_wav, 2.0, dialogues, voice_style="masculine_aristocrat")
    synthesize_ambient_and_voice_wav(whisper_wav, 2.0, dialogues, voice_style="masculine_whisper")

    assert female_wav.read_bytes() != male_wav.read_bytes()
    assert male_wav.read_bytes() != whisper_wav.read_bytes()
