"""Serveur FastAPI du Worker Google Colab (app/colab_worker/server.py).

Expose l'ensemble des routes d'inférence, de contrôle et de streaming SSE
consommées par le backend local Jeremie AI Studio :
- GET /health
- GET /models
- POST /models/switch
- POST /infer
- GET /tasks/{task_id}/status
- POST /tasks/{task_id}/cancel
- POST /v1/chat/completions
- POST /v1/chat/cancel
- GET /files/{filename}
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import shutil
import struct
import subprocess
import tempfile
import time
import uuid
import zlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.colab_worker.model_swapper import ModelSwapper
from app.services.prompt_sanitizer import (
    ANTI_TEXT_NEGATIVE_TOKENS,
    sanitize_diffusion_prompt,
)

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_COMFYUI_DIR = Path(os.environ.get("COMFYUI_DIR") or (Path.home() / "ComfyUI"))
_STUDIO_UPLOADS_DIR = Path(os.environ.get("UPLOADS_DIR") or (_REPO_ROOT / "data" / "uploads"))
_STUDIO_OUTPUTS_DIR = Path(os.environ.get("OUTPUTS_DIR") or (_REPO_ROOT / "outputs"))
_STUDIO_ASSETS_DIR = Path(os.environ.get("ASSETS_DIR") or (_REPO_ROOT / "assets"))
_ALLOWED_PIPELINE_KWARGS = frozenset(
    {
        "num_inference_steps",
        "guidance_scale",
        "num_frames",
        "fps",
        "strength",
        "eta",
        "clip_skip",
    }
)
_SAFE_MEDIA_SUFFIXES = frozenset(
    {".mp4", ".webm", ".mov", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3"}
)


def _extract_media_candidates(raw_val: str | None) -> list[str]:
    if not raw_val or not isinstance(raw_val, str):
        return []
    clean_val = raw_val.strip()
    is_remote_or_empty = not clean_val or clean_val.startswith(
        ("blob:", "http://", "https://", "data:")
    )
    if (
        is_remote_or_empty
        and "/api/uploads/" not in clean_val
        and "/api/generations/" not in clean_val
    ):
        return []
    cands: list[str] = []
    if not clean_val.startswith(("http://", "https://")):
        cands.append(clean_val)
    if "/api/uploads/" in clean_val:
        cands.append(clean_val.split("/api/uploads/", 1)[1].split("?", 1)[0])
    if "/api/generations/" in clean_val:
        tail = clean_val.split("/api/generations/", 1)[1].split("?", 1)[0]
        cands.append(tail.split("/", 1)[0])
        cands.append(tail.rsplit("/", 1)[-1])
    return [c for c in cands if c]


def _is_path_within_roots(path: Path, roots: list[Path]) -> bool:
    for root in roots:
        with contextlib.suppress(OSError):
            if path.is_relative_to(root.resolve()):
                return True
    return False


def _resolve_allowed_media_path(
    raw_val: str | None,
    output_dir: Path,
    extra_candidates: tuple[str | None, ...] = (),
    allowed_suffixes: frozenset[str] = _SAFE_MEDIA_SUFFIXES,
    prefix_match: bool = False,
) -> Path | None:
    """Résout un chemin média en le confinant strictement aux répertoires autorisés."""
    allowed_roots = [
        output_dir,
        _STUDIO_UPLOADS_DIR,
        _STUDIO_OUTPUTS_DIR,
        _STUDIO_ASSETS_DIR,
        _COMFYUI_DIR / "input",
        _COMFYUI_DIR / "output",
    ]
    all_raw = [raw_val, *extra_candidates]
    candidates: list[str] = []
    for item in all_raw:
        candidates.extend(_extract_media_candidates(item))

    for cand in candidates:
        with contextlib.suppress(OSError):
            resolved = Path(cand).resolve(strict=True)
            if (
                resolved.is_file()
                and (not allowed_suffixes or resolved.suffix.lower() in allowed_suffixes)
                and _is_path_within_roots(resolved, allowed_roots)
            ):
                return resolved

        fname = Path(cand.replace("\\", "/").split("?", 1)[0]).name
        if not fname or fname in {".", ".."} or any(ch in fname for ch in "*?[]"):
            continue
        for root in allowed_roots:
            candidate_file = root / fname
            with contextlib.suppress(OSError):
                resolved_cand = candidate_file.resolve(strict=True)
                if (
                    resolved_cand.is_file()
                    and (not allowed_suffixes or resolved_cand.suffix.lower() in allowed_suffixes)
                    and _is_path_within_roots(resolved_cand, [root])
                ):
                    return resolved_cand

        if _STUDIO_OUTPUTS_DIR.is_dir():
            for walk_root, _, files in os.walk(_STUDIO_OUTPUTS_DIR):
                for file_entry in files:
                    is_match = file_entry == fname or (
                        prefix_match
                        and fname.startswith("gen_")
                        and "." not in fname
                        and file_entry.startswith(fname)
                    )
                    if not is_match:
                        continue
                    with contextlib.suppress(OSError):
                        matched = (Path(walk_root) / file_entry).resolve(strict=True)
                        if (
                            matched.is_file()
                            and (
                                not allowed_suffixes
                                or matched.suffix.lower() in allowed_suffixes
                            )
                            and _is_path_within_roots(matched, [_STUDIO_OUTPUTS_DIR])
                        ):
                            return matched
    return None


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
) -> dict[str, Any]:
    """Construit la spécification et les capacités déclaratives d'un modèle."""
    capabilities: dict[str, Any] = {
        "aspectRatios": ratios,
        "resolutions": res,
        "durations": dur,
        "supportsNegativePrompt": neg,
        "supportsSeed": seed,
        "supportsImageRef": True if mtype in ("lipsync", "lip_sync") else img_ref,
        "maxImageRefs": 1 if mtype in ("lipsync", "lip_sync") else max_refs,
        "supportsVideoRef": mtype in ("lipsync", "lip_sync"),
        "maxVideoRefs": 1 if mtype in ("lipsync", "lip_sync") else 0,
        "supportsAudio": mtype in ("lipsync", "lip_sync"),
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
                candidates.append(f"http://{parts[idx + 1]}:1235/v1")

    async with httpx.AsyncClient(timeout=0.8) as client:
        for base in candidates:
            try:
                r = await client.get(f"{base}/models")
                if r.status_code == 200:
                    models = [m["id"] for m in r.json().get("data", [])]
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
    if not (_COMFYUI_DIR / "_setup/MiniMax_H3_T2V_Heretic_api.json").is_file():
        return None
    comfy_models = _COMFYUI_DIR / "models"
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
    return (
        (_COMFYUI_DIR / "_setup/Wan22_I2V_LightX2V_api.json").is_file()
        and (
            _COMFYUI_DIR
            / "models/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"
        ).is_file()
        and (
            _COMFYUI_DIR
            / "models/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"
        ).is_file()
    )


def _is_zimage_turbo_ready() -> bool:
    """Vérifie la présence de Z-Image-Turbo INT8 + Qwen3-4B CLIP + VAE."""
    m = _COMFYUI_DIR / "models"
    return (
        (_COMFYUI_DIR / "_setup/ZImageTurbo_api.json").is_file()
        and (m / "diffusion_models/z_image_turbo_int8_convrot.safetensors").is_file()
        and (m / "text_encoders/qwen_3_4b_fp8_mixed.safetensors").is_file()
        and (m / "vae/ae.safetensors").is_file()
    )


def _is_flux2_klein_ready() -> bool:
    """Vérifie la présence de FLUX.2 [klein 9B] Q8_0 GGUF + Qwen3-8B + Small Decoder VAE."""
    m = _COMFYUI_DIR / "models"
    return (
        (_COMFYUI_DIR / "_setup/Flux2Klein9B_api.json").is_file()
        and (m / "diffusion_models/flux-2-klein-9b-Q8_0.gguf").is_file()
        and (m / "text_encoders/qwen_3_8b_fp8mixed.safetensors").is_file()
        and (m / "vae/full_encoder_small_decoder.safetensors").is_file()
    )


def _is_noctq_ready() -> bool:
    """Vérifie la présence du workflow NoctQ V4 et de ses poids locaux."""
    m = _COMFYUI_DIR / "models"
    return (
        (_COMFYUI_DIR / "_setup/noctq/NoctQ_V4_api.json").is_file()
        and (m / "diffusion_models/NoctQ_V4_int8_convrot.safetensors").is_file()
    )


def _is_ltx25_ready() -> bool:
    """Vérifie la présence de LTX-2.5 22B Distilled GGUF + Gemma4-12B + VAEs + Upscaler x2."""
    m = _COMFYUI_DIR / "models"
    return (
        (_COMFYUI_DIR / "_setup/LTX25_T2V_api.json").is_file()
        and (m / "diffusion_models/ltx-2.5-22b-distilled-UD-Q4_K_XL.gguf").is_file()
        and (m / "text_encoders/gemma4_12b_ltx25-int8.safetensors").is_file()
        and (m / "vae/ltx-2.5-video-vae-bf16.safetensors").is_file()
        and (m / "vae/ltx-2.5-audio-vae-bf16.safetensors").is_file()
        and (
            m / "latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
        ).is_file()
    )


def _is_flashvsr_ready() -> bool:
    """Vérifie la présence des poids FlashVSR 1.1 et du workflow associé."""
    fdir = _COMFYUI_DIR / "models/FlashVSR"
    return (
        (_COMFYUI_DIR / "_setup/FlashVSR_Upscale_api.json").is_file()
        and (fdir / "FlashVSR1_1.safetensors").is_file()
        and (fdir / "LQ_proj_in.safetensors").is_file()
        and (fdir / "TCDecoder.safetensors").is_file()
    )


def _resolve_seedvr2_unet(mid_up: str) -> str | None:
    """Retourne le nom du checkpoint SeedVR2 présent localement, sinon None."""
    seedvr_wf = _COMFYUI_DIR / "_setup/SeedVR2_Video_Upscale_api.json"
    if not seedvr_wf.is_file():
        return None
    if not (_COMFYUI_DIR / "models/vae/ema_vae_fp16.safetensors").is_file():
        return None
    diff_dir = _COMFYUI_DIR / "models/diffusion_models"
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
    m = _COMFYUI_DIR / "models"
    return (
        (_COMFYUI_DIR / "_setup/Wan22_S2V_api.json").is_file()
        and (m / "diffusion_models/Wan2.2-S2V-14B-Q4_K_M.gguf").is_file()
        and (m / "audio_encoders/wav2vec2_large_english_fp16.safetensors").is_file()
        and (m / "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors").is_file()
        and (m / "vae/wan_2.1_vae.safetensors").is_file()
    )


def _is_acestep_ready() -> bool:
    """Vérifie la présence de ACE-Step 1.5 Turbo."""
    m = _COMFYUI_DIR / "models"
    return (
        (_COMFYUI_DIR / "_setup/AceStep15_api.json").is_file()
        and (m / "diffusion_models/acestep_v1.5_turbo.safetensors").is_file()
        and (m / "text_encoders/qwen_0.6b_ace15.safetensors").is_file()
        and (m / "text_encoders/qwen_1.7b_ace15.safetensors").is_file()
        and (m / "vae/ace_1.5_vae.safetensors").is_file()
    )


def _discover_local_models() -> list[dict[str, Any]]:
    """Détecte les modèles SOTA présents localement sur la machine (ComfyUI, LM Studio, etc.)."""
    local_models: list[dict[str, Any]] = []
    comfy_dir = _COMFYUI_DIR / "models"
    lmstudio_dir = Path("/mnt/c/Users/HP/.lmstudio/models")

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


def make_valid_png(
    width: int = 64, height: int = 64, color: tuple[int, int, int] = (30, 41, 59)
) -> bytes:
    """Génère un flux d'octets PNG valide et conforme à la spécification ISO/IEC 15948."""
    png_sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data))
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + ihdr_crc
    row = b"\x00" + bytes(color) * width
    raw_data = row * height
    idat_content = zlib.compress(raw_data)
    idat_crc = struct.pack(">I", zlib.crc32(b"IDAT" + idat_content))
    idat = struct.pack(">I", len(idat_content)) + b"IDAT" + idat_content + idat_crc
    iend_crc = struct.pack(">I", zlib.crc32(b"IEND"))
    iend = struct.pack(">I", 0) + b"IEND" + iend_crc
    return png_sig + ihdr + idat + iend


def make_valid_mp4() -> bytes:
    """Génère ou charge un conteneur MP4 H.264 valide et lisible."""
    for p in (
        Path(__file__).resolve().parent / "sample_video.mp4",
        Path("data/assets/sample_video.mp4"),
    ):
        if p.is_file():
            return p.read_bytes()
    ftyp = struct.pack(">I", 28) + b"ftypisom\x00\x00\x02\x00isomiso2mp41"
    mvhd = (
        struct.pack(">I", 108)
        + b"mvhd"
        + b"\x00" * 12
        + struct.pack(">II", 1000, 1000)
        + b"\x00" * 80
    )
    moov = struct.pack(">I", 8 + len(mvhd)) + b"moov" + mvhd
    mdat = struct.pack(">I", 72) + b"mdat" + b"\x00" * 64
    return ftyp + moov + mdat


def make_valid_mp3() -> bytes:
    """Génère une trame MP3 silence valide minimale (MPEG1 Layer III 128 kbps 44.1 kHz)."""
    return (b"\xff\xfb\x90\x00" + b"\x00" * 413) * 4


def _split_upscale_chunks(
    src_dur: float, *, chunk_sec: float, src_fps: float, min_frames: int = 22
) -> list[tuple[float, float]]:
    """Découpe une vidéo en tranches régulières garantissant un minimum de frames en fin de clip."""
    if src_dur <= 0:
        return []
    min_span = max(0.5, float(min_frames) / max(src_fps, 16.0))
    n_chunks = max(1, math.ceil(src_dur / chunk_sec))
    even_span = src_dur / n_chunks
    while n_chunks > 1 and even_span < min_span:
        n_chunks -= 1
        even_span = src_dur / n_chunks
    return [(i * even_span, even_span) for i in range(n_chunks)]


def _resolve_safe_output_path(base_dir: Path, filename: str) -> Path:
    """Résout et valide qu'un chemin cible reste strictement confiné dans base_dir."""
    root = os.path.realpath(str(base_dir))
    norm_path = os.path.realpath(os.path.join(root, filename))
    if not norm_path.startswith(root + os.sep):
        raise ValueError("Tentative d'écriture hors du répertoire de sortie sécurisé")
    return Path(norm_path)


def _write_output_bytes(target: Path, data: bytes) -> None:
    """Écrit un flux d'octets dans un chemin de sortie préalablement validé."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def _resolve_existing_output_file(base_dir: Path, filename: str) -> Path | None:
    """Résout et vérifie l'existence d'un fichier confiné dans base_dir."""
    root = os.path.realpath(str(base_dir))
    norm_path = os.path.realpath(os.path.join(root, filename))
    if not norm_path.startswith(root + os.sep):
        raise HTTPException(status_code=400, detail="Chemin de fichier interdit")
    target = Path(norm_path)
    return target if target.is_file() else None


class SwitchModelRequest(BaseModel):
    modelId: str


class InferRequest(BaseModel):
    taskId: str | None = None
    modelId: str
    type: str | None = None
    prompt: str = ""
    negativePrompt: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    references: dict[str, Any] = Field(default_factory=dict)
    steps: int | None = None

    @field_validator("taskId")
    @classmethod
    def validate_task_id(cls, v: str | None) -> str | None:
        """Valide la structure alphanumérique de l'identifiant de tâche."""
        if v is not None and not re.match(r"^[a-zA-Z0-9_-]+$", v):
            raise ValueError(
                "taskId doit contenir uniquement des caractères alphanumériques, "
                "tirets ou underscores"
            )
        return v


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str = "llama-3-8b-instruct"
    messages: list[ChatMessage]
    stream: bool = True
    requestId: str | None = None
    temperature: float | None = 0.7
    max_tokens: int | None = None


class ChatCancelRequest(BaseModel):
    requestId: str


