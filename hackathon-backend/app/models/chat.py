"""Request/response models for the AI chat endpoint."""

from pydantic import BaseModel, Field


class AIChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    history: list[dict[str, str]] = Field(default_factory=list)


class ChatCitation(BaseModel):
    source: str = ""
    id: str = ""
    label: str = ""
    route: str = ""


class ChatHandoff(BaseModel):
    reason: str = ""
    route: str = ""
    route_label: str = ""
    owners: list[str] = Field(default_factory=list)
    context_summary: str = ""


class AIChatResponse(BaseModel):
    answer: str
    model: str
    intent: str = ""
    fallback_tier: str = "none"
    citations: list[ChatCitation] = Field(default_factory=list)
    followups: list[str] = Field(default_factory=list)
    handoff: ChatHandoff | None = None
