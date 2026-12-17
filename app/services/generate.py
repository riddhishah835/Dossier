"""
generate.py

Generation half of RAG - calls Google Gemini LLM with proper error handling.
"""

import os
from google import genai
from google.genai import errors as genai_errors
from app.core.logging_config import get_logger

logger = get_logger(__name__)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
DEFAULT_MODEL = "gemini-2.5-flash"
MAX_RETRIES = 3
REQUEST_TIMEOUT = 60


class LLMError(Exception):
    """Base exception for LLM-related errors."""
    pass


class MissingAPIKeyError(LLMError):
    """Raised when GEMINI_API_KEY is not configured."""
    pass


class RateLimitError(LLMError):
    """Raised when API rate limit is exceeded."""
    pass


class QuotaExceededError(LLMError):
    """Raised when API quota is exhausted."""
    pass


def _validate_api_key() -> str:
    """Validate that GEMINI_API_KEY is set and non-empty."""
    if not GEMINI_API_KEY or not GEMINI_API_KEY.strip():
        raise MissingAPIKeyError(
            "GEMINI_API_KEY environment variable is not set. "
            "Please add it to your .env file or environment."
        )
    return GEMINI_API_KEY


def _create_client() -> genai.Client:
    """Create and return a configured Gemini client."""
    _validate_api_key()
    return genai.Client(api_key=GEMINI_API_KEY)


def _handle_genai_error(e: Exception) -> LLMError:
    """Convert google-genai errors to our custom exceptions."""
    error_msg = str(e).lower()

    if isinstance(e, genai_errors.APIError):
        if e.code == 429:
            return RateLimitError(f"Rate limit exceeded: {e}")
        if e.code == 400 and "api key" in error_msg:
            return MissingAPIKeyError(f"Invalid API key: {e}")
        if e.code == 403 and "quota" in error_msg:
            return QuotaExceededError(f"Quota exceeded: {e}")
        return LLMError(f"API error ({e.code}): {e}")

    if "timeout" in error_msg or "timed out" in error_msg:
        return LLMError(f"Request timeout: {e}")

    if "quota" in error_msg:
        return QuotaExceededError(f"Quota exceeded: {e}")

    if "rate limit" in error_msg or "429" in error_msg:
        return RateLimitError(f"Rate limit exceeded: {e}")

    return LLMError(f"Unexpected error: {e}")


def _generate_with_retry(client: genai.Client, prompt: str, model: str = DEFAULT_MODEL) -> str:
    """Generate content with retry logic for transient errors."""
    last_error = None

    for attempt in range(MAX_RETRIES):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
            )
            if response.text:
                return response.text
            raise LLMError("Empty response from LLM")

        except Exception as e:
            last_error = _handle_genai_error(e)
            logger.warning("LLM call failed (attempt %d/%d): %s", attempt + 1, MAX_RETRIES, last_error)

            if isinstance(last_error, (MissingAPIKeyError, QuotaExceededError)):
                raise last_error

            if attempt < MAX_RETRIES - 1:
                import time
                time.sleep(2 ** attempt)

    raise last_error or LLMError("Max retries exceeded")


def generate_answer(question: str, context_chunks: list[str]) -> str:
    """
    Generate an answer using retrieved context chunks.

    Args:
        question: User's question
        context_chunks: Retrieved document chunks

    Returns:
        Generated answer string

    Raises:
        MissingAPIKeyError: If GEMINI_API_KEY not configured
        RateLimitError: If API rate limit exceeded
        QuotaExceededError: If API quota exhausted
        LLMError: For other LLM-related errors
    """
    context = "\n\n".join(context_chunks)

    prompt = f"""Answer the question using the context below.
If the context mentions the function, library, or topic (such as numpy, pandas, pd.cut, etc.) but does not fully define or explain it, you should supplement with your own knowledge of Python, NumPy, and Pandas to provide a helpful, clear explanation for a student.
Otherwise, if the question is completely unrelated to the topics or context, say "I don't have enough information to answer that."
Respond in a complete sentence or two.

Context:
{context}

Question: {question}

Answer:"""

    client = _create_client()
    return _generate_with_retry(client, prompt)


def explain_text(text: str) -> str:
    """
    Explain a piece of text in simple terms.

    Args:
        text: Text to explain

    Returns:
        Explanation string
    """
    if not text or not text.strip():
        return "No text provided to explain."

    prompt = f"""Explain the following text clearly and concisely, as if to someone unfamiliar with the topic:

{text}

Explanation:"""

    client = _create_client()
    return _generate_with_retry(client, prompt)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    test_context = [
        "Chlorophyll is the green pigment found inside chloroplasts. "
        "It absorbs sunlight, mainly in the red and blue wavelengths, "
        "and reflects green light, which is why plants appear green."
    ]

    try:
        answer = generate_answer("What pigment makes plants look green?", test_context)
        print(f"Answer: {answer}")
    except MissingAPIKeyError as e:
        print(f"Configuration error: {e}")
    except RateLimitError as e:
        print(f"Rate limited: {e}")
    except QuotaExceededError as e:
        print(f"Quota exceeded: {e}")
    except LLMError as e:
        print(f"LLM error: {e}")