_MINIMAX_GRAPH_NODES: dict[str, dict[str, str]] = {
    "t2v": {
        "prompt_node": "140:131",
        "prompt_key": "prompt",
        "seed_node": "140:129",
        "duration_node": "140:133",
        "switch_node": "140:139",
        "base_steps_node": "140:137",
        "turbo_steps_node": "140:138",
        "unet_node": "140:127",
        "clip_node": "140:128",
    },
    "i2v": {
        "prompt_node": "105:104",
        "prompt_key": "prompt",
        "seed_node": "105:15",
        "duration_node": "105:111",
        "switch_node": "105:126",
        "base_steps_node": "105:124",
        "turbo_steps_node": "105:125",
        "unet_node": "105:6",
        "clip_node": "105:13",
    },
}


def resolve_effective_steps(
    parameters: dict[str, Any] | None,
    fallback_steps: int | None,
    *,
    default: int = 25,
    min_steps: int = 1,
    max_steps: int = 50,
) -> int:
    """Résout le nombre d'étapes de débruitage avec repli déterministe à 25."""
    candidates: tuple[Any, Any] = (
        parameters.get("steps") if isinstance(parameters, dict) else None,
        fallback_steps,
    )
    for raw in candidates:
        if raw is None or isinstance(raw, bool):
            continue
        try:
            val = float(raw)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(val):
            continue
        parsed = int(round(val))
        if parsed > 0:
            return max(min_steps, min(max_steps, parsed))
    return max(min_steps, min(max_steps, default))


def _set_node_input(graph: dict[str, Any], node_id: str, key: str, value: Any) -> None:
    """Affecte une entrée de nœud ComfyUI si la structure du nœud est valide."""
    node = graph.get(node_id)
    if isinstance(node, dict):
        inputs = node.get("inputs")
        if isinstance(inputs, dict):
            inputs[key] = value


SILENT_LIPS_POSITIVE_TOKENS = (
    "mouth gently closed, calm non-speaking facial expression, silent closed lips, "
    "zero talking, zero singing"
)
SILENT_LIPS_NEGATIVE_TOKENS = (
    "talking, speaking, singing, open mouth, moving lips, babbling, teeth showing"
)
SILENT_LIPS_AUDIO_LINE = (
    "Audio: Subtle silent ambient room acoustics only, zero human voice, zero singing, zero speech."
)

_SINGING_HINT_RE = re.compile(
    r"\b(?:sing(?:s|ing)?|song|rap(?:s|ping)?|opera|chant(?:e|ent|er)?|musique vocale)\b",
    re.IGNORECASE,
)


def should_use_silent_lips(
    model_id: str | None,
    prompt: str,
    parameters: dict[str, Any] | None,
    payload_type: str | None = None,
) -> bool:
    """Indique si le rendu de base doit rester bouche fermée (anti-chant / Lip Sync)."""
    params = parameters if isinstance(parameters, dict) else {}
    if params.get("allowMouthMotion") is True or params.get("singing") is True:
        return False
    if _SINGING_HINT_RE.search(prompt or ""):
        return False
    ptype = (payload_type or "").strip().lower()
    if ptype in {"lip_sync", "lipsync"}:
        return True
    if params.get("audio") is False:
        return True
    mid = (model_id or "").lower()
    if "wan" in mid:
        return True
    if ("minimax" in mid or "ltx" in mid) and params.get("autoVoiceOver", True) is not False:
        from app.services.audio_weaver import extract_dialogues

        if extract_dialogues(prompt or ""):
            return True
    return False


def compute_upscale_dimensions(
    res_param: str,
    aspect_ratio: str,
    src_width: int = 0,
    src_height: int = 0,
    *,
    seedvr2: bool = False,
) -> tuple[int, int]:
    """Calcule (width, height) multiples de 8 en préservant le ratio réel du média source."""
    norm_res = (res_param or "4K").strip().upper()
    ratio_str = aspect_ratio or ""
    if src_width > 0 and src_height > 0:
        portrait = src_height > src_width
        src_ratio = src_width / src_height
    else:
        portrait = "9:16" in ratio_str or "3:4" in ratio_str or "2:3" in ratio_str
        src_ratio = (
            9.0 / 16.0
            if portrait
            else (1.0 if "1:1" in ratio_str else 16.0 / 9.0)
        )

    if norm_res == "8K":
        long_edge = 7680
    elif norm_res in {"4K", "2160P"}:
        long_edge = 3840
    elif norm_res in {"2K", "1440P"}:
        long_edge = 2560
    else:
        long_edge = 1920

    # Sur RTX 5000 Ada 16 Go VRAM, SeedVR2 3B UNet traite optimalement <= 1920px de côté long
    if seedvr2:
        long_edge = min(long_edge, 1920)

    if portrait:
        target_h = long_edge
        target_w = int(round(target_h * src_ratio))
    else:
        target_w = long_edge
        target_h = int(round(target_w / max(0.2, src_ratio)))

    target_w = max(64, (target_w // 8) * 8)
    target_h = max(64, (target_h // 8) * 8)
    return target_w, target_h


def configure_minimax_h3_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    seed: int,
    duration_sec: float,
    ratio_str: str,
    prefix: str,
    effective_steps: int = 25,
    image_filename: str | None = None,
    silent_lips: bool = False,
    weights: tuple[str, str, bool] | None = None,
) -> None:
    """Paramètre un graphe ComfyUI MiniMax H3 (T2V ou I2V, INT4 ou INT8) et le switch Turbo."""
    spec = _MINIMAX_GRAPH_NODES["i2v" if image_filename else "t2v"]
    resolved_weights = weights if weights is not None else _resolve_minimax_h3_weights()
    if resolved_weights is not None:
        unet_name, clip_name, _ = resolved_weights
        _set_node_input(graph, spec["unet_node"], "unet_name", unet_name)
        _set_node_input(graph, spec["clip_node"], "clip_name", clip_name)

    clamped_steps = max(1, min(50, int(effective_steps)))
    clean_prompt = sanitize_diffusion_prompt(prompt)
    if silent_lips:
        clean_prompt = (
            f"{clean_prompt}, {SILENT_LIPS_POSITIVE_TOKENS}. {SILENT_LIPS_AUDIO_LINE}"
        ).strip(" ,")

    _set_node_input(graph, spec["prompt_node"], spec["prompt_key"], clean_prompt)
    if image_filename:
        _set_node_input(graph, "114", "image", image_filename)
        cond_node = graph.get("105:104")
        has_cond_inputs = isinstance(cond_node, dict) and isinstance(cond_node.get("inputs"), dict)
        if has_cond_inputs and "115" in graph:
            # Recadrer first_frame au ratio cible pour éviter l'étirement ("disabled") de MiniMax.
            graph["114_crop"] = {
                "inputs": {
                    "image": ["114", 0],
                    "upscale_method": "lanczos",
                    "width": ["115", 0],
                    "height": ["115", 1],
                    "crop": "center",
                },
                "class_type": "ImageScale",
                "_meta": {"title": "Crop First Frame to Ratio"},
            }
            cond_node["inputs"]["first_frame"] = ["114_crop", 0]
    _set_node_input(graph, spec["duration_node"], "value", duration_sec)
    _set_node_input(graph, spec["seed_node"], "noise_seed", seed)

    use_turbo = clamped_steps <= 8
    _set_node_input(graph, spec["switch_node"], "value", use_turbo)
    if use_turbo:
        _set_node_input(graph, spec["turbo_steps_node"], "value", max(1, min(8, clamped_steps)))
    else:
        _set_node_input(graph, spec["base_steps_node"], "value", max(9, min(50, clamped_steps)))

    _set_node_input(graph, "115", "aspect_ratio", ratio_str)
    _set_node_input(graph, "92", "filename_prefix", prefix)


_WAN22_DIMS: dict[str, tuple[int, int]] = {
    "16:9": (832, 480),
    "9:16": (480, 832),
    "1:1": (640, 640),
    "4:3": (768, 576),
    "3:4": (576, 768),
}

_NOCTQ_DIMS: dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "16:9": (1536, 1024),
    "9:16": (1024, 1536),
    "4:3": (1152, 864),
    "3:4": (864, 1152),
}

_NOCTQ_I2V_BRIDGE_DIMS: dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "16:9": (1344, 768),
    "9:16": (768, 1344),
    "4:3": (1152, 864),
    "3:4": (864, 1152),
}

DEFAULT_NEGATIVE_PROMPT = (
    "artifacts, blurry, soft focus, out of focus, low quality, low resolution, "
    "washed-out colors, AI slop, deviantart, sloppy lines, rough sketch, indistinct, "
    "missing fingers, badly drawn hands, wrong number of fingers, distorted"
)


def _sanitize_wan_duration(duration_sec: float | None, default: float = 5.0) -> float:
    """Normalise une durée Wan en nombre fini >= 1.0 s."""
    try:
        val = float(duration_sec) if duration_sec is not None else default
    except (TypeError, ValueError):
        return default
    if not math.isfinite(val) or val <= 0:
        return default
    return max(1.0, val)


def compute_wan_segment_frames(duration_sec: float) -> int:
    """Calcule le nombre de frames Wan 2.2 (multiple de 4 + 1) plafonné au natif 5 s / 81 frames."""
    clamped = min(5.0, _sanitize_wan_duration(duration_sec))
    return max(41, min(81, int(round(clamped * 16.0 / 4.0)) * 4 + 1))


def split_wan_durations(total_duration_sec: float) -> list[float]:
    """Découpe une durée vidéo cible en segments Wan 2.2 de 5.0 s maximum chacun."""
    from app.services.story_director import calculate_segments_duration

    return calculate_segments_duration(
        _sanitize_wan_duration(total_duration_sec),
        max_segment_sec=5.0,
    )


def configure_noctq_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    negative_prompt: str = "",
    ratio: str = "16:9",
    seed: int = 1,
    steps: int = 25,
    prefix: str = "task",
    for_i2v_bridge: bool = False,
) -> None:
    """Configure un graphe ComfyUI NoctQ V4 pour génération T2I ou keyframe I2V."""
    dims_map = _NOCTQ_I2V_BRIDGE_DIMS if for_i2v_bridge else _NOCTQ_DIMS
    width, height = dims_map.get(ratio, (1344, 768) if for_i2v_bridge else (1024, 1536))
    clean_prompt = sanitize_diffusion_prompt(prompt)
    effective_neg = (negative_prompt or "").strip() or DEFAULT_NEGATIVE_PROMPT
    neg_lower = effective_neg.lower()
    if for_i2v_bridge and ("typography" not in neg_lower or "watermark" not in neg_lower):
        effective_neg = f"{effective_neg}, {ANTI_TEXT_NEGATIVE_TOKENS}"
    _set_node_input(graph, "4", "prompt", clean_prompt)
    _set_node_input(graph, "4", "negative_prompt", effective_neg)
    _set_node_input(graph, "5", "width", width)
    _set_node_input(graph, "5", "height", height)
    _set_node_input(graph, "6", "seed", seed)
    _set_node_input(graph, "6", "steps", max(1, min(50, int(steps))))
    _set_node_input(graph, "6_noise", "noise_seed", seed)
    _set_node_input(graph, "8", "filename_prefix", prefix)


def configure_noctq_multiref_edit_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    negative_prompt: str = "",
    image_filenames: list[str],
    ratio: str = "9:16",
    seed: int = 1,
    steps: int = 25,
    prefix: str = "task",
) -> None:
    """Configure `NoctQ_V4_Edit_Direct_api.json` avec 1 à 4 références (multi-personnages)."""
    clean_prompt = sanitize_diffusion_prompt(prompt)
    effective_neg = (negative_prompt or "").strip() or DEFAULT_NEGATIVE_PROMPT
    if image_filenames:
        _set_node_input(graph, "4", "image", image_filenames[0])
    if "5" in graph and isinstance(graph["5"].get("inputs"), dict):
        graph["5"]["inputs"]["prompt"] = clean_prompt
        graph["5"]["inputs"]["negative_prompt"] = effective_neg
        for idx, extra_img in enumerate(image_filenames[1:4], start=2):
            node_id = f"4_{idx}"
            graph[node_id] = {
                "inputs": {"image": extra_img, "upload": "image"},
                "class_type": "LoadImage",
                "_meta": {"title": f"Load Image {idx}"},
            }
            graph["5"]["inputs"][f"images.image_{idx}"] = [node_id, 0]
    if ratio in _NOCTQ_DIMS and "6" in graph and isinstance(graph["6"].get("inputs"), dict):
        width, height = _NOCTQ_DIMS[ratio]
        graph["5_latent"] = {
            "inputs": {"width": width, "height": height, "batch_size": 1},
            "class_type": "EmptyLatentImage",
            "_meta": {"title": "Empty Latent Image"},
        }
        graph["6"]["inputs"]["latent_image"] = ["5_latent", 0]
    _set_node_input(graph, "6", "seed", seed)
    _set_node_input(graph, "6", "steps", max(1, min(50, int(steps))))
    _set_node_input(graph, "8", "filename_prefix", prefix)


def configure_wan22_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    start_image_filename: str,
    seed: int,
    duration_sec: float,
    ratio: str,
    prefix: str,
    negative_prompt: str | None = None,
    silent_lips: bool = False,
) -> None:
    """Configure un graphe ComfyUI Wan 2.2 I2V en exigeant toujours une `start_image` valide."""
    if not start_image_filename:
        raise ValueError("Wan 2.2 I2V requiert une start_image (nœud 11 LoadImage)")
    width, height = _WAN22_DIMS.get(ratio, (832, 480))
    clean_prompt = sanitize_diffusion_prompt(prompt)
    if silent_lips:
        clean_prompt = f"{clean_prompt}, {SILENT_LIPS_POSITIVE_TOKENS}".strip(" ,")
    _set_node_input(graph, "9", "text", clean_prompt)

    base_neg = (
        negative_prompt.strip()
        if negative_prompt and negative_prompt.strip()
        else str(graph.get("10", {}).get("inputs", {}).get("text") or "")
    )
    if silent_lips:
        combined_neg = f"{base_neg}, {SILENT_LIPS_NEGATIVE_TOKENS}".strip(" ,")
        _set_node_input(graph, "10", "text", combined_neg)
    elif negative_prompt and negative_prompt.strip():
        _set_node_input(graph, "10", "text", negative_prompt.strip())
    _set_node_input(graph, "12", "width", width)
    _set_node_input(graph, "12", "height", height)
    _set_node_input(graph, "12", "length", compute_wan_segment_frames(duration_sec))
    _set_node_input(graph, "11", "image", start_image_filename)
    _set_node_input(graph, "13", "noise_seed", seed)
    _set_node_input(graph, "92", "filename_prefix", prefix)


_SOTA_IMAGE_DIMS: dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "16:9": (1344, 768),
    "9:16": (768, 1344),
    "4:3": (1152, 864),
    "3:4": (864, 1152),
}

# LTX-2.5 2-stage : Stage 2 est x2 spatial (Stage 1 multiple de 32 -> final multiple de 64)
_LTX25_DIMS: dict[str, tuple[int, int]] = {
    "16:9": (1280, 704),
    "9:16": (704, 1280),
    "1:1": (1024, 1024),
    "4:3": (1152, 896),
    "3:4": (896, 1152),
}


def compute_ltx25_segment_frames(duration_sec: float) -> int:
    """Calcule le nombre de frames LTX-2.5 (multiple de 8 + 1) à 24 fps."""
    clamped = max(1.0, min(10.0, _sanitize_wan_duration(duration_sec)))
    return max(25, min(241, int(round(clamped * 24.0 / 8.0)) * 8 + 1))


def configure_zimage_turbo_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    ratio: str = "1:1",
    seed: int = 1,
    steps: int = 8,
    prefix: str = "task_zimage",
) -> None:
    """Configure `ZImageTurbo_api.json` pour génération photoréaliste 8-steps INT8."""
    width, height = _SOTA_IMAGE_DIMS.get(ratio, (1024, 1024))
    clean_prompt = sanitize_diffusion_prompt(prompt)
    _set_node_input(graph, "4", "text", clean_prompt)
    _set_node_input(graph, "6", "width", width)
    _set_node_input(graph, "6", "height", height)
    _set_node_input(graph, "8", "seed", seed)
    _set_node_input(graph, "8", "steps", max(4, min(12, int(steps) if steps > 0 else 8)))
    _set_node_input(graph, "10", "filename_prefix", prefix)


