"""Load text from TXT, code files, DOCX, and PDF documents."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from pypdf import PdfReader


def load_text_from_file(file_path: str) -> str:
    """Extract plain text from .txt, .md, code files, .docx, or .pdf."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".docx":
        doc = Document(str(path))
        paragraphs = [p.text for p in doc.paragraphs]
        return "\n".join(paragraphs).strip()

    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(p.strip() for p in pages if p.strip())

    # Plain text / source code files
    return path.read_text(encoding="utf-8", errors="replace")
