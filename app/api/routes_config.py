"""Routes de lecture de la configuration locale (app/api/routes_config.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.routes_crud import get_json_store
from app.config import CONFIG_FILE
from app.models.domain import StudioConfig
from app.storage.json_store import JSONDocumentStore

router = APIRouter(prefix="/api/config", tags=["Configuration"])


def get_config_store() -> JSONDocumentStore:
    """Fournisseur de dépendance pour le store JSON de configuration."""
    return get_json_store()


def _mask_config_secrets(cfg_dict: dict[str, Any]) -> dict[str, Any]:
    """Masque les clés API et secrets sensibles."""
    res = dict(cfg_dict)
    if res.get("compilerLlm", {}).get("apiKey"):
        res["compilerLlm"] = dict(res["compilerLlm"])
        res["compilerLlm"]["apiKey"] = "***"
    return res


@router.get("", response_model=dict[str, Any])
async def get_config(
    store: JSONDocumentStore = Depends(get_config_store),
) -> dict[str, Any]:
    """Retourne la configuration active en masquant les secrets."""
    cfg_dict = await store.read_dict(CONFIG_FILE.name, default=StudioConfig().model_dump())
    cfg = StudioConfig.model_validate(cfg_dict)
    return _mask_config_secrets(cfg.model_dump())
