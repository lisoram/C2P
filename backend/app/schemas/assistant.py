"""
The drawing assistant: POST /api/v1/drawings/{id}/verification/assistant and
.../part-model/assistant.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.verification import PatchOperation

MESSAGE_MAX = 2000
HISTORY_TURNS = 6  # earlier exchanges sent with a message, at most
HISTORY_REPLY_MAX = 1500
HISTORY_CHARS = 6000  # all of them together; the oldest are dropped (by code) beyond it

AssistantStatus = Literal[
    "answered", "checks_failed", "no_answer", "model_busy", "model_unavailable", "not_read"
]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AssistantTurn(_Request):
    """One earlier exchange: only to work out what the user means, never a source of facts."""

    user: str = Field(min_length=1, max_length=MESSAGE_MAX)
    reply: str = Field("", max_length=HISTORY_REPLY_MAX)


class AssistantRequest(_Request):
    message: str = Field(min_length=1, max_length=MESSAGE_MAX)
    revision: int = Field(description="The revision of the draft on screen")
    history: list[AssistantTurn] = Field(default_factory=list, max_length=HISTORY_TURNS)


class ProposedChange(BaseModel):
    """One change in words, as the screen shows it."""

    label: str = Field(description='e.g. "d1 \u00b7 value"')
    before: str | None = Field(None, description="null: there was nothing")
    after: str | None = Field(None, description="null: removed")
    key: str | None = Field(None, description='The row it changes: "dimensions/0"')


class Proposal(BaseModel):
    """Not saved. Accept sends `operations` to PATCH .../verification at `based_on_revision`."""

    operations: list[PatchOperation]
    changes: list[ProposedChange]
    based_on_revision: int


class AssistantReply(BaseModel):
    status: AssistantStatus
    reply: str | None = Field(None, description="Checked against this message's lookups")
    note: str | None = Field(None, description="Why there is no reply (built by code)")
    looked_up: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list, description="Every fact the lookups returned")
    short: list[str] = Field(default_factory=list, description="Shown when there is no reply")
    code_lines: list[str] = Field(default_factory=list, description="About a proposal, by code")
    proposal: Proposal | None = None


class PartAssistantRequest(AssistantRequest):
    version: int = Field(description="The part model version on screen")


class PartProposal(Proposal):
    """Not saved. Accept sends `operations` to PATCH .../part-model, or, when
    `suggested_stock_allowance` is set, asks .../part-model/stock-suggestion for that stock;
    both with `based_on_revision` and `version`."""

    version: int
    suggested_stock_allowance: float | None = None


class PartAssistantReply(AssistantReply):
    proposal: PartProposal | None = None
    warning: str | None = Field(None, description="Hand edits a new version would lose (by code)")
