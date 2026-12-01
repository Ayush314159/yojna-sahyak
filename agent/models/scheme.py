"""Pydantic models for scheme metadata, raw crawls, parsed sections, and chunks."""

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, Field, field_validator, model_validator

SchemeLevel = Literal["central", "state"]
DocType = Literal["html", "pdf"]
SectionName = Literal[
    "details",
    "benefits",
    "eligibility",
    "exclusions",
    "application_process",
    "documents",
    "faq",
    "other",
]


class SchemeMeta(BaseModel):
    """Seed configuration entry for a single government scheme."""

    scheme_id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    url: AnyHttpUrl
    url_hi: AnyHttpUrl | None = None
    level: SchemeLevel
    state: str | None = None
    lang: str = Field(default="en", min_length=2, max_length=8)
    doc_type: DocType = "html"

    @model_validator(mode="after")
    def _validate_state_for_level(self) -> "SchemeMeta":
        if self.level == "state" and (self.state is None or not self.state.strip()):
            raise ValueError("state must be provided when level == 'state'")
        return self


class RawDocument(BaseModel):
    """Metadata and local file pointer for a crawled raw HTML or PDF artifact."""

    scheme_id: str = Field(pattern=r"^[a-z0-9-]+$")
    url: str = Field(min_length=1)
    doc_type: DocType
    content_path: Path
    fetched_at: datetime
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status_code: int = Field(default=200, ge=100, le=599)
    lang: str = Field(default="en", min_length=2, max_length=8)


class SchemeReference(BaseModel):
    """Official external link extracted from a scheme's Sources and References."""

    title: str = Field(min_length=1)
    url: str = Field(min_length=1)


class Section(BaseModel):
    """A parsed semantic section extracted from a scheme document."""

    section_name: SectionName
    title: str = Field(min_length=1)
    source_url: str = ""
    text: str
    items: list[str] = Field(default_factory=list)


class ProcessedScheme(BaseModel):
    """Structured representation of a parsed scheme saved to data/processed/."""

    scheme_id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    url_hi: str | None = None
    level: SchemeLevel
    state: str | None = None
    lang: str = Field(default="en", min_length=2, max_length=8)
    fetched_at: datetime
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sections: list[Section] = Field(default_factory=list)
    references: list[SchemeReference] = Field(default_factory=list)
    needs_ocr: bool = False
    ocr_reason: str | None = None

    def get_section(self, name: SectionName) -> Section | None:
        """Return the first section matching the given canonical section name."""
        for section in self.sections:
            if section.section_name == name:
                return section
        return None


class Chunk(BaseModel):
    """A retrievable text chunk linked to its source scheme, section, and URL."""

    chunk_id: str = Field(pattern=r"^[a-z0-9-]+#[a-z_]+-\d+$")
    scheme_id: str = Field(pattern=r"^[a-z0-9-]+$")
    section: SectionName
    source_url: str = Field(min_length=1)
    state: str | None = None
    lang: str = Field(default="en", min_length=2, max_length=8)
    text: str = Field(min_length=1)
    token_count: int = Field(ge=0)

    @field_validator("chunk_id")
    @classmethod
    def _validate_chunk_id_matches_scheme(cls, value: str) -> str:
        if "#" not in value:
            raise ValueError("chunk_id must contain '#' separator")
        return value
