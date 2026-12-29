import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger("app.core.ai_engine")

PLACEHOLDER_KEYS = {"", "PASTE_YOUR_GROQ_KEY_HERE", "YOUR_GROQ_API_KEY"}
MAX_PROMPT_CHARS = 24000


class AIServiceError(RuntimeError):
    """Raised when the Cloud AI engine cannot produce a valid response."""

    def __init__(self, message: str, code: str = "ai_unavailable", status_code: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class CloudAIEngine:
    def __init__(
        self,
        api_key: str = None,
        model: str = None,
        health_cache_ttl: float = 30.0,
        request_timeout: float = 20.0,
        max_retries: int = 1,
    ):
        self.api_key = (api_key if api_key is not None else getattr(settings, "GROQ_API_KEY", "")).strip()
        self.base_url = "https://api.groq.com/openai/v1/chat/completions"
        self.models_url = "https://api.groq.com/openai/v1/models"
        self.model = (model or getattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")).strip()
        self.health_cache_ttl = health_cache_ttl
        self.request_timeout = request_timeout
        self.max_retries = max(0, min(2, int(max_retries)))
        self._health_cache: Optional[Dict[str, Any]] = None
        self._health_cached_at: float = 0.0

    def is_configured(self) -> bool:
        """Returns True only if a non-placeholder Groq API key is configured."""
        return bool(self.api_key) and self.api_key not in PLACEHOLDER_KEYS

    async def check_health(self, force: bool = False) -> Dict[str, Any]:
        """Performs a cached live connectivity check against Groq with a short timeout."""
        now = time.monotonic()
        if not force and self._health_cache is not None and (now - self._health_cached_at) < self.health_cache_ttl:
            return self._health_cache

        checked_at = datetime.now(timezone.utc).isoformat()
        if not self.is_configured():
            result = {
                "status": "unconfigured",
                "healthy": False,
                "checked_at": checked_at,
                "detail": "GROQ_API_KEY is not configured.",
            }
            self._health_cache = result
            self._health_cached_at = now
            return result

        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(self.models_url, headers=headers)

            if response.status_code == 200:
                try:
                    data = response.json()
                    model_ids = {m.get("id") for m in data.get("data", []) if isinstance(m, dict)}
                except Exception:
                    model_ids = set()
                if model_ids and self.model not in model_ids:
                    result = {
                        "status": "degraded",
                        "healthy": False,
                        "checked_at": checked_at,
                        "detail": f"Configured Groq model '{self.model}' is unavailable or retired.",
                    }
                else:
                    result = {
                        "status": "online",
                        "healthy": True,
                        "checked_at": checked_at,
                        "detail": f"Connected to Groq API ({self.model}).",
                    }
            elif response.status_code in (401, 403):
                result = {
                    "status": "unauthorized",
                    "healthy": False,
                    "checked_at": checked_at,
                    "detail": f"Groq API authentication failed (HTTP {response.status_code}).",
                }
            elif response.status_code == 429:
                result = {
                    "status": "rate_limited",
                    "healthy": False,
                    "checked_at": checked_at,
                    "detail": "Groq API rate limit reached (HTTP 429).",
                }
            else:
                result = {
                    "status": "degraded",
                    "healthy": False,
                    "checked_at": checked_at,
                    "detail": f"Groq API returned HTTP {response.status_code}.",
                }
        except httpx.TimeoutException:
            result = {
                "status": "offline",
                "healthy": False,
                "checked_at": checked_at,
                "detail": "Groq API health check timed out.",
            }
        except httpx.RequestError as e:
            result = {
                "status": "offline",
                "healthy": False,
                "checked_at": checked_at,
                "detail": f"Groq API is unreachable ({type(e).__name__}).",
            }
        except Exception as e:
            result = {
                "status": "offline",
                "healthy": False,
                "checked_at": checked_at,
                "detail": f"Unexpected AI health check error ({type(e).__name__}).",
            }

        self._health_cache = result
        self._health_cached_at = now
        return result

    async def is_healthy(self) -> bool:
        """Performs a cached live check to confirm Groq API reachability."""
        status_info = await self.check_health()
        return bool(status_info["healthy"])

    async def generate_insight(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = 1024,
        temperature: float = 0.2,
    ) -> str:
        """
        Dispatches a chat completion request to Groq with reasoning-budget safety for
        gpt-oss reasoning models and bounded retries on transient 5xx/timeout/empty-length
        responses only. Never retries 401/403/429/400 and never leaks credentials.
        """
        if not self.is_configured():
            logger.warning("Groq API key has not been configured.")
            raise AIServiceError("AI service is not configured (missing GROQ_API_KEY).", code="not_configured")

        bounded_prompt = str(prompt or "")[:MAX_PROMPT_CHARS]
        current_max_tokens = max(int(max_tokens), 512) if max_tokens is not None else 1024
        is_reasoning_model = "gpt-oss" in self.model.lower()

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        last_error: Optional[AIServiceError] = None
        for attempt in range(self.max_retries + 1):
            payload: Dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt or "You are a factual, domain-independent data analyst.",
                    },
                    {
                        "role": "user",
                        "content": bounded_prompt,
                    },
                ],
                "temperature": temperature,
                "max_tokens": current_max_tokens,
            }
            if is_reasoning_model:
                payload["reasoning_effort"] = "low"

            try:
                async with httpx.AsyncClient(timeout=self.request_timeout) as client:
                    response = await client.post(
                        self.base_url,
                        json=payload,
                        headers=headers,
                    )

                if response.status_code == 200:
                    try:
                        data = response.json()
                        choices = data.get("choices", [])
                        if not choices:
                            raise AIServiceError("AI provider returned no completion choices.", code="invalid_response")
                        choice = choices[0]
                        finish_reason = choice.get("finish_reason")
                        content = choice.get("message", {}).get("content")
                        if not isinstance(content, str) or not content.strip():
                            logger.warning(
                                f"Groq returned empty content (finish_reason={finish_reason}, "
                                f"max_tokens={current_max_tokens}, attempt={attempt + 1})"
                            )
                            last_error = AIServiceError(
                                "AI provider returned an empty response.",
                                code="invalid_response",
                            )
                            if attempt < self.max_retries:
                                current_max_tokens = min(2048, current_max_tokens * 2)
                                await asyncio.sleep(0.3)
                                continue
                            raise last_error
                        return content.strip()
                    except AIServiceError:
                        raise
                    except Exception as e:
                        raise AIServiceError(
                            f"Malformed AI response payload ({type(e).__name__}).",
                            code="invalid_response",
                        ) from e

                if response.status_code in (401, 403):
                    raise AIServiceError(
                        f"AI service authentication failed (HTTP {response.status_code}).",
                        code="auth_failed",
                        status_code=response.status_code,
                    )
                if response.status_code == 429:
                    raise AIServiceError(
                        "AI service rate limit exceeded (HTTP 429). Please retry shortly.",
                        code="rate_limited",
                        status_code=429,
                    )
                if response.status_code == 404:
                    raise AIServiceError(
                        f"Configured AI model '{self.model}' is unavailable (HTTP 404).",
                        code="model_unavailable",
                        status_code=404,
                    )
                if response.status_code >= 500:
                    last_error = AIServiceError(
                        f"AI service temporarily unavailable (HTTP {response.status_code}).",
                        code="provider_error",
                        status_code=response.status_code,
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.4 * (attempt + 1))
                        continue
                    raise last_error

                raise AIServiceError(
                    f"AI service returned HTTP {response.status_code}.",
                    code="http_error",
                    status_code=response.status_code,
                )
            except AIServiceError:
                raise
            except httpx.TimeoutException as e:
                logger.warning(f"Groq Cloud API request timed out (attempt {attempt + 1})")
                last_error = AIServiceError("AI service request timed out.", code="timeout")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                raise last_error from e
            except httpx.RequestError as e:
                logger.warning(f"Groq Cloud API unreachable ({type(e).__name__}, attempt {attempt + 1})")
                last_error = AIServiceError("AI service is currently unreachable.", code="unreachable")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                raise last_error from e
            except Exception as e:
                logger.warning(f"Unexpected error executing Groq request: {type(e).__name__}")
                raise AIServiceError("Unexpected AI service error.", code="unexpected_error") from e

        raise last_error or AIServiceError("AI service is unavailable.", code="ai_unavailable")


cloud_ai_engine = CloudAIEngine()
