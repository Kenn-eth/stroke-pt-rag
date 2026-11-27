"""POST /v1/retrieve — retrieval-only endpoint.

Returns ranked passages with scores and metadata. No generation.
Phase 0: BM25 in-memory index over parsed corpus.
"""

from __future__ import annotations

from pydantic import BaseModel, Field
from fastapi import APIRouter

from ...rag.bm25 import get_index

router = APIRouter(prefix="/v1", tags=["retrieve"])


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=1000)
    top_k: int = Field(10, ge=1, le=50)
    boost_recommendations: bool = True


class PassageResult(BaseModel):
    chunk_id: str
    source_id: str
    section_path: str
    text: str
    score: float
    page_from: int
    page_to: int
    token_count: int
    is_recommendation: bool


class RetrieveResponse(BaseModel):
    query: str
    mode: str = "bm25"
    result_count: int
    passages: list[PassageResult]


@router.post("/retrieve", response_model=RetrieveResponse)
async def retrieve(request: RetrieveRequest) -> RetrieveResponse:
    index = get_index()
    results = index.search(
        query=request.query,
        top_k=request.top_k,
        boost_recommendations=request.boost_recommendations,
    )
    return RetrieveResponse(
        query=request.query,
        result_count=len(results),
        passages=[
            PassageResult(
                chunk_id=r.chunk_id,
                source_id=r.source_id,
                section_path=r.section_path,
                text=r.text,
                score=r.score,
                page_from=r.page_from,
                page_to=r.page_to,
                token_count=r.token_count,
                is_recommendation=r.is_recommendation,
            )
            for r in results
        ],
    )
