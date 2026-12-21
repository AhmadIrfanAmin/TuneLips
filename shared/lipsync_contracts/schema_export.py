"""Export the worker contract as a JSON Schema file for non-Python consumers.

Run: ``python -m lipsync_contracts.schema_export``. A test fails if the committed file
is out of date.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic.json_schema import models_json_schema

from lipsync_contracts.worker_v1 import CONTRACT_MODELS, CONTRACT_VERSION

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "worker_v1.schema.json"


def build_schema() -> dict[str, Any]:
    """Return the combined JSON Schema of every worker-contract message."""
    _, defs = models_json_schema(
        [(model, "validation") for model in CONTRACT_MODELS],
        title=f"Lip-sync worker contract v{CONTRACT_VERSION}",
    )
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **defs}


def render_schema() -> str:
    """Return the schema as stable, pretty-printed JSON text."""
    return json.dumps(build_schema(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    """Write the schema file next to the package."""
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(render_schema(), encoding="utf-8")


if __name__ == "__main__":
    main()
