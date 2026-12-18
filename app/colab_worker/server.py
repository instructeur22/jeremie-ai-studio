"""Shim de compatibilité temporaire redirigeant vers app/local_worker/server.py."""

from __future__ import annotations

import httpx as httpx

from app.local_worker.catalog import (
    _discover_local_models as _discover_local_models,
)
from app.local_worker.catalog import (
    _get_bionic_endpoint as _get_bionic_endpoint,
)
from app.local_worker.catalog import (
    _is_ltx25_ready as _is_ltx25_ready,
)
from app.local_worker.catalog import (
    _resolve_bionic_model_target as _resolve_bionic_model_target,
)
from app.local_worker.graphs import (
    DEFAULT_NEGATIVE_PROMPT as DEFAULT_NEGATIVE_PROMPT,
)
from app.local_worker.graphs import (
    SILENT_LIPS_AUDIO_LINE as SILENT_LIPS_AUDIO_LINE,
)
from app.local_worker.graphs import (
    SILENT_LIPS_NEGATIVE_TOKENS as SILENT_LIPS_NEGATIVE_TOKENS,
)
from app.local_worker.graphs import (
    SILENT_LIPS_POSITIVE_TOKENS as SILENT_LIPS_POSITIVE_TOKENS,
)
from app.local_worker.graphs import (
    compute_ltx25_segment_frames as compute_ltx25_segment_frames,
)
from app.local_worker.graphs import (
    compute_upscale_dimensions as compute_upscale_dimensions,
)
from app.local_worker.graphs import (
    compute_wan_segment_frames as compute_wan_segment_frames,
)
from app.local_worker.graphs import (
    configure_acestep_graph as configure_acestep_graph,
)
from app.local_worker.graphs import (
    configure_flashvsr_graph as configure_flashvsr_graph,
)
from app.local_worker.graphs import (
    configure_flux2_klein_graph as configure_flux2_klein_graph,
)
from app.local_worker.graphs import (
    configure_ltx25_graph as configure_ltx25_graph,
)
from app.local_worker.graphs import (
    configure_minimax_h3_graph as configure_minimax_h3_graph,
)
from app.local_worker.graphs import (
    configure_noctq_graph as configure_noctq_graph,
)
from app.local_worker.graphs import (
    configure_noctq_multiref_edit_graph as configure_noctq_multiref_edit_graph,
)
from app.local_worker.graphs import (
    configure_wan22_graph as configure_wan22_graph,
)
from app.local_worker.graphs import (
    configure_zimage_turbo_graph as configure_zimage_turbo_graph,
)
from app.local_worker.graphs import (
    resolve_effective_steps as resolve_effective_steps,
)
from app.local_worker.graphs import (
    should_use_silent_lips as should_use_silent_lips,
)
from app.local_worker.graphs import (
    split_wan_durations as split_wan_durations,
)
from app.local_worker.media_io import (
    _SAFE_MEDIA_SUFFIXES as _SAFE_MEDIA_SUFFIXES,
)
from app.local_worker.media_io import (
    _STUDIO_ASSETS_DIR as _STUDIO_ASSETS_DIR,
)
from app.local_worker.media_io import (
    _STUDIO_OUTPUTS_DIR as _STUDIO_OUTPUTS_DIR,
)
from app.local_worker.media_io import (
    _STUDIO_UPLOADS_DIR as _STUDIO_UPLOADS_DIR,
)
from app.local_worker.media_io import (
    _extract_media_candidates as _extract_media_candidates,
)
from app.local_worker.media_io import (
    _is_path_within_roots as _is_path_within_roots,
)
from app.local_worker.media_io import (
    _resolve_allowed_media_path as _resolve_allowed_media_path,
)
from app.local_worker.media_io import (
    _resolve_existing_output_file as _resolve_existing_output_file,
)
from app.local_worker.media_io import (
    _resolve_safe_output_path as _resolve_safe_output_path,
)
from app.local_worker.media_io import (
    _split_upscale_chunks as _split_upscale_chunks,
)
from app.local_worker.media_io import (
    _write_output_bytes as _write_output_bytes,
)
from app.local_worker.media_io import (
    make_valid_mp3 as make_valid_mp3,
)
from app.local_worker.media_io import (
    make_valid_mp4 as make_valid_mp4,
)
from app.local_worker.media_io import (
    make_valid_png as make_valid_png,
)
from app.local_worker.schemas import (
    ChatCancelRequest as ChatCancelRequest,
)
from app.local_worker.schemas import (
    ChatCompletionRequest as ChatCompletionRequest,
)
from app.local_worker.schemas import (
    ChatMessage as ChatMessage,
)
from app.local_worker.schemas import (
    InferRequest as InferRequest,
)
from app.local_worker.schemas import (
    SwitchModelRequest as SwitchModelRequest,
)
from app.local_worker.server import (
    _ALLOWED_PIPELINE_KWARGS as _ALLOWED_PIPELINE_KWARGS,
)
from app.local_worker.server import (
    _COMFYUI_DIR as _COMFYUI_DIR,
)
from app.local_worker.server import (
    create_worker_app as create_worker_app,
)
