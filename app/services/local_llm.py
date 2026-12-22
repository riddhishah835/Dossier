"""
local_llm.py

Private mode: answers come from an Ollama model on this computer, so document
text is never sent to an online service.
"""

import httpx

from app.core.config import settings
from app.core.security import LOOPBACK_HOSTS


class LocalLLMError(Exception):
    """The local model can't answer, or using it wouldn't be private."""


class LocalClient:
    """Generates text with the configured Ollama model."""

    def __init__(self) -> None:
        self.model = settings.local_llm_model.strip()
        try:
            url = httpx.URL(settings.local_llm_url)
        except httpx.InvalidURL as e:
            raise LocalLLMError(f"LOCAL_LLM_URL is not a valid address: {e}") from e

        if url.host not in LOOPBACK_HOSTS:
            raise LocalLLMError(
                "Private mode only uses a model on this computer, but LOCAL_LLM_URL "
                f"points to '{url.host}'. Use http://localhost:11434."
            )
        # Ollama forwards prompts for these names to its online service.
        tag = self.model.rpartition(":")[2].strip().lower()
        if tag == "cloud" or tag.endswith("-cloud"):
            raise self._online_model_error()

        self._url = url

    def generate(self, prompt: str, json_schema: dict | None = None) -> str:
        # trust_env=False: an HTTP_PROXY setting must not route the prompt
        # through another machine.
        with httpx.Client(
            base_url=self._url, timeout=settings.local_llm_timeout, trust_env=False
        ) as http:
            # An online model can also be saved under an ordinary name.
            if self._post(http, "/api/show", {"model": self.model}).get("remote_host"):
                raise self._online_model_error()

            body = {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "think": False,
                # Fail instead of silently dropping part of the document.
                "truncate": False,
                "options": {"num_ctx": settings.local_llm_context},
            }
            if json_schema is not None:
                body["format"] = json_schema  # Ollama structured output
            data = self._post(http, "/api/chat", body)

        answer = (data.get("message") or {}).get("content", "").strip()
        if not answer:
            raise LocalLLMError("The local model returned an empty answer.")
        return answer

    def _post(self, http: httpx.Client, path: str, body: dict) -> dict:
        try:
            response = http.post(path, json=body)
        except httpx.TimeoutException as e:
            raise LocalLLMError(
                f"The local model took longer than {settings.local_llm_timeout} seconds. "
                "Try a smaller model or raise LOCAL_LLM_TIMEOUT."
            ) from e
        except httpx.HTTPError as e:
            raise LocalLLMError(
                f"Can't reach Ollama at {self._url}. Is it running?"
            ) from e

        if response.status_code == 404:
            raise LocalLLMError(
                f"The model '{self.model}' isn't installed. Run: ollama pull {self.model}"
            )
        try:
            data = response.json()
        except ValueError as e:
            raise LocalLLMError(
                f"Unexpected reply from {self._url} (HTTP {response.status_code})."
            ) from e
        if response.status_code != 200:
            raise LocalLLMError(f"Ollama error: {data.get('error', response.status_code)}")
        return data

    def _online_model_error(self) -> LocalLLMError:
        return LocalLLMError(
            f"'{self.model}' runs on Ollama's online service, not on this computer. "
            "Choose a downloaded model for private mode."
        )
