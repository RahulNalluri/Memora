from dataclasses import dataclass

from backend.app.schemas.retrieval import RetrievalResult


class ContextBuilderError(Exception):
    pass


class InvalidContextLimitError(ContextBuilderError):
    pass


@dataclass(frozen=True)
class ContextBuilderConfig:
    max_results: int = 5
    max_characters: int = 3000
    include_scores: bool = True
    include_sources: bool = True
    empty_context_message: str = "No relevant memories were found."


class ContextBuilder:
    def __init__(self, config: ContextBuilderConfig | None = None) -> None:
        self.config = config or ContextBuilderConfig()
        self._validate_config(self.config)

    def build_memory_context(
        self,
        results: list[RetrievalResult],
    ) -> str:
        if not results:
            return self.config.empty_context_message

        sorted_results = sorted(
            results,
            key=lambda result: result.score,
            reverse=True,
        )

        selected_results = sorted_results[: self.config.max_results]

        lines = ["Relevant memories:"]

        for index, result in enumerate(selected_results, start=1):
            line = self._format_result(index=index, result=result)

            if self._would_exceed_limit(lines=lines, next_line=line):
                break

            lines.append(line)

        if len(lines) == 1:
            return self.config.empty_context_message

        return "\n".join(lines)

    def _format_result(
        self,
        index: int,
        result: RetrievalResult,
    ) -> str:
        parts = [
            f"{index}.",
            f"[{result.memory_type}]",
            result.summary,
        ]

        metadata_parts = []

        if self.config.include_scores:
            metadata_parts.append(f"score={result.score:.2f}")

        if self.config.include_sources and result.sources:
            metadata_parts.append(f"sources={','.join(result.sources)}")

        if metadata_parts:
            parts.append(f"({' | '.join(metadata_parts)})")

        return " ".join(parts)

    def _would_exceed_limit(
        self,
        lines: list[str],
        next_line: str,
    ) -> bool:
        candidate = "\n".join([*lines, next_line])
        return len(candidate) > self.config.max_characters

    def _validate_config(self, config: ContextBuilderConfig) -> None:
        if config.max_results <= 0:
            raise InvalidContextLimitError("max_results must be greater than 0")

        if config.max_characters <= 0:
            raise InvalidContextLimitError("max_characters must be greater than 0")