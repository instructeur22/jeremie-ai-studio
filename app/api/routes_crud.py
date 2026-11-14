"""Routeurs CRUD documentaires pour Jeremie AI Studio (app/api/routes_crud.py).

Expose :
- GET /api/generations (filtres : favorite, mediaType, projectId, q)
- PATCH /api/generations/{id}/favorite
- DELETE /api/generations/{id} (suppression atomique JSON + fichiers via MediaFileStore)
- GET /api/brand-kits
- POST /api/brand-kits (Blank, files, website)
- GET /api/projects
- POST /api/projects
- POST /api/config/colab-url
"""

from __future__ import annotations

import asyncio
import contextlib
import mimetypes
import os
import re
import uuid
import weakref
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, field_validator

from app.config import (
    ASSETS_DIR,
    BRAND_KITS_FILE,
    CONFIG_FILE,
    DATA_DIR,
    GENERATIONS_FILE,
    OUTPUTS_DIR,
    PROJECTS_FILE,
    UPLOADS_DIR,
)
from app.models.domain import HEX_COLOR_REGEX, Project, StudioConfig, TaskStatus
from app.services.brand_extractor import BrandKitExtractor
from app.services.video_frames import extract_video_thumbnail
from app.storage.json_store import JSONDocumentStore
from app.storage.media_file_store_64k import MediaFileStore64k
from app.storage.media_store import MediaFileStore

router = APIRouter(prefix="/api", tags=["CRUD"])

# Instances par défaut (surchargées dans les tests via dependency injection ou app.state)
_json_store = JSONDocumentStore(DATA_DIR)
_media_store = MediaFileStore64k(OUTPUTS_DIR, json_store=_json_store)
_extractor = BrandKitExtractor(ASSETS_DIR)


def get_json_store() -> JSONDocumentStore:
    """Fournisseur de dépendance pour le store JSON partagé."""
    return _json_store


def get_media_store() -> MediaFileStore:
    """Fournisseur de dépendance pour le store média partagé."""
    return _media_store


def verify_trusted_origin(request: Request) -> None:
    """Protection stricte anti-CSRF et contre les écritures cross-origin non sollicitées."""
    sec_site = request.headers.get("sec-fetch-site")
    if sec_site == "cross-site":
        raise HTTPException(
            status_code=403, detail="Requête cross-origin non autorisée (protection CSRF)"
        )
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.hostname not in {"localhost", "127.0.0.1", "testserver", "test"}:
            raise HTTPException(
                status_code=403, detail=f"Origine cross-site non autorisée : '{origin}'"
            )


class ColabUrlUpdate(BaseModel):
    tunnelUrl: str
    secret: str | None = None


class ProjectCreate(BaseModel):
    name: str
    description: str | None = None
    colorTag: str | None = None
    storagePath: str | None = None

    @field_validator("colorTag")
    @classmethod
    def validate_color_tag(cls, v: str | None) -> str | None:
        if v is not None and not HEX_COLOR_REGEX.match(v):
            raise ValueError(f"colorTag doit être un code hexadécimal valide : '{v}'")
        return v.upper() if v else None


class GenerationMetadataUpdate(BaseModel):
    rating: int | None = None
    tags: list[str] | None = None


# --- Generations ---


