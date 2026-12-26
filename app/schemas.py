"""Request and response shapes, copied from API_CONTRACT.md."""
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

EventType = Literal["results", "recall", "order_win", "regulatory", "layoffs",
                    "acquisition", "fire", "other"]
EventStatus = Literal["confirmed", "rumour", "denied"]
Sentiment = Literal["positive", "negative", "neutral", "mixed"]
Intent = Literal["timeline", "sentiment", "compare", "delete", "cancelled",
                 "clarify", "refuse", "out_of_scope"]


class ResetResponse(BaseModel):
    status: Literal["ok"] = "ok"


class IngestRequest(BaseModel):
    feed_url: HttpUrl


class IngestResponse(BaseModel):
    stored: int
    rejected: list[str]


class GdeltCompany(BaseModel):
    ticker: str
    name: str
    aliases: list[str] = Field(default_factory=list)


class GdeltIngestRequest(BaseModel):
    companies: list[GdeltCompany] | None = None
    query: str | None = None
    timespan: str = Field(default="7d", pattern=r"^\d+(?:min|h|d|w|m)$")
    max_records: int = Field(default=250, ge=1, le=250)


class Event(BaseModel):
    event_type: EventType
    status: EventStatus
    value: int | float | None
    date: str
    article_ids: list[str]


class TimelineResponse(BaseModel):
    ticker: str
    events: list[Event]


class ArticleSentiment(BaseModel):
    article_id: str
    sentiment: Sentiment
    quote: str


class SentimentResponse(BaseModel):
    ticker: str
    articles: list[ArticleSentiment]


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    intent: Intent
    tickers: list[str]
    reply: str
    article_ids: list[str]
    needs_confirmation: bool
