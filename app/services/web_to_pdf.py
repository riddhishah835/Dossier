"""
web_to_pdf.py

Convert any website to a clean, printable PDF.
Designed for research pages - preserves content, removes clutter,
produces structured output with proper formatting.
"""

import re
from xml.sax.saxutils import escape

import requests
from readability import Document
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, PageBreak,
    Table, TableStyle, ListFlowable, ListItem
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
import logging

logger = logging.getLogger(__name__)


class WebToPDFConverter:
    """Convert web pages to structured, printable PDFs."""
    
    def __init__(self, timeout: int = 30, user_agent: str = None):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": user_agent or (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        })
    
    def fetch_page(self, url: str) -> str:
        """Fetch the raw HTML of a page."""
        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            logger.error("Failed to fetch %s: %s", url, e)
            raise
    
    def extract_content(self, html: str, base_url: str) -> dict:
        """Extract main content using readability and clean it up."""
        doc = Document(html)
        title = doc.short_title()
        content_html = doc.summary(html_partial=True)
        
        soup = BeautifulSoup(content_html, "html.parser")
        
        for link in soup.find_all("a", href=True):
            link["href"] = urljoin(base_url, link["href"])
        
        for img in soup.find_all("img", src=True):
            img["src"] = urljoin(base_url, img["src"])
        
        for tag in soup(["script", "style", "nav", "footer", "aside", 
                         "header", "form", "button", "input", "iframe"]):
            tag.decompose()
        
        # More precise regex with word boundaries to avoid false positives
        ad_pattern = re.compile(r"\b(ad|ads|banner|tracking|cookie|popup|modal|newsletter|social|share)\b", re.I)
        
        for elem in soup.find_all(class_=ad_pattern):
            elem.decompose()
        
        for elem in soup.find_all(id=ad_pattern):
            elem.decompose()
        
        for tag in soup.find_all():
            if tag.name in ["img", "br", "hr"]:
                continue
            # Check if tag has any descendant with text content
            has_text = any(
                desc.name is None and desc.strip()
                for desc in tag.descendants
            )
            if not has_text:
                tag.decompose()
        
        return {
            "title": title,
            "content_html": str(soup),
            "soup": soup,
        }
    
    @staticmethod
    def _clean_text(node) -> str:
        """Node text with whitespace collapsed, escaped for ReportLab markup."""
        return escape(" ".join(node.get_text().split()))

    def html_to_pdf_elements(self, soup: BeautifulSoup, styles: dict) -> list:
        """Convert cleaned HTML to ReportLab flowables."""
        elements = []
        
        def process_node(node):
            if node.name is None:
                text = escape(node.strip())
                if text:
                    elements.append(Paragraph(text, styles["body"]))
                return
            
            if node.name in ["h1", "h2", "h3", "h4", "h5", "h6"]:
                level = int(node.name[1])
                style = styles.get(f"h{level}", styles["body"])
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(text, style))
                    elements.append(Spacer(1, 6))
            
            elif node.name == "p":
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(text, styles["body"]))
                    elements.append(Spacer(1, 6))
            
            elif node.name in ["strong", "b"]:
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(f"<b>{text}</b>", styles["body"]))
            
            elif node.name in ["em", "i"]:
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(f"<i>{text}</i>", styles["body"]))
            
            elif node.name == "a":
                href = escape(node.get("href", ""), {'"': "&quot;"})
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(
                        f'<link href="{href}" color="blue">{text}</link>',
                        styles["link"]
                    ))
            
            elif node.name == "img":
                alt = escape(node.get("alt", "Image"))
                elements.append(Paragraph(f"[Image: {alt}]", styles["image_placeholder"]))
            
            elif node.name in ["ul", "ol"]:
                items = []
                for li in node.find_all("li", recursive=False):
                    li_text = self._clean_text(li)
                    if li_text:
                        items.append(ListItem(Paragraph(li_text, styles["list_item"])))
                if items:
                    bullet_type = "bullet" if node.name == "ul" else "1"
                    elements.append(ListFlowable(items, bulletType=bullet_type))
                    elements.append(Spacer(1, 6))
            
            elif node.name == "blockquote":
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(f"<i>{text}</i>", styles["blockquote"]))
                    elements.append(Spacer(1, 6))
            
            elif node.name == "pre":
                text = escape(node.get_text())
                if text:
                    elements.append(Paragraph(
                        f"<font face='Courier'>{text}</font>",
                        styles["code"]
                    ))
                    elements.append(Spacer(1, 6))
            
            elif node.name == "code":
                text = self._clean_text(node)
                if text:
                    elements.append(Paragraph(
                        f"<font face='Courier'>{text}</font>",
                        styles["inline_code"]
                    ))
            
            elif node.name == "table":
                self._process_table(node, elements, styles)
            
            elif node.name == "hr":
                elements.append(Spacer(1, 12))
            
            elif node.name == "br":
                elements.append(Spacer(1, 6))
            
            else:
                for child in node.children:
                    process_node(child)
        
        for child in soup.children:
            process_node(child)
        
        return elements
    
    def _process_table(self, table_elem, elements: list, styles: dict):
        """Convert HTML table to ReportLab table."""
        rows = []
        for tr in table_elem.find_all("tr"):
            row = []
            for cell in tr.find_all(["td", "th"]):
                text = self._clean_text(cell)
                row.append(Paragraph(text, styles["table_cell"]))
            if row:
                rows.append(row)
        
        if rows:
            col_widths = [400 / len(rows[0])] * len(rows[0]) if rows[0] else [400]
            t = Table(rows, colWidths=col_widths)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), HexColor("#f0f0f0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#333333")),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#cccccc")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [HexColor("#ffffff"), HexColor("#fafafa")]),
            ]))
            elements.append(t)
            elements.append(Spacer(1, 12))
    
    def create_styles(self) -> dict:
        """Create paragraph styles for the PDF."""
        base_styles = getSampleStyleSheet()
        
        styles = {
            "title": ParagraphStyle(
                "CustomTitle",
                parent=base_styles["Title"],
                fontSize=24,
                leading=28,
                spaceAfter=12,
                textColor=HexColor("#1a1a2e"),
                alignment=TA_CENTER,
            ),
            "subtitle": ParagraphStyle(
                "CustomSubtitle",
                parent=base_styles["Normal"],
                fontSize=12,
                leading=16,
                spaceAfter=24,
                textColor=HexColor("#666666"),
                alignment=TA_CENTER,
            ),
            "h1": ParagraphStyle(
                "CustomH1",
                parent=base_styles["Heading1"],
                fontSize=20,
                leading=24,
                spaceBefore=18,
                spaceAfter=10,
                textColor=HexColor("#1a1a2e"),
            ),
            "h2": ParagraphStyle(
                "CustomH2",
                parent=base_styles["Heading2"],
                fontSize=16,
                leading=20,
                spaceBefore=14,
                spaceAfter=8,
                textColor=HexColor("#2d2d44"),
            ),
            "h3": ParagraphStyle(
                "CustomH3",
                parent=base_styles["Heading3"],
                fontSize=14,
                leading=18,
                spaceBefore=12,
                spaceAfter=6,
                textColor=HexColor("#3d3d55"),
            ),
            "h4": ParagraphStyle(
                "CustomH4",
                parent=base_styles["Heading4"],
                fontSize=12,
                leading=16,
                spaceBefore=10,
                spaceAfter=4,
                textColor=HexColor("#4d4d66"),
            ),
            "body": ParagraphStyle(
                "CustomBody",
                parent=base_styles["Normal"],
                fontSize=11,
                leading=16,
                spaceAfter=6,
                alignment=TA_JUSTIFY,
                textColor=HexColor("#333333"),
            ),
            "link": ParagraphStyle(
                "CustomLink",
                parent=base_styles["Normal"],
                fontSize=11,
                leading=16,
                textColor=HexColor("#0066cc"),
            ),
            "list_item": ParagraphStyle(
                "CustomListItem",
                parent=base_styles["Normal"],
                fontSize=11,
                leading=16,
                leftIndent=20,
                textColor=HexColor("#333333"),
            ),
            "blockquote": ParagraphStyle(
                "CustomBlockquote",
                parent=base_styles["Normal"],
                fontSize=11,
                leading=16,
                leftIndent=30,
                rightIndent=30,
                textColor=HexColor("#555555"),
                backColor=HexColor("#f9f9f9"),
                borderWidth=1,
                borderColor=HexColor("#dddddd"),
                borderPadding=10,
            ),
            "code": ParagraphStyle(
                "CustomCode",
                parent=base_styles["Code"],
                fontSize=10,
                leading=14,
                leftIndent=20,
                rightIndent=20,
                backColor=HexColor("#f5f5f5"),
                borderWidth=1,
                borderColor=HexColor("#dddddd"),
                borderPadding=8,
                fontName="Courier",
            ),
            "inline_code": ParagraphStyle(
                "CustomInlineCode",
                parent=base_styles["Normal"],
                fontSize=10,
                fontName="Courier",
                backColor=HexColor("#f0f0f0"),
                textColor=HexColor("#cc3333"),
            ),
            "table_cell": ParagraphStyle(
                "CustomTableCell",
                parent=base_styles["Normal"],
                fontSize=9,
                leading=12,
                textColor=HexColor("#333333"),
            ),
            "image_placeholder": ParagraphStyle(
                "CustomImagePlaceholder",
                parent=base_styles["Normal"],
                fontSize=10,
                leading=14,
                textColor=HexColor("#999999"),
                alignment=TA_CENTER,
                backColor=HexColor("#f5f5f5"),
                borderWidth=1,
                borderColor=HexColor("#dddddd"),
                borderPadding=8,
            ),
        }
        
        return styles
    
    def convert(self, url: str, output_path: str, title: str = None) -> dict:
        """Convert a web page to PDF."""
        logger.info("Converting %s to PDF", url)
        
        html = self.fetch_page(url)
        extracted = self.extract_content(html, url)
        
        doc_title = title or extracted["title"] or "Web Page"
        
        doc = SimpleDocTemplate(
            output_path,
            pagesize=A4,
            leftMargin=0.75 * inch,
            rightMargin=0.75 * inch,
            topMargin=0.75 * inch,
            bottomMargin=0.75 * inch,
        )
        
        styles = self.create_styles()
        elements = []
        
        elements.append(Spacer(1, 1.5 * inch))
        elements.append(Paragraph(escape(doc_title), styles["title"]))
        elements.append(Spacer(1, 12))
        safe_url = escape(url, {'"': "&quot;"})
        elements.append(Paragraph(f"Source: <link href=\"{safe_url}\" color=\"blue\">{safe_url}</link>", styles["subtitle"]))
        elements.append(Spacer(1, 6))
        elements.append(Paragraph(f"Converted on: {self._get_current_date()}", styles["subtitle"]))
        elements.append(PageBreak())
        
        content_elements = self.html_to_pdf_elements(extracted["soup"], styles)
        elements.extend(content_elements)
        
        doc.build(elements)
        
        logger.info("PDF saved to %s", output_path)
        
        return {
            "url": url,
            "title": doc_title,
            "output_path": output_path,
        }
    
    def _get_current_date(self) -> str:
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def convert_webpage_to_pdf(url: str, output_path: str, title: str = None, **kwargs) -> dict:
    """Convenience function to convert a webpage to PDF."""
    converter = WebToPDFConverter(**kwargs)
    return converter.convert(url, output_path, title)


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)
    
    if len(sys.argv) < 3:
        print("Usage: python web_to_pdf.py <url> <output_path> [title]")
        sys.exit(1)
    
    url = sys.argv[1]
    output_path = sys.argv[2]
    title = sys.argv[3] if len(sys.argv) > 3 else None
    
    result = convert_webpage_to_pdf(url, output_path, title)
    print(f"Converted: {result['title']}")
    print(f"Saved to: {result['output_path']}")