@router.get("/generations", response_model=list[dict[str, Any]])
async def list_generations(
    favorite: bool | None = Query(default=None),
    mediaType: str | None = Query(default=None),
    projectId: str | None = Query(default=None),
    minRating: int | None = Query(default=None),
    tag: str | None = Query(default=None),
    sequenceId: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    items = await _json_store.read_list("generations.json")
    results = [
        item
        for item in items
        if (favorite is None or item.get("isFavorite") == favorite)
        and (not mediaType or item.get("mediaType") == mediaType)
        and (
            not projectId
            or item.get("projectId") == projectId
            or (
                projectId == SYSTEM_UNCATEGORIZED_PROJECT_ID
                and not item.get("projectId")
            )
        )
        and (minRating is None or int(item.get("rating") or 0) >= minRating)
        and (not tag or any(tag.lower() == str(t).lower() for t in (item.get("tags") or [])))
        and (not sequenceId or item.get("sequenceId") == sequenceId)
        and (
            not q
            or q.lower() in str(item.get("prompt", "")).lower()
            or q.lower() in str(item.get("modelName", "")).lower()
            or any(q.lower() in str(t).lower() for t in (item.get("tags") or []))
        )
    ]
    results.sort(key=lambda x: str(x.get("createdAt", "")), reverse=True)
    return results


@router.patch(
    "/generations/{generation_id}/metadata",
    response_model=dict[str, Any],
    dependencies=[Depends(verify_trusted_origin)],
)
async def update_generation_metadata(
    generation_id: str, payload: GenerationMetadataUpdate
) -> dict[str, Any]:
    """Met à jour la note (0-5 étoiles) et/ou les tags d'une génération."""
    async with _json_store.lock_for("generations.json"):
        items = await _json_store.read_list_unlocked("generations.json")
        for item in items:
            if item.get("id") == generation_id:
                if payload.rating is not None:
                    item["rating"] = max(0, min(5, int(payload.rating)))
                if payload.tags is not None:
                    clean_tags = [t.strip() for t in payload.tags if t and t.strip()]
                    item["tags"] = list(dict.fromkeys(clean_tags))
                await _json_store.write_list_unlocked("generations.json", items)
                return item
    raise HTTPException(status_code=404, detail="Génération introuvable")


@router.patch(
    "/generations/{generation_id}/favorite",
    response_model=dict[str, Any],
    dependencies=[Depends(verify_trusted_origin)],
)
async def toggle_favorite(generation_id: str) -> dict[str, Any]:
    async with _json_store.lock_for("generations.json"):
        items = await _json_store.read_list_unlocked("generations.json")
        for item in items:
            if item.get("id") == generation_id:
                item["isFavorite"] = not bool(item.get("isFavorite", False))
                await _json_store.write_list_unlocked("generations.json", items)
                return item
    raise HTTPException(status_code=404, detail="Génération introuvable")


@router.delete(
    "/generations/{generation_id}",
    response_model=dict[str, Any],
    dependencies=[Depends(verify_trusted_origin)],
)
async def delete_generation(generation_id: str) -> dict[str, Any]:
    async with _json_store.lock_for("generations.json"):
        items = await _json_store.read_list_unlocked("generations.json")
        target = next((it for it in items if it.get("id") == generation_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail="Génération introuvable")

        try:
            staged = await _media_store.stage_delete_media(
                target.get("filePath"), target.get("thumbnailPath")
            )
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"Échec suppression : {e}") from e

        try:
            rem = [it for it in items if it.get("id") != generation_id]
            await _json_store.write_list_unlocked("generations.json", rem)
        except Exception:
            await _media_store.rollback_delete_media(staged)
            raise

        await _media_store.commit_delete_media(staged)
    return {"deleted": True, "id": generation_id}


MAX_UPLOAD_BYTES = 50 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 64 * 1024
_SAFE_INLINE_MEDIA_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/avif",
    "video/mp4",
    "video/webm",
    "video/quicktime",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/ogg",
    "audio/mp4",
}


async def _project_storage_roots() -> tuple[Path, ...]:
    projects = await _json_store.read_list(PROJECTS_FILE.name)
    return tuple(Path(str(proj["storagePath"])) for proj in projects if proj.get("storagePath"))


def _resolve_existing_file(path_str: str, extra_roots: tuple[Path, ...] = ()) -> Path | None:
    try:
        p = Path(path_str).resolve(strict=True)
    except OSError:
        return None
    if not p.is_file():
        return None
    media_root = getattr(_media_store, "outputs_dir", OUTPUTS_DIR)
    allowed_roots = [media_root, OUTPUTS_DIR, ASSETS_DIR, UPLOADS_DIR, *extra_roots]
    for root in allowed_roots:
        with contextlib.suppress(OSError):
            if p.is_relative_to(Path(root).resolve()):
                return p
    return None


