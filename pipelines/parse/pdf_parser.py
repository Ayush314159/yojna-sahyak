"""PyMuPDF PDF text extractor with scanned-PDF OCR stub detection."""

from dataclasses import dataclass

import pymupdf


@dataclass(frozen=True)
class PdfParseResult:
    """Result of extracting text from a PDF document."""

    text: str
    needs_ocr: bool
    ocr_reason: str | None
    page_count: int


def run_ocr_stub(pdf_bytes: bytes) -> str | None:
    """Stub for future OCR fallback on scanned PDFs (returns None in Phase 1)."""
    _ = pdf_bytes
    return None


def extract_pdf_text(pdf_bytes: bytes, min_text_chars: int = 30) -> PdfParseResult:
    """Extract embedded text from a PDF; flag scanned/image PDFs for OCR."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
        page_texts: list[str] = []
        page_count = doc.page_count
        for page_idx in range(page_count):
            page = doc.load_page(page_idx)
            raw_text = page.get_text("text")
            if isinstance(raw_text, str):
                cleaned = raw_text.strip()
                if cleaned:
                    page_texts.append(cleaned)
        combined = "\n\n".join(page_texts).strip()

    if len(combined) < min_text_chars:
        ocr_text = run_ocr_stub(pdf_bytes)
        if ocr_text is not None and len(ocr_text.strip()) >= min_text_chars:
            return PdfParseResult(
                text=ocr_text.strip(),
                needs_ocr=False,
                ocr_reason=None,
                page_count=page_count,
            )
        return PdfParseResult(
            text=combined,
            needs_ocr=True,
            ocr_reason="Scanned or image-only PDF detected; OCR required (Phase 1 stub).",
            page_count=page_count,
        )

    return PdfParseResult(
        text=combined,
        needs_ocr=False,
        ocr_reason=None,
        page_count=page_count,
    )
