"""Schémas Pydantic v2 de requêtes du serveur d'inférence local."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator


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
        if v is not None and not re.fullmatch(r"[a-zA-Z0-9_-]+", v):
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