def configure_flux2_klein_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    ratio: str = "1:1",
    seed: int = 1,
    steps: int = 4,
    prefix: str = "task_flux2_klein",
    image_filenames: list[str] | None = None,
) -> None:
    """Configure `Flux2Klein9B_api.json` en T2I (0 ref) ou édition multi-références (1..4 refs)."""
    width, height = _SOTA_IMAGE_DIMS.get(ratio, (1024, 1024))
    clean_prompt = sanitize_diffusion_prompt(prompt)
    eff_steps = max(2, min(12, int(steps) if 0 < int(steps) <= 12 else 4))
    _set_node_input(graph, "4", "text", clean_prompt)
    _set_node_input(graph, "6", "width", width)
    _set_node_input(graph, "6", "height", height)
    _set_node_input(graph, "7", "width", width)
    _set_node_input(graph, "7", "height", height)
    _set_node_input(graph, "7", "steps", eff_steps)
    _set_node_input(graph, "10", "noise_seed", seed)
    _set_node_input(graph, "13", "filename_prefix", prefix)

    refs = [r for r in (image_filenames or [])[:4] if r]
    if not refs:
        _set_node_input(graph, "8", "positive", ["4", 0])
        _set_node_input(graph, "8", "negative", ["5", 0])
        return

    pos_ref: list[Any] = ["4", 0]
    neg_ref: list[Any] = ["5", 0]
    for idx, fname in enumerate(refs, start=1):
        load_id = f"20_{idx}"
        scale_id = f"21_{idx}"
        enc_id = f"22_{idx}"
        ref_pos_id = f"23_{idx}"
        ref_neg_id = f"24_{idx}"
        graph[load_id] = {
            "inputs": {"image": fname, "upload": "image"},
            "class_type": "LoadImage",
            "_meta": {"title": f"Load Ref {idx}"},
        }
        graph[scale_id] = {
            "inputs": {
                "image": [load_id, 0],
                "upscale_method": "lanczos",
                "megapixels": 1.0,
                "resolution_steps": 16,
            },
            "class_type": "ImageScaleToTotalPixels",
            "_meta": {"title": f"Scale Ref {idx}"},
        }
        graph[enc_id] = {
            "inputs": {"pixels": [scale_id, 0], "vae": ["3", 0]},
            "class_type": "VAEEncode",
            "_meta": {"title": f"Encode Ref {idx}"},
        }
        graph[ref_pos_id] = {
            "inputs": {"conditioning": pos_ref, "latent": [enc_id, 0]},
            "class_type": "ReferenceLatent",
            "_meta": {"title": f"Ref Pos {idx}"},
        }
        graph[ref_neg_id] = {
            "inputs": {"conditioning": neg_ref, "latent": [enc_id, 0]},
            "class_type": "ReferenceLatent",
            "_meta": {"title": f"Ref Neg {idx}"},
        }
        pos_ref = [ref_pos_id, 0]
        neg_ref = [ref_neg_id, 0]

    _set_node_input(graph, "8", "positive", pos_ref)
    _set_node_input(graph, "8", "negative", neg_ref)


def configure_ltx25_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    seed: int,
    duration_sec: float,
    ratio: str = "16:9",
    prefix: str = "video/ltx25",
    image_filename: str | None = None,
    negative_prompt: str | None = None,
    silent_lips: bool = False,
) -> None:
    """Configure `LTX25_T2V_api.json` ou `LTX25_I2V_api.json` (vidéo + audio + upscaler x2)."""
    full_w, full_h = _LTX25_DIMS.get(ratio, (1280, 704))
    half_w, half_h = full_w // 2, full_h // 2
    frames = compute_ltx25_segment_frames(duration_sec)
    clean_prompt = sanitize_diffusion_prompt(prompt)
    if silent_lips:
        clean_prompt = (
            f"{clean_prompt}, {SILENT_LIPS_POSITIVE_TOKENS}. {SILENT_LIPS_AUDIO_LINE}"
        ).strip(" ,")
    _set_node_input(graph, "6", "text", clean_prompt)

    base_neg = (
        negative_prompt.strip()
        if negative_prompt and negative_prompt.strip()
        else str(graph.get("7", {}).get("inputs", {}).get("text") or "")
    )
    if silent_lips:
        base_neg = f"{base_neg}, {SILENT_LIPS_NEGATIVE_TOKENS}".strip(" ,")
    _set_node_input(graph, "7", "text", base_neg)

    _set_node_input(graph, "8", "frame_rate", 24.0)
    _set_node_input(graph, "9", "width", half_w)
    _set_node_input(graph, "9", "height", half_h)
    _set_node_input(graph, "9", "length", frames)
    _set_node_input(graph, "10", "frames_number", frames)
    _set_node_input(graph, "10", "frame_rate", 24.0)
    _set_node_input(graph, "12", "noise_seed", seed)
    _set_node_input(graph, "20", "noise_seed", seed + 1)
    _set_node_input(graph, "28", "fps", 24.0)
    _set_node_input(graph, "29", "filename_prefix", prefix)
    if image_filename:
        _set_node_input(graph, "30", "image", image_filename)
        _set_node_input(graph, "31", "width", full_w)
        _set_node_input(graph, "31", "height", full_h)


def configure_flashvsr_graph(
    graph: dict[str, Any],
    *,
    video_filename: str,
    target_w: int,
    target_h: int,
    prefix: str,
    preset: str = "Balanced (2x Quality)",
    scale: int = 2,
    seed: int = 42,
    has_audio: bool = True,
) -> None:
    """Configure `FlashVSR_Upscale_api.json` avec maintien audio optionnel."""
    _set_node_input(graph, "1", "file", video_filename)
    _set_node_input(graph, "3", "preset", preset)
    _set_node_input(graph, "3", "scale", 4 if scale >= 4 else 2)
    _set_node_input(graph, "3", "unload_model", True)
    _set_node_input(graph, "3", "seed", seed)
    _set_node_input(graph, "4", "width", target_w)
    _set_node_input(graph, "4", "height", target_h)
    _set_node_input(graph, "6", "filename_prefix", prefix)
    if not has_audio:
        if "3" in graph and isinstance(graph["3"].get("inputs"), dict):
            graph["3"]["inputs"].pop("audio", None)
        if "5" in graph and isinstance(graph["5"].get("inputs"), dict):
            graph["5"]["inputs"].pop("audio", None)


def configure_acestep_graph(
    graph: dict[str, Any],
    *,
    tags: str,
    lyrics: str = "[Instrumental]",
    duration_sec: float = 30.0,
    seed: int = 42,
    prefix: str = "audio/acestep_15",
    language: str = "fr",
) -> None:
    """Configure `AceStep15_api.json` pour génération musicale stéréo 8-steps."""
    dur = max(5.0, min(180.0, float(duration_sec)))
    clean_tags = sanitize_diffusion_prompt(tags) or "cinematic soundtrack"
    _set_node_input(graph, "5", "tags", clean_tags)
    _set_node_input(graph, "5", "lyrics", lyrics or "[Instrumental]")
    _set_node_input(graph, "5", "duration", dur)
    _set_node_input(graph, "5", "seed", seed)
    _set_node_input(graph, "5", "language", language if language in {"fr", "en"} else "en")
    _set_node_input(graph, "7", "seconds", dur)
    _set_node_input(graph, "8", "seed", seed)
    _set_node_input(graph, "10", "filename_prefix", prefix)


