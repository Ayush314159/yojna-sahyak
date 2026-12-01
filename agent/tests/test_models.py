"""Unit tests for SchemeMeta, Chunk, Condition, and Rule Pydantic models."""

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from agent.models import Chunk, Condition, ProcessedScheme, Rule, SchemeMeta, Section


def test_scheme_meta_requires_state_when_state_level() -> None:
    central = SchemeMeta(
        scheme_id="pm-kisan",
        name="PM-KISAN",
        url="https://www.myscheme.gov.in/schemes/pm-kisan",
        url_hi="https://www.myscheme.gov.in/hi/schemes/pm-kisan",
        level="central",
        state=None,
    )
    assert central.level == "central"

    with pytest.raises(ValidationError):
        SchemeMeta(
            scheme_id="jmmsy",
            name="JMMSY",
            url="https://www.myscheme.gov.in/schemes/jmmsy",
            level="state",
            state=None,
        )


def test_chunk_and_processed_scheme_models() -> None:
    chunk = Chunk(
        chunk_id="pmuy#eligibility-1",
        scheme_id="pmuy",
        section="eligibility",
        source_url="https://www.myscheme.gov.in/schemes/pmuy",
        state=None,
        lang="en",
        text="Adult woman belonging to a poor household.",
        token_count=8,
    )
    assert chunk.section == "eligibility"

    with pytest.raises(ValidationError):
        Chunk(
            chunk_id="bad_id_without_hash",
            scheme_id="pmuy",
            section="eligibility",
            source_url="https://www.myscheme.gov.in/schemes/pmuy",
            text="hello",
            token_count=1,
        )

    processed = ProcessedScheme(
        scheme_id="pmuy",
        name="PMUY",
        source_url="https://www.myscheme.gov.in/schemes/pmuy",
        level="central",
        fetched_at=datetime.now(UTC),
        sha256="a" * 64,
        sections=[
            Section(section_name="eligibility", title="Eligibility", text="Women >= 18 years."),
            Section(section_name="exclusions", title="Exclusions", text="Existing LPG holders."),
        ],
    )
    assert processed.get_section("exclusions") is not None
    assert processed.get_section("faq") is None


def test_condition_and_rule_validation() -> None:
    rule = Rule(
        scheme_id="pm-kisan",
        level="central",
        requires=[
            Condition(field="occupation", op="eq", value="farmer"),
            Condition(field="owns_cultivable_land", op="eq", value=True),
            Condition(field="age", op="between", value=[18, 80]),
        ],
        excludes=[
            Condition(
                field="annual_family_income_band",
                op="in",
                value=["5l_to_8l", "above_8l"],
            )
        ],
        evidence={"requires[0]": "pm-kisan#eligibility-0"},
        last_verified=date(2026, 11, 30),
        unmapped=["Institutional landholders are excluded."],
    )
    assert len(rule.requires) == 3

    # Reject non-canonical field
    with pytest.raises(ValidationError):
        Condition.model_validate({"field": "aadhaar", "op": "eq", "value": "123"})

    # Reject invalid operator
    with pytest.raises(ValidationError):
        Condition.model_validate({"field": "age", "op": "regex", "value": "18"})

    # Reject inverted between bounds
    with pytest.raises(ValidationError):
        Condition(field="age", op="between", value=[60, 18])

    # Reject between on non-int field
    with pytest.raises(ValidationError):
        Condition(field="gender", op="between", value=[1, 2])

    # Reject empty in list
    with pytest.raises(ValidationError):
        Condition(field="social_category", op="in", value=[])

    # Reject invalid enum value
    with pytest.raises(ValidationError):
        Condition(field="rural_urban", op="eq", value="semi_urban")
