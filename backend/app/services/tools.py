import ast
import operator
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from langchain_core.tools import StructuredTool
from sqlalchemy.orm import Session

from ..repositories import ConversationRepository
from .memory_retrieval import MemoryRetrievalService, RetrievedMemory

_ALLOWED = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow, ast.UAdd: operator.pos, ast.USub: operator.neg,
}


def _safe_calculate(expression: str) -> float | int:
    if len(expression) > 200:
        raise ValueError("Expression is too long.")
    tree = ast.parse(expression, mode="eval")

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise ValueError("Exponent is too large.")
            result = _ALLOWED[type(node.op)](left, right)
            if not isinstance(result, (int, float)) or abs(result) > 10**15:
                raise ValueError("Result is too large.")
            return result
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED:
            return _ALLOWED[type(node.op)](visit(node.operand))
        raise ValueError("Only basic arithmetic expressions are allowed.")

    return visit(tree)


def build_jarvis_tools(
    db: Session,
    memory_retrieval: MemoryRetrievalService,
    on_memory_retrieval: Callable[[list[RetrievedMemory]], None] | None = None,
) -> list[StructuredTool]:
    def calculate(expression: str) -> str:
        """Evaluate a basic arithmetic expression. Use this for calculations."""
        return str(_safe_calculate(expression))

    def search_personal_memory(query: str) -> str:
        """Search the owner's saved long-term memories for relevant facts."""
        results = memory_retrieval.search(query, limit=5)
        if on_memory_retrieval:
            on_memory_retrieval(results)
        return "\n".join(
            f"- {item.memory.content} (relevance {item.relevance_score:.3f})"
            for item in results
        ) if results else "No matching saved memories were found."

    def search_conversations(query: str) -> str:
        """Search retained conversation messages for a phrase or keyword."""
        if len(query.strip()) < 2:
            return "Please provide at least two characters to search."
        results = ConversationRepository(db).search_messages(query.strip(), limit=5)
        return "\n".join(
            f"[{item.created_at.isoformat()} | {item.role}] {item.content[:700]}"
            for item in results
        ) if results else "No matching conversation messages were found."

    def get_current_datetime() -> str:
        """Get the current date and time in India Standard Time."""
        return datetime.now(ZoneInfo("Asia/Kolkata")).strftime(
            "%A, %d %B %Y, %I:%M:%S %p %Z"
        )

    return [
        StructuredTool.from_function(calculate, name="calculator", description=calculate.__doc__),
        StructuredTool.from_function(
            search_personal_memory, name="search_personal_memory",
            description=search_personal_memory.__doc__,
        ),
        StructuredTool.from_function(
            search_conversations, name="search_conversations",
            description=search_conversations.__doc__,
        ),
        StructuredTool.from_function(
            get_current_datetime, name="get_current_datetime",
            description=get_current_datetime.__doc__,
        ),
    ]
