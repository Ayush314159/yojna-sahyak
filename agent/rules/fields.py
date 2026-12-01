"""Canonical user profile fields allowed in rules, extraction, and question planning."""

from dataclasses import dataclass
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

CanonicalFieldName = Literal[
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
]

FieldType = Literal["int", "bool", "enum", "string"]

GenderValue = Literal["male", "female", "transgender", "other"]
RuralUrbanValue = Literal["rural", "urban"]
OccupationValue = Literal[
    "farmer",
    "agricultural_labourer",
    "daily_wage_worker",
    "self_employed",
    "salaried",
    "unemployed",
    "student",
    "homemaker",
    "artisan",
    "fisher",
    "street_vendor",
    "other",
]
IncomeBandValue = Literal[
    "below_1l",
    "1l_to_2_5l",
    "2_5l_to_5l",
    "5l_to_8l",
    "above_8l",
]
SocialCategoryValue = Literal["general", "obc", "sc", "st", "ews", "minority"]
DisabilityPercentageBandValue = Literal["none", "below_40", "40_to_79", "80_and_above"]
RationCardTypeValue = Literal["none", "apl", "bpl", "aay", "phh"]
StudentLevelValue = Literal[
    "none",
    "school_primary",
    "school_secondary",
    "higher_secondary",
    "iti_diploma",
    "undergraduate",
    "postgraduate",
    "phd",
]
MaritalStatusValue = Literal["single", "married", "widowed", "divorced", "separated"]


@dataclass(frozen=True)
class FieldSpec:
    """Metadata describing a canonical profile field."""

    name: CanonicalFieldName
    field_type: FieldType
    question_template_key: str
    description: str
    allowed_values: tuple[str, ...] = ()
    min_value: int | None = None
    max_value: int | None = None
    is_yes_no: bool = False


CANONICAL_FIELDS: dict[CanonicalFieldName, FieldSpec] = {
    "age": FieldSpec(
        name="age",
        field_type="int",
        question_template_key="ask_age",
        description="Applicant age in completed years.",
        min_value=0,
        max_value=120,
    ),
    "gender": FieldSpec(
        name="gender",
        field_type="enum",
        question_template_key="ask_gender",
        description="Applicant gender.",
        allowed_values=get_args(GenderValue),
    ),
    "state": FieldSpec(
        name="state",
        field_type="string",
        question_template_key="ask_state",
        description="State or Union Territory of residence.",
    ),
    "district": FieldSpec(
        name="district",
        field_type="string",
        question_template_key="ask_district",
        description="District of residence.",
    ),
    "rural_urban": FieldSpec(
        name="rural_urban",
        field_type="enum",
        question_template_key="ask_rural_urban",
        description="Whether the applicant resides in a rural or urban area.",
        allowed_values=get_args(RuralUrbanValue),
    ),
    "occupation": FieldSpec(
        name="occupation",
        field_type="enum",
        question_template_key="ask_occupation",
        description="Primary occupation category.",
        allowed_values=get_args(OccupationValue),
    ),
    "annual_family_income_band": FieldSpec(
        name="annual_family_income_band",
        field_type="enum",
        question_template_key="ask_annual_family_income_band",
        description="Annual household income band in INR.",
        allowed_values=get_args(IncomeBandValue),
    ),
    "social_category": FieldSpec(
        name="social_category",
        field_type="enum",
        question_template_key="ask_social_category",
        description="Official social category.",
        allowed_values=get_args(SocialCategoryValue),
    ),
    "disability": FieldSpec(
        name="disability",
        field_type="bool",
        question_template_key="ask_disability",
        description="Whether the applicant has a benchmark or certified disability.",
        is_yes_no=True,
    ),
    "disability_percentage_band": FieldSpec(
        name="disability_percentage_band",
        field_type="enum",
        question_template_key="ask_disability_percentage_band",
        description="Certified disability percentage band.",
        allowed_values=get_args(DisabilityPercentageBandValue),
    ),
    "ration_card_type": FieldSpec(
        name="ration_card_type",
        field_type="enum",
        question_template_key="ask_ration_card_type",
        description="Household ration card category.",
        allowed_values=get_args(RationCardTypeValue),
    ),
    "owns_cultivable_land": FieldSpec(
        name="owns_cultivable_land",
        field_type="bool",
        question_template_key="ask_owns_cultivable_land",
        description="Whether the applicant or family owns cultivable agricultural land.",
        is_yes_no=True,
    ),
    "student_status": FieldSpec(
        name="student_status",
        field_type="bool",
        question_template_key="ask_student_status",
        description="Whether the applicant is currently enrolled as a student.",
        is_yes_no=True,
    ),
    "student_level": FieldSpec(
        name="student_level",
        field_type="enum",
        question_template_key="ask_student_level",
        description="Current education level if enrolled as a student.",
        allowed_values=get_args(StudentLevelValue),
    ),
    "marital_status": FieldSpec(
        name="marital_status",
        field_type="enum",
        question_template_key="ask_marital_status",
        description="Marital status.",
        allowed_values=get_args(MaritalStatusValue),
    ),
    "num_children": FieldSpec(
        name="num_children",
        field_type="int",
        question_template_key="ask_num_children",
        description="Number of living children.",
        min_value=0,
        max_value=20,
    ),
}


def is_canonical_field(name: str) -> bool:
    """Return True if name is one of the registered canonical profile fields."""
    return name in CANONICAL_FIELDS


def get_field_spec(name: str) -> FieldSpec:
    """Return the FieldSpec for a canonical field, raising KeyError otherwise."""
    return CANONICAL_FIELDS[name]  # type: ignore[index]


class UserProfile(BaseModel):
    """Canonical user profile; extra/PII fields are strictly forbidden."""

    model_config = ConfigDict(extra="forbid")

    age: int | None = Field(default=None, ge=0, le=120)
    gender: GenderValue | None = None
    state: str | None = Field(default=None, min_length=1, max_length=80)
    district: str | None = Field(default=None, min_length=1, max_length=80)
    rural_urban: RuralUrbanValue | None = None
    occupation: OccupationValue | None = None
    annual_family_income_band: IncomeBandValue | None = None
    social_category: SocialCategoryValue | None = None
    disability: bool | None = None
    disability_percentage_band: DisabilityPercentageBandValue | None = None
    ration_card_type: RationCardTypeValue | None = None
    owns_cultivable_land: bool | None = None
    student_status: bool | None = None
    student_level: StudentLevelValue | None = None
    marital_status: MaritalStatusValue | None = None
    num_children: int | None = Field(default=None, ge=0, le=20)
