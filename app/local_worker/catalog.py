"""Catalogue de modèles et détection des poids locaux (app/local_worker/catalog.py).

Détecte dynamiquement les modèles SOTA installés sur la station locale
(ComfyUI, LatentSync, LM Studio / Bionic) et expose leurs capacités.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_COMFYUI_DIR = Path(os.environ.get("COMFYUI_DIR") or (Path.home() / "ComfyUI"))
_LMSTUDIO_DIR = Path(os.environ.get("LMSTUDIO_MODELS_DIR") or "/mnt/c/Users/HP/.lmstudio/models")
_DEFAULT_COMFYUI_DIR = _COMFYUI_DIR
_DEFAULT_HTTPX = httpx


def _current_comfyui_dir() -> Path:
    """Retourne le dossier ComfyUI actif en respectant les overrides de tests."""
    if _COMFYUI_DIR != _DEFAULT_COMFYUI_DIR:
        return Path(_COMFYUI_DIR)
    mod = sys.modules.get("app.local_worker.server")
    if mod is not None and hasattr(mod, "_COMFYUI_DIR"):
        cand = Path(mod._COMFYUI_DIR)
        if cand != _DEFAULT_COMFYUI_DIR:
            return cand
    return Path(_COMFYUI_DIR)


def _current_httpx() -> Any:
    """Retourne le module httpx actif en respectant les monkeypatches de tests."""
    if httpx is not _DEFAULT_HTTPX:
        return httpx
    mod = sys.modules.get("app.local_worker.server")
    if mod is not None and hasattr(mod, "httpx") and mod.httpx is not _DEFAULT_HTTPX:
        return mod.httpx
    return httpx


def _model_spec(
    mid: str,
    name: str,
    mtype: str,
    ratios: list[str],
    res: list[str],
    dur: list[str],
    neg: bool = False,
    seed: bool = False,
    img_ref: bool = False,
    max_refs: int = 0,
    badge: str | None = None,
    description: str | None = None,
    supports_first_frame: bool = True,
    supports_last_frame: bool = True,
    fps: list[str] | None = None,
    max_audio_refs: int | None = None,
    supports_video_ref: bool | None = None,
) -> dict[str, Any]:
    """Construit la spécification et les capacités déclaratives d'un modèle."""
    is_ls = mtype in ("lipsync", "lip_sync")
    resolved_audio_refs = (
        max_audio_refs if max_audio_refs is not None else (1 if is_ls else 0)
    )
    resolved_video_support = (
        supports_video_ref if supports_video_ref is not None else is_ls
    )
    capabilities: dict[str, Any] = {
        "aspectRatios": ratios,
        "resolutions": res,
        "durations": dur,
        "supportsNegativePrompt": neg,
        "supportsSeed": seed,
        "supportsImageRef": True if is_ls else img_ref,
        "maxImageRefs": 1 if is_ls else max_refs,
        "supportsVideoRef": resolved_video_support,
        "maxVideoRefs": 1 if resolved_video_support else 0,
        "supportsAudio": is_ls,
        "maxAudioRefs": resolved_audio_refs,
        "supportsFirstFrame": supports_first_frame
        if mtype in ("video", "lipsync", "lip_sync")
        else False,
        "supportsLastFrame": supports_last_frame
        if mtype in ("video", "lipsync", "lip_sync")
        else False,
    }
    if fps:
        capabilities["fps"] = fps
    spec: dict[str, Any] = {
        "id": mid,
        "name": name,
        "type": mtype,
        "capabilities": capabilities,
    }
    if badge:
        spec["badge"] = badge
    if description:
        spec["description"] = description
    return spec


