"""Offline unit tests for section-aware chunking."""

from datetime import UTC, datetime
from pathlib import Path

from agent.models import ProcessedScheme, RawDocument, SchemeLevel, SchemeMeta, Section
from pipelines.chunk.chunker import (
    chunk_scheme,
    chunk_section,
    estimate_tokens,
    load_chunks_jsonl,
    save_chunks_jsonl,
)
from pipelines.crawl.crawler import compute_sha256
from pipelines.parse.pipeline import parse_raw_document

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_chunk_section_respects_token_bounds_and_deterministic_ids() -> None:
    items = [
        f"Q: Sample eligibility question number {i} about farmer landholdings and income limits?\n"
        f"A: Sample official answer number {i} explaining cultivable land requirements clearly."
        for i in range(25)
    ]
    section = Section(
        section_name="faq",
        title="Frequently Asked Questions",
        source_url="https://www.myscheme.gov.in/schemes/pm-kisan",
        text="\n\n".join(items),
        items=items,
    )
    scheme = ProcessedScheme(
        scheme_id="pm-kisan",
        name="Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        source_url="https://www.myscheme.gov.in/schemes/pm-kisan",
        level="central",
        fetched_at=datetime(2026, 11, 30, 5, 0, tzinfo=UTC),
        sha256="a" * 64,
        sections=[section],
    )

    chunks = chunk_section(scheme, section, min_tokens=200, max_tokens=400)
    assert len(chunks) >= 2
    assert [c.chunk_id for c in chunks] == [f"pm-kisan#faq-{i}" for i in range(len(chunks))]
    for chunk in chunks[:-1]:
        assert 200 <= chunk.token_count <= 400
    assert chunks[-1].token_count <= 400
    assert all(c.source_url == "https://www.myscheme.gov.in/schemes/pm-kisan" for c in chunks)


def test_chunk_real_fixtures_and_roundtrip_jsonl(tmp_path: Path) -> None:
    all_chunks = []
    scheme_specs: list[tuple[str, SchemeLevel, str | None]] = [
        ("pm-kisan", "central", None),
        ("pmuy", "central", None),
        ("jmmsy", "state", "Jharkhand"),
    ]
    for scheme_id, level, state in scheme_specs:
        fixture = FIXTURES_DIR / f"{scheme_id}.html"
        raw_bytes = fixture.read_bytes()
        url = f"https://www.myscheme.gov.in/schemes/{scheme_id}"
        meta = SchemeMeta(
            scheme_id=scheme_id,
            name=scheme_id.upper(),
            url=url,
            level=level,
            state=state,
        )
        raw_doc = RawDocument(
            scheme_id=scheme_id,
            url=url,
            doc_type="html",
            content_path=fixture,
            fetched_at=datetime(2026, 11, 30, 5, 0, tzinfo=UTC),
            sha256=compute_sha256(raw_bytes),
        )
        processed = parse_raw_document(meta, raw_doc)
        scheme_chunks = chunk_scheme(processed)
        assert any(c.section == "eligibility" for c in scheme_chunks)
        assert any(c.section == "exclusions" for c in scheme_chunks)
        assert all(c.token_count == estimate_tokens(c.text) for c in scheme_chunks)
        assert all(c.token_count <= 400 for c in scheme_chunks)
        if state is not None:
            assert all(c.state == state for c in scheme_chunks)
        all_chunks.extend(scheme_chunks)

    jsonl_path = save_chunks_jsonl(all_chunks, tmp_path / "chunks.jsonl")
    reloaded = load_chunks_jsonl(jsonl_path)
    assert reloaded == all_chunks
