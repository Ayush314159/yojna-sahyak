"""Pydantic models for deterministic scheme eligibility rules."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from agent.models.scheme import SchemeLevel
from agent.rules.fields import CANONICAL_FIELDS, CanonicalFieldName

Operator = Literal["eq", "ne", "in", "not_in", "lt", "lte", "gt", "gte", "between"]
ScalarValue = str | int | float | bool
ConditionValue = ScalarValue | list[ScalarValue]


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Condition(BaseModel):
    """A single atomic predicate over a canonical profile field."""

    field: CanonicalFieldName
    op: Operator
    value: ConditionValue

    @model_validator(mode="after")
    def _validate_operator_and_value(self) -> "Condition":
        spec = CANONICAL_FIELDS[self.field]

        if self.op == "between":
            if not isinstance(self.value, list) or len(self.value) != 2:
                raise ValueError("between operator requires a 2-element [min, max] list")
            low, high = self.value
            if not (_is_number(low) and _is_number(high)):
                raise ValueError("between bounds must be numeric (not bool)")
            if float(low) > float(high):
                raise ValueError("between lower bound must be <= upper bound")
            if spec.field_type != "int":
                raise ValueError(f"between operator is invalid for {spec.field_type} field")
            return self

        if self.op in ("in", "not_in"):
            if not isinstance(self.value, list) or len(self.value) == 0:
                raise ValueError(f"{self.op} operator requires a non-empty list")
            for item in self.value:
                self._validate_scalar_against_field(item)
            return self

        if isinstance(self.value, list):
            raise ValueError(f"{self.op} operator requires a scalar value, not a list")

        if self.op in ("lt", "lte", "gt", "gte"):
            if spec.field_type != "int" or not _is_number(self.value):
                raise ValueError(f"{self.op} requires a numeric value on an integer field")
            return self

        self._validate_scalar_against_field(self.value)
        return self

    def _validate_scalar_against_field(self, item: ScalarValue) -> None:
        spec = CANONICAL_FIELDS[self.field]
        if spec.field_type == "bool":
            if not isinstance(item, bool):
                raise ValueError(f"Field '{self.field}' requires a boolean value")
        elif spec.field_type == "int":
            if not _is_number(item):
                raise ValueError(f"Field '{self.field}' requires a numeric value")
        elif spec.field_type == "enum":
            if not isinstance(item, str) or item not in spec.allowed_values:
                raise ValueError(
                    f"Value {item!r} is not allowed for field '{self.field}'; "
                    f"allowed={spec.allowed_values}"
                )
        elif spec.field_type == "string" and (not isinstance(item, str) or not item.strip()):
            raise ValueError(f"Field '{self.field}' requires a non-empty string")


class Rule(BaseModel):
    """Deterministic eligibility rule specification for a single scheme."""

    scheme_id: str = Field(pattern=r"^[a-z0-9-]+$")
    level: SchemeLevel
    requires: list[Condition] = Field(default_factory=list)
    excludes: list[Condition] = Field(default_factory=list)
    evidence: dict[str, str] = Field(default_factory=dict)
    last_verified: date | None = None
    unmapped: list[str] = Field(default_factory=list)