def create_worker_app(
    model_swapper: ModelSwapper | None = None,
    storage_dir: Path | None = None,
    worker_secret: str | None = None,
    idle_check_interval: float = 1.0,
    model_loaders: dict[str, Any] | None = None,
    simulation_mode: bool | None = None,
) -> FastAPI:
    """Fabrique d'application FastAPI pour le worker Google Colab."""
    swapper = model_swapper or ModelSwapper()
    output_dir = storage_dir or (Path(tempfile.gettempdir()) / "colab_outputs")
    output_dir.mkdir(parents=True, exist_ok=True)
    secret = worker_secret or os.environ.get("COLAB_STUDIO_SECRET")
    loaders = model_loaders or {}
    sim_mode = (
        simulation_mode
        if simulation_mode is not None
        else (os.environ.get("COLAB_STUDIO_SIMULATION", "1" if not loaders else "0") == "1")
    )

    tasks: dict[str, dict[str, Any]] = {}
    cancel_events: dict[str, asyncio.Event] = {}
    background_tasks: set[asyncio.Task[Any]] = set()
    active_chat_cancels: set[str] = set()
    gpu_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop_event = asyncio.Event()

        async def _idle_checker():
            while not stop_event.is_set():
                try:
                    await asyncio.sleep(idle_check_interval)
                    busy = any(t.get("status") == "running" for t in tasks.values())
                    if not busy and not gpu_lock.locked():
                        swapper.check_idle_timeout()
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.debug("Erreur lors de la vérification d'inactivité du worker : %s", exc)

        checker_task = asyncio.create_task(_idle_checker())
        try:
            yield
        finally:
            stop_event.set()
            checker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await checker_task
            for bg_task in list(background_tasks):
                bg_task.cancel()
            if background_tasks:
                await asyncio.gather(*background_tasks, return_exceptions=True)

    app = FastAPI(title="Jeremie AI Studio Worker", version="1.0.0", lifespan=lifespan)

    origins = [f"http://{h}:{p}" for h in ("localhost", "127.0.0.1") for p in (5173, 8000, 8190)]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        """Intercepte les requêtes pour vérifier le secret du worker."""
        if request.method == "OPTIONS":
            return await call_next(request)

        if secret:
            auth = request.headers.get("authorization", "")
            x_sec = request.headers.get("x-colab-secret", "")
            bearer = auth[7:].strip() if auth.startswith("Bearer ") else ""
            authorized = (
                bool(x_sec) and hmac.compare_digest(x_sec, secret)
            ) or (
                bool(bearer) and hmac.compare_digest(bearer, secret)
            )
            if not authorized:
                return JSONResponse(status_code=401, content={"detail": "Non autorisé"})
        return await call_next(request)

    @app.get("/health")
    async def health_check() -> dict[str, Any]:
        """Retourne l'état de santé et la télémétrie GPU/VRAM du worker."""
        return {"status": "ok", **swapper.get_telemetry()}

    @app.get("/models")
    async def list_models() -> list[dict[str, Any]]:
        """Retourne uniquement les modèles locaux réels (ou catalogue complet en simulation)."""
        if sim_mode:
            return AVAILABLE_MODELS
        return await asyncio.to_thread(_discover_local_models)

    def _prepare_pipeline_kwargs(p: InferRequest) -> dict[str, Any]:
        """Convertit les paramètres de requête en arguments pour le pipeline d'inférence."""
        raw = dict(p.parameters)
        ratio = raw.pop("aspectRatio", "1:1")
        raw.pop("duration", None)
        res = raw.pop("resolution", None)
        tbl: dict[str, dict[str, tuple[int, int]]] = {
            "16:9": {
                "512x512": (512, 288),
                "768x768": (768, 432),
                "1024x1024": (1024, 576),
                "480p": (854, 480),
                "720p": (1280, 720),
                "1080p": (1920, 1080),
                "4K": (3840, 2160),
            },
            "9:16": {
                "512x512": (288, 512),
                "768x768": (432, 768),
                "1024x1024": (576, 1024),
                "480p": (480, 854),
                "720p": (720, 1280),
                "1080p": (1080, 1920),
                "4K": (2160, 3840),
            },
            "4:3": {"512x512": (512, 384), "768x768": (768, 576), "1024x1024": (1024, 768)},
            "3:4": {"512x512": (384, 512), "768x768": (576, 768), "1024x1024": (768, 1024)},
            "1:1": {
                "512x512": (512, 512),
                "768x768": (768, 768),
                "1024x1024": (1024, 1024),
                "480p": (480, 480),
                "720p": (720, 720),
                "1080p": (1080, 1080),
            },
        }
        fb = {"16:9": (1024, 576), "9:16": (576, 1024), "4:3": (1024, 768), "3:4": (768, 1024)}
        wh = tbl.get(ratio, {}).get(res) or fb.get(ratio, (1024, 1024))
        kw: dict[str, Any] = {"width": wh[0], "height": wh[1]}
        for key in _ALLOWED_PIPELINE_KWARGS:
            if key in raw and raw[key] is not None:
                kw[key] = raw[key]
        raw_seed = raw.get("seed")
        if isinstance(raw_seed, int) and not isinstance(raw_seed, bool) and raw_seed > 0:
            with contextlib.suppress(ImportError):
                import torch

                kw["generator"] = torch.Generator().manual_seed(raw_seed)
        if p.prompt:
            kw["prompt"] = p.prompt
        if p.negativePrompt:
            kw["negative_prompt"] = p.negativePrompt
        return kw

    @app.post("/models/switch")
    async def switch_model(payload: SwitchModelRequest) -> dict[str, Any]:
        """Charge ou permute le modèle actif en VRAM sous verrou GPU."""
        async with gpu_lock:
            swapper.ensure_model(payload.modelId, load_fn=loaders.get(payload.modelId))
        return {"status": "ok", "activeModel": payload.modelId}

    async def _is_comfyui_available() -> bool:
        """Vérifie si le backend ComfyUI local est actif."""
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                r = await client.get("http://127.0.0.1:8188/system_stats")
                return r.status_code == 200
        except Exception:
            return False

    def _load_workflow_graph(wf_path: Path) -> dict[str, Any]:
        """Charge un workflow JSON depuis le disque."""
        if not wf_path.exists():
            raise FileNotFoundError(f"Workflow introuvable: {wf_path}")
        with open(wf_path, encoding="utf-8") as f:
            return json.load(f)

    async def _extract_last_frame_ffmpeg(mp4_path: Path, output_png_path: Path) -> None:
        """Extrait la dernière image d'un MP4 pour conditionner le plan I2V suivant."""
        from app.services.video_frames import extract_last_frame

        await extract_last_frame(mp4_path, output_png_path)

    async def _submit_and_wait_comfyui(
        graph: dict[str, Any],
        comfy_base: str,
        task_id: str,
        cancel_event: asyncio.Event,
        expected_prefix: str,
    ) -> Path:
        """Soumet un workflow à ComfyUI et attend sa complétion en gérant l'annulation."""
        client_id = f"worker_{task_id}"
        req_body = {"prompt": graph, "client_id": client_id}

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                r = await client.post(f"{comfy_base}/prompt", json=req_body)
                if r.status_code != 200:
                    err_msg = r.text
                    with contextlib.suppress(Exception):
                        err_json = r.json()
                        if "node_errors" in err_json and err_json["node_errors"]:
                            err_msg = str(err_json["node_errors"])
                        elif "error" in err_json:
                            err_msg = str(err_json["error"])
                    raise RuntimeError(f"ComfyUI ({r.status_code}): {err_msg}")
                res = r.json()
            except Exception as exc:
                raise RuntimeError(f"Échec de soumission à ComfyUI ({comfy_base}): {exc}") from exc

        pid = res.get("prompt_id")
        if not pid:
            err = res.get("error") or res.get("node_errors") or "Pas de prompt_id retourné"
            raise RuntimeError(f"Erreur rejet ComfyUI: {err}")

        tasks[task_id]["promptId"] = pid

        poll_count = 0
        while True:
            if cancel_event.is_set():
                async with httpx.AsyncClient(timeout=5.0) as client:
                    with contextlib.suppress(Exception):
                        await client.post(f"{comfy_base}/interrupt")
                raise asyncio.CancelledError("Annulée par l'utilisateur")

            async with httpx.AsyncClient(timeout=5.0) as client:
                try:
                    hr = await client.get(f"{comfy_base}/history/{pid}")
                    hist = hr.json() if hr.status_code == 200 else {}
                except Exception as e:
                    logger.warning("Erreur polling ComfyUI history: %s", e)
                    hist = {}

            if pid in hist:
                item = hist[pid]
                status_obj = item.get("status", {})
                status_str = status_obj.get("status_str", "")
                if status_str != "success":
                    msgs = status_obj.get("messages", [])
                    raise RuntimeError(f"Échec du rendu ComfyUI ({status_str}): {msgs}")

                outputs = item.get("outputs", {})

                def _locate_output(raw_out: dict[str, Any], prefix: str) -> Path | None:
                    comfy_output = _COMFYUI_DIR / "output"
                    for _nid, n_out in raw_out.items():
                        for out_key in ("videos", "images", "audio", "gifs"):
                            entries = n_out.get(out_key) or []
                            if entries:
                                entry = entries[0]
                                subf = entry.get("subfolder", "")
                                fn = entry.get("filename", "")
                                p = comfy_output / subf / fn
                                if p.exists():
                                    return p

                    clean_name = os.path.basename(prefix)
                    for sub_dir, pat in (
                        (comfy_output / "video", f"{clean_name}*.mp4"),
                        (comfy_output / "audio", f"{clean_name}*.*"),
                    ):
                        if sub_dir.is_dir():
                            disk_matches = sorted(
                                sub_dir.glob(pat),
                                key=lambda p: p.stat().st_mtime,
                                reverse=True,
                            )
                            if disk_matches:
                                return disk_matches[0]
                    return None

                found_path = await asyncio.to_thread(_locate_output, outputs, expected_prefix)
                if not found_path:
                    raise FileNotFoundError(f"Rendu ComfyUI introuvable pour {pid}: {outputs}")

                return found_path

            poll_count += 1
            if (
                poll_count % 2 == 0
                and task_id in tasks
                and tasks[task_id].get("status") == "running"
            ):
                cur_prog = tasks[task_id].get("progress", 0)
                seq_idx = tasks[task_id].get("sequenceIndex")
                seq_total = tasks[task_id].get("sequenceTotal", 1)

                if seq_total and seq_total > 1 and seq_idx:
                    seg_floor = int(round((seq_idx - 1) / seq_total * 100))
                    seg_ceiling = int(round((seq_idx - 0.05) / seq_total * 100))
                    target_max = max(seg_floor, seg_ceiling)
                else:
                    target_max = 90

                if cur_prog < target_max:
                    tasks[task_id]["progress"] = min(target_max, cur_prog + 1)

                current_step = str(tasks[task_id].get("step", "") or "")
                if "Plan " not in current_step:
                    tasks[task_id]["step"] = (
                        f"Inférence GPU en cours ({tasks[task_id]['progress']}%)"
                    )
            await asyncio.sleep(1.5)

    async def _execute_comfyui_infer(
        task_id: str,
        payload: InferRequest,
        file_path: Path,
        cancel_event: asyncio.Event,
        *,
        skip_postprocess: bool = False,
    ) -> None:
        """Exécute une inférence réelle sur l'instance ComfyUI locale."""
        comfy_base = "http://127.0.0.1:8188"
        mid = (payload.modelId or "").lower()
        from app.services.audio_weaver import extract_dialogues
        from app.services.task_kind import is_audio_task as _is_audio_task
        from app.services.task_kind import is_video_task as _is_video_task
        from app.services.task_kind import should_weave_audio
        from app.services.video_postprocess import (
            concat_video_segments_ffmpeg,
            interpolate_video_fps_ffmpeg,
            resolve_target_fps,
        )

        is_audio_gen = _is_audio_task(payload.type, payload.modelId, AVAILABLE_MODELS)
        is_video_task = (not is_audio_gen) and _is_video_task(
            payload.type, payload.modelId, AVAILABLE_MODELS
        )
        effective_steps = resolve_effective_steps(payload.parameters, payload.steps, default=25)
        target_fps = resolve_target_fps(payload.parameters, default_fps=48)
        wants_silent_lips = should_use_silent_lips(
            mid, payload.prompt, payload.parameters, payload.type
        )
        char_voice_style = (
            str(payload.parameters.get("characterVoiceStyle")).strip()
            if payload.parameters.get("characterVoiceStyle")
            else None
        )
        raw_voice_sample = payload.parameters.get("characterVoiceSamplePath")
        char_voice_sample = (
            await asyncio.to_thread(
                _resolve_allowed_media_path, str(raw_voice_sample), output_dir
            )
            if raw_voice_sample
            else None
        )
        staged_cleanup_files: list[Path] = []

        async def _postprocess_video_file(
            target_path: Path, prompt_text: str, duration_sec: float
        ) -> None:
            if not is_video_task:
                return
            has_spoken = bool(extract_dialogues(prompt_text))
            if should_weave_audio(
                True,
                str(target_path),
                payload.parameters,
                model_id=mid,
                has_spoken_dialogues=has_spoken,
            ):
                try:
                    from app.services.audio_weaver import weave_audio_into_video_segment

                    await weave_audio_into_video_segment(
                        target_path,
                        prompt_text,
                        duration_sec=duration_sec,
                        cancel_event=cancel_event,
                        voice_style_override=char_voice_style,
                        voice_sample_path=char_voice_sample,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Audio weaver ignoré sur %s : %s", target_path, exc)
            if cancel_event.is_set():
                raise asyncio.CancelledError
            if target_fps:
                await interpolate_video_fps_ffmpeg(
                    target_path,
                    target_fps=target_fps,
                    cancel_event=cancel_event,
                )

        async def _generate_noctq_start_frame(
            prompt_text: str, seed_val: int, neg_prompt: str | None = None
        ) -> str:
            """Génère une 1ʳᵉ image clé locale (NoctQ V4 ou repli FLUX.2 [klein 9B])."""
            noctq_wf = _COMFYUI_DIR / "_setup/noctq/NoctQ_V4_api.json"
            noctq_ready = await asyncio.to_thread(_is_noctq_ready)
            noctq_wf_ok = await asyncio.to_thread(noctq_wf.is_file)
            klein_ready = await asyncio.to_thread(_is_flux2_klein_ready)
            if not noctq_ready and klein_ready:
                flux_wf = _COMFYUI_DIR / "_setup/Flux2Klein9B_api.json"
                kf_prefix = f"keyframe_{task_id}"
                kf_graph = await asyncio.to_thread(_load_workflow_graph, flux_wf)
                configure_flux2_klein_graph(
                    kf_graph,
                    prompt=prompt_text,
                    ratio=ratio,
                    seed=seed_val,
                    steps=4,
                    prefix=kf_prefix,
                )
            elif noctq_wf_ok:
                kf_prefix = f"keyframe_{task_id}"
                kf_graph = await asyncio.to_thread(_load_workflow_graph, noctq_wf)
                clean_kf_prompt = sanitize_diffusion_prompt(prompt_text)
                configure_noctq_graph(
                    kf_graph,
                    prompt=clean_kf_prompt,
                    negative_prompt=(neg_prompt or "").strip() or DEFAULT_NEGATIVE_PROMPT,
                    ratio=ratio,
                    seed=seed_val,
                    steps=min(25, effective_steps),
                    prefix=kf_prefix,
                    for_i2v_bridge=True,
                )
            else:
                raise RuntimeError(
                    "Wan 2.2 requiert une image de départ et NoctQ V4 est introuvable"
                )
            kf_out = await _submit_and_wait_comfyui(
                kf_graph, comfy_base, task_id, cancel_event, kf_prefix
            )
            in_dir = _COMFYUI_DIR / "input"
            await asyncio.to_thread(in_dir.mkdir, parents=True, exist_ok=True)
            staged_name = f"wan_keyframe_{task_id}.png"
            dest_staged = in_dir / staged_name
            await asyncio.to_thread(shutil.copy2, kf_out, dest_staged)
            staged_cleanup_files.append(dest_staged)
            logger.info("1ʳᵉ image clé générée pour chaînage vidéo : %s", staged_name)
            return staged_name

        _video_start_exts = frozenset({".mp4", ".webm", ".mov", ".mkv", ".avi"})

        async def _stage_comfy_start_image(src_str: str | None, *, prefix: str) -> str | None:
            """Résout et copie une image (ou extrait la dernière frame d'une vidéo) pour ComfyUI."""
            if not src_str:
                return None
            src_path = await asyncio.to_thread(_resolve_allowed_media_path, src_str, output_dir)
            if not src_path or not await asyncio.to_thread(src_path.is_file):
                logger.warning("Référence média non résolue sur le disque : %s", src_str)
                return None
            comfy_in = _COMFYUI_DIR / "input"
            await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
            if src_path.suffix.lower() in _video_start_exts:
                staged = f"{prefix}_chain_{task_id}.png"
                dest = comfy_in / staged
                await _extract_last_frame_ffmpeg(src_path, dest)
            else:
                staged = f"{prefix}_{task_id}_{src_path.name}"
                dest = comfy_in / staged
                await asyncio.to_thread(shutil.copy2, src_path, dest)
            staged_cleanup_files.append(dest)
            logger.info("Référence injectée dans ComfyUI : %s -> %s", src_path, dest)
            return staged

        ratio = payload.parameters.get("aspectRatio", "16:9")
        ratio_map = {
            "16:9": "16:9 (Widescreen)",
            "9:16": "9:16 (Portrait Widescreen)",
            "1:1": "1:1 (Square)",
            "4:3": "4:3 (Standard)",
            "3:4": "3:4 (Portrait Standard)",
            "21:9": "21:9 (Ultrawide)",
            "2:3": "2:3 (Portrait Photo)",
            "3:2": "3:2 (Photo)",
        }
        ratio_str = ratio_map.get(ratio, "16:9 (Widescreen)")

        req_seed = getattr(payload, "seed", None) or payload.parameters.get("seed")
        base_seed = (
            req_seed if (req_seed and req_seed > 0) else (secrets.randbelow(899999999) + 100000)
        )

        script_plan_data = payload.parameters.get("scriptPlan")
        script_segments = script_plan_data.get("segments") if script_plan_data else None

        if not script_segments and is_video_task:
            from app.services.story_director import (
                calculate_segments_duration,
                parse_explicit_script_segments,
            )

            _, explicit_segs = parse_explicit_script_segments(payload.prompt)
            if len(explicit_segs) > 1:
                max_seg = 5.0 if ("wan" in mid or "ltx" in mid) else 10.0
                durations = calculate_segments_duration(
                    float(len(explicit_segs) * max_seg), max_seg
                )
                script_segments = [
                    {"index": i + 1, "duration_sec": d, "action_prompt": explicit_segs[i]}
                    for i, d in enumerate(durations)
                ]

        # -----------------------------------------------------------
        # Cas 1 : Chaînage Multi-Plans Séquentiel (T2V -> I2V ...)
        # -----------------------------------------------------------
        if is_video_task and "noctq" not in mid and script_segments and len(script_segments) > 1:
            from app.services.story_director import (
                build_chained_segment_prompt,
                extract_character_profiles,
                infer_scene_overview,
            )

            t2v_path = _COMFYUI_DIR / "_setup/MiniMax_H3_T2V_Heretic_api.json"
            i2v_path = _COMFYUI_DIR / "_setup/MiniMax_H3_I2V_Heretic_api.json"
            ltx_t2v_path = _COMFYUI_DIR / "_setup/LTX25_T2V_api.json"
            ltx_i2v_path = _COMFYUI_DIR / "_setup/LTX25_I2V_api.json"
            wan22_wf_path = _COMFYUI_DIR / "_setup/Wan22_I2V_LightX2V_api.json"
            wan22_ready = "wan" in mid and await asyncio.to_thread(_is_wan22_ready)
            ltx25_avail = await asyncio.to_thread(_is_ltx25_ready)
            h3_weights = await asyncio.to_thread(_resolve_minimax_h3_weights)
            h3_avail = h3_weights is not None
            if "wan" in mid and not wan22_ready and not ltx25_avail:
                raise RuntimeError(
                    "Le workflow Wan 2.2 I2V ou ses poids FP8 sont introuvables "
                    "sur le worker ComfyUI."
                )
            if "ltx" in mid and not ltx25_avail:
                raise RuntimeError(
                    "Le workflow LTX-2.5 22B ou ses poids GGUF sont introuvables "
                    "sur le worker ComfyUI."
                )
            ltx25_ready = ltx25_avail and (
                "ltx" in mid
                or ("wan" in mid and not wan22_ready)
                or (not wan22_ready and not h3_avail)
            )
            if "wan" in mid and not wan22_ready and ltx25_ready:
                logger.info("Wan 2.2 I2V absent sur disque : routage multi-plans vers LTX-2.5 22B.")
            elif "minimax" in mid and not h3_avail and ltx25_ready:
                logger.info("MiniMax H3 absent sur disque : routage multi-plans vers LTX-2.5 22B.")
            comfy_input_dir = _COMFYUI_DIR / "input"
            await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)

            total_segs = len(script_segments)
            prev_frame_filename: str | None = None
            completed_segments: list[dict[str, Any]] = []
            tasks[task_id]["completedSegments"] = completed_segments

            # Extraction et compilation des ancres d'identité des personnages (Module Persistance)
            char_profiles = script_plan_data.get("character_profiles") if script_plan_data else None
            if not char_profiles:
                char_profiles = extract_character_profiles(
                    payload.prompt, [s.get("action_prompt", "") for s in script_segments]
                )

            scene_overview = (
                script_plan_data.get("scene_overview") if script_plan_data else ""
            ) or infer_scene_overview(
                payload.prompt,
                [s.get("action_prompt", "") for s in script_segments],
                char_profiles,
            )

            character_anchors_map: dict[str, Any] = {}
            tasks[task_id]["characterAnchors"] = character_anchors_map

            # Module C : Prise en charge d'une Start Frame initiale fournie par l'utilisateur
            initial_start_frame = payload.references.get("startFrame")
            if initial_start_frame:
                staged_name = await _stage_comfy_start_image(
                    initial_start_frame, prefix="init"
                )
                if staged_name:
                    prev_frame_filename = staged_name

            try:
                for seg_idx, seg in enumerate(script_segments, start=1):
                    if cancel_event.is_set():
                        tasks[task_id]["status"] = "cancelled"
                        tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                        return

                    try:
                        raw_seg_dur = float(seg.get("duration_sec", 10.0))
                    except (TypeError, ValueError):
                        raw_seg_dur = 10.0
                    if not math.isfinite(raw_seg_dur) or raw_seg_dur <= 0:
                        raw_seg_dur = 5.0 if wan22_ready else 10.0
                    seg_dur = min(10.0, max(1.0, raw_seg_dur))
                    seg_action = seg.get("action_prompt", payload.prompt)
                    seg_prefix = f"video/task_{task_id}_part_{seg_idx:03d}"

                    # Construction du prompt enrichi avec ancres de personnages et continuité
                    seg_prompt = build_chained_segment_prompt(
                        seg_idx=seg_idx,
                        total_segs=total_segs,
                        action_prompt=seg_action,
                        scene_overview=scene_overview,
                        char_profiles=char_profiles,
                    )

                    tasks[task_id]["sequenceIndex"] = seg_idx
                    tasks[task_id]["sequenceTotal"] = total_segs
                    actual_seg_dur = (
                        min(5.0, seg_dur) if (wan22_ready or ltx25_ready) else seg_dur
                    )
                    seg_preview = sanitize_diffusion_prompt(seg_action) or seg_action
                    tasks[task_id]["step"] = (
                        f"Plan {seg_idx}/{total_segs} ({actual_seg_dur:.0f}s) :"
                        f" « {seg_preview[:55]} »"
                    )
                    tasks[task_id]["progress"] = int(round((seg_idx - 1) / total_segs * 100))

                    if wan22_ready:
                        if not prev_frame_filename:
                            tasks[task_id]["step"] = (
                                f"Plan {seg_idx}/{total_segs} : 1ʳᵉ image clé via NoctQ V4..."
                            )
                            prev_frame_filename = await _generate_noctq_start_frame(
                                seg_action, base_seed + seg_idx - 1, payload.negativePrompt
                            )
                        graph = await asyncio.to_thread(_load_workflow_graph, wan22_wf_path)
                        configure_wan22_graph(
                            graph,
                            prompt=seg_prompt,
                            start_image_filename=prev_frame_filename,
                            seed=base_seed + seg_idx - 1,
                            duration_sec=actual_seg_dur,
                            ratio=ratio,
                            prefix=seg_prefix,
                            negative_prompt=payload.negativePrompt,
                            silent_lips=wants_silent_lips,
                        )
                    elif ltx25_ready:
                        use_ltx_i2v = bool(prev_frame_filename) and await asyncio.to_thread(
                            ltx_i2v_path.is_file
                        )
                        ltx_wf = ltx_i2v_path if use_ltx_i2v else ltx_t2v_path
                        graph = await asyncio.to_thread(_load_workflow_graph, ltx_wf)
                        configure_ltx25_graph(
                            graph,
                            prompt=seg_prompt,
                            seed=base_seed + seg_idx - 1,
                            duration_sec=min(5.0, seg_dur),
                            ratio=ratio,
                            prefix=seg_prefix,
                            image_filename=prev_frame_filename if use_ltx_i2v else None,
                            negative_prompt=payload.negativePrompt,
                            silent_lips=wants_silent_lips,
                        )
                    elif seg_idx == 1 or not prev_frame_filename:
                        graph = await asyncio.to_thread(_load_workflow_graph, t2v_path)
                        configure_minimax_h3_graph(
                            graph,
                            prompt=seg_prompt,
                            seed=base_seed,
                            duration_sec=seg_dur,
                            ratio_str=ratio_str,
                            prefix=seg_prefix,
                            effective_steps=effective_steps,
                            silent_lips=wants_silent_lips,
                            weights=h3_weights,
                        )
                    else:
                        graph = await asyncio.to_thread(_load_workflow_graph, i2v_path)
                        configure_minimax_h3_graph(
                            graph,
                            prompt=seg_prompt,
                            seed=base_seed,
                            duration_sec=seg_dur,
                            ratio_str=ratio_str,
                            prefix=seg_prefix,
                            effective_steps=effective_steps,
                            image_filename=prev_frame_filename,
                            silent_lips=wants_silent_lips,
                            weights=h3_weights,
                        )

                    try:
                        seg_out = await _submit_and_wait_comfyui(
                            graph, comfy_base, task_id, cancel_event, seg_prefix
                        )
                    except asyncio.CancelledError:
                        tasks[task_id]["status"] = "cancelled"
                        tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                        return

                    # Sauvegarde du fichier vidéo individuel pour ce plan
                    part_filename = f"{file_path.stem}_p{seg_idx:02d}.mp4"
                    part_path = file_path.parent / part_filename
                    await asyncio.to_thread(shutil.copy2, seg_out, part_path)

                    # Post-traitement audio conditionnel + interpolation optique 48 fps
                    try:
                        await _postprocess_video_file(part_path, seg_action, actual_seg_dur)
                    except asyncio.CancelledError:
                        tasks[task_id]["status"] = "cancelled"
                        tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                        return

                    if seg_idx == 1:
                        await asyncio.to_thread(shutil.copy2, part_path, file_path)

                    # Extraction dernière image pour le plan suivant
                    frame_name = f"chain_{task_id}_frame_{seg_idx:03d}.png"
                    frame_path = comfy_input_dir / frame_name
                    await _extract_last_frame_ffmpeg(seg_out, frame_path)
                    staged_cleanup_files.append(frame_path)
                    prev_frame_filename = frame_name

                    # Enregistrement de l'ancre visuelle pour tout personnage apparaissant ici
                    if char_profiles:
                        for cp in char_profiles:
                            if cp.get("first_seen_segment") == seg_idx:
                                cid = cp.get("id", f"char_{seg_idx}")
                                anchor_fname = f"anchor_{task_id}_{cid}.png"
                                anchor_dest = comfy_input_dir / anchor_fname
                                await asyncio.to_thread(shutil.copy2, frame_path, anchor_dest)
                                staged_cleanup_files.append(anchor_dest)

                                # Copie vers uploads si disponible
                                uploads_dir = _STUDIO_UPLOADS_DIR
                                uploads_ok = await asyncio.to_thread(uploads_dir.exists)
                                if uploads_ok:
                                    up_dest = uploads_dir / anchor_fname
                                    await asyncio.to_thread(shutil.copy2, frame_path, up_dest)

                                character_anchors_map[cid] = {
                                    "id": cid,
                                    "label": cp.get("label", "Personnage"),
                                    "description": cp.get("description", ""),
                                    "sourceShotIndex": seg_idx,
                                    "filename": anchor_fname,
                                    "url": f"/api/uploads/{anchor_fname}",
                                }

                    seg_rec = {
                        "index": seg_idx,
                        "total": total_segs,
                        "duration": f"{actual_seg_dur:.0f}s",
                        "prompt": seg_action,
                        "filename": part_filename,
                        "filePath": str(part_path),
                    }
                    completed_segments.append(seg_rec)
                    tasks[task_id]["completedSegments"] = completed_segments
                    tasks[task_id]["characterAnchors"] = character_anchors_map
                    tasks[task_id]["progress"] = int(round(seg_idx / total_segs * 100))

                tasks[task_id]["progress"] = 100
                tasks[task_id]["step"] = f"Tous les {total_segs} plans terminés avec succès"
                tasks[task_id]["characterAnchors"] = character_anchors_map
                return
            finally:
                for spath in staged_cleanup_files:
                    with contextlib.suppress(OSError):
                        await asyncio.to_thread(spath.unlink, missing_ok=True)

        # -----------------------------------------------------------
        # Cas 2 : Génération Standard Simple (Audio, Vidéo ou Image)
        # -----------------------------------------------------------
        if is_audio_gen:
            direct_output_ready = False
            ace_wf = _COMFYUI_DIR / "_setup/AceStep15_api.json"
            if not await asyncio.to_thread(lambda: ace_wf.is_file() and _is_acestep_ready()):
                raise RuntimeError("ACE-Step 1.5 Turbo ou ses poids sont introuvables.")
            graph = await asyncio.to_thread(_load_workflow_graph, ace_wf)
            prefix = f"audio/task_{task_id}"
            dur_raw = str(payload.parameters.get("duration", "30s")).replace("s", "")
            try:
                parsed_audio_dur = float(dur_raw)
                audio_dur = (
                    max(5.0, min(180.0, parsed_audio_dur))
                    if math.isfinite(parsed_audio_dur)
                    else 30.0
                )
            except ValueError:
                audio_dur = 30.0
            lyrics_val = str(payload.parameters.get("lyrics") or "[Instrumental]")
            lang_val = str(payload.parameters.get("language") or "fr")
            configure_acestep_graph(
                graph,
                tags=payload.prompt,
                lyrics=lyrics_val,
                duration_sec=audio_dur,
                seed=base_seed,
                prefix=prefix,
                language=lang_val,
            )
        elif is_video_task and "noctq" not in mid:
            user_img_refs = payload.references.get("imageRefs") or []
            start_frame_ref = payload.references.get("startFrame") or (
                user_img_refs[0] if user_img_refs else None
            )
            staged_i2v_img = await _stage_comfy_start_image(start_frame_ref, prefix="i2v_in")

            dur_raw = str(payload.parameters.get("duration", "5s")).replace("s", "")
            try:
                dur_val = float(dur_raw)
            except ValueError:
                dur_val = 5.0
            if not math.isfinite(dur_val) or dur_val <= 0:
                dur_val = 5.0

            ltx25_avail = await asyncio.to_thread(_is_ltx25_ready)
            if "ltx" in mid and not ltx25_avail:
                raise RuntimeError(
                    "Le workflow LTX-2.5 22B ou ses poids GGUF sont introuvables sur le worker."
                )

            wan22_single_path = _COMFYUI_DIR / "_setup/Wan22_I2V_LightX2V_api.json"
            use_wan22_single = "wan" in mid and await asyncio.to_thread(_is_wan22_ready)
            h3_weights = await asyncio.to_thread(_resolve_minimax_h3_weights)
            h3_avail = h3_weights is not None
            if "wan" in mid and not use_wan22_single and not ltx25_avail:
                raise RuntimeError(
                    "Le workflow Wan 2.2 I2V ou ses poids FP8 sont introuvables "
                    "sur le worker ComfyUI."
                )
            use_ltx25_single = ltx25_avail and (
                "ltx" in mid
                or ("wan" in mid and not use_wan22_single)
                or (not use_wan22_single and not h3_avail)
            )
            if "wan" in mid and not use_wan22_single and use_ltx25_single:
                logger.info("Wan 2.2 I2V absent sur disque : routage vidéo vers LTX-2.5 22B.")
            elif "minimax" in mid and not h3_avail and use_ltx25_single:
                logger.info("MiniMax H3 absent sur disque : routage vidéo vers LTX-2.5 22B.")

            direct_output_ready = False
            if use_ltx25_single:
                ltx_t2v_path = _COMFYUI_DIR / "_setup/LTX25_T2V_api.json"
                ltx_i2v_path = _COMFYUI_DIR / "_setup/LTX25_I2V_api.json"
                ltx_chunks = split_wan_durations(dur_val)
                comfy_input_dir = _COMFYUI_DIR / "input"
                await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)
                if len(ltx_chunks) == 1:
                    use_i2v = bool(staged_i2v_img) and await asyncio.to_thread(
                        ltx_i2v_path.is_file
                    )
                    graph = await asyncio.to_thread(
                        _load_workflow_graph, ltx_i2v_path if use_i2v else ltx_t2v_path
                    )
                    prefix = f"video/task_{task_id}"
                    configure_ltx25_graph(
                        graph,
                        prompt=payload.prompt,
                        seed=base_seed,
                        duration_sec=ltx_chunks[0],
                        ratio=ratio,
                        prefix=prefix,
                        image_filename=staged_i2v_img if use_i2v else None,
                        negative_prompt=payload.negativePrompt,
                        silent_lips=wants_silent_lips,
                    )
                else:
                    curr_frame = staged_i2v_img
                    with tempfile.TemporaryDirectory(prefix=f"ltx_chunks_{task_id}_") as ltx_tmp:
                        ltx_tmp_dir = Path(ltx_tmp)
                        ltx_paths: list[Path] = []
                        total_chunks = len(ltx_chunks)
                        for c_idx, c_dur in enumerate(ltx_chunks, start=1):
                            if cancel_event.is_set():
                                tasks[task_id]["status"] = "cancelled"
                                tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                                return
                            tasks[task_id]["step"] = (
                                f"LTX-2.5 segment {c_idx}/{total_chunks} ({c_dur:.0f}s)..."
                            )
                            tasks[task_id]["progress"] = min(
                                90, int(round(15 + (c_idx - 1) / total_chunks * 70))
                            )
                            use_i2v = bool(curr_frame) and await asyncio.to_thread(
                                ltx_i2v_path.is_file
                            )
                            c_graph = await asyncio.to_thread(
                                _load_workflow_graph, ltx_i2v_path if use_i2v else ltx_t2v_path
                            )
                            c_prefix = f"video/task_{task_id}_c{c_idx:02d}"
                            configure_ltx25_graph(
                                c_graph,
                                prompt=payload.prompt,
                                seed=base_seed + c_idx - 1,
                                duration_sec=c_dur,
                                ratio=ratio,
                                prefix=c_prefix,
                                image_filename=curr_frame if use_i2v else None,
                                negative_prompt=payload.negativePrompt,
                                silent_lips=wants_silent_lips,
                            )
                            chunk_out = await _submit_and_wait_comfyui(
                                c_graph, comfy_base, task_id, cancel_event, c_prefix
                            )
                            local_chunk = ltx_tmp_dir / f"chunk_{c_idx:02d}.mp4"
                            await asyncio.to_thread(shutil.copy2, chunk_out, local_chunk)
                            ltx_paths.append(local_chunk)
                            if c_idx < total_chunks:
                                chain_name = f"chain_ltx_{task_id}_c{c_idx:02d}.png"
                                chain_dest = comfy_input_dir / chain_name
                                await _extract_last_frame_ffmpeg(chunk_out, chain_dest)
                                staged_cleanup_files.append(chain_dest)
                                curr_frame = chain_name
                        merged_ok = await concat_video_segments_ffmpeg(
                            ltx_paths, file_path, cancel_event=cancel_event
                        )
                        if not merged_ok:
                            raise RuntimeError("Échec d'assemblage des segments LTX-2.5 chaînés")
                    direct_output_ready = True
            elif use_wan22_single:
                if not staged_i2v_img:
                    tasks[task_id]["step"] = "Génération de la 1ʳᵉ image clé via NoctQ V4..."
                    tasks[task_id]["progress"] = 12
                    staged_i2v_img = await _generate_noctq_start_frame(
                        payload.prompt, base_seed, payload.negativePrompt
                    )

                chunk_durations = split_wan_durations(dur_val)
                comfy_input_dir = _COMFYUI_DIR / "input"
                await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)
                if len(chunk_durations) == 1:
                    graph = await asyncio.to_thread(_load_workflow_graph, wan22_single_path)
                    prefix = f"video/task_{task_id}"
                    configure_wan22_graph(
                        graph,
                        prompt=payload.prompt,
                        start_image_filename=staged_i2v_img,
                        seed=base_seed,
                        duration_sec=chunk_durations[0],
                        ratio=ratio,
                        prefix=prefix,
                        negative_prompt=payload.negativePrompt,
                        silent_lips=wants_silent_lips,
                    )
                else:
                    curr_frame = staged_i2v_img
                    with tempfile.TemporaryDirectory(prefix=f"wan_chunks_{task_id}_") as chunk_tmp:
                        chunk_tmp_dir = Path(chunk_tmp)
                        chunk_paths: list[Path] = []
                        total_chunks = len(chunk_durations)
                        for c_idx, c_dur in enumerate(chunk_durations, start=1):
                            if cancel_event.is_set():
                                tasks[task_id]["status"] = "cancelled"
                                tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                                return
                            tasks[task_id]["step"] = (
                                f"Wan 2.2 segment {c_idx}/{total_chunks} ({c_dur:.0f}s)..."
                            )
                            tasks[task_id]["progress"] = min(
                                90, int(round(15 + (c_idx - 1) / total_chunks * 70))
                            )
                            c_graph = await asyncio.to_thread(
                                _load_workflow_graph, wan22_single_path
                            )
                            c_prefix = f"video/task_{task_id}_c{c_idx:02d}"
                            configure_wan22_graph(
                                c_graph,
                                prompt=payload.prompt,
                                start_image_filename=curr_frame,
                                seed=base_seed + c_idx - 1,
                                duration_sec=c_dur,
                                ratio=ratio,
                                prefix=c_prefix,
                                negative_prompt=payload.negativePrompt,
                                silent_lips=wants_silent_lips,
                            )
                            try:
                                chunk_out = await _submit_and_wait_comfyui(
                                    c_graph, comfy_base, task_id, cancel_event, c_prefix
                                )
                            except asyncio.CancelledError:
                                tasks[task_id]["status"] = "cancelled"
                                tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                                return
                            local_chunk = chunk_tmp_dir / f"chunk_{c_idx:02d}.mp4"
                            await asyncio.to_thread(shutil.copy2, chunk_out, local_chunk)
                            chunk_paths.append(local_chunk)
                            if c_idx < total_chunks:
                                chain_frame_name = f"chain_{task_id}_c{c_idx:02d}.png"
                                chain_dest = comfy_input_dir / chain_frame_name
                                await _extract_last_frame_ffmpeg(chunk_out, chain_dest)
                                staged_cleanup_files.append(chain_dest)
                                curr_frame = chain_frame_name
                        merged_ok = await concat_video_segments_ffmpeg(
                            chunk_paths, file_path, cancel_event=cancel_event
                        )
                        if not merged_ok:
                            raise RuntimeError(
                                "Échec d'assemblage des segments Wan 2.2 chaînés"
                            )
                    direct_output_ready = True
            elif staged_i2v_img:
                wf_path = _COMFYUI_DIR / "_setup/MiniMax_H3_I2V_Heretic_api.json"
                graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                prefix = f"video/task_{task_id}"
                configure_minimax_h3_graph(
                    graph,
                    prompt=payload.prompt,
                    seed=base_seed,
                    duration_sec=dur_val,
                    ratio_str=ratio_str,
                    prefix=prefix,
                    effective_steps=effective_steps,
                    image_filename=staged_i2v_img,
                    silent_lips=wants_silent_lips,
                    weights=h3_weights,
                )
            else:
                wf_path = _COMFYUI_DIR / "_setup/MiniMax_H3_T2V_Heretic_api.json"
                graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                prefix = f"video/task_{task_id}"
                configure_minimax_h3_graph(
                    graph,
                    prompt=payload.prompt,
                    seed=base_seed,
                    duration_sec=dur_val,
                    ratio_str=ratio_str,
                    prefix=prefix,
                    effective_steps=effective_steps,
                    silent_lips=wants_silent_lips,
                    weights=h3_weights,
                )
        else:
            direct_output_ready = False
            raw_refs = list(
                dict.fromkeys(
                    [
                        *(payload.references.get("imageRefs") or []),
                        *(
                            [payload.references.get("startFrame")]
                            if payload.references.get("startFrame")
                            else []
                        ),
                    ]
                )
            )[:4]
            staged_refs: list[str] = []
            for ref_idx, ref_val in enumerate(raw_refs, start=1):
                staged_name = await _stage_comfy_start_image(
                    ref_val, prefix=f"noctq_in_{ref_idx}"
                )
                if staged_name and staged_name not in staged_refs:
                    staged_refs.append(staged_name)
            staged_img_name = staged_refs[0] if staged_refs else None

            user_neg = (payload.negativePrompt or "").strip()
            effective_neg = user_neg if user_neg else DEFAULT_NEGATIVE_PROMPT

            has_zimage = await asyncio.to_thread(_is_zimage_turbo_ready)
            has_klein = await asyncio.to_thread(_is_flux2_klein_ready)
            has_noctq = await asyncio.to_thread(_is_noctq_ready)
            kontext_wf = _COMFYUI_DIR / "_setup/Flux1_Kontext_Dev_Edit_api.json"
            has_kontext = await asyncio.to_thread(
                lambda: ("kontext" in mid or "flux" in mid)
                and kontext_wf.is_file()
                and (
                    _COMFYUI_DIR
                    / "models/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors"
                ).is_file()
                and (_COMFYUI_DIR / "models/vae/ae.safetensors").is_file()
            )
            noctq_turbo_wf = _COMFYUI_DIR / "_setup/noctq/NoctQ_V4_Turbo_api.json"
            has_noctq_turbo = await asyncio.to_thread(
                lambda: noctq_turbo_wf.is_file()
                and (
                    _COMFYUI_DIR
                    / "models/loras/qwen_image_2.1_turbo_lora_avg_rank_178_bf16.safetensors"
                ).is_file()
            )

            is_zimage_req = "z-image" in mid or "zimage" in mid
            is_klein_req = "klein" in mid or "flux-2" in mid or "flux2" in mid or (
                "flux" in mid and "kontext" not in mid
            )

            clean_image_prompt = sanitize_diffusion_prompt(payload.prompt)
            use_klein = has_klein and (
                is_klein_req
                or (
                    not (is_zimage_req and has_zimage and not staged_refs)
                    and not (len(staged_refs) == 1 and staged_img_name and has_kontext)
                    and not has_noctq
                )
            )
            if is_zimage_req and has_zimage and not staged_refs:
                wf_path = _COMFYUI_DIR / "_setup/ZImageTurbo_api.json"
                graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                prefix = f"task_{task_id}"
                configure_zimage_turbo_graph(
                    graph,
                    prompt=payload.prompt,
                    ratio=ratio,
                    seed=base_seed,
                    steps=effective_steps if effective_steps <= 12 else 8,
                    prefix=prefix,
                )
            elif use_klein:
                if not is_klein_req:
                    logger.info(
                        "Modèle image '%s' absent sur disque : routage vers FLUX.2 [klein 9B].",
                        payload.modelId,
                    )
                wf_path = _COMFYUI_DIR / "_setup/Flux2Klein9B_api.json"
                graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                prefix = f"task_{task_id}"
                configure_flux2_klein_graph(
                    graph,
                    prompt=payload.prompt,
                    ratio=ratio,
                    seed=base_seed,
                    steps=effective_steps if effective_steps <= 12 else 4,
                    prefix=prefix,
                    image_filenames=staged_refs,
                )
            elif len(staged_refs) == 1 and staged_img_name and has_kontext:
                graph = await asyncio.to_thread(_load_workflow_graph, kontext_wf)
                if "4" in graph:
                    graph["4"]["inputs"]["image"] = staged_img_name
                if "7" in graph:
                    graph["7"]["inputs"]["text"] = clean_image_prompt
                if "11" in graph:
                    graph["11"]["inputs"]["seed"] = base_seed
                    graph["11"]["inputs"]["steps"] = min(35, effective_steps)
                if "13" in graph:
                    graph["13"]["inputs"]["filename_prefix"] = f"task_{task_id}"
                prefix = f"task_{task_id}"
            elif staged_refs:
                wf_path = _COMFYUI_DIR / "_setup/noctq/NoctQ_V4_Edit_Direct_api.json"
                graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                prefix = f"task_{task_id}"
                configure_noctq_multiref_edit_graph(
                    graph,
                    prompt=payload.prompt,
                    negative_prompt=effective_neg,
                    image_filenames=staged_refs,
                    ratio=ratio,
                    seed=base_seed,
                    steps=effective_steps,
                    prefix=prefix,
                )
            elif effective_steps <= 8 and has_noctq_turbo:
                graph = await asyncio.to_thread(_load_workflow_graph, noctq_turbo_wf)
                prefix = f"task_{task_id}"
                configure_noctq_graph(
                    graph,
                    prompt=payload.prompt,
                    negative_prompt=effective_neg,
                    ratio=ratio,
                    seed=base_seed,
                    steps=max(4, min(8, effective_steps)),
                    prefix=prefix,
                )
            else:
                wf_path = _COMFYUI_DIR / "_setup/noctq/NoctQ_V4_api.json"
                graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                prefix = f"task_{task_id}"
                configure_noctq_graph(
                    graph,
                    prompt=payload.prompt,
                    negative_prompt=effective_neg,
                    ratio=ratio,
                    seed=base_seed,
                    steps=min(50, effective_steps),
                    prefix=prefix,
                )

        try:
            if not direct_output_ready:
                single_out = await _submit_and_wait_comfyui(
                    graph, comfy_base, task_id, cancel_event, prefix
                )
                await asyncio.to_thread(shutil.copy2, single_out, file_path)
        finally:
            for spath in staged_cleanup_files:
                with contextlib.suppress(OSError):
                    await asyncio.to_thread(spath.unlink, missing_ok=True)

        if is_video_task and "noctq" not in mid and not skip_postprocess:
            video_dur = dur_val if "dur_val" in locals() else 5.0
            try:
                await _postprocess_video_file(file_path, payload.prompt, video_dur)
            except asyncio.CancelledError:
                tasks[task_id]["status"] = "cancelled"
                tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                return
        tasks[task_id]["progress"] = 100

    async def _execute_upscale_infer(
        task_id: str,
        payload: InferRequest,
        file_path: Path,
        cancel_event: asyncio.Event,
    ) -> None:
        """Exécute un upscaling 4K réel via ComfyUI (SeedVR2 / UltraSharpV2) ou FFmpeg."""
        tasks[task_id]["status"] = "running"
        tasks[task_id]["progress"] = 15
        tasks[task_id]["step"] = "Localisation et analyse du média source..."

        def _locate_source(raw_source: str, fallback_fn: str | None) -> Path | None:
            return _resolve_allowed_media_path(
                raw_source, output_dir, extra_candidates=(fallback_fn,)
            )

        src_raw = (
            payload.references.get("upscaleSource")
            or (payload.references.get("videoRefs") or [None])[0]
            or (payload.references.get("imageRefs") or [None])[0]
            or ""
        )
        src_fn = payload.references.get("upscaleSourceFilename")

        source_file = await asyncio.to_thread(_locate_source, src_raw, src_fn)
        if not source_file:
            raise FileNotFoundError(
                f"Média source introuvable sur disque pour l'upscale: {src_raw or src_fn}"
            )

        src_suffix = source_file.suffix.lower()
        is_video = src_suffix in {".mp4", ".mov", ".webm", ".mkv", ".avi"}

        from app.services.video_postprocess import probe_video_info

        src_info = await probe_video_info(source_file)
        src_w = int(src_info.get("width") or 0)
        src_h = int(src_info.get("height") or 0)

        res_param = (payload.parameters.get("resolution") or "4K").upper()
        aspect_ratio = payload.parameters.get("aspectRatio") or "16:9"
        target_w, target_h = compute_upscale_dimensions(
            res_param, aspect_ratio, src_w, src_h, seedvr2=False
        )

        # CAS A : Vidéo (FlashVSR 1.1 Streaming, SeedVR2 7B/3B Diffusion 1-Step, ou FFmpeg)
        if is_video:
            from app.services.video_postprocess import (
                concat_video_segments_ffmpeg,
                resolve_ffmpeg_bin,
                run_subprocess_cancellable,
            )

            src_dur = float(src_info.get("duration") or 0.0)
            src_fps = float(src_info.get("fps") or 24.0)
            est_frames = int(src_info.get("nb_frames") or 0) or int(
                round(src_dur * max(src_fps, 16.0))
            )
            mid_up = (payload.modelId or "").lower()
            comfy_base = "http://127.0.0.1:8188"

            async def _run_chunked_video_upscale(
                *,
                engine_name: str,
                wf_path: Path,
                stage_prefix: str,
                out_w: int,
                out_h: int,
                timeout_sec: float,
                should_chunk: bool,
                chunk_sec: float,
                min_frames: int,
                configure_clip: Any,
            ) -> None:
                comfy_in = _COMFYUI_DIR / "input"
                await asyncio.to_thread(comfy_in.mkdir, parents=True, exist_ok=True)
                ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)

                async def _run_on_clip(
                    clip_path: Path,
                    out_mp4: Path,
                    suffix_tag: str,
                    clip_has_audio: bool,
                ) -> None:
                    in_vname = f"{stage_prefix}_in_{task_id}_{suffix_tag}{clip_path.suffix}"
                    staged_in = comfy_in / in_vname
                    await asyncio.to_thread(shutil.copy2, clip_path, staged_in)
                    try:
                        graph = await asyncio.to_thread(_load_workflow_graph, wf_path)
                        clip_prefix = f"video/{stage_prefix}_{task_id}_{suffix_tag}"
                        configure_clip(graph, in_vname, clip_prefix, clip_has_audio)
                        try:
                            seg_out = await asyncio.wait_for(
                                _submit_and_wait_comfyui(
                                    graph, comfy_base, task_id, cancel_event, clip_prefix
                                ),
                                timeout=timeout_sec,
                            )
                        except TimeoutError as exc:
                            async with httpx.AsyncClient(timeout=5.0) as ic:
                                with contextlib.suppress(Exception):
                                    await ic.post(f"{comfy_base}/interrupt")
                            raise RuntimeError(
                                f"Délai {engine_name} dépassé sur {suffix_tag} "
                                f"(>{int(timeout_sec)}s)"
                            ) from exc
                        await asyncio.to_thread(shutil.copy2, seg_out, out_mp4)
                    finally:
                        with contextlib.suppress(OSError):
                            await asyncio.to_thread(staged_in.unlink, missing_ok=True)

                with tempfile.TemporaryDirectory(prefix=f"{stage_prefix}_chunks_") as tmp_str:
                    tmp_dir = Path(tmp_str)
                    merged_mp4 = tmp_dir / f"{stage_prefix}_merged.mp4"
                    chunks = (
                        _split_upscale_chunks(
                            src_dur,
                            chunk_sec=chunk_sec,
                            src_fps=src_fps,
                            min_frames=min_frames,
                        )
                        if should_chunk
                        else []
                    )
                    if len(chunks) > 1:
                        up_parts: list[Path] = []
                        n_chunks = len(chunks)
                        for idx, (start_t, span_t) in enumerate(chunks):
                            if cancel_event.is_set():
                                raise asyncio.CancelledError("Annulé par l'utilisateur")
                            tasks[task_id]["step"] = (
                                f"{engine_name} tranche {idx + 1}/{n_chunks}"
                                f" ({out_w}x{out_h})..."
                            )
                            tasks[task_id]["progress"] = 12 + int(75 * idx / n_chunks)
                            raw_part = tmp_dir / f"in_{idx:02d}.mp4"
                            split_cmd = [
                                ffmpeg_bin,
                                "-nostdin",
                                "-y",
                                "-ss",
                                f"{start_t:.3f}",
                                "-t",
                                f"{span_t:.3f}",
                                "-i",
                                str(source_file),
                                "-an",
                                "-c:v",
                                "libx264",
                                "-pix_fmt",
                                "yuv420p",
                                "-preset",
                                "ultrafast",
                                "-crf",
                                "12",
                                str(raw_part),
                            ]
                            sp_rc, _, sp_err, _ = await run_subprocess_cancellable(
                                split_cmd, timeout_sec=180.0, cancel_event=cancel_event
                            )
                            raw_ok = await asyncio.to_thread(raw_part.is_file)
                            if sp_rc != 0 or not raw_ok:
                                raise RuntimeError(
                                    f"Échec découpage {engine_name} tranche {idx + 1}: "
                                    f"{sp_err[:200]}"
                                )
                            out_part = tmp_dir / f"up_{idx:02d}.mp4"
                            await _run_on_clip(
                                raw_part, out_part, f"c{idx:02d}", clip_has_audio=False
                            )
                            up_parts.append(out_part)

                        tasks[task_id]["step"] = f"Assemblage {engine_name} et remux audio HD..."
                        tasks[task_id]["progress"] = 90
                        video_only_mp4 = tmp_dir / f"{stage_prefix}_video_only.mp4"
                        merged_ok = await concat_video_segments_ffmpeg(
                            up_parts, video_only_mp4, cancel_event=cancel_event
                        )
                        if not merged_ok or not await asyncio.to_thread(video_only_mp4.is_file):
                            raise RuntimeError(f"Échec assemblage des tranches {engine_name}")
                        mux_cmd = [
                            ffmpeg_bin,
                            "-nostdin",
                            "-y",
                            "-i",
                            str(video_only_mp4),
                            "-i",
                            str(source_file),
                            "-map",
                            "0:v:0",
                            "-map",
                            "1:a?",
                            "-c:v",
                            "copy",
                            "-c:a",
                            "aac",
                            "-b:a",
                            "192k",
                            "-shortest",
                            str(merged_mp4),
                        ]
                        mp_rc, _, _, _ = await run_subprocess_cancellable(
                            mux_cmd, timeout_sec=180.0, cancel_event=cancel_event
                        )
                        if mp_rc != 0 or not await asyncio.to_thread(merged_mp4.is_file):
                            await asyncio.to_thread(shutil.copy2, video_only_mp4, merged_mp4)
                    else:
                        tasks[task_id]["step"] = (
                            f"Super-résolution {engine_name} ({out_w}x{out_h})..."
                        )
                        tasks[task_id]["progress"] = 25
                        await _run_on_clip(
                            source_file,
                            merged_mp4,
                            "full",
                            clip_has_audio=bool(src_info.get("has_audio")),
                        )

                    if res_param in {"4K", "2160P", "8K"} and target_w > out_w:
                        tasks[task_id]["step"] = (
                            f"Finalisation {res_param} ({target_w}x{target_h})"
                            f" après {engine_name}..."
                        )
                        tasks[task_id]["progress"] = 95
                        fin_cmd = [
                            ffmpeg_bin,
                            "-nostdin",
                            "-y",
                            "-i",
                            str(merged_mp4),
                            "-vf",
                            f"scale=w={target_w}:h={target_h}:flags=lanczos+accurate_rnd",
                            "-c:v",
                            "libx264",
                            "-pix_fmt",
                            "yuv420p",
                            "-preset",
                            "veryfast",
                            "-crf",
                            "16",
                            "-c:a",
                            "copy",
                            str(file_path),
                        ]
                        fp_rc, _, _, _ = await run_subprocess_cancellable(
                            fin_cmd, timeout_sec=300.0, cancel_event=cancel_event
                        )
                        fin_ok = await asyncio.to_thread(file_path.is_file)
                        if fp_rc != 0 or not fin_ok:
                            await asyncio.to_thread(shutil.copy2, merged_mp4, file_path)
                    else:
                        await asyncio.to_thread(shutil.copy2, merged_mp4, file_path)

                tasks[task_id]["progress"] = 100
                tasks[task_id]["step"] = f"Rendu {engine_name} {res_param} terminé avec succès"

            # A1 : FlashVSR 1.1 Streaming (requiert >= 21 frames natifs, repli si SeedVR2 absent)
            seedvr_unet = await asyncio.to_thread(_resolve_seedvr2_unet, mid_up)
            flashvsr_wf = _COMFYUI_DIR / "_setup/FlashVSR_Upscale_api.json"
            can_flashvsr = await asyncio.to_thread(
                lambda: ("flashvsr" in mid_up or ("seedvr" in mid_up and seedvr_unet is None))
                and _is_flashvsr_ready()
                and est_frames >= 21
            )
            if can_flashvsr and await _is_comfyui_available():
                try:
                    vsr_scale = 4 if (res_param in {"4K", "2160P", "8K"} and src_w <= 640) else 2
                    vsr_w, vsr_h = (
                        (target_w, target_h)
                        if vsr_scale >= 4
                        else compute_upscale_dimensions(
                            res_param, aspect_ratio, src_w, src_h, seedvr2=True
                        )
                    )
                    vsr_preset = (
                        "Long Video (Low VRAM)" if est_frames > 120 else "Balanced (2x Quality)"
                    )

                    def _cfg_flashvsr(
                        g: dict[str, Any], in_vn: str, pref: str, clip_audio: bool
                    ) -> None:
                        configure_flashvsr_graph(
                            g,
                            video_filename=in_vn,
                            target_w=vsr_w,
                            target_h=vsr_h,
                            prefix=pref,
                            preset=vsr_preset,
                            scale=vsr_scale,
                            seed=payload.parameters.get("seed") or 42,
                            has_audio=clip_audio,
                        )

                    await _run_chunked_video_upscale(
                        engine_name="FlashVSR 1.1",
                        wf_path=flashvsr_wf,
                        stage_prefix="flashvsr",
                        out_w=vsr_w,
                        out_h=vsr_h,
                        timeout_sec=420.0,
                        should_chunk=(src_dur > 6.5 and est_frames > 140),
                        chunk_sec=4.0,
                        min_frames=22,
                        configure_clip=_cfg_flashvsr,
                    )
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Repli SeedVR2/FFmpeg après FlashVSR 1.1 : %s", exc)

            # A2 : SeedVR2 Diffusion (7B Sharp INT8 ou 3B FP8)
            seedvr_wf = _COMFYUI_DIR / "_setup/SeedVR2_Video_Upscale_api.json"
            can_seedvr = ("seedvr" in mid_up or "flashvsr" in mid_up) and seedvr_unet is not None
            if can_seedvr and await _is_comfyui_available():
                try:
                    seed_w, seed_h = compute_upscale_dimensions(
                        res_param, aspect_ratio, src_w, src_h, seedvr2=True
                    )

                    def _cfg_seedvr(
                        g: dict[str, Any], in_vn: str, pref: str, _clip_audio: bool
                    ) -> None:
                        if "1" in g and seedvr_unet:
                            g["1"]["inputs"]["unet_name"] = seedvr_unet
                        if "3" in g:
                            g["3"]["inputs"]["file"] = in_vn
                        if "5" in g:
                            g["5"]["inputs"]["width"] = seed_w
                            g["5"]["inputs"]["height"] = seed_h
                        if "8" in g:
                            g["8"]["inputs"]["chunking_mode"] = "auto"
                        if "92" in g:
                            g["92"]["inputs"]["filename_prefix"] = pref

                    await _run_chunked_video_upscale(
                        engine_name="SeedVR2",
                        wf_path=seedvr_wf,
                        stage_prefix="seedvr2",
                        out_w=seed_w,
                        out_h=seed_h,
                        timeout_sec=480.0,
                        should_chunk=(src_dur > 4.5),
                        chunk_sec=3.5,
                        min_frames=16,
                        configure_clip=_cfg_seedvr,
                    )
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Repli FFmpeg 4K après SeedVR2: %s", exc)

            tasks[task_id]["step"] = (
                f"Upscaling vidéo {res_param} ({target_w}x{target_h}) via FFmpeg..."
            )
            tasks[task_id]["progress"] = 30

            ffmpeg_bin = await asyncio.to_thread(resolve_ffmpeg_bin)
            filter_str = (
                f"scale=w={target_w}:h={target_h}:flags=lanczos+accurate_rnd+full_chroma_int+full_chroma_inp,"
                f"unsharp=5:5:0.8:5:5:0.0"
            )
            cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-y",
                "-i",
                str(source_file),
                "-vf",
                filter_str,
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-c:a",
                "copy",
                str(file_path),
            ]
            rc, _, stderr_txt, _ = await run_subprocess_cancellable(
                cmd, timeout_sec=600.0, cancel_event=cancel_event
            )
            out_exists = await asyncio.to_thread(file_path.exists)
            if rc != 0 or not out_exists:
                raise RuntimeError(f"Échec de l'encodage vidéo 4K: {stderr_txt}")

            tasks[task_id]["progress"] = 100
            tasks[task_id]["step"] = f"Rendu {res_param} 4K terminé avec succès"
            return

        # CAS B : Image (ComfyUI 4x-UltraSharpV2 ou RealESRGAN x4)
        ultrasharp_path = _COMFYUI_DIR / "models/upscale_models/4x-UltraSharpV2.safetensors"
        has_ultrasharp = await asyncio.to_thread(ultrasharp_path.is_file)
        upscale_model_name = (
            "4x-UltraSharpV2.safetensors" if has_ultrasharp else "RealESRGAN_x4plus.pth"
        )
        tasks[task_id]["step"] = f"Upscaling image haute fidélité ({upscale_model_name})..."
        tasks[task_id]["progress"] = 25

        comfy_base = "http://127.0.0.1:8188"
        comfy_input_dir = _COMFYUI_DIR / "input"
        await asyncio.to_thread(comfy_input_dir.mkdir, parents=True, exist_ok=True)

        input_img_name = f"upscale_{task_id}_{source_file.name}"
        comfy_dest_img = comfy_input_dir / input_img_name
        await asyncio.to_thread(shutil.copy2, source_file, comfy_dest_img)

        graph = {
            "1": {"inputs": {"image": input_img_name}, "class_type": "LoadImage"},
            "2": {
                "inputs": {"model_name": upscale_model_name},
                "class_type": "UpscaleModelLoader",
            },
            "3": {
                "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]},
                "class_type": "ImageUpscaleWithModel",
            },
            "4": {
                "inputs": {
                    "filename_prefix": f"upscale/task_{task_id}",
                    "images": ["3", 0],
                },
                "class_type": "SaveImage",
            },
        }

        try:
            seg_out = await _submit_and_wait_comfyui(
                graph, comfy_base, task_id, cancel_event, f"upscale/task_{task_id}"
            )
            await asyncio.to_thread(shutil.copy2, seg_out, file_path)
            tasks[task_id]["progress"] = 100
            tasks[task_id]["step"] = "Upscale image terminé avec succès"
        finally:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(comfy_dest_img.unlink, missing_ok=True)

    async def _execute_lipsync_infer(
        task_id: str,
        payload: InferRequest,
        file_path: Path,
        cancel_event: asyncio.Event,
    ) -> None:
        """Exécute un doublage vidéo ou animation portrait Lip Sync (InfiniteTalk / LatentSync)."""
        from app.services.lipsync_dubber import (
            dub_video_with_audio_or_speech,
            render_portrait_lipsync_video,
        )

        tasks[task_id]["status"] = "running"
        tasks[task_id]["progress"] = 15
        tasks[task_id]["step"] = "Analyse des pistes média (vidéo / portrait / voix)..."

        def _locate_media(raw_val: str | None) -> Path | None:
            return _resolve_allowed_media_path(
                raw_val, output_dir, prefix_match=True
            )

        vid_refs = payload.references.get("videoRefs") or []
        img_refs = payload.references.get("imageRefs") or []
        aud_refs = payload.references.get("audioRefs") or []
        start_ref = payload.references.get("startFrame")

        raw_visual = (
            (vid_refs[0] if vid_refs else None)
            or (img_refs[0] if img_refs else None)
            or start_ref
        )
        raw_audio = aud_refs[0] if aud_refs else None

        visual_file = await asyncio.to_thread(_locate_media, raw_visual)
        audio_file = await asyncio.to_thread(_locate_media, raw_audio)

        talking_style = str(payload.parameters.get("talkingStyle", "Stable"))
        char_voice_style = (
            str(payload.parameters.get("characterVoiceStyle")).strip()
            if payload.parameters.get("characterVoiceStyle")
            else None
        )
        raw_voice_sample = payload.parameters.get("characterVoiceSamplePath")
        char_voice_sample = (
            await asyncio.to_thread(
                _resolve_allowed_media_path, str(raw_voice_sample), output_dir
            )
            if raw_voice_sample
            else None
        )
        dur_raw = str(payload.parameters.get("duration", "5s")).replace("s", "")
        try:
            dur_val = float(dur_raw)
        except ValueError:
            dur_val = 5.0

        is_visual_video = bool(
            visual_file
            and visual_file.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv", ".avi"}
        )

        if is_visual_video and visual_file is not None:
            tasks[task_id]["progress"] = 45
            tasks[task_id]["step"] = (
                f"Synchronisation labiale LatentSync sur {visual_file.name}..."
            )
            await dub_video_with_audio_or_speech(
                source_video=visual_file,
                output_video=file_path,
                prompt_text=payload.prompt,
                audio_source=audio_file,
                talking_style=talking_style,
                require_neural=not sim_mode,
                voice_style_override=char_voice_style,
                voice_sample_path=char_voice_sample,
                cancel_event=cancel_event,
            )
            tasks[task_id]["progress"] = 100
            tasks[task_id]["step"] = "Doublage vidéo Lip Sync terminé avec succès"
            return

        mid_ls = (payload.modelId or "").lower()
        prefer_infinitetalk = mid_ls == "infinitetalk"
        prefer_wan_s2v = "s2v" in mid_ls

        comfy_ok = await _is_comfyui_available()
        if comfy_ok and visual_file is not None and await asyncio.to_thread(visual_file.is_file):
            tasks[task_id]["progress"] = 25
            tasks[task_id]["step"] = f"Animation portrait Lip Sync ({visual_file.name})..."
            await render_portrait_lipsync_video(
                source_image=visual_file,
                output_video=file_path,
                prompt_text=payload.prompt,
                audio_source=audio_file,
                talking_style=talking_style,
                duration_sec=dur_val,
                require_neural=not sim_mode,
                prefer_infinitetalk=prefer_infinitetalk,
                prefer_wan_s2v=prefer_wan_s2v,
                voice_style_override=char_voice_style,
                voice_sample_path=char_voice_sample,
                cancel_event=cancel_event,
            )
            tasks[task_id]["progress"] = 100
            tasks[task_id]["step"] = "Animation portrait Lip Sync terminée avec succès"
            return

        if comfy_ok:
            tasks[task_id]["progress"] = 25
            tasks[task_id]["step"] = "Animation faciale I2V et synchronisation vocale..."
            await _execute_comfyui_infer(
                task_id, payload, file_path, cancel_event, skip_postprocess=True
            )
            if cancel_event.is_set():
                return
            await dub_video_with_audio_or_speech(
                source_video=file_path,
                output_video=file_path,
                prompt_text=payload.prompt,
                audio_source=audio_file,
                talking_style=talking_style,
                require_neural=not sim_mode,
                voice_style_override=char_voice_style,
                voice_sample_path=char_voice_sample,
                cancel_event=cancel_event,
            )
            tasks[task_id]["progress"] = 100
            tasks[task_id]["step"] = "Animation portrait Lip Sync terminée avec succès"
            return

        if visual_file is not None and visual_file.is_file():
            tasks[task_id]["progress"] = 50
            tasks[task_id]["step"] = f"Animation portrait Lip Sync ({visual_file.name})..."
            await render_portrait_lipsync_video(
                source_image=visual_file,
                output_video=file_path,
                prompt_text=payload.prompt,
                audio_source=audio_file,
                talking_style=talking_style,
                duration_sec=dur_val,
                require_neural=not sim_mode,
                prefer_infinitetalk=prefer_infinitetalk,
                voice_style_override=char_voice_style,
                voice_sample_path=char_voice_sample,
                cancel_event=cancel_event,
            )
            tasks[task_id]["progress"] = 100
            tasks[task_id]["step"] = "Animation portrait Lip Sync terminée avec succès"
            return

        raise FileNotFoundError(
            "Aucune vidéo ou image source valide trouvée pour la synchronisation labiale."
        )

    async def _execute_inference_task(task_id: str, payload: InferRequest) -> None:
        """Exécute une tâche d'inférence en arrière-plan sous verrou GPU."""
        cancel_event = cancel_events[task_id]
        tasks[task_id]["status"] = "running"
        total_steps = max(1, payload.steps or 5)

        try:
            async with gpu_lock:
                mid = (payload.modelId or "").lower()
                mtype = (payload.type or "").lower()
                is_upscale = (
                    mtype == "upscale"
                    or "upscale" in mid
                    or "topaz" in mid
                    or "esrgan" in mid
                    or "ultrasharp" in mid
                    or "seedvr" in mid
                    or "flashvsr" in mid
                )
                is_lipsync = mtype in {"lipsync", "lip_sync"} or mid in {
                    "latentsync",
                    "liveportrait",
                    "wav2lip",
                    "infinitetalk",
                    "wan2.2-s2v",
                    "wan-2.2-s2v",
                }

                if is_upscale:
                    src_val = (
                        payload.references.get("upscaleSource")
                        or payload.references.get("upscaleSourceFilename")
                        or (payload.references.get("videoRefs") or [None])[0]
                        or (payload.references.get("imageRefs") or [None])[0]
                        or ""
                    )
                    is_src_video = payload.references.get("upscaleSourceType") == "video" or any(
                        str(src_val).lower().endswith(vext)
                        for vext in (".mp4", ".mov", ".webm", ".mkv", ".avi")
                    )
                    ext = ".mp4" if is_src_video else ".png"
                    pipeline = None
                else:
                    from app.services.task_kind import is_audio_task as _is_audio_task
                    from app.services.task_kind import is_video_task as _is_video_task

                    loader = loaders.get(payload.modelId)
                    pipeline = swapper.ensure_model(payload.modelId, load_fn=loader)
                    is_audio = _is_audio_task(payload.type, payload.modelId, AVAILABLE_MODELS)
                    is_video = (not is_audio) and _is_video_task(
                        payload.type, payload.modelId, AVAILABLE_MODELS
                    )
                    ext = ".mp4" if is_video else (".mp3" if is_audio else ".png")

                filename = f"{task_id}{ext}"
                await asyncio.to_thread(output_dir.mkdir, parents=True, exist_ok=True)
                file_path = _resolve_safe_output_path(output_dir, filename)
                await asyncio.to_thread(file_path.parent.mkdir, parents=True, exist_ok=True)

                if not sim_mode:
                    if is_upscale:
                        await _execute_upscale_infer(task_id, payload, file_path, cancel_event)
                    elif callable(pipeline):
                        tasks[task_id]["step"] = 1
                        tasks[task_id]["progress"] = 50

                        def _run_real_infer():
                            kw = _prepare_pipeline_kwargs(payload)
                            if hasattr(pipeline, "callback_on_step_end"):

                                def _cb(p, s, t, cb_kw):
                                    if cancel_event.is_set():
                                        p._interrupt = True
                                    return cb_kw

                                kw["callback_on_step_end"] = _cb

                            out = pipeline(**kw)
                            if cancel_event.is_set():
                                return
                            if hasattr(out, "images") and out.images:
                                out.images[0].save(file_path)
                            elif hasattr(out, "frames") and out.frames:
                                from diffusers.utils import export_to_video

                                v_frames = out.frames
                                vid = v_frames[0] if isinstance(v_frames[0], list) else v_frames
                                export_to_video(vid, output_video_path=str(file_path), fps=8)
                            elif hasattr(out, "save"):
                                out.save(file_path)
                            elif isinstance(out, bytes):
                                file_path.write_bytes(out)
                            if not file_path.exists():
                                raise RuntimeError(f"Aucun fichier produit pour {payload.taskId}")

                        await asyncio.to_thread(_run_real_infer)
                    elif is_lipsync:
                        await _execute_lipsync_infer(task_id, payload, file_path, cancel_event)
                    else:
                        comfy_ok = await _is_comfyui_available()
                        comfy_keys = (
                            "minimax",
                            "noctq",
                            "qwen",
                            "flux",
                            "wan",
                            "cogvideo",
                            "ltx",
                            "z-image",
                            "zimage",
                            "klein",
                            "acestep",
                            "ace-step",
                        )
                        is_comfy_model = any(k in payload.modelId.lower() for k in comfy_keys)
                        if comfy_ok and is_comfy_model:
                            await _execute_comfyui_infer(task_id, payload, file_path, cancel_event)
                        else:
                            msg = (
                                f"Modèle {payload.modelId} indisponible en mode réel "
                                f"(ComfyUI actif: {comfy_ok})"
                            )
                            raise ValueError(msg)
                else:
                    for step in range(1, total_steps + 1):
                        if cancel_event.is_set():
                            tasks[task_id]["status"] = "cancelled"
                            tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                            return
                        await asyncio.sleep(0.04)
                        tasks[task_id]["step"] = step
                        tasks[task_id]["totalSteps"] = total_steps
                        tasks[task_id]["progress"] = int(round(step / total_steps * 100))

                    if ext == ".png":
                        valid_bytes = make_valid_png()
                    elif ext in {".mp3", ".wav"}:
                        valid_bytes = make_valid_mp3()
                    else:
                        valid_bytes = make_valid_mp4()
                    _write_output_bytes(file_path, valid_bytes)

            if cancel_event.is_set():
                tasks[task_id]["status"] = "cancelled"
                tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
                return

            tasks[task_id]["status"] = "completed"
            tasks[task_id]["progress"] = 100
            tasks[task_id]["artifactUri"] = filename
            tasks[task_id]["outputUrl"] = f"/files/{filename}"

        except asyncio.CancelledError:
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
            return

        except Exception as exc:
            if "out of memory" in str(exc).lower():
                swapper.evict_vram()
            logger.exception("Erreur durant l'inférence tâche %s : %s", task_id, exc)
            tasks[task_id]["status"] = "failed"
            tasks[task_id]["error"] = str(exc)
            tasks[task_id]["errorMessage"] = str(exc)

    @app.post("/infer")
    async def infer(payload: InferRequest) -> dict[str, Any]:
        """Crée et lance une tâche asynchrone de génération multimédia."""
        task_id = payload.taskId or f"task_{uuid.uuid4().hex[:12]}"
        existing = tasks.get(task_id)
        if existing and existing.get("status") in {"pending", "running"}:
            raise HTTPException(
                status_code=409,
                detail=f"Une tâche active existe déjà avec l'identifiant '{task_id}'",
            )
        cancel_event = asyncio.Event()
        cancel_events[task_id] = cancel_event

        tasks[task_id] = {
            "taskId": task_id,
            "status": "pending",
            "progress": 0,
            "step": 0,
            "totalSteps": payload.steps or 5,
            "outputUrl": None,
            "artifactUri": None,
            "error": None,
            "errorMessage": None,
            "createdAt": time.time(),
        }

        bg_task = asyncio.create_task(_execute_inference_task(task_id, payload))
        background_tasks.add(bg_task)
        bg_task.add_done_callback(background_tasks.discard)
        return {"taskId": task_id, "status": "pending"}

    @app.get("/tasks/{task_id}/status")
    async def get_task_status(task_id: str) -> dict[str, Any]:
        """Retourne l'état courant et la progression d'une tâche d'inférence."""
        if task_id not in tasks:
            raise HTTPException(status_code=404, detail="Tâche introuvable")
        return tasks[task_id]

    @app.post("/tasks/{task_id}/cancel")
    async def cancel_task(task_id: str) -> dict[str, Any]:
        """Signale l'annulation d'une tâche d'inférence multimédia."""
        if task_id in cancel_events:
            cancel_events[task_id].set()
        if task_id in tasks:
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["errorMessage"] = "Annulée par l'utilisateur"
        return {"status": "cancelled", "taskId": task_id}

    @app.get("/files/{filename}")
    async def download_file(filename: str) -> FileResponse:
        """Sert un fichier généré sécurisé depuis le répertoire de sortie."""
        clean_name = filename.strip().lstrip("/")
        if ".." in clean_name or "/" in clean_name or "\\" in clean_name:
            raise HTTPException(status_code=400, detail="Chemin de fichier interdit")

        file_path = _resolve_existing_output_file(output_dir, clean_name)
        if file_path is None:
            raise HTTPException(status_code=404, detail="Fichier introuvable sur le worker")

        if clean_name.endswith(".mp4"):
            media_type = "video/mp4"
        elif clean_name.endswith(".mp3"):
            media_type = "audio/mpeg"
        elif clean_name.endswith(".wav"):
            media_type = "audio/wav"
        else:
            media_type = "image/png"
        return FileResponse(file_path, media_type=media_type, filename=clean_name)

    @app.post("/v1/chat/cancel")
    async def cancel_chat(payload: ChatCancelRequest) -> dict[str, str]:
        """Enregistre l'annulation d'une session de chat conversationnel."""
        active_chat_cancels.add(payload.requestId)
        return {"status": "cancelled", "requestId": payload.requestId}

    @app.post("/v1/chat/completions")
    async def chat_completions(payload: ChatCompletionRequest, request: Request) -> Any:
        """Génère une complétion de chat LLM en mode direct ou streaming SSE."""
        request_id = payload.requestId or f"chat_{uuid.uuid4().hex[:10]}"
        last_user_msg = payload.messages[-1].content if payload.messages else "Bonjour"
        summary = last_user_msg[:40] + "..." if len(last_user_msg) > 40 else last_user_msg

        # Intégration transparente de Bionic (LM Studio local) sauf si loader custom injecté
        has_custom_loader = bool(loaders.get(payload.model))
        bionic_base, bionic_models = (
            (None, []) if has_custom_loader else await _get_bionic_endpoint()
        )
        if bionic_base and bionic_models:
            target_model = _resolve_bionic_model_target(payload.model, bionic_models)
            req_temp = getattr(payload, "temperature", None)
            req_max_tok = getattr(payload, "max_tokens", None)
            req_body: dict[str, Any] = {
                "model": target_model,
                "messages": [m.model_dump() for m in payload.messages],
                "temperature": req_temp if req_temp is not None else 0.7,
                "max_tokens": req_max_tok if req_max_tok else 1500,
            }

            if not payload.stream:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    resp = await client.post(f"{bionic_base}/chat/completions", json=req_body)
                    if resp.status_code != 200:
                        raise HTTPException(
                            status_code=502,
                            detail=f"Erreur Bionic ({resp.status_code}): {resp.text[:300]}",
                        )
                    res_json = resp.json()
                    for c in res_json.get("choices", []):
                        msg_obj = c.get("message", {})
                        if not msg_obj.get("content") and msg_obj.get("reasoning_content"):
                            msg_obj["content"] = msg_obj["reasoning_content"]
                    return res_json

            async def bionic_stream_generator() -> AsyncGenerator[str, None]:
                req_body["stream"] = True
                try:
                    async with httpx.AsyncClient(timeout=180.0) as client:
                        try:
                            async with client.stream(
                                "POST", f"{bionic_base}/chat/completions", json=req_body
                            ) as resp:
                                if resp.status_code != 200:
                                    err_body = await resp.aread()
                                    err_text = err_body.decode("utf-8", errors="replace")[:300]
                                    raise RuntimeError(
                                        f"HTTP {resp.status_code}: {err_text}"
                                    )
                                async for line in resp.aiter_lines():
                                    if (
                                        request_id in active_chat_cancels
                                        or await request.is_disconnected()
                                    ):
                                        return
                                    trimmed = line.strip()
                                    if not trimmed:
                                        continue
                                    yield f"{trimmed}\n\n"
                        except Exception as exc:
                            logger.warning("Erreur flux Bionic: %s", exc)
                            err_choice = {
                                "index": 0,
                                "delta": {"content": f" [Erreur Bionic: {exc}]"},
                                "finish_reason": "error",
                            }
                            err_chunk = {
                                "id": request_id,
                                "object": "chat.completion.chunk",
                                "created": int(time.time()),
                                "model": payload.model,
                                "choices": [err_choice],
                            }
                            yield f"data: {json.dumps(err_chunk)}\n\n"
                            yield "data: [DONE]\n\n"
                finally:
                    active_chat_cancels.discard(request_id)

            return StreamingResponse(
                bionic_stream_generator(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
            )

        if not payload.stream:
            async with gpu_lock:
                chat_model = swapper.ensure_model(payload.model, load_fn=loaders.get(payload.model))
                content = f"Voici une réponse synthétisée par {payload.model} pour : « {summary} »."
                if callable(chat_model) and not sim_mode:
                    prompt_in = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
                    try:
                        res = await asyncio.to_thread(chat_model, prompt_in, max_new_tokens=150)
                        if isinstance(res, list) and res and "generated_text" in res[0]:
                            content = res[0]["generated_text"].replace(prompt_in, "").strip()
                        else:
                            content = str(res)
                    except Exception as exc:
                        if "out of memory" in str(exc).lower():
                            swapper.evict_vram()
                        raise
            msg = {"role": "assistant", "content": content}
            choice = {"index": 0, "message": msg, "finish_reason": "stop"}
            return {
                "id": request_id,
                "object": "chat.completion",
                "created": int(time.time()),
                "model": payload.model,
                "choices": [choice],
            }

        async def chat_stream_generator() -> AsyncGenerator[str, None]:
            """Générateur asynchrone émettant les blocs SSE d'une complétion de chat."""
            async with gpu_lock:
                try:
                    chat_model = swapper.ensure_model(
                        payload.model, load_fn=loaders.get(payload.model)
                    )
                    words = [
                        "Bonjour",
                        " ! ",
                        "Voici",
                        " une",
                        " réponse",
                        " synthétisée",
                        " pour",
                        f" « {summary} »",
                        " par",
                        " le",
                        " worker",
                        " distant",
                        " Colab.",
                    ]
                    if callable(chat_model) and not sim_mode:
                        from threading import Thread

                        if request_id in active_chat_cancels or await request.is_disconnected():
                            return
                        prompt_in = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
                        tok = getattr(chat_model, "tokenizer", None)
                        streamer_cls = None
                        criteria_base = object
                        criteria_list_cls = list
                        if tok is not None:
                            custom_streamer = getattr(
                                tok, "TextIteratorStreamer", None
                            ) or getattr(chat_model, "TextIteratorStreamer", None)
                            if custom_streamer is not None:
                                streamer_cls = custom_streamer
                            else:
                                try:
                                    from transformers import TextIteratorStreamer
                                    from transformers.generation import (
                                        StoppingCriteria,
                                        StoppingCriteriaList,
                                    )

                                    streamer_cls = TextIteratorStreamer
                                    criteria_base = StoppingCriteria
                                    criteria_list_cls = StoppingCriteriaList
                                except ImportError:
                                    streamer_cls = None

                        if tok is not None and streamer_cls is not None:

                            class CancelCriteria(criteria_base):
                                """Critère d'interruption pour inférence avec tokenizer."""

                                def __call__(self, input_ids=None, scores=None, **kw):
                                    """Retourne True si une annulation est active."""
                                    return request_id in active_chat_cancels

                            streamer = streamer_cls(tok, skip_prompt=True, skip_special_tokens=True)
                            crit = criteria_list_cls([CancelCriteria()])
                            gen_kw = {
                                "max_new_tokens": 150,
                                "streamer": streamer,
                                "stopping_criteria": crit,
                            }
                            loop = asyncio.get_running_loop()
                            q: asyncio.Queue[tuple[str | None, Exception | None]] = asyncio.Queue()

                            def _worker():
                                """Thread de calcul pour la génération avec streamer."""
                                try:
                                    chat_model(prompt_in, **gen_kw)
                                except Exception as th_err:
                                    if "out of memory" in str(th_err).lower():
                                        swapper.evict_vram()
                                    loop.call_soon_threadsafe(q.put_nowait, (None, th_err))
                                finally:
                                    streamer.end()

                            def _stream_reader():
                                """Thread de lecture des tokens émis par le streamer."""
                                try:
                                    for token in streamer:
                                        if request_id in active_chat_cancels:
                                            break
                                        loop.call_soon_threadsafe(q.put_nowait, (token, None))
                                except Exception as s_err:
                                    loop.call_soon_threadsafe(q.put_nowait, (None, s_err))
                                finally:
                                    loop.call_soon_threadsafe(q.put_nowait, (None, None))

                            th_m = Thread(target=_worker, daemon=True)
                            th_s = Thread(target=_stream_reader, daemon=True)
                            th_m.start()
                            th_s.start()
                            try:
                                while True:
                                    if (
                                        request_id in active_chat_cancels
                                        or await request.is_disconnected()
                                    ):
                                        return
                                    try:
                                        token, err = await asyncio.wait_for(q.get(), timeout=60.0)
                                    except asyncio.TimeoutError:
                                        msg = "\n[Erreur: délai de génération dépassé]"
                                        ec = {
                                            "index": 0,
                                            "delta": {"content": msg},
                                            "finish_reason": "error",
                                        }
                                        echunk = {
                                            "id": request_id,
                                            "object": "chat.completion.chunk",
                                            "created": int(time.time()),
                                            "model": payload.model,
                                            "choices": [ec],
                                        }
                                        yield f"data: {json.dumps(echunk)}\n\n"
                                        yield "data: [DONE]\n\n"
                                        return
                                    if err is not None:
                                        raise err
                                    if token is None:
                                        break
                                    choice = {
                                        "index": 0,
                                        "delta": {"content": token},
                                        "finish_reason": None,
                                    }
                                    chunk = {
                                        "id": request_id,
                                        "object": "chat.completion.chunk",
                                        "created": int(time.time()),
                                        "model": payload.model,
                                        "choices": [choice],
                                    }
                                    yield f"data: {json.dumps(chunk)}\n\n"
                            finally:
                                active_chat_cancels.add(request_id)
                                streamer.end()
                                was_c = False
                                for th in (th_m, th_s):
                                    while th.is_alive():
                                        fut = loop.run_in_executor(None, th.join, 0.5)
                                        while not fut.done():
                                            try:
                                                await asyncio.shield(fut)
                                            except asyncio.CancelledError:
                                                was_c = True
                                if was_c:
                                    raise asyncio.CancelledError()
                            yield "data: [DONE]\n\n"
                            return

                        class NoTokCancelCriteria:
                            """Critère d'interruption pour inférence sans tokenizer."""

                            def __call__(self, input_ids=None, scores=None, **kw):
                                """Retourne True si une annulation est active."""
                                return request_id in active_chat_cancels

                        crit_no_tok = [NoTokCancelCriteria()]
                        loop = asyncio.get_running_loop()
                        res_holder: dict[str, Any] = {}
                        err_holder: dict[str, Exception] = {}

                        def _no_tok_worker():
                            """Thread de calcul exécutant le modèle sans tokenizer."""
                            try:
                                try:
                                    res_holder["res"] = chat_model(
                                        prompt_in, max_new_tokens=150, stopping_criteria=crit_no_tok
                                    )
                                except TypeError as exc:
                                    if "stopping_criteria" not in str(exc):
                                        raise
                                    res_holder["res"] = chat_model(prompt_in, max_new_tokens=150)
                            except Exception as th_exc:
                                if "out of memory" in str(th_exc).lower():
                                    swapper.evict_vram()
                                err_holder["err"] = th_exc

                        th_no_tok = Thread(target=_no_tok_worker, daemon=True)
                        th_no_tok.start()
                        cancelled = False
                        try:
                            while th_no_tok.is_alive():
                                if (
                                    request_id in active_chat_cancels
                                    or await request.is_disconnected()
                                ):
                                    cancelled = True
                                    active_chat_cancels.add(request_id)
                                    return
                                await asyncio.sleep(0.04)
                            if "err" in err_holder:
                                raise err_holder["err"]
                            res = res_holder.get("res")
                            if isinstance(res, list) and res and "generated_text" in res[0]:
                                txt = res[0]["generated_text"].replace(prompt_in, "").strip()
                                words = [w + " " for w in txt.split()]
                        except (Exception, asyncio.CancelledError):
                            cancelled = True
                            active_chat_cancels.add(request_id)
                            raise
                        finally:
                            if cancelled:
                                active_chat_cancels.add(request_id)
                            was_c_no_tok = False
                            while th_no_tok.is_alive():
                                fut = loop.run_in_executor(None, th_no_tok.join, 0.5)
                                while not fut.done():
                                    try:
                                        await asyncio.shield(fut)
                                    except asyncio.CancelledError:
                                        was_c_no_tok = True
                            if was_c_no_tok:
                                raise asyncio.CancelledError()

                    for word in words:
                        if request_id in active_chat_cancels or await request.is_disconnected():
                            logger.info("Chat LLM annulé pour %s.", request_id)
                            return

                        choice = {
                            "index": 0,
                            "delta": {"content": word},
                            "finish_reason": None,
                        }
                        chunk = {
                            "id": request_id,
                            "object": "chat.completion.chunk",
                            "created": int(time.time()),
                            "model": payload.model,
                            "choices": [choice],
                        }
                        yield f"data: {json.dumps(chunk)}\n\n"
                        await asyncio.sleep(0.04)

                    yield "data: [DONE]\n\n"
                finally:
                    active_chat_cancels.discard(request_id)

        return StreamingResponse(
            chat_stream_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    return app
