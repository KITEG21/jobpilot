"""API providers: Anthropic (native SDK) and OpenAI-compatible endpoints (Gemini, Groq, OpenAI, OpenCode)."""

import os
from typing import Any

import anthropic
import openai

from app.ai.base import AIError, ProviderInfo, T, json_instructions, json_schema_of, parse_output
from app.core.config import settings


def _missing_key(var: str, name: str) -> str:
    return f"Falta la clave de {name}. Añade {var}=... a backend/.env y reinicia el backend."


# --- Anthropic ---


class AnthropicProvider:
    id = "anthropic"

    def __init__(self) -> None:
        self._client: anthropic.Anthropic | None = None

    def info(self) -> ProviderInfo:
        configured = bool(settings.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY"))
        return ProviderInfo(self.id, "Claude (API de Anthropic)", "api", settings.anthropic_model, configured)

    def _anthropic(self) -> anthropic.Anthropic:
        if self._client is None:
            key = settings.anthropic_api_key
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return self._client

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        try:
            # Same call shape as melia-tl's translator, which is known to work with this SDK
            with self._anthropic().beta.messages.stream(
                model=settings.anthropic_model,
                max_tokens=settings.max_output_tokens,
                thinking={"type": "adaptive"},
                output_config={"format": {"type": "json_schema", "schema": json_schema_of(schema)}},
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": prompt}],
            ) as stream:
                response = stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise AIError(f"La API de Anthropic rechazó la clave: {e.message}", 401) from e
        except anthropic.RateLimitError as e:
            raise AIError(f"Anthropic: límite de peticiones: {e.message}", 429) from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Error de Anthropic ({e.status_code}): {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AIError(f"No se pudo conectar con Anthropic: {e}", 503) from e
        except TypeError as e:
            if "authentication method" in str(e):
                raise AIError(_missing_key("ANTHROPIC_API_KEY", "Anthropic"), 503) from e
            raise
        if response.stop_reason == "refusal":
            raise AIError("El modelo rechazó la petición.", 422)
        if response.stop_reason == "max_tokens":
            raise AIError("La respuesta superó el máximo de tokens.", 422)
        text = "".join(block.text for block in response.content if block.type == "text")
        return parse_output(text, schema, "Claude"), f"{response.model} · API"


# --- OpenAI-compatible ---

# finish_reason values meaning the provider refused or filtered the answer
_BLOCKED = {"content_filter", "safety", "recitation", "prohibited_content", "blocklist", "spii", "language", "other"}


class OpenAICompatProvider:
    def __init__(self, id: str, label: str, key_attr: str, model_attr: str, base_url_attr: str, extra: dict | None = None):
        self.id = id
        self.label = label
        self._key_attr = key_attr
        self._model_attr = model_attr
        self._base_url_attr = base_url_attr
        self._extra = extra or {}

    @property
    def _key(self) -> str | None:
        return getattr(settings, self._key_attr)

    @property
    def model(self) -> str:
        return getattr(settings, self._model_attr)

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.id, self.label, "api", self.model, bool(self._key))

    def complete_json(self, system: str, prompt: str, schema: type[T]) -> tuple[T, str]:
        if not self._key:
            raise AIError(_missing_key(self._key_attr.upper(), self.label), 503)
        client = openai.OpenAI(api_key=self._key, base_url=getattr(settings, self._base_url_attr), timeout=600)
        schema_format = {
            "type": "json_schema",
            "json_schema": {"name": schema.__name__.lower(), "strict": True, "schema": json_schema_of(schema)},
        }

        def call(use_schema: bool) -> Any:
            return client.chat.completions.create(
                model=self.model,
                max_tokens=settings.max_output_tokens,
                messages=[
                    {"role": "system", "content": f"{system}\n\n{json_instructions(schema)}"},
                    {"role": "user", "content": prompt},
                ],
                **({"response_format": schema_format} if use_schema else {}),
                **self._extra,
            )

        use_schema = True

        def request() -> Any:
            nonlocal use_schema
            if use_schema:
                try:
                    return call(use_schema=True)
                except openai.BadRequestError:
                    # Not every model behind a gateway accepts json_schema; the prompt still asks for JSON
                    use_schema = False
            return call(use_schema=False)

        name = self.label
        try:
            # Gemini sometimes answers with no message at all; one retry usually fixes it
            for _ in range(2):
                response = request()
                choice = response.choices[0] if response.choices else None
                reason = (choice.finish_reason or "").lower() if choice else ""
                text = (choice.message.content if choice and choice.message else None) or ""
                if text.strip() or reason in _BLOCKED or reason in ("length", "max_tokens"):
                    break
        except openai.AuthenticationError as e:
            raise AIError(f"{name} rechazó la clave: {e.message}", 401) from e
        except openai.PermissionDeniedError as e:
            raise AIError(f"{name} denegó el acceso al modelo {self.model}: {e.message}", 403) from e
        except openai.NotFoundError as e:
            raise AIError(f"{name} no encontró el modelo «{self.model}»: {e.message}", 422) from e
        except openai.RateLimitError as e:
            raise AIError(f"{name}: límite de peticiones o cuota agotada: {e.message}", 429) from e
        except openai.APIStatusError as e:
            raise AIError(f"Error de {name} ({e.status_code}): {e.message}") from e
        except openai.APIConnectionError as e:
            raise AIError(f"No se pudo conectar con {name}: {e}", 503) from e

        if reason == "content_filter" or (reason in _BLOCKED and not text.strip()):
            raise AIError(f"{name} bloqueó la respuesta (motivo: {reason}). Prueba con otro proveedor.", 422)
        if reason in ("length", "max_tokens"):
            raise AIError(f"{name}: la respuesta superó el máximo de tokens.", 422)
        if not text.strip():
            raise AIError(f"{name} ({self.model}) devolvió una respuesta vacía dos veces.", 502)
        return parse_output(text, schema, name), f"{response.model or self.model} · {name}"


def api_providers() -> list:
    return [
        AnthropicProvider(),
        OpenAICompatProvider(
            "gemini", "Gemini (API)", "gemini_api_key", "gemini_model", "gemini_base_url",
            extra={"reasoning_effort": "low"},
        ),
        OpenAICompatProvider("groq", "Groq", "groq_api_key", "groq_model", "groq_base_url"),
        OpenAICompatProvider("openai", "OpenAI (API)", "openai_api_key", "openai_model", "openai_base_url"),
        OpenAICompatProvider("opencode_api", "OpenCode (API)", "opencode_api_key", "opencode_model", "opencode_base_url"),
    ]
