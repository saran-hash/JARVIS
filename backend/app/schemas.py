from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
class MessageCreate(BaseModel):
    role: Literal["user", "assistant", "tool"] = "user"
    content: str = Field(min_length=1, max_length=100_000)
    metadata: dict | None = None
class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; conversation_id: str; role: str; content: str; sequence_number: int
    metadata: dict | None = Field(validation_alias="metadata_json")
    created_at: datetime
class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; title: str | None; status: str; created_at: datetime; updated_at: datetime
class ConversationDetail(ConversationRead): messages: list[MessageRead]
class HealthRead(BaseModel): status: str; database: str
class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=20_000)
class ChatResponse(BaseModel):
    conversation_id: str; user_message_id: str; assistant_message_id: str; reply: str
class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; key: str; category: str; content: str; importance: int; confidence: float
    status: str; source_conversation_id: str | None; source_message_ids: list[str]
    created_at: datetime; updated_at: datetime
class MemorySearchResult(BaseModel):
    memory_id: str; key: str; category: str; content: str; importance: int; confidence: float; relevance_score: float
class MemoryUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=5_000)
    importance: int | None = Field(default=None, ge=1, le=5)
class ToolExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; conversation_id: str | None; tool_name: str; status: str
    duration_ms: float; error_message: str | None; created_at: datetime
