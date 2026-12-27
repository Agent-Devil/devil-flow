"""The program of agent.work in its room: LangGraph leads the job from one step to the next.

Every step is done on our side (agent_graph.py), which knows what is due and refuses anything else. So LangGraph and the
packages it brings see no key, no database, no network, and not a word of what was said.
"""
from typing import TypedDict


class State(TypedDict):
    next: str  # think, look, propose or end


def main(door, task):
    from langgraph.graph import END, StateGraph

    def way(s: State) -> str:
        return END if s["next"] == "end" else s["next"]

    def step(name: str):
        return lambda s: {"next": door.step(name)}

    graph = StateGraph(State)
    graph.set_conditional_entry_point(way)
    for name in ("think", "look", "propose"):
        graph.add_node(name, step(name))
        graph.add_conditional_edges(name, way)
    graph.compile().invoke({"next": task["next"]}, {"recursion_limit": 10_000})