async def _get_bionic_endpoint() -> tuple[str | None, list[str]]:
    """Détecte l'URL de base et les modèles servis localement par Bionic (LM Studio)."""
    candidates = ["http://127.0.0.1:1235/v1"]
    ip_bin = shutil.which("ip")
    if ip_bin:
        with contextlib.suppress(Exception):

            def _get_def_route() -> str:
                return subprocess.check_output(
                    [ip_bin, "route", "show", "default"], text=True, timeout=1.0
                )

            out = await asyncio.to_thread(_get_def_route)
            parts = out.split()
            if "via" in parts:
                idx = parts.index("via")
                if idx + 1 < len(parts):
                    candidates.append(f"http://{parts[idx + 1]}:1235/v1")

    httpx_mod = _current_httpx()
    async with httpx_mod.AsyncClient(timeout=0.8) as client:
        for base in candidates:
            try:
                r = await client.get(f"{base}/models")
                if r.status_code == 200:
                    payload = r.json()
                    data = payload.get("data") if isinstance(payload, dict) else None
                    if not isinstance(data, list) or not data:
                        continue
                    models: list[str] = []
                    valid_listing = True
                    for item in data:
                        if (
                            not isinstance(item, dict)
                            or not isinstance(item.get("id"), str)
                            or not item["id"].strip()
                        ):
                            valid_listing = False
                            break
                        models.append(item["id"])
                    if valid_listing and models:
                        return base, models
            except Exception as exc:
                logger.debug("Bionic non joignable sur %s: %s", base, exc)
    return None, []


_NON_CHAT_BIONIC_TOKENS = ("whisper", "embedding", "nomic", "phonon", "bge", "rerank", "tts")


def _is_bionic_chat_model(model_name: str) -> bool:
    """Exclut les modèles STT/TTS/embedding lorsque Bionic liste ses endpoints."""
    low = (model_name or "").lower()
    return bool(low) and not any(tok in low for tok in _NON_CHAT_BIONIC_TOKENS)


def _resolve_bionic_model_target(model_name: str, available_bionic_models: list[str]) -> str:
    """Associe l'identifiant demandé dans le Studio au LLM de chat chargé dans Bionic."""
    chat_models = [m for m in available_bionic_models if _is_bionic_chat_model(m)]
    pool = chat_models or available_bionic_models
    if not pool:
        return model_name
    if model_name in pool:
        return model_name

    low = (model_name or "").lower()
    if any(k in low for k in ("qwen4", "35b", "a3b", "huihui-qwen4")):
        for m in pool:
            if "qwen4" in m.lower() or "35b" in m.lower() or "a3b" in m.lower():
                return m
    if any(k in low for k in ("3.8", "27b", "turbo", "fusion", "coder")):
        for m in pool:
            if "3.8" in m.lower() or "27b" in m.lower():
                return m
    if any(k in low for k in ("30b", "abliterated")):
        for m in pool:
            if "30b" in m.lower() or "a3b" in m.lower():
                return m
    for m in pool:
        ml = m.lower()
        if any(k in ml for k in ("qwen4", "35b", "3.8", "27b", "30b", "3.5", "defiant", "huihui")):
            return m
    return pool[0]


def _resolve_minimax_h3_weights() -> tuple[str, str, bool] | None:
    """Retourne (unet_rel, clip_rel, is_int4) pour MiniMax H3 (INT4 prioritaire sur INT8)."""
    comfy_dir = _current_comfyui_dir()
    if not (comfy_dir / "_setup/MiniMax_H3_T2V_Heretic_api.json").is_file():
        return None
    comfy_models = comfy_dir / "models"
    diff_dir = comfy_models / "diffusion_models"
    te_dir = comfy_models / "text_encoders"
    vae_dir = comfy_models / "vae"
    has_vaes = (vae_dir / "minimax_h3_video_vae_int8_convrot.safetensors").is_file() and (
        vae_dir / "minimax_h3_audio_vae_fp32.safetensors"
    ).is_file()
    if not has_vaes:
        return None

    int4_unet = "minimax_h3_fl2va_pruned_int4_convrot.safetensors"
    int4_te = "H3/qwen3vl_32b_minimax_h3_int4_convrot.safetensors"
    if (diff_dir / int4_unet).is_file() and (te_dir / int4_te).is_file():
        return int4_unet, int4_te, True

    int8_unet = "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
    int8_te = "H3/qwen3vl_32b_h3_ultra_uncensored_heretic_int8_convrot.safetensors"
    if (diff_dir / int8_unet).is_file() and (te_dir / int8_te).is_file():
        return int8_unet, int8_te, False
    return None


