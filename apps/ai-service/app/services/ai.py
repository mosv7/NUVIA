"""Readiness is tied to artifacts, policy and an explicit local assessment."""

import asyncio
import hashlib
import importlib.util
import json
import threading
from dataclasses import replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from app.models.artifacts import POLARITY_FORMATS, read_manifest
from app.schemas.ai import OPERATIONS, REQUESTS, RESULTS
from app.services.assistant_provider import AssistantProvider, assistant_config
from app.services.interfaces import (
    BASELINE_PROMPT_VERSION,
    PROMPT_VERSION,
    RULES,
    baseline_prompt,
    validate_result,
)
from app.services.summary_providers import GenerationProvider, SummaryProvider, generation_config
from app.services.worker import ExecutionError, Supervisor


def profile_fingerprint(manifests, settings):
    def installed(name):
        try:
            return version(name)
        except PackageNotFoundError:
            return "missing"

    profile = {
        "models": {k: v["fingerprint"] for k, v in manifests.items()},
        "prompt": BASELINE_PROMPT_VERSION if settings.baseline else PROMPT_VERSION,
        "schema": "1",
        "device": settings.device,
        "threshold": settings.threshold,
        "max_tokens": settings.max_tokens,
        "output_tokens": settings.output_tokens,
        "libraries": {name: installed(name) for name in ("torch", "transformers", "tokenizers")},
        "contracts": {
            name: [REQUESTS[name].model_json_schema(), RESULTS[name].model_json_schema()]
            for name in OPERATIONS
        },
        "instructions": {
            operation: baseline_prompt(operation)
            for operation in OPERATIONS
            if operation != "analyze"
        }
        if settings.baseline
        else RULES,
    }
    return hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()


