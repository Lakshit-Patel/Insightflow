"""FastAPI REST API server for InsightFlow."""

from typing import Any, Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from insightflow import __version__
from insightflow.retail_app import app as retail_app
from insightflow.config import DATABASE_PATH

app = FastAPI(
    title="InsightFlow API",
    description="Intelligent Question Answering over E-Commerce SQLite Database and Documentation RAG",
    version=__version__,
)


app.include_router(retail_app.router)


def answer_question(*args, **kwargs):
    from insightflow.answer import answer_question as implementation
    return implementation(*args, **kwargs)


class AskRequest(BaseModel):
    question: str = Field(..., description="Natural language question to answer", min_length=2)
    route: Literal["data", "docs", "both"] | None = Field(
        default=None,
        description="Optional explicit route override ('data', 'docs', or 'both')",
    )


class SourceItem(BaseModel):
    doc: str
    chunk_id: str
    snippet: str


class AskResponse(BaseModel):
    answer: str
    route: str
    sql: str | None = None
    rows_preview: list[dict[str, Any]] = []
    sources: list[SourceItem] = []


@app.get("/health", tags=["System"])
def health_check() -> dict[str, str]:
    """Return health status and database connectivity indicator."""
    db_status = "present" if DATABASE_PATH.exists() else "missing"
    return {
        "status": "ok",
        "version": __version__,
        "database": str(DATABASE_PATH),
        "database_status": db_status,
    }


@app.post("/ask", response_model=AskResponse, tags=["Analytics"])
def ask_endpoint(request: AskRequest) -> AskResponse:
    """Answer question using LLM-generated SQL, documentation RAG, or both."""
    try:
        result = answer_question(request.question, route=request.route)
        return AskResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process question: {str(e)}")
