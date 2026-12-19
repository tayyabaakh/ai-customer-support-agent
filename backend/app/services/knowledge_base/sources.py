from collections.abc import Sequence

from app.schemas.knowledge_answer import KnowledgeAnswerSource
from app.schemas.knowledge_search import KnowledgeSearchResult


def build_knowledge_sources(
    results: Sequence[KnowledgeSearchResult],
) -> list[KnowledgeAnswerSource]:
    sources_by_chunk: dict[tuple[int, int], KnowledgeAnswerSource] = {}
    for result in results:
        source = KnowledgeAnswerSource(
            document_id=result.document_id,
            document_name=result.document_name,
            original_filename=result.original_filename,
            chunk_index=result.chunk_index,
            page_number=result.page_number,
            page_numbers=list(dict.fromkeys(result.page_numbers)),
            score=result.score,
        )
        key = (source.document_id, source.chunk_index)
        existing = sources_by_chunk.get(key)
        if existing is None or source.score > existing.score:
            sources_by_chunk[key] = source
    return list(sources_by_chunk.values())
