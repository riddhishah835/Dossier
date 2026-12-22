"""
Tests for web_to_pdf module.
"""

import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from unittest.mock import patch, MagicMock

from app.services.web_to_pdf import (
    WebToPDFConverter,
    convert_webpage_to_pdf,
)


class TestWebToPDFConverter:
    def test_init(self):
        converter = WebToPDFConverter(timeout=10)
        assert converter.timeout == 10
        assert "User-Agent" in converter.session.headers
    
    def test_custom_user_agent(self):
        converter = WebToPDFConverter(user_agent="CustomAgent/1.0")
        assert converter.session.headers["User-Agent"] == "CustomAgent/1.0"
    
    @patch("app.services.web_to_pdf.requests.Session.get")
    def test_fetch_page_success(self, mock_get):
        mock_response = MagicMock()
        mock_response.text = "<html><body>Test</body></html>"
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value = mock_response
        
        converter = WebToPDFConverter()
        result = converter.fetch_page("https://example.com")
        
        assert result == "<html><body>Test</body></html>"
        mock_get.assert_called_once_with("https://example.com", timeout=30)
    
    @patch("app.services.web_to_pdf.requests.Session.get")
    def test_fetch_page_failure(self, mock_get):
        import requests
        mock_get.side_effect = requests.RequestException("Connection failed")
        
        converter = WebToPDFConverter()
        with pytest.raises(requests.RequestException):
            converter.fetch_page("https://example.com")
    
    def test_extract_content(self):
        # readability needs enough content to identify the main article
        html = """
        <html>
            <head><title>Test Page</title></head>
            <body>
                <nav>Navigation</nav>
                <article>
                    <h1>Main Title</h1>
                    <p>This is the main content paragraph with enough text for readability to recognize it as the main article content.</p>
                    <script>alert('xss')</script>
                </article>
                <footer>Footer</footer>
            </body>
        </html>
        """
        converter = WebToPDFConverter()
        result = converter.extract_content(html, "https://example.com")
        
        assert result["title"] == "Test Page"
        assert "Main Title" in result["content_html"]
        assert "main content" in result["content_html"]
        # Script should be removed
        assert "script" not in result["content_html"]
        # Nav and footer should be removed
        assert "Navigation" not in result["content_html"]
        assert "Footer" not in result["content_html"]
    
    def test_extract_content_absolute_links(self):
        html = """
        <html>
            <body>
                <article>
                    <h1>Title</h1>
                    <p>Content with <a href="/relative">Relative Link</a> and image.</p>
                    <img src="/image.png" alt="Test">
                </article>
            </body>
        </html>
        """
        converter = WebToPDFConverter()
        result = converter.extract_content(html, "https://example.com/page")
        
        assert 'href="https://example.com/relative"' in result["content_html"]
        assert 'src="https://example.com/image.png"' in result["content_html"]
    
    def test_create_styles(self):
        converter = WebToPDFConverter()
        styles = converter.create_styles()
        
        assert "title" in styles
        assert "body" in styles
        assert "h1" in styles
        assert "h2" in styles
        assert "code" in styles
        assert "table_cell" in styles
    
    def test_html_to_pdf_elements_simple(self):
        converter = WebToPDFConverter()
        html = "<p>Hello world</p><h1>Title</h1>"
        soup = BeautifulSoup(html, "html.parser")
        styles = converter.create_styles()
        
        elements = converter.html_to_pdf_elements(soup, styles)
        
        assert len(elements) >= 2  # Paragraph + heading + spacers


class TestConvertWebpageToPDF:
    @patch("app.services.web_to_pdf.WebToPDFConverter.convert")
    def test_convert_webpage_to_pdf(self, mock_convert):
        mock_convert.return_value = {
            "url": "https://example.com",
            "title": "Test",
            "output_path": "/tmp/test.pdf",
        }
        
        result = convert_webpage_to_pdf("https://example.com", "/tmp/test.pdf")
        
        assert result["url"] == "https://example.com"
        assert result["title"] == "Test"
        mock_convert.assert_called_once()


# Need BeautifulSoup for the test above
from bs4 import BeautifulSoup


ARTICLE = (
    "<html><head><title>R&amp;D &lt;notes&gt;</title></head><body><article><h1>Head</h1>"
    + "<p>A <b>bold</b> claim, with x &lt; y &amp; z, and enough words to be kept.</p>" * 20
    + "<ul><li>one</li></ul><pre>if a &lt; b: pass</pre></article></body></html>"
)


class TestFullConversion:
    def test_nested_article_becomes_readable_pdf(self, tmp_path):
        """Real pages nest content in <div>/<article>, which used to crash."""
        from pypdf import PdfReader

        out = tmp_path / "out.pdf"
        converter = WebToPDFConverter()
        with patch.object(converter, "fetch_page", return_value=ARTICLE):
            converter.convert('https://example.com/a?b=1&c="2"', str(out))

        text = " ".join("".join(p.extract_text() for p in PdfReader(out).pages).split())
        assert "A bold claim, with x < y & z" in text
        assert "if a < b: pass" in text
