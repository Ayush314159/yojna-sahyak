"""Section-aware HTML parser for myScheme and government scheme pages."""

import re

from bs4 import BeautifulSoup, Tag

from agent.models import SchemeReference, Section, SectionName

# Order matters: check "exclusions" BEFORE "eligibility" so Exclusion sections are never
# merged into Eligibility.
SECTION_PATTERNS: list[tuple[SectionName, tuple[str, ...]]] = [
    ("exclusions", ("exclusion", "exclusions", "who is excluded", "not eligible", "अपवाद")),
    ("eligibility", ("eligibility", "eligible", "who can apply", "पात्रता")),
    ("benefits", ("benefit", "benefits", "assistance", "लाभ")),
    ("documents", ("document", "documents required", "required documents", "दस्तावेज़")),
    (
        "application_process",
        ("application process", "how to apply", "apply online", "आवेदन प्रक्रिया"),
    ),
    ("faq", ("frequently asked", "faq", "faqs", "सामान्य प्रश्न")),
    ("details", ("details", "overview", "about the scheme", "objective", "विवरण")),
]


def _clean_inline(text: str) -> str:
    cleaned = text.replace("\ufeff", "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    return cleaned


def _normalize_whitespace(text: str) -> str:
    cleaned = text.replace("\ufeff", "")
    lines = [_clean_inline(line) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def classify_heading(heading_text: str) -> SectionName:
    """Map a raw HTML heading or section ID onto a canonical SectionName."""
    lowered = re.sub(r"[-_]+", " ", heading_text.strip().lower())
    for section_name, keywords in SECTION_PATTERNS:
        if any(kw in lowered for kw in keywords):
            return section_name
    return "other"


def _extract_faq_section(container: Tag) -> tuple[str, list[str]]:
    """Extract question/answer pairs from myScheme accordion blocks."""
    qa_items: list[str] = []
    seen_questions: set[str] = set()

    # myScheme wraps each Q&A item in a card div containing a question <p> and .rounded-b answer div
    for block in container.find_all("div", recursive=True):
        if not isinstance(block, Tag):
            continue
        classes = block.get("class") or []
        if "py-4" not in classes:
            continue
        q_tag = block.find("p")
        if not isinstance(q_tag, Tag):
            continue
        question = _clean_inline(q_tag.get_text(" ", strip=True))
        if not question or question in seen_questions:
            continue

        ans_container = block.find(
            "div",
            class_=lambda c: isinstance(c, str) and "rounded-b" in c
            or isinstance(c, list) and "rounded-b" in c,
        )
        answer = (
            _clean_inline(ans_container.get_text(" ", strip=True))
            if isinstance(ans_container, Tag)
            else ""
        )
        seen_questions.add(question)
        entry = f"Q: {question}\nA: {answer}" if answer else f"Q: {question}"
        qa_items.append(entry)

    if qa_items:
        return "\n\n".join(qa_items), qa_items

    # Fallback for generic HTML FAQ lists/paragraphs
    return _extract_items_and_text(container)


def _extract_items_and_text(container: Tag) -> tuple[str, list[str]]:
    """Extract readable lines (without splitting inline spans) and bullet list items."""
    items: list[str] = []
    for li in container.find_all("li"):
        item_text = _clean_inline(li.get_text(" ", strip=True))
        if item_text and item_text not in items:
            items.append(item_text)

    # Extract leaf block elements so inline <span>/<strong> tags stay joined on one line
    block_lines: list[str] = []
    seen_lines: set[str] = set()
    block_tags = container.find_all(["p", "li", "h4", "h5", "div"])
    for block in block_tags:
        if not isinstance(block, Tag):
            continue
        is_slate_elem = block.get("data-slate-node") == "element"
        if block.name == "div" and not is_slate_elem:
            continue
        # Skip container blocks that hold nested paragraphs or list items
        if block.find(["p", "li", "ul", "ol"]) is not None:
            continue
        line = _clean_inline(block.get_text(" ", strip=True))
        if line and line not in seen_lines:
            seen_lines.add(line)
            block_lines.append(line)

    if block_lines:
        return "\n".join(block_lines), items

    full_text = _normalize_whitespace(container.get_text(" ", strip=True))
    return full_text, items


def _parse_by_anchor_containers(soup: BeautifulSoup) -> list[Section]:
    """Extract sections from myScheme-style containers carrying canonical IDs."""
    anchor_ids: dict[str, SectionName] = {
        "details": "details",
        "benefits": "benefits",
        "eligibility": "eligibility",
        "exclusions": "exclusions",
        "application-process": "application_process",
        "documents-required": "documents",
        "documents": "documents",
        "faqs": "faq",
        "faq": "faq",
    }
    sections: list[Section] = []
    seen_names: set[SectionName] = set()

    for element_id, section_name in anchor_ids.items():
        node = soup.find(id=element_id)
        if not isinstance(node, Tag) or section_name in seen_names:
            continue

        if node.name in {"h1", "h2", "h3", "h4"}:
            heading_title = node.get_text(" ", strip=True) or section_name.title()
            collected_parts: list[str] = []
            collected_items: list[str] = []
            for sib in node.find_next_siblings():
                if not isinstance(sib, Tag):
                    continue
                if sib.name in {"h1", "h2", "h3"} or (sib.get("id") in anchor_ids):
                    break
                text, items = _extract_items_and_text(sib)
                if text:
                    collected_parts.append(text)
                collected_items.extend(i for i in items if i not in collected_items)
            combined_text = "\n".join(collected_parts).strip()
        else:
            heading_tag = node.find(["h1", "h2", "h3", "h4"])
            heading_title = (
                heading_tag.get_text(" ", strip=True)
                if isinstance(heading_tag, Tag)
                else section_name.replace("_", " ").title()
            )
            if section_name == "faq":
                combined_text, collected_items = _extract_faq_section(node)
            else:
                combined_text, collected_items = _extract_items_and_text(node)
            if heading_title and combined_text.startswith(heading_title):
                combined_text = combined_text[len(heading_title) :].strip()

        if combined_text:
            sections.append(
                Section(
                    section_name=section_name,
                    title=heading_title,
                    text=combined_text,
                    items=collected_items,
                )
            )
            seen_names.add(section_name)

    return sections


def _parse_by_headings(soup: BeautifulSoup) -> list[Section]:
    """Fallback parser that groups content under h2/h3/h4 headings."""
    root = soup.find("main") or soup.body or soup
    if not isinstance(root, Tag):
        return []

    headings = root.find_all(["h2", "h3", "h4"])
    sections: list[Section] = []
    seen_titles: set[tuple[SectionName, str]] = set()

    for heading in headings:
        title = _clean_inline(heading.get_text(" ", strip=True))
        if not title:
            continue

        section_name = classify_heading(title)
        if section_name == "other":
            continue

        text_parts: list[str] = []
        items: list[str] = []

        siblings = list(heading.find_next_siblings())
        if not siblings and isinstance(heading.parent, Tag):
            siblings = [
                child
                for child in heading.parent.find_all(recursive=False)
                if child is not heading
            ]
            if not siblings:
                for p_sib in heading.parent.find_next_siblings():
                    if not isinstance(p_sib, Tag):
                        continue
                    if p_sib.find(["h2", "h3"]) is not None and p_sib.name != "div":
                        break
                    siblings.append(p_sib)

        for sib in siblings:
            if not isinstance(sib, Tag):
                continue
            if sib.name in {"h1", "h2", "h3"}:
                break
            if sib.name == "h4" and classify_heading(sib.get_text(" ", strip=True)) != "other":
                break
            t, li_items = _extract_items_and_text(sib)
            if t:
                text_parts.append(t)
            for item in li_items:
                if item not in items:
                    items.append(item)

        body = "\n".join(text_parts).strip()
        key = (section_name, title.lower())
        if body and key not in seen_titles:
            seen_titles.add(key)
            sections.append(
                Section(
                    section_name=section_name,
                    title=title,
                    text=body,
                    items=items,
                )
            )

    return sections


def parse_html_references(html: str) -> list[SchemeReference]:
    """Extract Sources and References links (guideline PDFs, portals) from scheme HTML."""
    soup = BeautifulSoup(html, "lxml")
    container: Tag | None = None
    sources_node = soup.find(id="sources")
    if isinstance(sources_node, Tag):
        container = sources_node
    else:
        for heading in soup.find_all(["h2", "h3", "h4"]):
            heading_text = _clean_inline(heading.get_text(" ", strip=True)).lower()
            if "sources and references" in heading_text or heading_text == "references":
                parent = heading.parent
                container = parent if isinstance(parent, Tag) else heading
                break

    if container is None:
        return []

    refs: list[SchemeReference] = []
    seen: set[tuple[str, str]] = set()
    for anchor in container.find_all("a", href=True):
        if not isinstance(anchor, Tag):
            continue
        href_val = anchor.get("href")
        if not isinstance(href_val, str):
            continue
        url = href_val.strip()
        if not url or url.startswith("#"):
            continue
        title = _clean_inline(anchor.get_text(" ", strip=True)) or url
        key = (title, url)
        if key not in seen:
            seen.add(key)
            refs.append(SchemeReference(title=title, url=url))

    return refs


def parse_html_sections(html: str) -> list[Section]:
    """Parse raw scheme HTML into structured canonical sections."""
    soup = BeautifulSoup(html, "lxml")
    for tag_name in ("script", "style", "noscript", "svg", "nav", "footer"):
        for tag in soup.find_all(tag_name):
            tag.decompose()

    anchor_sections = _parse_by_anchor_containers(soup)
    heading_sections = _parse_by_headings(soup)

    by_name: dict[SectionName, Section] = {}
    ordered: list[Section] = []
    for sec in anchor_sections:
        by_name[sec.section_name] = sec
        ordered.append(sec)

    for sec in heading_sections:
        if sec.section_name == "other":
            continue
        existing = by_name.get(sec.section_name)
        if existing is None or (len(sec.text) > len(existing.text) and len(existing.text) < 40):
            if existing is not None:
                ordered = [s for s in ordered if s.section_name != sec.section_name]
            by_name[sec.section_name] = sec
            ordered.append(sec)

    return ordered
