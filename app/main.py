"""HTTP layer only: parse the request, call a module, return the contract shape."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException

from app import config, db, ingest
from app.feed import FeedClient, FeedError, RateLimiter
from app.schemas import (ChatRequest, ChatResponse, IngestRequest, IngestResponse,
                         ResetResponse, SentimentResponse, TimelineResponse)


def create_app(db_path: Path | None = None) -> FastAPI:
    path = db_path or config.db_path()
    feed_limiter = RateLimiter()  # one for the process, so ingests share the limit

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        db.init(path)
        yield

    app = FastAPI(title="Market News Assistant", lifespan=lifespan)

    # Plain `def` endpoints run in a thread pool, so blocking SQLite calls are safe.

    @app.post("/reset")
    def reset() -> ResetResponse:
        with db.connect(path) as connection:
            db.reset(connection)
        return ResetResponse()

    @app.post("/ingest")
    def ingest_feed(request: IngestRequest) -> IngestResponse:
        try:
            with FeedClient(str(request.feed_url), config.feed_api_key(),
                            config.feed_host_alias(), feed_limiter) as feed:
                return ingest.run(path, feed)
        except FeedError as error:  # nothing was stored
            raise HTTPException(502, f"Could not read the feed: {error}") from error

    # The contract gives no error shape for an unknown ticker, only this one, so
    # an unknown ticker gets the documented shape with an empty list.

    @app.get("/companies/{ticker}/timeline")
    def timeline(ticker: str) -> TimelineResponse:
        with db.connect(path) as connection:
            return TimelineResponse(ticker=ticker, events=db.timeline(connection, ticker))

    @app.get("/companies/{ticker}/sentiment")
    def sentiment(ticker: str) -> SentimentResponse:
        with db.connect(path) as connection:
            return SentimentResponse(ticker=ticker,
                                     articles=db.sentiment(connection, ticker))

    @app.post("/chat")
    def chat(request: ChatRequest) -> ChatResponse:
        # PHASE 1 STUB: always asks for clarification. Replaced in Phase 4.
        return ChatResponse(intent="clarify", tickers=[],
                            reply="Which company would you like to know about?",
                            article_ids=[], needs_confirmation=False)

    return app


app = create_app()
