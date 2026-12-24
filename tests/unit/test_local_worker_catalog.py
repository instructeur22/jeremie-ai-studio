"""Tests unitaires dédiés à app/local_worker/catalog.py."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import app.local_worker.catalog as catalog
import app.local_worker.server as worker_server


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"stub")


def test_current_comfyui_and_httpx_overrides(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Honore un monkeypatch posé soit sur catalog, soit sur worker_server, soit aucun."""
    default_dir = catalog._DEFAULT_COMFYUI_DIR
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", default_dir)
    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", default_dir)
    assert catalog._current_comfyui_dir() == default_dir

    custom_a = tmp_path / "via_server"
    monkeypatch.setattr(worker_server, "_COMFYUI_DIR", custom_a)
    assert catalog._current_comfyui_dir() == custom_a

    custom_b = tmp_path / "via_catalog"
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", custom_b)
    assert catalog._current_comfyui_dir() == custom_b

    assert catalog._current_httpx() is catalog._DEFAULT_HTTPX
    sentinel_server = object()
    monkeypatch.setattr(worker_server, "httpx", sentinel_server)
    assert catalog._current_httpx() is sentinel_server

    sentinel_catalog = object()
    monkeypatch.setattr(catalog, "httpx", sentinel_catalog)
    assert catalog._current_httpx() is sentinel_catalog

    monkeypatch.setattr(catalog, "_COMFYUI_DIR", default_dir)
    monkeypatch.setattr(catalog, "httpx", catalog._DEFAULT_HTTPX)
    monkeypatch.delitem(catalog.sys.modules, "app.local_worker.server", raising=False)
    assert catalog._current_comfyui_dir() == default_dir
    assert catalog._current_httpx() is catalog._DEFAULT_HTTPX


@pytest.mark.anyio
async def test_get_bionic_endpoint_success_gateway_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Couvre la découverte Bionic sur loopback, passerelle par défaut et échec réseau."""
    monkeypatch.setattr(catalog.shutil, "which", lambda _cmd: "/usr/sbin/ip")
    monkeypatch.setattr(
        catalog.subprocess,
        "check_output",
        lambda *_args, **_kw: "default via 192.168.1.254 dev eth0\n",
    )

    calls: list[str] = []

    class _Resp:
        def __init__(self, code: int, payload: dict[str, Any]) -> None:
            self.status_code = code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    class _ClientGatewayHit:
        def __init__(self, **_kw: Any) -> None:
            pass

        async def __aenter__(self) -> _ClientGatewayHit:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def get(self, url: str) -> _Resp:
            calls.append(url)
            if "127.0.0.1" in url:
                raise OSError("down")
            return _Resp(200, {"data": [{"id": "qwen4"}]})

    monkeypatch.setattr(catalog.httpx, "AsyncClient", _ClientGatewayHit)
    base, models = await catalog._get_bionic_endpoint()
    assert base == "http://192.168.1.254:1235/v1"
    assert models == ["qwen4"]
    assert any("192.168.1.254:1235" in u for u in calls)

    class _ClientLoopbackNullFallsBack(_ClientGatewayHit):
        async def get(self, url: str) -> _Resp:
            if "127.0.0.1" in url:
                return _Resp(200, {"data": None})
            return _Resp(200, {"data": [{"id": "qwen4"}]})

    monkeypatch.setattr(catalog.httpx, "AsyncClient", _ClientLoopbackNullFallsBack)
    assert await catalog._get_bionic_endpoint() == ("http://192.168.1.254:1235/v1", ["qwen4"])

    class _ClientMixedMalformedFallsBack(_ClientGatewayHit):
        async def get(self, url: str) -> _Resp:
            if "127.0.0.1" in url:
                return _Resp(200, {"data": [{"id": "qwen4"}, {"no_id": True}]})
            return _Resp(200, {"data": [{"id": "qwen4"}]})

    monkeypatch.setattr(catalog.httpx, "AsyncClient", _ClientMixedMalformedFallsBack)
    assert await catalog._get_bionic_endpoint() == ("http://192.168.1.254:1235/v1", ["qwen4"])

    class _ClientAllDown(_ClientGatewayHit):
        async def get(self, url: str) -> _Resp:
            return _Resp(503, {})

    monkeypatch.setattr(catalog.httpx, "AsyncClient", _ClientAllDown)
    assert await catalog._get_bionic_endpoint() == (None, [])


def test_resolve_bionic_model_target_all_branches() -> None:
    """Valide toutes les correspondances et replis de résolution Bionic."""
    assert catalog._resolve_bionic_model_target("any", []) == "any"
    assert catalog._resolve_bionic_model_target("exact-id", ["whisper", "exact-id"]) == "exact-id"
    assert (
        catalog._resolve_bionic_model_target("qwen3-30b-abliterated", ["whisper", "my-30b-chat"])
        == "my-30b-chat"
    )
    assert (
        catalog._resolve_bionic_model_target("qwen3.8-27b-turbo", ["whisper", "qwen-27b-chat"])
        == "qwen-27b-chat"
    )
    assert (
        catalog._resolve_bionic_model_target("unknown", ["whisper", "qwen3.5-instruct"])
        == "qwen3.5-instruct"
    )
    assert (
        catalog._resolve_bionic_model_target("unknown", ["whisper", "custom-llm"])
        == "custom-llm"
    )


def test_resolve_minimax_and_seedvr2_variants(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Teste MiniMax H3 INT4/INT8 et SeedVR2 7B/3B sans poids système."""
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", tmp_path)
    assert catalog._resolve_minimax_h3_weights() is None
    assert catalog._resolve_seedvr2_unet("seedvr2-upscale") is None

    _touch(tmp_path / "_setup/MiniMax_H3_T2V_Heretic_api.json")
    assert catalog._resolve_minimax_h3_weights() is None

    _touch(tmp_path / "models/vae/minimax_h3_video_vae_int8_convrot.safetensors")
    _touch(tmp_path / "models/vae/minimax_h3_audio_vae_fp32.safetensors")
    assert catalog._resolve_minimax_h3_weights() is None

    _touch(tmp_path / "models/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors")
    _touch(
        tmp_path
        / "models/text_encoders/H3/qwen3vl_32b_h3_ultra_uncensored_heretic_int8_convrot.safetensors"
    )
    res_int8 = catalog._resolve_minimax_h3_weights()
    assert res_int8 is not None and res_int8[2] is False

    _touch(tmp_path / "models/diffusion_models/minimax_h3_fl2va_pruned_int4_convrot.safetensors")
    _touch(tmp_path / "models/text_encoders/H3/qwen3vl_32b_minimax_h3_int4_convrot.safetensors")
    res_int4 = catalog._resolve_minimax_h3_weights()
    assert res_int4 is not None and res_int4[2] is True

    _touch(tmp_path / "_setup/SeedVR2_Video_Upscale_api.json")
    assert catalog._resolve_seedvr2_unet("seedvr2-7b") is None
    _touch(tmp_path / "models/vae/ema_vae_fp16.safetensors")
    _touch(tmp_path / "models/diffusion_models/seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors")
    _touch(tmp_path / "models/diffusion_models/seedvr2_7b_sharp_int8_convrot.safetensors")
    assert (
        catalog._resolve_seedvr2_unet("seedvr2-7b-sharp")
        == "seedvr2_7b_sharp_int8_convrot.safetensors"
    )
    assert (
        catalog._resolve_seedvr2_unet("seedvr2-upscale")
        == "seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors"
    )


