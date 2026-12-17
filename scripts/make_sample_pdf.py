"""
make_sample_pdf.py

WHY this file exists: to test our PDF pipeline, we need an actual PDF.
This isn't part of your real app - it's a throwaway tool just for our
testing right now. You'll use a real PDF once we wire this into an API.
"""

from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

# SimpleDocTemplate is reportlab's way of saying "build a PDF page-by-page
# from a list of content blocks", rather than us manually placing pixels.
doc = SimpleDocTemplate("data/sample.pdf", pagesize=letter)
styles = getSampleStyleSheet()

content = [
    Paragraph("Chapter 1: What is Photosynthesis", styles["Heading1"]),
    Paragraph(
        "Photosynthesis is the process by which green plants convert "
        "sunlight, water, and carbon dioxide into glucose and oxygen. "
        "It takes place mainly in the leaves, inside structures called "
        "chloroplasts.",
        styles["BodyText"],
    ),
    Spacer(1, 12),
    Paragraph("Chapter 2: The Role of Chlorophyll", styles["Heading1"]),
    Paragraph(
        "Chlorophyll is the green pigment found inside chloroplasts. "
        "It absorbs sunlight, mainly in the red and blue wavelengths, "
        "and reflects green light, which is why plants appear green.",
        styles["BodyText"],
    ),
    Spacer(1, 12),
    Paragraph("Chapter 3: Cellular Respiration", styles["Heading1"]),
    Paragraph(
        "Cellular respiration is essentially the reverse of photosynthesis. "
        "Cells break down glucose using oxygen to release energy, producing "
        "carbon dioxide and water as byproducts. This is how animals, and "
        "plants themselves, generate usable energy.",
        styles["BodyText"],
    ),
]

# build() takes our list of blocks and actually lays them out into pages
# and writes the PDF file to disk.
doc.build(content)
print("Sample PDF created at data/sample.pdf")