def _is_wan22_ready() -> bool:
    """Vérifie la présence du workflow Wan 2.2 I2V et de ses poids high/low noise."""
    comfy_dir = _current_comfyui_dir()
    return (
        (comfy_dir / "_setup/Wan22_I2V_LightX2V_api.json").is_file()
        and (
            comfy_dir
            / "models/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"
        ).is_file()
        and (
            comfy_dir
            / "models/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"
        ).is_file()
    )


def _is_zimage_turbo_ready() -> bool:
    """Vérifie la présence de Z-Image-Turbo INT8 + Qwen3-4B CLIP + VAE."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/ZImageTurbo_api.json").is_file()
        and (m / "diffusion_models/z_image_turbo_int8_convrot.safetensors").is_file()
        and (m / "text_encoders/qwen_3_4b_fp8_mixed.safetensors").is_file()
        and (m / "vae/ae.safetensors").is_file()
    )


def _is_flux2_klein_ready() -> bool:
    """Vérifie la présence de FLUX.2 [klein 9B] Q8_0 GGUF + Qwen3-8B + Small Decoder VAE."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/Flux2Klein9B_api.json").is_file()
        and (m / "diffusion_models/flux-2-klein-9b-Q8_0.gguf").is_file()
        and (m / "text_encoders/qwen_3_8b_fp8mixed.safetensors").is_file()
        and (m / "vae/full_encoder_small_decoder.safetensors").is_file()
    )


def _is_flux3_klein_heretic_ready() -> bool:
    """Vérifie la présence de FLUX.3 Klein INT8 + encodeur heretic bf16 + flux2-vae."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/FLUX3Klein_api.json").is_file()
        and (m / "diffusion_models/flux3-image-klein-int8-convrot.safetensors").is_file()
        and (m / "text_encoders/flux3-klein-te-heretic-bf16.safetensors").is_file()
        and (m / "vae/flux2-vae.safetensors").is_file()
    )


def _is_noctq_ready() -> bool:
    """Vérifie la présence du workflow NoctQ V4 et de ses poids locaux."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/noctq/NoctQ_V4_api.json").is_file()
        and (m / "diffusion_models/NoctQ_V4_int8_convrot.safetensors").is_file()
    )


def _is_ltx25_ready() -> bool:
    """Vérifie la présence de LTX-2.5 22B Distilled GGUF + Gemma4-12B + VAEs + Upscaler x2."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/LTX25_T2V_api.json").is_file()
        and (m / "diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf").is_file()
        and (m / "text_encoders/gemma4_12b_ltx25-int8.safetensors").is_file()
        and (m / "vae/ltx-2.5-video-vae-bf16.safetensors").is_file()
        and (m / "vae/ltx-2.5-audio-vae-bf16.safetensors").is_file()
        and (
            m / "latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
        ).is_file()
    )


def _is_ltx25_heretic_ready() -> bool:
    """Vérifie la présence de LTX-2.5 22B + encodeur texte Gemma4-12B Heretic ConvRot INT8."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/LTX25_T2V_api.json").is_file()
        and (
            (comfy_dir / "_setup/LTX25_I2V_Heretic_api.json").is_file()
            or (comfy_dir / "_setup/LTX25_I2V_api.json").is_file()
        )
        and (m / "diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf").is_file()
        and (
            m / "text_encoders/gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors"
        ).is_file()
        and (m / "vae/ltx-2.5-video-vae-bf16.safetensors").is_file()
        and (m / "vae/ltx-2.5-audio-vae-bf16.safetensors").is_file()
        and (
            m / "latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
        ).is_file()
    )


