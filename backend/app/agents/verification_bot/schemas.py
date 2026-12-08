"""
Gemini's structured output for the verification bot (used as response_schema).

The model names a target by section, item id and field. It never writes a JSON
Patch path or a list index: convert.py works those out from the draft.
"""

from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr

from app.schemas.extraction import LIST_SECTIONS

ValueKind = Literal["number", "string", "boolean", "null", "json"]


class BotOperation(BaseModel):
    # No extra="forbid" and no Any-typed field: Gemini's response_schema allows
    # neither, so the value has one typed slot per kind.
    op: Literal["add", "replace", "remove"]
    section: Literal[LIST_SECTIONS]
    item_id: str | None = Field(
        default=None, description="The item's item_id from the draft. Leave out to add a new item."
    )
    field: str | None = Field(
        default=None,
        description="The field to change or remove. Leave out to add or remove a whole item.",
    )
    value_kind: ValueKind | None = Field(default=None, description="Which value slot is used")
    number_value: float | None = None
    string_value: str | None = None
    bool_value: bool | None = None
    json_value: str | None = Field(
        default=None, description="JSON text, for lists and for a whole new item"
    )


class BotInterpretation(BaseModel):
    status: Literal["proposed", "clarification_needed"]
    question: str | None = Field(default=None, description="clarification_needed only")
    operations: list[BotOperation] = Field(default_factory=list)

    # The model's reply as received, for logging. Private: not part of the schema.
    _raw_output: str | None = PrivateAttr(default=None)

    @property
    def raw_output(self) -> str:
        return self._raw_output if self._raw_output is not None else self.model_dump_json()

    def with_raw_output(self, text: str | None) -> "BotInterpretation":
        self._raw_output = text
        return self
