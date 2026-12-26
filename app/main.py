"""HTTP layer only: parse the request, call a module, return the contract shape."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
import httpx

from app import config, db, ingest
from app.chat import engine
from app.feed import FeedClient, FeedError, RateLimiter
from app.gdelt import GDELT_RATE_LIMIT, GDELT_RATE_WINDOW, GdeltClient
from app.schemas import (ChatRequest, ChatResponse, GdeltIngestRequest, IngestRequest,
                         IngestResponse, ResetResponse, SentimentResponse, TimelineResponse)


def create_app(db_path: Path | None = None) -> FastAPI:
    path = db_path or config.db_path()
    feed_limiter = RateLimiter()  # one for the process, so ingests share the limit
    gdelt_limiter = RateLimiter(GDELT_RATE_LIMIT, GDELT_RATE_WINDOW)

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
        url = str(request.feed_url)
        try:
            if httpx.URL(url).host == "api.gdeltproject.org":
                with GdeltClient.from_url(url, limiter=gdelt_limiter) as feed:
                    return ingest.run(path, feed)
            with FeedClient(url, config.feed_api_key(),
                            config.feed_host_alias(), feed_limiter) as feed:
                return ingest.run(path, feed)
        except FeedError as error:  # nothing was stored
            raise HTTPException(502, f"Could not read the feed: {error}") from error

    @app.post("/ingest/gdelt")
    def ingest_gdelt(request: GdeltIngestRequest = Body(default_factory=GdeltIngestRequest)) -> IngestResponse:
        companies = ([c.model_dump() for c in request.companies]
                     if request.companies is not None else None)
        try:
            with GdeltClient(companies=companies, query=request.query,
                             timespan=request.timespan, max_records=request.max_records,
                             limiter=gdelt_limiter) as feed:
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
        with db.connect(path) as connection:
            return engine.respond(connection, request.session_id, request.message)

    return app


app = create_app()
