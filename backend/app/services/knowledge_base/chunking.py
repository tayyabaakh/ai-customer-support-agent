import math
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from app.services.knowledge_base.extraction import SourceSegment

TokenCounter = Callable[[str], Awaitable[int]]


class DocumentChunkingError(ValueError):
    """Raised when text cannot be divided into valid token-bounded chunks."""


@dataclass(frozen=True)
class DocumentChunk:
    chunk_index: int
    text: str
    token_count: int
    page_number: int | None
    source_metadata: dict[str, object]


@dataclass(frozen=True)
class _ChunkUnit:
    text: str
    paragraph_index: int
    page_number: int | None
    source_type: str
    block_index: int | None


_MAX_BOUNDARY_PROBES = 4
_MAX_OVERLAP_PROBES = 3
_MIN_CHUNK_UTILIZATION = 0.9
_OVERFLOW_SAFETY_MARGIN = 0.95
_BOUNDARY_CHAR_SLACK = 2


async def chunk_document(
    segments: Sequence[SourceSegment],
    count_tokens: TokenCounter,
    *,
    chunk_size: int,
    overlap: int,
) -> list[DocumentChunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between zero and chunk_size.")

    units = _make_units(segments)
    if not units:
        raise DocumentChunkingError("There is no text to chunk.")
    for index in range(len(units) - 1, -1, -1):
        if len(units[index].text) > chunk_size * 2:
            units[index : index + 1] = _split_oversized_unit(
                units[index],
                chunk_size=chunk_size,
            )

    token_cache: dict[str, int] = {}

    async def count(text: str) -> int:
        if text not in token_cache:
            result = await count_tokens(text)
            if isinstance(result, bool) or not isinstance(result, int) or result < 0:
                raise DocumentChunkingError(
                    "The token counter returned an invalid token count."
                )
            token_cache[text] = result
        return token_cache[text]

    chunks: list[DocumentChunk] = []
    start = 0
    characters_per_token = 4.0
    while start < len(units):
        end, characters_per_token = await _find_largest_end(
            units,
            start,
            chunk_size,
            count,
            characters_per_token,
        )
        if end == start:
            units[start : start + 1] = _split_oversized_unit(
                units[start],
                chunk_size=chunk_size,
            )
            continue

        text = _join_units(units[start:end])
        token_count = await count(text)
        if token_count > chunk_size:
            end -= 1
            if end == start:
                units[start : start + 1] = _split_oversized_unit(
                    units[start],
                    chunk_size=chunk_size,
                )
                continue
            text = _join_units(units[start:end])
            token_count = await count(text)
            if token_count > chunk_size:
                raise DocumentChunkingError(
                    "Could not produce a chunk within the configured token limit."
                )

        chunk_units = units[start:end]
        page_numbers = sorted(
            {unit.page_number for unit in chunk_units if unit.page_number is not None}
        )
        sources = list(
            dict.fromkeys(
                (unit.source_type, unit.block_index)
                for unit in chunk_units
            )
        )
        chunks.append(
            DocumentChunk(
                chunk_index=len(chunks),
                text=text,
                token_count=token_count,
                page_number=page_numbers[0] if len(page_numbers) == 1 else None,
                source_metadata={
                    "page_numbers": page_numbers,
                    "sources": [
                        {"source_type": source_type, "block_index": block_index}
                        for source_type, block_index in sources
                    ],
                },
            )
        )

        if end == len(units):
            break
        next_start = await _find_overlap_start(
            units,
            start,
            end,
            overlap,
            count,
            characters_per_token,
        )
        start = max(start + 1, next_start)

    if any(not chunk.text.strip() for chunk in chunks):
        raise DocumentChunkingError("Chunking produced empty text.")
    return chunks


def _make_units(segments: Sequence[SourceSegment]) -> list[_ChunkUnit]:
    units: list[_ChunkUnit] = []
    paragraph_index = 0
    for segment in segments:
        for paragraph in segment.text.splitlines():
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            sentences = [
                sentence.strip()
                for sentence in re.split(r"(?<=[.!?])\s+", paragraph)
                if sentence.strip()
            ]
            for sentence in sentences:
                units.append(
                    _ChunkUnit(
                        text=sentence,
                        paragraph_index=paragraph_index,
                        page_number=segment.page_number,
                        source_type=segment.source_type,
                        block_index=segment.block_index,
                    )
                )
            paragraph_index += 1
    return units


def _join_units(units: Sequence[_ChunkUnit]) -> str:
    if not units:
        return ""
    text = units[0].text
    previous_paragraph = units[0].paragraph_index
    for unit in units[1:]:
        separator = "\n\n" if unit.paragraph_index != previous_paragraph else " "
        text += separator + unit.text
        previous_paragraph = unit.paragraph_index
    return text


async def _find_largest_end(
    units: Sequence[_ChunkUnit],
    start: int,
    chunk_size: int,
    count: TokenCounter,
    characters_per_token: float,
) -> tuple[int, float]:
    best_end = start
    previous_probe_end: int | None = None
    target_override: int | None = None
    for _ in range(_MAX_BOUNDARY_PROBES):
        target_characters = target_override or max(
            1,
            int(chunk_size * characters_per_token) + _BOUNDARY_CHAR_SLACK,
        )
        target_override = None
        probe_end = _end_for_character_budget(
            units,
            start,
            target_characters,
        )
        text = _join_units(units[start:probe_end])
        token_count = await count(text)
        if token_count <= chunk_size:
            best_end = max(best_end, probe_end)
            if probe_end == len(units) or token_count == 0:
                return best_end, characters_per_token
            if token_count >= chunk_size * _MIN_CHUNK_UTILIZATION:
                return best_end, len(text) / token_count
            characters_per_token = len(text) / token_count
        else:
            if best_end > start and probe_end <= best_end:
                break
            characters_per_token = (
                len(text) / token_count * _OVERFLOW_SAFETY_MARGIN
            )
        if probe_end == previous_probe_end:
            if token_count <= chunk_size and probe_end < len(units):
                target_override = (
                    len(text)
                    + _unit_separator_size(units, probe_end)
                    + len(units[probe_end].text)
                )
                previous_probe_end = None
                continue
            break
        previous_probe_end = probe_end
    return best_end, characters_per_token


async def _find_overlap_start(
    units: Sequence[_ChunkUnit],
    chunk_start: int,
    chunk_end: int,
    overlap: int,
    count: TokenCounter,
    characters_per_token: float,
) -> int:
    if overlap == 0:
        return chunk_end

    target_characters = max(
        1,
        math.ceil(overlap * characters_per_token)
        + _BOUNDARY_CHAR_SLACK,
    )
    best_start = chunk_end
    previous_probe_start: int | None = None
    for _ in range(_MAX_OVERLAP_PROBES):
        probe_start = _start_for_character_budget(
            units,
            chunk_start,
            chunk_end,
            target_characters,
        )
        text = _join_units(units[probe_start:chunk_end])
        token_count = await count(text)
        if token_count <= overlap:
            best_start = probe_start
            if token_count == 0:
                return best_start
            if token_count == overlap:
                return best_start
            characters_per_token = len(text) / token_count
        else:
            characters_per_token = (
                len(text) / token_count * _OVERFLOW_SAFETY_MARGIN
            )
        if probe_start == previous_probe_start:
            break
        previous_probe_start = probe_start
        target_characters = max(
            1,
            math.ceil(overlap * characters_per_token)
            + _BOUNDARY_CHAR_SLACK,
        )
    return best_start


def _end_for_character_budget(
    units: Sequence[_ChunkUnit],
    start: int,
    budget: int,
) -> int:
    end = start
    characters = 0
    while end < len(units):
        separator_size = (
            _unit_separator_size(units, end) if end > start else 0
        )
        added_characters = separator_size + len(units[end].text)
        if end > start and characters + added_characters > budget:
            break
        characters += added_characters
        end += 1
        if characters >= budget:
            break
    return max(start + 1, end)


def _unit_separator_size(units: Sequence[_ChunkUnit], index: int) -> int:
    if index <= 0 or units[index].paragraph_index == units[index - 1].paragraph_index:
        return 1
    return 2


def _start_for_character_budget(
    units: Sequence[_ChunkUnit],
    chunk_start: int,
    chunk_end: int,
    budget: int,
) -> int:
    start = chunk_end
    characters = 0
    while start > chunk_start + 1:
        separator_size = (
            _unit_separator_size(units, start)
            if start < chunk_end
            else 0
        )
        added_characters = separator_size + len(units[start - 1].text)
        if start < chunk_end and characters + added_characters > budget:
            break
        characters += added_characters
        start -= 1
        if characters >= budget:
            break
    return start


def _split_oversized_unit(
    unit: _ChunkUnit,
    *,
    chunk_size: int,
) -> list[_ChunkUnit]:
    words = re.findall(r"\S+", unit.text)
    if len(words) > 1:
        return [
            _ChunkUnit(
                text=word,
                paragraph_index=unit.paragraph_index,
                page_number=unit.page_number,
                source_type=unit.source_type,
                block_index=unit.block_index,
            )
            for word in words
        ]

    text = unit.text
    character_width = min(
        max(1, chunk_size // 2),
        max(1, len(text) // 2),
    )
    if len(text) <= 1:
        raise DocumentChunkingError(
            "A character exceeds the configured token limit."
        )
    return [
        _ChunkUnit(
            text=text[index : index + character_width],
            paragraph_index=unit.paragraph_index,
            page_number=unit.page_number,
            source_type=unit.source_type,
            block_index=unit.block_index,
        )
        for index in range(0, len(text), character_width)
    ]
