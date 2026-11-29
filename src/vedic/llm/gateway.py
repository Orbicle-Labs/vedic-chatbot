"""The model gateway: the only way the rest of the code reaches a model.

Callers name a role (``plan``, ``write``, ``embed`` ...). The gateway looks up the model in
``config/models.yaml``, refuses the call if today's spend has reached the cap, calls the
provider's adapter, and records tokens, cost and time for every call, failed ones included.

    gateway = build_gateway()
    plan = await gateway.generate("plan", system=prompt, user=question, schema=PLAN_SCHEMA)
    async for piece in gateway.stream("write", system=prompt, user=passages):
        ...
    vectors = await gateway.embed(texts, purpose="document")
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from typing import Any

from vedic.core.config import Settings, get_settings
from vedic.llm.calllog import CallLog
from vedic.llm.config import ModelsConfig, ModelSpec, RoleSpec
from vedic.llm.errors import ConfigError, InvalidOutput, LLMError, ModelRefusal, SpendCapReached
from vedic.llm.pricing import cost_usd
from vedic.llm.providers import Provider, build_provider
from vedic.llm.providers.base import EmbedProvider, TextProvider
from vedic.llm.types import (
    CallRecord,
    EmbedRequest,
    Generation,
    Purpose,
    TextRequest,
    Usage,
)


class Gateway:
    def __init__(
        self,
        config: ModelsConfig,
        *,
        call_log: CallLog,
        daily_cap_usd: float,
        settings: Settings | None = None,
        provider_factory: Callable[[str], Provider] | None = None,
    ) -> None:
        self.config = config
        self.daily_cap_usd = daily_cap_usd
        self._call_log = call_log
        self._providers: dict[str, Provider] = {}
        if provider_factory is None:
            resolved = settings or get_settings()

            def provider_factory(name: str) -> Provider:
                return build_provider(name, config.providers[name], resolved)

        self._factory = provider_factory

    @classmethod
    def with_providers(
        cls,
        config: ModelsConfig,
        providers: Mapping[str, Provider],
        *,
        call_log: CallLog,
        daily_cap_usd: float = 1_000.0,
    ) -> Gateway:
        """A gateway over ready-made providers, keyed by provider name. For tests."""

        def factory(name: str) -> Provider:
            if name not in providers:
                raise ConfigError(f"no provider {name!r} given")
            return providers[name]

        return cls(config, call_log=call_log, daily_cap_usd=daily_cap_usd, provider_factory=factory)

    # ------------------------------------------------------------ text

    async def generate(
        self,
        role: str,
        *,
        system: str,
        user: str,
        schema: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        prompt: str | None = None,
    ) -> Generation:
        """One reply. With a schema, ``Generation.parsed`` holds the decoded JSON.

        Raises ModelRefusal if the model declines, InvalidOutput if a structured reply is cut
        off or malformed, SpendCapReached before spending beyond the cap.
        """
        spec, model, provider = self._text_role(role)
        await self._check_spend()
        request = self._text_request(spec, model, system, user, schema)
        started = time.perf_counter()
        try:
            generation = await provider.generate(request)
        except LLMError as error:
            await self._record_failure(role, spec, model, started, request_id, prompt, error)
            raise
        await self._record_generation(role, spec, model, generation, started, request_id, prompt)
        if generation.stop_reason == "refusal":
            raise ModelRefusal(f"role {role!r}: the model declined")
        if schema is not None and (generation.stop_reason != "end" or generation.parsed is None):
            raise InvalidOutput(f"role {role!r}: no structured reply ({generation.stop_reason})")
        return generation

    async def stream(
        self,
        role: str,
        *,
        system: str,
        user: str,
        request_id: str | None = None,
        prompt: str | None = None,
    ) -> AsyncIterator[str]:
        """Text pieces as the model writes them. The call is recorded when the stream ends.

        Raises ModelRefusal at the end if the model declined part way.
        """
        spec, model, provider = self._text_role(role)
        await self._check_spend()
        request = self._text_request(spec, model, system, user, None)
        started = time.perf_counter()
        final: Generation | None = None
        try:
            async for part in provider.stream(request):
                if isinstance(part, str):
                    yield part
                else:
                    final = part
        except LLMError as error:
            await self._record_failure(role, spec, model, started, request_id, prompt, error)
            raise
        except GeneratorExit:
            # The caller stopped reading early. The provider's usage is unknown.
            await self._record(
                role, spec, model, "cancelled", Usage(estimated=True), started,
                request_id, prompt, model_id=model.id,
            )  # fmt: skip
            raise
        if final is None:
            raise LLMError(f"role {role!r}: the stream ended without a final message")
        await self._record_generation(role, spec, model, final, started, request_id, prompt)
        if final.stop_reason == "refusal":
            raise ModelRefusal(f"role {role!r}: the model declined")

    # ------------------------------------------------------------ embeddings

    async def embed(
        self,
        texts: Sequence[str],
        *,
        purpose: Purpose,
        titles: Sequence[str] | None = None,
        role: str = "embed",
        request_id: str | None = None,
    ) -> list[list[float]]:
        """One vector per text, in order. Texts are wrapped in the model's query or document
        format and sent in batches of the model's ``max_batch``."""
        spec, model = self.config.model_for(role)
        if model.embedding is None:
            raise ConfigError(f"role {role!r} points at {spec.model!r}, which does not embed")
        provider = self._provider(model.provider)
        if not isinstance(provider, EmbedProvider):
            raise ConfigError(f"provider {model.provider!r} cannot embed")
        if titles is not None and len(titles) != len(texts):
            raise ValueError("titles and texts differ in length")

        embedding = model.embedding
        template = embedding.query_format if purpose == "query" else embedding.document_format
        formatted = [
            template.format(text=text, title=titles[i] if titles else "none")
            for i, text in enumerate(texts)
        ]
        vectors: list[list[float]] = []
        for start in range(0, len(formatted), embedding.max_batch):
            batch = formatted[start : start + embedding.max_batch]
            await self._check_spend()
            began = time.perf_counter()
            request = EmbedRequest(model_id=model.id, texts=batch, dim=embedding.dim)
            try:
                result = await provider.embed(request)
            except LLMError as error:
                await self._record_failure(role, spec, model, began, request_id, None, error)
                raise
            await self._record(
                role, spec, model, "ok", result.usage, began, request_id, None,
                model_id=model.id, items=len(batch),
            )  # fmt: skip
            vectors.extend(result.vectors)
        return vectors

    # ------------------------------------------------------------ helpers

    def describe(self, role: str) -> dict[str, Any]:
        """Provider, model and settings of a role. Holds no secret."""
        spec, model = self.config.model_for(role)
        return {
            "role": role,
            "model": spec.model,
            "provider": model.provider,
            "model_id": model.id,
            "effort": spec.effort,
            "max_tokens": spec.max_tokens,
        }

    def _provider(self, name: str) -> Provider:
        if name not in self._providers:
            self._providers[name] = self._factory(name)
        return self._providers[name]

    def _text_role(self, role: str) -> tuple[RoleSpec, ModelSpec, TextProvider]:
        spec, model = self.config.model_for(role)
        if model.is_embedding:
            raise ConfigError(f"role {role!r} points at an embedding model")
        provider = self._provider(model.provider)
        if not isinstance(provider, TextProvider):
            raise ConfigError(f"provider {model.provider!r} cannot generate text")
        return spec, model, provider

    @staticmethod
    def _text_request(
        spec: RoleSpec,
        model: ModelSpec,
        system: str,
        user: str,
        schema: Mapping[str, Any] | None,
    ) -> TextRequest:
        assert spec.max_tokens is not None  # checked when the config loads
        return TextRequest(
            model_id=model.id,
            system=system,
            user=user,
            max_tokens=spec.max_tokens,
            effort=spec.effort,
            schema=schema,
            options={**model.options, **spec.options},
        )

    async def _check_spend(self) -> None:
        spent = await self._call_log.spent_today_usd()
        if spent >= self.daily_cap_usd:
            raise SpendCapReached(
                f"spent {spent:.2f} of the {self.daily_cap_usd:.2f} USD daily cap"
            )

    async def _record_generation(
        self,
        role: str,
        spec: RoleSpec,
        model: ModelSpec,
        generation: Generation,
        started: float,
        request_id: str | None,
        prompt: str | None,
    ) -> None:
        status = {"end": "ok", "max_tokens": "max_tokens", "refusal": "refusal"}.get(
            generation.stop_reason, "other"
        )
        await self._record(
            role, spec, model, status, generation.usage, started, request_id, prompt,
            model_id=generation.served_model_id,
        )  # fmt: skip

    async def _record_failure(
        self,
        role: str,
        spec: RoleSpec,
        model: ModelSpec,
        started: float,
        request_id: str | None,
        prompt: str | None,
        error: Exception,
    ) -> None:
        await self._record(
            role, spec, model, "error", Usage(), started, request_id, prompt,
            model_id=model.id, error=f"{type(error).__name__}: {error}"[:300],
        )  # fmt: skip

    async def _record(
        self,
        role: str,
        spec: RoleSpec,
        model: ModelSpec,
        status: str,
        usage: Usage,
        started: float,
        request_id: str | None,
        prompt: str | None,
        *,
        model_id: str,
        items: int = 1,
        error: str | None = None,
    ) -> None:
        await self._call_log.record(
            CallRecord(
                role=role,
                provider=model.provider,
                model=spec.model,
                model_id=model_id,
                status=status,
                usage=usage,
                cost_usd=cost_usd(model, usage),
                latency_ms=int((time.perf_counter() - started) * 1000),
                request_id=request_id,
                prompt=prompt,
                items=items,
                error=error,
            )
        )
