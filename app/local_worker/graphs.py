"""Constructeurs de graphes ComfyUI et helpers de calcul vidéo/upscale."""

from __future__ import annotations

import math
import re
from typing import Any

from app.local_worker.catalog import _resolve_minimax_h3_weights
from app.services.prompt_sanitizer import (
    ANTI_TEXT_NEGATIVE_TOKENS,
    sanitize_diffusion_prompt,
)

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
    "mouth gently closed, calm composed facial expression, lips resting softly together"
)
SILENT_LIPS_NEGATIVE_TOKENS = (
    "talking, speaking, singing, open mouth, moving lips, babbling, teeth showing"
)
SILENT_LIPS_AUDIO_LINE = (
    "Audio: Subtle quiet ambient room acoustics only, calm soft silence."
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


# MiniMax H3 (RTX 5000 Ada, 15 352 MiB) : 0,9 MP = 736x1280 en 9:16, pic VRAM mesuré
# 14 926 MiB en 213 s (2026-12-23). Au-delà, risque d'OOM ; 0,4 MP = option rapide.
MINIMAX_H3_MAX_MEGAPIXELS = 0.9
MINIMAX_H3_FAST_MEGAPIXELS = 0.4


def resolve_minimax_megapixels(resolution: str | None) -> float:
    """0,9 MP pour 720p/1080p/4K (plafonné par la VRAM), 0,4 MP sinon (option rapide)."""
    res = (resolution or "").strip().lower()
    if any(tag in res for tag in ("720", "1080", "4k", "2160")):
        return MINIMAX_H3_MAX_MEGAPIXELS
    return MINIMAX_H3_FAST_MEGAPIXELS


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
    megapixels: float | None = None,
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
    if megapixels is not None:
        # La résolution réelle dépend de ce nœud ResolutionSelector : sans lui, le
        # choix 720p de l'UI retombait silencieusement sur 0,4 MP (480x864).
        mp_clamped = max(0.2, min(MINIMAX_H3_MAX_MEGAPIXELS, float(megapixels)))
        _set_node_input(graph, "115", "megapixels", mp_clamped)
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
    node_5 = graph.get("5")
    if isinstance(node_5, dict) and isinstance(node_5.get("inputs"), dict):
        node_5["inputs"]["prompt"] = clean_prompt
        node_5["inputs"]["negative_prompt"] = effective_neg
        for idx, extra_img in enumerate(image_filenames[1:4], start=2):
            node_id = f"4_{idx}"
            graph[node_id] = {
                "inputs": {"image": extra_img, "upload": "image"},
                "class_type": "LoadImage",
                "_meta": {"title": f"Load Image {idx}"},
            }
            node_5["inputs"][f"images.image_{idx}"] = [node_id, 0]
    node_6 = graph.get("6")
    if (
        ratio in _NOCTQ_DIMS
        and isinstance(node_6, dict)
        and isinstance(node_6.get("inputs"), dict)
    ):
        width, height = _NOCTQ_DIMS[ratio]
        graph["5_latent"] = {
            "inputs": {"width": width, "height": height, "batch_size": 1},
            "class_type": "EmptyLatentImage",
            "_meta": {"title": "Empty Latent Image"},
        }
        node_6["inputs"]["latent_image"] = ["5_latent", 0]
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


def configure_flux3_klein_graph(
    graph: dict[str, Any],
    *,
    prompt: str,
    ratio: str = "1:1",
    seed: int = 1,
    prefix: str = "task_flux3_klein",
    image_filenames: list[str] | None = None,
) -> None:
    """Configure `FLUX3Klein_api.json` en T2I (0 ref) ou i2i/mi2i par références (1..4 refs).

    Nœuds (calqués sur le workflow officiel BFL) : 1 UNET, 2 CLIP flux3, 3 VAE,
    4 encodeur positif, 5 encodeur négatif (vide), 6 ModelSamplingFlux,
    7 EmptyFlux2LatentImage, 8 KSampler, 9 VAEDecode, 10 SaveImage.
    Avec références : nœuds `20_i` LoadImage + `11` ReferenceMultiLatent
    (resize 1 MP) dont les sorties positif/négatif alimentent le KSampler.
    """
    width, height = _SOTA_IMAGE_DIMS.get(ratio, (1024, 1024))
    clean_prompt = sanitize_diffusion_prompt(prompt)
    _set_node_input(graph, "4", "text", clean_prompt)
    _set_node_input(graph, "5", "text", "")
    _set_node_input(graph, "6", "width", width)
    _set_node_input(graph, "6", "height", height)
    _set_node_input(graph, "7", "width", width)
    _set_node_input(graph, "7", "height", height)
    _set_node_input(graph, "8", "seed", seed)
    _set_node_input(graph, "8", "steps", 16)
    _set_node_input(graph, "8", "cfg", 1.0)
    _set_node_input(graph, "8", "sampler_name", "euler")
    _set_node_input(graph, "8", "scheduler", "simple")
    _set_node_input(graph, "8", "denoise", 1.0)
    _set_node_input(graph, "10", "filename_prefix", prefix)

    refs = [r for r in (image_filenames or []) if r][:4]
    if not refs:
        _set_node_input(graph, "8", "positive", ["4", 0])
        _set_node_input(graph, "8", "negative", ["5", 0])
        return

    ref_inputs: dict[str, Any] = {
        "positive": ["4", 0],
        "negative": ["5", 0],
        "vae": ["3", 0],
        "resolution": "resize",
        "resolution.megapixels": 1.0,
    }
    for idx, fname in enumerate(refs):
        load_id = f"20_{idx + 1}"
        graph[load_id] = {
            "inputs": {"image": fname, "upload": "image"},
            "class_type": "LoadImage",
            "_meta": {"title": f"Load Ref {idx + 1}"},
        }
        ref_inputs[f"images.image{idx}"] = [load_id, 0]
    graph["11"] = {
        "inputs": ref_inputs,
        "class_type": "ReferenceMultiLatent",
        "_meta": {"title": "Reference Images"},
    }
    _set_node_input(graph, "8", "positive", ["11", 0])
    _set_node_input(graph, "8", "negative", ["11", 1])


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
    text_encoder_name: str | None = None,
) -> None:
    """Configure `LTX25_T2V_api.json` ou `LTX25_I2V_api.json` (vidéo + audio + upscaler x2)."""
    if text_encoder_name:
        te_node = graph.get("2")
        if not isinstance(te_node, dict) or not isinstance(te_node.get("inputs"), dict):
            raise ValueError(
                "Le nœud encodeur texte '2' est introuvable dans le graphe LTX-2.5."
            )
        te_node["inputs"]["clip_name"] = text_encoder_name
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
        for node_id in ("3", "5"):
            node = graph.get(node_id)
            if isinstance(node, dict) and isinstance(node.get("inputs"), dict):
                node["inputs"].pop("audio", None)


