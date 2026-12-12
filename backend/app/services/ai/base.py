"""AI provider abstraction. Providers return structured, unverified suggestions; tests decide truth."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .context import IssueContext


class ProviderError(RuntimeError):
    """Raised when a provider cannot produce a usable result.

    unavailable=True means the AI service itself could not be used (no credit, bad key, rate limit, outage),
    as opposed to the AI answering with something unusable.
    """

    def __init__(self, message: str, unavailable: bool = False, reason: str = ""):
        super().__init__(message)
        self.unavailable = unavailable
        self.reason = reason or message


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Analysis:
    error_summary: str
    root_cause: str
    explanation: str
    affected_files: list[str]
    affected_functions: list[str]
    proposed_solution: str
    potential_risks: list[str]
    recommended_tests: list[str]
    complexity: str = "medium"
    confidence: float = 0.5
    raw: dict = field(default_factory=dict)
    usage: Usage = field(default_factory=Usage)


@dataclass
class ReproTest:
    content: str
    explanation: str
    usage: Usage = field(default_factory=Usage)


@dataclass
class Edit:
    path: str
    search: str
    replace: str


@dataclass
class FixProposal:
    edits: list[Edit]
    explanation: str
    usage: Usage = field(default_factory=Usage)


class AIProvider(ABC):
    name: str = "base"
    model: str = ""
    is_mock: bool = False

    @abstractmethod
    def analyze(self, ctx: IssueContext) -> Analysis: ...

    @abstractmethod
    def generate_reproduction_test(self, ctx: IssueContext, analysis: Analysis, test_module_path: str) -> ReproTest: ...

    @abstractmethod
    def generate_fix(
        self, ctx: IssueContext, analysis: Analysis, repro: ReproTest, failing_output: str, previous_attempt: str = ""
    ) -> FixProposal: ...


def get_provider() -> AIProvider:
    from ...config import get_settings

    s = get_settings()
    if s.effective_ai_provider == "llm":
        from .llm_provider import LLMProvider

        return LLMProvider(api_key=s.anthropic_api_key, model=s.anthropic_model, max_tokens=s.ai_max_tokens)
    from .mock_provider import MockProvider

    return MockProvider()
