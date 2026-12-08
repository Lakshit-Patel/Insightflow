"""Router module: classifies questions into 'data', 'docs', or 'both'."""

import re
from typing import Literal
from google import genai
from insightflow.config import GEMINI_API_KEY, GEMINI_MODEL, retry_with_backoff

RouteType = Literal["data", "docs", "both"]

ROUTER_SYSTEM_PROMPT = """You are a question intent router for an e-commerce intelligence system.
Analyze the user's question and categorize it into exactly one of three routes:

1. 'data': Questions requiring querying records, numerical counts, aggregations, sums, averages, or database tables (e.g., 'How many orders were delivered in 2017?', 'Top 5 sellers by revenue').
2. 'docs': Questions asking about definitions, business rules, column explanations, metric formulas, or general dataset policies (e.g., 'What is AOV?', 'How is delivery delay defined in the documentation?').
3. 'both': Questions that require both understanding a business rule/definition from docs AND computing it using database records (e.g., 'What is the definition of on-time delivery and how many orders met it?').

Respond with ONLY one word: data, docs, or both. No extra punctuation, no explanation."""


def parse_route_response(text: str) -> RouteType:
    """Parse and normalize LLM routing response."""
    cleaned = text.strip().lower()
    # Match any exact word boundary
    match = re.search(r"\b(data|docs|both)\b", cleaned)
    if match:
        return match.group(1)  # type: ignore
    return "both"  # Safe default if ambiguous


def classify_route(
    question: str,
    client: genai.Client | None = None,
    model: str = GEMINI_MODEL,
) -> RouteType:
    """
    Classify whether the question requires SQL ('data'), RAG ('docs'), or both ('both').
    """
    if client is None:
        client = genai.Client(api_key=GEMINI_API_KEY)

    prompt = f"{ROUTER_SYSTEM_PROMPT}\n\nUser Question: {question}\nRoute:"

    response = retry_with_backoff(
        client.models.generate_content,
        model=model,
        contents=prompt,
    )
    return parse_route_response(response.text)