def _is_longcat_avatar_ready() -> bool:
    """Vérifie la présence de LongCat-Avatar-1.5 GGUF + DMD LoRA + Whisper-large-v3."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/LongCatAvatar15_Multi_api.json").is_file()
        and (comfy_dir / "_setup/LongCatAvatar15_Single_api.json").is_file()
        and (m / "diffusion_models/LongCat-Avatar-15_comfy-Q4_K_M.gguf").is_file()
        and (m / "loras/longcat-avatar-1.5-dmd_lora_comfy.safetensors").is_file()
        and (m / "audio_encoders/whisper-large-v3.safetensors").is_file()
        and (m / "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors").is_file()
        and (m / "vae/wan_2.1_vae.safetensors").is_file()
    )


def _is_flashvsr_ready() -> bool:
    """Vérifie la présence des poids FlashVSR 1.1 et du workflow associé."""
    comfy_dir = _current_comfyui_dir()
    fdir = comfy_dir / "models/FlashVSR"
    return (
        (comfy_dir / "_setup/FlashVSR_Upscale_api.json").is_file()
        and (fdir / "FlashVSR1_1.safetensors").is_file()
        and (fdir / "LQ_proj_in.safetensors").is_file()
        and (fdir / "TCDecoder.safetensors").is_file()
    )


def _resolve_seedvr2_unet(mid_up: str) -> str | None:
    """Retourne le nom du checkpoint SeedVR2 présent localement, sinon None."""
    comfy_dir = _current_comfyui_dir()
    seedvr_wf = comfy_dir / "_setup/SeedVR2_Video_Upscale_api.json"
    if not seedvr_wf.is_file():
        return None
    if not (comfy_dir / "models/vae/ema_vae_fp16.safetensors").is_file():
        return None
    diff_dir = comfy_dir / "models/diffusion_models"
    cands = (
        (
            "seedvr2_7b_sharp_int8_convrot.safetensors",
            "seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors",
            "seedvr2_ema_3b_fp8_e4m3fn.safetensors",
        )
        if "7b" in mid_up or "flashvsr" in mid_up
        else (
            "seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors",
            "seedvr2_ema_3b_fp8_e4m3fn.safetensors",
            "seedvr2_7b_sharp_int8_convrot.safetensors",
        )
    )
    return next((c for c in cands if (diff_dir / c).is_file()), None)


def _is_wan22_s2v_ready() -> bool:
    """Vérifie la présence de Wan 2.2 S2V 14B Q4_K_M + Wav2Vec2."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/Wan22_S2V_api.json").is_file()
        and (m / "diffusion_models/Wan2.2-S2V-14B-Q4_K_M.gguf").is_file()
        and (m / "audio_encoders/wav2vec2_large_english_fp16.safetensors").is_file()
        and (m / "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors").is_file()
        and (m / "vae/wan_2.1_vae.safetensors").is_file()
    )


def _is_acestep_ready() -> bool:
    """Vérifie la présence de ACE-Step 1.5 Turbo."""
    comfy_dir = _current_comfyui_dir()
    m = comfy_dir / "models"
    return (
        (comfy_dir / "_setup/AceStep15_api.json").is_file()
        and (m / "diffusion_models/acestep_v1.5_turbo.safetensors").is_file()
        and (m / "text_encoders/qwen_0.6b_ace15.safetensors").is_file()
        and (m / "text_encoders/qwen_1.7b_ace15.safetensors").is_file()
        and (m / "vae/ace_1.5_vae.safetensors").is_file()
    )


