"""Lip-sync model listing."""

from __future__ import annotations

from pydantic import BaseModel


class ModelInfo(BaseModel):
    """A lip-sync model the user can choose."""

    name: str
    version: str
    display_name: str
    description: str
    is_default: bool


class ModelListResponse(BaseModel):
    """Enabled models."""

    items: list[ModelInfo]
