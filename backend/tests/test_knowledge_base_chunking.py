import asyncio

import pytest

from app.services.knowledge_base.chunking import (
    DocumentChunkingError,
    chunk_document,
)
from app.services.knowledge_base.extraction import SourceSegment


async def count_words(text: str) -> int:
    return len(text.split())


def test_chunking_is_deterministic_token_bounded_and_preserves_page_metadata() -> None:
    segments = [
        SourceSegment(
            text="one two three four five six seven eight nine ten eleven twelve.",
            page_number=3,
            source_type="pdf_page",
        )
    ]

    chunks = asyncio.run(
        chunk_document(
            segments,
            count_words,
            chunk_size=4,
            overlap=2,
        )
    )
    repeated = asyncio.run(
        chunk_document(
            segments,
            count_words,
            chunk_size=4,
            overlap=2,
        )
    )

    assert chunks == repeated
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert all(0 < chunk.token_count <= 4 for chunk in chunks)
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert all(chunk.source_metadata["page_numbers"] == [3] for chunk in chunks)
    assert len(chunks) > 1
    for current, following in zip(chunks, chunks[1:]):
        assert current.text.split()[-2:] == following.text.split()[:2]
    assert all(
        chunks[index].text != chunks[index + 1].text
        for index in range(len(chunks) - 1)
    )


def test_chunk_metadata_tracks_multiple_source_pages() -> None:
    chunks = asyncio.run(
        chunk_document(
            [
                SourceSegment("Page one policy.", 1, "pdf_page"),
                SourceSegment("Page two details.", 2, "pdf_page"),
            ],
            count_words,
            chunk_size=20,
            overlap=2,
        )
    )

    assert len(chunks) == 1
    assert chunks[0].page_number is None
    assert chunks[0].source_metadata["page_numbers"] == [1, 2]


def test_short_document_produces_one_nonempty_chunk() -> None:
    chunks = asyncio.run(
        chunk_document(
            [SourceSegment("A short policy.", None, "txt", 0)],
            count_words,
            chunk_size=10,
            overlap=2,
        )
    )

    assert len(chunks) == 1
    assert chunks[0].text == "A short policy."
    assert chunks[0].token_count == 3


def test_chunk_at_exact_token_limit_is_accepted() -> None:
    text = "one two three four five six seven eight."

    chunks = asyncio.run(
        chunk_document(
            [SourceSegment(text, None, "txt")],
            count_words,
            chunk_size=8,
            overlap=0,
        )
    )

    assert len(chunks) == 1
    assert chunks[0].token_count == 8
    assert chunks[0].text == text


def test_long_single_word_is_split_without_exceeding_limit() -> None:
    async def count_characters(text: str) -> int:
        return len(text)

    chunks = asyncio.run(
        chunk_document(
            [SourceSegment("x" * 24, 1, "pdf_page")],
            count_characters,
            chunk_size=6,
            overlap=1,
        )
    )

    assert len(chunks) > 1
    assert all(chunk.token_count <= 6 for chunk in chunks)
    assert all(chunk.text.strip() for chunk in chunks)


def test_very_long_sentence_is_split_without_losing_words_or_exceeding_limit() -> None:
    words = [f"policy{index:04d}" for index in range(120)]
    source_text = " ".join(words) + "."

    chunks = asyncio.run(
        chunk_document(
            [SourceSegment(source_text, 4, "pdf_page")],
            count_words,
            chunk_size=12,
            overlap=2,
        )
    )

    assert len(chunks) > 1
    assert all(0 < chunk.token_count <= 12 for chunk in chunks)
    assert all(chunk.page_number == 4 for chunk in chunks)
    reconstructed = chunks[0].text.split()
    for current, following in zip(chunks, chunks[1:]):
        current_words = current.text.split()
        following_words = following.text.split()
        shared = 0
        for width in range(1, min(len(current_words), len(following_words)) + 1):
            if current_words[-width:] == following_words[:width]:
                shared = width
        assert 0 < shared <= 2
        reconstructed.extend(following_words[shared:])
    assert reconstructed == words[:-1] + [f"{words[-1]}."]


def test_large_document_uses_bounded_exact_token_count_probes() -> None:
    count_requests = 0

    async def counted_words(text: str) -> int:
        nonlocal count_requests
        count_requests += 1
        return len(text.split())

    text = " ".join(f"word{index}" for index in range(1000)) + "."
    chunks = asyncio.run(
        chunk_document(
            [SourceSegment(text, None, "txt")],
            counted_words,
            chunk_size=100,
            overlap=10,
        )
    )

    assert all(chunk.token_count <= 100 for chunk in chunks)
    assert count_requests <= 2 * len(chunks) + 3
    assert all(chunk.token_count == len(chunk.text.split()) for chunk in chunks)
    assert all(chunk.token_count <= 100 for chunk in chunks)


def test_chunking_call_count_is_bounded_for_long_documents() -> None:
    calls = 0

    async def counted_words(text: str) -> int:
        nonlocal calls
        calls += 1
        return len(text.split())

    words = [f"articleitem{index:06d}" for index in range(5000)]
    chunks = asyncio.run(
        chunk_document(
            [SourceSegment(" ".join(words), None, "txt")],
            counted_words,
            chunk_size=200,
            overlap=25,
        )
    )

    assert calls <= 2 * len(chunks)
    assert all(0 < chunk.token_count <= 200 for chunk in chunks)
    reconstructed = chunks[0].text.split()
    for current, following in zip(chunks, chunks[1:]):
        current_words = current.text.split()
        following_words = following.text.split()
        shared = 0
        for width in range(1, min(len(current_words), len(following_words)) + 1):
            if current_words[-width:] == following_words[:width]:
                shared = width
        assert shared == 25
        reconstructed.extend(following_words[shared:])
    assert reconstructed == words


def test_chunking_rejects_invalid_sizes_and_invalid_token_counts() -> None:
    segment = [SourceSegment("Some text.", None, "txt")]

    with pytest.raises(ValueError, match="chunk_size"):
        asyncio.run(chunk_document(segment, count_words, chunk_size=0, overlap=0))
    with pytest.raises(ValueError, match="overlap"):
        asyncio.run(chunk_document(segment, count_words, chunk_size=5, overlap=5))

    async def invalid_count(_text: str) -> int:
        return -1

    with pytest.raises(DocumentChunkingError, match="invalid token count"):
        asyncio.run(
            chunk_document(
                segment,
                invalid_count,
                chunk_size=5,
                overlap=1,
            )
        )
