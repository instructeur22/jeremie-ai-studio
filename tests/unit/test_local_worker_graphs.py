"""Tests unitaires directs pour app.local_worker.model_swapper et app.local_worker.graphs."""

from __future__ import annotations

import importlib.util
import sys
import types
from typing import Any

import pytest

from app.local_worker import graphs, model_swapper


def _g(*ids: str) -> dict[str, Any]:
    return {nid: {"inputs": {}} for nid in ids}


def test_local_worker_exports_available() -> None:
    assert hasattr(model_swapper, "ModelSwapper")
    prefixes = ("configure_", "compute_", "resolve_", "should_", "split_", "SILENT_LIPS_")
    graph_exports = [
        name
        for name in dir(graphs)
        if name.startswith(prefixes) or name == "DEFAULT_NEGATIVE_PROMPT"
    ]
    assert len(graph_exports) == 23


def test_model_swapper_state_and_cuda_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    sw = model_swapper.ModelSwapper()
    sw.ensure_model("flux-2", load_fn=lambda m: {"m": m})
    hits: list[float] = []
    sw.ensure_model("flux-2", on_progress=hits.append)
    assert hits == [1.0]
    sw.initialize()
    assert sw.active_model is None
    assert sw.state == model_swapper.ModelSwapperState.EN_VEILLE_VRAM_LIBRE
    with pytest.raises(ValueError):
        sw.ensure_model("bad", load_fn=lambda _: (_ for _ in ()).throw(ValueError("boom")))
    assert sw.active_model is None

    monkeypatch.setattr(model_swapper, "TORCH_AVAILABLE", False)
    monkeypatch.setattr(model_swapper.os.path, "exists", lambda _: False)
    calls = {"n": 0}
    monkeypatch.setattr(
        model_swapper.subprocess,
        "check_output",
        lambda *_, **__: calls.__setitem__("n", calls["n"] + 1) or "NVIDIA RTX 5000 Ada, 16384\n",
    )
    be_smi = model_swapper.DefaultCudaBackend()
    telem = model_swapper.ModelSwapper(cuda_backend=be_smi).get_telemetry()
    assert telem["gpu"] == "NVIDIA RTX 5000 Ada" and telem["vramFreeMb"] == 16384.0
    assert telem["vramTotalMb"] == 16384.0
    assert calls["n"] == 1 and be_smi.is_available()
    monkeypatch.setattr(
        model_swapper.subprocess,
        "check_output",
        lambda *_, **__: "NVIDIA RTX 5000 Ada, 15352, 14590\n",
    )
    telem_real = model_swapper.ModelSwapper(cuda_backend=be_smi).get_telemetry()
    assert telem_real["vramTotalMb"] == 15352.0 and telem_real["vramFreeMb"] == 14590.0
    assert be_smi.get_device_name() == "NVIDIA RTX 5000 Ada"
    assert be_smi.memory_allocated() == 0 and be_smi.empty_cache() is None
    monkeypatch.setattr(
        model_swapper.subprocess,
        "check_output",
        lambda *_, **__: (_ for _ in ()).throw(OSError("no")),
    )
    assert be_smi.get_device_name() == "CPU / Host (GPU non détecté)"
    assert not be_smi.is_available()

    fake_cuda = types.SimpleNamespace(
        is_available=lambda: True, empty_cache=lambda: None, ipc_collect=lambda: None,
        memory_allocated=lambda _=None: 2 * 1024**3, get_device_name=lambda _=None: "FakeCUDA",
    )
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=fake_cuda))
    spec = importlib.util.spec_from_file_location("_ms_cov", model_swapper.__file__)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    be = mod.DefaultCudaBackend()
    assert mod.TORCH_AVAILABLE and be.is_available() and be.get_device_name() == "FakeCUDA"
    assert be.memory_allocated() == 2 * 1024**3
    assert be.empty_cache() is None and be.ipc_collect() is None


