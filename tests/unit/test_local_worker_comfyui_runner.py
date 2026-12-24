"""Tests unitaires exhaustifs pour app/local_worker/comfyui_runner.py."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.local_worker import catalog, comfyui_runner, media_io
from app.local_worker.schemas import InferRequest


def _write_setup_graphs(comfy_dir: Path) -> None:
    setup = comfy_dir / "_setup"
    setup.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {
        "Wan22_I2V_LightX2V_api.json": {
            "1": {"class_type": "LoadImage", "inputs": {"image": "init.png"}},
            "2": {
                "class_type": "WanImageToVideo",
                "inputs": {"length": 81, "width": 832, "height": 480},
            },
            "3": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 1}},
            "5": {"class_type": "VHS_VideoCombine", "inputs": {"filename_prefix": "v"}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "init"}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "neg"}},
        },
        "LTX25_T2V_api.json": {
            "1": {"class_type": "LoadImage", "inputs": {"image": "init.png"}},
            "2": {
                "class_type": "EmptyLTXVLatentVideo",
                "inputs": {"length": 97, "width": 768, "height": 512},
            },
            "3": {"class_type": "RandomNoise", "inputs": {"noise_seed": 1}},
            "5": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "v"}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "init"}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "neg"}},
        },
        "MiniMax_H3_T2V_Heretic_api.json": {
            "1": {"class_type": "LoadImage", "inputs": {"image": "init.png"}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "init"}},
            "3": {
                "class_type": "MochiLatentVideo",
                "inputs": {"width": 848, "height": 480, "length": 81},
            },
            "4": {"class_type": "KSampler", "inputs": {"seed": 1, "steps": 25}},
            "5": {"class_type": "VHS_VideoCombine", "inputs": {"filename_prefix": "v"}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "neg"}},
        },
    }
    files["LTX25_I2V_api.json"] = files["LTX25_T2V_api.json"]
    files["MiniMax_H3_I2V_Heretic_api.json"] = files["MiniMax_H3_T2V_Heretic_api.json"]
    for name, payload in files.items():
        (setup / name).write_text(json.dumps(payload), encoding="utf-8")


def _install_common_stubs(
    monkeypatch: pytest.MonkeyPatch, comfy_dir: Path, src_file: Path
) -> dict[str, Any]:
    async def fake_extract(mp4_path: Path, dest_png: Path) -> None:
        dest_png.parent.mkdir(parents=True, exist_ok=True)
        dest_png.write_bytes(b"png")

    async def fake_stage(
        src_str: str | None, *, prefix: str, task_id: str, output_dir: Path,
        staged_cleanup_files: list[Path],
    ) -> str | None:
        if not src_str:
            return None
        staged = comfy_dir / "input" / f"{prefix}.png"
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_bytes(b"img")
        staged_cleanup_files.append(staged)
        return staged.name

    async def fake_noctq(**kwargs: Any) -> str:
        return "noctq_start.png"

    async def fake_concat(
        parts: list[Path], target: Path, cancel_event: asyncio.Event | None = None
    ) -> bool:
        target.write_bytes(b"merged" * len(parts))
        return True

    async def submit_ok(
        graph: dict[str, Any], base: str, tid: str, ce: asyncio.Event, pref: str
    ) -> Path:
        return src_file

    async def post_ok(path: Path, txt: str, dur: float) -> None:
        return None

    monkeypatch.setattr(catalog, "_COMFYUI_DIR", comfy_dir)
    monkeypatch.setattr(comfyui_runner, "extract_last_frame_ffmpeg", fake_extract)
    monkeypatch.setattr(comfyui_runner, "stage_comfy_start_image", fake_stage)
    monkeypatch.setattr(comfyui_runner, "generate_noctq_start_frame", fake_noctq)
    monkeypatch.setattr("app.services.video_postprocess.concat_video_segments_ffmpeg", fake_concat)
    return {"submit_ok": submit_ok, "post_ok": post_ok, "fake_concat": fake_concat}


def test_parse_duration_and_mark_cancelled() -> None:
    """Couvre _parse_positive_duration et _mark_cancelled sur cas valides et invalides."""
    assert comfyui_runner._parse_positive_duration("8s", default=5.0) == 8.0
    assert comfyui_runner._parse_positive_duration("bad", default=5.0) == 5.0
    assert comfyui_runner._parse_positive_duration("nan", default=5.0) == 5.0
    assert comfyui_runner._parse_positive_duration("-2", default=5.0) == 5.0
    assert comfyui_runner._parse_positive_duration("0.4", default=5.0, min_sec=1.0) == 1.0

    tasks: dict[str, dict[str, Any]] = {"t1": {"status": "processing"}}
    comfyui_runner._mark_cancelled(tasks, "t1")
    assert tasks["t1"] == {"status": "cancelled", "errorMessage": "Annulée par l'utilisateur"}
    comfyui_runner._mark_cancelled(tasks, "absent")


@pytest.mark.asyncio
async def test_chained_video_chunks_happy_cancel_and_merge_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Vérifie le chaînage multi-segments, l'annulation et l'erreur d'assemblage."""
    comfy_dir = tmp_path / "comfy"
    (comfy_dir / "input").mkdir(parents=True)
    src_mp4 = tmp_path / "src.mp4"
    src_mp4.write_bytes(b"mp4")
    out_mp4 = tmp_path / "out.mp4"
    stubs = _install_common_stubs(monkeypatch, comfy_dir, src_mp4)
    seen_frames: list[str | None] = []

    async def build_graph(idx: int, dur: float, frame: str | None, pref: str) -> dict[str, Any]:
        seen_frames.append(frame)
        return {"idx": idx, "dur": dur, "pref": pref}

    async def call_chunks(
        tid: str, durations: list[float], *, ce: asyncio.Event | None = None, submit: Any = None
    ) -> tuple[bool, dict[str, dict[str, Any]]]:
        tmap: dict[str, dict[str, Any]] = {tid: {}}
        ok = await comfyui_runner._run_chained_video_chunks(
            task_id=tid, file_path=out_mp4, cancel_event=ce or asyncio.Event(), tasks=tmap,
            comfy_dir=comfy_dir, staged_cleanup_files=[], step_label="Wan 2.2",
            tmp_prefix="wan_chunks", frame_prefix="chain", chunk_durations=durations,
            initial_frame="init.png", merge_error_msg="merge failed",
            submit_fn=submit or stubs["submit_ok"], build_chunk_graph=build_graph,
        )
        return ok, tmap

    ok, _ = await call_chunks("t1", [5.0, 5.0])
    assert ok is True and seen_frames == ["init.png", "chain_t1_c01.png"]
    assert out_mp4.read_bytes() == b"mergedmerged"

    ce = asyncio.Event()
    ce.set()
    ok_c1, tc1 = await call_chunks("tc1", [5.0], ce=ce)
    assert ok_c1 is False and tc1["tc1"]["status"] == "cancelled"

    async def submit_cancel(*args: Any) -> Path:
        raise asyncio.CancelledError

    ok_c2, tc2 = await call_chunks("tc2", [5.0], submit=submit_cancel)
    assert ok_c2 is False and tc2["tc2"]["status"] == "cancelled"

    async def fake_concat_fail(*args: Any, **kwargs: Any) -> bool:
        return False

    monkeypatch.setattr(
        "app.services.video_postprocess.concat_video_segments_ffmpeg", fake_concat_fail
    )
    with pytest.raises(RuntimeError, match="merge failed"):
        await call_chunks("te", [5.0])


