"""What callers may send, and its limits. Shared by the HTTP API and the MCP tools."""

from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Amount = Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]
Weight = Annotated[float, Field(gt=0, le=2_000, allow_inf_nan=False)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Notes = Annotated[str, Field(max_length=10_000)]
Short = Annotated[str, Field(max_length=60)]


class Body(BaseModel):
    """Unknown fields are refused, so that a misspelled one is an error and not silently lost."""

    model_config = ConfigDict(extra="forbid")

    def given(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class Changes(Body):
    """A PATCH. Leaving a field out keeps it; only some fields can be cleared with null."""

    clearable: ClassVar[set[str]] = set()

    @model_validator(mode="after")
    def no_stray_nulls(self) -> "Changes":
        for field in self.model_fields_set:
            if getattr(self, field) is None and field not in self.clearable:
                raise ValueError(f"{field} cannot be null. Leave it out to keep it.")
        return self


class NewEntry(Body):
    name: Name
    calories: Amount
    protein: Amount
    fiber: Amount
    eaten_at: Short | None = None
    diary_date: Short | None = None
    source: Label | None = None
    is_estimate: bool | None = None
    raw_input: Notes | None = None
    request_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    allow_duplicate: bool = False


class EntryChanges(Changes):
    clearable: ClassVar[set[str]] = {"diary_date", "raw_input"}
    name: Name | None = None
    calories: Amount | None = None
    protein: Amount | None = None
    fiber: Amount | None = None
    eaten_at: Short | None = None
    diary_date: Short | None = None
    source: Label | None = None
    is_estimate: bool | None = None
    raw_input: Notes | None = None


class TargetChanges(Changes):
    calories: Amount | None = None
    protein: Amount | None = None
    fiber: Amount | None = None


class Status(Body):
    tracked: bool
    note: Notes | None = None


class NewWeight(Body):
    value: Weight
    unit: Literal["lb", "kg"] | None = None
    measured_at: Short | None = None
    source: Label | None = None


class WeightChanges(Changes):
    value: Weight | None = None
    unit: Literal["lb", "kg"] | None = None
    measured_at: Short | None = None


class Goal(Body):
    target_weight: Weight
    target_date: Short
    start_weight: Weight | None = None
    start_date: Short | None = None
    unit: Literal["lb", "kg"] | None = None


class SettingsChanges(Changes):
    clearable: ClassVar[set[str]] = {"goal"}
    timezone: Short | None = None
    weight_unit: Literal["lb", "kg"] | None = None
    target: TargetChanges | None = None
    goal: Goal | None = None
