"""Tests unitaires pour TaskOrchestrator (app/services/task_orchestrator.py)."""

from __future__ import annotations

import asyncio

import pytest

from app.models.domain import (
    Asset,
    BrandKit,
    Color,
    Generation,
    GenerationParameters,
    GenerationReferences,
    TaskStatus,
)
from app.services.brand_compiler import BrandContextCompiler
from app.services.task_orchestrator import GenerationCreateRequest, TaskOrchestrator
from app.storage.json_store import JSONDocumentStore
from app.storage.media_store import MediaFileStore


class MockWorkerGateway:
    def __init__(self):
        self.inferred_specs, self.cancelled_tasks = [], []
        self.default_status = {"status": "completed", "progress": 100, "artifactUri": "output.mp4"}

    async def get_active_worker_url(self):
        return "local", "http://127.0.0.1:8190"

    async def list_models(self):
        return []

    async def infer(self, spec: dict, *args, **kwargs):
        self.inferred_specs.append(spec)
        return {"taskId": spec["taskId"], "status": "queued"}

    async def get_task_status(self, task_id: str, *args, **kwargs):
        return self.default_status

    async def cancel_task(self, task_id: str, *args, **kwargs):
        self.cancelled_tasks.append(task_id)
        return {"status": "cancelled", "taskId": task_id}

    async def download_file(self, path: str, *args, **kwargs):
        return b"MOCK_MP4_BINARY_DATA"

    async def aclose(self):
        pass


@pytest.fixture
def stores(tmp_path):
    d, o = tmp_path / "data", tmp_path / "outputs"
    d.mkdir()
    o.mkdir()
    return JSONDocumentStore(d), MediaFileStore(o)


@pytest.fixture
def sample_kit():
    return BrandKit(
        id="bk_neon",
        name="Neon Corp",
        overview="Cyberpunk aesthetic",
        colors=[Color(hex="#00FFCC", label="Cyan")],
        referenceImages=[Asset(id="ref1", filePath="/data/assets/neon.jpg")],
    )


@pytest.mark.asyncio
async def test_submit_generation_compiles_brand_kit_and_persists(stores, sample_kit):
    js, ms = stores
    await js.write_list("brand_kits.json", [sample_kit.model_dump()])
    await js.write_list("generations.json", [])

    worker = MockWorkerGateway()
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.01)

    req = GenerationCreateRequest(
        prompt="A neon car",
        modelId="wan2.1-t2v-14b",
        type="video",
        brandKitId="bk_neon",
        parameters=GenerationParameters(seed=42),
        references=GenerationReferences(imageRefs=["data/assets/user_ref.png"]),
    )

    gen = await orch.submit_generation(req)
    assert gen.id.startswith("gen_") and "[Brand Identity: Neon Corp]" in gen.compiledPrompt
    await orch.wait_task(gen.id, timeout=2.0)

    assert len(worker.inferred_specs) == 1 and worker.inferred_specs[0]["taskId"] == gen.id
    saved = next(g for g in await js.read_list("generations.json") if g["id"] == gen.id)
    assert saved["status"] == TaskStatus.COMPLETED.value and saved["filePath"] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("req_type", ["lip_sync", "lipsync", "LIP_SYNC"])
async def test_submit_generation_lipsync_extensionless_uri_saves_mp4(stores, req_type):
    js, ms = stores
    await js.write_list("generations.json", [])

    worker = MockWorkerGateway()
    worker.default_status = {
        "status": "completed",
        "progress": 100,
        "artifactUri": "result_blob",
    }
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.01)

    req = GenerationCreateRequest(
        prompt='@Marcus "Test extension"',
        modelId="wan2.2-s2v",
        type=req_type,
    )
    gen = await orch.submit_generation(req)
    await orch.wait_task(gen.id, timeout=2.0)

    saved = next(g for g in await js.read_list("generations.json") if g["id"] == gen.id)
    assert saved["status"] == TaskStatus.COMPLETED.value
    assert saved["filePath"] is not None and saved["filePath"].endswith(".mp4")