@pytest.mark.asyncio
async def test_story_segments_errors_fallbacks_and_anchors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Couvre _run_story_segments : erreurs manquantes, fallbacks, ancres et annulations."""
    comfy_dir = tmp_path / "comfy"
    _write_setup_graphs(comfy_dir)
    uploads_dir, out_dir = tmp_path / "uploads", tmp_path / "outputs"
    uploads_dir.mkdir()
    out_dir.mkdir()
    src_mp4 = tmp_path / "seg.mp4"
    src_mp4.write_bytes(b"mp4")
    stubs = _install_common_stubs(monkeypatch, comfy_dir, src_mp4)
    monkeypatch.setattr(media_io, "_STUDIO_UPLOADS_DIR", uploads_dir)
    segments = [
        {"index": 1, "duration_sec": 5, "action_prompt": "Plan un Léa court"},
        {"index": 2, "duration_sec": 5, "action_prompt": "Plan deux Léa sourit"},
    ]

    async def call_story(
        tid: str, mid: str, *, refs: dict[str, Any] | None = None,
        plan: dict[str, Any] | None = None, ce: asyncio.Event | None = None,
        submit: Any = None, post: Any = None,
    ) -> dict[str, dict[str, Any]]:
        tmap: dict[str, dict[str, Any]] = {tid: {}}
        await comfyui_runner._run_story_segments(
            task_id=tid, payload=InferRequest(modelId=mid, prompt="Léa", references=refs or {}),
            file_path=out_dir / f"{tid}.mp4", cancel_event=ce or asyncio.Event(),
            output_dir=out_dir, tasks=tmap, comfy_dir=comfy_dir, mid=mid, ratio="16:9",
            ratio_str="16:9 (Widescreen)", base_seed=42, effective_steps=25, wants_silent_lips=True,
            script_plan_data=plan, script_segments=segments, staged_cleanup_files=[],
            submit_fn=submit or stubs["submit_ok"], postprocess_fn=post or stubs["post_ok"],
        )
        return tmap

    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_resolve_minimax_h3_weights", lambda: None)
    with pytest.raises(RuntimeError, match="Wan 2.2"):
        await call_story("e1", "wan-2.2-i2v")
    with pytest.raises(RuntimeError, match="LTX-2.5"):
        await call_story("e2", "ltx-2.5")

    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: True)
    plan = {
        "scene_overview": "Rue nocturne",
        "character_profiles": [
            "ignored-non-dict",
            {"id": "../../escape", "label": "Léa", "description": "Robe", "first_seen_segment": 1},
        ],
    }
    for model_name in ("wan-2.2-i2v", "minimax-h3"):
        tid = f"s_{model_name.replace('.', '_')}"
        tmap = await call_story(tid, model_name, refs={"startFrame": "seed.png"}, plan=plan)
        assert tmap[tid]["progress"] == 100
        assert (uploads_dir / f"anchor_{tid}_escape.png").exists()
        assert not (tmp_path / "escape.png").exists()

    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: True)
    assert len((await call_story("sw", "wan-2.2-i2v"))["sw"]["completedSegments"]) == 2

    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: False)
    h3_w = ("u.safetensors", "c.safetensors", False)
    monkeypatch.setattr(comfyui_runner, "_resolve_minimax_h3_weights", lambda: h3_w)
    assert (await call_story("sm", "minimax-h3"))["sm"]["progress"] == 100

    ce = asyncio.Event()
    ce.set()
    assert (await call_story("c1", "minimax-h3", ce=ce))["c1"]["status"] == "cancelled"

    async def raise_cancel(*args: Any, **kwargs: Any) -> Any:
        raise asyncio.CancelledError

    r_c2 = await call_story("c2", "minimax-h3", submit=raise_cancel)
    r_c3 = await call_story("c3", "minimax-h3", post=raise_cancel)
    assert r_c2["c2"]["status"] == "cancelled" and r_c3["c3"]["status"] == "cancelled"


@pytest.mark.asyncio
async def test_prepare_single_video_all_routes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Couvre toutes les branches de _prepare_single_video (LTX, Wan, MiniMax, fallbacks)."""
    comfy_dir, out_dir = tmp_path / "comfy", tmp_path / "outputs"
    _write_setup_graphs(comfy_dir)
    out_dir.mkdir()
    src_mp4 = tmp_path / "chunk.mp4"
    src_mp4.write_bytes(b"mp4")
    stubs = _install_common_stubs(monkeypatch, comfy_dir, src_mp4)

    async def call_single(
        tid: str, mid: str, dur: str = "5s", *, refs: dict[str, Any] | None = None,
        ce: asyncio.Event | None = None,
    ) -> tuple[dict[str, Any], str, float, bool, bool]:
        req = InferRequest(
            modelId=mid, prompt="mer", parameters={"duration": dur}, references=refs or {}
        )
        return await comfyui_runner._prepare_single_video(
            task_id=tid,
            payload=req,
            file_path=out_dir / f"{tid}.mp4", cancel_event=ce or asyncio.Event(),
            output_dir=out_dir, tasks={tid: {}}, comfy_dir=comfy_dir, mid=mid, ratio="16:9",
            ratio_str="16:9 (Widescreen)", base_seed=1, effective_steps=20, wants_silent_lips=True,
            staged_cleanup_files=[], submit_fn=stubs["submit_ok"],
        )

    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_resolve_minimax_h3_weights", lambda: None)
    with pytest.raises(RuntimeError, match="LTX-2.5"):
        await call_single("e1", "ltx-2.5")
    with pytest.raises(RuntimeError, match="Wan 2.2"):
        await call_single("e2", "wan-2.2-i2v")

    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: True)
    for model_id in ("wan-2.2-i2v", "minimax-h3"):
        _, _, dur, direct, canc = await call_single("ltx1", model_id, refs={"imageRefs": ["r.png"]})
        assert dur == 5.0 and not direct and not canc

    _, _, dur_m, direct_m, canc_m = await call_single("ltxm", "ltx-2.5", dur="10s")
    assert dur_m == 10.0 and direct_m and not canc_m

    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: True)
    _, _, _, d_w1, c_w1 = await call_single("w1", "wan-2.2-i2v")
    assert not d_w1 and not c_w1
    refs_s = {"startFrame": "s.png"}
    _, _, _, d_wm, c_wm = await call_single("wm", "wan-2.2-i2v", dur="10s", refs=refs_s)
    assert d_wm and not c_wm
    ce_w = asyncio.Event()
    ce_w.set()
    _, _, _, d_wc, c_wc = await call_single("wc", "wan-2.2-i2v", dur="10s", refs=refs_s, ce=ce_w)
    assert d_wc and c_wc

    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: False)
    h3_w = ("u.safetensors", "c.safetensors", False)
    monkeypatch.setattr(comfyui_runner, "_resolve_minimax_h3_weights", lambda: h3_w)
    assert (await call_single("mm1", "minimax-h3", refs=refs_s))[3] is False
    assert (await call_single("mm2", "minimax-h3"))[3] is False