class AiService:
    def __init__(self, settings, *, comparison=False):
        self.settings = replace(settings, baseline=True) if comparison else settings
        self.comparison = comparison  # CLI only; never read from environment or HTTP input.
        self.summary_lock = threading.Lock()
        self.assistant_lock = threading.Lock()
        self.generation_lock = threading.Lock()
        self.manifests = {}
        self.reasons = {}
        self.worker = None
        self.initialized = False
        self.init_lock = threading.Lock()

    def initialize(self):
        with self.init_lock:
            self._initialize()

    def _initialize(self):
        if self.initialized:
            return
        names = [] if self.uses_remote("analyze") else ["aspect", "polarity"]
        if any(not self.uses_remote(op) for op in OPERATIONS if op != "analyze"):
            names.append("generation")
        for name in names:
            try:
                self.manifests[name] = read_manifest(
                    Path(self.settings.model_root) / name / "manifest.json"
                )
                if self.manifests[name]["adapter"] != name:
                    raise ValueError("Wrong adapter")
            except (OSError, ValueError, KeyError, TypeError):
                self.manifests.pop(name, None)
                self.reasons[name] = "package_unavailable"
        self.initialized = True

    def capabilities(self):
        self.initialize()
        try:
            acceptance = json.loads(
                (Path(self.settings.model_root) / "acceptance.json").read_text()
            )
        except (OSError, ValueError):
            acceptance = {}
        if not isinstance(acceptance, dict):
            acceptance = {}
        capabilities = {}
        dependencies = all(importlib.util.find_spec(n) for n in ("torch", "transformers"))
        for operation in OPERATIONS:
            if self.uses_remote(operation):
                capabilities[operation] = self.remote_capability(operation, acceptance)
                continue
            names = ("aspect", "polarity") if operation == "analyze" else ("generation",)
            models = {k: self.manifests[k] for k in names if k in self.manifests}
            reason = next(
                (self.reasons.get(k, "package_unavailable") for k in names if k not in models), None
            )
            if not reason and not dependencies:
                reason = "inference_dependencies_missing"
            if (
                not reason
                and operation == "analyze"
                and (models["polarity"]["input_format"] not in POLARITY_FORMATS)
            ):
                reason = "unverified_input_format"
            profile = profile_fingerprint(models, self.settings)
            record = acceptance.get(operation, {})
            accepted = (
                not reason
                and isinstance(record, dict)
                and (
                    record.get("profile") == profile
                    and record.get("passed") is True
                    and record.get("reviewed") is True
                )
            )
            if not reason and not accepted and not self.settings.baseline:
                reason = "unassessed"
            quality = "unavailable" if reason else "accepted" if accepted else "baseline"
            warnings = (
                ["experimental_baseline", "quality_not_accepted"] if quality == "baseline" else []
            )
            capabilities[operation] = {
                "ready": reason is None,
                "reason": reason,
                "models": [m["alias"] for m in models.values()],
                "profile": profile,
                "quality_status": quality,
                "quality_accepted": bool(accepted),
                "warnings": warnings,
            }
        return {"schema_version": "1", "capabilities": capabilities}

    def uses_remote(self, operation):
        if operation == "summaries":
            return not (self.comparison and self.settings.summary_provider == "qwen")
        if operation == "answers":
            return self.settings.assistant_provider in ("gemini", "groq")
        return operation in ("analyze", "reports", "survey-suggestions") and (
            self.settings.generation_provider == "gemini"
        )

    def remote_capability(self, operation, acceptance):
        try:
            if operation == "answers" and self.settings.assistant_provider == "groq":
                config = assistant_config(self.settings)
            else:
                config = generation_config(self.settings, operation)
        except ValueError:
            return {
                "ready": False,
                "reason": "service_not_configured",
                "models": [],
                "profile": "0" * 64,
                "quality_status": "unavailable",
                "quality_accepted": False,
                "warnings": [],
            }
        group = {"summaries": "summary_profiles", "answers": "assistant_profiles"}.get(
            operation, "generation_profiles"
        )
        record = acceptance.get("summaries", {}) if operation == "summaries" else {}
        profiles = acceptance.get(group, {})
        if isinstance(profiles, dict) and config.profile in profiles:
            record = profiles[config.profile]
        accepted = (
            isinstance(record, dict)
            and record.get("profile") == config.profile
            and record.get("passed") is True
            and record.get("reviewed") is True
        )
        if operation == "summaries":
            allow_baseline = self.comparison
        else:
            allow_baseline = operation == "answers" or self.settings.baseline
        ready = accepted or allow_baseline
        return {
            "ready": ready,
            "reason": None if ready else "unassessed",
            "models": [config.alias],
            "profile": config.profile,
            "quality_status": "accepted" if accepted else "baseline" if ready else "unavailable",
            "quality_accepted": bool(accepted),
            "warnings": ["experimental_baseline", "quality_not_accepted"]
            if ready and not accepted
            else [],
        }

    async def execute(self, operation, request):
        capabilities = await asyncio.to_thread(self.capabilities)
        capability = capabilities["capabilities"][operation]
        if not capability["ready"]:
            raise ExecutionError("capability_unavailable")
        remote = self.uses_remote(operation)
        if remote:
            if operation == "summaries":
                lock = self.summary_lock
                adapter = SummaryProvider(self.settings)
            elif operation == "answers" and self.settings.assistant_provider == "groq":
                lock = self.assistant_lock
                adapter = AssistantProvider(self.settings)
            else:
                lock = self.generation_lock
                adapter = GenerationProvider(self.settings, operation)
            if not lock.acquire(blocking=False):
                raise ExecutionError("model_busy")
            try:
                result, _ = await adapter.generate(request)
            finally:
                lock.release()
        else:
            result = await self.execute_local(operation, request)
        result = validate_result(operation, result, request)
        return {
            "schema_version": "1",
            "operation": operation,
            "provenance": {
                "models": capability["models"],
                "profile": capability["profile"],
                "prompt_version": PROMPT_VERSION
                if remote
                else (BASELINE_PROMPT_VERSION if self.settings.baseline else PROMPT_VERSION),
                "method_version": "aspects-v1",
                "scores": "uncalibrated",
                "quality_status": capability["quality_status"],
                "quality_accepted": capability["quality_accepted"],
                "warnings": capability["warnings"],
            },
            "result": result,
        }

    async def execute_local(self, operation, request):
        if self.worker is None:
            specs = {
                k: {
                    "path": str(Path(v["directory"]) / "manifest.json"),
                    "fingerprint": v["fingerprint"],
                }
                for k, v in self.manifests.items()
            }
            self.worker = Supervisor(
                specs,
                self.settings.local_runtime(),
            )
        return await self.worker.execute(
            operation, request.model_dump(), timeout=self.settings.timeout
        )

    def close(self):
        if self.worker:
            self.worker.close()