def _discover_local_models() -> list[dict[str, Any]]:
    """Détecte les modèles SOTA présents localement sur la machine (ComfyUI, LM Studio, etc.)."""
    local_models: list[dict[str, Any]] = []
    comfy_dir = _current_comfyui_dir() / "models"
    lmstudio_dir = _LMSTUDIO_DIR

    # 1. Vidéo : LTX-2.5 22B Distilled (T2V/I2V + Audio Stéréo + Latent x2)
    if _is_ltx25_ready():
        local_models.append(
            _model_spec(
                "ltx-2.5",
                "LTX-2.5 22B Distilled",
                "video",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["720p", "1080p"],
                ["5s", "10s", "auto"],
                neg=True,
                seed=True,
                img_ref=True,
                max_refs=2,
                badge="Local",
                description=(
                    "LTX-2.5 22B GGUF Q4_K_XL + Gemma4-12B (vidéo & audio natifs + RIFE 48fps)"
                ),
                fps=["Same as source", "24fps", "48fps", "60fps"],
            )
        )

    # 1a. Vidéo : LTX-2.5 22B Heretic (encodeur texte Gemma4-12B abliterated ConvRot INT8)
    if _is_ltx25_heretic_ready():
        local_models.append(
            _model_spec(
                "ltx-2.5-heretic",
                "LTX-2.5 22B Heretic",
                "video",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["720p", "1080p"],
                ["5s", "10s", "auto"],
                neg=True,
                seed=True,
                img_ref=True,
                max_refs=2,
                badge="Local",
                description=(
                    "LTX-2.5 22B + Gemma4-12B Heretic INT8 ConvRot "
                    "(fidélité dramatique accrue, vidéo & audio natifs)"
                ),
                fps=["Same as source", "24fps", "48fps", "60fps"],
            )
        )

    # 1b. MiniMax H3 Video (INT4-ConvRot ou INT8 fallback - Vidéo + Audio Joint Non-Censuré)
    h3_weights = _resolve_minimax_h3_weights()
    if h3_weights is not None:
        _, _, is_h3_int4 = h3_weights
        quant_label = "INT4-ConvRot" if is_h3_int4 else "INT8"
        local_models.append(
            _model_spec(
                "minimax-h3",
                "MiniMax H3 Video",
                "video",
                ["16:9", "9:16", "1:1"],
                ["720p", "1080p"],
                ["5s", "10s", "auto"],
                neg=True,
                seed=True,
                img_ref=True,
                max_refs=2,
                badge="Local",
                description=f"Modèle vidéo + audio joint local MiniMax H3 Heretic ({quant_label})",
                fps=["Same as source", "24fps", "48fps", "60fps"],
            )
        )

    # 1c. Wan 2.2 I2V-A14B FP8 + LightX2V 4-Steps
    if _is_wan22_ready():
        local_models.append(
            _model_spec(
                "wan-2.2-i2v",
                "Wan 2.2 I2V 14B FP8 (4-Steps)",
                "video",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["720p", "1080p"],
                ["5s", "10s", "auto"],
                neg=True,
                seed=True,
                img_ref=True,
                max_refs=2,
                badge="Local",
                description="MoE 27B/14B FP8 accéléré par LightX2V 4-Steps sur RTX 5000 Ada",
                fps=["Same as source", "24fps", "48fps", "60fps"],
            )
        )

    # 2. Image : Z-Image-Turbo INT8-ConvRot (Photoréalisme ultra-rapide 8 steps)
    if _is_zimage_turbo_ready():
        local_models.append(
            _model_spec(
                "z-image-turbo",
                "Z-Image-Turbo INT8",
                "image",
                ["1:1", "16:9", "9:16", "4:3", "3:4"],
                ["1024x1024", "1536x1024", "1024x1536"],
                ["1s"],
                neg=False,
                seed=True,
                img_ref=False,
                max_refs=0,
                badge="Local",
                description=(
                    "Z-Image-Turbo INT8 ConvRot + Qwen3-4B : photoréalisme 8 steps ultra-rapide"
                ),
            )
        )

    # 2b. Image & Édition Multi-Références : FLUX.2 [klein 9B] Q8_0 (4 steps, 0-4 refs)
    if _is_flux2_klein_ready():
        local_models.append(
            _model_spec(
                "flux-2-klein-9b",
                "FLUX.2 [klein 9B] Q8",
                "image",
                ["1:1", "16:9", "9:16", "4:3", "3:4"],
                ["1024x1024", "1536x1024", "1024x1536"],
                ["1s"],
                neg=False,
                seed=True,
                img_ref=True,
                max_refs=4,
                badge="Local",
                description=(
                    "FLUX.2 [klein 9B] Q8_0 + Qwen3-8B : T2I & édition multi-références 4 steps"
                ),
            )
        )

    # 2b2. Image heretic : FLUX.3 [klein] INT8 + encodeur heretic bf16 (16 steps, CFG 1)
    if _is_flux3_klein_heretic_ready():
        local_models.append(
            _model_spec(
                "flux-3-klein-heretic",
                "FLUX.3 [klein] Heretic INT8",
                "image",
                ["1:1", "16:9", "9:16", "4:3", "3:4"],
                ["1024x1024", "1536x1024", "1024x1536"],
                ["1s"],
                neg=False,
                seed=True,
                img_ref=True,
                max_refs=4,
                badge="Local",
                description=(
                    "FLUX.3 Image Klein distilled INT8 + encodeur texte heretic bf16 : "
                    "qualité image renforcée, 16 steps guidance-free, références i2i/mi2i"
                ),
            )
        )

    # 2c. NoctQ V4 Cinema (Image Uncensored + Turbo LoRA)
    if _is_noctq_ready():
        local_models.append(
            _model_spec(
                "noctq-v4",
                "NoctQ V4 Cinema",
                "image",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["1024x1024", "1536x1024", "1024x1536"],
                ["1s"],
                neg=True,
                seed=True,
                img_ref=True,
                max_refs=4,
                badge="Local",
                description=(
                    "Modèle cinématique d'image haute fidélité NoctQ V4 (INT8 / Turbo 8-Steps)"
                ),
            )
        )

    # 2d. FLUX.1 Kontext [dev] FP8 (découvert uniquement tant que présent sur disque)
    if (comfy_dir / "diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors").exists():
        local_models.append(
            _model_spec(
                "flux-kontext-dev",
                "FLUX.1 Kontext [dev] FP8",
                "image",
                ["1:1", "16:9", "9:16", "4:3", "3:4"],
                ["1024x1024", "1536x1024", "1024x1536"],
                ["1s"],
                neg=False,
                seed=True,
                img_ref=True,
                max_refs=2,
                badge="Local",
                description=(
                    "Cohérence d'identité @Personnage & édition multi-angles sans dérive (FP8)"
                ),
            )
        )

    # 3. LLMs locaux (LM Studio / Bionic)
    tanarchy_qwen4_dir = lmstudio_dir / "tanarchy/Qwen4-35B-A3B-Uncensored-GSQ-RCO-GGUF"
    if (
        tanarchy_qwen4_dir.exists()
        and any(tanarchy_qwen4_dir.glob("*00001-of-00002.gguf"))
        and any(tanarchy_qwen4_dir.glob("*00002-of-00002.gguf"))
    ):
        local_models.append(
            _model_spec(
                "qwen4-35b-a3b",
                "Qwen4 35B-A3B Uncensored MoE",
                "text",
                [],
                [],
                [],
                neg=False,
                seed=False,
                badge="Local",
                description=(
                    "tanarchy Qwen4 35B-A3B GSQ-RCO v1.2 IQ2_S "
                    "(12.47 GiB VRAM, 100% GPU + Vision)"
                ),
            )
        )

    qwen_30b_dir = lmstudio_dir / "mradermacher/Qwen3-30B-A3B-abliterated-GGUF"
    if qwen_30b_dir.exists() and any(qwen_30b_dir.glob("*.gguf")):
        local_models.append(
            _model_spec(
                "qwen3-30b-a3b-heretic",
                "Qwen3 30B-A3B Abliterated MoE",
                "text",
                [],
                [],
                [],
                neg=False,
                seed=False,
                badge="Local",
                description="MoE 30B (3B actifs/token) non-censuré haute vitesse en Q5_K_M",
            )
        )

    defiant_fable_gguf = (
        lmstudio_dir
        / "DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP-GGUF"
        / "Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-plusIQ-TOOLS-NEO-MAX-MTP-Q6_K.gguf"
    )
    if defiant_fable_gguf.exists():
        local_models.append(
            _model_spec(
                "qwen3.5-9b-defiant-fable",
                "Qwen 3.5 9B Defiant Fable Heretic",
                "text",
                [],
                [],
                [],
                neg=False,
                seed=False,
                badge="Local",
                description="Qwen 3.5 9B Defiant Fable Heretic NEO iMatrix Max MTP (GGUF Q6_K)",
            )
        )

    turbo_dir_name = (
        "DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-"
        "NEO-CODER-MAX-MTP-GGUF"
    )
    turbo_file_name = "Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-IQ3_M.gguf"
    qwen_27b_gguf = lmstudio_dir / turbo_dir_name / turbo_file_name
    if qwen_27b_gguf.exists():
        local_models.append(
            _model_spec(
                "qwen3.8-27b-turbo-fusion",
                "Qwen 3.8 27B Turbo Fusion Heretic",
                "text",
                [],
                [],
                [],
                neg=False,
                seed=False,
                badge="Local",
                description="Qwen 3.8 27B Turbo Fusion Heretic Uncensored NEO Coder (GGUF IQ3_M)",
            )
        )

    # 4. Upscale Vidéo Temps Réel & Diffusion : FlashVSR 1.1, SeedVR2 7B/3B, UltraSharpV2
    if _is_flashvsr_ready():
        local_models.append(
            _model_spec(
                "flashvsr-upscale",
                "FlashVSR 1.1 Streaming 4K",
                "upscale",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["1080p", "4K"],
                ["5s", "10s"],
                badge="Local",
                description=(
                    "Super-résolution vidéo streaming 1-pass ultra-rapide FlashVSR 1.1 (~17 FPS)"
                ),
            )
        )

    if (comfy_dir / "diffusion_models/seedvr2_7b_sharp_int8_convrot.safetensors").exists() and (
        comfy_dir / "vae/ema_vae_fp16.safetensors"
    ).exists():
        local_models.append(
            _model_spec(
                "seedvr2-7b-sharp",
                "SeedVR2 7B Sharp INT8",
                "upscale",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["1080p", "4K"],
                ["5s", "10s"],
                badge="Local",
                description="Super-résolution vidéo cinéma 7B paramètres INT8 ConvRot ultra-nette",
            )
        )

    has_seedvr = (
        comfy_dir / "diffusion_models/seedvr2_ema_3b_fp8_e4m3fn_comfy.safetensors"
    ).exists() or (comfy_dir / "diffusion_models/seedvr2_ema_3b_fp8_e4m3fn.safetensors").exists()
    if has_seedvr and (comfy_dir / "vae/ema_vae_fp16.safetensors").exists():
        local_models.append(
            _model_spec(
                "seedvr2-upscale",
                "SeedVR2 3B Video Upscaler FP8",
                "upscale",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["1080p", "4K"],
                ["5s", "10s"],
                badge="Local",
                description=(
                    "Super-résolution vidéo IA par diffusion 1-step avec cohérence temporelle"
                ),
            )
        )

    if (comfy_dir / "upscale_models/4x-UltraSharpV2.safetensors").exists():
        local_models.append(
            _model_spec(
                "ultrasharp-v2",
                "4x-UltraSharpV2 4K",
                "upscale",
                ["16:9", "9:16", "1:1", "4:3", "3:4"],
                ["1080p", "4K", "8K"],
                ["5s"],
                badge="Local",
                description=(
                    "Upscaler image IA 4x-UltraSharpV2 et mise à l'échelle vidéo FFmpeg rapide"
                ),
            )
        )

    # 5. Lip Sync : ByteDance LatentSync v1.6, Wan 2.2 S2V 14B Q4_K_M, InfiniteTalk
    if (Path.home() / "tools/LatentSync").is_dir():
        local_models.append(
            _model_spec(
                "latentsync",
                "ByteDance LatentSync v1.6",
                "lipsync",
                ["16:9", "9:16", "1:1"],
                ["720p", "1080p"],
                ["5s", "10s", "15s"],
                img_ref=True,
                max_refs=1,
                badge="Local",
                description="Synchronisation labiale ByteDance LatentSync v1.6 (RTX 5000 Ada)",
            )
        )

    if _is_longcat_avatar_ready():
        local_models.append(
            _model_spec(
                "longcat-avatar-1.5",
                "LongCat-Avatar 1.5 (2 Orateurs)",
                "lipsync",
                ["9:16", "16:9", "1:1"],
                ["720p"],
                ["5s", "8s"],
                img_ref=True,
                max_refs=1,
                badge="Local",
                description=(
                    "Dialogue 1 ou 2 personnages dans un seul plan "
                    "(Whisper-large-v3 FR, masques gauche/droite automatiques)"
                ),
                supports_last_frame=False,
                max_audio_refs=2,
                supports_video_ref=False,
            )
        )

    if _is_wan22_s2v_ready():
        local_models.append(
            _model_spec(
                "wan2.2-s2v",
                "Wan 2.2 S2V 14B (Speech-to-Video)",
                "lipsync",
                ["16:9", "9:16", "1:1"],
                ["720p", "1080p"],
                ["5s", "10s", "15s"],
                img_ref=True,
                max_refs=1,
                badge="Local",
                description=(
                    "Avatar parlant corps/tête expressif piloté par voix (GGUF Q4_K_M + 4-Steps)"
                ),
            )
        )

    has_infinitetalk = (
        (comfy_dir / "model_patches/wan2.1_infiniteTalk_single_fp16.safetensors").exists()
        and (comfy_dir / "audio_encoders/wav2vec2-chinese-base_fp16.safetensors").exists()
        and (
            comfy_dir / "diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"
        ).exists()
    )
    if has_infinitetalk:
        local_models.append(
            _model_spec(
                "infinitetalk",
                "InfiniteTalk Wan S2V 14B",
                "lipsync",
                ["16:9", "9:16", "1:1"],
                ["720p", "1080p"],
                ["5s", "10s", "15s", "30s"],
                img_ref=True,
                max_refs=1,
                badge="Local",
                description="Avatar parlant complet (visage, regard, gestes) piloté par audio",
            )
        )

    # 6. Musique & Audio IA : ACE-Step 1.5 Turbo
    if _is_acestep_ready():
        local_models.append(
            _model_spec(
                "acestep-1.5",
                "ACE-Step 1.5 Turbo (Music/SFX)",
                "audio",
                [],
                [],
                ["15s", "30s", "60s"],
                seed=True,
                badge="Local",
                description="Synthèse musicale & bande-son stéréo 8-steps ACE-Step 1.5 Turbo",
            )
        )

    return local_models