@router.get("/generations/{generation_id}/file")
async def get_generation_file(generation_id: str) -> FileResponse:
    items = await _json_store.read_list("generations.json")
    gen = next((it for it in items if it.get("id") == generation_id), None)
    if not gen or not gen.get("filePath"):
        raise HTTPException(status_code=404, detail="Fichier introuvable")
    extra_roots = await _project_storage_roots()
    path = await asyncio.to_thread(_resolve_existing_file, gen["filePath"], extra_roots)
    if not path:
        raise HTTPException(status_code=404, detail="Fichier introuvable sur disque")
    media_type, _ = mimetypes.guess_type(str(path))
    resolved_type = media_type or "application/octet-stream"
    headers = {"X-Content-Type-Options": "nosniff"}
    if resolved_type not in _SAFE_INLINE_MEDIA_TYPES:
        headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
    return FileResponse(path=path, media_type=resolved_type, headers=headers)


_VIDEO_THUMB_EXTS = frozenset({".mp4", ".mov", ".webm", ".mkv", ".avi"})
_THUMB_LOCKS: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


async def _persist_lazy_thumbnail(generation_id: str, thumb_path: Path) -> None:
    new_thumb = str(thumb_path)
    async with _json_store.lock_for(GENERATIONS_FILE.name):
        items = await _json_store.read_list_unlocked(GENERATIONS_FILE.name)
        changed = False
        for it in items:
            if it.get("id") == generation_id and it.get("thumbnailPath") != new_thumb:
                it["thumbnailPath"] = new_thumb
                changed = True
                break
        if changed:
            await _json_store.write_list_unlocked(GENERATIONS_FILE.name, items)


@router.get("/generations/{generation_id}/thumbnail")
async def get_generation_thumbnail(generation_id: str) -> FileResponse:
    items = await _json_store.read_list(GENERATIONS_FILE.name)
    gen = next((it for it in items if it.get("id") == generation_id), None)
    if not gen:
        raise HTTPException(status_code=404, detail="Miniature introuvable")
    extra_roots = await _project_storage_roots()
    path: Path | None = None
    if gen.get("thumbnailPath"):
        path = await asyncio.to_thread(_resolve_existing_file, gen["thumbnailPath"], extra_roots)

    if not path and gen.get("filePath"):
        vid_path = await asyncio.to_thread(_resolve_existing_file, gen["filePath"], extra_roots)
        is_video = bool(
            vid_path
            and (
                vid_path.suffix.lower() in _VIDEO_THUMB_EXTS
                or gen.get("mediaType") in {"video", "lipsync", "lip_sync"}
            )
        )
        if vid_path and is_video:
            thumb_cache = vid_path.parent / "thumbnails" / f"{vid_path.name}.thumb.jpg"
            lock = _THUMB_LOCKS.get(generation_id)
            if lock is None:
                lock = asyncio.Lock()
                _THUMB_LOCKS[generation_id] = lock
            async with lock:
                cached = await asyncio.to_thread(
                    _resolve_existing_file, str(thumb_cache), extra_roots
                )
                if not cached and await extract_video_thumbnail(vid_path, thumb_cache):
                    cached = await asyncio.to_thread(
                        _resolve_existing_file, str(thumb_cache), extra_roots
                    )
                    if cached:
                        await _persist_lazy_thumbnail(generation_id, cached)
                path = cached

    if not path:
        raise HTTPException(status_code=404, detail="Miniature introuvable sur disque")
    media_type, _ = mimetypes.guess_type(str(path))
    resolved_type = media_type or "image/jpeg"
    headers = {"X-Content-Type-Options": "nosniff"}
    if resolved_type not in _SAFE_INLINE_MEDIA_TYPES:
        headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
    return FileResponse(path=path, media_type=resolved_type, headers=headers)