@pytest.mark.asyncio
async def test_cancel_running_task_is_idempotent(stores):
    js, ms = stores
    await js.write_list("generations.json", [])
    worker = MockWorkerGateway()
    worker.default_status = {"status": "running", "progress": 40}

    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.05)
    req = GenerationCreateRequest(prompt="Long run", modelId="wan2.1-t2v-14b")
    gen = await orch.submit_generation(req)

    await asyncio.sleep(0.02)
    assert (await orch.cancel_task(gen.id))["status"] == "cancelled"
    assert (await orch.cancel_task(gen.id))["status"] == "cancelled"
    assert gen.id in worker.cancelled_tasks

    saved = next(g for g in await js.read_list("generations.json") if g["id"] == gen.id)
    assert saved["status"] == TaskStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_cancel_already_completed_task_does_not_modify(stores):
    js, ms = stores
    await js.write_list(
        "generations.json", [{"id": "gen_done", "status": TaskStatus.COMPLETED.value}]
    )
    worker = MockWorkerGateway()
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler())

    res = await orch.cancel_task("gen_done")
    assert res["status"] == TaskStatus.COMPLETED.value and "gen_done" not in worker.cancelled_tasks


@pytest.mark.asyncio
async def test_cancel_already_failed_task_does_not_modify(stores):
    js, ms = stores
    await js.write_list(
        "generations.json", [{"id": "gen_failed", "status": TaskStatus.FAILED.value}]
    )
    worker = MockWorkerGateway()
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler())

    res = await orch.cancel_task("gen_failed")
    assert res["status"] == TaskStatus.FAILED.value and "gen_failed" not in worker.cancelled_tasks


@pytest.mark.asyncio
async def test_task_failure_on_worker_error(stores):
    js, ms = stores
    await js.write_list("generations.json", [])
    worker = MockWorkerGateway()
    worker.default_status = {"status": "failed", "error": "CUDA out of memory"}

    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.01)
    gen = await orch.submit_generation(
        GenerationCreateRequest(prompt="Fail", modelId="wan2.1-t2v-14b")
    )
    await orch.wait_task(gen.id, timeout=2.0)

    saved = next(g for g in await js.read_list("generations.json") if g["id"] == gen.id)
    assert (
        saved["status"] == TaskStatus.FAILED.value and "CUDA out of memory" in saved["errorMessage"]
    )


@pytest.mark.asyncio
async def test_terminal_state_sanctuary(stores):
    js, ms = stores
    gen_dummy = Generation(
        id="gen_term_1",
        status=TaskStatus.CANCELLED,
        prompt="p",
        modelId="m",
        modelName="M",
        parameters=GenerationParameters(seed=0),
        errorMessage="Cancelled",
    )
    await js.write_list("generations.json", [gen_dummy.model_dump()])
    orch = TaskOrchestrator(js, ms, MockWorkerGateway(), BrandContextCompiler())

    # Tentative d'écraser vers COMPLETED
    updated = await orch._update_generation(
        "gen_term_1", status=TaskStatus.COMPLETED.value, progress=100
    )
    assert updated.status == TaskStatus.CANCELLED

    saved = next(g for g in await js.read_list("generations.json") if g["id"] == "gen_term_1")
    assert saved["status"] == TaskStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_text_only_model_clears_image_refs(stores):
    js, ms = stores
    await js.write_list("generations.json", [])
    orch = TaskOrchestrator(js, ms, MockWorkerGateway(), BrandContextCompiler())

    req = GenerationCreateRequest(
        prompt="Write a poem",
        modelId="qwen2.5-7b-instruct",
        type="text",
        references=GenerationReferences(imageRefs=["data/assets/dummy.png"]),
    )
    gen = await orch.submit_generation(req)
    assert gen.references.imageRefs == []


@pytest.mark.asyncio
async def test_subscribe_task_orphaned_exits_cleanly(stores):
    js, ms = stores
    gen = Generation(
        id="gen_orphan_test",
        status=TaskStatus.RUNNING,
        prompt="p",
        modelId="m",
        modelName="M",
        parameters=GenerationParameters(seed=0),
    )
    await js.write_list("generations.json", [gen.model_dump()])
    orch = TaskOrchestrator(js, ms, MockWorkerGateway(), BrandContextCompiler())

    events = []
    async for evt in orch.subscribe_task("gen_orphan_test", keepalive_timeout=0.05):
        events.append(evt)
    assert len(events) == 1
    assert "running" in events[0]


