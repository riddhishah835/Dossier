"""
Tests for generate module (with mocked LLM).
"""

import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from unittest.mock import patch, MagicMock

from app.services.generate import (
    generate_answer,
    explain_text,
    MissingAPIKeyError,
    RateLimitError,
    QuotaExceededError,
    LLMError,
)

# Import the module for direct attribute manipulation in tests
import app.services.generate as generate_module


class TestGenerateErrors:
    def test_missing_api_key_error(self):
        original_key = generate_module.GEMINI_API_KEY
        generate_module.GEMINI_API_KEY = ""
        try:
            with pytest.raises(MissingAPIKeyError):
                generate_answer("test", ["context"])
        finally:
            generate_module.GEMINI_API_KEY = original_key

    def test_missing_api_key_error_explain(self):
        original_key = generate_module.GEMINI_API_KEY
        generate_module.GEMINI_API_KEY = ""
        try:
            with pytest.raises(MissingAPIKeyError):
                explain_text("test text")
        finally:
            generate_module.GEMINI_API_KEY = original_key


class TestGenerateWithMock:
    @patch("app.services.generate.genai.Client")
    def test_generate_answer_success(self, mock_client_class):
        """Test successful answer generation with mocked client."""
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client

        mock_response = MagicMock()
        mock_response.text = "This is the generated answer."
        mock_client.models.generate_content.return_value = mock_response

        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            answer = generate_answer("What is Python?", ["Python is a programming language."])

        assert answer == "This is the generated answer."
        mock_client.models.generate_content.assert_called_once()

    @patch("app.services.generate.genai.Client")
    def test_explain_text_success(self, mock_client_class):
        """Test successful explanation with mocked client."""
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client

        mock_response = MagicMock()
        mock_response.text = "This explains the text."
        mock_client.models.generate_content.return_value = mock_response

        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            explanation = explain_text("Some text to explain")

        assert explanation == "This explains the text."

    @patch("app.services.generate.genai.Client")
    def test_generate_answer_retry_on_transient_error(self, mock_client_class):
        """Test that transient errors are retried."""
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client

        # First call fails, second succeeds
        mock_client.models.generate_content.side_effect = [
            Exception("timeout"),
            MagicMock(text="Success after retry"),
        ]

        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            answer = generate_answer("test", ["context"])

        assert answer == "Success after retry"
        assert mock_client.models.generate_content.call_count == 2

    @patch("app.services.generate.genai.Client")
    def test_generate_answer_rate_limit_error(self, mock_client_class):
        """Test rate limit error handling."""
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client

        # Create a proper exception class that inherits from BaseException
        class MockAPIError(Exception):
            def __init__(self, code):
                self.code = code
                super().__init__(f"API Error {code}")

        mock_error = MockAPIError(429)
        mock_client.models.generate_content.side_effect = mock_error

        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            with pytest.raises(RateLimitError):
                generate_answer("test", ["context"])

    @patch("app.services.generate.genai.Client")
    def test_generate_answer_quota_error(self, mock_client_class):
        """Test quota exceeded error handling."""
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client

        # Create an exception that will be caught by the "quota" string check
        class MockQuotaError(Exception):
            def __init__(self):
                super().__init__("Quota exceeded for this API key")

        mock_error = MockQuotaError()
        mock_client.models.generate_content.side_effect = mock_error

        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            with pytest.raises(QuotaExceededError):
                generate_answer("test", ["context"])


class TestExplainTextEdgeCases:
    @patch("app.services.generate.genai.Client")
    def test_explain_empty_text(self, mock_client_class):
        """Test explain_text with empty input."""
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            result = explain_text("")
            assert result == "No text provided to explain."

        # Client should not be called for empty text
        mock_client_class.assert_not_called()

    @patch("app.services.generate.genai.Client")
    def test_explain_whitespace_only(self, mock_client_class):
        """Test explain_text with whitespace only."""
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            result = explain_text("   \n\t  ")
            assert result == "No text provided to explain."

        mock_client_class.assert_not_called()