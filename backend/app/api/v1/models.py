"""Lists the lip-sync models that are enabled in configuration."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SettingsDep
from app.core.errors import openapi_error_responses
from app.core.model_catalog import MODEL_CATALOG
from app.core.security import CurrentUser
from app.schemas.models import ModelInfo, ModelListResponse

router = APIRouter(tags=["models"])


@router.get("/models", summary="List enabled models", responses=openapi_error_responses(401))
def list_models(settings: SettingsDep, _user: CurrentUser) -> ModelListResponse:
    """Models the user can choose, in configuration order."""
    items = [
        ModelInfo(
            name=spec.name,
            version=spec.version,
            display_name=spec.display_name,
            description=spec.description,
            is_default=spec.name == settings.default_model,
        )
        for spec in (MODEL_CATALOG[name] for name in settings.enabled_models)
    ]
    return ModelListResponse(items=items)
