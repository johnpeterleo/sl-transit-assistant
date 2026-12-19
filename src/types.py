# src/types.py
from dataclasses import dataclass, field


@dataclass
class Chunk:
    id: str                  # "<document file stem>#<n>", e.g. "forseningsersattning#2"
    title: str
    text: str                # title prefix included
    url: str
    language: str            # "sv" or "en"
    pages: list[int] = field(default_factory=list)


@dataclass
class Source:
    label: str               # "S1", "S2", ...
    title: str
    url: str


@dataclass
class ToolResult:
    text: str                # short text the LLM reads, [S1] labels included
    sources: list[Source] = field(default_factory=list)
    error: bool = False


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class AssistantTurn:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class AgentResult:
    answer: str
    sources: list[Source]
    trace: list[dict]
