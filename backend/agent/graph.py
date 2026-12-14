from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langchain_core.runnables import Runnable
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from agent.prompts import AGENT_SYSTEM_PROMPT

MAX_STORED_TURNS = 6


def add_recent_messages(
    current: list[AnyMessage], updates: list[AnyMessage]
) -> list[AnyMessage]:
    messages = add_messages(current, updates)
    user_turns = [
        index for index, message in enumerate(messages) if isinstance(message, HumanMessage)
    ]
    if len(user_turns) <= MAX_STORED_TURNS:
        return messages
    return messages[user_turns[-MAX_STORED_TURNS] :]


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_recent_messages]


def build_agent(
    tools: list,
    *,
    model_name: str,
    base_url: str,
    api_key: str,
    temperature: float,
    max_tokens: int,
    checkpointer: BaseCheckpointSaver | None,
    agent_model: Runnable | None = None,
):
    if agent_model is None:
        agent_model = ChatOpenAI(
            model=model_name,
            base_url=base_url,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=True,
        ).bind_tools(tools)

    async def call_model(state: AgentState) -> dict:
        response = await agent_model.ainvoke(
            [SystemMessage(content=AGENT_SYSTEM_PROMPT), *state["messages"]]
        )
        return {"messages": [response]}

    graph = StateGraph(AgentState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", ToolNode(tools, handle_tool_errors=False))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=checkpointer)
