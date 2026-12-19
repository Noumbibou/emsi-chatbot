from typing import Annotated, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
)
from langchain_openai import ChatOpenAI
from langchain_core.runnables import Runnable, RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from agent.prompts import AGENT_SYSTEM_PROMPT

MAX_STORED_TURNS = 6
MAX_TOOL_ROUNDS = 3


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
    tool_rounds: int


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
        final_model = ChatOpenAI(
            model=model_name,
            base_url=base_url,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=True,
            stream_usage=True,
        )
        agent_model = final_model.bind_tools(tools)
    else:
        final_model = agent_model

    async def call_model(state: AgentState) -> dict:
        response = await agent_model.ainvoke(
            [SystemMessage(content=AGENT_SYSTEM_PROMPT), *state["messages"]]
        )
        return {"messages": [response]}

    tool_node = ToolNode(tools, handle_tool_errors=False)

    async def call_tools(state: AgentState, config: RunnableConfig) -> dict:
        result = await tool_node.ainvoke(
            {"messages": [state["messages"][-1]]}, config=config
        )
        return {
            "messages": result["messages"],
            "tool_rounds": state.get("tool_rounds", 0) + 1,
        }

    def route_after_agent(state: AgentState) -> str:
        last_message = state["messages"][-1]
        if not isinstance(last_message, AIMessage) or not last_message.tool_calls:
            return END
        if state.get("tool_rounds", 0) >= MAX_TOOL_ROUNDS:
            return "finalize"
        return "tools"

    async def finalize(state: AgentState) -> dict:
        messages = state["messages"]
        updates = []
        if messages and isinstance(messages[-1], AIMessage) and messages[-1].tool_calls:
            updates.append(RemoveMessage(id=messages[-1].id))
            messages = messages[:-1]

        response = await final_model.ainvoke(
            [
                SystemMessage(
                    content=(
                        AGENT_SYSTEM_PROMPT
                        + "\n\nLe budget d'appels aux outils est atteint. "
                        "Rédige maintenant une réponse finale à partir des "
                        "résultats déjà présents dans la conversation. N'appelle "
                        "pas d'outil et n'invente aucune information."
                    )
                ),
                *messages,
            ]
        )
        if (
            not isinstance(response, AIMessage)
            or response.tool_calls
            or not response.content
        ):
            response = AIMessage(
                content=(
                    "J’ai terminé les recherches disponibles, mais je n’ai pas pu "
                    "produire une synthèse fiable. Pouvez-vous préciser votre demande ?"
                )
            )
        updates.append(response)
        return {"messages": updates}

    graph = StateGraph(AgentState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", call_tools)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "finalize": "finalize", END: END},
    )
    graph.add_edge("tools", "agent")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)
