from langgraph.checkpoint.memory import MemorySaver

conversation_memory = MemorySaver()


def session_config(session_id: str) -> dict:
    return {"configurable": {"thread_id": session_id}}