def test_discover_local_models_full_populated_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Vérifie toutes les branches de détection dans _discover_local_models."""
    comfy = tmp_path / "ComfyUI"
    fake_home = tmp_path / "home"
    lmstudio = tmp_path / "lmstudio"
    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy)
    monkeypatch.setattr(catalog, "_LMSTUDIO_DIR", lmstudio)
    monkeypatch.setattr(catalog.Path, "home", classmethod(lambda _cls: fake_home))

    rel_files = [
        "_setup/LTX25_T2V_api.json",
        "_setup/LTX25_I2V_Heretic_api.json",
        "models/diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf",
        "models/text_encoders/gemma4_12b_ltx25-int8.safetensors",
        "models/text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors",
        "models/vae/ltx-2.5-video-vae-bf16.safetensors",
        "models/vae/ltx-2.5-audio-vae-bf16.safetensors",
        "models/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors",
        "_setup/LongCatAvatar15_Multi_api.json",
        "_setup/LongCatAvatar15_Single_api.json",
        "models/diffusion_models/LongCat-Avatar-15_comfy-Q4_K_M.gguf",
        "models/loras/longcat-avatar-1.5-dmd_lora_comfy.safetensors",
        "models/audio_encoders/whisper-large-v3.safetensors",
        "_setup/MiniMax_H3_T2V_Heretic_api.json",
        "models/vae/minimax_h3_video_vae_int8_convrot.safetensors",
        "models/vae/minimax_h3_audio_vae_fp32.safetensors",
        "models/diffusion_models/minimax_h3_fl2va_pruned_int4_convrot.safetensors",
        "models/text_encoders/H3/qwen3vl_32b_minimax_h3_int4_convrot.safetensors",
        "_setup/Wan22_I2V_LightX2V_api.json",
        "models/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
        "models/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
        "_setup/ZImageTurbo_api.json",
        "models/diffusion_models/z_image_turbo_int8_convrot.safetensors",
        "models/text_encoders/qwen_3_4b_fp8_mixed.safetensors",
        "models/vae/ae.safetensors",
        "_setup/Flux2Klein9B_api.json",
        "models/diffusion_models/flux-2-klein-9b-Q8_0.gguf",
        "models/text_encoders/qwen_3_8b_fp8mixed.safetensors",
        "models/vae/full_encoder_small_decoder.safetensors",
        "_setup/QwenImage21_api.json",
        "models/diffusion_models/qwen_image_2.1_int8_convrot.safetensors",
        "models/text_encoders/qwen3vl_8b_fp8_heretic.safetensors",
        "models/vae/qwen_image_2.1_vae_bf16.safetensors",
        "_setup/noctq/NoctQ_V4_api.json",
        "models/diffusion_models/NoctQ_V4_int8_convrot.safetensors",
        "models/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors",
        "_setup/FlashVSR_Upscale_api.json",
        "models/FlashVSR/FlashVSR1_1.safetensors",
        "models/FlashVSR/LQ_proj_in.safetensors",
        "models/FlashVSR/TCDecoder.safetensors",
        "models/diffusion_models/seedvr2_7b_sharp_int8_convrot.safetensors",
        "models/diffusion_models/seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors",
        "models/vae/ema_vae_fp16.safetensors",
        "models/upscale_models/4x-UltraSharpV2.safetensors",
        "_setup/Wan22_S2V_api.json",
        "models/diffusion_models/Wan2.2-S2V-14B-Q4_K_M.gguf",
        "models/audio_encoders/wav2vec2_large_english_fp16.safetensors",
        "models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "models/vae/wan_2.1_vae.safetensors",
        "models/model_patches/wan2.1_infiniteTalk_single_fp16.safetensors",
        "models/audio_encoders/wav2vec2-chinese-base_fp16.safetensors",
        "_setup/AceStep15_api.json",
        "models/diffusion_models/acestep_v1.5_turbo.safetensors",
        "models/text_encoders/qwen_0.6b_ace15.safetensors",
        "models/text_encoders/qwen_1.7b_ace15.safetensors",
        "models/vae/ace_1.5_vae.safetensors",
    ]
    for rel in rel_files:
        _touch(comfy / rel)
    (fake_home / "tools/LatentSync").mkdir(parents=True, exist_ok=True)

    _touch(lmstudio / "tanarchy/Qwen4-35B-A3B-Uncensored-GSQ-RCO-GGUF/m-00001-of-00002.gguf")
    _touch(lmstudio / "tanarchy/Qwen4-35B-A3B-Uncensored-GSQ-RCO-GGUF/m-00002-of-00002.gguf")
    _touch(lmstudio / "mradermacher/Qwen3-30B-A3B-abliterated-GGUF/m.gguf")
    _touch(
        lmstudio
        / "DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP-GGUF"
        / "Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-plusIQ-TOOLS-NEO-MAX-MTP-Q6_K.gguf"
    )
    _touch(
        lmstudio
        / "DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-"
        "NEO-CODER-MAX-MTP-GGUF"
        / "Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-IQ3_M.gguf"
    )

    discovered = catalog._discover_local_models()
    found_ids = {m["id"] for m in discovered}
    expected_ids = {
        "ltx-2.5",
        "ltx-2.5-heretic",
        "longcat-avatar-1.5",
        "minimax-h3",
        "wan-2.2-i2v",
        "z-image-turbo",
        "flux-2-klein-9b",
        "qwen-image-2.1-heretic",
        "noctq-v4",
        "flux-kontext-dev",
        "qwen4-35b-a3b",
        "qwen3-30b-a3b-heretic",
        "qwen3.5-9b-defiant-fable",
        "qwen3.8-27b-turbo-fusion",
        "flashvsr-upscale",
        "seedvr2-7b-sharp",
        "seedvr2-upscale",
        "ultrasharp-v2",
        "latentsync",
        "wan2.2-s2v",
        "infinitetalk",
        "acestep-1.5",
    }
    assert expected_ids.issubset(found_ids)
    qw_spec = next(m for m in discovered if m["id"] == "qwen-image-2.1-heretic")
    assert qw_spec["capabilities"]["supportsImageRef"] is True
    assert qw_spec["capabilities"]["maxImageRefs"] == 4
    assert qw_spec["capabilities"]["supportsNegativePrompt"] is True
    lc_spec = next(m for m in discovered if m["id"] == "longcat-avatar-1.5")
    assert lc_spec["capabilities"]["maxAudioRefs"] == 2
    assert lc_spec["capabilities"]["maxVideoRefs"] == 0
    assert lc_spec["capabilities"]["supportsVideoRef"] is False
