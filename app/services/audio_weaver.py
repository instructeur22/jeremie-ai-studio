"""Module D : Audio Weaver & Synthèse Vocale / Ambiance Sonore par Plan.

Extrait automatiquement les dialogues entre guillemets ("...") et les descripteurs
d'ambiance sonore dans un prompt de plan, génère une piste audio WAV (voix + ambiance)
et la mixe sans perte dans le conteneur MP4 du plan via FFmpeg.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import shutil
import struct
import tempfile
import wave
from pathlib import Path
from typing import Any

from app.services.video_postprocess import (
    atomic_copy_replace as _atomic_copy_replace,
)
from app.services.video_postprocess import (
    probe_video_info,
)
from app.services.video_postprocess import (
    resolve_ffmpeg_bin as _resolve_ffmpeg_bin,
)
from app.services.video_postprocess import (
    run_subprocess_cancellable as _run_subprocess_cancellable,
)

logger = logging.getLogger("audio_weaver")


def _resolve_comfy_dir() -> Path:
    return Path(os.environ.get("COMFYUI_DIR") or (Path.home() / "ComfyUI"))

DIALOGUE_RE = re.compile(
    r"(?:(?P<context>[a-zA-ZÀ-ÿ\s,\-]{0,45}?)\s*)?"
    r'(?:"(?P<quote_en>[^"\n]{1,240})"|«\s*(?P<quote_fr>[^»\n]{1,240})\s*»)',
    re.IGNORECASE,
)


def extract_dialogues(prompt_text: str) -> list[dict[str, str]]:
    """Extrait toutes les répliques entre guillemets et leur intention vocale."""
    if not prompt_text:
        return []

    results: list[dict[str, str]] = []
    for match in DIALOGUE_RE.finditer(prompt_text):
        text = (match.group("quote_en") or match.group("quote_fr") or "").strip()
        if not text or len(text) < 2:
            continue
        ctx = (match.group("context") or "").strip().lower()
        voice_style = "feminine_soft"
        if any(w in ctx for w in ("whisper", "murmur", "chuchot", "breath", "soupir")):
            voice_style = "whisper_intimate"
        elif any(w in ctx for w in ("male", "deep", "man", "cucumber", "homme", "grave")):
            voice_style = "masculine_deep"
        elif any(w in ctx for w in ("excited", "tiktok", "laugh", "energy")):
            voice_style = "energetic"

        results.append(
            {
                "text": text,
                "voiceStyle": voice_style,
                "context": ctx,
            }
        )
    return results


def synthesize_ambient_and_voice_wav(
    output_wav: Path,
    duration_sec: float = 10.0,
    dialogues: list[dict[str, str]] | None = None,
    sample_rate: int = 24000,
) -> Path:
    """Génère un fichier WAV stéréo/mono contenant une ambiance cinématographique douce
    et une enveloppe vocale synthétique si aucun binaire TTS externe n'est requis.
    """
    dur = max(1.0, min(float(duration_sec), 60.0))
    total_samples = int(dur * sample_rate)
    dialogues = dialogues or []

    # Fréquence fondamentale selon le style vocal détecté
    base_freq = 215.0  # Féminin doux par défaut
    is_whisper = False
    if dialogues:
        style = dialogues[0].get("voiceStyle", "feminine_soft")
        if style == "masculine_deep":
            base_freq = 115.0
        elif style == "whisper_intimate":
            base_freq = 230.0
            is_whisper = True
        elif style == "energetic":
            base_freq = 245.0

    # Fenêtre temporelle de parole (ex: de 1.2s à min(dur-0.8, 1.2 + nb_mots*0.35))
    total_words = sum(len(d.get("text", "").split()) for d in dialogues)
    speech_start = 1.0 if total_words > 0 else -1.0
    speech_end = (
        min(dur - 0.5, speech_start + max(1.2, total_words * 0.42)) if total_words > 0 else -1.0
    )

    frames = bytearray()
    for i in range(total_samples):
        t = i / sample_rate
        # 1. Ambiance organique très feutrée (accord chaud + léger souffle naturel)
        env_amb = min(1.0, t / 0.5) * min(1.0, (dur - t) / 0.5)
        warm_pad = (
            0.015 * math.sin(2.0 * math.pi * 110.0 * t)
            + 0.010 * math.sin(2.0 * math.pi * 164.81 * t)
            + 0.008 * math.sin(2.0 * math.pi * 220.0 * t)
        ) * env_amb

        # 2. Formants vocaux doux pendant la fenêtre de dialogue
        voice_sig = 0.0
        if speech_start <= t <= speech_end:
            rel_t = t - speech_start
            # Modulation syllabique naturelle (~4 Hz)
            syllable_env = 0.55 + 0.45 * math.sin(2.0 * math.pi * 3.8 * rel_t)
            fade = min(1.0, rel_t / 0.15) * min(1.0, (speech_end - t) / 0.2)
            pitch_mod = base_freq * (1.0 + 0.03 * math.sin(2.0 * math.pi * 1.7 * rel_t))
            formant1 = math.sin(2.0 * math.pi * pitch_mod * t)
            formant2 = 0.45 * math.sin(2.0 * math.pi * (pitch_mod * 2.0) * t)
            formant3 = 0.20 * math.sin(2.0 * math.pi * (pitch_mod * 3.0) * t)
            breath = 0.04 * math.sin(2.0 * math.pi * 1350.0 * t * math.cos(t * 17.0))
            gain = 0.05 if is_whisper else 0.09
            voice_sig = gain * syllable_env * fade * (formant1 + formant2 + formant3) + (
                breath * fade if is_whisper else 0.0
            )

        sample_val = max(-0.95, min(0.95, warm_pad + voice_sig))
        pcm_int16 = int(sample_val * 32767.0)
        frames.extend(struct.pack("<h", pcm_int16))

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    return output_wav


def _detect_voice_lang(text: str) -> str:
    """Détecte si la réplique est en français ou en anglais pour sélectionner la voix TTS."""
    low = text.lower()
    fr_words = (
        "je",
        "tu",
        "il",
        "elle",
        "nous",
        "vous",
        "est",
        "dans",
        "pour",
        "avec",
        "une",
        "les",
        "des",
    )
    if any(ch in low for ch in ("é", "è", "ê", "à", "ù", "ç", "œ", "î", "ô")) or any(
        w in low.split() for w in fr_words
    ):
        return "fr"
    return "en"


async def _try_external_tts(
    text: str,
    voice_style: str,
    out_wav: Path,
    voice_sample_path: Path | None = None,
) -> bool:
    """Synthétise la réplique via les modèles neuronaux locaux (Chatterbox / Kokoro-82M)."""
    if not text.strip():
        return False

    lang = _detect_voice_lang(text)
    comfy_dir = _resolve_comfy_dir()
    comfy_py = comfy_dir / ".venv" / "bin" / "python"
    tts_script = comfy_dir / "_setup" / "tts_infer.py"
    kokoro_weights = comfy_dir / "models" / "tts" / "kokoro" / "kokoro-v1_0.pth"
    chatterbox_weights = (
        comfy_dir / "models" / "tts" / "chatterbox" / "t3_mtl23ls_v2.safetensors"
    )

    has_neural = await asyncio.to_thread(
        lambda: comfy_py.is_file()
        and tts_script.is_file()
        and (kokoro_weights.is_file() or chatterbox_weights.is_file())
    )
    if has_neural:
        cmd_neural = [
            str(comfy_py),
            str(tts_script),
            "--text",
            text.strip(),
            "--lang",
            lang,
            "--style",
            voice_style,
            "--out",
            str(out_wav),
        ]
        if voice_sample_path and await asyncio.to_thread(voice_sample_path.is_file):
            cmd_neural.extend(["--ref-audio", str(voice_sample_path)])
        rc, _, _, reason = await _run_subprocess_cancellable(cmd_neural, timeout_sec=25.0)
        if reason is None:
            out_ok = await asyncio.to_thread(
                lambda: out_wav.is_file() and out_wav.stat().st_size > 400
            )
            if rc == 0 and out_ok:
                return True

    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak_bin:
        return False

    pitch = "65" if "feminine" in voice_style or "whisper" in voice_style else "35"
    speed = "135" if "whisper" in voice_style else "155"
    voice_arg = "fr" if lang == "fr" else "en-us"
    cmd = [
        espeak_bin,
        "-v",
        voice_arg,
        "-p",
        pitch,
        "-s",
        speed,
        "-w",
        str(out_wav),
        "--",
        text.strip(),
    ]
    rc, _, _, reason = await _run_subprocess_cancellable(cmd, timeout_sec=8.0)
    if reason is None:
        out_wav_ok = await asyncio.to_thread(
            lambda: out_wav.is_file() and out_wav.stat().st_size > 200
        )
        if rc == 0 and out_wav_ok:
            return True
    return False


async def weave_audio_into_video_segment(
    video_path: Path,
    prompt_text: str,
    duration_sec: float = 10.0,
    *,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Génère la bande sonore du plan (dialogues + ambiance) sans jamais tronquer la vidéo."""
    dialogues = extract_dialogues(prompt_text)
    ffmpeg_bin = await asyncio.to_thread(_resolve_ffmpeg_bin)
    video_info = await probe_video_info(video_path, cancel_event=cancel_event)
    actual_dur = float(video_info.get("duration") or 0.0)
    has_native_audio = bool(video_info.get("has_audio", False))
    effective_dur = max(float(duration_sec or 0.0), actual_dur, 0.5)

    with tempfile.TemporaryDirectory(prefix="audio_weaver_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        wav_path = tmp_path / "segment_audio.wav"

        tts_ok = False
        if dialogues:
            full_line = " ... ".join(d["text"] for d in dialogues)
            style = dialogues[0].get("voiceStyle", "feminine_soft")
            tts_ok = await _try_external_tts(full_line, style, wav_path)

        if has_native_audio and not tts_ok:
            return {
                "muxed": False,
                "dialoguesCount": len(dialogues),
                "dialogues": dialogues,
                "reason": "native_audio_preserved",
            }

        if not tts_ok:
            await asyncio.to_thread(
                synthesize_ambient_and_voice_wav,
                wav_path,
                effective_dur,
                dialogues,
            )

        target_audio_dur = max(effective_dur, actual_dur + 0.05)
        muxed_mp4 = tmp_path / "muxed_output.mp4"
        if tts_ok and has_native_audio:
            filter_complex = (
                f"[0:a]volume=0.35,apad=whole_dur={target_audio_dur:.3f}[bg];"
                f"[1:a]volume=1.0,apad=whole_dur={target_audio_dur:.3f}[fg];"
                "[bg][fg]amix=inputs=2:duration=longest:dropout_transition=0[aout]"
            )
        else:
            filter_complex = f"[1:a]apad=whole_dur={target_audio_dur:.3f}[aout]"

        cmd = [
            str(ffmpeg_bin),
            "-nostdin",
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(wav_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "0:v:0",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(muxed_mp4),
        ]

        rc, _, stderr, reason = await _run_subprocess_cancellable(
            cmd,
            timeout_sec=120.0,
            cancel_event=cancel_event,
        )
        if reason:
            logger.warning("Audio weaver FFmpeg interrompu (%s) sur %s", reason, video_path)
            return {
                "muxed": False,
                "dialoguesCount": len(dialogues),
                "dialogues": dialogues,
            }
        muxed_ok = await asyncio.to_thread(
            lambda: muxed_mp4.is_file() and muxed_mp4.stat().st_size > 500
        )
        if rc == 0 and muxed_ok:
            await _atomic_copy_replace(muxed_mp4, video_path)
            return {
                "muxed": True,
                "dialoguesCount": len(dialogues),
                "dialogues": dialogues,
            }
        else:
            logger.debug(
                "Muxing FFmpeg ignoré sur %s: %s",
                video_path,
                stderr.decode("utf-8", errors="ignore")[:200],
            )
            return {
                "muxed": False,
                "dialoguesCount": len(dialogues),
                "dialogues": dialogues,
            }