@router.post("/upload", dependencies=[Depends(verify_trusted_origin)])
async def upload_file(file: UploadFile = File(...)) -> dict[str, Any]:
    """Téléverse un fichier média de référence ou source (image, vidéo, audio)."""
    raw_name = (file.filename or "upload").replace("\\", "/")
    base_name = Path(raw_name).name
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", base_name)
    if sanitized in {"", ".", ".."}:
        sanitized = "upload"
    safe_name = f"{uuid.uuid4().hex[:12]}_{sanitized}"
    await asyncio.to_thread(UPLOADS_DIR.mkdir, parents=True, exist_ok=True)
    dest_path = UPLOADS_DIR / safe_name
    tmp_path = UPLOADS_DIR / f".{safe_name}.{uuid.uuid4().hex[:8]}.tmp"

    total_size = 0
    try:
        with await asyncio.to_thread(open, tmp_path, "wb") as handle:
            while chunk := await file.read(UPLOAD_CHUNK_BYTES):
                total_size += len(chunk)
                if total_size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413, detail="Taille du fichier supérieure à 50 Mo"
                    )
                await asyncio.to_thread(handle.write, chunk)
        await asyncio.to_thread(os.replace, tmp_path, dest_path)
    except Exception:
        await asyncio.to_thread(tmp_path.unlink, missing_ok=True)
        raise

    return {
        "filePath": str(dest_path.resolve()),
        "filename": safe_name,
        "url": f"/api/uploads/{safe_name}",
        "size": total_size,
    }


@router.get("/uploads/{filename}")
async def get_uploaded_file(filename: str) -> FileResponse:
    """Sert un fichier téléversé."""
    normalized = filename.replace("\\", "/")
    clean_name = Path(normalized).name
    if clean_name != filename or clean_name in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Nom de fichier invalide")

    uploads_root = await asyncio.to_thread(UPLOADS_DIR.resolve)
    path = await asyncio.to_thread(lambda: (uploads_root / clean_name).resolve())
    if not path.is_relative_to(uploads_root):
        raise HTTPException(status_code=400, detail="Chemin de fichier invalide")

    exists = await asyncio.to_thread(path.is_file)
    if not exists:
        raise HTTPException(status_code=404, detail="Fichier introuvable")
    media_type, _ = mimetypes.guess_type(str(path))
    resolved_type = media_type or "application/octet-stream"
    headers = {"X-Content-Type-Options": "nosniff"}
    if resolved_type not in _SAFE_INLINE_MEDIA_TYPES:
        headers["Content-Disposition"] = f'attachment; filename="{clean_name}"'
    return FileResponse(path=path, media_type=resolved_type, headers=headers)


# --- Brand Kits ---


@router.get("/brand-kits", response_model=list[dict[str, Any]])
async def list_brand_kits() -> list[dict[str, Any]]:
    return await _json_store.read_list(BRAND_KITS_FILE.name)