def compute_longcat_frame_count(
    duration_sec: float,
    vocal_duration_sec: float = 0.0,
    *,
    fps: float = 25.0,
    max_frames: int = 201,
) -> int:
    """Calcule le nombre de frames LongCat-Avatar-1.5 (4k + 1) à 25 fps."""
    safe_fps = float(fps) if math.isfinite(fps) and fps > 0 else 25.0
    max_grid = ((max(1, int(max_frames)) - 1) // 4) * 4 + 1
    min_grid = min(49, max_grid)
    base_dur = _sanitize_wan_duration(duration_sec, default=5.0)
    if math.isfinite(vocal_duration_sec) and vocal_duration_sec > 0:
        # Fit tightly to actual speech (+0.15s tail) when voices are provided.
        effective_sec = max(1.0, min(max_grid / safe_fps, vocal_duration_sec + 0.15))
    else:
        effective_sec = min(max_grid / safe_fps, base_dur)
    raw_frames = math.ceil(effective_sec * safe_fps)
    return ((max(min_grid, raw_frames) - 1 + 3) // 4) * 4 + 1


def configure_longcat_avatar_graph(
    graph: dict[str, Any],
    *,
    image_filename: str,
    audio_filenames: list[str],
    prompt: str,
    num_frames: int,
    width: int = 480,
    height: int = 832,
    seed: int = 424242,
    prefix: str = "longcat15",
    mask_filenames: tuple[str, str] | None = None,
    blocks_to_swap: int = 30,
) -> None:
    """Configure `LongCatAvatar15_Single_api.json` ou `LongCatAvatar15_Multi_api.json`."""
    if not image_filename:
        raise ValueError("LongCat-Avatar-1.5 requiert une image source.")
    if not audio_filenames:
        raise ValueError("LongCat-Avatar-1.5 requiert au moins une piste audio.")

    if len(audio_filenames) >= 2 and mask_filenames is None:
        raise ValueError(
            "LongCat-Avatar-1.5 multi-orateur requiert deux masques gauche/droite."
        )
    is_multi = len(audio_filenames) >= 2 and mask_filenames is not None
    clean_prompt = sanitize_diffusion_prompt(prompt) or (
        "Two characters conversing naturally with crisp lip synchronization."
        if is_multi
        else "A character speaking naturally with crisp lip synchronization."
    )
    _set_node_input(graph, "1", "blocks_to_swap", max(0, min(36, int(blocks_to_swap))))
    _set_node_input(graph, "7", "image", image_filename)
    _set_node_input(graph, "8", "width", int(width))
    _set_node_input(graph, "8", "height", int(height))
    _set_node_input(graph, "10", "audio", audio_filenames[0])
    _set_node_input(graph, "11", "num_frames", int(num_frames))
    _set_node_input(graph, "11", "fps", 25.0)
    _set_node_input(graph, "11", "multi_audio_type", "add" if is_multi else "para")
    _set_node_input(graph, "12", "num_frames", int(num_frames))
    _set_node_input(graph, "14", "seed", int(seed))
    _set_node_input(graph, "16", "filename_prefix", prefix)
    _set_node_input(graph, "31", "text", clean_prompt)

    if is_multi and mask_filenames is not None:
        _set_node_input(graph, "20", "audio", audio_filenames[1])
        _set_node_input(graph, "21", "image", mask_filenames[0])
        _set_node_input(graph, "22", "image", mask_filenames[1])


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
    dur = max(5.0, min(180.0, _sanitize_wan_duration(duration_sec, default=30.0)))
    clean_tags = sanitize_diffusion_prompt(tags) or "cinematic soundtrack"
    _set_node_input(graph, "5", "tags", clean_tags)
    _set_node_input(graph, "5", "lyrics", lyrics or "[Instrumental]")
    _set_node_input(graph, "5", "duration", dur)
    _set_node_input(graph, "5", "seed", seed)
    _set_node_input(graph, "5", "language", language if language in {"fr", "en"} else "en")
    _set_node_input(graph, "7", "seconds", dur)
    _set_node_input(graph, "8", "seed", seed)
    _set_node_input(graph, "10", "filename_prefix", prefix)
