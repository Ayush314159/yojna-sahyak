"""End-to-end parser turning RawDocument HTML/PDF into ProcessedScheme JSON."""

from pathlib import Path

from agent.models import ProcessedScheme, RawDocument, SchemeMeta, SchemeReference, Section
from pipelines.parse.html_parser import parse_html_references, parse_html_sections
from pipelines.parse.pdf_parser import extract_pdf_text


def parse_raw_document(meta: SchemeMeta, raw_doc: RawDocument) -> ProcessedScheme:
    """Parse a raw HTML or PDF artifact into a validated ProcessedScheme."""
    raw_bytes = raw_doc.content_path.read_bytes()
    source_url = str(meta.url)
    needs_ocr = False
    ocr_reason: str | None = None
    sections: list[Section] = []
    references: list[SchemeReference] = []

    if raw_doc.doc_type == "pdf":
        pdf_res = extract_pdf_text(raw_bytes)
        needs_ocr = pdf_res.needs_ocr
        ocr_reason = pdf_res.ocr_reason
        if pdf_res.text:
            sections.append(
                Section(
                    section_name="details",
                    title=meta.name,
                    source_url=source_url,
                    text=pdf_res.text,
                    items=[],
                )
            )
    else:
        html_text = raw_bytes.decode("utf-8", errors="replace")
        raw_sections = parse_html_sections(html_text)
        sections = [sec.model_copy(update={"source_url": source_url}) for sec in raw_sections]
        references = parse_html_references(html_text)

    return ProcessedScheme(
        scheme_id=meta.scheme_id,
        name=meta.name,
        source_url=source_url,
        url_hi=str(meta.url_hi) if meta.url_hi is not None else None,
        level=meta.level,
        state=meta.state,
        lang=raw_doc.lang,
        fetched_at=raw_doc.fetched_at,
        sha256=raw_doc.sha256,
        sections=sections,
        references=references,
        needs_ocr=needs_ocr,
        ocr_reason=ocr_reason,
    )


def save_processed_scheme(processed: ProcessedScheme, processed_dir: Path) -> Path:
    """Persist ProcessedScheme JSON to data/processed/<scheme_id>.json."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    out_path = processed_dir / f"{processed.scheme_id}.json"
    out_path.write_text(processed.model_dump_json(indent=2), encoding="utf-8")
    return out_path
