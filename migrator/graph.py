"""LangGraph wiring for the migration loop."""

from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from migrator.nodes import (
    analyze,
    approve,
    load_file,
    plan,
    repair,
    report,
    retrieve,
    route_after_approve,
    route_after_load,
    route_after_plan,
    route_after_validate,
    translate,
    validate,
)
from migrator.state import MigrationState


def build_graph(checkpointer=None):
    builder = StateGraph(MigrationState)
    builder.add_node("plan", plan)
    builder.add_node("load_file", load_file)
    builder.add_node("analyze", analyze)
    builder.add_node("retrieve", retrieve)
    builder.add_node("translate", translate)
    builder.add_node("validate", validate)
    builder.add_node("repair", repair)
    builder.add_node("approve", approve)
    builder.add_node("report", report)

    builder.add_edge(START, "plan")
    builder.add_conditional_edges("plan", route_after_plan, {"load_file": "load_file"})
    builder.add_conditional_edges(
        "load_file",
        route_after_load,
        {"analyze": "analyze", "report": "report"},
    )
    builder.add_edge("analyze", "retrieve")
    builder.add_edge("retrieve", "translate")
    builder.add_edge("translate", "validate")
    builder.add_conditional_edges(
        "validate",
        route_after_validate,
        {"repair": "repair", "approve": "approve"},
    )
    builder.add_edge("repair", "validate")
    builder.add_conditional_edges(
        "approve",
        route_after_approve,
        {"validate": "validate", "load_file": "load_file"},
    )
    builder.add_edge("report", END)

    saver = checkpointer if checkpointer is not None else InMemorySaver()
    return builder.compile(checkpointer=saver)
