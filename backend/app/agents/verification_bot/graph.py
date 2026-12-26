"""
load_draft -> interpret_instruction -> validate_ops -> build_diff

A question from any node ends the run early. Stateless: no checkpointer, one run
per request. The graph has no write access to anything.
"""

from langgraph.graph import END, START, StateGraph

from app.agents.verification_bot import nodes
from app.schemas.verification import BotClarification, BotProposal, BotResponse


def _unless_question(next_node: str):
    def route(state: nodes.BotState) -> str:
        return END if state.get("question") else next_node
    return route


def build_graph(load_draft: nodes.DraftLoader, interpret: nodes.Interpreter):
    graph = StateGraph(nodes.BotState)
    graph.add_node("load_draft", nodes.make_load_draft(load_draft))
    graph.add_node("interpret_instruction", nodes.make_interpret_instruction(interpret))
    graph.add_node("validate_ops", nodes.validate_ops)
    graph.add_node("build_diff", nodes.build_diff)
    graph.add_edge(START, "load_draft")
    graph.add_edge("load_draft", "interpret_instruction")
    graph.add_conditional_edges("interpret_instruction", _unless_question("validate_ops"),
                                ["validate_ops", END])
    graph.add_conditional_edges("validate_ops", _unless_question("build_diff"),
                                ["build_diff", END])
    graph.add_edge("build_diff", END)
    return graph.compile()


async def propose_changes(
    *, instruction: str, revision: int, load_draft: nodes.DraftLoader,
    interpret: nodes.Interpreter,
) -> BotResponse:
    state = await build_graph(load_draft, interpret).ainvoke(
        {"instruction": instruction, "revision": revision})
    if state.get("question"):
        return BotClarification(status="clarification_needed", question=state["question"])
    return BotProposal(status="proposed", operations=state["operations"],
                       changes=state["changes"], based_on_revision=revision)
