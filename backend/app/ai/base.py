"""Shared pieces of the AI layer (adapted from melia-tl's translator)."""

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    label: str
    kind: str  # "api" | "cli"
    model: str | None
    configured: bool
    detail: str = ""


class Provider(Protocol):
    id: str

    def info(self) -> ProviderInfo: ...

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        """Returns the parsed output and a label of the model that served it."""
        ...


def strict_schema(schema: Any) -> Any:
    """Structured outputs need every object closed and every property required."""
    if isinstance(schema, dict):
        schema = {k: strict_schema(v) for k, v in schema.items() if k != "default"}
        if schema.get("type") == "object" and "properties" in schema:
            schema["additionalProperties"] = False
            schema["required"] = list(schema["properties"])
        return schema
    if isinstance(schema, list):
        return [strict_schema(v) for v in schema]
    return schema


def json_schema_of(model: type[BaseModel]) -> dict:
    return strict_schema(model.model_json_schema())


def json_instructions(model: type[BaseModel]) -> str:
    return (
        "Reply with a single JSON object and nothing else (no Markdown fences, no commentary). "
        "It must match this JSON schema:\n" + json.dumps(json_schema_of(model), ensure_ascii=False)
    )


def extract_json(text: str) -> str:
    """Models without schema enforcement sometimes wrap the JSON in fences or prose."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start >= 0 and end > start else text


def parse_output(text: str, schema: type[T], source: str) -> T:
    try:
        # strict=False accepts raw line breaks inside JSON strings, which some models emit
        return schema.model_validate(json.loads(extract_json(text), strict=False))
    except ValueError as e:
        raise AIError(f"{source} did not return a response in the expected format.", 502) from e
