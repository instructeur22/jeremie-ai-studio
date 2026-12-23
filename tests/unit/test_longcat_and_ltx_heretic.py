"""Tests unitaires pour LTX-2.5 Heretic et LongCat-Avatar-1.5 (2 orateurs)."""

from __future__ import annotations

import asyncio
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

import app.local_worker.catalog as catalog
import app.local_worker.comfyui_runner as comfyui_runner
import app.local_worker.lipsync_runner as lipsync_runner
import app.services.lipsync_dubber as lipsync_dubber
import app.services.longcat_avatar as longcat_avatar
from app.api.routes_generation import WorkloadEstimateRequest, estimate_workload
from app.local_worker.schemas import InferRequest
from app.models.domain import GenerationParameters
from app.services.media_refs import resolve_media_ref
from app.storage.json_store import JSONDocumentStore


def _touch(path: Path, data: bytes = b"stub") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_ltx25_heretic_encoder_and_domain_validation() -> None:
    assert (
        comfyui_runner._ltx25_text_encoder_for_model("LTX-2.5-HERETIC")
        == "gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors"
    )
    assert comfyui_runner._ltx25_text_encoder_for_model("ltx-2.5") is None

    params = GenerationParameters(
        characterVoiceStyles=["masculine_deep", "feminine_soft"],
        characterVoiceSamplePaths=["/api/uploads/a.wav", ""],
    )
    assert params.characterVoiceStyles == ["masculine_deep", "feminine_soft"]
    with pytest.raises(ValidationError):
        GenerationParameters(characterVoiceStyles=["valid", "bad voice!"])
    with pytest.raises(ValidationError):
        GenerationParameters(characterVoiceSamplePaths=["../secret.wav"])
    with pytest.raises(ValidationError):
        GenerationParameters(characterVoiceSamplePaths=["/api/uploads/evil.exe"])


