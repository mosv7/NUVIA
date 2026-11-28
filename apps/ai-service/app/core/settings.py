"""Only AI settings, with root-relative development configuration."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def root_directory():
    for parent in Path(__file__).resolve().parents:
        if (parent / "pnpm-workspace.yaml").exists():
            return parent
    return Path(__file__).resolve().parents[2]  # /service/app/core -> /service


@dataclass(frozen=True)
class Settings:
    token: str = field(default="", repr=False)
    model_root: str = ""
    timeout: float = 180
    device: str = "cpu"
    max_tokens: int = 4096
    output_tokens: int = 768
    threshold: float = 0.7
    baseline: bool = False
    generation_provider: str = "qwen"
    summary_provider: str = "disabled"
    analysis_output_tokens: int = 8192
    summary_output_tokens: int = 2048
    assistant_provider: str = "disabled"
    assistant_model: str = "openai/gpt-oss-120b"
    assistant_output_tokens: int = 2048
    assistant_api_key: str = field(default="", repr=False)
    gemini_model: str = ""
    groq_model: str = ""
    ollama_model: str = ""
    gemini_api_key: str = field(default="", repr=False)
    groq_api_key: str = field(default="", repr=False)
    ollama_api_key: str = field(default="", repr=False)
    ollama_url: str = "http://127.0.0.1:11434"

    def local_runtime(self):
        # Explicit allowlist: newly added provider secrets never enter workers/reports.
        return {
            k: getattr(self, k)
            for k in ("timeout", "device", "max_tokens", "output_tokens", "threshold", "baseline")
        }

    @classmethod
    def load(cls):
        values = {}
        if os.environ.get("NODE_ENV") != "production":
            from dotenv import dotenv_values

            path = root_directory() / ".env"
            if path.exists():
                values = {k: v for k, v in dotenv_values(path).items() if k.startswith("AI_")}
        values.update({k: v for k, v in os.environ.items() if k.startswith("AI_")})
        timeout = float(values.get("AI_TASK_TIMEOUT_SECONDS", 180))
        max_tokens = int(values.get("AI_MAX_INPUT_TOKENS", 4096))
        output_tokens = int(values.get("AI_MAX_OUTPUT_TOKENS", 768))
        threshold = float(values.get("AI_SENTIMENT_THRESHOLD", 0.7))
        device = values.get("AI_DEVICE", "cpu")
        baseline = str(values.get("AI_BASELINE_MODE") or "false").strip().lower()
        generation_provider = values.get("AI_GENERATION_PROVIDER") or "qwen"
        remote_default = "gemini" if generation_provider == "gemini" else "disabled"
        summary_provider = values.get("AI_SUMMARY_PROVIDER") or remote_default
        analysis_output_tokens = int(values.get("AI_ANALYSIS_OUTPUT_TOKENS") or 8192)
        summary_output_tokens = int(values.get("AI_SUMMARY_OUTPUT_TOKENS") or 2048)
        assistant_provider = values.get("AI_ASSISTANT_PROVIDER") or remote_default
        assistant_output_tokens = int(values.get("AI_ASSISTANT_OUTPUT_TOKENS") or 2048)
        if (
            not 1 <= timeout <= 600
            or not 256 <= max_tokens <= 8192
            or not 64 <= output_tokens <= 2048
            or not 0.5 <= threshold <= 1
            or device not in ("cpu", "cuda")
            or baseline not in ("true", "false")
            or generation_provider not in ("qwen", "gemini")
            or summary_provider not in ("disabled", "gemini", "groq", "ollama")
            or not 64 <= analysis_output_tokens <= 8192
            or not 64 <= summary_output_tokens <= 8192
            or assistant_provider not in ("disabled", "groq", "gemini")
            or not 64 <= assistant_output_tokens <= 8192
        ):
            raise ValueError("Invalid AI limits")
        model_root = Path(values.get("AI_MODEL_ROOT") or root_directory() / ".local/models")
        if not model_root.is_absolute():
            model_root = root_directory() / model_root
        return cls(
            token=values.get("AI_SERVICE_TOKEN", ""),
            model_root=str(model_root),
            timeout=timeout,
            device=device,
            max_tokens=max_tokens,
            output_tokens=output_tokens,
            threshold=threshold,
            baseline=baseline == "true",
            generation_provider=generation_provider,
            summary_provider=summary_provider,
            summary_output_tokens=summary_output_tokens,
            analysis_output_tokens=analysis_output_tokens,
            assistant_provider=assistant_provider,
            assistant_model=values.get("AI_ASSISTANT_MODEL") or "openai/gpt-oss-120b",
            assistant_output_tokens=assistant_output_tokens,
            assistant_api_key=values.get("AI_ASSISTANT_API_KEY") or "",
            gemini_model=values.get("AI_GEMINI_MODEL") or "",
            groq_model=values.get("AI_GROQ_MODEL") or "",
            ollama_model=values.get("AI_OLLAMA_MODEL") or "",
            gemini_api_key=values.get("AI_GEMINI_API_KEY") or "",
            groq_api_key=values.get("AI_GROQ_API_KEY") or "",
            ollama_api_key=values.get("AI_OLLAMA_API_KEY") or "",
            ollama_url=values.get("AI_OLLAMA_URL") or "http://127.0.0.1:11434",
        )
