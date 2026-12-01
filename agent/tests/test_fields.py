"""Unit tests for canonical profile fields and UserProfile validation."""

import pytest
from pydantic import ValidationError

from agent.rules.fields import (
    CANONICAL_FIELDS,
    UserProfile,
    get_field_spec,
    is_canonical_field,
)


def test_canonical_fields_complete_and_typed() -> None:
    expected = {
        "age",
        "gender",
        "state",
        "district",
        "rural_urban",
        "occupation",
        "annual_family_income_band",
        "social_category",
        "disability",
        "disability_percentage_band",
        "ration_card_type",
        "owns_cultivable_land",
        "student_status",
        "student_level",
        "marital_status",
        "num_children",
    }
    assert set(CANONICAL_FIELDS.keys()) == expected
    for name in expected:
        assert is_canonical_field(name)
        spec = get_field_spec(name)
        assert spec.question_template_key == f"ask_{name}"


def test_non_canonical_pii_fields_rejected() -> None:
    for bad_name in ("aadhaar_number", "bank_account", "pan_card", "phone"):
        assert not is_canonical_field(bad_name)

    with pytest.raises(ValidationError):
        UserProfile.model_validate({"aadhaar_number": "1234-5678-9012"})


def test_user_profile_validation_and_yes_no_flags() -> None:
    profile = UserProfile(
        age=35,
        gender="female",
        state="Jharkhand",
        occupation="farmer",
        owns_cultivable_land=True,
    )
    assert profile.age == 35
    assert profile.owns_cultivable_land is True
    assert get_field_spec("owns_cultivable_land").is_yes_no is True
    assert get_field_spec("disability").is_yes_no is True
    assert get_field_spec("student_status").is_yes_no is True
    assert get_field_spec("age").is_yes_no is False

    with pytest.raises(ValidationError):
        UserProfile(age=-1)

    with pytest.raises(ValidationError):
        UserProfile.model_validate({"gender": "unknown_value"})