AVAILABLE_MODELS: list[dict[str, Any]] = [
    *_discover_local_models(),
    _model_spec(
        "flux-schnell",
        "FLUX.1 [schnell]",
        "image",
        ["1:1", "16:9", "9:16", "4:3", "3:4"],
        ["1024x1024", "768x768", "512x512"],
        ["1s"],
        False,
        True,
        True,
        1,
    ),
    _model_spec(
        "wan-2.1-t2v",
        "Wan 2.1 Video",
        "video",
        ["16:9", "9:16", "1:1"],
        ["720p", "480p"],
        ["5s", "10s", "auto"],
        True,
        True,
        True,
        2,
    ),
    _model_spec(
        "cogvideox-5b",
        "CogVideoX-5B",
        "video",
        ["16:9"],
        ["720p"],
        ["6s"],
        neg=True,
        seed=True,
    ),
    _model_spec(
        "wav2lip",
        "Wav2Lip Lip Sync",
        "lipsync",
        ["16:9", "9:16", "1:1"],
        ["720p"],
        ["5s", "10s", "15s"],
    ),
    _model_spec(
        "realesrgan-x4",
        "Real-ESRGAN Upscaler",
        "upscale",
        ["16:9", "9:16", "1:1"],
        ["1080p", "4K"],
        ["5s"],
    ),
    _model_spec("llama-3-8b-instruct", "Llama 3 8B Instruct", "text", [], [], []),
]