@pytest.mark.asyncio
async def test_execute_comfyui_infer_end_to_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Couvre execute_comfyui_infer : audio, image, story et post-traitement."""
    comfy_dir, out_dir = tmp_path / "comfy", tmp_path / "outputs"
    _write_setup_graphs(comfy_dir)
    out_dir.mkdir()
    sample_wav, raw_asset = out_dir / "voice.wav", tmp_path / "raw_result.bin"
    sample_wav.write_bytes(b"wav")
    raw_asset.write_bytes(b"asset-bytes")
    stubs = _install_common_stubs(monkeypatch, comfy_dir, raw_asset)

    async def fake_audio(*args: Any) -> tuple[dict[str, Any], str]:
        return {"audio": True}, "audio/test"

    async def fake_image(**kwargs: Any) -> tuple[dict[str, Any], str]:
        sf = comfy_dir / "staged_cleanup.png"
        sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_bytes(b"tmp")
        kwargs["staged_cleanup_files"].append(sf)
        return {"image": True}, "image/test"

    default_calls: list[str] = []

    async def fake_default_submit(
        g: dict[str, Any], b: str, tid: str, ce: asyncio.Event, pref: str, *, tasks: dict[str, Any]
    ) -> Path:
        default_calls.append(pref)
        return raw_asset

    post_calls: list[Path | None] = []

    async def fake_post(target: Path, prompt_text: str, dur: float, **kwargs: Any) -> None:
        if "cancel_post" in prompt_text:
            raise asyncio.CancelledError
        post_calls.append(kwargs.get("char_voice_sample"))

    monkeypatch.setattr(comfyui_runner, "prepare_audio_graph", fake_audio)
    monkeypatch.setattr(comfyui_runner, "prepare_image_graph", fake_image)
    monkeypatch.setattr(comfyui_runner, "submit_and_wait_comfyui", fake_default_submit)
    monkeypatch.setattr(comfyui_runner, "postprocess_video_file", fake_post)
    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: False)
    monkeypatch.setattr(comfyui_runner, "_is_wan22_ready", lambda: False)
    h3_w = ("u.safetensors", "c.safetensors", False)
    monkeypatch.setattr(comfyui_runner, "_resolve_minimax_h3_weights", lambda: h3_w)

    t_img: dict[str, dict[str, Any]] = {"img1": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="img1",
        payload=InferRequest(modelId="qwen-image-2.1-heretic", type="image", prompt="p"),
        file_path=out_dir / "img1.png", cancel_event=asyncio.Event(),
        output_dir=out_dir, tasks=t_img,
    )
    assert t_img["img1"]["progress"] == 100 and default_calls == ["image/test"]
    assert not (comfy_dir / "staged_cleanup.png").exists()

    t_aud: dict[str, dict[str, Any]] = {"aud1": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="aud1", payload=InferRequest(modelId="ace-step-1.5", type="audio", prompt="jazz"),
        file_path=out_dir / "aud1.mp3", cancel_event=asyncio.Event(), output_dir=out_dir,
        tasks=t_aud, submit_fn=stubs["submit_ok"],
    )
    assert t_aud["aud1"]["progress"] == 100

    t_st: dict[str, dict[str, Any]] = {"st1": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="st1",
        payload=InferRequest(
            modelId="minimax-h3", type="video", prompt="Plan 1: Mer calme\nPlan 2: Vague haute",
            parameters={"characterVoiceStyle": "warm", "characterVoiceSamplePath": str(sample_wav)},
        ),
        file_path=out_dir / "st1.mp4", cancel_event=asyncio.Event(), output_dir=out_dir,
        tasks=t_st, submit_fn=stubs["submit_ok"],
    )
    assert t_st["st1"]["progress"] == 100
    assert post_calls == [sample_wav.resolve(), sample_wav.resolve()]

    t_vc: dict[str, dict[str, Any]] = {"vidc": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="vidc",
        payload=InferRequest(modelId="minimax-h3", type="video", prompt="cancel_post"),
        file_path=out_dir / "vidc.mp4", cancel_event=asyncio.Event(), output_dir=out_dir,
        tasks=t_vc, submit_fn=stubs["submit_ok"],
    )
    assert t_vc["vidc"]["status"] == "cancelled"

    # skip_postprocess=True sur mode story + scriptPlan invalide ignoré
    pre_count = len(post_calls)
    t_skip: dict[str, dict[str, Any]] = {"sk1": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="sk1",
        payload=InferRequest(
            modelId="minimax-h3", type="video", prompt="Plan 1: Mer\nPlan 2: Ciel",
            parameters={"scriptPlan": {"segments": ["bad"]}},
        ),
        file_path=out_dir / "sk1.mp4", cancel_event=asyncio.Event(), output_dir=out_dir,
        tasks=t_skip, skip_postprocess=True, submit_fn=stubs["submit_ok"],
    )
    assert t_skip["sk1"]["progress"] == 100 and len(post_calls) == pre_count

    # CancelledError durant active_submit (tir simple) marque tasks & cancel_event
    async def raise_submit_cancel(*args: Any) -> Path:
        raise asyncio.CancelledError

    ce_sub = asyncio.Event()
    t_subc: dict[str, dict[str, Any]] = {"subc": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="subc", payload=InferRequest(modelId="minimax-h3", type="video", prompt="x"),
        file_path=out_dir / "subc.mp4", cancel_event=ce_sub, output_dir=out_dir,
        tasks=t_subc, submit_fn=raise_submit_cancel,
    )
    assert t_subc["subc"]["status"] == "cancelled" and ce_sub.is_set()

    monkeypatch.setattr(comfyui_runner, "_is_ltx25_ready", lambda: True)
    ce_chunk = asyncio.Event()
    ce_chunk.set()
    t_lc: dict[str, dict[str, Any]] = {"vlc": {}}
    await comfyui_runner.execute_comfyui_infer(
        task_id="vlc",
        payload=InferRequest(
            modelId="ltx-2.5", type="video", prompt="ok", parameters={"duration": "10s"}
        ),
        file_path=out_dir / "vlc.mp4", cancel_event=ce_chunk, output_dir=out_dir,
        tasks=t_lc, submit_fn=stubs["submit_ok"],
    )
    assert t_lc["vlc"]["status"] == "cancelled"
