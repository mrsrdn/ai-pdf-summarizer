from pypdf import PdfReader

def extract_pdf_text(file_stream) -> list[str]:
    """
    PDF dosyasını sayfa sayfa okuyup metin çıkarır.
    Her sayfa bir string olarak döner.
    """
    reader = PdfReader(file_stream)
    pages = []
    for page in reader.pages:
        text = page.extract_text() or ""
        pages.append(text.strip())
    return pages