def test_resolve_media_ref_blocks_traversal(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    secret = tmp_path / "secret.wav"
    secret.write_bytes(b"SECRET")
    ok = uploads / "voice.wav"
    ok.write_bytes(b"OK")
    assert resolve_media_ref("/api/uploads/voice.wav", [], uploads) == str(ok.resolve())
    # Traversal must not resolve to secret.wav
    assert resolve_media_ref("/api/uploads/../secret.wav", [], uploads) != str(secret.resolve())


@pytest.mark.anyio
async def test_resolve_video_backend_ltx_heretic_and_i2v_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_resolve_minimax_h3_weights", lambda: None)
    monkeypatch.setattr(comfyui_runner, "_is_ltx25_heretic_ready", lambda: True)
    wan, ltx, _h3 = await comfyui_runner._resolve_video_backend(
        "ltx-2.5-heretic", route_label="vidéo"
    )
    assert wan is False and ltx is True

    monkeypatch.setattr(comfyui_runner, "_is_ltx25_heretic_ready", lambda: False)
    with pytest.raises(RuntimeError, match="Heretic"):
        await comfyui_runner._resolve_video_backend("ltx-2.5-heretic", route_label="vidéo")

    # I2V workflow resolution prefers LTX25_I2V_Heretic_api.json when present
    her_i2v = tmp_path / "_setup/LTX25_I2V_Heretic_api.json"
    std_i2v = tmp_path / "_setup/LTX25_I2V_api.json"
    assert comfyui_runner._resolve_ltx25_i2v_path(tmp_path, "ltx-2.5-heretic") == std_i2v
    _touch(her_i2v, b"{}")
    assert comfyui_runner._resolve_ltx25_i2v_path(tmp_path, "ltx-2.5-heretic") == her_i2v

    # _is_ltx25_heretic_ready requires LTX25_T2V_api.json AND an I2V workflow
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", tmp_path)
    for rel in (
        "models/diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf",
        "models/text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors",
        "models/vae/ltx-2.5-video-vae-bf16.safetensors",
        "models/vae/ltx-2.5-audio-vae-bf16.safetensors",
        "models/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors",
    ):
        _touch(tmp_path / rel)
    assert catalog._is_ltx25_heretic_ready() is False
    _touch(tmp_path / "_setup/LTX25_T2V_api.json", b"{}")
    assert catalog._is_ltx25_heretic_ready() is True


def test_resolve_longcat_dimensions_caps_and_masks(tmp_path: Path) -> None:
    assert longcat_avatar.resolve_longcat_dimensions(704, 1280) == (480, 832)
    assert longcat_avatar.resolve_longcat_dimensions(1280, 704) == (832, 480)
    assert longcat_avatar.resolve_longcat_dimensions(1024, 1024) == (640, 640)

    assert longcat_avatar._compute_two_speaker_caps(1.5, 6.0, 7.84) == (1.5, 6.0)
    c1, c2 = longcat_avatar._compute_two_speaker_caps(6.0, 6.0, 7.84)
    assert pytest.approx(c1 + c2, abs=0.01) == 7.84
    c1_asym, c2_asym = longcat_avatar._compute_two_speaker_caps(2.0, 9.0, 7.84)
    assert c1_asym == 2.0 and pytest.approx(c2_asym, abs=0.01) == 5.84

    left_p = tmp_path / "m/l.png"
    right_p = tmp_path / "m2/r.png"
    longcat_avatar.create_speaker_split_masks(100, 60, left_p, right_p, split_ratio=0.4)

    def _read_rgb_png_row(path: Path) -> tuple[int, int, bytes]:
        raw = path.read_bytes()
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        pos = 8
        width = height = 0
        idat = bytearray()
        while pos < len(raw):
            length = struct.unpack(">I", raw[pos : pos + 4])[0]
            ctype = raw[pos + 4 : pos + 8]
            data = raw[pos + 8 : pos + 8 + length]
            if ctype == b"IHDR":
                width, height = struct.unpack(">II", data[:8])
            elif ctype == b"IDAT":
                idat.extend(data)
            pos += 12 + length
        decompressed = zlib.decompress(bytes(idat))
        stride = 1 + width * 3
        row30 = decompressed[30 * stride + 1 : 31 * stride]
        return width, height, row30

    wl, hl, row_l = _read_rgb_png_row(left_p)
    wr, hr, row_r = _read_rgb_png_row(right_p)
    assert (wl, hl) == (100, 60) and (wr, hr) == (100, 60)
    assert row_l[10 * 3 : 11 * 3] == b"\xff\xff\xff"
    assert row_l[50 * 3 : 51 * 3] == b"\x00\x00\x00"
    assert row_r[10 * 3 : 11 * 3] == b"\x00\x00\x00"
    assert row_r[50 * 3 : 51 * 3] == b"\xff\xff\xff"


@pytest.mark.anyio
async def test_prepare_longcat_vocals_positional_and_filtered_dialogues(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    a1 = tmp_path / "a1.wav"
    a2 = tmp_path / "a2.wav"
    _touch(a1, b"wav1")
    _touch(a2, b"wav2")

    async def _passthrough(p: Path, _tmp: Path, _cap: float, cancel_event: Any = None) -> Path:
        return p

    async def _fake_probe(
        _p: Path, timeout_sec: float = 10.0, cancel_event: Any = None
    ) -> dict[str, Any]:
        return {"duration": 2.0}

    monkeypatch.setattr(longcat_avatar, "probe_video_info", _fake_probe)

    # Gap at speaker 1 with speaker 2 populated must fail instead of shifting right->left
    with pytest.raises(ValueError, match="Voix 1"):
        await longcat_avatar.prepare_longcat_vocals(
            tmp_dir=tmp_path,
            prompt_text="",
            audio_sources=[None, a2],
            dialogues=[],
            duration_sec=5.0,
            require_neural=True,
            voice_styles=None,
            voice_sample_paths=None,
            trim_fn=_passthrough,
        )

    paths, origin = await longcat_avatar.prepare_longcat_vocals(
        tmp_dir=tmp_path,
        prompt_text="",
        audio_sources=[a1, a2],
        dialogues=[],
        duration_sec=5.0,
        require_neural=True,
        voice_styles=None,
        voice_sample_paths=None,
        trim_fn=_passthrough,
    )
    assert paths == [a1, a2] and origin == "uploaded"

    seen_voices: list[tuple[str, str]] = []

    async def _fake_tts(
        text: str,
        style: str,
        out_wav: Path,
        voice_sample_path: Any = None,
        cancel_event: Any = None,
    ) -> bool:
        seen_voices.append((text, style))
        out_wav.write_bytes(b"RIFF")
        return True

    monkeypatch.setattr(longcat_avatar, "_try_external_tts", _fake_tts)
    tts_paths, tts_origin = await longcat_avatar.prepare_longcat_vocals(
        tmp_dir=tmp_path,
        prompt_text='@A "Bonjour" @B "Salut"',
        audio_sources=[],
        dialogues=[
            {"text": "   ", "voiceStyle": "wrong_empty"},
            {"text": "Bonjour", "voiceStyle": "feminine_soft"},
            {"text": "Salut", "voiceStyle": "masculine_deep"},
        ],
        duration_sec=5.0,
        require_neural=True,
        voice_styles=["", "masculine_aristocrat"],
        voice_sample_paths=[None, None],
        trim_fn=_passthrough,
    )
    assert len(tts_paths) == 2 and tts_origin == "tts"
    assert seen_voices == [
        ("Bonjour", "feminine_soft"),
        ("Salut", "masculine_aristocrat"),
    ]


@pytest.mark.anyio
async def test_try_comfyui_longcat_avatar_multi_and_poll_retry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    comfy = tmp_path / "ComfyUI"
    rel_files = [
        "_setup/LongCatAvatar15_Multi_api.json",
        "models/diffusion_models/LongCat-Avatar-15_comfy-Q4_K_M.gguf",
        "models/loras/longcat-avatar-1.5-dmd_lora_comfy.safetensors",
        "models/audio_encoders/whisper-large-v3.safetensors",
        "models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "models/vae/wan_2.1_vae.safetensors",
    ]
    for rel in rel_files:
        _touch(comfy / rel)
    wf = {
        k: {"inputs": {}}
        for k in ("1", "7", "8", "10", "11", "12", "14", "16", "20", "21", "22", "31")
    }
    (comfy / "_setup/LongCatAvatar15_Multi_api.json").write_text(json.dumps(wf), encoding="utf-8")

    monkeypatch.setattr(longcat_avatar, "_resolve_comfy_dir", lambda: comfy)

    async def _fake_probe(
        _p: Path, timeout_sec: float = 10.0, cancel_event: Any = None
    ) -> dict[str, Any]:
        return {"width": 704, "height": 1280, "duration": 2.0}

    monkeypatch.setattr(longcat_avatar, "probe_video_info", _fake_probe)

    submitted: list[dict[str, Any]] = []
    history_calls = {"n": 0}
    progress_events: list[tuple[int, str]] = []

    class _FakeResp:
        def __init__(self, code: int, payload: dict[str, Any]) -> None:
            self.status_code = code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict[str, Any]:
            return self._payload

    class _FakeClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def get(self, url: str, **_kw: Any) -> _FakeResp:
            if url.endswith("/system_stats"):
                return _FakeResp(200, {})
            if "/history/" in url:
                history_calls["n"] += 1
                if history_calls["n"] == 1:
                    raise httpx.ReadTimeout("transient")
                return _FakeResp(200, {"pid1": {"status": {"status_str": "success"}}})
            return _FakeResp(404, {})

        async def post(self, url: str, json: dict[str, Any] | None = None, **_kw: Any) -> _FakeResp:
            if url.endswith("/prompt") and json is not None:
                submitted.append(json["prompt"])
                pref = json["prompt"]["16"]["inputs"]["filename_prefix"]
                _touch(comfy / "output" / f"{pref}_00001-audio.mp4", b"MP4DATA")
                return _FakeResp(200, {"prompt_id": "pid1"})
            return _FakeResp(200, {})

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    monkeypatch.setattr(asyncio, "sleep", lambda _s: _noop())

    src = tmp_path / "two.png"
    _touch(src, b"PNG")
    v1 = tmp_path / "v1.wav"
    v2 = tmp_path / "v2.wav"
    _touch(v1, b"W1")
    _touch(v2, b"W2")
    out = tmp_path / "out.mp4"

    ok = await longcat_avatar.try_comfyui_longcat_avatar(
        src,
        [v1, v2],
        out,
        "Test dialogue",
        5.0,
        on_progress=lambda p, s: progress_events.append((p, s)),
    )
    assert ok is True
    assert out.read_bytes() == b"MP4DATA"
    assert history_calls["n"] == 2
    assert len(submitted) == 1
    assert submitted[0]["11"]["inputs"]["multi_audio_type"] == "add"
    assert submitted[0]["12"]["inputs"]["num_frames"] == 105
    assert list((comfy / "input").iterdir()) == []


async def _noop() -> None:
    return None


@pytest.mark.anyio
async def test_render_portrait_lipsync_prefers_longcat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    src = tmp_path / "img.png"
    _touch(src, b"PNG")
    v1 = tmp_path / "v1.wav"
    v2 = tmp_path / "v2.wav"
    _touch(v1, b"W1")
    _touch(v2, b"W2")
    out = tmp_path / "out.mp4"

    async def _fake_ready(*, is_multi: bool = True) -> bool:
        assert is_multi is True
        return True

    async def _fake_lc(
        *,
        source_image: Path,
        vocal_paths: list[Path],
        output_video: Path,
        prompt_text: str,
        duration_sec: float,
        cancel_event: Any = None,
        on_progress: Any = None,
    ) -> bool:
        assert source_image == src and len(vocal_paths) == 2
        output_video.write_bytes(b"MP4")
        return True

    async def _fake_trim(p: Path, out_dir: Path, _cap: float, cancel_event: Any = None) -> Path:
        assert out_dir.is_dir()
        return p

    async def _fake_probe(
        _p: Path, timeout_sec: float = 10.0, cancel_event: Any = None
    ) -> dict[str, Any]:
        return {"duration": 2.0}

    monkeypatch.setattr(longcat_avatar, "is_longcat_ready_and_reachable", _fake_ready)
    monkeypatch.setattr(longcat_avatar, "try_comfyui_longcat_avatar", _fake_lc)
    monkeypatch.setattr(longcat_avatar, "probe_video_info", _fake_probe)
    monkeypatch.setattr(lipsync_dubber, "_trim_vocal_to_video_duration", _fake_trim)
    monkeypatch.setattr(lipsync_dubber, "probe_video_duration", lambda *_a, **_kw: _ret_float(4.0))
    res = await lipsync_dubber.render_portrait_lipsync_video(
        src,
        out,
        "Dialogue",
        audio_sources=[v1, v2],
        prefer_longcat_avatar=True,
        require_neural=True,
    )
    assert res["engine"] == "longcat-avatar-1.5"
    assert res["speakersCount"] == 2
    assert res["audioSource"] == "uploaded"

    # Unreachable ComfyUI fails before TTS
    monkeypatch.setattr(
        longcat_avatar,
        "is_longcat_ready_and_reachable",
        lambda **_kw: _ret_bool(False),
    )
    with pytest.raises(RuntimeError, match="LongCat-Avatar-1.5"):
        await lipsync_dubber.render_portrait_lipsync_video(
            src,
            out,
            "Dialogue",
            audio_sources=[v1, v2],
            prefer_longcat_avatar=True,
            require_neural=True,
        )


@pytest.mark.anyio
async def test_lipsync_runner_rejects_video_and_missing_audio_slot(tmp_path: Path) -> None:
    vid = tmp_path / "clip.mp4"
    _touch(vid, b"MP4")
    img = tmp_path / "two.png"
    _touch(img, b"PNG")
    tasks: dict[str, dict[str, Any]] = {"t1": {"status": "pending"}}

    async def _comfy_ok() -> bool:
        return True

    async def _no_infer(*_a: Any, **_kw: Any) -> None:
        return None

    with pytest.raises(ValueError, match="image fixe"):
        await lipsync_runner.execute_lipsync_infer(
            task_id="t1",
            payload=InferRequest(
                modelId="longcat-avatar-1.5",
                type="lip_sync",
                prompt="hi",
                references={"videoRefs": [str(vid)]},
            ),
            file_path=tmp_path / "out.mp4",
            cancel_event=asyncio.Event(),
            output_dir=tmp_path,
            tasks=tasks,
            sim_mode=False,
            is_comfyui_available=_comfy_ok,
            execute_comfyui_infer=_no_infer,
        )

    with pytest.raises(FileNotFoundError, match="orateur 2"):
        await lipsync_runner.execute_lipsync_infer(
            task_id="t1",
            payload=InferRequest(
                modelId="longcat-avatar-1.5",
                type="lip_sync",
                prompt="hi",
                references={"imageRefs": [str(img)], "audioRefs": ["", str(tmp_path / "miss.wav")]},
            ),
            file_path=tmp_path / "out.mp4",
            cancel_event=asyncio.Event(),
            output_dir=tmp_path,
            tasks=tasks,
            sim_mode=False,
            is_comfyui_available=_comfy_ok,
            execute_comfyui_infer=_no_infer,
        )


async def _ret_float(v: float) -> float:
    return v


async def _ret_bool(v: bool) -> bool:
    return v


@pytest.mark.anyio
async def test_estimate_workload_new_models(tmp_path: Path) -> None:
    store = JSONDocumentStore(data_dir=tmp_path)
    est_her = await estimate_workload(
        WorkloadEstimateRequest(
            modelId="ltx-2.5-heretic", type="video", duration="5s", resolution="720p"
        ),
        store=store,
    )
    assert est_her["estimatedVramGb"] == 14.6

    est_lc = await estimate_workload(
        WorkloadEstimateRequest(
            modelId="longcat-avatar-1.5", type="lip_sync", duration="5s", resolution="720p"
        ),
        store=store,
    )
    assert est_lc["estimatedSecondsGpu"] == 500
    assert est_lc["estimatedVramGb"] == 10.8


def test_resolve_ordered_voice_ids_edge_cases() -> None:
    from app.services.task_orchestrator import _resolve_ordered_voice_ids

    chars = {
        "c_alice": {"id": "c_alice", "triggerToken": "@Alice", "name": "Alice"},
        "c_bob": {"id": "c_bob", "triggerToken": "@Bob", "name": "Bob"},
        "c_blank": {"id": "c_blank", "triggerToken": "@Ghost", "name": "   "},
    }
    # Swapped intro vs speaking order + 1-char quote ignored
    res = _resolve_ordered_voice_ids(
        '@Alice and @Bob sit. "?" @Bob says "Hello there" @Alice says "Hi back"',
        ["c_alice", "c_bob", "c_blank"],
        chars,
    )
    assert res == ["c_bob", "c_alice"]

    # Quote appearing before any @mention keeps positional slot ""
    res_leading = _resolve_ordered_voice_ids(
        '"Opening line" then @Bob replies "Second line"',
        ["c_alice", "c_bob"],
        chars,
    )
    assert res_leading == ["", "c_bob"]

    # Blank character name never matches stray '@' token
    res_blank = _resolve_ordered_voice_ids(
        '@stray says "First" then @Alice says "Second"',
        ["c_blank", "c_alice"],
        chars,
    )
    assert res_blank == ["", "c_alice"]
