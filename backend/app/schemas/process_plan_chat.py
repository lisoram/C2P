"""
Module 4, Phase F1: the constraints chat with fixed questions (no AI model yet).

Agreed 25 Dec 2026 (decisions 1-8 and the two additions):
- the rules and the tooling database decide; every answer, fact and proposal here is built
  by code from the plan and database queries. No cost, machining time, speed or feed is ever
  given: there is no such data;
- a proposal only ever holds change_tool edits to catalogue tools that Phase B's search finds
  for the step; its table (step, old tool, new tool, status, warnings) is built by code from
  a dry run of the same edits through the plan's edit machinery;
- accepting applies every edit of the proposal or none (one PATCH, expected_revision); an
  approved plan is never changed: accepting creates the next draft version. Each edit-log
  entry gets the note "from chat: <request>".
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.process_plan import ChangeToolEdit, Name, ProcessPlanOut, StepKey

Question = Literal[
    "explain_step",
    "explain_method",
    "avoid_outsourcing",
    "avoid_waiting",
    "prefer",
    "fewer_tools",
    "faster",
    "cheaper",
    "not_answerable",
]
Preference = Literal["generic", "vendor", "carbide", "coated", "first_choice"]
Topic = Literal[
    "cost",
    "tool_life",
    "machining_time",
    "speed_feed",
    "machine",
    "tool_not_in_db",
    "part_model",
    "approval",
]
PROPOSING: frozenset[str] = frozenset(
    {"avoid_outsourcing", "avoid_waiting", "prefer", "fewer_tools"}
)
ONE_STEP: frozenset[str] = frozenset({"explain_step", "explain_method"})


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatAsk(_Request):
    """One fixed question about one plan version."""

    version: int
    question: Question
    step_keys: list[StepKey] | None = Field(
        None,
        max_length=100,
        description="explain_step / explain_method: exactly one step. The questions that "
        "propose changes: only these steps (default: every step)",
    )
    prefer: Preference | None = Field(None, description="Required for question 'prefer'")
    topic: Topic | None = Field(None, description="Required for question 'not_answerable'")

    @model_validator(mode="after")
    def _fields(self):
        if self.question in ONE_STEP and (not self.step_keys or len(self.step_keys) != 1):
            raise ValueError(f"{self.question} needs exactly one step in step_keys")
        if (self.question == "prefer") != (self.prefer is not None):
            raise ValueError("give prefer with question 'prefer', and only then")
        if (self.question == "not_answerable") != (self.topic is not None):
            raise ValueError("give topic with question 'not_answerable', and only then")
        if self.step_keys is not None and self.question not in ONE_STEP | PROPOSING:
            raise ValueError(f"{self.question} takes no step_keys")
        return self


class ChatAccept(ChatAsk):
    """Accept the proposal the same question gave. The server builds it again and refuses
    (409 PROPOSAL_CHANGED) when it is no longer the one shown (proposal_id)."""

    expected_revision: int
    proposal_id: str = Field(min_length=1, max_length=64)
    edited_by: Name | None = None
    request_text: str | None = Field(
        None,
        max_length=300,
        description="The user's request in their words, for the edit-log note; default: the "
        "question's label",
    )


class ProposalRow(BaseModel):
    """One step of a proposal, built by code from a dry run of the edits."""

    step_no: int
    step_key: str
    operation_name: str
    feature_label: str | None = None
    old_tool: str | None = Field(None, description="Tool code now on the step")
    old_tool_name: str | None = None
    old_partner: str | None = None
    old_status: str | None = Field(
        None, description="The step's status now in the shop (live), as the plan would read it"
    )
    new_tool: str
    new_tool_name: str
    new_partner: str | None = None
    new_status: str = Field(description="The status the step gets when the proposal is accepted")
    warnings: list[str] = Field(
        default_factory=list,
        description="Every warning the edit raises when accepted (the hand-picked tool check "
        "and new risky-edit warnings)",
    )


class ChatProposal(BaseModel):
    proposal_id: str = Field(description="Hash of the plan revision, the question and the rows")
    version: int = Field(description="The version the proposal is for")
    revision: int
    creates_version: int | None = Field(
        None,
        description="The version is approved: accepting creates this new draft version and "
        "leaves the approved one unchanged",
    )
    rows: list[ProposalRow]
    edits: list[ChangeToolEdit] = Field(description="Applied together or not at all")
    distinct_tools_before: int | None = None
    distinct_tools_after: int | None = None


class StepNote(BaseModel):
    """A step the question is about that no proposal changes, and why."""

    step_no: int
    step_key: str
    text: str


class ChatAnswer(BaseModel):
    question: Question
    version: int
    revision: int
    plan_status: str
    answer: list[str] = Field(description="The answer in plain words (code templates)")
    facts: list[str] = Field(
        default_factory=list,
        description="The facts the answer is built from, from the plan and the database",
    )
    cannot_answer: list[str] = Field(
        default_factory=list, description="What the chat cannot answer, and why"
    )
    step_notes: list[StepNote] = Field(default_factory=list)
    proposal: ChatProposal | None = None
    suggested_questions: list[Question] = Field(default_factory=list)


class ChatAccepted(BaseModel):
    plan: ProcessPlanOut = Field(description="The version the edits were saved in")
    edits_applied: int
    rows: list[ProposalRow] = Field(description="The accepted proposal's rows")
    note: str = Field(description="The note added to each edit-log entry")
