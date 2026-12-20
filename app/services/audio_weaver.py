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
import sys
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


EDGE_VOICE_MAP: dict[str, dict[str, tuple[str, str, str]]] = {
    "fr": {
        "masculine_deep": ("fr-FR-HenriNeural", "-2%", "-4Hz"),
        "masculine_scholar": ("fr-FR-YvesNeural", "-3%", "-2Hz"),
        "masculine_calm": ("fr-FR-YvesNeural", "-2%", "-2Hz"),
        "masculine_charismatic": ("fr-FR-RemyMultilingualNeural", "+3%", "+1Hz"),
        "masculine_young": ("fr-FR-RemyMultilingualNeural", "+4%", "+1Hz"),
        "masculine_aristocrat": ("fr-BE-GerardNeural", "-7%", "-5Hz"),
        "masculine_quirky": ("fr-BE-GerardNeural", "+2%", "+3Hz"),
        "masculine": ("fr-FR-RemyMultilingualNeural", "+2%", "+0Hz"),
        "warm_narrator": ("fr-CH-FabriceNeural", "-4%", "-2Hz"),
        "energetic_youth": ("fr-FR-RemyMultilingualNeural", "+6%", "+3Hz"),
        "energetic": ("fr-FR-VivienneMultilingualNeural", "+4%", "+3Hz"),
        "robotic_fx": ("fr-FR-HenriNeural", "-4%", "-12Hz"),
        "feminine_soft": ("fr-FR-DeniseNeural", "-2%", "+0Hz"),
        "feminine_dramatic": ("fr-FR-VivienneMultilingualNeural", "+2%", "+2Hz"),
        "feminine_mature": ("fr-FR-YvetteNeural", "-4%", "-2Hz"),
        "feminine": ("fr-FR-DeniseNeural", "+0%", "+0Hz"),
        "whisper_intimate": ("fr-FR-EloiseNeural", "-10%", "-2Hz"),
        "neutral": ("fr-FR-VivienneMultilingualNeural", "+0%", "+0Hz"),
    },
    "en": {
        "masculine_deep": ("en-US-AndrewMultilingualNeural", "-2%", "-4Hz"),
        "masculine_scholar": ("en-US-ChristopherNeural", "-3%", "-2Hz"),
        "masculine_calm": ("en-US-ChristopherNeural", "-2%", "-2Hz"),
        "masculine_charismatic": ("en-US-BrianMultilingualNeural", "+3%", "+1Hz"),
        "masculine_young": ("en-US-BrianMultilingualNeural", "+4%", "+1Hz"),
        "masculine_aristocrat": ("en-GB-RyanNeural", "-6%", "-4Hz"),
        "masculine_quirky": ("en-GB-ThomasNeural", "+2%", "+3Hz"),
        "masculine": ("en-US-GuyNeural", "+0%", "+0Hz"),
        "warm_narrator": ("en-US-RogerNeural", "-4%", "-2Hz"),
        "energetic_youth": ("en-US-BrianMultilingualNeural", "+6%", "+3Hz"),
        "energetic": ("en-US-BrianMultilingualNeural", "+6%", "+2Hz"),
        "robotic_fx": ("en-US-AndrewMultilingualNeural", "-4%", "-12Hz"),
        "feminine_soft": ("en-US-AvaMultilingualNeural", "-2%", "+0Hz"),
        "feminine_dramatic": ("en-US-EmmaMultilingualNeural", "+2%", "+2Hz"),
        "feminine_mature": ("en-GB-SoniaNeural", "-4%", "-2Hz"),
        "feminine": ("en-US-JennyNeural", "+0%", "+0Hz"),
        "whisper_intimate": ("en-US-AriaNeural", "-10%", "-2Hz"),
        "neutral": ("en-US-AvaMultilingualNeural", "+0%", "+0Hz"),
    },
}


def _is_male_style(style_low: str) -> bool:
    """Détecte un style masculin sans faux positif sur « female »."""
    return "fem" not in style_low and bool(
        re.search(r"(?<![a-z])(?:masculine|male)(?![a-z])", style_low)
    )


