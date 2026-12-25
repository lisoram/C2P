"""
Module 4, Phase F: the constraints chat. F1: the fixed questions, answered by code. F2 (at the
end): a message in the user's words, read by one model call as one fixed question.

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

from app.schemas.process_plan import ChangeToolEdit, Name, ProcessPlanOut, StepKey, ToolCode

# The fixed questions (F1), which the F2 reading may pick from; F5b adds use_tool, asked only
# by the assistant (a tool the user names, or one code picks, for one step).
FixedQuestion = Literal[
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
Question = Literal[FixedQuestion, "use_tool"]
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
    {"avoid_outsourcing", "avoid_waiting", "prefer", "fewer_tools", "use_tool"}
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
    tool_code: ToolCode | None = Field(
        None, description="Required for question 'use_tool': the tool to put on the step"
    )

    @model_validator(mode="after")
    def _fields(self):
        one = ONE_STEP | {"use_tool"}
        if self.question in one and (not self.step_keys or len(self.step_keys) != 1):
            raise ValueError(f"{self.question} needs exactly one step in step_keys")
        if (self.question == "use_tool") != (self.tool_code is not None):
            raise ValueError("give tool_code with question 'use_tool', and only then")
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


WordingStatus = Literal[
    "off", "worded", "checks_failed", "not_read", "model_busy", "model_unavailable"
]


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
    # Phase F3: the model's wording, shown alongside `answer` (never in place of it)
    wording: str | None = Field(
        None,
        description="The answer in the model's plain words, checked against what it was sent "
        "(tool codes, numbers, forbidden words); show it with `answer`, not instead of it",
    )
    wording_status: WordingStatus = Field("off", description="worded, or why there is no wording")
    wording_note: str | None = Field(None, description="Why there is no wording (built by code)")


class ChatAccepted(BaseModel):
    plan: ProcessPlanOut = Field(description="The version the edits were saved in")
    edits_applied: int
    rows: list[ProposalRow] = Field(description="The accepted proposal's rows")
    note: str = Field(description="The note added to each edit-log entry")


# ── Phase F2: reading the user's own words (agreed 25 Dec 2026) ──────────────
# One model call reads the message as one of the fixed questions above, or as "ask back".
# The model never writes an edit, a tool code or a number: the code checks its reading
# against these enums and the plan's step keys, and answers exactly as for the fixed question.
ReadingKind = Literal["question", "unclear_step", "no_such_step", "not_understood"]
MESSAGE_MAX = 300  # as ChatAccept.request_text, which keeps the words in the edit log


class ChatReading(BaseModel):
    """The model's reading of one message (its structured output). Nothing else is read."""

    kind: ReadingKind = Field(
        description="question: the message is one of the fixed questions. unclear_step: it "
        "names a step that could be several of the plan's steps. no_such_step: it names a "
        "step the plan does not have. not_understood: none of the fixed questions"
    )
    question: FixedQuestion | None = Field(
        None, description="The fixed question (kind question; also unclear_step if known)"
    )
    step_keys: list[str] | None = Field(
        None,
        description="kind question: the steps the question is about, if the message names "
        "any. kind unclear_step: every step that could be meant",
    )
    prefer: Preference | None = Field(None, description="question prefer only")
    topic: Topic | None = Field(None, description="question not_answerable only")
    more_requests: bool = Field(
        False,
        description="The message asks more than one thing (the reading is of the first)",
    )


class ChatUnderstand(_Request):
    """A message in the user's own words about one plan version."""

    version: int
    message: str = Field(min_length=1, max_length=MESSAGE_MAX)


class StepChoice(BaseModel):
    step_key: str
    step_no: int
    text: str = Field(description="The step, as the plan names it")


# not_read: the model's reply could not be used; model_busy: rate limited or overloaded (429,
# 503); model_unavailable:
# any other model error, or no reply in time (F3 review, 25 Dec 2026: say which)
ClarifyReason = Literal[
    "unclear_step",
    "no_such_step",
    "not_understood",
    "not_read",
    "model_busy",
    "model_unavailable",
]


class ChatClarification(BaseModel):
    """The message could not be read as one fixed question: ask back. Nothing was asked."""

    reason: ClarifyReason
    text: str = Field(description="Built by code")
    question: FixedQuestion | None = Field(
        None, description="unclear_step: the question, once a step is picked"
    )
    prefer: Preference | None = None
    topic: Topic | None = None
    steps: list[StepChoice] = Field(
        default_factory=list, description="The steps that could be meant (pick one)"
    )
    questions: list[FixedQuestion] = Field(description="The fixed questions to pick from instead")


class ChatUnderstood(BaseModel):
    """What the message was read as (a line built by code) and the fixed question's answer;
    or a clarification. Accepting a proposal is a separate request (chat/accept, with
    request_text = the message)."""

    reading: str | None = Field(None, description='"I read this as: …" (built by code)')
    ask: ChatAsk | None = Field(None, description="The fixed question the message was read as")
    answer: ChatAnswer | None = None
    more_requests: str | None = Field(
        None, description="The message asks more than one thing: only the first is answered"
    )
    clarification: ChatClarification | None = None


# ── Phase F5: the conversational assistant (agreed 25 Dec 2026) ──────────────
# The model holds the conversation but gets every fact from read-only lookups that code runs
# on the plan and the tooling database (app/services/assistant, process_plan/assistant.py).
# Its reply is checked against this message's lookups only; a proposal is built by code and
# accepted through chat/accept, as before.
AssistantStatus = Literal[
    "answered", "checks_failed", "no_answer", "model_busy", "model_unavailable", "not_read"
]


HISTORY_TURNS = 6  # earlier exchanges sent with a message, at most
HISTORY_REPLY_MAX = 1500
HISTORY_CHARS = 3000  # all of them together; the oldest are dropped (by code) beyond it


class ChatTurn(_Request):
    """One earlier exchange: only to work out what the user means, never a source of facts."""

    user: str = Field(min_length=1, max_length=MESSAGE_MAX)
    reply: str = Field("", max_length=HISTORY_REPLY_MAX)


class ChatConverse(_Request):
    """A message in the user's own words about one plan version."""

    version: int
    message: str = Field(min_length=1, max_length=MESSAGE_MAX)
    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=HISTORY_TURNS,
        description="The earlier exchanges, oldest first (the page's own; the server keeps "
        f"none). Only to work out what the message means. Over {HISTORY_CHARS} characters "
        "together, the oldest are left out",
    )


class ChatConversed(BaseModel):
    """The assistant's checked reply, or why there is none (with the facts it looked up)."""

    reply: str | None = Field(
        None, description="The model's reply, checked against this message's lookups"
    )
    status: AssistantStatus
    note: str | None = Field(None, description="Why there is no reply (built by code)")
    looked_up: list[str] = Field(
        default_factory=list, description='What was looked up, for the screen: "step 80"'
    )
    facts: list[str] = Field(
        default_factory=list, description="Every fact the lookups returned (Show details)"
    )
    short: list[str] = Field(
        default_factory=list,
        description="When there is no reply: a short form of the facts, built by code",
    )
    code_lines: list[str] = Field(
        default_factory=list,
        description="Written by code, shown under the reply as they are: a proposal's change "
        "('Proposed: change step 80 from … to …') or a complete list (every review item)",
    )
    ask: ChatAsk | None = Field(
        None, description="The question whose proposal is shown: accept it with chat/accept"
    )
    answer: ChatAnswer | None = Field(None, description="That question's answer, with the proposal")