@router.post(
    "/brand-kits",
    response_model=dict[str, Any],
    status_code=201,
    dependencies=[Depends(verify_trusted_origin)],
)
async def create_brand_kit(
    name: str = Form(...),
    overview: str = Form(default=""),
    websiteUrl: str | None = Form(default=None),
    files: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    if websiteUrl and websiteUrl.strip():
        try:
            new_kit = await _extractor.extract_from_website(name=name, website_url=websiteUrl)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    elif files:
        total_size = 0
        file_tuples: list[tuple[str, bytes]] = []
        for f in files:
            chunks: list[bytes] = []
            while chunk := await f.read(1024 * 1024):
                total_size += len(chunk)
                if total_size > 50 * 1024 * 1024:
                    raise HTTPException(
                        status_code=413, detail="Taille cumulée des fichiers supérieure à 50 Mo"
                    )
                chunks.append(chunk)
            file_tuples.append((f.filename or "upload", b"".join(chunks)))
        new_kit = await _extractor.extract_from_files(
            name=name, files=file_tuples, overview=overview
        )
    else:
        new_kit = _extractor.create_blank(name=name, overview=overview)

    async with _json_store.lock_for(BRAND_KITS_FILE.name):
        kits = await _json_store.read_list_unlocked(BRAND_KITS_FILE.name)
        kits.append(new_kit.model_dump())
        await _json_store.write_list_unlocked(BRAND_KITS_FILE.name, kits)

    return new_kit.model_dump()


# --- Projects ---

SYSTEM_UNCATEGORIZED_PROJECT_ID = "proj_uncategorized"


@router.get("/projects", response_model=list[dict[str, Any]])
async def list_projects() -> list[dict[str, Any]]:
    projects = await _json_store.read_list(PROJECTS_FILE.name)
    generations = await _json_store.read_list(GENERATIONS_FILE.name)
    has_orphan_generations = any(not g.get("projectId") for g in generations)
    has_uncategorized = any(p.get("id") == SYSTEM_UNCATEGORIZED_PROJECT_ID for p in projects)

    if has_orphan_generations and not has_uncategorized:
        uncategorized = Project(
            id=SYSTEM_UNCATEGORIZED_PROJECT_ID,
            name="Non classé",
            description="Créations existantes générées hors projet",
            colorTag="#8AB4F8",
        ).model_dump()
        return [uncategorized, *projects]

    return projects


@router.post(
    "/projects",
    response_model=dict[str, Any],
    status_code=201,
    dependencies=[Depends(verify_trusted_origin)],
)
async def create_project(payload: ProjectCreate) -> dict[str, Any]:
    proj_id = f"proj_{uuid.uuid4().hex[:8]}"
    storage_path = payload.storagePath
    if storage_path:
        dummy_project = Project(id=proj_id, name=payload.name, storagePath=storage_path)
        try:
            resolved_dest = await asyncio.to_thread(
                _media_store.resolve_destination_dir, project=dummy_project
            )
            storage_path = str(resolved_dest)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        except (FileExistsError, NotADirectoryError) as e:
            raise HTTPException(status_code=422, detail="storagePath inutilisable") from e

    project = Project(
        id=proj_id,
        name=payload.name,
        description=payload.description,
        colorTag=payload.colorTag,
        storagePath=storage_path,
    )

    async with _json_store.lock_for(PROJECTS_FILE.name):
        projects = await _json_store.read_list_unlocked(PROJECTS_FILE.name)
        projects.append(project.model_dump())
        await _json_store.write_list_unlocked(PROJECTS_FILE.name, projects)

    return project.model_dump()


@router.delete(
    "/projects/{project_id}",
    response_model=dict[str, Any],
    dependencies=[Depends(verify_trusted_origin)],
)
async def delete_project(project_id: str) -> dict[str, Any]:
    async with _json_store.lock_for(PROJECTS_FILE.name):
        async with _json_store.lock_for(GENERATIONS_FILE.name):
            generations = await _json_store.read_list_unlocked(GENERATIONS_FILE.name)
            if any(
                g.get("projectId") == project_id and g.get("status") in ("pending", "running")
                for g in generations
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Impossible de supprimer un projet ayant des tâches en cours.",
                )
        projects = await _json_store.read_list_unlocked(PROJECTS_FILE.name)
        new_projects = [p for p in projects if p.get("id") != project_id]
        if len(new_projects) == len(projects):
            raise HTTPException(status_code=404, detail="Projet introuvable")
        await _json_store.write_list_unlocked(PROJECTS_FILE.name, new_projects)
    return {"deleted": True, "id": project_id}


# --- Configuration ---


@router.post(
    "/config/colab-url",
    response_model=dict[str, Any],
    dependencies=[Depends(verify_trusted_origin)],
)
async def update_colab_url(payload: ColabUrlUpdate) -> Any:
    from app.api.routes_generation import get_task_orchestrator

    orchestrator = get_task_orchestrator()
    async with orchestrator.coordination_lock:
        async with _json_store.lock_for(CONFIG_FILE.name):
            generations = await _json_store.read_list(GENERATIONS_FILE.name)
            active_tasks = [
                gen["id"]
                for gen in generations
                if gen.get("status") in {TaskStatus.PENDING.value, TaskStatus.RUNNING.value}
            ]
            if active_tasks:
                return JSONResponse(
                    status_code=409,
                    content={
                        "detail": (
                            "Impossible de modifier le tunnel Colab pendant une tâche en cours"
                        ),
                        "activeTaskIds": active_tasks,
                    },
                )

            cfg = await _json_store.read_dict_unlocked(
                CONFIG_FILE.name, default=StudioConfig().model_dump()
            )
            colab_dict = cfg.setdefault("colab", {})
            colab_dict["tunnelUrl"] = payload.tunnelUrl.strip()
            if payload.secret is not None:
                colab_dict["secret"] = payload.secret.strip()
            await _json_store.write_dict_unlocked(CONFIG_FILE.name, cfg)
        return {
            "updated": True,
            "tunnelUrl": payload.tunnelUrl.strip(),
            "secretConfigured": bool(colab_dict.get("secret")),
        }
