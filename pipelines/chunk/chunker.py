"""Section-aware chunker producing 200-400 token chunks with deterministic IDs."""

import json
import re
from pathlib import Path

from agent.models import Chunk, ProcessedScheme, Section

DEFAULT_MIN_TOKENS = 200
DEFAULT_MAX_TOKENS = 400


def estimate_tokens(text: str) -> int:
    """Estimate token count consistently for English, Hindi, and Hinglish text."""
    units = re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)
    if not units:
        return 0
    return max(1, round(len(units) * 1.15))


def _split_long_unit(unit: str, max_tokens: int) -> list[str]:
    """Split an oversized unit on sentence boundaries, then words if still too large."""
    if estimate_tokens(unit) <= max_tokens:
        return [unit]

    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?।])\s+|\n+", unit)
        if s and s.strip()
    ]
    if len(sentences) <= 1:
        words = unit.split()
        pieces: list[str] = []
        buf: list[str] = []
        for word in words:
            candidate = " ".join([*buf, word])
            if buf and estimate_tokens(candidate) > max_tokens:
                pieces.append(" ".join(buf))
                buf = [word]
            else:
                buf.append(word)
        if buf:
            pieces.append(" ".join(buf))
        return pieces

    chunks: list[str] = []
    cur: list[str] = []
    for sent in sentences:
        if estimate_tokens(sent) > max_tokens:
            if cur:
                chunks.append(" ".join(cur))
                cur = []
            chunks.extend(_split_long_unit(sent, max_tokens))
            continue
        candidate = " ".join([*cur, sent])
        if cur and estimate_tokens(candidate) > max_tokens:
            chunks.append(" ".join(cur))
            cur = [sent]
        else:
            cur.append(sent)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def _extract_semantic_units(section: Section) -> list[str]:
    """Choose sub-headings, FAQ pairs, list items, or paragraph lines as split units."""
    # For FAQ or rich bullet sections where items cover most content, split on items
    if section.items:
        items_chars = sum(len(item) for item in section.items)
        text_chars = max(1, len(section.text))
        if section.section_name == "faq" or items_chars >= text_chars * 0.65:
            return [item.strip() for item in section.items if item.strip()]

    lines = [line.strip() for line in section.text.splitlines() if line.strip()]
    if lines:
        return lines
    return [section.text.strip()] if section.text.strip() else []


def chunk_section(
    scheme: ProcessedScheme,
    section: Section,
    *,
    min_tokens: int = DEFAULT_MIN_TOKENS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> list[Chunk]:
    """Split a ProcessedScheme section into deterministic 200-400 token Chunk records."""
    if min_tokens <= 0 or max_tokens < min_tokens:
        raise ValueError("Require 0 < min_tokens <= max_tokens")

    raw_units = _extract_semantic_units(section)
    if not raw_units:
        return []

    header = f"{scheme.name} — {section.title}"
    header_tokens = estimate_tokens(header)
    body_budget = max(40, max_tokens - header_tokens - 2)

    atomic_units: list[str] = []
    for unit in raw_units:
        atomic_units.extend(_split_long_unit(unit, body_budget))

    grouped_bodies: list[list[str]] = []
    current: list[str] = []
    for unit in atomic_units:
        candidate = "\n".join([*current, unit])
        if current and estimate_tokens(f"{header}\n{candidate}") > max_tokens:
            grouped_bodies.append(current)
            current = [unit]
        else:
            current.append(unit)
    if current:
        grouped_bodies.append(current)

    # Rebalance tiny trailing group into previous group if possible without exceeding max_tokens
    if len(grouped_bodies) >= 2:
        last_tokens = estimate_tokens("\n".join(grouped_bodies[-1]))
        if last_tokens < min_tokens // 2:
            merged = grouped_bodies[-2] + grouped_bodies[-1]
            if estimate_tokens(f"{header}\n" + "\n".join(merged)) <= max_tokens:
                grouped_bodies[-2] = merged
                grouped_bodies.pop()

    source_url = section.source_url or scheme.source_url
    chunks: list[Chunk] = []
    for idx, body_lines in enumerate(grouped_bodies):
        full_text = f"{header}\n" + "\n".join(body_lines)
        chunks.append(
            Chunk(
                chunk_id=f"{scheme.scheme_id}#{section.section_name}-{idx}",
                scheme_id=scheme.scheme_id,
                section=section.section_name,
                source_url=source_url,
                state=scheme.state,
                lang=scheme.lang,
                text=full_text,
                token_count=estimate_tokens(full_text),
            )
        )
    return chunks


def chunk_scheme(
    scheme: ProcessedScheme,
    *,
    min_tokens: int = DEFAULT_MIN_TOKENS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> list[Chunk]:
    """Chunk every non-empty section of a ProcessedScheme."""
    chunks: list[Chunk] = []
    for section in scheme.sections:
        chunks.extend(chunk_section(scheme, section, min_tokens=min_tokens, max_tokens=max_tokens))
    return chunks


def chunk_processed_dir(
    processed_dir: Path,
    *,
    min_tokens: int = DEFAULT_MIN_TOKENS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> list[Chunk]:
    """Load all data/processed/*.json schemes and return deterministic chunks."""
    chunks: list[Chunk] = []
    for path in sorted(processed_dir.glob("*.json")):
        if path.name == "chunks.json":
            continue
        scheme = ProcessedScheme.model_validate_json(path.read_text(encoding="utf-8"))
        chunks.extend(chunk_scheme(scheme, min_tokens=min_tokens, max_tokens=max_tokens))
    return chunks


def save_chunks_jsonl(chunks: list[Chunk], out_path: Path) -> Path:
    """Write chunks to a JSONL file for inspection and BM25 indexing."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False) for chunk in chunks]
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out_path


def load_chunks_jsonl(in_path: Path) -> list[Chunk]:
    """Load Chunk objects from a JSONL file."""
    if not in_path.exists():
        return []
    chunks: list[Chunk] = []
    for line in in_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            chunks.append(Chunk.model_validate_json(line))
    return chunks