def test_graphs_branches_and_malformed_nodes() -> None:
    assert graphs.resolve_effective_steps({"steps": "12"}, 25) == 12
    assert graphs.resolve_effective_steps({}, None) == 25
    assert graphs.compute_ltx25_segment_frames(5.0) == 121
    assert graphs._sanitize_wan_duration("invalid", default=4.0) == 4.0
    assert graphs.should_use_silent_lips("wan", "p", {"allowMouthMotion": True}) is False
    assert graphs.should_use_silent_lips("wan", "woman singing a song", {}) is False
    assert graphs.should_use_silent_lips("x", "p", {"audio": False}) is True
    assert graphs.compute_upscale_dimensions("8K", "16:9") == (7680, 4320)
    assert graphs.compute_upscale_dimensions("4K", "9:16") == (2160, 3840)
    assert graphs.compute_upscale_dimensions("2K", "1:1") == (2560, 2560)
    assert graphs.compute_upscale_dimensions("4K", "16:9", seedvr2=True) == (1920, 1080)

    wan_g = _g("9", "10", "11", "12", "13", "92")
    graphs.configure_wan22_graph(
        wan_g, prompt="walk", start_image_filename="a.png", seed=1,
        duration_sec=4.0, ratio="16:9", prefix="p", negative_prompt="blurry", silent_lips=False,
    )
    assert wan_g["10"]["inputs"]["text"] == "blurry"

    mm_g = _g(
        "140:127", "140:128", "140:131", "140:133", "140:129", "140:139", "140:137", "115", "92",
    )
    graphs.configure_minimax_h3_graph(
        mm_g, prompt="sky", seed=2, duration_sec=5.0, ratio_str="16:9",
        prefix="p", weights=("u.gguf", "c.gguf", False),
    )
    assert mm_g["140:127"]["inputs"]["unet_name"] == "u.gguf"

    flux_g = _g("3", "4", "5", "6", "7", "8", "10", "13")
    graphs.configure_flux2_klein_graph(
        flux_g, prompt="Studio", image_filenames=["r1.png", "r2.png"],
    )
    assert flux_g["8"]["inputs"]["positive"] == ["23_2", 0]

    flux3_g = _g("1", "2", "3", "4", "5", "6", "7", "8", "9", "10")
    graphs.configure_flux3_klein_graph(
        flux3_g, prompt="A red fox in snow", ratio="9:16", seed=42, prefix="task_f3",
    )
    assert flux3_g["4"]["inputs"]["text"] == "A red fox in snow"
    assert flux3_g["5"]["inputs"]["text"] == ""
    assert flux3_g["6"]["inputs"]["width"] == 768 and flux3_g["6"]["inputs"]["height"] == 1344
    assert flux3_g["7"]["inputs"]["width"] == 768 and flux3_g["7"]["inputs"]["height"] == 1344
    assert flux3_g["8"]["inputs"]["seed"] == 42
    assert flux3_g["8"]["inputs"]["steps"] == 16
    assert flux3_g["8"]["inputs"]["cfg"] == 1.0
    assert flux3_g["8"]["inputs"]["sampler_name"] == "euler"
    assert flux3_g["8"]["inputs"]["scheduler"] == "simple"
    assert flux3_g["8"]["inputs"]["denoise"] == 1.0
    assert flux3_g["8"]["inputs"]["positive"] == ["4", 0]
    assert flux3_g["8"]["inputs"]["negative"] == ["5", 0]
    assert flux3_g["10"]["inputs"]["filename_prefix"] == "task_f3"

    flux3_ref_g = _g("1", "2", "3", "4", "5", "6", "7", "8", "9", "10")
    graphs.configure_flux3_klein_graph(
        flux3_ref_g, prompt="Fox edit", ratio="1:1", seed=3, prefix="task_f3r",
        image_filenames=["r1.png", "r2.png"],
    )
    assert flux3_ref_g["11"]["class_type"] == "ReferenceMultiLatent"
    assert flux3_ref_g["11"]["inputs"]["resolution"] == "resize"
    assert flux3_ref_g["11"]["inputs"]["resolution.megapixels"] == 1.0
    assert flux3_ref_g["11"]["inputs"]["images.image0"] == ["20_1", 0]
    assert flux3_ref_g["11"]["inputs"]["images.image1"] == ["20_2", 0]
    assert flux3_ref_g["20_1"]["inputs"]["image"] == "r1.png"
    assert flux3_ref_g["8"]["inputs"]["positive"] == ["11", 0]
    assert flux3_ref_g["8"]["inputs"]["negative"] == ["11", 1]
    assert flux3_ref_g["11"]["inputs"]["vae"] == ["3", 0]
    assert flux3_ref_g["11"]["inputs"]["positive"] == ["4", 0]
    assert flux3_ref_g["11"]["inputs"]["negative"] == ["5", 0]

    # >4 refs et chaines vides : troncature a 4 references utiles
    flux3_many_g = _g("1", "2", "3", "4", "5", "6", "7", "8", "9", "10")
    graphs.configure_flux3_klein_graph(
        flux3_many_g, prompt="Many refs", ratio="1:1", seed=5, prefix="task_f3m",
        image_filenames=["r1.png", "", "r2.png", "r3.png", "r4.png", "r5.png"],
    )
    assert flux3_many_g["11"]["inputs"]["images.image3"] == ["20_4", 0]
    assert "images.image4" not in flux3_many_g["11"]["inputs"]
    assert "20_5" not in flux3_many_g

    graphs.configure_noctq_multiref_edit_graph(
        {"5": None, "6": None}, prompt="p", image_filenames=[],
    )
    graphs.configure_flashvsr_graph(
        {"3": None, "5": None}, video_filename="v.mp4",
        target_w=1920, target_h=1080, prefix="p", has_audio=False,
    )
    ace_g = _g("5", "7", "8", "10")
    graphs.configure_acestep_graph(ace_g, tags="piano", duration_sec=float("nan"), language="xx")
    assert ace_g["5"]["inputs"]["language"] == "en" and ace_g["7"]["inputs"]["seconds"] == 30.0

    ltx_g = _g("2", "6", "7", "8", "9", "10", "12", "20", "28", "29", "30", "31")
    graphs.configure_ltx25_graph(
        ltx_g, prompt="dramatic", seed=7, duration_sec=5.0, ratio="9:16",
        prefix="video/heretic", image_filename="s.png",
        text_encoder_name="gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors",
    )
    assert ltx_g["2"]["inputs"]["clip_name"] == (
        "gemma4-12b-ltx-2.5-heretic-int8-convrot.safetensors"
    )
    assert ltx_g["31"]["inputs"]["width"] == 704 and ltx_g["31"]["inputs"]["height"] == 1280

    assert graphs.compute_longcat_frame_count(5.0, 3.86) == 101
    assert graphs.compute_longcat_frame_count(5.0, 0.0) == 125
    assert graphs.compute_longcat_frame_count(10.0, 12.0) == 201
    lc_g = _g("1", "7", "8", "10", "11", "12", "14", "16", "20", "21", "22", "31")
    graphs.configure_longcat_avatar_graph(
        lc_g, image_filename="two.png", audio_filenames=["a1.wav", "a2.wav"],
        prompt="dialog", num_frames=101, width=480, height=832,
        seed=99, prefix="lc", mask_filenames=("ml.png", "mr.png"), blocks_to_swap=16,
    )
    assert lc_g["1"]["inputs"]["blocks_to_swap"] == 16
    assert lc_g["11"]["inputs"]["multi_audio_type"] == "add"
    assert lc_g["20"]["inputs"]["audio"] == "a2.wav"
    assert lc_g["21"]["inputs"]["image"] == "ml.png"
    assert lc_g["22"]["inputs"]["image"] == "mr.png"
    with pytest.raises(ValueError, match="image source"):
        graphs.configure_longcat_avatar_graph(
            _g("1"), image_filename="", audio_filenames=["a.wav"], prompt="x", num_frames=97,
        )
    with pytest.raises(ValueError, match="piste audio"):
        graphs.configure_longcat_avatar_graph(
            _g("1"), image_filename="i.png", audio_filenames=[], prompt="x", num_frames=97,
        )