def resolve_edge_voice(lang: str, voice_style: str) -> tuple[str, str, str]:
    """Résout le triplet (voice, rate, pitch) edge-tts depuis la langue et le style vocal."""
    lang_key = "fr" if (lang or "fr").lower().startswith("fr") else "en"
    table = EDGE_VOICE_MAP[lang_key]
    style_low = (voice_style or "feminine_soft").strip().lower()
    if style_low in table:
        return table[style_low]
    if "whisper" in style_low or "murmur" in style_low:
        return table["whisper_intimate"]
    if "robot" in style_low or "synth" in style_low:
        return table["robotic_fx"]
    if "scholar" in style_low or "calm" in style_low or "doctor" in style_low:
        return table["feminine_mature" if "fem" in style_low else "masculine_scholar"]
    if "aristocrat" in style_low or "mature" in style_low:
        return table["feminine_mature" if "fem" in style_low else "masculine_aristocrat"]
    if "narrator" in style_low or "warm" in style_low:
        return table["feminine_soft" if "fem" in style_low else "warm_narrator"]
    if "charism" in style_low or "young" in style_low or "youth" in style_low:
        return table["feminine_dramatic" if "fem" in style_low else "masculine_charismatic"]
    if "quirk" in style_low:
        return table["feminine_dramatic" if "fem" in style_low else "masculine_quirky"]
    if "masculine_deep" in style_low or ("deep" in style_low and "fem" not in style_low):
        return table["masculine_deep"]
    if _is_male_style(style_low):
        return table["masculine"]
    if "energetic" in style_low or "dramatic" in style_low or "express" in style_low:
        return table["feminine_dramatic" if "fem" in style_low else "energetic"]
    return table["feminine_soft"]


def _resolve_comfy_dir() -> Path:
    return Path(os.environ.get("COMFYUI_DIR") or (Path.home() / "ComfyUI"))

DIALOGUE_RE = re.compile(
    r'(?:"(?P<quote_en>[^"\n]{1,240})"|«[ \t]*(?P<quote_fr>[^»\n]{1,240})»)',
    re.IGNORECASE,
)
_VOICE_TAG_RE = re.compile(r"@Voice\((?P<style>[a-zA-Z0-9][a-zA-Z0-9_\-]*)\)", re.IGNORECASE)


def extract_dialogues(prompt_text: str) -> list[dict[str, str]]:
    """Extrait toutes les répliques entre guillemets et leur intention vocale."""
    if not prompt_text:
        return []

    tag_match = _VOICE_TAG_RE.search(prompt_text)
    explicit_tag_style = tag_match.group("style").strip() if tag_match else ""

    results: list[dict[str, str]] = []
    for match in DIALOGUE_RE.finditer(prompt_text):
        text = (match.group("quote_en") or match.group("quote_fr") or "").strip()
        if not text or len(text) < 2:
            continue
        ctx_raw = prompt_text[max(0, match.start() - 45) : match.start()]
        ctx = ctx_raw.strip().lower()
        voice_style = explicit_tag_style or "feminine_soft"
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
    voice_style: str | None = None,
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
    raw_style = voice_style or (
        dialogues[0].get("voiceStyle", "feminine_soft") if dialogues else ""
    )
    style = (raw_style or "feminine_soft").strip().lower()
    if style:
        if "whisper" in style or "murmur" in style:
            base_freq = 230.0
            is_whisper = True
        elif "masculine_aristocrat" in style:
            base_freq = 100.0
        elif "masculine_deep" in style or "robot" in style or "synth" in style:
            base_freq = 115.0
        elif "fem" not in style and ("warm_narrator" in style or "narrator" in style):
            base_freq = 122.0
        elif "masculine_scholar" in style or "masculine_calm" in style:
            base_freq = 128.0
        elif _is_male_style(style) or ("fem" not in style and "energetic_youth" in style):
            base_freq = 140.0
        elif "energetic" in style or "dramatic" in style:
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
    low = (text or "").lower()
    if any(ch in low for ch in ("é", "è", "ê", "ë", "à", "â", "ù", "û", "ç", "œ", "î", "ï", "ô")):
        return "fr"
    normalized = re.sub(r"['’]", " ", low)
    tokens = set(re.findall(r"[a-z]+", normalized))
    fr_markers = {
        "je",
        "tu",
        "il",
        "elle",
        "on",
        "nous",
        "vous",
        "ils",
        "elles",
        "est",
        "suis",
        "es",
        "sont",
        "pas",
        "mais",
        "oui",
        "non",
        "quoi",
        "qui",
        "que",
        "pourquoi",
        "mon",
        "ton",
        "son",
        "ma",
        "ta",
        "sa",
        "mes",
        "tes",
        "ses",
        "moi",
        "toi",
        "dans",
        "pour",
        "avec",
        "une",
        "les",
        "des",
        "tout",
        "rien",
        "ici",
        "alors",
        "vrai",
        "faux",
    }
    if len(tokens & fr_markers) >= 1:
        return "fr"
    return "en"


