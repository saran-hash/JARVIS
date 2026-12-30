from __future__ import annotations

from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from .chat import ChatService
from .memory_retrieval import MemoryRetrievalService


class ChatWorkflowState(TypedDict, total=False):
    query: str
    history: list[tuple[str, str]]
    retrieved_memories: list[dict[str, Any]]
    memory_context: str | None
    retrieval_error: str | None
    reply: str
    tool_names: list[str]


# Checkpoints are retained for the life of the API process and grouped by conversation ID.
_checkpointer = InMemorySaver()


class ChatWorkflow:
    """LangGraph orchestration for memory retrieval followed by tool-enabled response generation."""

    def __init__(self, retrieval: MemoryRetrievalService, chat_service: ChatService):
        self.retrieval = retrieval
        self.chat_service = chat_service
        graph = StateGraph(ChatWorkflowState)
        graph.add_node("retrieve_memory", self.retrieve_memory)
        graph.add_node("generate_reply", self.generate_reply)
        graph.add_edge(START, "retrieve_memory")
        graph.add_edge("retrieve_memory", "generate_reply")
        graph.add_edge("generate_reply", END)
        self.graph = graph.compile(checkpointer=_checkpointer)

    def retrieve_memory(self, state: ChatWorkflowState) -> dict:
        try:
            hits = self.retrieval.search(state["query"], limit=5)
            context = self.retrieval.format_context(hits)
            visible = []
            for hit in hits:
                memory = hit.memory
                visible.append({
                    "memory_id": memory.id,
                    "key": memory.key,
                    "category": memory.category,
                    "content": memory.content,
                    "importance": memory.importance,
                    "confidence": memory.confidence,
                    "relevance_score": hit.relevance_score,
                    "source_conversation_id": memory.source_conversation_id,
                    "source_message_ids": memory.source_message_ids or [],
                })
            return {"retrieved_memories": visible, "memory_context": context, "retrieval_error": None}
        except Exception as exc:
            return {"retrieved_memories": [], "memory_context": None, "retrieval_error": type(exc).__name__}

    def generate_reply(self, state: ChatWorkflowState) -> dict:
        reply = self.chat_service.generate_reply(
            state["history"], memory_context=state.get("memory_context"), tools=None
        )
        return {"reply": reply}

    def run(self, *, conversation_id: str, query: str, history: list[tuple[str, str]],
            tools: list | None = None, on_tool_execution=None) -> ChatWorkflowState:
        # Build a request-scoped graph with the actual tools and audit callback.
        self.graph.update_state(
            {"configurable": {"thread_id": conversation_id}},
            {"query": query, "history": history},
        )
        # Use the same nodes, while passing the per-request tool set into the generation node.
        def generate_with_tools(state: ChatWorkflowState) -> dict:
            reply = self.chat_service.generate_reply(
                state["history"], memory_context=state.get("memory_context"),
                tools=tools, on_tool_execution=on_tool_execution,
            )
            return {"reply": reply}
        request_graph = StateGraph(ChatWorkflowState)
        request_graph.add_node("retrieve_memory", self.retrieve_memory)
        request_graph.add_node("generate_reply", generate_with_tools)
        request_graph.add_edge(START, "retrieve_memory")
        request_graph.add_edge("retrieve_memory", "generate_reply")
        request_graph.add_edge("generate_reply", END)
        compiled = request_graph.compile(checkpointer=_checkpointer)
        return compiled.invoke(
            {"query": query, "history": history},
            {"configurable": {"thread_id": conversation_id}},
        )
