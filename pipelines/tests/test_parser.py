"""Offline unit tests for HTML section parser, references, provenance, and PyMuPDF parser."""

from datetime import UTC, datetime
from pathlib import Path

import pymupdf

from agent.models import RawDocument, SchemeLevel, SchemeMeta
from pipelines.crawl.crawler import compute_sha256
from pipelines.parse.html_parser import parse_html_references, parse_html_sections
from pipelines.parse.pdf_parser import extract_pdf_text
from pipelines.parse.pipeline import parse_raw_document

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_parse_html_separates_eligibility_and_exclusions() -> None:
    html = """
    <html>
      <body>
        <main>
          <section id="details">
            <h2>Details</h2>
            <p>Provides clean cooking fuel to poor households.</p>
          </section>
          <section id="benefits">
            <h2>Benefits</h2>
            <ul><li>Free LPG connection deposit support.</li></ul>
          </section>
          <section id="eligibility">
            <h2>Eligibility</h2>
            <ul>
              <li>Applicant must be an adult woman aged 18 or above.</li>
              <li>Household must not already hold an LPG connection.</li>
            </ul>
          </section>
          <section id="exclusions">
            <h2>Exclusions</h2>
            <ul>
              <li>Households with an existing LPG connection from any OMC are excluded.</li>
            </ul>
          </section>
          <section id="application-process">
            <h2>Application Process</h2>
            <p>Apply online at pmuy.gov.in or visit nearest distributor.</p>
          </section>
          <section id="documents-required">
            <h2>Documents Required</h2>
            <ul><li>Ration card</li><li>Address proof</li></ul>
          </section>
          <section id="faqs">
            <h2>Frequently Asked Questions</h2>
            <p>Who can apply? Adult women from eligible households.</p>
          </section>
          <section id="sources">
            <h3>Sources And References</h3>
            <a href="https://example.gov.in/guidelines.pdf ">Scheme Guidelines</a>
          </section>
        </main>
      </body>
    </html>
    """
    sections = parse_html_sections(html)
    by_name = {s.section_name: s for s in sections}

    assert set(by_name.keys()) == {
        "details",
        "benefits",
        "eligibility",
        "exclusions",
        "application_process",
        "documents",
        "faq",
    }
    assert "adult woman" in by_name["eligibility"].text.lower()
    assert "existing lpg connection" in by_name["exclusions"].text.lower()
    assert "omc are excluded" not in by_name["eligibility"].text.lower()

    refs = parse_html_references(html)
    assert len(refs) == 1
    assert refs[0].title == "Scheme Guidelines"
    assert refs[0].url == "https://example.gov.in/guidelines.pdf"


def test_extract_pdf_text_and_scanned_ocr_stub() -> None:
    with pymupdf.open() as doc:  # type: ignore[no-untyped-call]
        page = doc.new_page()
        page.insert_text(
            (72, 72),
            "PM-KISAN Official Guidelines: Landholding farmer families receive Rs 6000 per year.",
        )
        text_pdf_bytes: bytes = doc.tobytes()

    res = extract_pdf_text(text_pdf_bytes)
    assert res.needs_ocr is False
    assert res.page_count == 1
    assert "Landholding farmer families" in res.text

    with pymupdf.open() as blank_doc:  # type: ignore[no-untyped-call]
        blank_doc.new_page()
        blank_pdf_bytes: bytes = blank_doc.tobytes()

    scanned_res = extract_pdf_text(blank_pdf_bytes)
    assert scanned_res.needs_ocr is True
    assert scanned_res.ocr_reason is not None
    assert scanned_res.page_count == 1


def test_saved_myscheme_fixtures_provenance_refs_faqs_and_bullets(tmp_path: Path) -> None:
    scheme_specs: list[tuple[str, SchemeLevel, str | None]] = [
        ("pm-kisan", "central", None),
        ("pmuy", "central", None),
        ("jmmsy", "state", "Jharkhand"),
    ]
    for scheme_id, level, state in scheme_specs:
        fixture_path = FIXTURES_DIR / f"{scheme_id}.html"
        assert fixture_path.exists(), f"Missing fixture: {fixture_path}"

        raw_bytes = fixture_path.read_bytes()
        url = f"https://www.myscheme.gov.in/schemes/{scheme_id}"
        url_hi = f"https://www.myscheme.gov.in/hi/schemes/{scheme_id}"
        meta = SchemeMeta(
            scheme_id=scheme_id,
            name=scheme_id.upper(),
            url=url,
            url_hi=url_hi,
            level=level,
            state=state,
        )
        raw_doc = RawDocument(
            scheme_id=scheme_id,
            url=url,
            doc_type="html",
            content_path=fixture_path,
            fetched_at=datetime(2026, 11, 30, 5, 0, tzinfo=UTC),
            sha256=compute_sha256(raw_bytes),
        )
        processed = parse_raw_document(meta, raw_doc)

        assert processed.source_url == url
        assert processed.url_hi == url_hi
        assert processed.sha256 == raw_doc.sha256
        assert len(processed.references) >= 2
        assert all(
            ref.title and ref.url and ref.url == ref.url.strip()
            for ref in processed.references
        )

        by_name = {s.section_name: s for s in processed.sections}
        assert all(sec.source_url == url for sec in processed.sections)
        assert "eligibility" in by_name and len(by_name["eligibility"].text.strip()) > 20
        assert "exclusions" in by_name and len(by_name["exclusions"].text.strip()) > 20
        assert "faq" in by_name

        # FAQ answers must be captured alongside questions
        faq = by_name["faq"]
        assert len(faq.items) >= 5
        assert all("Q: " in item and "\nA: " in item for item in faq.items)
        assert all(len(item.split("\nA: ", 1)[1].strip()) > 2 for item in faq.items)

        if scheme_id == "pm-kisan":
            assert len(by_name["exclusions"].items) >= 7
        if scheme_id == "pmuy":
            assert "male member" in by_name["exclusions"].text.lower()
            assert "male member" not in by_name["eligibility"].text.lower()
            assert len(by_name["eligibility"].items) >= 3
            assert len(by_name["benefits"].items) >= 2
        if scheme_id == "jmmsy":
            assert len(by_name["eligibility"].items) >= 3
            assert len(by_name["exclusions"].items) >= 4
            assert len(by_name["benefits"].items) >= 1

    _ = tmp_path