@pytest.mark.asyncio
async def test_subscribe_task_drains_queued_final_event_when_inactive(stores):
    js, ms = stores
    gen = Generation(
        id="gen_queued_final",
        status=TaskStatus.RUNNING,
        prompt="p",
        modelId="m",
        modelName="M",
        parameters=GenerationParameters(seed=0),
    )
    await js.write_list("generations.json", [gen.model_dump()])
    orch = TaskOrchestrator(js, ms, MockWorkerGateway(), BrandContextCompiler())

    gen_sub = orch.subscribe_task("gen_queued_final", keepalive_timeout=0.05)
    first_evt = await gen_sub.__anext__()
    assert "running" in first_evt

    assert "gen_queued_final" in orch._listeners
    q = orch._listeners["gen_queued_final"][0]
    await q.put({"type": "completed", "status": "completed", "filePath": "assets/final.png"})

    second_evt = await gen_sub.__anext__()
    assert "completed" in second_evt
    assert "assets/final.png" in second_evt

    with pytest.raises(StopAsyncIteration):
        await gen_sub.__anext__()


@pytest.mark.asyncio
async def test_update_generation_serializes_pydantic_parameters(stores):
    js, ms = stores
    gen = Generation(
        id="gen_pydantic_serialize",
        status=TaskStatus.RUNNING,
        prompt="test prompt",
        modelId="m",
        modelName="M",
        parameters=GenerationParameters(seed=42),
    )
    await js.write_list("generations.json", [gen.model_dump()])
    orch = TaskOrchestrator(js, ms, MockWorkerGateway(), BrandContextCompiler())

    # On passe directement un objet Pydantic GenerationParameters avec characterAnchors
    params = GenerationParameters(
        seed=42,
        characterAnchors={"char_1": {"label": "Man", "sourceShotIndex": 1}},
    )
    updated = await orch._update_generation(
        "gen_pydantic_serialize",
        allow_from_terminal=True,
        parameters=params,
    )
    assert updated is not None
    assert updated.parameters.characterAnchors["char_1"]["label"] == "Man"

    # Vérification que le fichier JSON sur disque est valide et lisible
    raw_list = await js.read_list("generations.json")
    assert raw_list[0]["parameters"]["characterAnchors"]["char_1"]["label"] == "Man"


@pytest.mark.asyncio
async def test_submit_generation_compiles_camera_motion_for_video(stores):
    js, ms = stores
    await js.write_list("generations.json", [])
    await js.write_list("characters.json", [])

    worker = MockWorkerGateway()
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.01)

    req = GenerationCreateRequest(
        prompt="Cyberpunk street in the rain",
        modelId="wan2.1-t2v-14b",
        type="video",
        parameters=GenerationParameters(seed=7, cameraMotion="orbit"),
    )

    gen = await orch.submit_generation(req)
    await orch.wait_task(gen.id, timeout=2.0)

    assert gen.parameters.cameraMotion == "orbit"
    expected_motion = "[Camera Motion: orbital tracking shot around subject]"
    assert expected_motion in gen.compiledPrompt
    assert len(worker.inferred_specs) == 1
    assert expected_motion in worker.inferred_specs[0]["prompt"]
    assert worker.inferred_specs[0]["parameters"]["cameraMotion"] == "orbit"


@pytest.mark.asyncio
async def test_submit_generation_preserves_camera_motion_and_brand_on_auto_chaining(stores):
    js, ms = stores
    await js.write_list("generations.json", [])
    await js.write_list("characters.json", [])
    kit = BrandKit(
        id="bk-motion",
        name="Motion Brand",
        overview="Minimalist futuristic",
        colors=[Color(hex="#00FFAA", label="Neon")],
    )
    await js.write_list("brand_kits.json", [kit.model_dump()])

    worker = MockWorkerGateway()
    orch = TaskOrchestrator(js, ms, worker, BrandContextCompiler(), poll_interval=0.01)

    orig_params = GenerationParameters(
        seed=0,
        duration="auto",
        cameraMotion="Dolly-In",
    )
    req = GenerationCreateRequest(
        prompt="Plan 1: A hero walks into the neon alley. Plan 2: He looks up at the skyline.",
        modelId="wan2.1-t2v-14b",
        type="video",
        brandKitId="bk-motion",
        parameters=orig_params,
    )

    gen = await orch.submit_generation(req)
    await orch.wait_task(gen.id, timeout=2.0)

    # Ne mute pas req.parameters appelant
    assert orig_params.duration == "auto"
    assert gen.sequenceTotal is not None and gen.sequenceTotal >= 2
    assert "[Brand Identity: Motion Brand]" in gen.compiledPrompt
    assert "[Camera Motion: smooth dolly-in camera movement]" in gen.compiledPrompt
    assert all(
        "[Camera Motion: smooth dolly-in camera movement]" in seg["action_prompt"]
        for seg in (gen.parameters.scriptPlan or {}).get("segments", [])
    )