async def _run_cancellable_awaitable(
    coro: Any,
    timeout_sec: float,
    cancel_event: asyncio.Event | None = None,
) -> None:
    """Exécute une coroutine avec timeout et interruption immédiate via cancel_event."""
    if cancel_event is not None and cancel_event.is_set():
        if hasattr(coro, "close"):
            coro.close()
        raise asyncio.CancelledError("Tâche TTS annulée avant démarrage")

    work_task = asyncio.create_task(coro)
    if cancel_event is None:
        try:
            await asyncio.wait_for(work_task, timeout=timeout_sec)
        except BaseException:
            if not work_task.done():
                work_task.cancel()
            await asyncio.gather(work_task, return_exceptions=True)
            raise
        return

    cancel_task = asyncio.create_task(cancel_event.wait())
    try:
        done, pending = await asyncio.wait(
            {work_task, cancel_task},
            timeout=timeout_sec,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        if not done:
            raise TimeoutError(f"Timeout edge_tts ({timeout_sec:.0f}s)")
        if cancel_task in done and cancel_event.is_set():
            raise asyncio.CancelledError("Tâche TTS annulée pendant la synthèse")
        work_task.result()
    finally:
        for task in (work_task, cancel_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(work_task, cancel_task, return_exceptions=True)


async def _try_inline_edge_tts(
    text: str,
    lang: str,
    voice_style: str,
    out_wav: Path,
    cancel_event: asyncio.Event | None = None,
) -> bool:
    """Synthèse directe via `edge_tts` du virtualenv courant puis décodage WAV 24kHz."""
    if cancel_event is not None and cancel_event.is_set():
        raise asyncio.CancelledError("Tâche TTS annulée")
    voice, rate, pitch = resolve_edge_voice(lang, voice_style)
    try:
        import edge_tts

        ffmpeg_bin = await asyncio.to_thread(_resolve_ffmpeg_bin)
        with tempfile.TemporaryDirectory(prefix="edge_inline_") as tmp_dir:
            mp3_tmp = Path(tmp_dir) / "edge_speech.mp3"
            comm = edge_tts.Communicate(text.strip(), voice=voice, rate=rate, pitch=pitch)
            await _run_cancellable_awaitable(
                comm.save(str(mp3_tmp)),
                timeout_sec=20.0,
                cancel_event=cancel_event,
            )
            mp3_ok = await asyncio.to_thread(
                lambda: mp3_tmp.is_file() and mp3_tmp.stat().st_size > 200
            )
            if not mp3_ok:
                logger.warning("edge_tts inline audio vide (voice=%s, lang=%s)", voice, lang)
                return False
            rc, _, stderr_b, reason = await _run_subprocess_cancellable(
                [
                    ffmpeg_bin,
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(mp3_tmp),
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-c:a",
                    "pcm_s16le",
                    str(out_wav),
                ],
                timeout_sec=20.0,
                cancel_event=cancel_event,
            )
            out_ok = await asyncio.to_thread(
                lambda: out_wav.is_file() and out_wav.stat().st_size > 400
            )
            if reason is None and rc == 0 and out_ok:
                return True
            stderr_tail = stderr_b.decode("utf-8", errors="replace")[-240:]
            logger.warning(
                "Décodage ffmpeg edge_tts échoué (rc=%s, reason=%s, voice=%s): %s",
                rc,
                reason,
                voice,
                stderr_tail,
            )
            await asyncio.to_thread(lambda: out_wav.unlink(missing_ok=True))
            return False
    except ImportError:
        return False
    except asyncio.CancelledError:
        await asyncio.to_thread(lambda: out_wav.unlink(missing_ok=True))
        raise
    except Exception as exc:
        logger.warning(
            "Synthèse inline edge_tts échouée (voice=%s, lang=%s) : %s",
            voice,
            lang,
            exc,
        )
        await asyncio.to_thread(lambda: out_wav.unlink(missing_ok=True))
        return False


def _has_inline_edge_tts() -> bool:
    try:
        import edge_tts

        return edge_tts is not None
    except ImportError:
        return False


def _log_tts_subprocess_failure(
    label: str, rc: int, stderr_b: bytes, reason: str | None
) -> None:
    if reason == "cancelled":
        return
    tail = stderr_b.decode("utf-8", errors="replace").strip()[-240:]
    logger.warning(
        "Sous-processus TTS %s échoué (rc=%s, reason=%s)%s",
        label,
        rc,
        reason,
        f" : {tail}" if tail else "",
    )


async def _try_external_tts(
    text: str,
    voice_style: str,
    out_wav: Path,
    voice_sample_path: Path | None = None,
    cancel_event: asyncio.Event | None = None,
) -> bool:
    """Synthétise la réplique via les modèles neuronaux (Edge-TTS Neural / Chatterbox / Kokoro)."""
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
    qwen3_base_weights = (
        comfy_dir / "models" / "tts" / "qwen3-tts-1.7b-base" / "model.safetensors"
    )
    qwen3_custom_weights = (
        comfy_dir / "models" / "tts" / "qwen3-tts-1.7b-custom" / "model.safetensors"
    )

    has_ref_audio = bool(voice_sample_path and await asyncio.to_thread(voice_sample_path.is_file))
    has_comfy_neural = await asyncio.to_thread(
        lambda: comfy_py.is_file()
        and tts_script.is_file()
        and (kokoro_weights.is_file() or chatterbox_weights.is_file())
    )

    # 1. Clonage vocal zero-shot Qwen3-TTS 1.7B Base prioritaire si échantillon audio fourni
    if (
        has_ref_audio
        and await asyncio.to_thread(
            lambda: tts_script.is_file()
            and qwen3_base_weights.is_file()
            and Path(sys.executable).is_file()
        )
    ):
        cmd_qwen_clone = [
            sys.executable,
            str(tts_script),
            "--engine=qwen3tts",
            f"--text={text.strip()}",
            f"--lang={lang}",
            f"--style={voice_style}",
            f"--out={out_wav}",
            f"--ref-audio={voice_sample_path}",
        ]
        rc, _, stderr_b, reason = await _run_subprocess_cancellable(
            cmd_qwen_clone, timeout_sec=45.0, cancel_event=cancel_event
        )
        if (
            reason is None
            and rc == 0
            and await asyncio.to_thread(lambda: out_wav.is_file() and out_wav.stat().st_size > 400)
        ):
            return True
        _log_tts_subprocess_failure("qwen3tts-clone", rc, stderr_b, reason)

    # 1b. Repli clonage vocal Chatterbox si présent
    if has_ref_audio and has_comfy_neural and await asyncio.to_thread(chatterbox_weights.is_file):
        cmd_clone = [
            str(comfy_py),
            str(tts_script),
            "--engine=chatterbox",
            f"--text={text.strip()}",
            f"--lang={lang}",
            f"--style={voice_style}",
            f"--out={out_wav}",
            f"--ref-audio={voice_sample_path}",
        ]
        rc, _, stderr_b, reason = await _run_subprocess_cancellable(
            cmd_clone, timeout_sec=35.0, cancel_event=cancel_event
        )
        if (
            reason is None
            and rc == 0
            and await asyncio.to_thread(lambda: out_wav.is_file() and out_wav.stat().st_size > 400)
        ):
            return True
        _log_tts_subprocess_failure("chatterbox-clone", rc, stderr_b, reason)

    # 2. Synthèse neurale rapide Edge-TTS inline (source unique dans le dépôt, sans VRAM)
    if await _try_inline_edge_tts(text, lang, voice_style, out_wav, cancel_event=cancel_event):
        return True

    # 2a. Repli via tts_infer.py uniquement si edge_tts n'est pas installé dans ce venv
    has_inline_edge = await asyncio.to_thread(_has_inline_edge_tts)
    if not has_inline_edge and await asyncio.to_thread(
        lambda: tts_script.is_file() and Path(sys.executable).is_file()
    ):
        cmd_edge = [
            sys.executable,
            str(tts_script),
            "--engine=edge",
            f"--text={text.strip()}",
            f"--lang={lang}",
            f"--style={voice_style}",
            f"--out={out_wav}",
        ]
        rc, _, stderr_b, reason = await _run_subprocess_cancellable(
            cmd_edge, timeout_sec=25.0, cancel_event=cancel_event
        )
        if (
            reason is None
            and rc == 0
            and await asyncio.to_thread(lambda: out_wav.is_file() and out_wav.stat().st_size > 400)
        ):
            return True
        _log_tts_subprocess_failure("edge", rc, stderr_b, reason)

    # 2b. Repli hors-ligne Qwen3-TTS CustomVoice si téléchargé localement
    if await asyncio.to_thread(
        lambda: tts_script.is_file()
        and qwen3_custom_weights.is_file()
        and Path(sys.executable).is_file()
    ):
        cmd_qwen_custom = [
            sys.executable,
            str(tts_script),
            "--engine=qwen3tts",
            f"--text={text.strip()}",
            f"--lang={lang}",
            f"--style={voice_style}",
            f"--out={out_wav}",
        ]
        rc, _, stderr_b, reason = await _run_subprocess_cancellable(
            cmd_qwen_custom, timeout_sec=45.0, cancel_event=cancel_event
        )
        if (
            reason is None
            and rc == 0
            and await asyncio.to_thread(lambda: out_wav.is_file() and out_wav.stat().st_size > 400)
        ):
            return True
        _log_tts_subprocess_failure("qwen3tts-custom", rc, stderr_b, reason)

    # 3. Repli local hors-ligne Kokoro / Chatterbox explicite (évite de retenter edge_tts)
    if has_comfy_neural:
        has_kokoro = await asyncio.to_thread(kokoro_weights.is_file)
        offline_engine = "kokoro" if has_kokoro else "chatterbox"
        cmd_neural = [
            str(comfy_py),
            str(tts_script),
            f"--engine={offline_engine}",
            f"--text={text.strip()}",
            f"--lang={lang}",
            f"--style={voice_style}",
            f"--out={out_wav}",
        ]
        if has_ref_audio and voice_sample_path is not None:
            cmd_neural.append(f"--ref-audio={voice_sample_path}")
        rc, _, stderr_b, reason = await _run_subprocess_cancellable(
            cmd_neural, timeout_sec=25.0, cancel_event=cancel_event
        )
        if reason is None:
            out_ok = await asyncio.to_thread(
                lambda: out_wav.is_file() and out_wav.stat().st_size > 400
            )
            if rc == 0 and out_ok:
                return True
        _log_tts_subprocess_failure(offline_engine, rc, stderr_b, reason)

    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak_bin:
        return False

    style_low = (voice_style or "").lower()
    is_high_pitch = "feminine" in style_low or "female" in style_low or "whisper" in style_low
    pitch = "65" if is_high_pitch else "35"
    speed = "135" if "whisper" in style_low else "155"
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
    rc, _, stderr_b, reason = await _run_subprocess_cancellable(
        cmd, timeout_sec=8.0, cancel_event=cancel_event
    )
    if reason is None:
        out_wav_ok = await asyncio.to_thread(
            lambda: out_wav.is_file() and out_wav.stat().st_size > 200
        )
        if rc == 0 and out_wav_ok:
            return True
    _log_tts_subprocess_failure("espeak", rc, stderr_b, reason)
    return False


async def weave_audio_into_video_segment(
    video_path: Path,
    prompt_text: str,
    duration_sec: float = 10.0,
    *,
    cancel_event: asyncio.Event | None = None,
    voice_style_override: str | None = None,
    voice_sample_path: Path | None = None,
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
        effective_style = voice_style_override or "feminine_soft"
        if dialogues:
            full_line = " ... ".join(d["text"] for d in dialogues)
            voice_tag = _VOICE_TAG_RE.search(prompt_text or "")
            explicit_voice = voice_tag.group("style").strip() if voice_tag else None
            effective_style = (
                explicit_voice
                or voice_style_override
                or dialogues[0].get("voiceStyle", "feminine_soft")
            )
            tts_kwargs: dict[str, Any] = {}
            if voice_sample_path is not None:
                tts_kwargs["voice_sample_path"] = voice_sample_path
            if cancel_event is not None:
                tts_kwargs["cancel_event"] = cancel_event
            tts_ok = await _try_external_tts(full_line, effective_style, wav_path, **tts_kwargs)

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
                24000,
                effective_style,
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
